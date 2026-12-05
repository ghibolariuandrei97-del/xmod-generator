"""Transform blocks shared by models and maps: translate/rotate/scale/mirror."""

from ..lang.nodes import to_vec, truthy
from ..mathx import m_from_trs, m_concat, m_identity
from .session import TransformCtx

API = {}


def api(name, doc):
    def deco(fn):
        API[name] = (fn, doc)
        return fn
    return deco


def _s(c):
    return c.interp.domain


def _need_block(c):
    if c.block is None:
        raise c.error("needs a { block } with the shapes to transform")


def _pivot(m, pivot):
    if pivot is None:
        return m
    t1 = m_from_trs(translate=pivot)
    t2 = m_from_trs(translate=[-pivot[0], -pivot[1], -pivot[2]])
    return m_concat(m_concat(t1, m), t2)


@api("translate", "translate([x,y,z]) { ... } - move everything inside")
def translate(c):
    _need_block(c)
    _s(c).run_in(TransformCtx(m_from_trs(translate=to_vec(c.arg(0, "offset"), 3, c, "offset"))), c)


@api("rotate", "rotate([x,y,z] degrees, pivot: [x,y,z]) { ... } - rotate around X, then Y, then Z (Z = yaw)")
def rotate(c):
    _need_block(c)
    ang = to_vec(c.arg(0, "angles"), 3, c, "angles")
    piv = c.opt("pivot")
    m = _pivot(m_from_trs(rotate=ang), to_vec(piv, 3, c, "pivot") if piv is not None else None)
    _s(c).run_in(TransformCtx(m), c)


@api("scale", "scale(s or [sx,sy,sz], pivot: [x,y,z]) { ... }")
def scale(c):
    _need_block(c)
    sc = to_vec(c.arg(0, "factor"), 3, c, "factor")
    if any(abs(x) < 1e-9 for x in sc):
        raise c.error("scale cannot be zero")
    piv = c.opt("pivot")
    m = _pivot(m_from_trs(scale=sc), to_vec(piv, 3, c, "pivot") if piv is not None else None)
    _s(c).run_in(TransformCtx(m), c)


@api("transform", "transform(pos: [..], rot: [..], scale: [..]) { ... } - combined transform (scale, then rotate, then move)")
def transform(c):
    _need_block(c)
    pos = c.opt("pos")
    rot = c.opt("rot")
    sc = c.opt("scale")
    m = m_from_trs(to_vec(pos, 3, c, "pos") if pos is not None else None,
                   to_vec(rot, 3, c, "rot") if rot is not None else None,
                   to_vec(sc, 3, c, "scale") if sc is not None else None)
    _s(c).run_in(TransformCtx(m), c)


@api("mirror", 'mirror("x"|"y"|"z", at: 0, keep: true) { ... } - build the block, plus a mirrored copy')
def mirror(c):
    s = _s(c)
    if s.domain() == "texture":
        from ..img import texgen as T
        T.mirror(s.find("texture").obj, str(c.arg(0, "axis", "h")) in ("h", "x", "horizontal"))
        return
    _need_block(c)
    axis = str(c.arg(0, "axis", "y")).lower()
    if axis not in ("x", "y", "z"):
        raise c.error("axis must be \"x\", \"y\" or \"z\"")
    at = float(c.opt("at", 0))
    sc = [1.0, 1.0, 1.0]
    sc["xyz".index(axis)] = -1.0
    piv = [0.0, 0.0, 0.0]
    piv["xyz".index(axis)] = at
    if truthy(c.opt("keep", True)):
        c.run_block()
    s.run_in(TransformCtx(_pivot(m_from_trs(scale=sc), piv)), c)


@api("repeat_around", "repeat_around(count, center: [x,y,z], axis: \"z\") { ... } - run the block count times, each copy rotated 360/count further")
def repeat_around(c):
    _need_block(c)
    n = int(c.arg(0, "count", kind="num"))
    center = to_vec(c.opt("center", [0, 0, 0]), 3, c, "center")
    axis = str(c.opt("axis", "z"))
    s = _s(c)
    for i in range(n):
        ang = [0.0, 0.0, 0.0]
        ang["xyz".index(axis)] = 360.0 * i / n
        s.run_in(TransformCtx(_pivot(m_from_trs(rotate=ang), center)), c)


@api("array", "array(count, [dx,dy,dz]) { ... } - run the block count times, each copy offset further")
def array(c):
    _need_block(c)
    n = int(c.arg(0, "count", kind="num"))
    off = to_vec(c.arg(1, "offset"), 3, c, "offset")
    s = _s(c)
    for i in range(n):
        s.run_in(TransformCtx(m_from_trs(translate=[off[0] * i, off[1] * i, off[2] * i])), c)
