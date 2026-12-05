"""Mesh primitive generators for models.

Every generator returns a list of triangles; a triangle is a tuple of three
(position, normal, uv) corners wound counter-clockwise when seen from outside.
UVs are 0..1 with v=0 at the TOP of the texture, remapped into `uv` =
[u0, v0, u1, v1] (a sub-rectangle of the texture, for atlases).
"""

import math

from ..mathx import v_sub, v_cross, v_norm, v_add, v_scale


def _remap(uv, rect):
    u0, v0, u1, v1 = rect
    return (u0 + (u1 - u0) * uv[0], v0 + (v1 - v0) * uv[1])


def quad_tris(a, b, c, d, uva, uvb, uvc, uvd, normal=None):
    """a b c d counter-clockwise from outside."""
    n = normal or v_norm(v_cross(v_sub(b, a), v_sub(c, a)))
    if n == [0.0, 0.0, 0.0]:
        n = v_norm(v_cross(v_sub(c, a), v_sub(d, a)))
    return [((a, n, uva), (b, n, uvb), (c, n, uvc)), ((a, n, uva), (c, n, uvc), (d, n, uvd))]


def tri(a, b, c, uva=(0, 1), uvb=(1, 1), uvc=(0.5, 0)):
    n = v_norm(v_cross(v_sub(b, a), v_sub(c, a)))
    return [((a, n, uva), (b, n, uvb), (c, n, uvc))]


BOX_FACES = ("top", "bottom", "front", "back", "left", "right")


def box(mn, mx, uv=(0, 0, 1, 1), face_uv=None, faces=None, tile=False, texel=None):
    """Axis-aligned box. Faces: top(+Z) bottom(-Z) front(+X) back(-X) left(+Y) right(-Y).
    face_uv: {face: [u0,v0,u1,v1]}. faces: list of faces to keep (others are skipped).
    tile: if a number, UVs repeat every `tile` units (world-scaled)."""
    x0, y0, z0 = mn
    x1, y1, z1 = mx
    face_uv = face_uv or {}
    out = []

    def rect_for(name, w, h):
        r = face_uv.get(name, uv)
        if tile:
            return (0.0, 0.0, w / float(tile), h / float(tile)) if r == (0, 0, 1, 1) or r == [0, 0, 1, 1] else r
        return r

    def add(name, a, b, c, d, w, h):
        if faces is not None and name not in faces:
            return
        r = rect_for(name, w, h)
        # a=bottom-left, b=bottom-right, c=top-right, d=top-left (as seen from outside)
        out.extend(quad_tris(b, a, d, c, _remap((0, 1), r), _remap((1, 1), r), _remap((1, 0), r), _remap((0, 0), r)))

    dx, dy, dz = x1 - x0, y1 - y0, z1 - z0
    # +X front: seen from +X, right is -Y... use: left=+Y side, so going from y1 to y0
    add("front", [x1, y1, z0], [x1, y0, z0], [x1, y0, z1], [x1, y1, z1], dy, dz)
    add("back", [x0, y0, z0], [x0, y1, z0], [x0, y1, z1], [x0, y0, z1], dy, dz)
    add("left", [x0, y1, z0], [x1, y1, z0], [x1, y1, z1], [x0, y1, z1], dx, dz)
    add("right", [x1, y0, z0], [x0, y0, z0], [x0, y0, z1], [x1, y0, z1], dx, dz)
    add("top", [x0, y0, z1], [x0, y1, z1], [x1, y1, z1], [x1, y0, z1], dy, dx)
    add("bottom", [x1, y0, z0], [x1, y1, z0], [x0, y1, z0], [x0, y0, z0], dy, dx)
    return out


def _axis_frame(axis):
    """Return (u, v, w) unit vectors where w is the primitive's 'up' axis."""
    if axis == "x":
        return [0, 1, 0], [0, 0, 1], [1, 0, 0]
    if axis == "y":
        return [0, 0, 1], [1, 0, 0], [0, 1, 0]
    return [1, 0, 0], [0, 1, 0], [0, 0, 1]


def _p(base, U, V, W, a, b, c):
    return [base[k] + U[k] * a + V[k] * b + W[k] * c for k in range(3)]


def cylinder(base, radius, height, segments=12, radius2=None, caps=True, smooth=True,
             uv=(0, 0, 1, 1), cap_uv=None, axis="z", angle=360.0, start_angle=0.0):
    r1 = radius
    r2 = radius if radius2 is None else radius2
    U, V, W = _axis_frame(axis)
    segments = max(3, int(segments))
    full = abs(angle) >= 359.999
    out = []
    slope = (r1 - r2) / float(height) if height else 0.0
    ring = []
    for i in range(segments + 1):
        a = math.radians(start_angle + angle * i / segments)
        ca, sa = math.cos(a), math.sin(a)
        n = v_norm(_p([0, 0, 0], U, V, W, ca, sa, slope))
        ring.append((ca, sa, n, i / float(segments)))
    for i in range(segments):
        ca0, sa0, n0, t0 = ring[i]
        ca1, sa1, n1, t1 = ring[i + 1]
        b0 = _p(base, U, V, W, r1 * ca0, r1 * sa0, 0)
        b1 = _p(base, U, V, W, r1 * ca1, r1 * sa1, 0)
        t0p = _p(base, U, V, W, r2 * ca0, r2 * sa0, height)
        t1p = _p(base, U, V, W, r2 * ca1, r2 * sa1, height)
        if not smooth:
            fn = v_norm(_p([0, 0, 0], U, V, W, (ca0 + ca1) / 2, (sa0 + sa1) / 2, slope))
            n0 = n1 = fn
        uvb0 = _remap((t0, 1), uv)
        uvb1 = _remap((t1, 1), uv)
        uvt0 = _remap((t0, 0), uv)
        uvt1 = _remap((t1, 0), uv)
        if r2 > 1e-6 and r1 > 1e-6:
            out.append(((b0, n0, uvb0), (b1, n1, uvb1), (t1p, n1, uvt1)))
            out.append(((b0, n0, uvb0), (t1p, n1, uvt1), (t0p, n0, uvt0)))
        elif r2 <= 1e-6:
            tip = _p(base, U, V, W, 0, 0, height)
            out.append(((b0, n0, uvb0), (b1, n1, uvb1), (tip, v_norm(v_add(n0, n1)), _remap(((t0 + t1) / 2, 0), uv))))
        else:
            bot = _p(base, U, V, W, 0, 0, 0)
            out.append(((bot, v_norm(v_add(n0, n1)), _remap(((t0 + t1) / 2, 1), uv)), (t1p, n1, uvt1), (t0p, n0, uvt0)))
    if caps:
        cu = cap_uv or uv
        down = [-W[0], -W[1], -W[2]]
        top_c = _p(base, U, V, W, 0, 0, height)
        for i in range(segments):
            ca0, sa0, _, _ = ring[i]
            ca1, sa1, _, _ = ring[i + 1]
            if r1 > 1e-6:
                p0 = _p(base, U, V, W, r1 * ca0, r1 * sa0, 0)
                p1 = _p(base, U, V, W, r1 * ca1, r1 * sa1, 0)
                out.append(((list(base), down, _remap((0.5, 0.5), cu)),
                            (p1, down, _remap((0.5 + ca1 / 2, 0.5 + sa1 / 2), cu)),
                            (p0, down, _remap((0.5 + ca0 / 2, 0.5 + sa0 / 2), cu))))
            if r2 > 1e-6:
                p0 = _p(base, U, V, W, r2 * ca0, r2 * sa0, height)
                p1 = _p(base, U, V, W, r2 * ca1, r2 * sa1, height)
                out.append(((top_c, list(W), _remap((0.5, 0.5), cu)),
                            (p0, list(W), _remap((0.5 + ca0 / 2, 0.5 - sa0 / 2), cu)),
                            (p1, list(W), _remap((0.5 + ca1 / 2, 0.5 - sa1 / 2), cu))))
        if not full:
            # close the slice
            for ca, sa, flip in ((ring[0][0], ring[0][1], True), (ring[-1][0], ring[-1][1], False)):
                a = list(base)
                b = _p(base, U, V, W, r1 * ca, r1 * sa, 0)
                c = _p(base, U, V, W, r2 * ca, r2 * sa, height)
                d = _p(base, U, V, W, 0, 0, height)
                if flip:
                    out.extend(quad_tris(a, d, c, b, _remap((0, 1), cu), _remap((0, 0), cu), _remap((1, 0), cu), _remap((1, 1), cu)))
                else:
                    out.extend(quad_tris(a, b, c, d, _remap((0, 1), cu), _remap((1, 1), cu), _remap((1, 0), cu), _remap((0, 0), cu)))
    return out


def sphere(center, radius, segments=12, rings=8, uv=(0, 0, 1, 1), scale=(1, 1, 1), smooth=True,
           hemisphere=False):
    segments = max(3, int(segments))
    rings = max(2, int(rings))
    sx, sy, sz = scale
    out = []
    lat_end = 90.0 if hemisphere else 180.0

    def point(i, j):
        lat = math.radians(lat_end * j / rings)  # 0 = north pole
        lon = math.radians(360.0 * i / segments)
        n = [math.sin(lat) * math.cos(lon), math.sin(lat) * math.sin(lon), math.cos(lat)]
        p = [center[0] + n[0] * radius * sx, center[1] + n[1] * radius * sy, center[2] + n[2] * radius * sz]
        nn = v_norm([n[0] / max(1e-6, sx), n[1] / max(1e-6, sy), n[2] / max(1e-6, sz)])
        return p, nn, _remap((i / float(segments), j / float(rings)), uv)

    for j in range(rings):
        for i in range(segments):
            a = point(i, j)
            b = point(i, j + 1)
            c = point(i + 1, j + 1)
            d = point(i + 1, j)
            if j == 0:
                tris = [(a, b, c)]
            elif j == rings - 1 and not hemisphere:
                tris = [(a, b, d)]
            else:
                tris = [(a, b, c), (a, c, d)]
            for t in tris:
                if not smooth:
                    fn = v_norm(v_cross(v_sub(t[1][0], t[0][0]), v_sub(t[2][0], t[0][0])))
                    t = tuple((c_[0], fn, c_[2]) for c_ in t)
                out.append(t)
    if hemisphere:
        # flat bottom cap
        down = [0.0, 0.0, -1.0]
        for i in range(segments):
            p0 = point(i, rings)[0]
            p1 = point(i + 1, rings)[0]
            out.append(((list(center), down, _remap((0.5, 0.5), uv)), (p1, down, _remap((0.5, 0.5), uv)), (p0, down, _remap((0.5, 0.5), uv))))
    return out


def torus(center, major, minor, segments=16, sides=8, uv=(0, 0, 1, 1)):
    out = []

    def point(i, j):
        u = math.radians(360.0 * i / segments)
        v = math.radians(360.0 * j / sides)
        cx, cy = math.cos(u), math.sin(u)
        n = [math.cos(v) * cx, math.cos(v) * cy, math.sin(v)]
        p = [center[0] + (major + minor * math.cos(v)) * cx, center[1] + (major + minor * math.cos(v)) * cy,
             center[2] + minor * math.sin(v)]
        return p, n, _remap((i / float(segments), j / float(sides)), uv)

    for i in range(segments):
        for j in range(sides):
            a, b, c, d = point(i, j), point(i + 1, j), point(i + 1, j + 1), point(i, j + 1)
            out.append((a, b, c))
            out.append((a, c, d))
    return out


def tube(base, outer, inner, height, segments=12, uv=(0, 0, 1, 1), axis="z"):
    out = cylinder(base, outer, height, segments, caps=False, uv=uv, axis=axis)
    inside = cylinder(base, inner, height, segments, caps=False, uv=uv, axis=axis)
    for t in inside:
        out.append(tuple((c[0], [-x for x in c[1]], c[2]) for c in (t[0], t[2], t[1])))
    U, V, W = _axis_frame(axis)
    segments = max(3, int(segments))
    for z, n, flip in ((0, [-W[0], -W[1], -W[2]], True), (height, list(W), False)):
        for i in range(segments):
            a0 = math.radians(360.0 * i / segments)
            a1 = math.radians(360.0 * (i + 1) / segments)
            o0 = _p(base, U, V, W, outer * math.cos(a0), outer * math.sin(a0), z)
            o1 = _p(base, U, V, W, outer * math.cos(a1), outer * math.sin(a1), z)
            i0 = _p(base, U, V, W, inner * math.cos(a0), inner * math.sin(a0), z)
            i1 = _p(base, U, V, W, inner * math.cos(a1), inner * math.sin(a1), z)
            q = (i0, o0, o1, i1) if not flip else (i0, i1, o1, o0)
            out.extend(quad_tris(q[0], q[1], q[2], q[3], _remap((0, 1), uv), _remap((1, 1), uv), _remap((1, 0), uv), _remap((0, 0), uv), n))
    return out


def wedge(mn, mx, uv=(0, 0, 1, 1)):
    """Ramp: full height at -X side, slopes down to +X."""
    x0, y0, z0 = mn
    x1, y1, z1 = mx
    out = []
    r = uv
    # bottom
    out.extend(quad_tris([x1, y0, z0], [x1, y1, z0], [x0, y1, z0], [x0, y0, z0], _remap((1, 1), r), _remap((1, 0), r), _remap((0, 0), r), _remap((0, 1), r)))
    # back (-X) vertical
    out.extend(quad_tris([x0, y0, z0], [x0, y1, z0], [x0, y1, z1], [x0, y0, z1], _remap((0, 1), r), _remap((1, 1), r), _remap((1, 0), r), _remap((0, 0), r)))
    # slope
    out.extend(quad_tris([x1, y1, z0], [x1, y0, z0], [x0, y0, z1], [x0, y1, z1], _remap((0, 1), r), _remap((1, 1), r), _remap((1, 0), r), _remap((0, 0), r)))
    # sides
    out.extend(tri([x0, y0, z0], [x1, y0, z0], [x0, y0, z1], _remap((0, 1), r), _remap((1, 1), r), _remap((0, 0), r)))
    out.extend(tri([x1, y1, z0], [x0, y1, z0], [x0, y1, z1], _remap((1, 1), r), _remap((0, 1), r), _remap((0, 0), r)))
    return orient_outward(out, [(x0 * 2 + x1) / 3.0, (y0 + y1) / 2.0, (z0 * 2 + z1) / 3.0])


def orient_outward(tris, center):
    """Flip triangles (and their normals) so they face away from `center` (convex shapes)."""
    out = []
    for t in tris:
        fn = v_cross(v_sub(t[1][0], t[0][0]), v_sub(t[2][0], t[0][0]))
        cen = [(t[0][0][k] + t[1][0][k] + t[2][0][k]) / 3.0 for k in range(3)]
        if fn[0] * (cen[0] - center[0]) + fn[1] * (cen[1] - center[1]) + fn[2] * (cen[2] - center[2]) < 0:
            n = v_norm(v_scale(fn, -1))
            t = ((t[0][0], n, t[0][2]), (t[2][0], n, t[2][2]), (t[1][0], n, t[1][2]))
        out.append(t)
    return out


def extrude(points, z0, z1, uv=(0, 0, 1, 1), caps=True):
    """Extrude a 2D polygon (list of [x, y], counter-clockwise, convex or simple) from z0 to z1."""
    pts = [list(p) for p in points]
    if _area2(pts) < 0:
        pts.reverse()
    n = len(pts)
    out = []
    perim = 0.0
    lens = []
    for i in range(n):
        a, b = pts[i], pts[(i + 1) % n]
        l = math.hypot(b[0] - a[0], b[1] - a[1])
        lens.append(l)
        perim += l
    acc = 0.0
    for i in range(n):
        a, b = pts[i], pts[(i + 1) % n]
        u0 = acc / perim if perim else 0
        acc += lens[i]
        u1 = acc / perim if perim else 1
        out.extend(quad_tris([a[0], a[1], z0], [b[0], b[1], z0], [b[0], b[1], z1], [a[0], a[1], z1],
                             _remap((u0, 1), uv), _remap((u1, 1), uv), _remap((u1, 0), uv), _remap((u0, 0), uv)))
    if caps:
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        mnx, mxx, mny, mxy = min(xs), max(xs), min(ys), max(ys)
        w = max(1e-6, mxx - mnx)
        h = max(1e-6, mxy - mny)
        for (a, b, c) in triangulate(pts):
            def uvp(p):
                return _remap(((p[0] - mnx) / w, 1 - (p[1] - mny) / h), uv)
            out.extend(tri([a[0], a[1], z1], [b[0], b[1], z1], [c[0], c[1], z1], uvp(a), uvp(b), uvp(c)))
            out.extend(tri([a[0], a[1], z0], [c[0], c[1], z0], [b[0], b[1], z0], uvp(a), uvp(c), uvp(b)))
    return out


def _area2(pts):
    return sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1] for i in range(len(pts)))


def triangulate(pts):
    """Ear clipping for a simple CCW polygon."""
    idx = list(range(len(pts)))
    out = []
    guard = 0
    while len(idx) > 3 and guard < 10000:
        guard += 1
        clipped = False
        for k in range(len(idx)):
            i0, i1, i2 = idx[k - 1], idx[k], idx[(k + 1) % len(idx)]
            a, b, c = pts[i0], pts[i1], pts[i2]
            cross = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
            if cross <= 1e-9:
                continue
            inside = False
            for j in idx:
                if j in (i0, i1, i2):
                    continue
                if _point_in_tri(pts[j], a, b, c):
                    inside = True
                    break
            if inside:
                continue
            out.append((a, b, c))
            idx.pop(k)
            clipped = True
            break
        if not clipped:
            break
    if len(idx) == 3:
        out.append((pts[idx[0]], pts[idx[1]], pts[idx[2]]))
    return out


def _point_in_tri(p, a, b, c):
    def s(p1, p2, p3):
        return (p1[0] - p3[0]) * (p2[1] - p3[1]) - (p2[0] - p3[0]) * (p1[1] - p3[1])
    d1, d2, d3 = s(p, a, b), s(p, b, c), s(p, c, a)
    neg = d1 < 0 or d2 < 0 or d3 < 0
    pos = d1 > 0 or d2 > 0 or d3 > 0
    return not (neg and pos)


def lathe(profile, segments=12, uv=(0, 0, 1, 1), smooth=True, axis="z", base=(0, 0, 0)):
    """Spin a profile of [radius, height] points (bottom to top) around the axis."""
    U, V, W = _axis_frame(axis)
    out = []
    segments = max(3, int(segments))
    np_ = len(profile)
    total = 0.0
    seglen = [0.0]
    for i in range(1, np_):
        total += math.hypot(profile[i][0] - profile[i - 1][0], profile[i][1] - profile[i - 1][1])
        seglen.append(total)
    for j in range(np_ - 1):
        r0, h0 = profile[j]
        r1, h1 = profile[j + 1]
        dr, dh = r1 - r0, h1 - h0
        for i in range(segments):
            a0 = math.radians(360.0 * i / segments)
            a1 = math.radians(360.0 * (i + 1) / segments)
            p00 = _p(base, U, V, W, r0 * math.cos(a0), r0 * math.sin(a0), h0)
            p01 = _p(base, U, V, W, r0 * math.cos(a1), r0 * math.sin(a1), h0)
            p10 = _p(base, U, V, W, r1 * math.cos(a0), r1 * math.sin(a0), h1)
            p11 = _p(base, U, V, W, r1 * math.cos(a1), r1 * math.sin(a1), h1)

            def nrm(a):
                return v_norm(_p([0, 0, 0], U, V, W, dh * math.cos(a), dh * math.sin(a), -dr))
            n0, n1 = (nrm(a0), nrm(a1)) if smooth else (nrm((a0 + a1) / 2),) * 2
            v0 = 1 - seglen[j] / total if total else 1
            v1 = 1 - seglen[j + 1] / total if total else 0
            u0, u1 = i / float(segments), (i + 1) / float(segments)
            c00 = (p00, n0, _remap((u0, v0), uv))
            c01 = (p01, n1, _remap((u1, v0), uv))
            c10 = (p10, n0, _remap((u0, v1), uv))
            c11 = (p11, n1, _remap((u1, v1), uv))
            if r0 > 1e-6:
                out.append((c00, c01, c11) if r1 > 1e-6 else (c00, c01, c10))
            if r1 > 1e-6:
                out.append((c00, c11, c10))
    return out


def plane(center, width, height, uv=(0, 0, 1, 1), axis="z", double_sided=False):
    U, V, W = _axis_frame(axis)
    hw, hh = width / 2.0, height / 2.0
    a = _p(center, U, V, W, -hw, -hh, 0)
    b = _p(center, U, V, W, hw, -hh, 0)
    c = _p(center, U, V, W, hw, hh, 0)
    d = _p(center, U, V, W, -hw, hh, 0)
    out = quad_tris(a, b, c, d, _remap((0, 1), uv), _remap((1, 1), uv), _remap((1, 0), uv), _remap((0, 0), uv))
    if double_sided:
        out += quad_tris(a, d, c, b, _remap((0, 1), uv), _remap((0, 0), uv), _remap((1, 0), uv), _remap((1, 1), uv))
    return out
