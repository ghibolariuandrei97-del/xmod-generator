"""Automatic UV unwrapping, atlas packing and material baking.

Input: triangles with positions, smooth normals and a material name.
Output: per-corner UVs and an RGBA image with the materials painted in, including
ambient occlusion (voxel ray marching), convexity (edge wear / cavity dirt) and relief.
"""

import math

from ..img.image import Image
from ..mathx import v_sub, v_cross, v_dot, v_norm, v_len
from .materials import evaluate


class BakeTri:
    __slots__ = ("p", "n", "mat", "bone", "uv", "vk", "chart")

    def __init__(self, p, n, mat, bone):
        self.p = p          # 3 positions
        self.n = n          # 3 normals
        self.mat = mat
        self.bone = bone
        self.uv = None
        self.vk = None
        self.chart = -1


def _key(p, q=1000.0):
    return (int(round(p[0] * q)), int(round(p[1] * q)), int(round(p[2] * q)))


def make_charts(tris, max_angle=60.0):
    """Group triangles into charts that can be projected flat without much stretch."""
    cos_lim = math.cos(math.radians(max_angle))
    fn = []
    for t in tris:
        n = v_norm(v_cross(v_sub(t.p[1], t.p[0]), v_sub(t.p[2], t.p[0])))
        fn.append(n)
    edges = {}
    for i, t in enumerate(tris):
        ks = [_key(p) for p in t.p]
        t.vk = ks
        for a in range(3):
            e = (ks[a], ks[(a + 1) % 3])
            edges.setdefault((min(e), max(e)), []).append(i)
    neigh = [[] for _ in tris]
    for e, lst in edges.items():
        if len(lst) == 2:
            a, b = lst
            neigh[a].append(b)
            neigh[b].append(a)
    charts = []
    order = sorted(range(len(tris)), key=lambda i: -_area(tris[i]))
    for seed in order:
        if tris[seed].chart >= 0:
            continue
        cid = len(charts)
        members = [seed]
        tris[seed].chart = cid
        acc = list(fn[seed])
        stack = [seed]
        while stack:
            i = stack.pop()
            for j in neigh[i]:
                if tris[j].chart >= 0 or tris[j].mat is None and tris[i].mat is not None:
                    continue
                cn = v_norm(acc)
                if v_dot(fn[j], cn) < cos_lim or v_dot(fn[j], fn[i]) < 0.2:
                    continue
                tris[j].chart = cid
                members.append(j)
                acc = [acc[k] + fn[j][k] * _area(tris[j]) for k in range(3)]
                stack.append(j)
        charts.append((members, v_norm(acc)))
    return charts


def _area(t):
    return v_len(v_cross(v_sub(t.p[1], t.p[0]), v_sub(t.p[2], t.p[0]))) * 0.5


def project_chart(tris, members, n):
    up = [0, 0, 1] if abs(n[2]) < 0.9 else [1, 0, 0]
    u = v_norm(v_cross(up, n))
    v = v_cross(n, u)
    pts = {}
    for i in members:
        t = tris[i]
        pts[i] = [(v_dot(p, u), -v_dot(p, v)) for p in t.p]
    xs = [q[0] for i in members for q in pts[i]]
    ys = [q[1] for i in members for q in pts[i]]
    mnx, mny = min(xs), min(ys)
    w, h = max(xs) - mnx, max(ys) - mny
    # rotate tall charts to lie flat (better packing)
    if h > w * 1.3:
        for i in members:
            pts[i] = [(q[1] - mny, w - (q[0] - mnx)) for q in pts[i]]
        return pts, h, w
    for i in members:
        pts[i] = [(q[0] - mnx, q[1] - mny) for q in pts[i]]
    return pts, w, h


def pack(sizes, atlas, pad):
    """Shelf packing. sizes: list of (w, h) in pixels. Returns positions or None."""
    order = sorted(range(len(sizes)), key=lambda i: -sizes[i][1])
    pos = [None] * len(sizes)
    x = y = pad
    shelf = 0
    for i in order:
        w, h = sizes[i]
        w = int(math.ceil(w)) + pad
        h = int(math.ceil(h)) + pad
        if w > atlas - pad or h > atlas - pad:
            return None
        if x + w > atlas:
            x = pad
            y += shelf
            shelf = 0
        if y + h > atlas:
            return None
        pos[i] = (x, y)
        x += w
        shelf = max(shelf, h)
    return pos


# ----------------------------------------------------------------- per-vertex AO and convexity

def vertex_data(tris, ao_rays=24, ao_dist=None):
    keys = {}
    pos = []
    nacc = []
    adj = []
    for t in tris:
        ids = []
        fnn = v_norm(v_cross(v_sub(t.p[1], t.p[0]), v_sub(t.p[2], t.p[0])))
        a = _area(t)
        for c in range(3):
            k = t.vk[c]
            i = keys.get(k)
            if i is None:
                i = len(pos)
                keys[k] = i
                pos.append(t.p[c])
                nacc.append([0.0, 0.0, 0.0])
                adj.append(set())
            nacc[i] = [nacc[i][j] + fnn[j] * a for j in range(3)]
            ids.append(i)
        for c in range(3):
            adj[ids[c]].add(ids[(c + 1) % 3])
            adj[ids[c]].add(ids[(c + 2) % 3])
    nrm = [v_norm(n) if n != [0.0, 0.0, 0.0] else [0, 0, 1] for n in nacc]
    curv = []
    for i, p in enumerate(pos):
        s = 0.0
        cnt = 0
        for j in adj[i]:
            d = v_sub(p, pos[j])
            l = v_len(d)
            if l > 1e-9:
                s += v_dot(nrm[i], d) / l
                cnt += 1
        curv.append(s / cnt if cnt else 0.0)
    ao = _voxel_ao(tris, pos, nrm, ao_rays, ao_dist)
    return keys, pos, nrm, curv, ao


def _voxel_ao(tris, pos, nrm, rays, dist):
    if rays <= 0 or not pos:
        return [1.0] * len(pos)
    mn = [min(p[k] for p in pos) for k in range(3)]
    mx = [max(p[k] for p in pos) for k in range(3)]
    ext = max(mx[k] - mn[k] for k in range(3)) or 1.0
    res = 72
    cell = ext / res
    nx = [int((mx[k] - mn[k]) / cell) + 3 for k in range(3)]
    grid = bytearray(nx[0] * nx[1] * nx[2])
    org = [mn[k] - cell for k in range(3)]

    def gi(x, y, z):
        return (z * nx[1] + y) * nx[0] + x
    # rasterize triangle surfaces into the grid (sample points)
    for t in tris:
        a, b, c = t.p
        e1 = v_sub(b, a)
        e2 = v_sub(c, a)
        steps = int(max(v_len(e1), v_len(e2)) / (cell * 0.5)) + 1
        for i in range(steps + 1):
            for j in range(steps + 1 - i):
                u = i / steps
                v = j / steps
                p = [a[k] + e1[k] * u + e2[k] * v for k in range(3)]
                x = int((p[0] - org[0]) / cell)
                y = int((p[1] - org[1]) / cell)
                z = int((p[2] - org[2]) / cell)
                grid[gi(x, y, z)] = 1
    # hemisphere directions (golden spiral)
    dirs = []
    for i in range(rays):
        zz = (i + 0.5) / rays
        r = math.sqrt(max(0.0, 1 - zz * zz))
        phi = i * 2.399963
        dirs.append((r * math.cos(phi), r * math.sin(phi), zz))
    maxd = dist if dist else ext * 0.35
    nsteps = max(4, int(maxd / cell))
    out = []
    for p, n in zip(pos, nrm):
        up = [0, 0, 1] if abs(n[2]) < 0.9 else [1, 0, 0]
        tu = v_norm(v_cross(up, n))
        tv = v_cross(n, tu)
        occ = 0.0
        start = [p[k] + n[k] * cell * 1.6 for k in range(3)]
        for (dx, dy, dz) in dirs:
            d = [tu[k] * dx + tv[k] * dy + n[k] * dz for k in range(3)]
            for s in range(1, nsteps + 1):
                q = [start[k] + d[k] * cell * s for k in range(3)]
                x = int((q[0] - org[0]) / cell)
                y = int((q[1] - org[1]) / cell)
                z = int((q[2] - org[2]) / cell)
                if x < 0 or y < 0 or z < 0 or x >= nx[0] or y >= nx[1] or z >= nx[2]:
                    break
                if grid[gi(x, y, z)]:
                    occ += 1.0 - (s / float(nsteps)) * 0.6
                    break
        out.append(max(0.0, 1.0 - occ / rays))
    return out


# ----------------------------------------------------------------- the bake

def bake(tris, materials, size=512, pad=4, light=(0.35, 0.3, 0.88), ao_rays=24, fill=0.62, log=None, custom=None):
    """tris: list of BakeTri. materials: name -> Material. Returns Image; sets t.uv on every triangle."""
    if not tris:
        return Image(8, 8)
    charts = make_charts(tris)
    projected = []
    total_area = 0.0
    for members, n in charts:
        pts, w, h = project_chart(tris, members, n)
        projected.append((members, pts, w, h))
        total_area += (w + 0.5) * (h + 0.5)
    scale = math.sqrt(fill * size * size / max(total_area, 1e-6))
    pos = None
    for _ in range(40):
        sizes = [(w * scale + 1, h * scale + 1) for (_, _, w, h) in projected]
        pos = pack(sizes, size, pad)
        if pos is not None:
            break
        scale *= 0.92
    if pos is None:
        raise ValueError("could not pack the texture atlas")
    if log:
        log("    bake: %d triangles, %d charts, %.2f px/unit, atlas %dx%d" % (len(tris), len(charts), scale, size, size))
    for ci, (members, pts, w, h) in enumerate(projected):
        ox, oy = pos[ci]
        for i in members:
            tris[i].uv = [((q[0] * scale + ox + 0.5) / size, (q[1] * scale + oy + 0.5) / size) for q in pts[i]]
    keys, vpos, vnrm, curv, ao = vertex_data(tris, ao_rays)
    # normalise convexity to -1..1 using its spread
    if curv:
        spread = sorted(abs(c) for c in curv)[int(len(curv) * 0.9)] or 1.0
        curv = [max(-1.0, min(1.0, c / spread)) for c in curv]
    mn = [min(p[k] for p in vpos) for k in range(3)]
    mx = [max(p[k] for p in vpos) for k in range(3)]
    wear_r = max(mx[k] - mn[k] for k in range(3)) * 0.05 + 1e-6
    img = Image(size, size, (0, 0, 0, 0))
    px = img.px
    covered = bytearray(size * size)
    L = v_norm(list(light)) if light else None
    for t in tris:
        mat = materials.get(t.mat)
        if mat is None:
            continue
        uv = [(u * size, v * size) for (u, v) in t.uv]
        vi = [keys[k] for k in t.vk]
        aos = [ao[i] for i in vi]
        cvs = [curv[i] for i in vi]
        (x0, y0), (x1, y1), (x2, y2) = uv
        den = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
        if abs(den) < 1e-12:
            continue
        bx0 = max(0, int(min(x0, x1, x2)) - 1)
        bx1 = min(size - 1, int(max(x0, x1, x2)) + 1)
        by0 = max(0, int(min(y0, y1, y2)) - 1)
        by1 = min(size - 1, int(max(y0, y1, y2)) + 1)
        P, N = t.p, t.n
        for y in range(by0, by1 + 1):
            fy = y + 0.5
            for x in range(bx0, bx1 + 1):
                fx = x + 0.5
                w0 = ((y1 - y2) * (fx - x2) + (x2 - x1) * (fy - y2)) / den
                w1 = ((y2 - y0) * (fx - x2) + (x0 - x2) * (fy - y2)) / den
                w2 = 1 - w0 - w1
                if w0 < -0.02 or w1 < -0.02 or w2 < -0.02:
                    continue
                p = [P[0][k] * w0 + P[1][k] * w1 + P[2][k] * w2 for k in range(3)]
                nn = v_norm([N[0][k] * w0 + N[1][k] * w1 + N[2][k] * w2 for k in range(3)])
                a = aos[0] * w0 + aos[1] * w1 + aos[2] * w2
                # convexity fades with the distance from the curved vertex, so wear stays on edges
                cv = 0.0
                for k in range(3):
                    ck = cvs[k]
                    if ck == 0.0:
                        continue
                    q = P[k]
                    d = math.sqrt((p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 + (p[2] - q[2]) ** 2) / wear_r
                    if d < 1.0:
                        f = ck * (1.0 - d) * (1.0 - d)
                        if abs(f) > abs(cv):
                            cv = f
                if mat.fn is not None and custom is not None:
                    c = custom(mat, p, nn, a, cv)
                else:
                    c = evaluate(mat, p, nn, a, cv, L)
                o = (y * size + x) * 4
                px[o] = max(0, min(255, int(c[0])))
                px[o + 1] = max(0, min(255, int(c[1])))
                px[o + 2] = max(0, min(255, int(c[2])))
                px[o + 3] = 255
                covered[y * size + x] = 1
    _dilate(img, covered, pad + 2)
    for i in range(3, len(px), 4):
        px[i] = 255
    return img


def _dilate(img, covered, iters):
    w, h = img.w, img.h
    px = img.px
    for _ in range(iters):
        new = []
        for y in range(h):
            row = y * w
            for x in range(w):
                if covered[row + x]:
                    continue
                r = g = b = n = 0
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    xx, yy = x + dx, y + dy
                    if 0 <= xx < w and 0 <= yy < h and covered[yy * w + xx]:
                        o = (yy * w + xx) * 4
                        r += px[o]
                        g += px[o + 1]
                        b += px[o + 2]
                        n += 1
                if n:
                    new.append((row + x, r // n, g // n, b // n))
        if not new:
            break
        for i, r, g, b in new:
            o = i * 4
            px[o], px[o + 1], px[o + 2] = r, g, b
            covered[i] = 1
