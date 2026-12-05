"""map() and everything inside it: brushes, rooms, stairs, entities, CS helpers."""

import math

from ..lang.nodes import truthy, to_vec
from ..mathx import m_transform, m_det3, v_norm, v_cross, v_sub, v_dot
from ..bsp.brush import Face, Brush, world_axes, face_axes, base_winding, _poly_normal
from ..bsp.mapdata import MapData, Entity, kv_string
from ..img.wad import check_texture_name
from .session import Ctx

API = {}
SHAPES = {}


def api(name, doc):
    def deco(fn):
        API[name] = (fn, doc)
        return fn
    return deco


def shape(name, doc):
    def deco(fn):
        SHAPES[name] = (fn, doc)
        return fn
    return deco


def _s(c):
    return c.interp.domain


def _v3(c, i, name, default=Ellipsis):
    v = c.arg(i, name, default)
    if v is None:
        return None
    return to_vec(v, 3, c, name)


TEXPROPS = ("tex", "texscale", "texshift", "texrot", "align", "collision")


class MapCtx(Ctx):
    kind = "map"

    def __init__(self, md):
        super().__init__(md, tex="XG_DEFAULT", texscale=None, align="world")

    def obj_add_texture(self, name, image, call):
        err = check_texture_name(name)
        if err:
            raise call.error(err)
        if image.w % 16 or image.h % 16:
            raise call.error("map textures must have sizes that are multiples of 16 (got %dx%d)" % (image.w, image.h))
        if image.w > 512 or image.h > 512:
            self.obj.warnings.append("texture '%s' is %dx%d - textures bigger than 512 can crash older GoldSrc builds" % (name, image.w, image.h))
        self.obj.textures[name] = image

    def set_prop(self, s, name, value, node):
        md = self.obj
        if name in TEXPROPS:
            self.attrs[name] = value
        elif name == "wad" or name == "wads":
            md.wads = list(value) if isinstance(value, list) else [x for x in str(value).split(";") if x]
        elif name in ("sky", "skyname"):
            md.world.kv["skyname"] = str(value)
        elif name == "output":
            md.output = str(value)
        elif name == "game":
            md.game = str(value)
        elif name in ("csg", "bsp", "vis", "rad"):
            md.compile_args[name] = str(value)
        elif name in ("classname", "mapversion"):
            raise node.err(".%s is set automatically" % name)
        else:
            md.world.kv[name] = kv_string(value)

    def get_prop(self, s, name, node):
        md = self.obj
        if name in TEXPROPS:
            return self.attrs.get(name)
        if name == "name":
            return md.name
        if name == "brushes":
            return len(md.world.brushes)
        if name == "entities":
            return len(md.entities)
        if name in md.world.kv:
            return md.world.kv[name]
        raise node.err("map has no property '.%s'" % name)


class EntityCtx(Ctx):
    kind = "entity"

    def __init__(self, ent):
        super().__init__(ent)

    def set_prop(self, s, name, value, node):
        if name in TEXPROPS:
            self.attrs[name] = value
            return
        if name == "classname":
            self.obj.classname = str(value)
            return
        self.obj.kv[name] = kv_string(value)

    def get_prop(self, s, name, node):
        if name in TEXPROPS:
            return self.attrs.get(name)
        if name == "classname":
            return self.obj.classname
        if name in self.obj.kv:
            return self.obj.kv[name]
        raise node.err("entity has no key '%s'" % name)


class GroupCtx(Ctx):
    """texture/alignment defaults for a group of brushes: group(tex: "X") { ... }"""
    kind = "group"
    transparent = True


def _map(c):
    m = _s(c).find("map")
    if m is None:
        raise c.error("must be used inside a map(\"name\") { ... } block")
    return m


# ---- texture choice per face ---------------------------------------------------------

def face_texture(c, normal, tag):
    s = _s(c)
    kw = c.kwargs
    c.used.update(("tex", "top", "bottom", "sides", "north", "south", "east", "west"))
    n = normal
    if tag in kw and tag not in ("top", "bottom") and isinstance(kw[tag], str):
        return kw[tag]
    if n[2] > 0.7:
        cands = ["top"]
    elif n[2] < -0.7:
        cands = ["bottom"]
    else:
        ax = abs(n[0]) >= abs(n[1])
        cands = [("east" if n[0] > 0 else "west") if ax else ("north" if n[1] > 0 else "south"), "sides"]
    if tag and tag not in cands:
        cands.insert(0, tag)
    for k in cands:
        if k in kw and isinstance(kw[k], str):          # 'sides: 8' on cylinders is a count, not a texture
            return kw[k]
    if kw.get("tex") is not None:
        return str(kw["tex"])
    return str(s.attr("tex", "XG_DEFAULT"))


def make_brush(c, polys, tags=None):
    """polys: list of face polygons (CCW from outside) in local coords -> transformed Brush."""
    s = _s(c)
    m = s.matrix()
    flip = m_det3(m) < 0
    sc = c.opt("texscale", s.attr("texscale"))
    if sc is None:
        su = sv = 1.0
    elif isinstance(sc, list):
        su, sv = float(sc[0]), float(sc[1])
    else:
        su = sv = float(sc)
    sh = c.opt("texshift", s.attr("texshift")) or [0, 0]
    rot = float(c.opt("texrot", s.attr("texrot")) or 0)
    align = str(c.opt("align", s.attr("align", "world")))
    faces = []
    for i, poly in enumerate(polys):
        pts = [m_transform(m, p) for p in poly]
        if flip:
            pts.reverse()
        try:
            f = Face(pts, "BLACK", su, sv, float(sh[0]), float(sh[1]), rot)
        except ValueError:
            continue
        tag = tags[i] if tags else None
        if isinstance(tag, tuple):
            f.tex = tag[1]
        else:
            f.tex = face_texture(c, f.normal, tag)
        if align == "face":
            f.uaxis, f.vaxis = face_axes(f.normal)
        else:
            f.uaxis, f.vaxis = world_axes(f.normal)
        if rot:
            f.uaxis, f.vaxis = _rotate_axes(f.uaxis, f.vaxis, f.normal, rot)
        faces.append(f)
    b = Brush(faces, (c.node.file, c.node.line))
    probs = b.compute_windings()
    if probs and any("no volume" in p for p in probs):
        raise c.error("this brush has no volume (check that min < max and sizes are not zero)")
    b.drop_unused_faces()
    col = c.opt("collision", s.attr("collision"))       # true (exact) | false (walk through) | "box"
    if col is not None:
        if str(col) == "box":
            b.flags.add("clipbox")
        elif not truthy(col):
            b.flags.add("nonsolid")
    target = s.find("entity")
    if target is not None:
        target.obj.brushes.append(b)
    else:
        _map(c).obj.world.brushes.append(b)
    for f in b.faces:
        err = check_texture_name(f.tex)
        if err:
            raise c.error(err)
    return b


def _rotate_axes(u, v, n, deg):
    a = math.radians(deg)
    ca, sa = math.cos(a), math.sin(a)
    nu = [u[k] * ca + v[k] * sa for k in range(3)]
    nv = [-u[k] * sa + v[k] * ca for k in range(3)]
    return nu, nv


# ---- polygon builders -------------------------------------------------------------------

def box_polys(mn, mx):
    x0, y0, z0 = mn
    x1, y1, z1 = mx
    return [
        [[x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1]],   # top (+z)
        [[x0, y0, z0], [x0, y1, z0], [x1, y1, z0], [x1, y0, z0]],   # bottom
        [[x1, y0, z0], [x1, y1, z0], [x1, y1, z1], [x1, y0, z1]],   # +x
        [[x0, y0, z0], [x0, y0, z1], [x0, y1, z1], [x0, y1, z0]],   # -x
        [[x0, y1, z0], [x0, y1, z1], [x1, y1, z1], [x1, y1, z0]],   # +y
        [[x0, y0, z0], [x1, y0, z0], [x1, y0, z1], [x0, y0, z1]],   # -y
    ], ["top", "bottom", None, None, None, None]


def prism_polys(ring_bottom, ring_top):
    """ring_*: lists of points counter-clockwise seen from +Z (top)."""
    n = len(ring_bottom)
    polys = [list(ring_top), list(reversed(ring_bottom))]
    tags = ["top", "bottom"]
    for i in range(n):
        j = (i + 1) % n
        polys.append([ring_bottom[i], ring_bottom[j], ring_top[j], ring_top[i]])
        tags.append(None)
    return polys, tags


def ngon(center, radius, sides, z, start=None, rx=None, ry=None):
    sides = max(3, int(sides))
    if start is None:
        start = 180.0 / sides  # flat side facing +x/-y like Hammer
    rx = radius if rx is None else rx
    ry = radius if ry is None else ry
    pts = []
    for i in range(sides):
        a = math.radians(start + 360.0 * i / sides)
        x = center[0] + math.cos(a) * rx
        y = center[1] + math.sin(a) * ry
        pts.append([round(x, 3), round(y, 3), z])
    return pts


def _sorted_box(c, i0=0, i1=1):
    a = _v3(c, i0, "min")
    b = _v3(c, i1, "max")
    mn = [min(a[k], b[k]) for k in range(3)]
    mx = [max(a[k], b[k]) for k in range(3)]
    for k in range(3):
        if mx[k] - mn[k] < 1:
            raise c.error("brush is thinner than 1 unit on the %s axis (min %g, max %g)" % ("xyz"[k], mn[k], mx[k]))
    return mn, mx


# ---- map / structure -----------------------------------------------------------------------

@api("map", 'map("de_name") { ... } - build a map (.map -> .bsp).  map(list, fn) still maps a list')
def map_fn(c):
    if c.args and isinstance(c.args[0], list):
        # map(list, fn) - the list helper from the core library
        from ..lang.stdlib import LIB
        return LIB["map"][0](c)
    s = _s(c)
    if s.find("model", "map") is not None:
        raise c.error("map() cannot be nested inside another model() or map()")
    name = c.arg(0, "name", kind="str")
    md = MapData(name)
    md.source = (c.node.file, c.node.line)
    md.wads = list(c.opt("wad", c.opt("wads", [])) or [])
    if isinstance(md.wads, str):
        md.wads = [md.wads]
    ctx = MapCtx(md)
    if c.opt("tex"):
        ctx.attrs["tex"] = str(c.opt("tex"))
    if c.opt("sky"):
        md.world.kv["skyname"] = str(c.opt("sky"))
    s.run_in(ctx, c)
    s.maps.append(md)
    return name


@api("detail", 'detail(solid: true, masked: false, key: value...) { brushes } - decoration as its own brush entity (func_wall, or func_illusionary with solid: false) - keeps the world BSP small; masked: true shows {TEXTURE see-through pixels (fences, plants, grates)')
def detail_fn(c):
    if c.block is None:
        raise c.error("detail() needs a { block } of brushes")
    solid = truthy(c.opt("solid", True))
    kv = _entity_kv(c, skip=("solid", "masked"))
    if truthy(c.opt("masked", False)):
        kv.setdefault("rendermode", "4")
        kv.setdefault("renderamt", "255")
    e = add_entity(c, "func_wall" if solid else "func_illusionary", kv)
    if not e.brushes:
        _map(c).obj.entities.remove(e)
    return 0


@api("group", 'group(tex: "NAME", texscale: 0.5, align: "face", collision: true|false|"box") { brushes } - shared texture/collision settings')
def group_fn(c):
    s = _s(c)
    _map(c)
    attrs = {}
    c.used.update(TEXPROPS)
    for k in TEXPROPS:
        if k in c.kwargs:
            attrs[k] = c.kwargs[k]
    for k in ("top", "bottom", "sides"):
        if k in c.kwargs:
            raise c.error("group() only takes tex/texscale/texshift/texrot/align - put %s: on the brushes" % k)
    s.run_in(GroupCtx(None, **attrs), c)


def _entity_kv(c, skip=()):
    kv = {}
    c.used.update(c.kwargs.keys())
    for k, v in c.kwargs.items():
        if k in skip or k in TEXPROPS or k in ("top", "bottom", "sides", "north", "south", "east", "west"):
            continue
        kv[k] = kv_string(v)
    return kv


def add_entity(c, classname, kv, origin=None):
    s = _s(c)
    md = _map(c).obj
    if s.find("entity") is not None:
        raise c.error("entities cannot be nested inside other entities")
    e = Entity(classname, kv, (c.node.file, c.node.line))
    if origin is not None:
        o = m_transform(s.matrix(), origin)
        e.kv["origin"] = kv_string([round(x, 2) for x in o])
    md.entities.append(e)
    if c.block is not None:
        s.run_in(EntityCtx(e), c)
    return e


@api("entity", 'entity("classname", origin: [x,y,z], key: value, ...) { brushes for brush entities }')
def entity_fn(c):
    cls = c.arg(0, "classname", kind="str")
    origin = c.opt("origin")
    kv = _entity_kv(c, skip=("origin",))
    e = add_entity(c, cls, kv, to_vec(origin, 3, c, "origin") if origin is not None else None)
    if c.block is not None and not e.brushes and origin is None:
        e.source = (c.node.file, c.node.line)
    return len(_map(c).obj.entities) - 1


def _point(c, cls, origin_idx=0, extra=None, skip=()):
    origin = _v3(c, origin_idx, "origin")
    kv = _entity_kv(c, skip=("origin", "angle") + tuple(skip))
    if extra:
        for k, v in extra.items():
            kv.setdefault(k, kv_string(v))
    if c.opt("angle") is not None:
        kv["angle"] = kv_string(c.opt("angle"))
    return add_entity(c, cls, kv, origin)


@api("light", "light(origin, brightness = 300, color = [255,255,240]) - point light (extra keys allowed, e.g. style: 1)")
def light_fn(c):
    br = c.arg(1, "brightness", 300, kind="num")
    col = c.arg(2, "color", [255, 255, 240])
    col = to_vec(col, 3, c, "color")
    return _point(c, "light", 0, {"_light": "%d %d %d %d" % (col[0], col[1], col[2], br)}, skip=("color", "brightness"))


@api("texlight", 'texlight("TEXNAME", color: [255,230,180], brightness: 120, spacing: 96) - every face with this texture glows (lamps, screens, windows)')
def texlight_fn(c):
    md = _map(c).obj
    name = c.arg(0, "texture", kind="str")
    col = to_vec(c.opt("color", [255, 230, 180]), 3, c, "color")
    if not hasattr(md, "texlights"):
        md.texlights = {}
    md.texlights[name.upper()] = (col, float(c.opt("brightness", 120)), max(16.0, float(c.opt("spacing", 96))))


@api("spotlight", "spotlight(origin, target_angles [pitch,yaw,0], brightness: 400, cone: 30, cone2: 45, color:)")
def spotlight_fn(c):
    col = to_vec(c.opt("color", [255, 255, 240]), 3, c, "color")
    ang = to_vec(c.arg(1, "angles"), 3, c, "angles")
    br = c.opt("brightness", 400)
    return _point(c, "light_spot", 0, {
        "_light": "%d %d %d %d" % (col[0], col[1], col[2], br), "angles": "%g %g %g" % tuple(ang),
        "pitch": "%g" % ang[0], "_cone": c.opt("cone", 30), "_cone2": c.opt("cone2", 45)},
        skip=("color", "brightness", "cone", "cone2", "angles"))


@api("sun", "sun(angles: [-60, 45, 0], brightness: 250, color: [255,240,220], ambient: [40,40,50]) - light_environment")
def sun_fn(c):
    col = to_vec(c.opt("color", [255, 240, 220]), 3, c, "color")
    ang = to_vec(c.opt("angles", [-60, 45, 0]), 3, c, "angles")
    br = c.opt("brightness", 250)
    kv = {"_light": "%d %d %d %d" % (col[0], col[1], col[2], br), "angles": "0 %g 0" % ang[1], "pitch": "%g" % ang[0]}
    amb = c.opt("ambient")
    if amb is not None:
        a = to_vec(amb, 3, c, "ambient")
        kv["_diffuse_light"] = "%d %d %d %d" % (a[0], a[1], a[2], max(1, int(br * 0.3)))
    origin = c.arg(0, "origin", [0, 0, 0])
    return add_entity(c, "light_environment", kv, to_vec(origin, 3, c, "origin"))


@api("spawn_t", "spawn_t(origin, angle: 0) - terrorist spawn (info_player_deathmatch)")
def spawn_t(c):
    return _point(c, "info_player_deathmatch")


@api("spawn_ct", "spawn_ct(origin, angle: 0) - counter-terrorist spawn (info_player_start)")
def spawn_ct(c):
    return _point(c, "info_player_start")


@api("spawn_grid", 'spawn_grid("t"|"ct", center, count: 10, spacing: 64, angle: 0) - many spawns in a grid')
def spawn_grid(c):
    team = str(c.arg(0, "team")).lower()
    cls = {"t": "info_player_deathmatch", "ct": "info_player_start"}.get(team)
    if cls is None:
        raise c.error('team must be "t" or "ct"')
    ctr = _v3(c, 1, "center")
    n = int(c.opt("count", 10))
    sp = float(c.opt("spacing", 64))
    cols = int(math.ceil(math.sqrt(n)))
    rows = int(math.ceil(n / float(cols)))
    ang = c.opt("angle", 0)
    for i in range(n):
        x = ctr[0] + (i % cols - (cols - 1) / 2.0) * sp
        y = ctr[1] + (i // cols - (rows - 1) / 2.0) * sp
        add_entity(c, cls, {"angle": kv_string(ang)}, [x, y, ctr[2]])
    return n


def _trigger_brush_entity(c, cls, kv, tex="AAATRIGGER"):
    mn, mx = _sorted_box(c)
    s = _s(c)
    e = add_entity(c, cls, kv)
    s.push(EntityCtx(e))
    try:
        saved = dict(c.kwargs)
        c.kwargs.clear()
        c.kwargs["tex"] = tex
        polys, tags = box_polys(mn, mx)
        make_brush(c, polys, tags)
        c.kwargs.clear()
        c.kwargs.update(saved)
    finally:
        s.pop()
    return e


@api("buyzone", 'buyzone(min, max, team: "ct"|"t"|"all") - func_buyzone')
def buyzone(c):
    team = str(c.opt("team", "all")).lower()
    kv = {}
    if team in ("ct", "2"):
        kv["team"] = "2"
    elif team in ("t", "1"):
        kv["team"] = "1"
    return _trigger_brush_entity(c, "func_buyzone", kv)


@api("bombsite", "bombsite(min, max) - func_bomb_target (plant zone)")
def bombsite(c):
    return _trigger_brush_entity(c, "func_bomb_target", {})


@api("rescue_zone", "rescue_zone(min, max) - func_hostage_rescue")
def rescue_zone(c):
    return _trigger_brush_entity(c, "func_hostage_rescue", {})


@api("hostage", 'hostage(origin, angle: 0, model: "models/scientist.mdl") - hostage_entity')
def hostage(c):
    return _point(c, "hostage_entity")


@api("escape_zone", "escape_zone(min, max) - func_escapezone (es_ maps)")
def escape_zone(c):
    return _trigger_brush_entity(c, "func_escapezone", {})


@api("vip_zone", "vip_zone(min, max) - func_vip_safetyzone (as_ maps)")
def vip_zone(c):
    return _trigger_brush_entity(c, "func_vip_safetyzone", {})


@api("trigger", 'trigger("trigger_hurt", min, max, key: value...) - any trigger brush entity')
def trigger(c):
    cls = c.arg(0, "classname", kind="str")
    a, b = _v3(c, 1, "min"), _v3(c, 2, "max")
    c.args[:] = [a, b]
    return _trigger_brush_entity(c, cls, _entity_kv(c))


@api("hurt_zone", "hurt_zone(min, max, damage: 10) - trigger_hurt")
def hurt_zone(c):
    return _trigger_brush_entity(c, "trigger_hurt", {"dmg": kv_string(c.opt("damage", 10)), "damagetype": "0"})


@api("teleport", 'teleport(min, max, dest: [x,y,z], angle: 0, name: "tp1") - trigger_teleport + destination')
def teleport(c):
    name = str(c.opt("name", "xg_tp_%d" % len(_map(c).obj.entities)))
    dest = to_vec(c.opt("dest"), 3, c, "dest") if c.opt("dest") is not None else None
    if dest is None:
        raise c.error("needs dest: [x, y, z]")
    _trigger_brush_entity(c, "trigger_teleport", {"target": name})
    add_entity(c, "info_teleport_destination", {"targetname": name, "angles": "0 %s 0" % kv_string(c.opt("angle", 0))}, dest)


@api("ladder", 'ladder(min, max, tex: "LADDER" visual texture on a separate brush) - func_ladder volume')
def ladder(c):
    return _trigger_brush_entity(c, "func_ladder", {}, tex=str(c.opt("tex", "AAATRIGGER")))


@api("water", 'water(min, max, tex: "!WATERBLUE") - func_water volume (texture must start with !)')
def water(c):
    tex = str(c.opt("tex", "!WATERBLUE"))
    mn, mx = _sorted_box(c)
    s = _s(c)
    e = add_entity(c, "func_water", {"skin": "-3", "WaveHeight": kv_string(c.opt("waves", 0))})
    s.push(EntityCtx(e))
    try:
        polys, tags = box_polys(mn, mx)
        saved = dict(c.kwargs)
        c.kwargs.clear()
        c.kwargs["tex"] = tex
        make_brush(c, polys, tags)
        c.kwargs.update(saved)
    finally:
        s.pop()
    return e


@api("armoury", 'armoury(origin, item: "ak47"|number, count: 1) - armoury_entity weapon pickup')
def armoury(c):
    items = {"mp5": 0, "mp5navy": 0, "tmp": 1, "p90": 2, "mac10": 3, "ak47": 4, "sg552": 5, "m4a1": 6, "aug": 7,
             "scout": 8, "g3sg1": 9, "awp": 10, "m3": 11, "xm1014": 12, "m249": 13, "flashbang": 14,
             "hegrenade": 15, "kevlar": 16, "assaultsuit": 17, "smokegrenade": 18}
    it = c.opt("item", "ak47")
    if isinstance(it, str):
        if it.lower() not in items:
            raise c.error("unknown item '%s' (%s)" % (it, ", ".join(items)))
        it = items[it.lower()]
    return _point(c, "armoury_entity", 0, {"item": int(it), "count": c.opt("count", 1)}, skip=("item",))


@api("prop", 'prop(origin, model: "models/xxx.mdl", angles: [0,0,0], sequence: 0, scale: 1) - cycler_sprite/env_model style decoration')
def prop(c):
    mdl = c.opt("model")
    if not mdl:
        raise c.error("needs model: \"models/name.mdl\"")
    ang = to_vec(c.opt("angles", [0, 0, 0]), 3, c, "angles")
    kv = {"model": str(mdl), "angles": "%g %g %g" % tuple(ang), "sequence": kv_string(c.opt("sequence", 0)),
          "framerate": kv_string(c.opt("framerate", 1)), "renderamt": "255"}
    if c.opt("scale") is not None:
        kv["scale"] = kv_string(c.opt("scale"))
    return add_entity(c, str(c.opt("classname", "cycler_sprite")), kv, _v3(c, 0, "origin"))


@api("sound", 'sound(origin, "ambience/wind1.wav", volume: 10, radius: "medium") - ambient_generic looping sound')
def sound(c):
    rad = {"everywhere": 1, "small": 2, "medium": 4, "large": 8}.get(str(c.opt("radius", "medium")), 4)
    flags = rad
    return add_entity(c, "ambient_generic", {"message": c.arg(1, "file", kind="str"),
                                             "health": kv_string(c.opt("volume", 10)), "spawnflags": str(flags),
                                             "pitch": "100", "pitchstart": "100"}, _v3(c, 0, "origin"))


@api("map_params", 'map_params(buying: "all"|"ct"|"t"|"none", bomb_radius: 500) - info_map_parameters')
def map_params(c):
    b = {"all": 0, "ct": 1, "t": 2, "none": 3}.get(str(c.opt("buying", "all")).lower(), 0)
    return add_entity(c, "info_map_parameters", {"buying": str(b), "bombradius": kv_string(c.opt("bomb_radius", 500))},
                      to_vec(c.arg(0, "origin", [0, 0, 0]), 3, c, "origin"))


@api("origin_brush", "origin_brush(center, size: 16) - ORIGIN brush (rotation center for doors/rotating)")
def origin_brush(c):
    if _s(c).find("entity") is None:
        raise c.error("origin_brush() must be inside a brush entity block")
    ctr = _v3(c, 0, "center")
    h = float(c.opt("size", 16)) / 2
    polys, tags = box_polys([ctr[0] - h, ctr[1] - h, ctr[2] - h], [ctr[0] + h, ctr[1] + h, ctr[2] + h])
    saved = dict(c.kwargs)
    c.kwargs.clear()
    c.kwargs["tex"] = "ORIGIN"
    make_brush(c, polys, tags)
    c.kwargs.update(saved)


# ---- brush shapes --------------------------------------------------------------------------

@shape("box", 'box(min, max, tex: "NAME", top:, bottom:, sides:, north/south/east/west:) - solid block')
def b_box(c):
    mn, mx = _sorted_box(c)
    polys, tags = box_polys(mn, mx)
    make_brush(c, polys, tags)


@shape("cube", "cube(center, size) - block around a center (size = number or [x,y,z])")
def b_cube(c):
    ctr = _v3(c, 0, "center")
    size = to_vec(c.arg(1, "size"), 3, c, "size")
    mn = [ctr[k] - size[k] / 2.0 for k in range(3)]
    mx = [ctr[k] + size[k] / 2.0 for k in range(3)]
    polys, tags = box_polys(mn, mx)
    make_brush(c, polys, tags)


@shape("hollow", 'hollow(min, max, thickness: 16, tex:, floor:, ceiling:, walls:, open: ["top"]) - room with 6 wall brushes')
def b_hollow(c):
    mn, mx = _sorted_box(c)
    t = float(c.opt("thickness", 16))
    opens = c.opt("open", [])
    if isinstance(opens, str):
        opens = [opens]
    x0, y0, z0 = mn
    x1, y1, z1 = mx
    if min(x1 - x0, y1 - y0, z1 - z0) <= 2 * t:
        raise c.error("room is too small for wall thickness %g" % t)
    walls = {
        "bottom": ([x0, y0, z0], [x1, y1, z0 + t], c.opt("floor")),
        "top": ([x0, y0, z1 - t], [x1, y1, z1], c.opt("ceiling")),
        "west": ([x0, y0 + t, z0 + t], [x0 + t, y1 - t, z1 - t], c.opt("walls")),
        "east": ([x1 - t, y0 + t, z0 + t], [x1, y1 - t, z1 - t], c.opt("walls")),
        "south": ([x0, y0, z0 + t], [x1, y0 + t, z1 - t], c.opt("walls")),
        "north": ([x0, y1 - t, z0 + t], [x1, y1, z1 - t], c.opt("walls")),
    }
    saved = dict(c.kwargs)
    for name, (a, b, tex) in walls.items():
        if name in opens:
            continue
        c.kwargs.clear()
        if "tex" in saved:
            c.kwargs["tex"] = saved["tex"]
        if tex is not None:
            c.kwargs["tex"] = tex
        for k in TEXPROPS[1:]:
            if k in saved:
                c.kwargs[k] = saved[k]
        polys, tags = box_polys(a, b)
        make_brush(c, polys, tags)
    c.kwargs.clear()
    c.kwargs.update(saved)


@shape("cylinder", 'cylinder(base, radius, height, sides: 12, radius2:, axis: "z") - n-sided column (one brush)')
def b_cylinder(c):
    base = _v3(c, 0, "base")
    r = c.arg(1, "radius", kind="num")
    h = c.arg(2, "height", kind="num")
    sides = _count(c, 12)
    r2 = c.opt("radius2")
    if sides > 64:
        raise c.error("too many sides (max 64 per brush)")
    if r2 is not None and float(r2) <= 0:
        return b_cone(c)
    bot = ngon(base, r, sides, base[2])
    top = ngon(base, float(r2) if r2 is not None else r, sides, base[2] + h)
    polys, tags = prism_polys(bot, top)
    with_axis(c, polys, tags, base)


def _count(c, default):
    """sides: can be a number (how many sides) or a string (texture for the sides)."""
    v = c.opt("sides")
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return int(v)
    return int(c.opt("segments", default))


def with_axis(c, polys, tags, base):
    axis = str(c.opt("axis", "z"))
    if axis == "z":
        make_brush(c, polys, tags)
        return
    from ..mathx import m_from_trs
    from .session import TransformCtx
    from ..mathx import m_concat
    ang = [0, 90, 0] if axis == "x" else [-90, 0, 0]
    t1 = m_from_trs(translate=base)
    t2 = m_from_trs(translate=[-base[0], -base[1], -base[2]])
    m = m_concat(m_concat(t1, m_from_trs(rotate=ang)), t2)
    s = _s(c)
    s.push(TransformCtx(m))
    try:
        make_brush(c, polys, tags)
    finally:
        s.pop()


@shape("cone", 'cone(base, radius, height, sides: 12) - pointed cone (one brush)')
def b_cone(c):
    base = _v3(c, 0, "base")
    r = c.arg(1, "radius", kind="num")
    h = c.arg(2, "height", kind="num")
    sides = _count(c, 12)
    bot = ngon(base, r, sides, base[2])
    apex = [base[0], base[1], base[2] + h]
    polys = [list(reversed(bot))]
    tags = ["bottom"]
    for i in range(len(bot)):
        polys.append([bot[i], bot[(i + 1) % len(bot)], apex])
        tags.append(None)
    with_axis(c, polys, tags, base)


@shape("pyramid", "pyramid(min, max) - four-sided pyramid filling a box")
def b_pyramid(c):
    mn, mx = _sorted_box(c)
    bot = [[mn[0], mn[1], mn[2]], [mx[0], mn[1], mn[2]], [mx[0], mx[1], mn[2]], [mn[0], mx[1], mn[2]]]
    apex = [(mn[0] + mx[0]) / 2, (mn[1] + mx[1]) / 2, mx[2]]
    polys = [list(reversed(bot))]
    tags = ["bottom"]
    for i in range(4):
        polys.append([bot[i], bot[(i + 1) % 4], apex])
        tags.append(None)
    make_brush(c, polys, tags)


@shape("wedge", 'wedge(min, max, dir: "+x") - ramp rising toward dir ("+x","-x","+y","-y")')
def b_wedge(c):
    mn, mx = _sorted_box(c)
    d = str(c.opt("dir", c.arg(2, "dir", "+x")))
    x0, y0, z0 = mn
    x1, y1, z1 = mx
    # profile rising toward +x
    pts_lo = {"a": [x0, y0, z0], "b": [x1, y0, z0], "c": [x1, y1, z0], "d": [x0, y1, z0]}
    if d == "+x":
        top = [[x1, y0, z1], [x1, y1, z1]]
        polys = [
            [[x0, y0, z0], [x0, y1, z0], [x1, y1, z0], [x1, y0, z0]],  # bottom
            [[x1, y0, z0], [x1, y1, z0], [x1, y1, z1], [x1, y0, z1]],  # high wall +x
            [[x0, y0, z0], [x1, y0, z0], [x1, y0, z1]],                # -y side
            [[x0, y1, z0], [x1, y1, z1], [x1, y1, z0]],                # +y side
            [[x0, y0, z0], [x1, y0, z1], [x1, y1, z1], [x0, y1, z0]],  # slope
        ]
        tags = ["bottom", None, None, None, "top"]
        make_brush(c, polys, tags)
        return
    rot = {"-x": 180, "+y": 90, "-y": -90}.get(d)
    if rot is None:
        raise c.error('dir must be "+x", "-x", "+y" or "-y"')
    from ..mathx import m_from_trs, m_concat
    from .session import TransformCtx
    ctr = [(x0 + x1) / 2, (y0 + y1) / 2, 0]
    # build an equivalent +x wedge in a rotated frame around the center
    hx, hy = (x1 - x0) / 2, (y1 - y0) / 2
    if d in ("+y", "-y"):
        hx, hy = hy, hx
    lmn = [ctr[0] - hx, ctr[1] - hy, z0]
    lmx = [ctr[0] + hx, ctr[1] + hy, z1]
    m = m_concat(m_concat(m_from_trs(translate=ctr), m_from_trs(rotate=[0, 0, rot])), m_from_trs(translate=[-ctr[0], -ctr[1], 0]))
    s = _s(c)
    s.push(TransformCtx(m))
    try:
        saved_args = list(c.args)
        c.args[:] = [lmn, lmx]
        saved_dir = c.kwargs.pop("dir", None)
        b_wedge(c)
        c.args[:] = saved_args
        if saved_dir is not None:
            c.kwargs["dir"] = saved_dir
    finally:
        s.pop()


@shape("ramp", 'ramp(min, max, dir: "+x") - same as wedge()')
def b_ramp(c):
    b_wedge(c)


@shape("sphere", "sphere(center, radius, segments: 12, rings: 6) - one convex brush")
def b_sphere(c):
    ctr = _v3(c, 0, "center")
    r = c.arg(1, "radius", kind="num")
    seg = max(4, int(c.opt("segments", 12)))
    rings = max(3, int(c.opt("rings", 6)))
    if seg * rings > 160:
        raise c.error("sphere has too many faces for one brush (segments*rings must be <= 160)")

    def pt(i, j):
        lat = math.pi * j / rings
        lon = 2 * math.pi * i / seg
        return [ctr[0] + r * math.sin(lat) * math.cos(lon), ctr[1] + r * math.sin(lat) * math.sin(lon), ctr[2] + r * math.cos(lat)]
    polys, tags = [], []
    for j in range(rings):
        for i in range(seg):
            a, b, cc, d = pt(i, j), pt(i, j + 1), pt(i + 1, j + 1), pt(i + 1, j)
            if j == 0:
                polys.append([a, b, cc])
            elif j == rings - 1:
                polys.append([a, b, d])
            else:
                polys.append([a, b, cc, d])
            tags.append(None)
    make_brush(c, polys, tags)


def _ring_segment_polys(ctr, r_in, r_out, a0, a1, z0, z1):
    """Convex segment of a ring between angles a0..a1 (degrees), around Z."""
    def p(r, a, z):
        return [ctr[0] + r * math.cos(math.radians(a)), ctr[1] + r * math.sin(math.radians(a)), z]
    bot = [p(r_in, a0, z0), p(r_out, a0, z0), p(r_out, a1, z0), p(r_in, a1, z0)]
    top = [p(r_in, a0, z1), p(r_out, a0, z1), p(r_out, a1, z1), p(r_in, a1, z1)]
    return prism_polys(bot, top)


@shape("ring", "ring(center, inner, outer, height, segments: 16, start: 0, angle: 360) - hollow tube made of brushes")
def b_ring(c):
    ctr = _v3(c, 0, "center")
    ri, ro = c.arg(1, "inner", kind="num"), c.arg(2, "outer", kind="num")
    h = c.arg(3, "height", kind="num")
    n = int(c.opt("segments", 16))
    a0 = float(c.opt("start", 0))
    ang = float(c.opt("angle", 360))
    if ri >= ro:
        raise c.error("inner radius must be smaller than outer")
    for i in range(n):
        polys, tags = _ring_segment_polys(ctr, ri, ro, a0 + ang * i / n, a0 + ang * (i + 1) / n, ctr[2], ctr[2] + h)
        make_brush(c, polys, tags)


@shape("arch", 'arch(center, width, height, thickness, depth, segments: 8, axis: "x") - arched doorway top (half ring of brushes)')
def b_arch(c):
    ctr = _v3(c, 0, "center")
    w = c.arg(1, "width", kind="num")
    h = c.arg(2, "height", kind="num")
    t = c.arg(3, "thickness", kind="num")
    depth = c.arg(4, "depth", kind="num")
    n = int(c.opt("segments", 8))
    rx = w / 2.0
    axis = str(c.opt("axis", "x"))
    for i in range(n):
        a0 = math.pi * i / n
        a1 = math.pi * (i + 1) / n

        def P(a, r_add, d):
            x = math.cos(a) * (rx + r_add)
            z = math.sin(a) * (h + r_add)
            if axis == "x":
                return [ctr[0] + x, ctr[1] + d, ctr[2] + z]
            return [ctr[0] + d, ctr[1] + x, ctr[2] + z]
        hd = depth / 2.0
        f = [P(a0, 0, -hd), P(a0, t, -hd), P(a1, t, -hd), P(a1, 0, -hd)]
        b = [P(a0, 0, hd), P(a0, t, hd), P(a1, t, hd), P(a1, 0, hd)]
        polys = [list(reversed(f)) if axis == "x" else f, b if axis == "x" else list(reversed(b))]
        tags = [None, None]
        for k in range(4):
            q = [f[k], f[(k + 1) % 4], b[(k + 1) % 4], b[k]]
            polys.append(q if axis == "x" else list(reversed(q)))
            tags.append(None)
        _orient_and_make(c, polys, tags)


def _orient_and_make(c, polys, tags):
    """Make sure every polygon faces away from the brush center, then build."""
    pts = [p for poly in polys for p in poly]
    cen = [sum(p[k] for p in pts) / len(pts) for k in range(3)]
    fixed = []
    for poly in polys:
        n = _poly_normal(poly)
        if n is None:
            continue
        pc = [sum(p[k] for p in poly) / len(poly) for k in range(3)]
        if v_dot(n, v_sub(pc, cen)) < 0:
            poly = list(reversed(poly))
        fixed.append(poly)
    make_brush(c, fixed, None if len(fixed) != len(polys) else tags)


@shape("stairs", 'stairs(start, steps: 8, width: 128, rise: 16, run: 24, dir: "+x", solid: true) - staircase of brushes')
def b_stairs(c):
    st = _v3(c, 0, "start")
    n = int(c.opt("steps", 8))
    w = float(c.opt("width", 128))
    rise = float(c.opt("rise", 16))
    run = float(c.opt("run", 24))
    d = str(c.opt("dir", "+x"))
    solid = truthy(c.opt("solid", True))
    if rise > 18:
        _map(c).obj.warnings.append("stairs rise %g > 18: players cannot walk up steps higher than 18 units" % rise)
    saved = dict(c.kwargs)
    for i in range(n):
        z0 = st[2] + (0 if solid else i * rise)
        z1 = st[2] + (i + 1) * rise
        a = i * run
        b = (i + 1) * run
        if d == "+x":
            mn, mx = [st[0] + a, st[1], z0], [st[0] + b, st[1] + w, z1]
        elif d == "-x":
            mn, mx = [st[0] - b, st[1], z0], [st[0] - a, st[1] + w, z1]
        elif d == "+y":
            mn, mx = [st[0], st[1] + a, z0], [st[0] + w, st[1] + b, z1]
        elif d == "-y":
            mn, mx = [st[0], st[1] - b, z0], [st[0] + w, st[1] - a, z1]
        else:
            raise c.error('dir must be "+x", "-x", "+y" or "-y"')
        polys, tags = box_polys(mn, mx)
        make_brush(c, polys, tags)
    c.kwargs.update(saved)
    return n


@shape("spiral_stairs", "spiral_stairs(center, steps: 16, inner: 16, outer: 96, rise: 16, turn: 360, start: 0)")
def b_spiral(c):
    ctr = _v3(c, 0, "center")
    n = int(c.opt("steps", 16))
    ri = float(c.opt("inner", 16))
    ro = float(c.opt("outer", 96))
    rise = float(c.opt("rise", 16))
    turn = float(c.opt("turn", 360))
    a0 = float(c.opt("start", 0))
    for i in range(n):
        polys, tags = _ring_segment_polys(ctr, ri, ro, a0 + turn * i / n, a0 + turn * (i + 1) / n,
                                          ctr[2] + i * rise, ctr[2] + (i + 1) * rise)
        make_brush(c, polys, tags)
    if truthy(c.opt("pole", True)) and ri > 1:
        bot = ngon(ctr, ri, 8, ctr[2])
        top = ngon(ctr, ri, 8, ctr[2] + n * rise)
        polys, tags = prism_polys(bot, top)
        make_brush(c, polys, tags)


@shape("terrain", "terrain(min, size, cells: [8,8], height: fn(x, y) or [[...]], noise: 0, noise_scale: 3, seed: 1, base: z, "
                  "cliff: \"TEX\", cliff_slope: 0.75, high: \"TEX\", high_z: z, edge: 0) - ground made of triangular prisms with "
                  "fractal noise and slope/height texturing")
def b_terrain(c):
    org = _v3(c, 0, "min")
    size = to_vec(c.arg(1, "size"), 2, c, "size")
    cells = c.opt("cells", [8, 8])
    if isinstance(cells, (int, float)):
        cells = [cells, cells]
    nx, ny = int(cells[0]), int(cells[1])
    hf = c.opt("height")
    base = float(c.opt("base", org[2] - 64))
    dx, dy = size[0] / nx, size[1] / ny
    noise_amp = float(c.opt("noise", 0))
    noise_scale = int(c.opt("noise_scale", 3))
    seed = int(c.opt("seed", 1))
    edge = float(c.opt("edge", 0))
    cliff = c.opt("cliff")
    cliff_slope = float(c.opt("cliff_slope", 0.75))
    high = c.opt("high")
    high_z = c.opt("high_z")
    H = [[0.0] * (nx + 1) for _ in range(ny + 1)]
    for j in range(ny + 1):
        for i in range(nx + 1):
            if hf is None:
                h = 0.0
            elif isinstance(hf, list):
                h = float(hf[j][i])
            else:
                h = c.interp.call_value(hf, [i * dx, j * dy], c.node)
                if not isinstance(h, (int, float)):
                    raise c.error("height function must return a number")
            if noise_amp:
                from ..img.texgen import fbm
                fade = 1.0
                if edge > 0:
                    d = min(i, j, nx - i, ny - j) / float(edge)
                    fade = max(0.0, min(1.0, d))
                h = float(h) + max(-1.0, min(1.0, (fbm(i / float(nx), j / float(ny), noise_scale, 5, seed) - 0.52) * 5.0)) * noise_amp * fade
            H[j][i] = round(org[2] + float(h))
            if H[j][i] <= base + 1:
                raise c.error("terrain height at cell (%d,%d) goes below base %g" % (i, j, base))
    for j in range(ny):
        for i in range(nx):
            x0, x1 = round(org[0] + i * dx), round(org[0] + (i + 1) * dx)
            y0, y1 = round(org[1] + j * dy), round(org[1] + (j + 1) * dy)
            p00 = [x0, y0, H[j][i]]
            p10 = [x1, y0, H[j][i + 1]]
            p01 = [x0, y1, H[j + 1][i]]
            p11 = [x1, y1, H[j + 1][i + 1]]
            for tri in ((p00, p10, p11), (p00, p11, p01)):
                bot = [[p[0], p[1], base] for p in tri]
                polys = [list(tri), list(reversed(bot))]
                top = "top"
                ux = [tri[1][k] - tri[0][k] for k in range(3)]
                uy = [tri[2][k] - tri[0][k] for k in range(3)]
                nrm = v_norm(v_cross(ux, uy))
                if cliff is not None and abs(nrm[2]) < cliff_slope:
                    top = ("tex", str(cliff))
                elif high is not None and high_z is not None and sum(p[2] for p in tri) / 3.0 >= float(high_z):
                    top = ("tex", str(high))
                tags = [top, "bottom"]
                for k in range(3):
                    a, b = tri[k], tri[(k + 1) % 3]
                    polys.append([[a[0], a[1], base], [b[0], b[1], base], b, a])
                    tags.append(None)
                make_brush(c, polys, tags)
    return nx * ny * 2


@shape("bevel_box", "bevel_box(min, max, bevel: 8) - box with chamfered edges and corners (one brush)")
def b_bevel_box(c):
    mn = _v3(c, 0, "min")
    mx = _v3(c, 1, "max")
    r = float(c.opt("bevel", 8))
    r = min(r, (mx[0] - mn[0]) / 2.01, (mx[1] - mn[1]) / 2.01, (mx[2] - mn[2]) / 2.01)
    if r <= 0:
        raise c.error("bevel_box needs min < max and bevel > 0")
    pts = []
    for x in (mn[0], mx[0]):
        for y in (mn[1], mx[1]):
            for z in (mn[2], mx[2]):
                sx = 1 if x == mn[0] else -1
                sy = 1 if y == mn[1] else -1
                sz = 1 if z == mn[2] else -1
                pts.append([x, y + sy * r, z + sz * r])
                pts.append([x + sx * r, y, z + sz * r])
                pts.append([x + sx * r, y + sy * r, z])
    pts = [[round(v, 3) for v in p] for p in pts]
    make_brush(c, hull_polys(pts), None)


@shape("rock", "rock(center, size: 64, seed: 1, points: 18, flat: 0.6) - irregular convex boulder (one brush)")
def b_rock(c):
    import random
    ctr = _v3(c, 0, "center")
    size = c.opt("size", 64)
    flat = float(c.opt("flat", 0.6))          # height factor when size is one number
    if isinstance(size, (int, float)):
        size = [size, size, size * flat]
    size = to_vec(size, 3, c, "size")
    rnd = random.Random(int(c.opt("seed", 1)))
    n = max(8, min(40, int(c.opt("points", 18))))
    pts = []
    gold = math.pi * (3 - math.sqrt(5))
    for i in range(n):
        z = 1 - 2 * (i + 0.5) / n
        rr = math.sqrt(max(0.0, 1 - z * z))
        a = gold * i + rnd.uniform(-0.3, 0.3)
        k = rnd.uniform(0.75, 1.0)
        p = [ctr[0] + math.cos(a) * rr * size[0] / 2 * k, ctr[1] + math.sin(a) * rr * size[1] / 2 * k, ctr[2] + z * size[2] / 2 * k]
        pts.append([round(v) for v in p])
    polys = hull_polys(pts)
    if len(polys) < 4:
        raise c.error("rock is too small")
    make_brush(c, polys, None)


@shape("brush", "brush([[normal, dist], ...]) or brush(points: [[x,y,z], ...]) - raw convex brush from planes or from a point cloud")
def b_raw(c):
    pts = c.opt("points")
    if pts is not None:
        pts = [to_vec(p, 3, c, "point") for p in pts]
        if len(pts) < 4:
            raise c.error("needs at least 4 points")
        if len(pts) > 40:
            raise c.error("too many points for brush(points:) (max 40)")
        polys = hull_polys(pts)
        if len(polys) < 4:
            raise c.error("points are flat - a brush needs volume")
        make_brush(c, polys, None)
        return
    planes = c.arg(0, "planes", kind="list")
    polys = []
    from ..bsp.brush import clip_winding
    pl = []
    for p in planes:
        if not (isinstance(p, list) and len(p) == 2):
            raise c.error("each plane is [[nx, ny, nz], dist]")
        pl.append((v_norm(to_vec(p[0], 3, c, "normal")), float(p[1])))
    for i, (n, d) in enumerate(pl):
        w = base_winding(n, d)
        if _poly_normal(w) and v_dot(_poly_normal(w), n) < 0:
            w.reverse()
        for j, (n2, d2) in enumerate(pl):
            if i != j:
                w = clip_winding(w, n2, d2)
                if not w:
                    break
        if len(w) >= 3:
            polys.append(w)
    if len(polys) < 4:
        raise c.error("planes do not enclose a volume")
    make_brush(c, polys, None)


def hull_polys(pts):
    """Convex hull faces (as CCW-from-outside polygons) of a small point cloud."""
    n = len(pts)
    planes = []
    for i in range(n):
        for j in range(i + 1, n):
            for k in range(j + 1, n):
                nrm = v_cross(v_sub(pts[j], pts[i]), v_sub(pts[k], pts[i]))
                l = math.sqrt(v_dot(nrm, nrm))
                if l < 1e-6:
                    continue
                nrm = [x / l for x in nrm]
                d = v_dot(nrm, pts[i])
                side = [v_dot(nrm, p) - d for p in pts]
                if all(s <= 0.01 for s in side):
                    pass
                elif all(s >= -0.01 for s in side):
                    nrm = [-x for x in nrm]
                    d = -d
                else:
                    continue
                if not any(v_dot(nrm, q[0]) > 0.9999 and abs(d - q[1]) < 0.01 for q in planes):
                    planes.append((nrm, d))
    polys = []
    from ..bsp.brush import clip_winding
    for i, (nrm, d) in enumerate(planes):
        w = base_winding(nrm, d)
        if _poly_normal(w) and v_dot(_poly_normal(w), nrm) < 0:
            w.reverse()
        for j, (n2, d2) in enumerate(planes):
            if i != j:
                w = clip_winding(w, n2, d2)
                if not w:
                    break
        if len(w) >= 3:
            polys.append(w)
    return polys


@shape("plane", "plane() is for models - in maps use box() with a small thickness")
def b_plane(c):
    raise c.error("plane() makes a flat model surface - in maps use box(min, max) with a thickness, e.g. 8 units")
