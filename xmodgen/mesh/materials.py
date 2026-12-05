"""Procedural PBR-ish materials baked into GoldSrc diffuse textures.

GoldSrc models have one 8-bit diffuse texture and per-vertex lighting, so "modern" detail is
baked into the color: ambient occlusion, cavity dirt, worn/highlighted edges, fake reflections
on metals and height-based relief shading (normal-map look) for patterns like knurling,
leather grain, weave, wood grain, panel seams and scratches.
"""

import math

# ----------------------------------------------------------------- fast 3D value noise


def _h3(x, y, z, seed):
    h = (x * 374761393 + y * 668265263 + z * 1274126177 + seed * 2147483647) & 0xFFFFFFFF
    h = ((h ^ (h >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((h ^ (h >> 16)) & 0xFFFF) / 65535.0


def noise3(x, y, z, seed=0):
    xi, yi, zi = math.floor(x), math.floor(y), math.floor(z)
    fx, fy, fz = x - xi, y - yi, z - zi
    fx = fx * fx * (3 - 2 * fx)
    fy = fy * fy * (3 - 2 * fy)
    fz = fz * fz * (3 - 2 * fz)
    xi, yi, zi = int(xi), int(yi), int(zi)
    c000 = _h3(xi, yi, zi, seed)
    c100 = _h3(xi + 1, yi, zi, seed)
    c010 = _h3(xi, yi + 1, zi, seed)
    c110 = _h3(xi + 1, yi + 1, zi, seed)
    c001 = _h3(xi, yi, zi + 1, seed)
    c101 = _h3(xi + 1, yi, zi + 1, seed)
    c011 = _h3(xi, yi + 1, zi + 1, seed)
    c111 = _h3(xi + 1, yi + 1, zi + 1, seed)
    x00 = c000 + (c100 - c000) * fx
    x10 = c010 + (c110 - c010) * fx
    x01 = c001 + (c101 - c001) * fx
    x11 = c011 + (c111 - c011) * fx
    y0 = x00 + (x10 - x00) * fy
    y1 = x01 + (x11 - x01) * fy
    return y0 + (y1 - y0) * fz


def fbm3(x, y, z, octaves=3, seed=0):
    t = 0.0
    a = 1.0
    norm = 0.0
    for o in range(octaves):
        t += noise3(x, y, z, seed + o * 31) * a
        norm += a
        a *= 0.5
        x *= 2.03
        y *= 2.03
        z *= 2.03
    return t / norm


def _clamp(x, a=0.0, b=1.0):
    return a if x < a else (b if x > b else x)


def _mix(c1, c2, t):
    return (c1[0] + (c2[0] - c1[0]) * t, c1[1] + (c2[1] - c1[1]) * t, c1[2] + (c2[2] - c1[2]) * t)


def _scale(c, s):
    return (c[0] * s, c[1] * s, c[2] * s)


def _smooth(e0, e1, x):
    t = _clamp((x - e0) / (e1 - e0)) if e1 != e0 else (1.0 if x >= e1 else 0.0)
    return t * t * (3 - 2 * t)


def _tri(p, n):
    """Triplanar 2D coordinates for pattern lookup."""
    ax, ay, az = abs(n[0]), abs(n[1]), abs(n[2])
    if az >= ax and az >= ay:
        return p[0], p[1]
    if ax >= ay:
        return p[1], p[2]
    return p[0], p[2]


# ----------------------------------------------------------------- pattern height functions (0..1)

def h_knurl(u, v, f):
    a = math.sin((u + v) * f)
    b = math.sin((u - v) * f)
    return _clamp(1.0 - (abs(a) * abs(b)) ** 0.5 * 1.2)


def h_weave(u, v, f):
    a = math.sin(u * f) * 0.5 + 0.5
    b = math.sin(v * f) * 0.5 + 0.5
    cell = (math.floor(u * f / math.pi) + math.floor(v * f / math.pi)) % 2
    return a if cell else b


def h_leather(u, v, w, f, seed):
    n1 = fbm3(u * f, v * f, w * f, 2, seed)
    return _smooth(0.35, 0.65, n1)


def h_carbon(u, v, f):
    cu = math.floor(u * f)
    cv = math.floor(v * f)
    t = (cu + cv) % 2
    fu = (u * f) % 1.0
    fv = (v * f) % 1.0
    return (math.sin(fu * math.pi) if t else math.sin(fv * math.pi)) * 0.8


def h_plates(u, v, f):
    """Panel seams on a grid (sci-fi / armor plates)."""
    gu = (u * f) % 1.0
    gv = (v * f) % 1.0
    edge = min(gu, 1 - gu, gv, 1 - gv)
    return _smooth(0.0, 0.06, edge)


# ----------------------------------------------------------------- material definitions

class Material:
    """name, preset kind, params dict, flags (fullbright/chrome/masked/additive)."""

    def __init__(self, name, kind="solid", params=None, flags=None, fn=None):
        self.name = name
        self.kind = kind
        self.p = dict(DEFAULTS.get(kind, {}))
        self.p.update(params or {})
        self.flags = list(flags or [])
        self.fn = fn                     # XGS custom function (slow path)
        if self.p.get("glow") and "fullbright" not in self.flags:
            self.flags.append("fullbright")

    def group(self):
        g = sorted(f for f in self.flags if f in ("fullbright", "chrome", "masked", "additive"))
        if self.p.get("atlas"):
            g.append("@" + str(self.p["atlas"]))       # own texture page = more pixels for this part
        return tuple(g)


DEFAULTS = {
    "solid": {"color": (160, 160, 160)},
    "damascus": {"color": (150, 156, 166), "dark": (62, 66, 76), "layers": 1.0, "warp": 1.0, "shine": 0.5, "wear": 0.5, "dir": "y"},
    "metal": {"color": (150, 155, 165), "brushed": 0.5, "scratches": 0.4, "wear": 0.6, "shine": 0.35, "dir": "x"},
    "painted": {"color": (70, 80, 60), "metal": (170, 170, 175), "wear": 0.5, "chips": 0.4, "dirt": 0.4},
    "gunmetal": {"color": (55, 58, 64), "brushed": 0.25, "scratches": 0.3, "wear": 0.8, "shine": 0.45, "dir": "x"},
    "chrome": {"color": (200, 205, 215), "brushed": 0.1, "scratches": 0.1, "wear": 0.2, "shine": 0.9, "dir": "x"},
    "gold": {"color": (212, 170, 70), "brushed": 0.2, "scratches": 0.2, "wear": 0.3, "shine": 0.7, "dir": "x"},
    "brass": {"color": (181, 150, 80), "brushed": 0.3, "scratches": 0.3, "wear": 0.5, "shine": 0.5, "dir": "x"},
    "copper": {"color": (184, 115, 70), "brushed": 0.3, "scratches": 0.3, "wear": 0.5, "shine": 0.5, "dir": "x"},
    "wood": {"color": (122, 82, 48), "dark": (78, 48, 26), "grain": 1.0, "rings": 0.6, "dir": "x", "varnish": 0.3},
    "leather": {"color": (92, 58, 36), "grain": 0.6, "wear": 0.4, "scale": 1.0},
    "rubber": {"color": (34, 34, 36), "pattern": "knurl", "density": 1.2, "relief": 0.6},
    "grip": {"color": (40, 40, 42), "pattern": "knurl", "density": 1.6, "relief": 0.8},
    "plastic": {"color": (40, 42, 46), "noise": 0.08, "wear": 0.3},
    "polymer": {"color": (52, 54, 50), "noise": 0.1, "wear": 0.35, "stipple": 0.4},
    "fabric": {"color": (70, 80, 60), "density": 2.5, "relief": 0.4},
    "carbon": {"color": (30, 30, 34), "density": 1.2, "shine": 0.4},
    "skin": {"color": (214, 170, 140), "blush": (190, 120, 100), "pores": 0.3},
    "glove": {"color": (38, 38, 40), "grain": 0.5, "wear": 0.3, "scale": 1.0},
    "stone": {"color": (125, 120, 112), "dark": (85, 80, 75), "scale": 0.08, "cracks": 0.5},
    "concrete": {"color": (140, 138, 132), "dark": (110, 108, 104), "scale": 0.1, "cracks": 0.2},
    "camo": {"colors": [(85, 90, 60), (60, 70, 45), (110, 100, 70), (40, 45, 35)], "scale": 0.08},
    "glow": {"color": (90, 200, 255), "glow": True, "pulse": 0.0},
    "plates": {"color": (90, 95, 105), "density": 0.12, "wear": 0.5, "shine": 0.3},
    "bone": {"color": (215, 205, 180), "noise": 0.15},
}

MATERIAL_KINDS = sorted(DEFAULTS.keys())


def _col(c):
    return (float(c[0]), float(c[1]), float(c[2]))


def evaluate(mat, p, n, ao, curv, light, interp=None, ctx=None):
    """Returns an (r, g, b) float color for a surface point.
    p: position, n: normal, ao: 0 (occluded) .. 1 (open), curv: <0 cavity .. >0 edge."""
    q = mat.p
    k = mat.kind
    seed = int(q.get("seed", 7))
    base = _col(q.get("color", (160, 160, 160)))
    edge = _smooth(0.05, 0.35, curv)          # 0..1 convex edges
    cavity = _smooth(0.05, 0.4, -curv)        # 0..1 concave
    relief = 0.0                               # -1..1 shading from height patterns
    c = base
    if k in ("metal", "gunmetal", "chrome", "gold", "brass", "copper"):
        d = q.get("dir", "x")
        ai = "xyz".index(d) if d in ("x", "y", "z") else 0
        along = p[ai]
        streak = fbm3(along * 0.05, p[(ai + 1) % 3] * 3.0, p[(ai + 2) % 3] * 3.0, 2, seed) - 0.5
        c = _scale(c, 1.0 + streak * 0.35 * q.get("brushed", 0.5))
        # fake environment reflection: sky above, ground below, bright horizon band
        refl = 0.85 + 0.35 * n[2] * q.get("shine", 0.35) + 0.25 * q.get("shine", 0.35) * math.exp(-(n[2] * 4) ** 2)
        c = _scale(c, refl)
        sc = q.get("scratches", 0.4)
        if sc > 0:
            u, v = _tri(p, n)
            s1 = abs(math.sin(u * 2.7 + v * 0.9 + fbm3(u * 0.3, v * 0.3, 0, 2, seed + 3) * 9))
            if s1 > 0.995 - 0.004 * sc and noise3(u * 0.6, v * 0.6, 1.0, seed + 5) > 0.55:
                c = _scale(c, 1.35)
        c = _mix(c, _scale(base, 1.6), edge * q.get("wear", 0.6) * 0.6)
    elif k == "damascus":
        # folded steel: layered bands, twisted by two levels of noise so they flow and swirl
        sw = q.get("warp", 1.0)
        w1 = fbm3(p[0] * 0.22, p[1] * 0.22, p[2] * 0.22, 3, seed) - 0.5
        w2 = fbm3(p[0] * 0.7 + w1 * 2, p[1] * 0.7, p[2] * 0.7, 2, seed + 11) - 0.5
        w = (p[0] * 0.9 + p[1] * 0.55 + p[2] * 0.75) * 0.45 + (w1 * 5.0 + w2 * 1.6) * sw
        band = 0.5 + 0.5 * math.sin(w * 6.2832 * q.get("layers", 1.0))
        band = _smooth(0.2, 0.8, band)
        c = _mix(_col(q.get("dark", (62, 66, 76))), base, band)
        refl = 0.85 + 0.35 * n[2] * q.get("shine", 0.5) + 0.3 * q.get("shine", 0.5) * math.exp(-(n[2] * 4) ** 2)
        c = _scale(c, refl)
        relief = (band - 0.5) * 0.25
        c = _mix(c, _scale(base, 1.55), edge * q.get("wear", 0.5) * 0.9)     # polished cutting edges
    elif k == "painted":
        paint = base
        metal = _col(q.get("metal", (170, 170, 175)))
        nz = fbm3(p[0] * 0.25, p[1] * 0.25, p[2] * 0.25, 3, seed)
        chip = edge * q.get("wear", 0.5) + (nz - 0.5) * q.get("chips", 0.4) * 1.6
        c = _scale(paint, 0.92 + 0.16 * fbm3(p[0] * 0.08, p[1] * 0.08, p[2] * 0.08, 2, seed + 1))
        if chip > 0.55:
            c = _scale(metal, 0.9 + 0.2 * nz)
        elif chip > 0.48:
            c = _scale(paint, 1.25)               # light rim around chips
        c = _mix(c, (60, 50, 40), cavity * q.get("dirt", 0.4) * 0.6)
    elif k == "wood":
        d = q.get("dir", "x")
        ai = "xyz".index(d) if d in ("x", "y", "z") else 0
        a1, a2 = (ai + 1) % 3, (ai + 2) % 3
        warp = fbm3(p[ai] * 0.04, p[a1] * 0.2, p[a2] * 0.2, 2, seed) * 6.0
        r = math.sqrt(p[a1] ** 2 + p[a2] ** 2) * q.get("rings", 0.6) * 2.0 + warp
        ring = 0.5 + 0.5 * math.sin(r * 3.0)
        grain = fbm3(p[ai] * 0.05, p[a1] * 4.0, p[a2] * 4.0, 2, seed + 2)
        t = _clamp(ring * 0.6 + grain * 0.6 * q.get("grain", 1.0) - 0.2)
        c = _mix(base, _col(q.get("dark", (78, 48, 26))), t)
        relief = (grain - 0.5) * 0.6
        c = _scale(c, 1.0 + q.get("varnish", 0.3) * 0.3 * max(0.0, n[2]))
    elif k in ("leather", "glove"):
        sc = q.get("scale", 1.0) * 1.3
        h = h_leather(p[0], p[1], p[2], sc, seed)
        hx = h_leather(p[0] + 0.15, p[1], p[2], sc, seed)
        relief = (hx - h) * 2.0 * q.get("grain", 0.6)
        c = _scale(base, 0.9 + 0.2 * h)
        c = _mix(c, _scale(base, 1.45), edge * q.get("wear", 0.4))
    elif k in ("rubber", "grip"):
        u, v = _tri(p, n)
        f = q.get("density", 1.2) * 2.0
        pat = q.get("pattern", "knurl")
        hf = h_knurl if pat == "knurl" else (lambda a, b, ff: h_weave(a, b, ff))
        h = hf(u, v, f)
        h2 = hf(u + 0.08, v + 0.08, f)
        relief = (h2 - h) * 3.0 * q.get("relief", 0.6)
        c = _scale(base, 0.85 + 0.3 * h)
    elif k in ("plastic", "polymer", "bone"):
        nz = fbm3(p[0] * 0.3, p[1] * 0.3, p[2] * 0.3, 2, seed)
        c = _scale(base, 1.0 + (nz - 0.5) * q.get("noise", 0.08) * 2)
        st = q.get("stipple", 0.0)
        if st > 0:
            u, v = _tri(p, n)
            s = noise3(u * 3.0, v * 3.0, 0.5, seed + 9)
            relief = (s - 0.5) * st
        c = _mix(c, _scale(base, 1.5), edge * q.get("wear", 0.3))
    elif k == "fabric":
        u, v = _tri(p, n)
        f = q.get("density", 2.5) * 3.0
        h = h_weave(u, v, f)
        relief = (h_weave(u + 0.05, v + 0.05, f) - h) * 2.0 * q.get("relief", 0.4)
        c = _scale(base, 0.85 + 0.25 * h + (fbm3(p[0] * 0.1, p[1] * 0.1, p[2] * 0.1, 2, seed) - 0.5) * 0.2)
    elif k == "carbon":
        u, v = _tri(p, n)
        h = h_carbon(u, v, q.get("density", 1.2) * 2.0)
        c = _scale(base, 0.8 + 0.6 * h)
        c = _scale(c, 0.9 + 0.3 * q.get("shine", 0.4) * max(0.0, n[2]))
    elif k == "skin":
        nz = fbm3(p[0] * 0.25, p[1] * 0.25, p[2] * 0.25, 3, seed)
        c = _mix(base, _col(q.get("blush", (190, 120, 100))), _clamp((nz - 0.45) * 1.5) * 0.5)
        pore = noise3(p[0] * 4, p[1] * 4, p[2] * 4, seed + 4)
        c = _scale(c, 1.0 + (pore - 0.5) * q.get("pores", 0.3) * 0.2)
        c = _mix(c, _scale(_col(q.get("blush", (190, 120, 100))), 0.75), cavity * 0.7)
        c = _mix(c, _scale(base, 1.08), edge * 0.5)
    elif k in ("stone", "concrete"):
        s = q.get("scale", 0.08)
        nz = fbm3(p[0] * s, p[1] * s, p[2] * s, 4, seed)
        c = _mix(base, _col(q.get("dark", (85, 80, 75))), _clamp(nz * 1.4 - 0.3))
        cr = q.get("cracks", 0.4)
        if cr > 0:
            w = abs(fbm3(p[0] * s * 2, p[1] * s * 2, p[2] * s * 2, 3, seed + 6) - 0.5)
            if w < 0.012 * cr:
                c = _scale(c, 0.55)
        relief = (nz - 0.5) * 0.5
    elif k == "camo":
        cols = [_col(x) for x in q.get("colors", DEFAULTS["camo"]["colors"])]
        s = q.get("scale", 0.08)
        nz = fbm3(p[0] * s, p[1] * s, p[2] * s, 3, seed)
        c = cols[min(len(cols) - 1, int(nz * len(cols) * 1.2 - 0.1 * len(cols)))]
    elif k == "plates":
        u, v = _tri(p, n)
        f = q.get("density", 0.12)
        h = h_plates(u, v, f)
        relief = (h_plates(u + 0.3, v + 0.3, f) - h) * 1.5
        c = _scale(base, 0.75 + 0.25 * h)
        c = _scale(c, 0.9 + 0.3 * q.get("shine", 0.3) * max(0.0, n[2]))
        c = _mix(c, _scale(base, 1.5), edge * q.get("wear", 0.5) * 0.6)
    elif k == "glow":
        nz = fbm3(p[0] * 0.2, p[1] * 0.2, p[2] * 0.2, 2, seed)
        c = _scale(base, 0.85 + 0.3 * nz)
        return (min(255.0, c[0]), min(255.0, c[1]), min(255.0, c[2]))
    # ---- shared lighting-style finish
    if relief:
        c = _scale(c, 1.0 + _clamp(relief, -0.6, 0.6) * 0.5)
    ao_s = q.get("ao", 1.0)
    occl = 1.0 - (1.0 - ao) * 0.75 * ao_s
    c = _scale(c, occl)
    if light:
        ld = light
        l = n[0] * ld[0] + n[1] * ld[1] + n[2] * ld[2]
        c = _scale(c, 1.0 + 0.18 * l)
    return c
