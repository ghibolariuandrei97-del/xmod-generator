"""Mesh constructors: smooth / beveled primitives, lathe, sweep, loft, beveled extrusion,
and 2D shape + path helpers."""

import math

from .mesh import Mesh, Face, MeshError
from ..mathx import v_add, v_sub, v_scale, v_dot, v_cross, v_norm, v_len


# ----------------------------------------------------------------- 2D shapes & paths

def circle2d(r, n=32, start=0.0):
    return [[r * math.cos(math.radians(start) + 2 * math.pi * i / n), r * math.sin(math.radians(start) + 2 * math.pi * i / n)] for i in range(n)]


def ellipse2d(rx, ry, n=32):
    return [[rx * math.cos(2 * math.pi * i / n), ry * math.sin(2 * math.pi * i / n)] for i in range(n)]


def rect2d(w, h):
    return [[-w / 2, -h / 2], [w / 2, -h / 2], [w / 2, h / 2], [-w / 2, h / 2]]


def rounded_rect2d(w, h, r, seg=4):
    r = max(0.0, min(r, w / 2 - 1e-4, h / 2 - 1e-4))
    if r <= 1e-6:
        return rect2d(w, h)
    out = []
    cx = [w / 2 - r, -w / 2 + r, -w / 2 + r, w / 2 - r]
    cy = [h / 2 - r, h / 2 - r, -h / 2 + r, -h / 2 + r]
    for q in range(4):
        a0 = q * 90.0
        for i in range(seg + 1):
            a = math.radians(a0 + 90.0 * i / seg)
            out.append([cx[q] + r * math.cos(a), cy[q] + r * math.sin(a)])
    # counter-clockwise starting at the top right going left - reorder so it starts at +x
    return _dedupe2d(out)


def _dedupe2d(pts, eps=1e-6):
    out = []
    for p in pts:
        if not out or abs(out[-1][0] - p[0]) > eps or abs(out[-1][1] - p[1]) > eps:
            out.append(list(p))
    if len(out) > 2 and abs(out[0][0] - out[-1][0]) <= eps and abs(out[0][1] - out[-1][1]) <= eps:
        out.pop()
    return out


def area2d(pts):
    return 0.5 * sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1] for i in range(len(pts)))


def ccw(pts):
    return pts if area2d(pts) >= 0 else list(reversed(pts))


def catmull_rom(points, n=8, closed=False):
    """Smooth curve through control points (2D or 3D)."""
    pts = [list(p) for p in points]
    if len(pts) < 3:
        return pts
    dim = len(pts[0])
    out = []
    count = len(pts) if closed else len(pts) - 1
    for i in range(count):
        p0 = pts[(i - 1) % len(pts)] if closed else pts[max(0, i - 1)]
        p1 = pts[i % len(pts)]
        p2 = pts[(i + 1) % len(pts)]
        p3 = pts[(i + 2) % len(pts)] if closed else pts[min(len(pts) - 1, i + 2)]
        for s in range(n):
            t = s / float(n)
            t2, t3 = t * t, t * t * t
            out.append([0.5 * ((2 * p1[k]) + (-p0[k] + p2[k]) * t + (2 * p0[k] - 5 * p1[k] + 4 * p2[k] - p3[k]) * t2
                               + (-p0[k] + 3 * p1[k] - 3 * p2[k] + p3[k]) * t3) for k in range(dim)])
    if not closed:
        out.append(list(pts[-1]))
    return out


def bezier(points, n=16):
    """Bezier curve of any degree through control points."""
    pts = [list(p) for p in points]
    out = []
    for s in range(n + 1):
        t = s / float(n)
        q = [list(p) for p in pts]
        while len(q) > 1:
            q = [[q[i][k] + (q[i + 1][k] - q[i][k]) * t for k in range(len(q[0]))] for i in range(len(q) - 1)]
        out.append(q[0])
    return out


def offset2d(pts, d):
    """Offset a closed CCW polygon outward by d (negative = inward), miter joins."""
    n = len(pts)
    out = []
    for i in range(n):
        p0, p1, p2 = pts[i - 1], pts[i], pts[(i + 1) % n]
        e1 = [p1[0] - p0[0], p1[1] - p0[1]]
        e2 = [p2[0] - p1[0], p2[1] - p1[1]]
        l1 = math.hypot(*e1) or 1.0
        l2 = math.hypot(*e2) or 1.0
        n1 = [e1[1] / l1, -e1[0] / l1]
        n2 = [e2[1] / l2, -e2[0] / l2]
        m = [n1[0] + n2[0], n1[1] + n2[1]]
        ml = math.hypot(*m)
        if ml < 1e-9:
            m = n1
            ml = 1.0
        m = [m[0] / ml, m[1] / ml]
        cosh = m[0] * n1[0] + m[1] * n1[1]
        k = d / max(0.25, cosh)
        out.append([p1[0] + m[0] * k, p1[1] + m[1] * k])
    return out


def resample(path, n):
    """Resample a polyline to n points evenly spaced by length."""
    lens = [0.0]
    for i in range(1, len(path)):
        lens.append(lens[-1] + v_len([path[i][k] - path[i - 1][k] for k in range(len(path[0]))] + [0] * (3 - len(path[0]))))
    total = lens[-1] or 1.0
    out = []
    j = 0
    for s in range(n):
        t = total * s / (n - 1)
        while j < len(lens) - 2 and lens[j + 1] < t:
            j += 1
        seg = (lens[j + 1] - lens[j]) or 1.0
        f = (t - lens[j]) / seg
        out.append([path[j][k] + (path[j + 1][k] - path[j][k]) * f for k in range(len(path[0]))])
    return out


# ----------------------------------------------------------------- primitives

def box(mn, mx):
    x0, y0, z0 = mn
    x1, y1, z1 = mx
    m = Mesh(smooth_angle=30)
    vs = [[x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0], [x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1]]
    for v in vs:
        m.add_vert(v)
    for q in ((0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)):
        m.add_face(q)
    return m


def rounded_box(mn, mx, radius=2.0, segments=3):
    """Box with rounded edges and corners - clean quads, smooth shading."""
    seg = max(1, int(segments))
    r = max(0.0, min(radius, *[(mx[k] - mn[k]) / 2 - 1e-4 for k in range(3)]))
    if r <= 1e-6:
        return box(mn, mx)
    inner_mn = [mn[k] + r for k in range(3)]
    inner_mx = [mx[k] - r for k in range(3)]
    samples = [(0, -1.0 + i / float(seg)) for i in range(seg + 1)] + [(1, i / float(seg)) for i in range(seg + 1)]
    L = len(samples)
    m = Mesh(smooth_angle=70)
    cache = {}

    def vid(c):
        key = tuple(c)
        i = cache.get(key)
        if i is None:
            d = v_norm([c[k][1] for k in range(3)])
            p = [(inner_mx[k] if c[k][0] else inner_mn[k]) + d[k] * r for k in range(3)]
            i = m.add_vert(p)
            cache[key] = i
        return i
    for axis in range(3):
        a1, a2 = [(1, 2), (2, 0), (0, 1)][axis]
        for sign in (0, 1):
            fixed = (sign, 1.0) if sign else (0, -1.0)
            for i in range(L - 1):
                for j in range(L - 1):
                    quad = []
                    for (di, dj) in ((0, 0), (1, 0), (1, 1), (0, 1)):
                        c = [None, None, None]
                        c[axis] = fixed
                        c[a1] = samples[i + di]
                        c[a2] = samples[j + dj]
                        quad.append(vid(c))
                    if not sign:
                        quad.reverse()
                    u = []
                    for q in quad:
                        if q not in u:
                            u.append(q)
                    if len(u) >= 3:
                        m.add_face(u)
    return m.welded(1e-5)


def lathe(profile, segments=32, axis="z", base=(0, 0, 0), closed=False, angle=360.0, start=0.0):
    """Spin a profile of [radius, height] points around an axis. Points with radius 0 become poles.
    closed=True connects the last profile point back to the first (rings, tubes, tyres)."""
    seg = max(3, int(segments))
    full = abs(angle) >= 359.999
    prof = [list(p) for p in profile]
    U, V, W = _frame(axis)
    m = Mesh(smooth_angle=50)
    cols = seg if full else seg + 1
    rows = []
    for (r, h) in prof:
        row = []
        if abs(r) < 1e-9:
            idx = m.add_vert([base[k] + W[k] * h for k in range(3)])
            row = [idx] * cols
        else:
            for i in range(cols):
                a = math.radians(start + angle * i / seg)
                ca, sa = math.cos(a), math.sin(a)
                row.append(m.add_vert([base[k] + U[k] * r * ca + V[k] * r * sa + W[k] * h for k in range(3)]))
        rows.append(row)
    nrows = len(rows)
    ring_pairs = [(j, j + 1) for j in range(nrows - 1)]
    if closed:
        ring_pairs.append((nrows - 1, 0))
    for (ja, jb) in ring_pairs:
        ra, rb = rows[ja], rows[jb]
        for i in range(seg):
            i2 = (i + 1) % cols if full else i + 1
            q = [ra[i], ra[i2], rb[i2], rb[i]]
            # orientation: profile goes bottom->top with positive radius -> outward faces
            u = []
            for x in q:
                if x not in u:
                    u.append(x)
            if len(u) >= 3:
                m.add_face(u)
    # fix orientation so faces point away from the axis
    return _orient_out(m, base, W)


def _orient_out(m, base, W):
    """Flip all faces if the majority point toward the axis."""
    score = 0.0
    for f in m.faces[: min(len(m.faces), 64)]:
        n = m.face_normal(f)
        c = m.face_center(f)
        rel = v_sub(c, base)
        radial = v_sub(rel, v_scale(W, v_dot(rel, W)))
        if v_len(radial) < 1e-6:
            radial = v_scale(W, v_dot(rel, W))
        score += v_dot(n, radial)
    if score < 0:
        return m.flipped()
    return m


def _frame(axis):
    if axis == "x":
        return [0, 1, 0], [0, 0, 1], [1, 0, 0]
    if axis == "y":
        return [0, 0, 1], [1, 0, 0], [0, 1, 0]
    return [1, 0, 0], [0, 1, 0], [0, 0, 1]


def cylinder(base, radius, height, segments=32, bevel=0.0, bevel_segments=2, radius2=None, axis="z", caps=True):
    r2 = radius if radius2 is None else radius2
    b = max(0.0, min(bevel, radius * 0.49, r2 * 0.49, height * 0.49))
    prof = []
    if caps:
        prof.append([0.0, 0.0])
    if b > 0:
        for i in range(bevel_segments + 1):
            a = -math.pi / 2 + (math.pi / 2) * i / bevel_segments
            prof.append([radius - b + b * math.cos(a), b + b * math.sin(a)])
        for i in range(bevel_segments + 1):
            a = (math.pi / 2) * i / bevel_segments
            prof.append([r2 - b + b * math.cos(a), height - b + b * math.sin(a)])
    else:
        prof.append([radius, 0.0])
        prof.append([r2, height])
    if caps:
        prof.append([0.0, height])
    m = lathe(prof, segments, axis, base)
    if b <= 0:
        m = m.mark_sharp_by_angle(60)
    return m


def cone(base, radius, height, segments=32, axis="z"):
    return lathe([[0.0, 0.0], [radius, 0.0], [0.0, height]], segments, axis, base).mark_sharp_by_angle(70)


def sphere(center, radius, segments=32, rings=16, scale=(1, 1, 1)):
    prof = []
    for j in range(rings + 1):
        a = -math.pi / 2 + math.pi * j / rings
        prof.append([radius * math.cos(a), radius * math.sin(a)])
    prof[0][0] = 0.0
    prof[-1][0] = 0.0
    m = lathe(prof, segments, "z", (0, 0, 0))
    m.smooth_angle = 80
    return m.scaled(list(scale)).translated(center)


def capsule(a, b, radius, segments=24, rings=6, radius2=None):
    """Rounded cylinder between points a and b (fingers, limbs, handles)."""
    r2 = radius if radius2 is None else radius2
    d = v_sub(b, a)
    L = v_len(d)
    prof = []
    for j in range(rings + 1):
        t = -math.pi / 2 + (math.pi / 2) * j / rings
        prof.append([radius * math.cos(t), radius * math.sin(t)])
    for j in range(rings + 1):
        t = (math.pi / 2) * j / rings
        prof.append([r2 * math.cos(t), L + r2 * math.sin(t)])
    prof[0][0] = 0.0
    prof[-1][0] = 0.0
    m = lathe(prof, segments, "z", (0, 0, 0))
    m.smooth_angle = 80
    return _align_z_to(m, a, d)


def _align_z_to(m, origin, direction):
    z = v_norm(direction)
    if v_len(z) < 1e-9:
        return m.translated(origin)
    up = [0, 0, 1] if abs(z[2]) < 0.99 else [1, 0, 0]
    x = v_norm(v_cross(up, z))
    y = v_cross(z, x)
    return m.mapped(lambda v: [origin[k] + x[k] * v[0] + y[k] * v[1] + z[k] * v[2] for k in range(3)])


def torus(center, radius, thickness, segments=32, sides=12):
    prof = [[radius + thickness * math.cos(2 * math.pi * i / sides), thickness * math.sin(2 * math.pi * i / sides)] for i in range(sides)]
    m = lathe(prof, segments, "z", (0, 0, 0), closed=True)
    m.smooth_angle = 80
    # orient: lathe orientation check uses radial direction from axis which works for torus outer half
    return m.translated(center)


def tube(base, outer, inner, height, segments=32, bevel=0.0, axis="z"):
    b = max(0.0, min(bevel, (outer - inner) / 2.01, height / 2.01))
    if b > 0:
        prof = [[inner + b, 0], [outer - b, 0], [outer, b], [outer, height - b], [outer - b, height], [inner + b, height], [inner, height - b], [inner, b]]
    else:
        prof = [[inner, 0], [outer, 0], [outer, height], [inner, height]]
    m = lathe(prof, segments, axis, base, closed=True)
    return _fix_tube(m, base, axis).mark_sharp_by_angle(50)


def _fix_tube(m, base, axis):
    # faces of the inner wall must point to the axis: orientation by profile winding (CCW in r-h plane = outward)
    return m


def grid(w, h, nx=1, ny=1, center=(0, 0, 0)):
    m = Mesh(smooth_angle=60)
    for j in range(ny + 1):
        for i in range(nx + 1):
            m.add_vert([center[0] - w / 2 + w * i / nx, center[1] - h / 2 + h * j / ny, center[2]])
    for j in range(ny):
        for i in range(nx):
            a = j * (nx + 1) + i
            m.add_face([a, a + 1, a + nx + 2, a + nx + 1])
    return m


# ----------------------------------------------------------------- extrusion with bevel

def extrude(shape, depth, bevel=0.0, bevel_segments=2, z0=0.0, caps=True, smooth=False):
    """Extrude a closed 2D outline (counter-clockwise) along +Z from z0 by depth, with rounded/chamfered edges."""
    from ..mdl.shapes import triangulate
    pts = ccw(_dedupe2d(shape))
    if len(pts) < 3:
        raise MeshError("extrude needs at least 3 outline points")
    b = max(0.0, min(bevel, depth / 2.01))
    layers = []          # (offset, z)
    if b > 0:
        n = max(1, int(bevel_segments))
        for i in range(n + 1):
            a = math.pi / 2 * i / n
            layers.append((-b + b * math.sin(a) if False else -b * (1 - math.sin(a)), z0 + b - b * math.cos(a)))
        for i in range(n + 1):
            a = math.pi / 2 * i / n
            layers.append((-b * (1 - math.cos(a)), z0 + depth - b + b * math.sin(a)))
    else:
        layers = [(0.0, z0), (0.0, z0 + depth)]
    m = Mesh(smooth_angle=45 if not smooth else 80)
    rings = []
    for off, z in layers:
        ring2 = offset2d(pts, off) if abs(off) > 1e-9 else pts
        rings.append([m.add_vert([p[0], p[1], z]) for p in ring2])
    n = len(pts)
    for j in range(len(rings) - 1):
        ra, rb = rings[j], rings[j + 1]
        for i in range(n):
            i2 = (i + 1) % n
            m.add_face([ra[i], ra[i2], rb[i2], rb[i]])
    if caps:
        top = rings[-1]
        bot = rings[0]
        tp = [m.verts[i][:2] for i in top]
        for (a, bb, c) in triangulate(tp):
            ia = top[tp.index(a)]
            ib = top[tp.index(bb)]
            ic = top[tp.index(c)]
            m.add_face([ia, ib, ic])
        bp = [m.verts[i][:2] for i in bot]
        for (a, bb, c) in triangulate(bp):
            m.add_face([bot[bp.index(a)], bot[bp.index(c)], bot[bp.index(bb)]])
    if b <= 0:
        m = m.mark_sharp_by_angle(50)
    return m


# ----------------------------------------------------------------- sweep & loft

def path_frames(path, up=None):
    """Parallel-transport frames along a 3D path: list of (point, tangent, normal, binormal)."""
    pts = [list(p) for p in path]
    n = len(pts)
    tans = []
    for i in range(n):
        a = pts[max(0, i - 1)]
        b = pts[min(n - 1, i + 1)]
        tans.append(v_norm(v_sub(b, a)))
    up = up or ([0, 0, 1] if abs(tans[0][2]) < 0.9 else [1, 0, 0])
    nrm = v_norm(v_cross(up, tans[0]))
    if v_len(nrm) < 1e-6:
        nrm = v_norm(v_cross([0, 1, 0], tans[0]))
    frames = []
    for i in range(n):
        t = tans[i]
        if i > 0:
            # transport previous normal
            prev = tans[i - 1]
            axis = v_cross(prev, t)
            s = v_len(axis)
            if s > 1e-9:
                axis = v_scale(axis, 1 / s)
                ang = math.atan2(s, v_dot(prev, t))
                nrm = _rot_axis(nrm, axis, ang)
        bn = v_cross(t, nrm)
        frames.append((pts[i], t, nrm, bn))
    return frames


def _rot_axis(v, k, a):
    c, s = math.cos(a), math.sin(a)
    return [v[i] * c + v_cross(k, v)[i] * s + k[i] * v_dot(k, v) * (1 - c) for i in range(3)]


def sweep(shape, path, twist=0.0, scale_end=1.0, caps=True, closed_path=False, scales=None, up=None):
    """Move a 2D cross-section along a 3D path (handles, cables, guards, rails, trims).
    shape points are [x, y] in the section plane; x follows the path normal, y the binormal."""
    from ..mdl.shapes import triangulate
    prof = ccw(_dedupe2d(shape))
    frames = path_frames(path, up)
    m = Mesh(smooth_angle=50)
    rings = []
    N = len(frames)
    for i, (p, t, nrm, bn) in enumerate(frames):
        f = i / float(max(1, N - 1))
        if scales:
            if len(scales) == len(frames):
                sc = scales[i]
            else:                                   # fewer values: spread them evenly along the path
                q = f * (len(scales) - 1)
                j = min(int(q), len(scales) - 2) if len(scales) > 1 else 0
                sc = scales[0] if len(scales) == 1 else scales[j] + (scales[j + 1] - scales[j]) * (q - j)
        else:
            sc = 1.0 + (scale_end - 1.0) * f
        ang = math.radians(twist * f)
        ca, sa = math.cos(ang), math.sin(ang)
        ring = []
        for (x, y) in prof:
            xr = (x * ca - y * sa) * sc
            yr = (x * sa + y * ca) * sc
            ring.append(m.add_vert([p[k] + nrm[k] * xr + bn[k] * yr for k in range(3)]))
        rings.append(ring)
    n = len(prof)
    pairs = [(j, j + 1) for j in range(N - 1)]
    if closed_path:
        pairs.append((N - 1, 0))
    for ja, jb in pairs:
        ra, rb = rings[ja], rings[jb]
        for i in range(n):
            i2 = (i + 1) % n
            m.add_face([ra[i], rb[i], rb[i2], ra[i2]])
    if caps and not closed_path:
        tp = [list(q) for q in prof]
        tris = triangulate(tp)
        for (a, b, c) in tris:
            ia, ib, ic = tp.index(a), tp.index(b), tp.index(c)
            m.add_face([rings[0][ia], rings[0][ib], rings[0][ic]])
            m.add_face([rings[-1][ia], rings[-1][ic], rings[-1][ib]])
    return _orient_sweep(m)


def _orient_sweep(m):
    # outward check via signed volume
    vol = 0.0
    for fi, (a, b, c) in [(x[0], x[1]) for x in m.triangles()]:
        pa, pb, pc = m.verts[a], m.verts[b], m.verts[c]
        vol += v_dot(pa, v_cross(pb, pc))
    if vol < 0:
        return m.flipped()
    return m


def loft(sections, caps=True, smooth=True):
    """Skin between 3D rings of points (same count each): e.g. a knife blade from several outlines."""
    from ..mdl.shapes import triangulate
    m = Mesh(smooth_angle=50 if smooth else 30)
    rings = [[m.add_vert(p) for p in s] for s in sections]
    n = len(sections[0])
    for s in sections:
        if len(s) != n:
            raise MeshError("loft sections must all have the same number of points")
    for j in range(len(rings) - 1):
        ra, rb = rings[j], rings[j + 1]
        for i in range(n):
            i2 = (i + 1) % n
            m.add_face([ra[i], ra[i2], rb[i2], rb[i]])
    if caps:
        for ring, rev in ((rings[0], True), (rings[-1], False)):
            f = list(reversed(ring)) if rev else list(ring)
            m.add_face(f)
    return _orient_sweep(m)
