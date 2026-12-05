"""xbsp - xmod Generator's built-in GoldSrc map compiler (.map data -> .bsp v30).

Pipeline (per brush model, model 0 = world):
  1. classify brushes by texture (solid / sky / clip / water / origin)
  2. CSG: brush faces hidden inside other brushes are removed
  3. faces are subdivided so their lightmaps stay within the engine's 256-texel extent limit
  4. hull 0: a brush-BSP (every leaf is entirely inside or outside the brushes)
  5. faces are attached to the nodes whose plane they lie on; leaves get marksurfaces
  6. hulls 1-3 (player standing / large / crouching): brush-BSP of expanded brushes -> clipnodes
  7. lighting: point lights, spotlights and sun with ray-traced shadows (optional)
  8. everything is written as a version 30 BSP (no VIS data: every leaf sees every leaf)
"""

import math
import struct
import time

from .brush import base_winding, clip_winding, world_axes, _poly_normal
from ..mathx import v_dot, v_cross, v_sub, v_norm, v_add, v_scale

CONTENTS_EMPTY = -1
CONTENTS_SOLID = -2
CONTENTS_WATER = -3
CONTENTS_SKY = -6

HULLS = [None, (16.0, 16.0, 36.0), (32.0, 32.0, 32.0), (16.0, 16.0, 18.0)]   # half sizes of hull 1..3

NODRAW = {"CLIP", "ORIGIN", "NULL", "SKIP", "HINT", "BEVEL", "SOLIDHINT", "BOUNDINGBOX", "CONTENTEMPTY",
          "CLIPBEVEL", "CLIPHULL1", "CLIPHULL2", "CLIPHULL3", "NOCLIP", "SPLITFACE"}
SUBDIVIDE = 256.0
LUXEL_BUDGET = 880000      # GoldSrc keeps lightmaps in 64 pages of 128x128 (about 1M luxels incl. packing waste)
EPS = 0.01


class CompileError(Exception):
    pass


class ClipnodeError(CompileError):
    def __init__(self, msg, count):
        CompileError.__init__(self, msg)
        self.count = count


class LightBudgetError(CompileError):
    def __init__(self, msg, luxels):
        CompileError.__init__(self, msg)
        self.luxels = luxels


# ------------------------------------------------------------------ planes

class PlaneSet:
    def __init__(self):
        self.planes = []     # (normal, dist, type)
        self.index = {}

    def find(self, n, d):
        """Returns (plane index, flipped) where flipped means n is opposite to the stored plane."""
        n = list(n)
        ax = max(range(3), key=lambda i: abs(n[i]))
        flip = False
        if n[ax] < 0:
            n = [-x for x in n]
            d = -d
            flip = True
        for i in range(3):
            if abs(n[i]) < 1e-6:
                n[i] = 0.0
            elif abs(abs(n[i]) - 1.0) < 1e-6:
                n[i] = 1.0 if n[i] > 0 else -1.0
        if abs(d - round(d)) < 1e-4:
            d = float(round(d))
        key = (round(n[0], 4), round(n[1], 4), round(n[2], 4), round(d, 2))
        i = self.index.get(key)
        if i is None:
            if n[0] == 1.0:
                t = 0
            elif n[1] == 1.0:
                t = 1
            elif n[2] == 1.0:
                t = 2
            else:
                t = 3 + ax
            i = len(self.planes)
            self.planes.append((n, d, t))
            self.index[key] = i
        return i, flip

    def normal(self, pi, flip=False):
        n, d, _ = self.planes[pi]
        return ([-x for x in n], -d) if flip else (n, d)


# ------------------------------------------------------------------ brush fragments for the BSP

class Frag:
    __slots__ = ("sides", "contents", "mins", "maxs", "verts")

    def __init__(self, sides, contents):
        self.sides = sides            # list of [pi, flip, used, winding]
        self.contents = contents
        self.update()

    def update(self):
        pts = [p for s in self.sides for p in s[3]]
        self.verts = pts
        if pts:
            self.mins = [min(p[k] for p in pts) for k in range(3)]
            self.maxs = [max(p[k] for p in pts) for k in range(3)]
        else:
            self.mins = [0.0, 0.0, 0.0]
            self.maxs = [0.0, 0.0, 0.0]


def make_frag(ps, planes, contents):
    """planes: list of (normal, dist) outward. Returns Frag or None (no volume)."""
    sides = []
    for i, (n, d) in enumerate(planes):
        w = base_winding(n, d)
        pn = _poly_normal(w)
        if pn and v_dot(pn, n) < 0:
            w.reverse()
        for j, (n2, d2) in enumerate(planes):
            if i != j:
                w = clip_winding(w, n2, d2)
                if not w:
                    break
        if len(w) >= 3:
            pi, flip = ps.find(n, d)
            sides.append([pi, flip, False, w])
    if len(sides) < 4:
        return None
    return Frag(sides, contents)


def classify(frag, n, d):
    """1 front, -1 back, 0 span."""
    front = back = False
    for p in frag.verts:
        v = p[0] * n[0] + p[1] * n[1] + p[2] * n[2] - d
        if v > EPS:
            front = True
        elif v < -EPS:
            back = True
        if front and back:
            return 0
    if front:
        return 1
    return -1


def split_frag(ps, frag, pi):
    n, d = ps.normal(pi)
    out = []
    for keep_front in (True, False):
        # region kept: front of the plane -> bounded by the flipped plane
        bn, bd = ([-x for x in n], -d) if keep_front else (n, d)
        sides = []
        for s in frag.sides:
            w = clip_winding(s[3], bn, bd)
            if len(w) >= 3:
                sides.append([s[0], s[1], s[2], w])
        w = base_winding(bn, bd)
        pn = _poly_normal(w)
        if pn and v_dot(pn, bn) < 0:
            w.reverse()
        for s in frag.sides:
            sn, sd = ps.normal(s[0], s[1])
            w = clip_winding(w, sn, sd)
            if not w:
                break
        if len(w) >= 3:
            sides.append([pi, keep_front, True, w])
        if len(sides) >= 4:
            out.append(Frag(sides, frag.contents))
        else:
            out.append(None)
    return out[0], out[1]


class Node:
    __slots__ = ("plane", "children", "mins", "maxs", "faces")

    def __init__(self, plane, mins, maxs):
        self.plane = plane
        self.children = [None, None]
        self.mins = mins
        self.maxs = maxs
        self.faces = []


class Leaf:
    __slots__ = ("contents", "mins", "maxs", "marks", "index")

    def __init__(self, contents, mins, maxs):
        self.contents = contents
        self.mins = mins
        self.maxs = maxs
        self.marks = []
        self.index = -1


def leaf_contents(frags):
    if not frags:
        return CONTENTS_EMPTY
    cs = set(f.contents for f in frags)
    for c in (CONTENTS_SOLID, CONTENTS_SKY, CONTENTS_WATER):
        if c in cs:
            return c
    return CONTENTS_EMPTY


def build_tree(ps, frags, faces, mins, maxs, stats, depth=0):
    """Brush-BSP. frags: brush fragments; faces: visible BFaces still to be placed (hull 0 only)."""
    planes = ps.planes
    # a fragment with every side used fills this whole region -> solid leaf
    for f in frags:
        if f.contents == CONTENTS_SOLID and not any(not sd[2] for sd in f.sides):
            stats["lost"] += len(faces)
            return Leaf(CONTENTS_SOLID, mins, maxs)
    cand = {}
    for f in frags:
        for sd in f.sides:
            if not sd[2]:
                cand[sd[0]] = cand.get(sd[0], 0) + 1
    for fc in faces:
        cand[fc.pi] = cand.get(fc.pi, 0) + 1
    if not cand or depth > 400:
        stats["lost"] += len(faces)
        return Leaf(leaf_contents(frags), mins, maxs)
    clist = sorted(cand.items(), key=lambda kv: (planes[kv[0]][2] >= 3, -kv[1]))
    if len(clist) > 28:
        clist = clist[:20] + clist[20::max(1, (len(clist) - 20) // 8)][:8]
    best = None
    best_score = None
    for pi, cnt in clist:
        n, d, t = planes[pi]
        fr = bk = sp = 0
        for f in frags:
            if t < 3:
                if f.mins[t] >= d - EPS:
                    fr += 1
                    continue
                if f.maxs[t] <= d + EPS:
                    bk += 1
                    continue
                sp += 1
            else:
                c = classify(f, n, d)
                if c > 0:
                    fr += 1
                elif c < 0:
                    bk += 1
                else:
                    sp += 1
        fsp = 0
        on = 0
        for fc in faces:
            if fc.pi == pi:
                on += 1
                continue
            front = back = False
            for p in fc.w:
                v = (p[t] - d) if t < 3 else (p[0] * n[0] + p[1] * n[1] + p[2] * n[2] - d)
                if v > EPS:
                    front = True
                elif v < -EPS:
                    back = True
            if front and back:
                fsp += 1
        score = sp * 5 + fsp * 8 + abs(fr - bk) - cnt * 2 - on * 4 + (0 if t < 3 else 6)
        if best_score is None or score < best_score:
            best_score = score
            best = pi
    pi = best
    n, d, t = planes[pi]
    front, back = [], []
    for f in frags:
        if t < 3:
            c = 1 if f.mins[t] >= d - EPS else (-1 if f.maxs[t] <= d + EPS else classify(f, n, d))
        else:
            c = classify(f, n, d)
        if c == 0:
            a, b = split_frag(ps, f, pi)
            if a is not None:
                front.append(a)
            if b is not None:
                back.append(b)
            stats["splits"] += 1
        else:
            nf = Frag([[sd[0], sd[1], sd[2] or sd[0] == pi, sd[3]] for sd in f.sides], f.contents)
            (front if c > 0 else back).append(nf)
    node = Node(pi, mins, maxs)
    ffront, fback = [], []
    for fc in faces:
        if fc.pi == pi:
            node.faces.append(fc)
            continue
        wf = clip_winding(fc.w, n, d, keep_front=True)
        wb = clip_winding(fc.w, n, d)
        if len(wf) >= 3:
            ffront.append(BFace(wf, fc.pi, fc.flip, fc.tex, fc.vecs, fc.special, fc.normal, fc.dist))
        if len(wb) >= 3:
            fback.append(BFace(wb, fc.pi, fc.flip, fc.tex, fc.vecs, fc.special, fc.normal, fc.dist))
    stats["nodes"] += 1
    fmins, fmaxs = list(mins), list(maxs)
    bmins, bmaxs = list(mins), list(maxs)
    if t < 3:
        fmins[t] = max(fmins[t], d)
        bmaxs[t] = min(bmaxs[t], d)
    node.children[0] = build_tree(ps, front, ffront, fmins, fmaxs, stats, depth + 1)
    node.children[1] = build_tree(ps, back, fback, bmins, bmaxs, stats, depth + 1)
    # collapse nodes that separate nothing
    c0, c1 = node.children
    if not node.faces and isinstance(c0, Leaf) and isinstance(c1, Leaf) and c0.contents == c1.contents:
        stats["nodes"] -= 1
        return Leaf(c0.contents, mins, maxs)
    return node


# ------------------------------------------------------------------ faces

class BFace:
    __slots__ = ("w", "pi", "flip", "tex", "vecs", "special", "normal", "dist")

    def __init__(self, w, pi, flip, tex, vecs, special, normal, dist):
        self.w = w
        self.pi = pi
        self.flip = flip
        self.tex = tex
        self.vecs = vecs
        self.special = special
        self.normal = normal
        self.dist = dist


def face_vecs(f):
    u, v = f.uaxis, f.vaxis
    if u is None or v is None:
        u, v = world_axes(f.normal)
    su = f.uscale if abs(f.uscale) > 1e-6 else 1.0
    sv = f.vscale if abs(f.vscale) > 1e-6 else 1.0
    return ([u[0] / su, u[1] / su, u[2] / su, f.ushift], [v[0] / sv, v[1] / sv, v[2] / sv, f.vshift])


def is_special(tex):
    t = tex.lower()
    # sky / liquids need no lightmap; trigger brushes are never drawn in game, so skip their lightmaps too
    return t.startswith("sky") or t.startswith("!") or t.startswith("*") or t == "aaatrigger"


def csg_faces(ps, brushes, log):
    """brushes: list of (Brush, contents, index). Returns visible BFaces."""
    faces = []
    occluders = [(b, c, i) for (b, c, i) in brushes if c in (CONTENTS_SOLID, CONTENTS_SKY)]
    boxes = {}
    for b, c, i in brushes:
        bb = b.bounds()
        boxes[i] = bb
    for b, c, bi in brushes:
        bb = boxes[bi]
        others = [(o, oi) for (o, oc, oi) in occluders
                  if oi != bi and boxes[oi] and not (boxes[oi][0][0] > bb[1][0] + 0.1 or boxes[oi][1][0] < bb[0][0] - 0.1 or
                                                     boxes[oi][0][1] > bb[1][1] + 0.1 or boxes[oi][1][1] < bb[0][1] - 0.1 or
                                                     boxes[oi][0][2] > bb[1][2] + 0.1 or boxes[oi][1][2] < bb[0][2] - 0.1)]
        for f in b.faces:
            if not f.winding or f.tex.upper() in NODRAW:
                continue
            frags = [f.winding]
            if c in (CONTENTS_SOLID, CONTENTS_SKY):
                for o, oi in others:
                    if oi < bi:
                        continue
                    same = False
                    for g in o.faces:
                        if v_dot(g.normal, f.normal) > 0.9999 and abs(g.dist - f.dist) < 0.01:
                            same = True
                            break
                    if not same:
                        continue
                    frags = clip_by_brush(frags, f, o, True)
                    if not frags:
                        break
            if not frags:
                continue
            pi, flip = ps.find(f.normal, f.dist)
            vecs = face_vecs(f)
            for w in frags:
                faces.append(BFace(w, pi, flip, f.tex, vecs, is_special(f.tex), f.normal, f.dist))
    return faces


def clip_by_brush(frags, face, other, other_later):
    """Remove the parts of frags that are inside `other` (or on its surface facing into it)."""
    outside = []
    inside = frags
    n0 = face.normal
    for g in other.faces:
        if not inside:
            break
        dn = v_dot(g.normal, n0)
        if abs(dn) > 0.9999 and abs((g.dist if dn > 0 else -g.dist) - face.dist) < 0.01:
            # coplanar
            if v_dot(g.normal, n0) < 0:
                continue                   # touching faces: our face points into the other brush -> hidden
            if other_later:
                continue                   # duplicate surface: the later brush keeps it
            outside.extend(inside)
            inside = []
            break
        new_inside = []
        for w in inside:
            front = clip_winding(w, g.normal, g.dist, keep_front=True)
            back = clip_winding(w, g.normal, g.dist)
            if len(front) >= 3:
                outside.append(front)
            if len(back) >= 3:
                new_inside.append(back)
        inside = new_inside
    return outside


def subdivide(face):
    if face.special:
        return [face]
    out = [face]
    for axis in (0, 1):
        vec = face.vecs[axis]
        l = math.sqrt(vec[0] ** 2 + vec[1] ** 2 + vec[2] ** 2)
        if l < 1e-9:
            continue
        n = [vec[0] / l, vec[1] / l, vec[2] / l]
        res = []
        for f in out:
            todo = [f.w]
            while todo:
                w = todo.pop()
                ss = [p[0] * vec[0] + p[1] * vec[1] + p[2] * vec[2] + vec[3] for p in w]
                lo, hi = min(ss), max(ss)
                if (math.ceil(hi / 16.0 - 1e-6) - math.floor(lo / 16.0 + 1e-6)) * 16 <= 256:
                    res.append(BFace(w, f.pi, f.flip, f.tex, f.vecs, False, f.normal, f.dist))
                    continue
                cut = math.floor((lo + 0.05) / SUBDIVIDE) * SUBDIVIDE + SUBDIVIDE
                if cut >= hi - 0.05 or cut <= lo + 0.05:
                    cut = math.floor((lo + hi) / 32.0) * 16.0
                    if cut <= lo + 0.05 or cut >= hi - 0.05:
                        cut = (lo + hi) / 2.0
                d = (cut - vec[3]) / l
                a = clip_winding(w, n, d)                 # s < cut
                b = clip_winding(w, n, d, keep_front=True)
                if len(a) < 3 or len(b) < 3:
                    res.append(BFace(w, f.pi, f.flip, f.tex, f.vecs, False, f.normal, f.dist))
                    continue
                todo.append(a)
                todo.append(b)
        out = res
    return out


def attach_face(ps, root, face, stats):
    """Push a face down the tree to the node whose plane it lies on."""
    stack = [(root, face.w)]
    attached = []
    while stack:
        node, w = stack.pop()
        if isinstance(node, Leaf):
            stats["lost"] += 1
            continue
        if node.plane == face.pi:
            attached.append((node, w))
            continue
        n, d, _ = ps.planes[node.plane]
        f = clip_winding(w, n, d, keep_front=True)
        b = clip_winding(w, n, d)
        if len(f) >= 3 and len(b) >= 3:
            stack.append((node.children[0], f))
            stack.append((node.children[1], b))
        elif len(f) >= 3:
            stack.append((node.children[0], f))
        elif len(b) >= 3:
            stack.append((node.children[1], b))
    return attached


def mark_leaves(ps, node, w, side_child, out):
    """Find the leaves a face (lying on node's plane) touches on the given side."""
    stack = [(node.children[side_child], w)]
    while stack:
        nd, w = stack.pop()
        if isinstance(nd, Leaf):
            if nd.contents != CONTENTS_SOLID:
                out.append(nd)
            continue
        n, d, _ = ps.planes[nd.plane]
        dots = [p[0] * n[0] + p[1] * n[1] + p[2] * n[2] - d for p in w]
        if all(abs(x) <= EPS for x in dots):
            # coplanar again: go to the side the face looks at
            stack.append((nd.children[side_child], w))
            continue
        f = clip_winding(w, n, d, keep_front=True)
        b = clip_winding(w, n, d)
        if len(f) >= 3:
            stack.append((nd.children[0], f))
        if len(b) >= 3:
            stack.append((nd.children[1], b))


# ------------------------------------------------------------------ clip hulls

def expand_brush(b, half, box=False):
    """Planes of the brush grown by the player hull. box=True: use only the bounding box
    (far fewer clipnodes - used for small round/complex decoration)."""
    planes = []
    pts = [p for f in b.faces if f.winding for p in f.winding]
    if not pts:
        return []
    mins = [min(p[k] for p in pts) for k in range(3)]
    maxs = [max(p[k] for p in pts) for k in range(3)]
    for f in ([] if box else b.faces):
        n = f.normal
        off = abs(n[0]) * half[0] + abs(n[1]) * half[1] + abs(n[2]) * half[2]
        planes.append((n, f.dist + off))
    # axial bevels (bounding box of the expanded brush)
    for k in range(3):
        nn = [0.0, 0.0, 0.0]
        nn[k] = 1.0
        if not any(abs(v_dot(p[0], nn) - 1) < 1e-6 and abs(p[1] - (maxs[k] + half[k])) < 0.01 for p in planes):
            planes.append((list(nn), maxs[k] + half[k]))
        nn = [0.0, 0.0, 0.0]
        nn[k] = -1.0
        if not any(abs(v_dot(p[0], nn) - 1) < 1e-6 and abs(p[1] - (-(mins[k] - half[k]))) < 0.01 for p in planes):
            planes.append((list(nn), -(mins[k] - half[k])))
    return planes


# ------------------------------------------------------------------ tracing (for lighting)

class Tracer:
    def __init__(self, ps, nodes, leafs):
        self.planes = ps.planes
        self.nodes = nodes      # list of (plane, child0, child1)
        self.leafs = leafs      # contents per leaf index

    def contents(self, p, node=0):
        planes = self.planes
        nodes = self.nodes
        while node >= 0:
            pl, c0, c1 = nodes[node]
            n, d, t = planes[pl]
            v = (p[t] - d) if t < 3 else (p[0] * n[0] + p[1] * n[1] + p[2] * n[2] - d)
            node = c0 if v >= 0 else c1
        return self.leafs[-node - 1]

    def first_hit(self, p1, p2, node=0):
        """Contents of the first non-empty leaf along p1->p2 (CONTENTS_EMPTY if none)."""
        planes = self.planes
        nodes = self.nodes
        stack = [(node, p1, p2)]
        while stack:
            node, a, b = stack.pop()
            while node >= 0:
                pl, c0, c1 = nodes[node]
                n, d, t = planes[pl]
                if t < 3:
                    da = a[t] - d
                    db = b[t] - d
                else:
                    da = a[0] * n[0] + a[1] * n[1] + a[2] * n[2] - d
                    db = b[0] * n[0] + b[1] * n[1] + b[2] * n[2] - d
                if da >= 0 and db >= 0:
                    node = c0
                elif da < 0 and db < 0:
                    node = c1
                else:
                    frac = da / (da - db)
                    mid = [a[0] + (b[0] - a[0]) * frac, a[1] + (b[1] - a[1]) * frac, a[2] + (b[2] - a[2]) * frac]
                    near, far = (c0, c1) if da >= 0 else (c1, c0)
                    stack.append((far, mid, b))
                    node = near
                    b = mid
            c = self.leafs[-node - 1]
            if c == CONTENTS_SOLID or c == CONTENTS_SKY:
                return c
        return CONTENTS_EMPTY


# ------------------------------------------------------------------ lighting

def parse_vec(s, n=3, default=None):
    try:
        v = [float(x) for x in str(s).split()]
        return v if len(v) >= n else default
    except (ValueError, TypeError):
        return default


def angles_to_dir(pitch, yaw):
    p = math.radians(pitch)
    y = math.radians(yaw)
    return [math.cos(p) * math.cos(y), math.cos(p) * math.sin(y), math.sin(p)]


class Lights:
    def __init__(self, entities, world_kv):
        self.points = []   # (pos, color[3] scaled, radius, spotdir, cos1, cos2)
        self.sun = None    # (dir_to_sun, color)
        self.ambient = [6.0, 6.0, 6.0]
        for e in entities:
            cls = e.classname
            o = e.origin()
            lv = parse_vec(e.kv.get("_light", "255 255 255 200"), 3, [255, 255, 255, 200])
            if len(lv) == 3:
                lv = lv + [200]
            col = [lv[0] / 255.0 * lv[3], lv[1] / 255.0 * lv[3], lv[2] / 255.0 * lv[3]]
            if cls in ("light", "light_spot") and o is not None:
                radius = max(256.0, lv[3] * 4.0)
                spot = None
                c1 = c2 = None
                if cls == "light_spot":
                    ang = parse_vec(e.kv.get("angles", "0 0 0"), 3, [0, 0, 0])
                    pitch = float(e.kv.get("pitch", ang[0]))
                    spot = angles_to_dir(pitch, ang[1])
                    c1 = math.cos(math.radians(float(e.kv.get("_cone", 30))))
                    c2 = math.cos(math.radians(float(e.kv.get("_cone2", 45))))
                self.points.append((o, col, radius, spot, c1, c2))
            elif cls == "light_environment":
                ang = parse_vec(e.kv.get("angles", "0 0 0"), 3, [0, 0, 0])
                pitch = float(e.kv.get("pitch", ang[0] if ang[0] else -60))
                d = angles_to_dir(pitch, ang[1])          # direction the light travels
                self.sun = ([-d[0], -d[1], -d[2]], [c * 0.9 for c in col])
                amb = parse_vec(e.kv.get("_diffuse_light", ""), 3, None)
                if amb:
                    b = amb[3] if len(amb) > 3 else 100
                    self.ambient = [min(110.0, amb[i] / 255.0 * b * 2.5) for i in range(3)]
                else:
                    self.ambient = [min(110.0, col[i] * 0.25) for i in range(3)]


def light_face(face, tracer, lights, shadows, minlight):
    """Returns (lightmap bytes, w, h) for a face."""
    S, T = face.vecs
    pts = face.w
    ss = [p[0] * S[0] + p[1] * S[1] + p[2] * S[2] + S[3] for p in pts]
    ts = [p[0] * T[0] + p[1] * T[1] + p[2] * T[2] + T[3] for p in pts]
    smin, smax = math.floor(min(ss) / 16.0), math.ceil(max(ss) / 16.0)
    tmin, tmax = math.floor(min(ts) / 16.0), math.ceil(max(ts) / 16.0)
    w = int(smax - smin) + 1
    h = int(tmax - tmin) + 1
    n, d = face.normal, face.dist
    # solve [S;T;N] p = [s - S3, t - T3, d]
    m = [S[:3], T[:3], n]
    det = (m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1]) - m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0])
           + m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0]))
    out = bytearray(w * h * 3)
    if abs(det) < 1e-9:
        for i in range(w * h):
            out[i * 3:i * 3 + 3] = bytes((128, 128, 128))
        return bytes(out), w, h
    inv = [[(m[1][1] * m[2][2] - m[1][2] * m[2][1]) / det, (m[0][2] * m[2][1] - m[0][1] * m[2][2]) / det, (m[0][1] * m[1][2] - m[0][2] * m[1][1]) / det],
           [(m[1][2] * m[2][0] - m[1][0] * m[2][2]) / det, (m[0][0] * m[2][2] - m[0][2] * m[2][0]) / det, (m[0][2] * m[1][0] - m[0][0] * m[1][2]) / det],
           [(m[1][0] * m[2][1] - m[1][1] * m[2][0]) / det, (m[0][1] * m[2][0] - m[0][0] * m[2][1]) / det, (m[0][0] * m[1][1] - m[0][1] * m[1][0]) / det]]
    cen = [sum(p[k] for p in pts) / len(pts) for k in range(3)]
    amb = lights.ambient
    sun = lights.sun
    near = []
    for L in lights.points:
        lp = L[0]
        # cheap reject: light behind the face plane or too far from the face
        if lp[0] * n[0] + lp[1] * n[1] + lp[2] * n[2] - d < 1.0:
            continue
        dx = lp[0] - cen[0]
        dy = lp[1] - cen[1]
        dz = lp[2] - cen[2]
        rad = L[2] + 400
        if dx * dx + dy * dy + dz * dz > rad * rad:
            continue
        near.append(L)
    sun_ndl = 0.0
    if sun:
        sun_ndl = v_dot(n, sun[0])
    for j in range(h):
        tt = (tmin + j) * 16.0 - T[3]
        for i in range(w):
            sv = (smin + i) * 16.0 - S[3]
            p = [inv[0][0] * sv + inv[0][1] * tt + inv[0][2] * d,
                 inv[1][0] * sv + inv[1][1] * tt + inv[1][2] * d,
                 inv[2][0] * sv + inv[2][1] * tt + inv[2][2] * d]
            sp = [p[0] + n[0] * 2.0, p[1] + n[1] * 2.0, p[2] + n[2] * 2.0]
            if shadows and tracer.contents(sp) in (CONTENTS_SOLID, CONTENTS_SKY):
                # luxel outside the polygon inside a wall: pull it toward the face center
                for f in (0.5, 0.85, 1.0):
                    q = [sp[k] + (cen[k] + n[k] * 2.0 - sp[k]) * f for k in range(3)]
                    if tracer.contents(q) not in (CONTENTS_SOLID, CONTENTS_SKY):
                        sp = q
                        break
            r, g, b = amb[0] + minlight, amb[1] + minlight, amb[2] + minlight
            for (lp, col, radius, spot, c1, c2) in near:
                dx = lp[0] - sp[0]
                dy = lp[1] - sp[1]
                dz = lp[2] - sp[2]
                dist2 = dx * dx + dy * dy + dz * dz
                if dist2 > radius * radius:
                    continue
                dist = math.sqrt(dist2) or 1.0
                ndl = (dx * n[0] + dy * n[1] + dz * n[2]) / dist
                if ndl <= 0:
                    continue
                atten = (320.0 / (dist + 320.0)) ** 2 * (1.0 - dist / radius)
                if spot is not None:
                    c = -(dx * spot[0] + dy * spot[1] + dz * spot[2]) / dist
                    if c < c2:
                        continue
                    if c < c1:
                        atten *= (c - c2) / max(1e-6, c1 - c2)
                if shadows and tracer.first_hit(sp, lp) != CONTENTS_EMPTY:
                    continue
                k = atten * ndl
                r += col[0] * k
                g += col[1] * k
                b += col[2] * k
            if sun and sun_ndl > 0:
                lit = True
                if shadows:
                    far = [sp[0] + sun[0][0] * 16384, sp[1] + sun[0][1] * 16384, sp[2] + sun[0][2] * 16384]
                    lit = tracer.first_hit(sp, far) in (CONTENTS_SKY, CONTENTS_EMPTY)
                if lit:
                    r += sun[1][0] * sun_ndl
                    g += sun[1][1] * sun_ndl
                    b += sun[1][2] * sun_ndl
            o = (j * w + i) * 3
            out[o] = min(255, int(r))
            out[o + 1] = min(255, int(g))
            out[o + 2] = min(255, int(b))
    return bytes(out), w, h


# ------------------------------------------------------------------ compiler

class XBSPCompiler:
    def __init__(self, md, textures, log=print, shadows=True, hull2=False):
        """md: MapData (windings computed). textures: dict NAME_UPPER -> (w, h, WadTexture or None)."""
        self.md = md
        self.textures = textures
        self.log = log
        self.shadows = shadows
        self.hull2 = hull2
        self.clip_level = 0
        self.ps = PlaneSet()
        self.out = {k: [] for k in ("nodes", "leafs", "faces", "texinfo", "clipnodes", "marks", "models",
                                    "verts", "edges", "surfedges")}
        self.out["leafs"].append((CONTENTS_SOLID, -1, [0, 0, 0], [0, 0, 0], 0, 0))   # leaf 0: shared solid leaf
        self.out["edges"].append((0, 0))
        self.vert_index = {}
        self.edge_index = {}
        self.texinfo_index = {}
        self.miptex = []          # texture names in lump order
        self.miptex_index = {}
        self.lighting = bytearray()
        self.stats = {"splits": 0, "nodes": 0, "lost": 0}
        self.face_records = []    # (BFace, model) for lighting
        self.world_tracer = None

    # ---- helpers ----
    def vertex(self, p):
        key = (round(p[0], 2), round(p[1], 2), round(p[2], 2))
        i = self.vert_index.get(key)
        if i is None:
            i = len(self.out["verts"])
            self.out["verts"].append(key)
            self.vert_index[key] = i
        return i

    def edge(self, a, b):
        i = self.edge_index.get((b, a))
        if i is not None:
            return -i
        i = self.edge_index.get((a, b))
        if i is not None:
            return i
        i = len(self.out["edges"])
        self.out["edges"].append((a, b))
        self.edge_index[(a, b)] = i
        return i

    def tex_id(self, name):
        key = name.upper()
        i = self.miptex_index.get(key)
        if i is None:
            if key not in self.textures:
                raise CompileError("texture '%s' was not found in any WAD and was not generated by the script" % name)
            i = len(self.miptex)
            self.miptex.append(name)
            self.miptex_index[key] = i
        return i

    def texinfo(self, vecs, tex, special):
        mi = self.tex_id(tex)
        key = (tuple(round(x, 5) for x in vecs[0]), tuple(round(x, 5) for x in vecs[1]), mi, 1 if special else 0)
        i = self.texinfo_index.get(key)
        if i is None:
            i = len(self.out["texinfo"])
            self.out["texinfo"].append((vecs[0], vecs[1], mi, 1 if special else 0))
            self.texinfo_index[key] = i
        return i

    # ---- brush classification ----
    @staticmethod
    def brush_contents(b):
        texs = set(f.tex.upper() for f in b.faces)
        if texs and texs <= {"ORIGIN"}:
            return "origin"
        if "ORIGIN" in texs:
            return "origin"
        if texs & {"CLIP"} and texs <= {"CLIP", "NULL", "SKIP"}:
            return "clip"
        if all(t in NODRAW for t in texs) and "NULL" not in texs:
            return "skip"
        if any(t.startswith("!") for t in texs):
            return "water"
        if any(t.startswith("SKY") for t in texs):
            return "sky"
        return "solid"

    # ---- one brush model ----
    def compile_model(self, brushes, is_world, entity=None):
        ps = self.ps
        cls = [(b, self.brush_contents(b)) for b in brushes]
        water_entity = entity is not None and entity.classname == "func_water"
        hull0 = []
        drawn = []
        for i, (b, c) in enumerate(cls):
            if c in ("origin", "skip"):
                continue
            if c == "clip":
                continue
            contents = {"solid": CONTENTS_SOLID, "sky": CONTENTS_SKY, "water": CONTENTS_WATER}[c]
            if water_entity:
                contents = CONTENTS_WATER
            drawn.append((b, contents, i))
            fr = make_frag(ps, [(f.normal, f.dist) for f in b.faces], contents)
            if fr is not None:
                hull0.append(fr)
        pts = [p for b, _ in cls for f in b.faces if f.winding for p in f.winding]
        if not pts:
            raise CompileError("a brush model has no geometry")
        mins = [min(p[k] for p in pts) for k in range(3)]
        maxs = [max(p[k] for p in pts) for k in range(3)]
        rmins = [x - 32 for x in mins]
        rmaxs = [x + 32 for x in maxs]
        t0 = time.time()
        # faces (CSG) before the tree so the tree can avoid cutting them
        faces = csg_faces(ps, drawn, self.log)
        if is_world:
            # drop the outside of the outer shell (faces on the world bounds looking out)
            def outer(f):
                n = f.normal
                for k in range(3):
                    if n[k] > 0.999 and abs(f.dist - maxs[k]) < 0.5:
                        return True
                    if n[k] < -0.999 and abs(-f.dist - mins[k]) < 0.5:
                        return True
                return False
            faces = [f for f in faces if not outer(f)]
        root = build_tree(ps, hull0, faces, rmins, rmaxs, self.stats) if hull0 else Leaf(CONTENTS_EMPTY, rmins, rmaxs)
        # subdivide the faces of every node for the lightmap size limit
        def subdiv(nd):
            if isinstance(nd, Leaf):
                return
            fs = []
            for f in nd.faces:
                fs.extend(subdivide(f))
            nd.faces = fs
            subdiv(nd.children[0])
            subdiv(nd.children[1])
        subdiv(root)
        # emit hull 0
        headnode = self.emit_hull0(root, is_world)
        # clip hulls
        heads = [headnode]
        for h in (1, 2, 3):
            if h == 2 and not self.hull2:
                heads.append(None)      # filled with hull 1 below (CS has no large monsters)
                continue
            half = HULLS[h]
            frs = []
            for b, c in cls:
                if c in ("origin", "skip"):
                    continue
                if "nonsolid" in b.flags:
                    continue
                contents = CONTENTS_WATER if (water_entity or c == "water") else CONTENTS_SOLID
                fr = make_frag(ps, expand_brush(b, half, self.clip_as_box(b)), contents)
                if fr is not None:
                    frs.append(fr)
            emins = [mins[k] - half[k] - 32 for k in range(3)]
            emaxs = [maxs[k] + half[k] + 32 for k in range(3)]
            croot = build_tree(ps, frs, [], emins, emaxs, self.stats) if frs else Leaf(CONTENTS_EMPTY, emins, emaxs)
            heads.append(self.emit_clip(croot))
        if heads[2] is None:
            heads[2] = heads[1]
        return heads, mins, maxs, time.time() - t0

    def clip_as_box(self, b):
        """Simplified collision for complex decoration (cylinders, rocks, bevels, hulls).
        clip_level rises automatically when the map has too many clipnodes."""
        if "clipbox" in b.flags:
            return True
        if self.clip_level <= 0 or len(b.faces) <= 6:
            return False                      # boxes and wedges always keep exact collision
        pts = [p for f in b.faces if f.winding for p in f.winding]
        if not pts:
            return False
        size = max(max(p[k] for p in pts) - min(p[k] for p in pts) for k in range(3))
        return size <= (128, 512, 1e9)[min(self.clip_level, 3) - 1]

    def emit_hull0(self, root, is_world):
        out = self.out
        if isinstance(root, Leaf):
            # wrap a lone leaf in a dummy node
            n = Node(self.ps.find([0, 0, 1], 0)[0], root.mins, root.maxs)
            n.children = [root, Leaf(root.contents, root.mins, root.maxs)]
            root = n
        first_node = len(out["nodes"])
        order = []

        def walk(nd):
            if isinstance(nd, Leaf):
                return
            order.append(nd)
            walk(nd.children[0])
            walk(nd.children[1])
        walk(root)
        index = {id(nd): first_node + i for i, nd in enumerate(order)}
        for nd in order:
            out["nodes"].append(None)
        # leaves
        def leaf_ref(lf):
            if lf.contents == CONTENTS_SOLID:
                return -1
            if lf.index < 0:
                lf.index = len(out["leafs"])
                out["leafs"].append(lf)
            return -(lf.index + 1)
        # faces of nodes + marksurfaces
        for nd in order:
            firstface = len(out["faces"])
            for f in nd.faces:
                side_child = 1 if f.flip else 0
                lst = []
                mark_leaves(self.ps, nd, f.w, side_child, lst)
                if not lst:
                    self.stats["hidden"] = self.stats.get("hidden", 0) + 1
                    continue          # the face looks into solid: nobody can ever see it
                fi = self.emit_face(f, nd)
                if fi is None:
                    continue
                for lf in lst:
                    lf.marks.append(fi)
            numfaces = len(out["faces"]) - firstface
            nd.faces = (firstface, numfaces)
        for i, nd in enumerate(order):
            ch = []
            for c in nd.children:
                ch.append(index[id(c)] if isinstance(c, Node) else leaf_ref(c))
            out["nodes"][first_node + i] = (nd.plane, ch[0], ch[1], nd.mins, nd.maxs, nd.faces[0], nd.faces[1])
        return first_node

    def emit_face(self, f, node):
        out = self.out
        try:
            ti = self.texinfo(f.vecs, f.tex, f.special)
        except CompileError:
            raise
        f.w = [[round(p[0], 2), round(p[1], 2), round(p[2], 2)] for p in f.w]
        # BSP faces are stored clockwise seen from the front
        w = list(reversed(f.w))
        vs = [self.vertex(p) for p in w]
        # drop duplicate consecutive vertices
        clean = []
        for v in vs:
            if not clean or clean[-1] != v:
                clean.append(v)
        if len(clean) > 1 and clean[0] == clean[-1]:
            clean.pop()
        if len(clean) < 3:
            return None
        first = len(out["surfedges"])
        for i in range(len(clean)):
            out["surfedges"].append(self.edge(clean[i], clean[(i + 1) % len(clean)]))
        fi = len(out["faces"])
        side = 1 if f.flip else 0
        out["faces"].append([f.pi, side, first, len(clean), ti, -1, f])
        return fi

    def emit_clip(self, root):
        out = self.out
        if isinstance(root, Leaf):
            n = Node(self.ps.find([0, 0, 1], 0)[0], root.mins, root.maxs)
            n.children = [root, Leaf(root.contents, root.mins, root.maxs)]
            root = n
        first = len(out["clipnodes"])
        order = []

        def walk(nd):
            if isinstance(nd, Leaf):
                return
            order.append(nd)
            walk(nd.children[0])
            walk(nd.children[1])
        walk(root)
        index = {id(nd): first + i for i, nd in enumerate(order)}
        for nd in order:
            ch = []
            for c in nd.children:
                if isinstance(c, Node):
                    ch.append(index[id(c)])
                else:
                    ch.append(CONTENTS_SOLID if c.contents in (CONTENTS_SOLID, CONTENTS_SKY) else c.contents)
            out["clipnodes"].append((nd.plane, ch[0], ch[1]))
        return first

    # ---- whole map ----
    def compile(self):
        md = self.md
        log = self.log
        t0 = time.time()
        for b in md.all_brushes():
            if any(f.winding is None for f in b.faces):
                b.compute_windings()
                b.drop_unused_faces()
        ents_out = []
        world_kv = dict(md.world.kv)
        # world
        heads, mins, maxs, dt = self.compile_model(md.world.brushes, True)
        world_nodes_end = len(self.out["nodes"])
        visleafs = len(self.out["leafs"]) - 1
        self.out["models"].append((mins, maxs, [0, 0, 0], heads, visleafs, 0, len(self.out["faces"])))
        log("    world: %d nodes, %d leafs, %d faces, %d clipnodes (%.1fs)" % (
            len(self.out["nodes"]), visleafs, len(self.out["faces"]), len(self.out["clipnodes"]), dt))
        # tracer from the world hull 0
        trace_nodes = [(n[0], n[1], n[2]) for n in self.out["nodes"]]
        trace_leafs = [lf[0] if isinstance(lf, tuple) else lf.contents for lf in self.out["leafs"]]
        self.world_tracer = Tracer(self.ps, trace_nodes, trace_leafs)
        # brush entities
        for e in md.entities:
            if not e.brushes:
                ents_out.append((e.classname, dict(e.kv)))
                continue
            kv = dict(e.kv)
            origin = None
            obr = [b for b in e.brushes if self.brush_contents(b) == "origin"]
            brushes = e.brushes
            if obr:
                bb = obr[0].bounds()
                origin = [(bb[0][k] + bb[1][k]) / 2.0 for k in range(3)]
                kv["origin"] = "%g %g %g" % tuple(origin)
                brushes = [self.translated(b, origin) for b in e.brushes if b not in obr]
            first_face = len(self.out["faces"])
            heads, mmins, mmaxs, _ = self.compile_model(brushes, False, e)
            mi = len(self.out["models"])
            self.out["models"].append((mmins, mmaxs, [0, 0, 0], heads, 0, first_face, len(self.out["faces"]) - first_face))
            kv["model"] = "*%d" % mi
            ents_out.append((e.classname, kv))
        # lighting
        self.light_all(log)
        log("    compiled in %.1fs: %d faces, %d planes, %d vertexes, %d texinfo, %d textures" % (
            time.time() - t0, len(self.out["faces"]), len(self.ps.planes), len(self.out["verts"]),
            len(self.out["texinfo"]), len(self.miptex)))
        return world_kv, ents_out

    @staticmethod
    def translated(b, origin):
        from .brush import Brush, Face
        faces = []
        for f in b.faces:
            pts = [[p[0] - origin[0], p[1] - origin[1], p[2] - origin[2]] for p in (f.winding or f.points)]
            nf = Face(pts, f.tex, f.uscale, f.vscale, f.ushift, f.vshift, f.rot, f.uaxis, f.vaxis)
            nf.normal, nf.dist = f.normal, f.dist - v_dot(f.normal, origin)
            # keep the texture aligned to the world (texture lock)
            u, v = face_vecs(f)
            nf.ushift = f.ushift + (u[0] * origin[0] + u[1] * origin[1] + u[2] * origin[2])
            nf.vshift = f.vshift + (v[0] * origin[0] + v[1] * origin[1] + v[2] * origin[2])
            faces.append(nf)
        nb = Brush(faces, b.source)
        nb.compute_windings()
        nb.drop_unused_faces()
        return nb

    def light_all(self, log):
        md = self.md
        lights = Lights(md.entities, md.world.kv)
        minlight = 0.0
        try:
            minlight = float(md.world.kv.get("_minlight", 0)) * 255.0
        except ValueError:
            pass
        if not lights.points and not lights.sun:
            lights.ambient = [140.0, 140.0, 140.0]   # no lights at all: keep the map visible
        t0 = time.time()
        total = 0
        faces = self.out["faces"]
        last = time.time()
        for i, f in enumerate(faces):
            bf = f[6]
            if bf.special:
                continue
            data, w, h = light_face(bf, self.world_tracer, lights, self.shadows, minlight)
            f[5] = len(self.lighting)
            self.lighting += data
            total += w * h
            if time.time() - last > 5:
                last = time.time()
                log("    lighting %d%% ..." % (i * 100 // max(1, len(faces))))
        log("    lighting: %d luxels, %d lights%s, shadows %s (%.1fs)" % (
            total, len(lights.points), " + sun" if lights.sun else "", "on" if self.shadows else "off", time.time() - t0))
        self.luxels = total
        if total > LUXEL_BUDGET:
            raise LightBudgetError("the map needs %d lightmap pixels but GoldSrc only has room for about %d. "
                               "Make big surfaces use bigger texture scale (e.g. texscale: 2 on floors and outer walls), "
                               "or make the map smaller" % (total, LUXEL_BUDGET), total)
        elif total > LUXEL_BUDGET * 0.8:
            log("    note: %d%% of the GoldSrc lightmap budget used - use texscale: 2 on huge floors/walls to stay safe" % (total * 100 // LUXEL_BUDGET))

    # ---- writing ----
    def write(self, path, world_kv, ents, wad_names):
        out = self.out
        # entities
        lines = []
        wk = dict(world_kv)
        wk["mapversion"] = "220"
        wk["wad"] = ";".join(wad_names)
        wk["_generator"] = "xmod Generator xbsp"

        def ent(cls, kv):
            lines.append("{")
            lines.append('"classname" "%s"' % cls)
            for k, v in kv.items():
                if k == "classname":
                    continue
                lines.append('"%s" "%s"' % (k, str(v).replace('"', "'")))
            lines.append("}")
        ent("worldspawn", wk)
        for cls, kv in ents:
            ent(cls, kv)
        entities = ("\n".join(lines) + "\n").encode("latin-1", "replace") + b"\0"
        planes = b"".join(struct.pack("<4fi", n[0], n[1], n[2], d, t) for (n, d, t) in self.ps.planes)
        # textures
        from ..img.wad import miptex_bytes
        blobs = []
        for name in self.miptex:
            w, h, tex = self.textures[name.upper()]
            out_name = "sky" if name.upper() == "SKY" else name
            if tex is not None:
                tex.name = out_name
                b = miptex_bytes(tex, embed=True)
            else:
                b = out_name.encode("ascii")[:15].ljust(16, b"\0") + struct.pack("<II4I", w, h, 0, 0, 0, 0)
            while len(b) % 4:
                b += b"\0"
            blobs.append(b)
        tl = struct.pack("<i", len(blobs))
        ofs = 4 + 4 * len(blobs)
        offs = []
        for b in blobs:
            offs.append(ofs)
            ofs += len(b)
        textures = tl + b"".join(struct.pack("<i", o) for o in offs) + b"".join(blobs)
        verts = b"".join(struct.pack("<3f", *v) for v in out["verts"])
        # nodes
        def s16(v):
            return max(-32767, min(32767, int(v)))
        nodes = b""
        for (pl, c0, c1, mn, mx, ff, nf) in out["nodes"]:
            nodes += struct.pack("<i2h3h3hHH", pl, c0, c1, s16(math.floor(mn[0])), s16(math.floor(mn[1])), s16(math.floor(mn[2])),
                                 s16(math.ceil(mx[0])), s16(math.ceil(mx[1])), s16(math.ceil(mx[2])), ff, nf)
        texinfo = b"".join(struct.pack("<8fii", *(list(a) + list(b) + [mi, fl])) for (a, b, mi, fl) in out["texinfo"])
        faces = b""
        for (pi, side, fe, ne, ti, lo, _) in out["faces"]:
            styles = (0, 255, 255, 255) if lo >= 0 else (255, 255, 255, 255)
            faces += struct.pack("<HhiHh4Bi", pi, side, fe, ne, ti, styles[0], styles[1], styles[2], styles[3], lo)
        if len(out["clipnodes"]) > 32767:
            raise ClipnodeError("the map needs %d clipnodes, GoldSrc allows 32767" % len(out["clipnodes"]), len(out["clipnodes"]))
        clipnodes = b"".join(struct.pack("<i2h", pl, c0, c1) for (pl, c0, c1) in out["clipnodes"])
        # leafs + marksurfaces
        marks = []
        leafs = b""
        for i, lf in enumerate(out["leafs"]):
            if isinstance(lf, tuple):
                leafs += struct.pack("<ii3h3hHH4B", lf[0], -1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0)
                continue
            first = len(marks)
            seen = set()
            for fi in lf.marks:
                if fi not in seen:
                    seen.add(fi)
                    marks.append(fi)
            mn, mx = lf.mins, lf.maxs
            leafs += struct.pack("<ii3h3hHH4B", lf.contents, -1, s16(math.floor(mn[0])), s16(math.floor(mn[1])), s16(math.floor(mn[2])),
                                 s16(math.ceil(mx[0])), s16(math.ceil(mx[1])), s16(math.ceil(mx[2])), first, len(marks) - first, 0, 0, 0, 0)
        marksurfaces = struct.pack("<%dH" % len(marks), *marks) if marks else b""
        edges = b"".join(struct.pack("<2H", a, b) for a, b in out["edges"])
        surfedges = struct.pack("<%di" % len(out["surfedges"]), *out["surfedges"]) if out["surfedges"] else b""
        models = b""
        for (mn, mx, org, heads, visleafs, ff, nf) in out["models"]:
            models += struct.pack("<9f4iiii", mn[0] - 1, mn[1] - 1, mn[2] - 1, mx[0] + 1, mx[1] + 1, mx[2] + 1,
                                  org[0], org[1], org[2], heads[0], heads[1], heads[2], heads[3], visleafs, ff, nf)
        lumps = [entities, planes, textures, verts, b"", nodes, texinfo, faces, bytes(self.lighting),
                 clipnodes, leafs, marksurfaces, edges, surfedges, models]
        hdr = struct.pack("<i", 30)
        body = b""
        ofs = 4 + 15 * 8
        for l in lumps:
            hdr += struct.pack("<ii", ofs + len(body), len(l))
            body += l
            while len(body) % 4:
                body += b"\0"
        with open(path, "wb") as f:
            f.write(hdr + body)
        limits = [("planes", len(self.ps.planes), 32767), ("nodes", len(out["nodes"]), 32767),
                  ("clipnodes", len(out["clipnodes"]), 32767), ("leafs", len(out["leafs"]), 8192),
                  ("faces", len(out["faces"]), 65535), ("vertexes", len(out["verts"]), 65535),
                  ("texinfo", len(out["texinfo"]), 8192), ("marksurfaces", len(marks), 65535),
                  ("models", len(out["models"]), 400)]
        for name, n, lim in limits:
            if n > lim:
                raise CompileError("map is too complex: %d %s (engine limit %d)" % (n, name, lim))
        return len(hdr) + len(body)


def _face_area(f):
    pts = f.winding or f.points
    if not pts or len(pts) < 3:
        return 0.0
    ax = ay = az = 0.0
    p0 = pts[0]
    for i in range(1, len(pts) - 1):
        a = [pts[i][k] - p0[k] for k in range(3)]
        b = [pts[i + 1][k] - p0[k] for k in range(3)]
        ax += a[1] * b[2] - a[2] * b[1]
        ay += a[2] * b[0] - a[0] * b[2]
        az += a[0] * b[1] - a[1] * b[0]
    return 0.5 * (ax * ax + ay * ay + az * az) ** 0.5


def _relax_lightmaps(md, ratio, log):
    """Automatic lightmap budget: make the biggest surfaces use coarser lightmaps (bigger texture scale).
    GoldSrc ties lightmap density to texture scale (1 luxel per 16 texels), so this is the only lever."""
    faces = []
    for b in md.all_brushes():
        for f in b.faces:
            t = (f.tex or "").lower()
            if t in ("sky", "clip", "null", "aaatrigger", "origin", "hint", "skip") or t.startswith("!"):
                continue
            faces.append((_face_area(f) / max(1e-6, abs(f.uscale * f.vscale)), f))
    faces.sort(key=lambda x: -x[0])
    total = sum(a for a, f in faces) or 1.0
    need = total * (1.0 - 1.0 / ratio)           # luxel-area we must save
    saved = 0.0
    n = 0
    for a, f in faces:
        if saved >= need:
            break
        f.uscale *= 2.0
        f.vscale *= 2.0
        saved += a * 0.75
        n += 1
    log("    auto lightmap budget: doubled texture scale on the %d largest surfaces" % n)
    return n


def expand_texlights(md, log=print):
    """Texture lights: sprinkle point lights over every face that uses a glowing texture."""
    tl = getattr(md, "texlights", None)
    if not tl or getattr(md, "_texlights_done", False):
        return 0
    from .mapdata import Entity
    n = 0
    for b in md.all_brushes():
        for f in b.faces:
            spec = tl.get((f.tex or "").upper())
            if not spec or not f.winding:
                continue
            col, br, sp = spec
            pts = f.winding
            nrm = f.normal
            area = _face_area(f)
            cnt = max(1, int(area / (sp * sp) + 0.5))
            # sample: centroid + fan of triangle centroids, capped
            cands = []
            p0 = pts[0]
            for i in range(1, len(pts) - 1):
                a, bb = pts[i], pts[i + 1]
                cands.append([(p0[k] + a[k] + bb[k]) / 3.0 for k in range(3)])
            cen = [sum(p[k] for p in pts) / len(pts) for k in range(3)]
            spots = [cen] if cnt == 1 else (cands[:cnt] if len(cands) >= cnt else cands + [cen])
            per = br / max(1, len(spots)) ** 0.5
            for p in spots:
                o = [p[k] + nrm[k] * 4.0 for k in range(3)]
                e = Entity("light", {"origin": "%g %g %g" % tuple(round(v, 1) for v in o),
                                     "_light": "%d %d %d %d" % (col[0], col[1], col[2], per)})
                md.entities.append(e)
                n += 1
    md._texlights_done = True
    if n:
        log("    texture lights: %d light points" % n)
    return n


def compile_bsp(md, bsp_path, textures, wad_names, log=print, shadows=True, auto_budget=True):
    for b in md.all_brushes():
        if any(f.winding is None for f in b.faces):
            b.compute_windings()
            b.drop_unused_faces()
    expand_texlights(md, log)
    clip_level = 0
    attempt = 0
    while True:
        attempt += 1
        c = XBSPCompiler(md, textures, log, shadows)
        c.clip_level = clip_level
        try:
            world_kv, ents = c.compile()
            size = c.write(bsp_path, world_kv, ents, wad_names)
            break
        except LightBudgetError as e:
            if not auto_budget or attempt >= 6:
                raise
            ratio = e.luxels / (LUXEL_BUDGET * 0.85)
            log("    lightmaps over budget (%d luxels) - adjusting automatically and recompiling" % e.luxels)
            if not _relax_lightmaps(md, ratio, log):
                raise
        except ClipnodeError as e:
            if not auto_budget or clip_level >= 3:
                raise CompileError(str(e) + ". Put small decoration into detail() { } / decor() { } blocks "
                                   "(own brush entities) or use fewer round shapes.")
            clip_level += 1
            log("    %d clipnodes (max 32767) - simplifying collision of %s round decoration and recompiling" % (
                e.count, ("small", "medium", "all")[clip_level - 1]))
    if c.stats["lost"]:
        log("    removed %d hidden face pieces (inside solid)" % c.stats["lost"])
    return size
