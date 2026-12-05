"""XGS bindings for the mesh engine: geo.* constructors, mesh methods, material(), add(), bake()."""

import math

from ..lang.nodes import Builtin, truthy, to_vec, callable_value, repr_value
from ..lang.errors import XGSRuntimeError
from ..mesh.mesh import Mesh, MeshError
from ..mesh import build as B
from ..mesh import csg
from ..mesh.materials import Material, MATERIAL_KINDS, DEFAULTS
from ..mesh.bake import BakeTri, bake as run_bake
from ..mdl import model as M

API = {}


def api(name, doc):
    def deco(fn):
        API[name] = (fn, doc)
        return fn
    return deco


def _s(c):
    return c.interp.domain


def _v3(c, v, what):
    return to_vec(v, 3, c, what)


def _pts2(c, v, what="points"):
    if not isinstance(v, list) or len(v) < 2:
        raise c.error("%s must be a list of [x, y] points" % what)
    return [to_vec(p, 2, c, what) for p in v]


def _pts3(c, v, what="path"):
    if not isinstance(v, list) or len(v) < 2:
        raise c.error("%s must be a list of [x, y, z] points" % what)
    return [to_vec(p, 3, c, what) for p in v]


def _mesh(c, v, what="mesh"):
    if not isinstance(v, Mesh):
        raise c.error("%s must be a mesh (made with geo.box(), geo.cylinder(), ...), got %s" % (what, repr_value(v)))
    return v


# ----------------------------------------------------------------- mesh object methods

def _wrap(fn):
    def call(c):
        try:
            return fn(c)
        except MeshError as e:
            raise c.error(str(e))
    return call


def mesh_member(m, name, node):
    def B_(fname, f, doc=""):
        return Builtin("mesh." + fname, _wrap(f), doc)
    if name == "verts":
        return len(m.verts)
    if name == "faces":
        return len(m.faces)
    if name == "tris":
        return m.tri_count()
    if name == "bounds":
        mn, mx = m.bounds()
        return [mn, mx]
    if name == "size":
        mn, mx = m.bounds()
        return [mx[k] - mn[k] for k in range(3)]
    if name == "center":
        mn, mx = m.bounds()
        return [(mx[k] + mn[k]) / 2 for k in range(3)]
    if name == "points":
        return [list(v) for v in m.verts]
    methods = {
        "move": lambda c: m.translated(_v3(c, c.arg(0, "offset"), "offset")),
        "rotate": lambda c: m.rotated(_v3(c, c.arg(0, "angles"), "angles"), _v3(c, c.opt("pivot", [0, 0, 0]), "pivot")),
        "scale": lambda c: m.scaled(_v3(c, c.arg(0, "factor"), "factor"), _v3(c, c.opt("pivot", [0, 0, 0]), "pivot")),
        "mirror": lambda c: m.mirrored(str(c.arg(0, "axis", "y")), float(c.opt("at", 0)), truthy(c.opt("keep", True)), float(c.opt("weld", 0.01))),
        "weld": lambda c: m.welded(float(c.arg(0, "distance", 0.001))),
        "flip": lambda c: m.flipped(),
        "subdivide": lambda c: _subdiv(c, m),
        "smooth": lambda c: _smooth(c, m),
        "sharp": lambda c: m.mark_sharp_by_angle(float(c.arg(0, "angle", 45))),
        "flat": lambda c: _flat(m),
        "taper": lambda c: m.tapered(str(c.arg(0, "axis", "z")), float(c.arg(1, "amount", 0.5))),
        "twist": lambda c: m.twisted(str(c.arg(0, "axis", "z")), float(c.arg(1, "degrees", 90))),
        "bend": lambda c: m.bent(str(c.arg(0, "axis", "x")), float(c.arg(1, "degrees", 45)), str(c.opt("up", "z"))),
        "displace": lambda c: m.displaced(float(c.arg(0, "amount", 1.0)), float(c.opt("scale", 8.0)), int(c.opt("seed", 1))),
        "warp": lambda c: _warp(c, m),
        "material": lambda c: _material(c, m),
        "union": lambda c: csg.union(m, _mesh(c, c.arg(0, "other"))),
        "subtract": lambda c: csg.subtract(m, _mesh(c, c.arg(0, "other"))),
        "intersect": lambda c: csg.intersect(m, _mesh(c, c.arg(0, "other"))),
        "merge": lambda c: _merge_all([m] + [_mesh(c, a) for a in c.args]),
        "uv_box": lambda c: _uv_box(m, float(c.arg(0, "scale", 1.0))),
        "uv_planar": lambda c: _uv_planar(m, str(c.arg(0, "axis", "z")), float(c.arg(1, "scale", 1.0))),
        "uv_cylinder": lambda c: _uv_cyl(m, str(c.arg(0, "axis", "z"))),
        "uv_sphere": lambda c: _uv_sph(m),
        "uv_fit": lambda c: _uv_fit(m, c.arg(0, "rect", [0, 0, 1, 1])),
        "copy": lambda c: m.copy(),
        "transform": lambda c: _transform(c, m),
    }
    f = methods.get(name)
    if f is None:
        raise node.err("mesh has no member '%s'" % name, hint="methods: " + ", ".join(sorted(methods)))
    return B_(name, f)


Mesh.xgs_getattr = mesh_member

MESH_DOCS = {
    ".verts / .faces / .tris": "counts (numbers)",
    ".bounds / .size / .center / .points": "[min, max] / [x, y, z] size / center / list of vertex positions",
    ".move(offset)": "moved copy",
    ".rotate([pitch, yaw, roll] degrees about X, Y, Z, pivot: [..])": "rotated copy",
    ".scale(factor or [x, y, z], pivot: [..])": "scaled copy",
    ".transform(scale:, rot:, pos:)": "scale, then rotate, then move",
    ".mirror(\"x\"|\"y\"|\"z\", at: 0, keep: true, weld: 0.01)": "mirrored copy; keep: true keeps both halves and welds the seam",
    ".weld(distance)": "merge vertices closer than distance",
    ".flip()": "turn the mesh inside out",
    ".subdivide(levels: 1, crease: angle)": "Catmull-Clark smoothing (max 3); edges sharper than crease stay sharp",
    ".smooth(angle: 60)": "auto-smooth normals: edges flatter than angle look smooth",
    ".sharp(angle: 45)": "mark edges sharper than angle as hard",
    ".flat()": "faceted (flat shaded) look",
    ".taper(axis, amount)": "shrink towards the +axis end (0.5 = half size at the end)",
    ".twist(axis, degrees)": "twist around an axis along its length",
    ".bend(axis, degrees, up: \"z\")": "bend along an axis",
    ".displace(amount, scale: 8, seed: 1)": "push vertices along normals with 3D noise (organic, rocks)",
    ".warp(fn(p) => new_p)": "move every vertex with your own function",
    ".material(name, where: fn(center, normal) => bool)": "assign a material()/texture to all (or some) faces",
    ".union(other) / .subtract(other) / .intersect(other)": "booleans (also | - * operators)",
    ".merge(a, b, ...)": "combine without boolean (also + operator)",
    ".uv_box(scale) / .uv_planar(axis, scale) / .uv_cylinder(axis) / .uv_sphere() / .uv_fit([u0,v0,u1,v1])": "UV mapping for meshes that use a painted texture instead of material() baking",
    ".copy()": "independent copy",
}


def _binop(self, op, other, node):
    if isinstance(other, Mesh):
        if op == "+":
            return _merge_all([self, other])
        if op == "-":
            return csg.subtract(self, other)
        if op == "*":
            return csg.intersect(self, other)
        if op == "|":
            return csg.union(self, other)
    raise node.err("cannot use '%s' with a mesh (use + merge, - subtract, * intersect, .union())" % op)


Mesh.xgs_binop = _binop


def _merge_all(ms):
    out = ms[0].copy()
    for m in ms[1:]:
        out = out.merged(m)
    return out


def _subdiv(c, m):
    lv = int(c.arg(0, "levels", 1))
    if lv > 3:
        raise c.error("more than 3 subdivision levels makes far too many polygons for GoldSrc")
    crease = c.opt("crease")
    out = m.subdivided(lv, float(crease) if crease is not None else None)
    return out


def _smooth(c, m):
    out = m.copy()
    out.smooth_angle = float(c.arg(0, "angle", 60))
    return out


def _flat(m):
    out = m.copy()
    for f in out.faces:
        f.flat = True
    return out


def _warp(c, m):
    fn = c.arg(0, "fn")
    if not callable_value(fn):
        raise c.error("warp needs a function fn(p) => new_p")

    def f(v):
        r = c.interp.call_value(fn, [list(v)], c.node)
        return to_vec(r, 3, c, "warp result")
    return m.mapped(f)


def _material(c, m):
    name = str(c.arg(0, "name"))
    where = c.opt("where")
    if where is not None:
        if not callable_value(where):
            raise c.error("where: must be a function fn(center, normal) => bool")
        return m.with_material(name, lambda ctr, n: truthy(c.interp.call_value(where, [ctr, n], c.node)))
    return m.with_material(name)


def _transform(c, m):
    out = m
    if c.opt("scale") is not None:
        out = out.scaled(_v3(c, c.opt("scale"), "scale"))
    if c.opt("rot") is not None:
        out = out.rotated(_v3(c, c.opt("rot"), "rot"))
    if c.opt("pos") is not None:
        out = out.translated(_v3(c, c.opt("pos"), "pos"))
    return out


def _uv_box(m, scale):
    out = m.copy()
    for f in out.faces:
        n = out.face_normal(f)
        ax = max(range(3), key=lambda i: abs(n[i]))
        a1, a2 = [(1, 2), (0, 2), (0, 1)][ax]
        f.uvs = [(out.verts[i][a1] / scale, -out.verts[i][a2] / scale) for i in f.idx]
    return out


def _uv_planar(m, axis, scale):
    k = "xyz".index(axis)
    a1, a2 = [(1, 2), (0, 2), (0, 1)][k]
    out = m.copy()
    for f in out.faces:
        f.uvs = [(out.verts[i][a1] / scale, -out.verts[i][a2] / scale) for i in f.idx]
    return out


def _uv_cyl(m, axis):
    k = "xyz".index(axis)
    a1, a2 = [(1, 2), (0, 2), (0, 1)][k]
    mn, mx = m.bounds()
    h = (mx[k] - mn[k]) or 1.0
    cx, cy = (mn[a1] + mx[a1]) / 2, (mn[a2] + mx[a2]) / 2
    out = m.copy()
    for f in out.faces:
        us = []
        for i in f.idx:
            v = out.verts[i]
            us.append((math.atan2(v[a2] - cy, v[a1] - cx) / (2 * math.pi) + 0.5, 1 - (v[k] - mn[k]) / h))
        # fix wrap-around seam
        if max(u[0] for u in us) - min(u[0] for u in us) > 0.5:
            us = [(u[0] + 1.0 if u[0] < 0.5 else u[0], u[1]) for u in us]
        f.uvs = us
    return out


def _uv_sph(m):
    mn, mx = m.bounds()
    c = [(mn[k] + mx[k]) / 2 for k in range(3)]
    out = m.copy()
    for f in out.faces:
        us = []
        for i in f.idx:
            v = [out.verts[i][k] - c[k] for k in range(3)]
            l = math.sqrt(v[0] ** 2 + v[1] ** 2 + v[2] ** 2) or 1.0
            us.append((math.atan2(v[1], v[0]) / (2 * math.pi) + 0.5, math.acos(max(-1, min(1, v[2] / l))) / math.pi))
        if max(u[0] for u in us) - min(u[0] for u in us) > 0.5:
            us = [(u[0] + 1.0 if u[0] < 0.5 else u[0], u[1]) for u in us]
        f.uvs = us
    return out


def _uv_fit(m, rect):
    out = m.copy()
    allu = [u for f in out.faces if f.uvs for u in f.uvs]
    if not allu:
        return out
    u0, u1 = min(u[0] for u in allu), max(u[0] for u in allu)
    v0, v1 = min(u[1] for u in allu), max(u[1] for u in allu)
    du = (u1 - u0) or 1.0
    dv = (v1 - v0) or 1.0
    r = [float(x) for x in rect]
    for f in out.faces:
        if f.uvs:
            f.uvs = [(r[0] + (u[0] - u0) / du * (r[2] - r[0]), r[1] + (u[1] - v0) / dv * (r[3] - r[1])) for u in f.uvs]
    return out


# ----------------------------------------------------------------- geo namespace

def _seg(c, default=32):
    return int(c.opt("segments", default))


GEO = {}


def geo(name, doc):
    def deco(fn):
        GEO[name] = (_wrap(fn), doc)
        return fn
    return deco


@geo("box", "geo.box(min, max) - sharp box")
def g_box(c):
    a, b = _v3(c, c.arg(0, "min"), "min"), _v3(c, c.arg(1, "max"), "max")
    return B.box([min(a[k], b[k]) for k in range(3)], [max(a[k], b[k]) for k in range(3)])


@geo("rounded_box", "geo.rounded_box(min, max, radius: 1, segments: 3) - box with rounded edges")
def g_rbox(c):
    a, b = _v3(c, c.arg(0, "min"), "min"), _v3(c, c.arg(1, "max"), "max")
    return B.rounded_box([min(a[k], b[k]) for k in range(3)], [max(a[k], b[k]) for k in range(3)],
                         float(c.opt("radius", 1.0)), int(c.opt("segments", 3)))


@geo("cylinder", "geo.cylinder(base, radius, height, segments: 32, bevel: 0, bevel_segments: 2, radius2:, axis: \"z\", caps: true)")
def g_cyl(c):
    return B.cylinder(_v3(c, c.arg(0, "base"), "base"), float(c.arg(1, "radius", kind="num")), float(c.arg(2, "height", kind="num")),
                      _seg(c), float(c.opt("bevel", 0.0)), int(c.opt("bevel_segments", 2)), c.opt("radius2"), str(c.opt("axis", "z")),
                      truthy(c.opt("caps", True)))


@geo("cone", "geo.cone(base, radius, height, segments: 32, axis:)")
def g_cone(c):
    return B.cone(_v3(c, c.arg(0, "base"), "base"), float(c.arg(1, "radius", kind="num")), float(c.arg(2, "height", kind="num")),
                  _seg(c), str(c.opt("axis", "z")))


@geo("sphere", "geo.sphere(center, radius, segments: 32, rings: 16, scale: [1,1,1])")
def g_sphere(c):
    return B.sphere(_v3(c, c.arg(0, "center"), "center"), float(c.arg(1, "radius", kind="num")), _seg(c),
                    int(c.opt("rings", 16)), _v3(c, c.opt("scale", [1, 1, 1]), "scale"))


@geo("capsule", "geo.capsule(a, b, radius, radius2:, segments: 24, rings: 6) - rounded rod between two points")
def g_capsule(c):
    return B.capsule(_v3(c, c.arg(0, "a"), "a"), _v3(c, c.arg(1, "b"), "b"), float(c.arg(2, "radius", kind="num")),
                     int(c.opt("segments", 24)), int(c.opt("rings", 6)), c.opt("radius2"))


@geo("torus", "geo.torus(center, radius, thickness, segments: 32, sides: 12)")
def g_torus(c):
    return B.torus(_v3(c, c.arg(0, "center"), "center"), float(c.arg(1, "radius", kind="num")),
                   float(c.arg(2, "thickness", kind="num")), _seg(c), int(c.opt("sides", 12)))


@geo("tube", "geo.tube(base, outer, inner, height, segments: 32, bevel: 0, axis:)")
def g_tube(c):
    return B.tube(_v3(c, c.arg(0, "base"), "base"), float(c.arg(1, "outer", kind="num")), float(c.arg(2, "inner", kind="num")),
                  float(c.arg(3, "height", kind="num")), _seg(c), float(c.opt("bevel", 0.0)), str(c.opt("axis", "z")))


@geo("lathe", "geo.lathe([[radius, h], ...], segments: 32, axis: \"z\", base: [..], closed: false, angle: 360)")
def g_lathe(c):
    return B.lathe(_pts2(c, c.arg(0, "profile"), "profile"), _seg(c), str(c.opt("axis", "z")),
                   _v3(c, c.opt("base", [0, 0, 0]), "base"), truthy(c.opt("closed", False)), float(c.opt("angle", 360)),
                   float(c.opt("start", 0)))


@geo("extrude", "geo.extrude(shape2d, depth, bevel: 0, bevel_segments: 2, z: 0) - beveled extrusion along +Z")
def g_extrude(c):
    return B.extrude(_pts2(c, c.arg(0, "shape"), "shape"), float(c.arg(1, "depth", kind="num")), float(c.opt("bevel", 0.0)),
                     int(c.opt("bevel_segments", 2)), float(c.opt("z", 0.0)), truthy(c.opt("caps", True)))


@geo("sweep", "geo.sweep(shape2d, path3d, twist: 0, scale_end: 1, scales: [..], caps: true, closed: false)")
def g_sweep(c):
    sc = c.opt("scales")
    return B.sweep(_pts2(c, c.arg(0, "shape"), "shape"), _pts3(c, c.arg(1, "path"), "path"), float(c.opt("twist", 0.0)),
                   float(c.opt("scale_end", 1.0)), truthy(c.opt("caps", True)), truthy(c.opt("closed", False)),
                   [float(x) for x in sc] if sc else None)


@geo("loft", "geo.loft([[3D points ring], ...], caps: true) - skin between rings with equal point counts")
def g_loft(c):
    secs = c.arg(0, "sections", kind="list")
    return B.loft([_pts3(c, s, "section") for s in secs], truthy(c.opt("caps", True)))


@geo("grid", "geo.grid(width, height, nx: 1, ny: 1, center: [0,0,0]) - flat subdivided plane")
def g_grid(c):
    return B.grid(float(c.arg(0, "width", kind="num")), float(c.arg(1, "height", kind="num")), int(c.opt("nx", 1)),
                  int(c.opt("ny", 1)), _v3(c, c.opt("center", [0, 0, 0]), "center"))


@geo("circle2d", "geo.circle2d(r, n: 32) - 2D circle points")
def g_circle(c):
    return B.circle2d(float(c.arg(0, "r", kind="num")), int(c.arg(1, "n", 32)), float(c.opt("start", 0)))


@geo("ellipse2d", "geo.ellipse2d(rx, ry, n: 32)")
def g_ellipse(c):
    return B.ellipse2d(float(c.arg(0, "rx", kind="num")), float(c.arg(1, "ry", kind="num")), int(c.arg(2, "n", 32)))


@geo("rect2d", "geo.rect2d(w, h)")
def g_rect(c):
    return B.rect2d(float(c.arg(0, "w", kind="num")), float(c.arg(1, "h", kind="num")))


@geo("rounded_rect2d", "geo.rounded_rect2d(w, h, r, segments: 4)")
def g_rrect(c):
    return B.rounded_rect2d(float(c.arg(0, "w", kind="num")), float(c.arg(1, "h", kind="num")), float(c.arg(2, "r", kind="num")),
                            int(c.opt("segments", 4)))


@geo("spline", "geo.spline(points, n: 8, closed: false) - smooth Catmull-Rom curve through 2D or 3D points")
def g_spline(c):
    pts = c.arg(0, "points", kind="list")
    return B.catmull_rom([[float(x) for x in p] for p in pts], int(c.arg(1, "n", 8)), truthy(c.opt("closed", False)))


@geo("bezier", "geo.bezier(control_points, n: 16)")
def g_bezier(c):
    return B.bezier([[float(x) for x in p] for p in c.arg(0, "points", kind="list")], int(c.arg(1, "n", 16)))


@geo("offset2d", "geo.offset2d(shape2d, distance) - grow (+) or shrink (-) an outline")
def g_offset(c):
    return B.offset2d(B.ccw(_pts2(c, c.arg(0, "shape"), "shape")), float(c.arg(1, "distance", kind="num")))


@geo("resample", "geo.resample(path, n) - n evenly spaced points along a path")
def g_resample(c):
    return B.resample([[float(x) for x in p] for p in c.arg(0, "path", kind="list")], int(c.arg(1, "n", kind="num")))


@geo("merge", "geo.merge([meshes]) or geo.merge(a, b, ...)")
def g_merge(c):
    items = c.args[0] if len(c.args) == 1 and isinstance(c.args[0], list) else c.args
    if not items:
        raise c.error("nothing to merge")
    return _merge_all([_mesh(c, m) for m in items])


@geo("union", "geo.union(a, b) - boolean union")
def g_union(c):
    return csg.union(_mesh(c, c.arg(0, "a")), _mesh(c, c.arg(1, "b")))


@geo("subtract", "geo.subtract(a, b) - boolean difference (cut b out of a)")
def g_subtract(c):
    return csg.subtract(_mesh(c, c.arg(0, "a")), _mesh(c, c.arg(1, "b")))


@geo("intersect", "geo.intersect(a, b) - boolean intersection")
def g_intersect(c):
    return csg.intersect(_mesh(c, c.arg(0, "a")), _mesh(c, c.arg(1, "b")))


class GeoNamespace:
    xgs_type = "namespace"

    def xgs_getattr(self, name, node):
        f = GEO.get(name)
        if f is None:
            raise node.err("geo has no function '%s'" % name, hint="available: " + ", ".join(sorted(GEO)))
        return Builtin("geo." + name, f[0], f[1])

    def xgs_repr(self):
        return "<geo: %s>" % ", ".join(sorted(GEO))


GEO_NS = GeoNamespace()


# ----------------------------------------------------------------- model integration

def _model_ctx(c):
    m = _s(c).find("model")
    if m is None:
        raise c.error("must be used inside a model(\"name\") { ... } block")
    return m


def _materials(mdl):
    if not hasattr(mdl, "bake_materials"):
        mdl.bake_materials = {}
        mdl.bake_pending = []     # (BakeTri, submodel)
    return mdl.bake_materials


@api("material", 'material("name", "metal"|"painted"|"wood"|..., color: [r,g,b], ...) - a procedural material for add()/bake()')
def material_fn(c):
    mctx = _model_ctx(c)
    mdl = mctx.obj
    mats = _materials(mdl)
    name = c.arg(0, "name", kind="str")
    kind = c.arg(1, "kind", "solid")
    fn = None
    if callable_value(kind):
        fn = kind
        kind = "solid"
    kind = str(kind)
    if kind not in DEFAULTS:
        raise c.error("unknown material kind '%s' (%s)" % (kind, ", ".join(MATERIAL_KINDS)))
    params = {}
    c.used.update(c.kwargs.keys())
    for k, v in c.kwargs.items():
        if k in ("name", "kind", "flags", "fn"):
            continue
        if k in ("color", "dark", "metal", "blush") and v is not None:
            from ..img.texgen import parse_color
            v = parse_color(v)[:3]
        elif k == "colors":
            from ..img.texgen import parse_color
            v = [parse_color(x)[:3] for x in v]
        elif k == "light":
            continue
        params[k] = v
    flags = c.opt("flags", []) or []
    if isinstance(flags, str):
        flags = [flags]
    if c.opt("fn") is not None:
        fn = c.opt("fn")
    mats[name] = Material(name, kind, params, flags, fn)
    return name


def _emit_corner_normals(mesh):
    return mesh.corner_normals()


@api("add", "add(mesh, tex: \"texture\" or material:, bone:, uv_scale: 1) - put a mesh into the model")
def add_fn(c):
    from .model_api import current_submodel, resolve_texture, _find_bone
    s = _s(c)
    mctx = _model_ctx(c)
    mdl = mctx.obj
    mesh = _mesh(c, c.arg(0, "mesh"))
    mats = _materials(mdl)
    mdl.ensure_root_bone()
    bname = c.opt("bone") or s.attr("bone")
    bone = _find_bone(c, mdl, bname) if bname is not None else 0
    default_name = c.opt("material") or c.opt("tex") or c.opt("texture") or s.attr("tex")
    uv_scale = float(c.opt("uv_scale", 1.0))
    return add_mesh(c, mesh, bone, default_name, uv_scale)


def add_mesh(c, mesh, bone, default_name, uv_scale=1.0, local_matrix=None):
    """Emit a Mesh into the current submodel. local_matrix: extra transform applied first (bone space -> model)."""
    from .model_api import current_submodel, resolve_texture
    s = _s(c)
    mdl = _model_ctx(c).obj
    mats = _materials(mdl)
    if local_matrix is not None:
        mesh = mesh.matrix(local_matrix)
    cn = mesh.corner_normals()
    sub = current_submodel(c)
    tris_out = []
    for fi, tri, corners in mesh.triangles():
        f = mesh.faces[fi]
        name = f.mat or default_name
        pts = [mesh.verts[i] for i in tri]
        ns = [cn[fi][k] for k in corners]
        uvs = [f.uvs[k] for k in corners] if f.uvs else None
        tris_out.append((name, pts, ns, uvs))
    # apply the session transform (bone blocks, translate/rotate...)
    packed = [((p[0], n[0], (0, 0)), (p[1], n[1], (0, 0)), (p[2], n[2], (0, 0))) for (_, p, n, _) in tris_out]
    xf = s.transform_tris(packed)
    count = 0
    for (name, pts, ns, uvs), t in zip(tris_out, xf):
        P = [list(t[k][0]) for k in range(3)]
        Nn = [list(t[k][1]) for k in range(3)]
        if name is not None and name in mats:
            bt = BakeTri(P, Nn, name, bone)
            mdl.bake_pending.append((bt, sub))
            count += 1
            continue
        texname = resolve_texture(c, name)
        if uvs is None:
            img = mdl.textures[texname].image
            uvs = _auto_uv(P, img, uv_scale)
        mesh_t = sub.mesh_for(texname)
        mesh_t.tris.append(tuple(M.Vertex(P[k], Nn[k], tuple(uvs[k]), bone) for k in range(3)))
        count += 1
    return count


def _auto_uv(P, img, scale):
    n = [(P[1][1] - P[0][1]) * (P[2][2] - P[0][2]) - (P[1][2] - P[0][2]) * (P[2][1] - P[0][1]),
         (P[1][2] - P[0][2]) * (P[2][0] - P[0][0]) - (P[1][0] - P[0][0]) * (P[2][2] - P[0][2]),
         (P[1][0] - P[0][0]) * (P[2][1] - P[0][1]) - (P[1][1] - P[0][1]) * (P[2][0] - P[0][0])]
    ax = max(range(3), key=lambda i: abs(n[i]))
    a1, a2 = [(1, 2), (0, 2), (0, 1)][ax]
    return [(p[a1] / (img.w * scale), -p[a2] / (img.h * scale)) for p in P]


@api("bake", 'bake("atlas_name", size: 512, ao: 24, light: [0.35,0.3,0.88], fill: 0.62) - unwrap + paint all material() surfaces into textures')
def bake_fn(c):
    mctx = _model_ctx(c)
    mdl = mctx.obj
    return do_bake(mdl, str(c.arg(0, "name", mdl.name.split("/")[-1] + "_tex")), int(c.opt("size", c.arg(1, "size", 512))),
                   int(c.opt("ao", 24)), c.opt("light", [0.35, 0.3, 0.88]), float(c.opt("fill", 0.62)), c)


def do_bake(mdl, name, size, ao, light, fill, c=None):
    mats = _materials(mdl)
    pending = mdl.bake_pending
    if not pending:
        return []
    if size not in (64, 128, 256, 512, 1024):
        raise XGSRuntimeError("bake size must be 64, 128, 256, 512 (or 1024 - not recommended for GoldSrc)")
    groups = {}
    for bt, sub in pending:
        g = mats[bt.mat].group()
        groups.setdefault(g, []).append((bt, sub))
    names = []
    log = c.interp.out if c is not None else print
    custom = None
    if c is not None:
        def custom(mat, p, n, a, cv):
            from ..img.texgen import parse_color
            r = c.interp.call_value(mat.fn, [list(p), list(n), {"ao": a, "curv": cv}], c.node)
            return parse_color(r)[:3]
    for g, items in groups.items():
        tname = name if not g else (name[:48] + "_" + "_".join(x.lstrip("@")[:6] if x.startswith("@") else x[:2] for x in g))
        tris = [bt for bt, _ in items]
        img = run_bake(tris, mats, size, light=light, ao_rays=ao, fill=fill, log=log, custom=custom)
        flags = 0
        for f in g:
            flags |= M.TEXTURE_FLAGS.get(f, 0)
        mdl.textures[tname] = M.Texture(tname, img, flags)
        for bt, sub in items:
            mesh_t = sub.mesh_for(tname)
            mesh_t.tris.append(tuple(M.Vertex(bt.p[k], bt.n[k], tuple(bt.uv[k]), bt.bone) for k in range(3)))
        names.append(tname)
    mdl.bake_pending = []
    return names
