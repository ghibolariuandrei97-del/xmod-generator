"""xmodgen.mesh - a real polygon mesh type for building high quality models.

A Mesh is a list of vertex positions and polygon faces (any number of corners,
counter-clockwise seen from outside). Faces carry a material name and optional
per-corner UVs. Normals are computed when the mesh is emitted, with auto-smoothing
by angle and optional hard edges, so curved surfaces shade smoothly and corners stay crisp.

All operations return NEW meshes (meshes are values).
"""

import math

from ..mathx import v_add, v_sub, v_scale, v_dot, v_cross, v_norm, v_len


class MeshError(Exception):
    pass


class Face:
    __slots__ = ("idx", "mat", "uvs", "flat")

    def __init__(self, idx, mat=None, uvs=None, flat=False):
        self.idx = list(idx)
        self.mat = mat
        self.uvs = uvs          # list of (u, v) per corner or None
        self.flat = flat        # force flat shading for this face

    def copy(self):
        return Face(self.idx, self.mat, list(self.uvs) if self.uvs else None, self.flat)


class Mesh:
    xgs_type = "mesh"

    def __init__(self, verts=None, faces=None, smooth_angle=40.0):
        self.verts = verts or []
        self.faces = faces or []
        self.smooth_angle = smooth_angle
        self.sharp = set()          # set of (min(a,b), max(a,b)) vertex index pairs = hard edges

    # ---- basics ---------------------------------------------------------------
    def copy(self):
        m = Mesh([list(v) for v in self.verts], [f.copy() for f in self.faces], self.smooth_angle)
        m.sharp = set(self.sharp)
        return m

    def add_vert(self, p):
        self.verts.append([float(p[0]), float(p[1]), float(p[2])])
        return len(self.verts) - 1

    def add_face(self, idx, mat=None, uvs=None, flat=False):
        if len(idx) >= 3:
            self.faces.append(Face(idx, mat, uvs, flat))

    def merged(self, other):
        m = self.copy()
        base = len(m.verts)
        m.verts.extend([list(v) for v in other.verts])
        for f in other.faces:
            nf = f.copy()
            nf.idx = [i + base for i in f.idx]
            m.faces.append(nf)
        m.sharp |= set((a + base, b + base) for a, b in other.sharp)
        return m

    def bounds(self):
        if not self.verts:
            return [0, 0, 0], [0, 0, 0]
        return ([min(v[k] for v in self.verts) for k in range(3)],
                [max(v[k] for v in self.verts) for k in range(3)])

    def face_normal(self, f):
        nx = ny = nz = 0.0
        pts = [self.verts[i] for i in f.idx]
        n = len(pts)
        for i in range(n):
            a, b = pts[i], pts[(i + 1) % n]
            nx += (a[1] - b[1]) * (a[2] + b[2])
            ny += (a[2] - b[2]) * (a[0] + b[0])
            nz += (a[0] - b[0]) * (a[1] + b[1])
        return v_norm([nx, ny, nz])

    def face_center(self, f):
        pts = [self.verts[i] for i in f.idx]
        return [sum(p[k] for p in pts) / len(pts) for k in range(3)]

    def tri_count(self):
        return sum(len(f.idx) - 2 for f in self.faces)

    # ---- transforms -------------------------------------------------------------
    def mapped(self, fn, flip=False):
        m = self.copy()
        m.verts = [list(fn(v)) for v in m.verts]
        if flip:
            for f in m.faces:
                f.idx.reverse()
                if f.uvs:
                    f.uvs.reverse()
        return m

    def translated(self, t):
        return self.mapped(lambda v: [v[0] + t[0], v[1] + t[1], v[2] + t[2]])

    def scaled(self, s, pivot=(0, 0, 0)):
        if not isinstance(s, (list, tuple)):
            s = [s, s, s]
        flip = (s[0] * s[1] * s[2]) < 0
        return self.mapped(lambda v: [pivot[k] + (v[k] - pivot[k]) * s[k] for k in range(3)], flip)

    def rotated(self, ang, pivot=(0, 0, 0)):
        from ..lang.stdlib import rotate_vec
        return self.mapped(lambda v: [a + b for a, b in zip(rotate_vec([v[k] - pivot[k] for k in range(3)], ang), pivot)])

    def matrix(self, m):
        from ..mathx import m_transform, m_det3
        return self.mapped(lambda v: m_transform(m, v), m_det3(m) < 0)

    def mirrored(self, axis, at=0.0, keep=True, weld=0.01):
        k = "xyz".index(axis)
        mir = self.mapped(lambda v: [(2 * at - v[i]) if i == k else v[i] for i in range(3)], flip=True)
        if not keep:
            return mir
        return self.merged(mir).welded(weld)

    def welded(self, dist=0.001):
        """Merge vertices closer than dist (removes seams after mirror/merge)."""
        m = self.copy()
        cell = max(dist, 1e-6)
        grid = {}
        remap = []
        newv = []
        for v in m.verts:
            key = (int(math.floor(v[0] / cell)), int(math.floor(v[1] / cell)), int(math.floor(v[2] / cell)))
            found = -1
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for dz in (-1, 0, 1):
                        for j in grid.get((key[0] + dx, key[1] + dy, key[2] + dz), ()):
                            w = newv[j]
                            if abs(w[0] - v[0]) <= dist and abs(w[1] - v[1]) <= dist and abs(w[2] - v[2]) <= dist:
                                found = j
                                break
                        if found >= 0:
                            break
                    if found >= 0:
                        break
                if found >= 0:
                    break
            if found < 0:
                found = len(newv)
                newv.append(list(v))
                grid.setdefault(key, []).append(found)
            remap.append(found)
        m.verts = newv
        faces = []
        for f in m.faces:
            idx = []
            uvs = []
            for c, i in enumerate(f.idx):
                j = remap[i]
                if idx and idx[-1] == j:
                    continue
                idx.append(j)
                if f.uvs:
                    uvs.append(f.uvs[c])
            if len(idx) > 1 and idx[0] == idx[-1]:
                idx.pop()
                if uvs:
                    uvs.pop()
            if len(idx) >= 3:
                f.idx = idx
                f.uvs = uvs if f.uvs else None
                faces.append(f)
        m.faces = faces
        m.sharp = set((min(remap[a], remap[b]), max(remap[a], remap[b])) for a, b in self.sharp)
        return m

    def flipped(self):
        m = self.copy()
        for f in m.faces:
            f.idx.reverse()
            if f.uvs:
                f.uvs.reverse()
        return m

    def with_material(self, mat, where=None):
        m = self.copy()
        for f in m.faces:
            if where is None or where(self.face_center(f), self.face_normal(f)):
                f.mat = mat
        return m

    # ---- deformers ----------------------------------------------------------------
    def tapered(self, axis="z", amount=0.5, lo=None, hi=None):
        k = "xyz".index(axis)
        mn, mx = self.bounds()
        lo = mn[k] if lo is None else lo
        hi = mx[k] if hi is None else hi
        c = [(mn[i] + mx[i]) / 2 for i in range(3)]

        def fn(v):
            t = 0 if hi == lo else max(0.0, min(1.0, (v[k] - lo) / (hi - lo)))
            s = 1.0 + (amount - 1.0) * t
            return [c[i] + (v[i] - c[i]) * s if i != k else v[i] for i in range(3)]
        return self.mapped(fn)

    def twisted(self, axis="z", degrees=90.0):
        k = "xyz".index(axis)
        mn, mx = self.bounds()
        span = (mx[k] - mn[k]) or 1.0
        a1, a2 = [(1, 2), (0, 2), (0, 1)][k]
        c = [(mn[i] + mx[i]) / 2 for i in range(3)]

        def fn(v):
            t = (v[k] - mn[k]) / span
            ang = math.radians(degrees * t)
            ca, sa = math.cos(ang), math.sin(ang)
            x, y = v[a1] - c[a1], v[a2] - c[a2]
            out = list(v)
            out[a1] = c[a1] + x * ca - y * sa
            out[a2] = c[a2] + x * sa + y * ca
            return out
        return self.mapped(fn)

    def bent(self, axis="x", degrees=45.0, up="z"):
        """Bend along `axis` around the `up`-perpendicular direction (like a banana / curved magazine)."""
        k = "xyz".index(axis)
        u = "xyz".index(up)
        mn, mx = self.bounds()
        length = (mx[k] - mn[k]) or 1.0
        theta = math.radians(degrees)
        if abs(theta) < 1e-6:
            return self.copy()
        r = length / theta

        def fn(v):
            t = (v[k] - mn[k])
            a = t / r
            h = v[u] - mn[u]
            out = list(v)
            out[k] = mn[k] + (r - h) * math.sin(a)
            out[u] = mn[u] + r - (r - h) * math.cos(a)
            return out
        return self.mapped(fn)

    def displaced(self, amount=1.0, scale=8.0, seed=1):
        """Noise displacement along vertex normals (organic surfaces, rocks, cloth)."""
        from ..img.texgen import value_noise
        normals = self.vertex_normals()
        out = self.copy()
        for i, v in enumerate(out.verts):
            n = normals[i]
            h = (value_noise(v[0] / scale + 17.3, v[1] / scale + v[2] / scale * 0.37, 4096, seed) - 0.5) * 2
            out.verts[i] = [v[k] + n[k] * h * amount for k in range(3)]
        return out

    def warped(self, fn):
        return self.mapped(fn)

    # ---- normals -------------------------------------------------------------------
    def vertex_normals(self):
        acc = [[0.0, 0.0, 0.0] for _ in self.verts]
        for f in self.faces:
            n = self.face_normal(f)
            # weight by area
            pts = [self.verts[i] for i in f.idx]
            area = 0.0
            for i in range(1, len(pts) - 1):
                area += v_len(v_cross(v_sub(pts[i], pts[0]), v_sub(pts[i + 1], pts[0]))) * 0.5
            for i in f.idx:
                a = acc[i]
                a[0] += n[0] * area
                a[1] += n[1] * area
                a[2] += n[2] * area
        return [v_norm(a) if a != [0.0, 0.0, 0.0] else [0.0, 0.0, 1.0] for a in acc]

    def corner_normals(self, angle=None):
        """Per-face-corner normals with auto smoothing: faces around a vertex are averaged only
        when their normals differ by less than `angle` and the shared edge is not marked sharp."""
        angle = self.smooth_angle if angle is None else angle
        cos_lim = math.cos(math.radians(angle))
        fnorm = [self.face_normal(f) for f in self.faces]
        farea = []
        for f in self.faces:
            pts = [self.verts[i] for i in f.idx]
            a = 0.0
            for i in range(1, len(pts) - 1):
                a += v_len(v_cross(v_sub(pts[i], pts[0]), v_sub(pts[i + 1], pts[0]))) * 0.5
            farea.append(max(a, 1e-9))
        vfaces = {}
        for fi, f in enumerate(self.faces):
            for i in f.idx:
                vfaces.setdefault(i, []).append(fi)
        sharp = self.sharp
        out = []
        for fi, f in enumerate(self.faces):
            n0 = fnorm[fi]
            if f.flat or angle <= 0:
                out.append([n0] * len(f.idx))
                continue
            cn = []
            for c, vi in enumerate(f.idx):
                acc = [0.0, 0.0, 0.0]
                for fj in vfaces[vi]:
                    nj = fnorm[fj]
                    if fj != fi:
                        if self.faces[fj].flat:
                            continue
                        if v_dot(nj, n0) < cos_lim:
                            continue
                        if sharp and self._shares_sharp(f, self.faces[fj], vi):
                            continue
                    w = farea[fj]
                    acc[0] += nj[0] * w
                    acc[1] += nj[1] * w
                    acc[2] += nj[2] * w
                cn.append(v_norm(acc) if acc != [0.0, 0.0, 0.0] else n0)
            out.append(cn)
        return out

    def _shares_sharp(self, fa, fb, vi):
        ia = fa.idx
        ib = set(fb.idx)
        k = ia.index(vi)
        for nb in (ia[k - 1], ia[(k + 1) % len(ia)]):
            if nb in ib and (min(vi, nb), max(vi, nb)) in self.sharp:
                return True
        return False

    def mark_sharp_by_angle(self, angle):
        """Mark edges whose faces meet at more than `angle` degrees as sharp (crease)."""
        m = self.copy()
        cos_lim = math.cos(math.radians(angle))
        edges = {}
        for fi, f in enumerate(m.faces):
            n = len(f.idx)
            for i in range(n):
                a, b = f.idx[i], f.idx[(i + 1) % n]
                edges.setdefault((min(a, b), max(a, b)), []).append(fi)
        fn = [m.face_normal(f) for f in m.faces]
        for e, fs in edges.items():
            if len(fs) == 2 and v_dot(fn[fs[0]], fn[fs[1]]) < cos_lim:
                m.sharp.add(e)
        return m

    # ---- subdivision ----------------------------------------------------------------
    def subdivided(self, levels=1, crease_angle=None):
        m = self.welded(1e-5)
        if crease_angle is not None:
            m = m.mark_sharp_by_angle(crease_angle)
        for _ in range(int(levels)):
            m = _catmull_clark(m)
        return m

    # ---- triangulation for output ------------------------------------------------------
    def triangles(self):
        """Yields (face_index, (i0, i1, i2), (c0, c1, c2)) with corner indices into the face."""
        for fi, f in enumerate(self.faces):
            n = len(f.idx)
            if n == 3:
                yield fi, (f.idx[0], f.idx[1], f.idx[2]), (0, 1, 2)
            elif n == 4:
                # split along the shorter diagonal
                p = [self.verts[i] for i in f.idx]
                d02 = v_len(v_sub(p[0], p[2]))
                d13 = v_len(v_sub(p[1], p[3]))
                if d02 <= d13:
                    yield fi, (f.idx[0], f.idx[1], f.idx[2]), (0, 1, 2)
                    yield fi, (f.idx[0], f.idx[2], f.idx[3]), (0, 2, 3)
                else:
                    yield fi, (f.idx[0], f.idx[1], f.idx[3]), (0, 1, 3)
                    yield fi, (f.idx[1], f.idx[2], f.idx[3]), (1, 2, 3)
            else:
                for c in _triangulate_face(self, f):
                    yield fi, (f.idx[c[0]], f.idx[c[1]], f.idx[c[2]]), c

    def xgs_repr(self):
        return "<mesh %d verts, %d faces, %d tris>" % (len(self.verts), len(self.faces), self.tri_count())


def _triangulate_face(mesh, f):
    pts3 = [mesh.verts[i] for i in f.idx]
    n = mesh.face_normal(f)
    ax = max(range(3), key=lambda i: abs(n[i]))
    a1, a2 = [(1, 2), (2, 0), (0, 1)][ax]
    if n[ax] < 0:
        a1, a2 = a2, a1
    pts = [(p[a1], p[a2]) for p in pts3]
    idx = list(range(len(pts)))
    out = []
    guard = 0
    while len(idx) > 3 and guard < 10000:
        guard += 1
        done = False
        for k in range(len(idx)):
            i0, i1, i2 = idx[k - 1], idx[k], idx[(k + 1) % len(idx)]
            a, b, c = pts[i0], pts[i1], pts[i2]
            cr = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
            if cr <= 1e-12:
                continue
            ok = True
            for j in idx:
                if j in (i0, i1, i2):
                    continue
                p = pts[j]
                d1 = (p[0] - b[0]) * (a[1] - b[1]) - (a[0] - b[0]) * (p[1] - b[1])
                d2 = (p[0] - c[0]) * (b[1] - c[1]) - (b[0] - c[0]) * (p[1] - c[1])
                d3 = (p[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (p[1] - a[1])
                if (d1 >= 0 and d2 >= 0 and d3 >= 0) or (d1 <= 0 and d2 <= 0 and d3 <= 0):
                    ok = False
                    break
            if not ok:
                continue
            out.append((i0, i1, i2))
            idx.pop(k)
            done = True
            break
        if not done:
            break
    if len(idx) >= 3:
        for k in range(1, len(idx) - 1):
            out.append((idx[0], idx[k], idx[k + 1]))
    return out


def _catmull_clark(m):
    verts = m.verts
    faces = m.faces
    nv = len(verts)
    # edges
    edge_faces = {}
    for fi, f in enumerate(faces):
        n = len(f.idx)
        for i in range(n):
            a, b = f.idx[i], f.idx[(i + 1) % n]
            edge_faces.setdefault((min(a, b), max(a, b)), []).append(fi)
    face_pts = [m.face_center(f) for f in faces]
    sharp = m.sharp
    edge_pt = {}
    for e, fs in edge_faces.items():
        a, b = e
        mid = [(verts[a][k] + verts[b][k]) / 2 for k in range(3)]
        if len(fs) == 2 and e not in sharp:
            f0, f1 = face_pts[fs[0]], face_pts[fs[1]]
            edge_pt[e] = [(verts[a][k] + verts[b][k] + f0[k] + f1[k]) / 4 for k in range(3)]
        else:
            edge_pt[e] = mid
    # vertex adjacency
    v_faces = [[] for _ in range(nv)]
    v_edges = [[] for _ in range(nv)]
    for fi, f in enumerate(faces):
        for i in f.idx:
            v_faces[i].append(fi)
    for e in edge_faces:
        v_edges[e[0]].append(e)
        v_edges[e[1]].append(e)
    new_verts = []
    for i in range(nv):
        v = verts[i]
        es = v_edges[i]
        hard = [e for e in es if e in sharp or len(edge_faces[e]) != 2]
        if len(hard) >= 3 or not es:
            new_verts.append(list(v))          # corner
        elif len(hard) == 2:
            o = [e[0] if e[1] == i else e[1] for e in hard]
            new_verts.append([(6 * v[k] + verts[o[0]][k] + verts[o[1]][k]) / 8 for k in range(3)])
        else:
            n = len(v_faces[i])
            if n == 0:
                new_verts.append(list(v))
                continue
            F = [sum(face_pts[f][k] for f in v_faces[i]) / n for k in range(3)]
            R = [sum((verts[e[0]][k] + verts[e[1]][k]) / 2 for e in es) / len(es) for k in range(3)]
            nn = len(es)
            new_verts.append([(F[k] + 2 * R[k] + (nn - 3) * v[k]) / nn for k in range(3)])
    out = Mesh(new_verts, [], m.smooth_angle)
    fp_index = []
    for fp in face_pts:
        fp_index.append(len(out.verts))
        out.verts.append(fp)
    ep_index = {}
    for e, p in edge_pt.items():
        ep_index[e] = len(out.verts)
        out.verts.append(p)
    new_sharp = set()
    for e in sharp:
        if e in ep_index:
            a, b = e
            mi = ep_index[e]
            new_sharp.add((min(a, mi), max(a, mi)))
            new_sharp.add((min(b, mi), max(b, mi)))
    for fi, f in enumerate(faces):
        n = len(f.idx)
        uv_c = None
        if f.uvs:
            uv_c = (sum(u[0] for u in f.uvs) / n, sum(u[1] for u in f.uvs) / n)
        for i in range(n):
            a = f.idx[i]
            nxt = f.idx[(i + 1) % n]
            prv = f.idx[i - 1]
            e1 = (min(a, nxt), max(a, nxt))
            e0 = (min(a, prv), max(a, prv))
            idx = [a, ep_index[e1], fp_index[fi], ep_index[e0]]
            uvs = None
            if f.uvs:
                ua = f.uvs[i]
                un = f.uvs[(i + 1) % n]
                up = f.uvs[i - 1]
                uvs = [ua, ((ua[0] + un[0]) / 2, (ua[1] + un[1]) / 2), uv_c, ((ua[0] + up[0]) / 2, (ua[1] + up[1]) / 2)]
            out.faces.append(Face(idx, f.mat, uvs, f.flat))
    out.sharp = new_sharp
    return out
