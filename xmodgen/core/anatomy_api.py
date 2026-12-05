"""hand(), hand_pose(), twist_bone() and spline animation helpers."""

from ..lang.nodes import truthy, to_vec
from ..mdl import model as M
from ..mdl import anatomy as A

API = {}


def api(name, doc):
    def deco(fn):
        API[name] = (fn, doc)
        return fn
    return deco


def _s(c):
    return c.interp.domain


@api("hand", 'hand("right"|"left", parent: "arm", pos: [..], rot: [..], scale: 1, material: "skin", nails: "nail", segments: 10) - jointed hand with 15 finger bones')
def hand_fn(c):
    from .model_api import _model, _find_bone, bone_world
    from .mesh_api import add_mesh, _materials
    s = _s(c)
    mdl = _model(c).obj
    side = str(c.arg(0, "side", "right")).lower()
    if side not in ("right", "left", "r", "l"):
        raise c.error('side must be "right" or "left"')
    mdl.ensure_root_bone()
    parent = c.opt("parent")
    pidx = _find_bone(c, mdl, parent) if parent is not None else (mdl.bone_index(s.find("bone").attrs["bone"]) if s.find("bone") else 0)
    scale = float(c.opt("scale", 1.0))
    bones, meshes = A.build_hand(side, scale, int(c.opt("segments", 10)))
    prefix = "r_" if side.startswith("r") else "l_"
    hand_name = prefix + "hand"
    if mdl.bone_index(hand_name) >= 0:
        raise c.error("this model already has a %s hand" % side)
    if len(mdl.bones) + 16 > M.MAXSTUDIOBONES:
        raise c.error("not enough bones left for a hand (needs 16)")
    mdl.bones.append(M.Bone(hand_name, pidx, to_vec(c.opt("pos", [0, 0, 0]), 3, c, "pos"), to_vec(c.opt("rot", [0, 0, 0]), 3, c, "rot")))
    for name, par, pos, rot in bones:
        mdl.bones.append(M.Bone(name, mdl.bone_index(par), pos, rot))
    skin = c.opt("material", "skin")
    nails = c.opt("nails", None)
    mats = _materials(mdl)
    if skin not in mats and skin not in mdl.textures and skin not in s.global_textures:
        from ..mesh.materials import Material
        mats[skin] = Material(skin, "skin" if skin == "skin" else "glove")
    if nails is None:
        nails = skin + "_nail" if (skin in mats and mats[skin].kind == "skin") else skin
        if nails not in mats and nails != skin:
            from ..mesh.materials import Material
            mats[nails] = Material(nails, "plastic", {"color": (225, 185, 170), "wear": 0.1})
    count = 0
    for bname, mesh, part in meshes:
        bi = mdl.bone_index(bname)
        world = bone_world(mdl, bi)
        count += add_mesh(c, mesh, bi, nails if part == "nail" else skin, 1.0, world)
    return hand_name


@api("hand_pose", 'hand_pose(frame, "right"|"left", "open"|"relaxed"|"grip"|"fist"|"point"|"trigger"|"pinch"|"flat" or {index: [a,b,c], ...}, amount: 1, ease: "smooth")')
def hand_pose_fn(c):
    from .model_api import _model
    s = _s(c)
    sq = s.find("sequence")
    if sq is None:
        raise c.error("hand_pose() must be inside sequence()")
    mdl = _model(c).obj
    frame = c.arg(0, "frame", kind="num")
    side = str(c.arg(1, "side", "right")).lower()
    pose = c.arg(2, "pose", "relaxed")
    try:
        rots = A.pose_keys(pose, side, float(c.opt("amount", 1.0)))
    except ValueError as e:
        raise c.error(str(e))
    ease = str(c.opt("ease", "smooth"))
    bl = s.attr("blend", 0)
    for bname, rot in rots.items():
        bi = mdl.bone_index(bname)
        if bi < 0:
            raise c.error("no %s hand in this model - add hand(\"%s\") first" % (side, side))
        sq.obj.blends[bl].setdefault(bi, []).append(M.Key(frame, None, list(rot), ease))


@api("twist_bone", 'twist_bone("name", parent: "forearm", follow: "hand", amount: 0.5) - helper bone that turns part of the way with another bone (smooth wrists/elbows)')
def twist_bone_fn(c):
    from .model_api import _model, _find_bone
    mdl = _model(c).obj
    name = c.arg(0, "name", kind="str")
    pidx = _find_bone(c, mdl, c.opt("parent"))
    fidx = _find_bone(c, mdl, c.opt("follow"))
    fb = mdl.bones[fidx]
    mdl.bones.append(M.Bone(name, pidx, list(fb.pos) if mdl.bones[fidx].parent == pidx else c.opt("pos", [0, 0, 0]), [0, 0, 0]))
    if not hasattr(mdl, "helpers"):
        mdl.helpers = []
    mdl.helpers.append((len(mdl.bones) - 1, fidx, float(c.opt("amount", 0.5))))
    return name
