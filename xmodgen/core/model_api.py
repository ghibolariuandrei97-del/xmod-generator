"""model() and everything inside it: bones, body parts, meshes, sequences..."""

import math
import os

from ..lang.nodes import truthy, to_vec, repr_value
from ..mathx import angle_matrix, m_concat, m_identity, m_invert, m_transform
from ..mdl import model as M
from ..mdl import shapes as S
from ..img.image import Image
from ..img import texgen as T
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


# ---- contexts ----------------------------------------------------------------------

class ModelCtx(Ctx):
    kind = "model"

    def __init__(self, mdl):
        super().__init__(mdl)
        self.implicit_body = None

    def obj_add_texture(self, name, image, flags, call):
        mdl = self.obj
        fl = 0
        for f in flags:
            f = str(f).lower()
            if f not in M.TEXTURE_FLAGS:
                raise call.error("unknown texture flag '%s' (valid: %s)" % (f, ", ".join(M.TEXTURE_FLAGS)))
            fl |= M.TEXTURE_FLAGS[f]
        if name in mdl.textures:
            raise call.error("texture '%s' is already declared in this model" % name)
        if len(name) > 63:
            raise call.error("texture name too long")
        mdl.textures[name] = M.Texture(name, image, fl)

    def set_prop(self, s, name, value, node):
        mdl = self.obj
        try:
            if name == "eye":
                mdl.eye = to_vec(value, 3, _Fake(node), "eye")
            elif name == "flags":
                mdl.flags = int(value)
            elif name == "cbox" or name == "bbox":
                if not (isinstance(value, list) and len(value) == 2):
                    raise node.err(".%s must be [[minx,miny,minz], [maxx,maxy,maxz]]" % name)
                mdl.bbox = (to_vec(value[0], 3, _Fake(node), name), to_vec(value[1], 3, _Fake(node), name))
            elif name == "hull":
                if not (isinstance(value, list) and len(value) == 2):
                    raise node.err(".hull must be [[min], [max]]")
                mdl.hull_min = to_vec(value[0], 3, _Fake(node), name)
                mdl.hull_max = to_vec(value[1], 3, _Fake(node), name)
            elif name == "autohitbox" or name == "auto_hitboxes":
                mdl.auto_hitboxes = truthy(value)
            elif name == "output":
                mdl.output = str(value)
            elif name == "texture":
                self.attrs["tex"] = str(value)
            elif name == "bone":
                self.attrs["bone"] = str(value)
            elif name == "smd":
                mdl.export_smd = truthy(value)
            else:
                raise node.err("model has no property '.%s' (eye, flags, cbox, hull, autohitbox, output, texture, bone, smd)" % name)
        except (TypeError, ValueError) as e:
            raise node.err("bad value for .%s: %s" % (name, e))

    def get_prop(self, s, name, node):
        mdl = self.obj
        if name == "name":
            return mdl.name
        if name == "eye":
            return list(mdl.eye)
        if name == "bones":
            return [b.name for b in mdl.bones]
        if name == "textures":
            return list(mdl.textures.keys())
        if name == "triangles":
            return mdl.total_tris()
        raise node.err("model has no readable property '.%s'" % name)


class _Fake:
    """Adapter so to_vec() can raise errors at a node."""

    def __init__(self, node):
        self.node = node

    def error(self, msg, hint=None):
        return self.node.err(msg, hint)


class BodyCtx(Ctx):
    kind = "body"


class SubModelCtx(Ctx):
    kind = "submodel"


class MeshCtx(Ctx):
    kind = "mesh"

    def set_prop(self, s, name, value, node):
        if name in ("texture", "tex"):
            self.attrs["tex"] = str(value)
        elif name == "bone":
            self.attrs["bone"] = str(value)
        else:
            raise node.err("mesh has no property '.%s' (texture, bone)" % name)

    def get_prop(self, s, name, node):
        if name in ("texture", "tex"):
            return s.attr("tex")
        if name == "bone":
            return s.attr("bone")
        raise node.err("mesh has no property '.%s'" % name)


class BoneCtx(Ctx):
    kind = "bone"
    transparent = True

    def __init__(self, bone_name, matrix):
        super().__init__(None, bone=bone_name)
        self.matrix = matrix


class SequenceCtx(Ctx):
    kind = "sequence"

    def set_prop(self, s, name, value, node):
        seq = self.obj
        if name == "fps":
            seq.fps = float(value)
        elif name == "loop":
            seq.loop = truthy(value)
        elif name == "frames":
            seq.frames = int(value)
        elif name == "activity":
            seq.activity = _activity(value, node)
        elif name == "actweight":
            seq.actweight = int(value)
        elif name == "motion":
            seq.linear = to_vec(value, 3, _Fake(node), "motion")
            if not seq.motiontype:
                seq.motiontype = M.MOTION_FLAGS["LX"]
        elif name == "motiontype":
            seq.motiontype = _motion(value, node)
        elif name == "nextseq":
            seq.nextseq = int(value)
        else:
            raise node.err("sequence has no property '.%s' (fps, loop, frames, activity, actweight, motion, motiontype, nextseq)" % name)

    def get_prop(self, s, name, node):
        seq = self.obj
        if name == "fps":
            return seq.fps
        if name == "frames":
            from ..mdl.writer import sequence_frame_count
            return sequence_frame_count(seq)
        if name == "name":
            return seq.name
        raise node.err("sequence has no readable property '.%s'" % name)


class BlendCtx(Ctx):
    kind = "blend"
    transparent = True


def _activity(v, node):
    if isinstance(v, (int, float)):
        return int(v)
    key = str(v).upper()
    if not key.startswith("ACT_"):
        key = "ACT_" + key
    if key not in M.ACTIVITIES:
        raise node.err("unknown activity '%s'" % v)
    return M.ACTIVITIES[key]


def _motion(v, node):
    if isinstance(v, (int, float)):
        return int(v)
    flags = 0
    for part in str(v).replace("|", " ").replace(",", " ").split():
        p = part.upper()
        if p not in M.MOTION_FLAGS:
            raise node.err("unknown motion flag '%s' (use X Y Z XR YR ZR LX LY LZ AX AY AZ AXR AYR AZR)" % part)
        flags |= M.MOTION_FLAGS[p]
    return flags


# ---- helpers -----------------------------------------------------------------------

def _model(c):
    m = _s(c).find("model")
    if m is None:
        raise c.error("must be used inside a model(\"name\") { ... } block")
    return m


def bone_world(mdl, index):
    mats = []
    for i, b in enumerate(mdl.bones[: index + 1]):
        m = angle_matrix(b.rot)
        m[0][3], m[1][3], m[2][3] = b.pos
        if b.parent >= 0:
            m = m_concat(mats[b.parent], m)
        mats.append(m)
    return mats[index]


def _find_bone(c, mdl, name, what="bone"):
    if isinstance(name, (int, float)) and not isinstance(name, bool):
        i = int(name)
        if 0 <= i < len(mdl.bones):
            return i
        raise c.error("bone index %d out of range" % i)
    i = mdl.bone_index(str(name))
    if i < 0:
        raise c.error("unknown %s '%s' (declared bones: %s)" % (what, name, ", ".join(b.name for b in mdl.bones) or "none"))
    return i


def current_submodel(c):
    s = _s(c)
    mctx = _model(c)
    sub = s.find("submodel")
    if sub is not None:
        return sub.obj
    body = s.find("body")
    mdl = mctx.obj
    if body is not None:
        bp = body.obj
        if not bp.submodels:
            bp.submodels.append(M.SubModel(bp.name))
        return bp.submodels[-1]
    if mctx.implicit_body is None:
        bp = M.BodyPart("body")
        bp.submodels.append(M.SubModel("main"))
        mdl.bodyparts.insert(0, bp) if not mdl.bodyparts else mdl.bodyparts.append(bp)
        mctx.implicit_body = bp
    return mctx.implicit_body.submodels[0]


DEFAULT_TEX = "xg_default"


def resolve_texture(c, name=None):
    s = _s(c)
    mdl = _model(c).obj
    name = name or s.attr("tex")
    if name is None:
        if mdl.textures:
            return next(iter(mdl.textures))
        name = DEFAULT_TEX
        if name not in mdl.textures:
            img = Image(64, 64)
            T.checker(img, 8, (200, 200, 200, 255), (150, 150, 150, 255))
            mdl.textures[name] = M.Texture(name, img, 0)
        return name
    if name not in mdl.textures:
        if name in s.global_textures:
            img, flags = s.global_textures[name]
            fl = 0
            for f in flags:
                fl |= M.TEXTURE_FLAGS.get(str(f).lower(), 0)
            mdl.textures[name] = M.Texture(name, img.copy(), fl)
        else:
            raise c.error("unknown texture '%s' - declare it first with texture(\"%s\", w, h) { ... }" % (name, name))
    return name


def _uv(c, texname):
    uv = c.opt("uv")
    px = c.opt("uvpx")
    if px is not None:
        mdl = _model(c).obj
        img = mdl.textures[texname].image
        if not (isinstance(px, list) and len(px) == 4):
            raise c.error("uvpx must be [x0, y0, x1, y1] in texture pixels")
        return (px[0] / float(img.w), px[1] / float(img.h), px[2] / float(img.w), px[3] / float(img.h))
    if uv is None:
        return (0.0, 0.0, 1.0, 1.0)
    if not (isinstance(uv, list) and len(uv) == 4):
        raise c.error("uv must be [u0, v0, u1, v1] (0..1)")
    return tuple(float(x) for x in uv)


def emit(c, tris):
    s = _s(c)
    mdl = _model(c).obj
    texname = resolve_texture(c, c.opt("tex") or c.opt("texture"))
    bname = c.opt("bone") or s.attr("bone")
    bone = 0
    mdl.ensure_root_bone()
    if bname is not None:
        bone = _find_bone(c, mdl, bname)
    tris = s.transform_tris(tris)
    if truthy(c.opt("flip", False)):
        tris = [(t[0], t[2], t[1]) for t in tris]
        tris = [tuple((p, [-x for x in n], uv) for (p, n, uv) in t) for t in tris]
    sub = current_submodel(c)
    mesh = sub.mesh_for(texname)
    for t in tris:
        mesh.tris.append(tuple(M.Vertex(list(p), list(n), uv, bone) for (p, n, uv) in t))
    if truthy(c.opt("double", False)):
        for t in tris:
            mesh.tris.append(tuple(M.Vertex(list(p), [-x for x in n], uv, bone) for (p, n, uv) in (t[0], t[2], t[1])))
    return len(tris)


# ---- model / structure --------------------------------------------------------------

@api("model", 'model("name") { ... } - build a .mdl (name like "v_mygun", "w_crate", "player/xmod/xmod")')
def model_fn(c):
    s = _s(c)
    if s.find("model", "map") is not None:
        raise c.error("model() cannot be nested inside another model() or map()")
    name = c.arg(0, "name", kind="str")
    mdl = M.ModelData(name)
    mdl.source = (c.node.file, c.node.line)
    mdl.export_smd = truthy(c.opt("smd", False))
    if c.opt("output"):
        mdl.output = str(c.opt("output"))
    ctx = ModelCtx(mdl)
    s.run_in(ctx, c)
    if getattr(mdl, "bake_pending", None):
        from .mesh_api import do_bake
        do_bake(mdl, mdl.name.split("/")[-1][:50] + "_tex", int(c.opt("bake_size", 512)), 24, [0.35, 0.3, 0.88], 0.62, c)
    s.models.append(mdl)
    return name


@api("bone", 'bone("name", parent: "root", pos: [x,y,z], rot: [x,y,z]) { geometry in bone space } - add a bone')
def bone_fn(c):
    s = _s(c)
    mdl = _model(c).obj
    name = c.arg(0, "name", kind="str")
    if len(name) > 31:
        raise c.error("bone name '%s' is longer than 31 characters" % name)
    idx = mdl.bone_index(name)
    if idx < 0:
        parent = c.opt("parent")
        pidx = -1
        if parent is not None:
            pidx = _find_bone(c, mdl, parent, "parent bone")
        elif mdl.bones:
            # implicit parent: enclosing bone block, else the first bone
            enclosing = s.find("bone")
            pidx = mdl.bone_index(enclosing.attrs["bone"]) if enclosing else 0
        if len(mdl.bones) >= M.MAXSTUDIOBONES:
            raise c.error("too many bones (max %d)" % M.MAXSTUDIOBONES)
        b = M.Bone(name, pidx, _v3(c, 1, "pos", [0, 0, 0]), _v3(c, 2, "rot", [0, 0, 0]))
        mdl.bones.append(b)
        idx = len(mdl.bones) - 1
    elif c.opt("pos") is not None or c.opt("rot") is not None:
        raise c.error("bone '%s' already exists" % name)
    if c.block is not None:
        world = bone_world(mdl, idx)
        # geometry inside is authored in bone space: undo outer transforms of enclosing bones
        outer = s.matrix()
        enclosing = s.find("bone")
        if enclosing is not None:
            outer_bone = bone_world(mdl, mdl.bone_index(enclosing.attrs["bone"]))
            rel = m_concat(m_invert(outer_bone), world)
        else:
            rel = world
        s.run_in(BoneCtx(name, rel), c)
    return name


@api("body", 'body("name") { submodel("a") {...} submodel("b") {...} } - a body group (pev->body switches submodels)')
def body_fn(c):
    s = _s(c)
    mdl = _model(c).obj
    if s.find("body") is not None:
        raise c.error("body() cannot be nested")
    name = c.arg(0, "name", kind="str")
    bp = M.BodyPart(name)
    mdl.bodyparts.append(bp)
    s.run_in(BodyCtx(bp), c)
    if len(mdl.bodyparts) > M.MAXSTUDIOBODYPARTS:
        raise c.error("too many body parts")
    return name


@api("submodel", 'submodel("name") { ... } - one choice inside a body(); use submodel("blank") {} for an empty choice')
def submodel_fn(c):
    s = _s(c)
    body = s.find("body")
    if body is None:
        raise c.error("submodel() must be inside body(\"name\") { ... }")
    if s.find("submodel") is not None:
        raise c.error("submodel() cannot be nested")
    sm = M.SubModel(c.arg(0, "name", kind="str"))
    body.obj.submodels.append(sm)
    s.run_in(SubModelCtx(sm), c)
    return sm.name


@api("mesh", 'mesh(tex: "skin", bone: "root") { shapes } - group shapes with a texture and bone')
def mesh_fn(c):
    s = _s(c)
    _model(c)
    tex = c.arg(0, "tex", None) or c.opt("texture")
    ctx = MeshCtx(None, tex=tex, bone=c.opt("bone"))
    s.run_in(ctx, c)


@api("attachment", 'attachment("name", bone: "root", pos: [x,y,z]) - attachment point (muzzle flash, shell eject)')
def attachment_fn(c):
    s = _s(c)
    mdl = _model(c).obj
    name = c.arg(0, "name", kind="str")
    bname = c.opt("bone") or s.attr("bone") or 0
    mdl.ensure_root_bone()
    bi = _find_bone(c, mdl, bname)
    pos = to_vec(c.arg(1, "pos", [0, 0, 0]), 3, c, "pos")
    pos = m_transform(s.matrix(), pos)
    a = M.Attachment(name, bi, pos)
    mdl.attachments.append(a)
    if len(mdl.attachments) > 4:
        mdl.warnings.append("more than 4 attachments - the engine only uses the first 4")
    return len(mdl.attachments) - 1


@api("hitbox", 'hitbox(bone, group, min: [..], max: [..]) - manual hitbox in bone space (disables auto hitboxes)')
def hitbox_fn(c):
    mdl = _model(c).obj
    mdl.ensure_root_bone()
    bi = _find_bone(c, mdl, c.arg(0, "bone"))
    g = c.arg(1, "group", 0)
    if isinstance(g, str):
        if g.lower() not in M.HITGROUPS:
            raise c.error("unknown hit group '%s' (%s)" % (g, ", ".join(M.HITGROUPS)))
        g = M.HITGROUPS[g.lower()]
    mn = _v3(c, 2, "min")
    mx = _v3(c, 3, "max")
    mdl.hitboxes.append(M.Hitbox(bi, int(g), mn, mx))


@api("hitgroup", 'hitgroup(bone, group) - set the hit group of an automatic hitbox ("head", "chest", ... or number)')
def hitgroup_fn(c):
    mdl = _model(c).obj
    bi = _find_bone(c, mdl, c.arg(0, "bone"))
    g = c.arg(1, "group")
    if isinstance(g, str):
        if g.lower() not in M.HITGROUPS:
            raise c.error("unknown hit group '%s' (%s)" % (g, ", ".join(M.HITGROUPS)))
        g = M.HITGROUPS[g.lower()]
    if not hasattr(mdl, "hitgroups"):
        mdl.hitgroups = {}
    mdl.hitgroups[bi] = int(g)


@api("controller", 'controller(index, bone, type: "ZR", start: -90, end: 90) - bone controller (pev->controller[index])')
def controller_fn(c):
    mdl = _model(c).obj
    idx = int(c.arg(0, "index", kind="num"))
    bi = _find_bone(c, mdl, c.arg(1, "bone"))
    t = M.MOTION_FLAGS.get(str(c.opt("type", "ZR")).upper())
    if t is None:
        raise c.error("bad controller type (X Y Z XR YR ZR)")
    channel = {1: 0, 2: 1, 4: 2, 8: 3, 16: 4, 32: 5}[t]
    if truthy(c.opt("loop", False)):
        t |= M.MOTION_FLAGS["LOOP"]
    ctl = M.Controller(bi, t, float(c.opt("start", -90)), float(c.opt("end", 90)), idx)
    mdl.bones[bi].controllers[channel] = len(mdl.controllers)
    mdl.controllers.append(ctl)


@api("skinfamily", 'skinfamily({"base_tex": "other_tex"}) - add a skin (pev->skin) that swaps textures')
def skinfamily_fn(c):
    mdl = _model(c).obj
    d = c.arg(0, "swaps")
    if not isinstance(d, dict):
        raise c.error('expects a dict like {"body": "body_red"}')
    for k, v in d.items():
        resolve_texture(c, str(k))
        resolve_texture(c, str(v))
    mdl.skin_families.append({str(k): str(v) for k, v in d.items()})
    return len(mdl.skin_families)


# ---- animation ---------------------------------------------------------------------

@api("sequence", 'sequence("name", fps: 30, frames: n, loop: false, activity: "ACT_IDLE") { key(...) event(...) }')
def sequence_fn(c):
    s = _s(c)
    mdl = _model(c).obj
    if s.find("sequence") is not None:
        raise c.error("sequence() cannot be nested")
    name = c.arg(0, "name", kind="str")
    if len(name) > 31:
        raise c.error("sequence name longer than 31 characters")
    for sq in mdl.sequences:
        if sq.name.lower() == name.lower():
            raise c.error("sequence '%s' already exists" % name)
    seq = M.Sequence(name)
    seq.fps = float(c.opt("fps", 30))
    if c.opt("frames") is not None:
        seq.frames = int(c.opt("frames"))
    seq.loop = truthy(c.opt("loop", False))
    if c.opt("interp") is not None:
        seq.interp = str(c.opt("interp"))
    if c.opt("activity") is not None:
        seq.activity = _activity(c.opt("activity"), c.node)
        seq.actweight = int(c.opt("actweight", 1))
    if c.opt("motion") is not None:
        seq.linear = to_vec(c.opt("motion"), 3, c, "motion")
        seq.motiontype = M.MOTION_FLAGS["LX"]
    if c.opt("motiontype") is not None:
        seq.motiontype = _motion(c.opt("motiontype"), c.node)
    if c.opt("blend") is not None:
        bt = c.opt("blend")
        seq.blendtype[0] = _motion(bt, c.node)
        seq.blendstart[0] = float(c.opt("blendstart", -90))
        seq.blendend[0] = float(c.opt("blendend", 90))
    smd = c.opt("smd")
    mdl.sequences.append(seq)
    if smd:
        from ..mdl.smd import import_animation
        import_animation(c, mdl, seq, s.resolve_path(str(smd)))
    s.run_in(SequenceCtx(seq), c)
    if len(mdl.sequences) > M.MAXSTUDIOSEQUENCES:
        raise c.error("too many sequences")
    return len(mdl.sequences) - 1


@api("blend", "blend(index) { key(...) } - keys for a blend of a blended sequence (aim up/down etc.)")
def blend_fn(c):
    s = _s(c)
    sq = s.find("sequence")
    if sq is None:
        raise c.error("blend() must be inside sequence()")
    i = int(c.arg(0, "index", kind="num"))
    seq = sq.obj
    while len(seq.blends) <= i:
        seq.blends.append({})
        seq.frame_data.append(None)
    s.run_in(BlendCtx(None, blend=i), c)


@api("key", 'key(frame, "bone", pos: [x,y,z], rot: [x,y,z], ease: "linear"|"smooth"|"step"|"in"|"out") - animation keyframe')
def key_fn(c):
    s = _s(c)
    sq = s.find("sequence")
    if sq is None:
        raise c.error("key() must be inside sequence(\"name\") { ... }")
    mdl = _model(c).obj
    frame = c.arg(0, "frame", kind="num")
    if frame < 0:
        raise c.error("frame must be >= 0")
    bi = _find_bone(c, mdl, c.arg(1, "bone"))
    pos = c.opt("pos")
    rot = c.opt("rot")
    if pos is None and rot is None:
        raise c.error("give pos: and/or rot:")
    if truthy(c.opt("relative", False)):
        b = mdl.bones[bi]
        if pos is not None:
            pos = [b.pos[k] + to_vec(pos, 3, c, "pos")[k] for k in range(3)]
        if rot is not None:
            rot = [b.rot[k] + to_vec(rot, 3, c, "rot")[k] for k in range(3)]
    ease = str(c.opt("ease", "linear"))
    if ease == "linear" and "ease" not in c.kwargs and getattr(sq.obj, "interp", None):
        ease = sq.obj.interp
    if ease not in ("linear", "smooth", "step", "in", "out", "spline"):
        raise c.error("ease must be linear, smooth, step, in, out or spline")
    bl = s.attr("blend", 0)
    seq = sq.obj
    k = M.Key(frame, to_vec(pos, 3, c, "pos") if pos is not None else None,
              to_vec(rot, 3, c, "rot") if rot is not None else None, ease)
    seq.blends[bl].setdefault(bi, []).append(k)


@api("pose", 'pose(frame, {"bone": {rot: [..], pos: [..]}, ...}) - several keys at once')
def pose_fn(c):
    s = _s(c)
    sq = s.find("sequence")
    if sq is None:
        raise c.error("pose() must be inside sequence()")
    mdl = _model(c).obj
    frame = c.arg(0, "frame", kind="num")
    d = c.arg(1, "bones")
    if not isinstance(d, dict):
        raise c.error("expects a dict of bone -> {pos:, rot:}")
    bl = s.attr("blend", 0)
    ease = str(c.opt("ease", "linear"))
    for bname, kv in d.items():
        bi = _find_bone(c, mdl, bname)
        if not isinstance(kv, dict):
            raise c.error("pose for '%s' must be {pos: [...], rot: [...]}" % bname)
        p = kv.get("pos")
        r = kv.get("rot")
        sq.obj.blends[bl].setdefault(bi, []).append(
            M.Key(frame, to_vec(p, 3, c, "pos") if p is not None else None, to_vec(r, 3, c, "rot") if r is not None else None, ease))


@api("event", 'event(frame, id, "options") - animation event (5001 muzzle flash, 5004 sound, ...)')
def event_fn(c):
    s = _s(c)
    sq = s.find("sequence")
    if sq is None:
        raise c.error("event() must be inside sequence()")
    sq.obj.events.append((int(c.arg(0, "frame", kind="num")), int(c.arg(1, "id", kind="num")), str(c.arg(2, "options", ""))))


# ---- importers -----------------------------------------------------------------------

@api("import_smd", 'import_smd("ref.smd", scale: 1) - import a reference SMD mesh (bones are merged by name)')
def import_smd_fn(c):
    from ..mdl.smd import import_reference
    _model(c)
    return import_reference(c, _s(c).resolve_path(c.arg(0, "file", kind="str")))


@api("import_obj", 'import_obj("mesh.obj", scale: 1, up: "y", tex: "skin") - import a Wavefront OBJ mesh')
def import_obj_fn(c):
    from ..mdl.objimport import import_obj
    _model(c)
    return import_obj(c, _s(c).resolve_path(c.arg(0, "file", kind="str")))


# ---- shapes (model domain) -------------------------------------------------------------

def _segs(c, default=12):
    return int(c.opt("segments", c.opt("sides", default)))


@shape("box", "box(min, max, uv:, faces: {top: [uv], ...}, only: [...]) - box from two corners")
def m_box(c):
    tex = resolve_texture(c, c.opt("tex") or c.opt("texture"))
    fu = c.opt("faces") or {}
    face_uv = {}
    if isinstance(fu, dict):
        for k, v in fu.items():
            if k not in S.BOX_FACES:
                raise c.error("unknown face '%s' (top bottom front back left right)" % k)
            face_uv[k] = tuple(v)
    only = c.opt("only")
    mn, mx = _v3(c, 0, "min"), _v3(c, 1, "max")
    mn, mx = [min(a, b) for a, b in zip(mn, mx)], [max(a, b) for a, b in zip(mn, mx)]
    return emit(c, S.box(mn, mx, _uv(c, tex), face_uv, only, c.opt("tile", False)))


@shape("cube", "cube(center, size) - box around a center (size = number or [x,y,z])")
def m_cube(c):
    tex = resolve_texture(c, c.opt("tex") or c.opt("texture"))
    ctr = _v3(c, 0, "center")
    size = to_vec(c.arg(1, "size"), 3, c, "size")
    h = [x / 2.0 for x in size]
    return emit(c, S.box([ctr[k] - h[k] for k in range(3)], [ctr[k] + h[k] for k in range(3)], _uv(c, tex)))


@shape("cylinder", 'cylinder(base, radius, height, segments: 12, radius2:, caps: true, axis: "z", smooth: true, angle: 360)')
def m_cylinder(c):
    tex = resolve_texture(c, c.opt("tex") or c.opt("texture"))
    return emit(c, S.cylinder(_v3(c, 0, "base"), c.arg(1, "radius", kind="num"), c.arg(2, "height", kind="num"),
                              _segs(c), c.opt("radius2"), truthy(c.opt("caps", True)), truthy(c.opt("smooth", True)),
                              _uv(c, tex), c.opt("cap_uv"), str(c.opt("axis", "z")), float(c.opt("angle", 360)),
                              float(c.opt("start", 0))))


@shape("cone", 'cone(base, radius, height, segments: 12, axis: "z")')
def m_cone(c):
    tex = resolve_texture(c, c.opt("tex") or c.opt("texture"))
    return emit(c, S.cylinder(_v3(c, 0, "base"), c.arg(1, "radius", kind="num"), c.arg(2, "height", kind="num"),
                              _segs(c), 0.0, truthy(c.opt("caps", True)), truthy(c.opt("smooth", True)), _uv(c, tex),
                              axis=str(c.opt("axis", "z"))))


@shape("sphere", "sphere(center, radius, segments: 12, rings: 8, scale: [1,1,1]) - (ellipsoid with scale)")
def m_sphere(c):
    tex = resolve_texture(c, c.opt("tex") or c.opt("texture"))
    return emit(c, S.sphere(_v3(c, 0, "center"), c.arg(1, "radius", kind="num"), _segs(c), int(c.opt("rings", 8)),
                            _uv(c, tex), to_vec(c.opt("scale", [1, 1, 1]), 3, c, "scale"), truthy(c.opt("smooth", True))))


@shape("hemisphere", "hemisphere(center, radius, segments: 12, rings: 4) - dome with flat bottom")
def m_hemisphere(c):
    tex = resolve_texture(c, c.opt("tex") or c.opt("texture"))
    return emit(c, S.sphere(_v3(c, 0, "center"), c.arg(1, "radius", kind="num"), _segs(c), int(c.opt("rings", 4)),
                            _uv(c, tex), to_vec(c.opt("scale", [1, 1, 1]), 3, c, "scale"), True, hemisphere=True))


@shape("torus", "torus(center, radius, thickness, segments: 16, sides: 8)")
def m_torus(c):
    tex = resolve_texture(c, c.opt("tex") or c.opt("texture"))
    return emit(c, S.torus(_v3(c, 0, "center"), c.arg(1, "radius", kind="num"), c.arg(2, "thickness", kind="num"),
                           int(c.opt("segments", 16)), int(c.opt("sides", 8)), _uv(c, tex)))


@shape("tube", 'tube(base, outer, inner, height, segments: 12, axis: "z") - pipe / barrel')
def m_tube(c):
    tex = resolve_texture(c, c.opt("tex") or c.opt("texture"))
    o, i = c.arg(1, "outer", kind="num"), c.arg(2, "inner", kind="num")
    if i >= o:
        raise c.error("inner radius must be smaller than outer")
    return emit(c, S.tube(_v3(c, 0, "base"), o, i, c.arg(3, "height", kind="num"), _segs(c), _uv(c, tex), str(c.opt("axis", "z"))))


@shape("wedge", "wedge(min, max) - ramp, high at -X sloping down to +X (rotate it as needed)")
def m_wedge(c):
    tex = resolve_texture(c, c.opt("tex") or c.opt("texture"))
    return emit(c, S.wedge(_v3(c, 0, "min"), _v3(c, 1, "max"), _uv(c, tex)))


@shape("extrude", "extrude([[x,y], ...], z0, z1, caps: true) - extrude a 2D outline")
def m_extrude(c):
    tex = resolve_texture(c, c.opt("tex") or c.opt("texture"))
    pts = c.arg(0, "points", kind="list")
    if len(pts) < 3:
        raise c.error("needs at least 3 points")
    pts = [to_vec(p, 2, c, "point") for p in pts]
    return emit(c, S.extrude(pts, c.arg(1, "z0", kind="num"), c.arg(2, "z1", kind="num"), _uv(c, tex), truthy(c.opt("caps", True))))


@shape("lathe", 'lathe([[radius, z], ...], segments: 12, axis: "z") - spin a profile (bottles, barrels, grips)')
def m_lathe(c):
    tex = resolve_texture(c, c.opt("tex") or c.opt("texture"))
    prof = [to_vec(p, 2, c, "profile point") for p in c.arg(0, "profile", kind="list")]
    if len(prof) < 2:
        raise c.error("profile needs at least 2 points")
    return emit(c, S.lathe(prof, _segs(c), _uv(c, tex), truthy(c.opt("smooth", True)), str(c.opt("axis", "z")),
                           to_vec(c.opt("base", [0, 0, 0]), 3, c, "base")))


@shape("plane", 'plane(center, width, height, axis: "z", double: false) - flat quad')
def m_plane(c):
    tex = resolve_texture(c, c.opt("tex") or c.opt("texture"))
    return emit(c, S.plane(_v3(c, 0, "center"), c.arg(1, "width", kind="num"), c.arg(2, "height", kind="num"), _uv(c, tex),
                           str(c.opt("axis", "z"))))


@shape("quad", "quad(a, b, c, d) - 4 corners counter-clockwise seen from the front")
def m_quad(c):
    tex = resolve_texture(c, c.opt("tex") or c.opt("texture"))
    r = _uv(c, tex)
    a, b, cc, d = [_v3(c, i, n) for i, n in enumerate("abcd")]
    return emit(c, S.quad_tris(a, b, cc, d, (r[0], r[3]), (r[2], r[3]), (r[2], r[1]), (r[0], r[1])))


@shape("triangle", "triangle(a, b, c, uvs: [[u,v],[u,v],[u,v]]) - single triangle (counter-clockwise from the front)")
def m_triangle(c):
    resolve_texture(c, c.opt("tex") or c.opt("texture"))
    a, b, cc = [_v3(c, i, n) for i, n in enumerate("abc")]
    uvs = c.opt("uvs", [[0, 1], [1, 1], [0.5, 0]])
    return emit(c, S.tri(a, b, cc, tuple(uvs[0]), tuple(uvs[1]), tuple(uvs[2])))


@shape("polygon", "polygon([[x,y,z], ...]) - flat convex polygon (counter-clockwise from the front)")
def m_polygon(c):
    resolve_texture(c, c.opt("tex") or c.opt("texture"))
    pts = [to_vec(p, 3, c, "point") for p in c.arg(0, "points", kind="list")]
    if len(pts) < 3:
        raise c.error("needs at least 3 points")
    out = []
    for i in range(1, len(pts) - 1):
        out.extend(S.tri(pts[0], pts[i], pts[i + 1], (0, 1), (1, 1), (0.5, 0)))
    return emit(c, out)
