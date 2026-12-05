"""Convex brushes for GoldSrc maps: planes, windings, texture axes, .map face lines."""

import math

from ..mathx import v_sub, v_cross, v_dot, v_norm, v_add, v_scale, v_len

EPS = 0.01
BOGUS = 65536.0


class Face:
    __slots__ = ("normal", "dist", "tex", "uaxis", "vaxis", "ushift", "vshift", "rot", "uscale", "vscale",
                 "winding", "points")

    def __init__(self, points, tex, uscale=1.0, vscale=1.0, ushift=0.0, vshift=0.0, rot=0.0, uaxis=None, vaxis=None):
        """points: >=3 points of the face polygon, counter-clockwise seen from OUTSIDE the brush."""
        self.points = [list(p) for p in points]
        n = None
        # robust normal from polygon (Newell's method)
        nx = ny = nz = 0.0
        pts = self.points
        for i in range(len(pts)):
            a, b = pts[i], pts[(i + 1) % len(pts)]
            nx += (a[1] - b[1]) * (a[2] + b[2])
            ny += (a[2] - b[2]) * (a[0] + b[0])
            nz += (a[0] - b[0]) * (a[1] + b[1])
        n = v_norm([nx, ny, nz])
        if n == [0.0, 0.0, 0.0]:
            raise ValueError("degenerate face (points are collinear)")
        self.normal = n
        cx = sum(p[0] for p in pts) / len(pts)
        cy = sum(p[1] for p in pts) / len(pts)
        cz = sum(p[2] for p in pts) / len(pts)
        self.dist = v_dot(n, [cx, cy, cz])
        self.tex = tex
        self.uscale, self.vscale = uscale, vscale
        self.ushift, self.vshift = ushift, vshift
        self.rot = rot
        self.uaxis, self.vaxis = uaxis, vaxis
        self.winding = None


def world_axes(n):
    """Hammer's default Valve220 world-aligned texture axes for a face normal."""
    ax, ay, az = abs(n[0]), abs(n[1]), abs(n[2])
    if az >= ax and az >= ay:
        return [1.0, 0.0, 0.0], [0.0, -1.0, 0.0]
    if ax >= ay:
        return [0.0, 1.0, 0.0], [0.0, 0.0, -1.0]
    return [1.0, 0.0, 0.0], [0.0, 0.0, -1.0]


def face_axes(n):
    """Texture axes lying in the face plane (no stretching on slopes)."""
    up = [0.0, 0.0, 1.0] if abs(n[2]) < 0.99 else [0.0, -1.0, 0.0]
    u = v_norm(v_cross(up, n)) if abs(n[2]) < 0.99 else [1.0, 0.0, 0.0]
    if abs(n[2]) >= 0.99:
        return [1.0, 0.0, 0.0], [0.0, -1.0, 0.0]
    v = v_norm(v_cross(n, u))
    return u, [-x for x in v]


def base_winding(normal, dist):
    n = normal
    ax = max(range(3), key=lambda i: abs(n[i]))
    up = [0.0, 0.0, 1.0] if ax != 2 else [1.0, 0.0, 0.0]
    d = v_dot(up, n)
    up = v_norm(v_sub(up, v_scale(n, d)))
    org = v_scale(n, dist)
    right = v_cross(up, n)
    up = v_scale(up, BOGUS)
    right = v_scale(right, BOGUS)
    p0 = v_add(v_sub(org, right), up)
    p1 = v_add(v_add(org, right), up)
    p2 = v_sub(v_add(org, right), up)
    p3 = v_sub(v_sub(org, right), up)
    return [p0, p1, p2, p3]


def clip_winding(w, normal, dist, keep_front=False):
    """Clip polygon w by plane, keep the back side (or front)."""
    out = []
    n = len(w)
    dists = [v_dot(p, normal) - dist for p in w]
    if keep_front:
        dists = [-d for d in dists]
    sides = [1 if d > EPS else (-1 if d < -EPS else 0) for d in dists]
    if all(s <= 0 for s in sides):
        return [list(p) for p in w]
    if all(s >= 0 for s in sides) and any(s > 0 for s in sides):
        return []
    for i in range(n):
        p1 = w[i]
        if sides[i] <= 0:
            out.append(list(p1))
        if sides[i] == 0:
            continue
        j = (i + 1) % n
        if sides[j] == 0 or sides[j] == sides[i]:
            continue
        p2 = w[j]
        t = dists[i] / (dists[i] - dists[j])
        out.append([p1[k] + t * (p2[k] - p1[k]) for k in range(3)])
    return out


class Brush:
    __slots__ = ("faces", "source", "entity", "flags")

    def __init__(self, faces, source=None):
        self.faces = faces
        self.source = source   # (file, line) for error messages
        self.entity = None
        self.flags = set()

    def compute_windings(self):
        """Returns list of problems (empty = ok)."""
        probs = []
        for i, f in enumerate(self.faces):
            w = base_winding(f.normal, f.dist)
            # base winding is CW from outside? ensure CCW from outside (normal by Newell == f.normal)
            if _poly_normal(w) and v_dot(_poly_normal(w), f.normal) < 0:
                w.reverse()
            for j, g in enumerate(self.faces):
                if i == j:
                    continue
                if v_dot(f.normal, g.normal) > 0.9999 and abs(f.dist - g.dist) < 0.01:
                    probs.append("duplicate plane")
                    continue
                w = clip_winding(w, g.normal, g.dist)
                if not w:
                    break
            f.winding = w if len(w) >= 3 else None
        valid = [f for f in self.faces if f.winding]
        if len(valid) < 4:
            probs.append("brush has fewer than 4 valid faces (it has no volume)")
        return probs

    def drop_unused_faces(self):
        self.faces = [f for f in self.faces if f.winding]

    def bounds(self):
        pts = [p for f in self.faces if f.winding for p in f.winding]
        if not pts:
            return None
        return ([min(p[k] for p in pts) for k in range(3)], [max(p[k] for p in pts) for k in range(3)])

    def contains(self, p, eps=0.1):
        return all(v_dot(p, f.normal) - f.dist < -eps for f in self.faces)

    def is_axial_box(self):
        return len(self.faces) == 6 and all(sum(1 for x in f.normal if abs(x) > 0.9999) == 1 for f in self.faces)

    def textures(self):
        return set(f.tex for f in self.faces)


def _poly_normal(w):
    nx = ny = nz = 0.0
    for i in range(len(w)):
        a, b = w[i], w[(i + 1) % len(w)]
        nx += (a[1] - b[1]) * (a[2] + b[2])
        ny += (a[2] - b[2]) * (a[0] + b[0])
        nz += (a[0] - b[0]) * (a[1] + b[1])
    l = math.sqrt(nx * nx + ny * ny + nz * nz)
    if l < 1e-9:
        return None
    return [nx / l, ny / l, nz / l]


def fmt(v):
    if abs(v - round(v)) < 1e-4:
        return "%d" % int(round(v))
    return ("%.4f" % v).rstrip("0").rstrip(".")


def plane_points(face):
    """3 points for the .map line, ordered so (p0-p1)x(p2-p1) points out of the brush."""
    w = face.winding or face.points
    # pick 3 well-spread vertices of the CCW-from-outside polygon
    n = len(w)
    best = None
    best_area = -1.0
    step = max(1, n // 3)
    cands = [(0, step, 2 * step)] + [(0, i, j) for i in range(1, n) for j in range(i + 1, n)][:60]
    for (i, j, k) in cands:
        if k >= n:
            continue
        a = v_len(v_cross(v_sub(w[j], w[i]), v_sub(w[k], w[i])))
        if a > best_area:
            best_area = a
            best = (w[i], w[j], w[k])
    a, b, c = best
    # CCW from outside a,b,c  ->  write c, b, a  (then (c-b)x(a-b) = +normal)
    pts = [c, b, a]
    # snap to integers when very close (compilers like integer plane points)
    out = []
    for p in pts:
        out.append([round(x) if abs(x - round(x)) < 0.002 else x for x in p])
    # verify orientation after snapping; fall back to exact points if snapping broke it
    nn = v_norm(v_cross(v_sub(out[0], out[1]), v_sub(out[2], out[1])))
    if v_dot(nn, face.normal) < 0.999:
        out = pts
    return out


def face_line(face):
    p = plane_points(face)
    u, v = face.uaxis, face.vaxis
    if u is None or v is None:
        u, v = world_axes(face.normal)
    return "( %s %s %s ) ( %s %s %s ) ( %s %s %s ) %s [ %s %s %s %s ] [ %s %s %s %s ] %s %s %s" % (
        fmt(p[0][0]), fmt(p[0][1]), fmt(p[0][2]), fmt(p[1][0]), fmt(p[1][1]), fmt(p[1][2]),
        fmt(p[2][0]), fmt(p[2][1]), fmt(p[2][2]), face.tex,
        fmt(u[0]), fmt(u[1]), fmt(u[2]), fmt(face.ushift), fmt(v[0]), fmt(v[1]), fmt(v[2]), fmt(face.vshift),
        fmt(face.rot), fmt(face.uscale), fmt(face.vscale))


def parse_face_line(line):
    """Parse a Valve220 (or classic) brush face line into (points, tex, u, v, ushift, vshift, rot, sx, sy)."""
    import re
    m = re.match(r"\s*\(\s*([^)]*)\)\s*\(\s*([^)]*)\)\s*\(\s*([^)]*)\)\s*(\S+)\s*(.*)$", line)
    if not m:
        raise ValueError("bad face line: %s" % line)
    pts = [[float(x) for x in m.group(i).split()] for i in (1, 2, 3)]
    tex = m.group(4)
    rest = m.group(5)
    if "[" in rest:
        mm = re.match(r"\[\s*([^\]]*)\]\s*\[\s*([^\]]*)\]\s*(\S+)\s+(\S+)\s+(\S+)", rest)
        ua = [float(x) for x in mm.group(1).split()]
        va = [float(x) for x in mm.group(2).split()]
        return pts, tex, ua[:3], va[:3], ua[3], va[3], float(mm.group(3)), float(mm.group(4)), float(mm.group(5))
    vals = [float(x) for x in rest.split()[:5]]
    while len(vals) < 5:
        vals.append(1.0)
    return pts, tex, None, None, vals[0], vals[1], vals[2], vals[3], vals[4]


def brush_from_planes(planes, tex="BLACK"):
    """planes: list of (normal, dist) - makes faces with temporary polygons."""
    faces = []
    for n, d in planes:
        n = v_norm(n)
        w = base_winding(n, d)
        if _poly_normal(w) and v_dot(_poly_normal(w), n) < 0:
            w.reverse()
        f = Face(w, tex)
        f.normal = n
        f.dist = d
        faces.append(f)
    return Brush(faces)
