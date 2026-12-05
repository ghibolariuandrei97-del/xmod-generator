"""Procedural / image skyboxes -> 6 TGA files laid out exactly the way the GoldSrc engine samples them.

Engine (gl_warp.c): suffixes rt bk lf ft up dn, drawn faces i use texture r_skyTexOrder[i] = {0,2,1,3,4,5}
and map (s,t,1) -> direction with st_to_vec. We invert that per pixel, so any direction function
(gradient, sun, clouds, mountains or an equirectangular panorama) lands seamlessly on the cube.
"""

import math
import os
import struct

from .image import Image
from .texgen import fbm

SUFFIX = ["rt", "bk", "lf", "ft", "up", "dn"]
TEX_ORDER = [0, 2, 1, 3, 4, 5]
ST_TO_VEC = [(3, -1, 2), (-3, 1, 2), (1, 3, 2), (-1, -3, 2), (-2, -1, 3), (2, -1, -3)]


def face_dir(axis, s, t):
    b = (s, t, 1.0)
    v = []
    for k in ST_TO_VEC[axis]:
        v.append(-b[-k - 1] if k < 0 else b[k - 1])
    n = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    return (v[0] / n, v[1] / n, v[2] / n)


def write_tga(path, img):
    """24-bit uncompressed, bottom-up (what the engine loader expects)."""
    out = bytearray(struct.pack("<BBBHHBHHHHBB", 0, 0, 2, 0, 0, 0, 0, 0, img.w, img.h, 24, 0))
    p = img.px
    for y in range(img.h - 1, -1, -1):
        row = y * img.w * 4
        for x in range(img.w):
            o = row + x * 4
            out += bytes((p[o + 2], p[o + 1], p[o]))
    with open(path, "wb") as f:
        f.write(out)


def _mix(a, b, t):
    return [a[k] + (b[k] - a[k]) * t for k in range(3)]


def _dir_from(yaw, pitch):
    y, p = math.radians(yaw), math.radians(pitch)
    return (math.cos(p) * math.cos(y), math.cos(p) * math.sin(y), math.sin(p))


class SkySpec:
    def __init__(self, **o):
        self.top = o.get("top", (40, 80, 160))
        self.horizon = o.get("horizon", (170, 200, 230))
        self.ground = o.get("ground", (70, 70, 75))
        self.sun = o.get("sun")                # (yaw, pitch) or None
        self.sun_color = o.get("sun_color", (255, 240, 200))
        self.sun_size = float(o.get("sun_size", 3.0))
        self.glow = float(o.get("glow", 0.6))
        self.clouds = float(o.get("clouds", 0.0))
        self.cloud_color = o.get("cloud_color", (250, 250, 255))
        self.cloud_shadow = o.get("cloud_shadow", None)
        self.cloud_scale = float(o.get("cloud_scale", 1.0))
        self.stars = float(o.get("stars", 0.0))
        self.moon = o.get("moon")
        self.moon_color = o.get("moon_color", (235, 235, 220))
        self.moon_size = float(o.get("moon_size", 2.5))
        self.mountains = float(o.get("mountains", 0.0))
        self.mountain_color = o.get("mountain_color", (60, 70, 85))
        self.mountain_layers = int(o.get("mountain_layers", 2))
        self.haze = float(o.get("haze", 0.35))
        self.seed = int(o.get("seed", 1))
        self.panorama = o.get("panorama")      # Image (equirectangular, 2:1)

    def color(self, d):
        x, y, z = d
        if self.panorama is not None:
            return self._pano(d)
        # base gradient
        if z >= 0:
            t = z ** 0.55
            col = _mix(self.horizon, self.top, t)
        else:
            t = min(1.0, (-z) ** 0.5 * 1.4)
            col = _mix(self.horizon, self.ground, t)
        az = math.atan2(y, x)
        el = math.asin(max(-1.0, min(1.0, z)))
        # stars
        if self.stars > 0 and z > 0.02:
            g = 900.0
            u = int((az + math.pi) * g / 6.0)
            v = int((el) * g / 6.0)
            h = ((u * 73856093) ^ (v * 19349663) ^ (self.seed * 83492791)) & 0xffffff
            if (h % 1000) < self.stars * 9:
                b = 120 + (h >> 10) % 135
                k = min(1.0, z * 4)
                col = _mix(col, (b, b, min(255, b + 20)), k)
        # sun glow + disk
        if self.sun is not None:
            sd = _dir_from(*self.sun)
            dot = x * sd[0] + y * sd[1] + z * sd[2]
            ang = math.degrees(math.acos(max(-1.0, min(1.0, dot))))
            if self.glow > 0:
                gl = self.glow * (max(0.0, dot) ** 8 * 0.6 + max(0.0, dot) ** 64 * 0.6)
                col = _mix(col, self.sun_color, min(1.0, gl))
            if ang < self.sun_size:
                e = min(1.0, (self.sun_size - ang) / (self.sun_size * 0.25))
                col = _mix(col, [min(255, c + 20) for c in self.sun_color], e)
        if self.moon is not None:
            md = _dir_from(*self.moon)
            dot = x * md[0] + y * md[1] + z * md[2]
            ang = math.degrees(math.acos(max(-1.0, min(1.0, dot))))
            if ang < self.moon_size * 3:
                col = _mix(col, self.moon_color, 0.25 * (1 - ang / (self.moon_size * 3)) ** 2)
            if ang < self.moon_size:
                spot = fbm(az * 8 + 3, el * 8, 2, 3, self.seed + 7)
                mc = [c * (0.8 + 0.25 * spot) for c in self.moon_color]
                col = _mix(col, mc, min(1.0, (self.moon_size - ang) / (self.moon_size * 0.15)))
        # clouds: projected on a flat cloud layer
        if self.clouds > 0 and z > 0.015:
            k = self.cloud_scale * 0.45 / max(z, 0.06)
            u, v = x * k, y * k
            n = fbm(u + 50.0, v + 50.0, 3, 5, self.seed + 3)
            cov = 1.0 - self.clouds
            a = max(0.0, (n - cov * 0.62 - 0.18) / 0.3)
            a = min(1.0, a) * min(1.0, z * 6.0)
            if a > 0:
                shade = self.cloud_shadow or [c * 0.62 for c in self.cloud_color]
                lit = fbm(u + 50.4, v + 49.8, 3, 4, self.seed + 3)
                cc = _mix(shade, self.cloud_color, max(0.0, min(1.0, 0.45 + (n - lit) * 4 + 0.35)))
                if self.sun is not None:
                    sd = _dir_from(*self.sun)
                    dot = max(0.0, x * sd[0] + y * sd[1] + z * sd[2])
                    cc = _mix(cc, self.sun_color, dot ** 6 * 0.6)
                col = _mix(col, cc, a * 0.95)
        # mountains (silhouette layers on the horizon)
        if self.mountains > 0:
            for L in range(self.mountain_layers, 0, -1):
                u = (az + math.pi) / (2 * math.pi)
                n = fbm(u, 0.31 * L, 5 + 3 * L, 5, self.seed + L)
                n2 = max(0.0, min(1.0, (n - 0.3) * 2.2))
                hgt = self.mountains * (0.015 + 0.3 * n2 ** 1.6) * (1.0 - 0.3 * (L - 1))
                if el < hgt and el > -0.2:
                    depth = (L - 1) / max(1, self.mountain_layers)
                    mc = _mix(self.mountain_color, self.horizon, depth * 0.6 + self.haze * 0.3)
                    rim = max(0.0, 1 - (hgt - el) / 0.01) * 0.25
                    mc = _mix(mc, self.horizon, rim)
                    col = mc
                    break
        # horizon haze
        if self.haze > 0:
            h = max(0.0, 1 - abs(z) * 5) ** 2 * self.haze
            col = _mix(col, self.horizon, h * 0.6)
        return col

    def _pano(self, d):
        x, y, z = d
        img = self.panorama
        u = (math.atan2(y, x) / (2 * math.pi)) + 0.5
        v = 0.5 - math.asin(max(-1.0, min(1.0, z))) / math.pi
        fx = (1.0 - u) * img.w - 0.5
        fy = v * (img.h - 1)
        x0 = int(math.floor(fx)) % img.w
        x1 = (x0 + 1) % img.w
        y0 = max(0, min(img.h - 1, int(fy)))
        y1 = min(img.h - 1, y0 + 1)
        tx = fx - math.floor(fx)
        ty = fy - int(fy)
        c00, c10, c01, c11 = img.get(x0, y0), img.get(x1, y0), img.get(x0, y1), img.get(x1, y1)
        return [(c00[k] * (1 - tx) + c10[k] * tx) * (1 - ty) + (c01[k] * (1 - tx) + c11[k] * tx) * ty for k in range(3)]


def render_faces(spec, size=256):
    """Returns {suffix: Image}."""
    faces = {}
    for axis in range(6):
        tex = TEX_ORDER[axis]
        img = Image(size, size)
        for py in range(size):
            t01 = (py + 0.5) / size
            t = 1.0 - 2.0 * t01
            for px in range(size):
                s = 2.0 * (px + 0.5) / size - 1.0
                c = spec.color(face_dir(axis, s, t))
                # tiny ordered dither keeps gradients smooth after 8-bit
                dth = ((px * 7 + py * 13) % 5 - 2) * 0.6
                img.set(px, py, (max(0, min(255, int(c[0] + dth))), max(0, min(255, int(c[1] + dth))), max(0, min(255, int(c[2] + dth))), 255))
        faces[SUFFIX[tex]] = img
    return faces


def write_sky(out_dir, name, faces):
    d = os.path.join(out_dir, "gfx", "env")
    os.makedirs(d, exist_ok=True)
    paths = []
    for suf in SUFFIX:
        p = os.path.join(d, name + suf + ".tga")
        write_tga(p, faces[suf])
        paths.append(p)
    return paths


def preview_cross(faces, path):
    """Horizontal-cross preview image (for humans)."""
    n = faces["up"].w
    q = max(1, n // 128)
    m = n // q
    img = Image(m * 4, m * 3, (20, 20, 24, 255))
    place = {"up": (1, 0), "lf": (0, 1), "ft": (1, 1), "rt": (2, 1), "bk": (3, 1), "dn": (1, 2)}
    for suf, (cx, cy) in place.items():
        f = faces[suf]
        for y in range(m):
            for x in range(m):
                img.set(cx * m + x, cy * m + y, f.get(x * q, y * q))
    img.save_png(path)
