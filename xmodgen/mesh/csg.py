"""Boolean operations on meshes (union / subtract / intersect) using BSP trees
(the classic csg.js algorithm by Evan Wallace, MIT license, ported to Python)."""

from .mesh import Mesh

EPS = 1e-5
COPLANAR, FRONT, BACK, SPANNING = 0, 1, 2, 3


class Plane:
    __slots__ = ("n", "w")

    def __init__(self, n, w):
        self.n = n
        self.w = w

    @staticmethod
    def from_points(a, b, c):
        u = [b[i] - a[i] for i in range(3)]
        v = [c[i] - a[i] for i in range(3)]
        n = [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]]
        l = (n[0] ** 2 + n[1] ** 2 + n[2] ** 2) ** 0.5
        if l < 1e-12:
            return None
        n = [x / l for x in n]
        return Plane(n, n[0] * a[0] + n[1] * a[1] + n[2] * a[2])

    def flip(self):
        self.n = [-x for x in self.n]
        self.w = -self.w

    def split(self, poly, cop_front, cop_back, front, back):
        types = []
        ptype = 0
        n, w = self.n, self.w
        for v in poly.verts:
            t = n[0] * v[0] + n[1] * v[1] + n[2] * v[2] - w
            tp = BACK if t < -EPS else (FRONT if t > EPS else COPLANAR)
            ptype |= tp
            types.append(tp)
        if ptype == COPLANAR:
            pn = poly.plane.n
            (cop_front if n[0] * pn[0] + n[1] * pn[1] + n[2] * pn[2] > 0 else cop_back).append(poly)
        elif ptype == FRONT:
            front.append(poly)
        elif ptype == BACK:
            back.append(poly)
        else:
            f, b = [], []
            vs = poly.verts
            cnt = len(vs)
            for i in range(cnt):
                j = (i + 1) % cnt
                ti, tj = types[i], types[j]
                vi, vj = vs[i], vs[j]
                if ti != BACK:
                    f.append(vi)
                if ti != FRONT:
                    b.append(vi)
                if (ti | tj) == SPANNING:
                    d = n[0] * (vj[0] - vi[0]) + n[1] * (vj[1] - vi[1]) + n[2] * (vj[2] - vi[2])
                    t = (w - (n[0] * vi[0] + n[1] * vi[1] + n[2] * vi[2])) / d
                    v = [vi[k] + (vj[k] - vi[k]) * t for k in range(3)]
                    f.append(v)
                    b.append(v)
            if len(f) >= 3:
                front.append(Poly(f, poly.mat, poly.plane))
            if len(b) >= 3:
                back.append(Poly(b, poly.mat, poly.plane))


class Poly:
    __slots__ = ("verts", "mat", "plane")

    def __init__(self, verts, mat, plane=None):
        self.verts = verts
        self.mat = mat
        self.plane = plane or Plane.from_points(verts[0], verts[1], verts[2])

    def flip(self):
        self.verts = list(reversed(self.verts))
        self.plane = Plane([-x for x in self.plane.n], -self.plane.w)


class Node:
    __slots__ = ("plane", "front", "back", "polys")

    def __init__(self, polys=None):
        self.plane = None
        self.front = None
        self.back = None
        self.polys = []
        if polys:
            self.build(polys)

    def invert(self):
        stack = [self]
        while stack:
            nd = stack.pop()
            for p in nd.polys:
                p.flip()
            if nd.plane:
                nd.plane = Plane([-x for x in nd.plane.n], -nd.plane.w)
            nd.front, nd.back = nd.back, nd.front
            if nd.front:
                stack.append(nd.front)
            if nd.back:
                stack.append(nd.back)

    def clip_polys(self, polys):
        if not self.plane:
            return list(polys)
        front, back = [], []
        for p in polys:
            self.plane.split(p, front, back, front, back)
        if self.front:
            front = self.front.clip_polys(front)
        if self.back:
            back = self.back.clip_polys(back)
        else:
            back = []
        return front + back

    def clip_to(self, bsp):
        stack = [self]
        while stack:
            nd = stack.pop()
            nd.polys = bsp.clip_polys(nd.polys)
            if nd.front:
                stack.append(nd.front)
            if nd.back:
                stack.append(nd.back)

    def all_polys(self):
        out = []
        stack = [self]
        while stack:
            nd = stack.pop()
            out.extend(nd.polys)
            if nd.front:
                stack.append(nd.front)
            if nd.back:
                stack.append(nd.back)
        return out

    def build(self, polys):
        work = [(self, polys)]
        while work:
            nd, ps = work.pop()
            if not ps:
                continue
            if not nd.plane:
                nd.plane = Plane(list(ps[0].plane.n), ps[0].plane.w)
            front, back = [], []
            for p in ps:
                nd.plane.split(p, nd.polys, nd.polys, front, back)
            if front:
                if not nd.front:
                    nd.front = Node()
                work.append((nd.front, front))
            if back:
                if not nd.back:
                    nd.back = Node()
                work.append((nd.back, back))


def to_polys(mesh):
    out = []
    for fi, tri, _ in mesh.triangles():
        vs = [list(mesh.verts[i]) for i in tri]
        if Plane.from_points(*vs) is None:
            continue
        out.append(Poly(vs, mesh.faces[fi].mat))
    return out


def from_polys(polys, smooth_angle=40.0):
    m = Mesh(smooth_angle=smooth_angle)
    for p in polys:
        idx = [m.add_vert(v) for v in p.verts]
        m.add_face(idx, p.mat)
    return m.welded(1e-4)


def _op(a, b, kind):
    pa = to_polys(a)
    pb = to_polys(b)
    # surfaces created by the cutter inherit the target's material unless the cutter has its own
    mats = [p.mat for p in pa if p.mat is not None]
    if mats:
        main = max(set(mats), key=mats.count)
        for p in pb:
            if p.mat is None:
                p.mat = main
    # Only polygons near the cutter take part in the clipping: far polygons are copied untouched.
    # (A BSP splits every polygon that straddles any cutter plane, even far away - this keeps
    # the triangle count low.)  The FULL solid is still used to classify the other operand.
    bb = _bbox(pb, 0.01)
    near, far = [], []
    for p in pa:
        (near if _overlap(_bbox([p], 0.0), bb) else far).append(p)
    Afull = Node([Poly(list(p.verts), p.mat, p.plane) for p in pa])
    A = Node(near)
    B = Node(pb)
    if kind == "union":
        A.clip_to(B)
        B.clip_to(Afull)
        B.invert()
        B.clip_to(A)
        B.invert()
        A.build(B.all_polys())
        out = A.all_polys() + far
    elif kind == "subtract":
        A.invert()
        Afull.invert()
        A.clip_to(B)
        B.clip_to(Afull)
        B.invert()
        B.clip_to(A)
        B.invert()
        A.build(B.all_polys())
        A.invert()
        out = A.all_polys() + far
    else:
        A.invert()
        Afull.invert()
        B.clip_to(Afull)
        B.invert()
        A.clip_to(B)
        B.clip_to(A)
        A.build(B.all_polys())
        A.invert()
        out = A.all_polys()
    return from_polys(out, min(a.smooth_angle, b.smooth_angle))


def _bbox(polys, pad):
    mn = [1e30] * 3
    mx = [-1e30] * 3
    for p in polys:
        for v in p.verts:
            for k in range(3):
                if v[k] < mn[k]:
                    mn[k] = v[k]
                if v[k] > mx[k]:
                    mx[k] = v[k]
    return ([x - pad for x in mn], [x + pad for x in mx])


def _overlap(a, b):
    return all(a[0][k] <= b[1][k] and a[1][k] >= b[0][k] for k in range(3))


def union(a, b):
    return _op(a, b, "union")


def subtract(a, b):
    return _op(a, b, "subtract")


def intersect(a, b):
    return _op(a, b, "intersect")
