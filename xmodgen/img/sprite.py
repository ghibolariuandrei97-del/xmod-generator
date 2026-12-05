"""GoldSrc sprites (.spr, IDSP version 2): writer, reader and procedural effect frames."""

import math
import struct

from .image import Image, quantize, nearest_index

TYPES = {"parallel_upright": 0, "facing_upright": 1, "parallel": 2, "oriented": 3, "parallel_oriented": 4}
FORMATS = {"normal": 0, "additive": 1, "indexalpha": 2, "alphatest": 3}


class SpriteError(Exception):
    pass


def write_spr(path, frames, kind="parallel", fmt="additive", sync=0, beamlength=0.0, color=None):
    """frames: list of RGBA Images (same size recommended). One shared 256-color palette.

    additive   - black = invisible, bright = glow (fire, muzzle flashes, sparks, lights)
    indexalpha - one color, alpha from luminance/alpha (smoke, decal-like shapes)
    alphatest  - palette index 255 transparent (cut-out icons, foliage)
    normal     - opaque
    """
    if not frames:
        raise SpriteError("sprite has no frames")
    w = max(f.w for f in frames)
    h = max(f.h for f in frames)
    if w > 512 or h > 512:
        raise SpriteError("sprite frames must be at most 512x512 (got %dx%d)" % (w, h))
    if kind not in TYPES:
        raise SpriteError("unknown sprite type '%s' (%s)" % (kind, ", ".join(TYPES)))
    if fmt not in FORMATS:
        raise SpriteError("unknown sprite format '%s' (%s)" % (fmt, ", ".join(FORMATS)))
    # build a palette over all frames
    if fmt == "indexalpha":
        col = color or _avg_color(frames)
        pal = [(i * 0, i * 0, i * 0) for i in range(256)]
        pal = [(col[0], col[1], col[2])] * 256          # engine uses the LAST palette color for every pixel
        idx_frames = []
        for f in frames:
            data = bytearray(f.w * f.h)
            for i in range(f.w * f.h):
                o = i * 4
                a = f.px[o + 3] * max(f.px[o], f.px[o + 1], f.px[o + 2]) // 255
                data[i] = a
            idx_frames.append((f.w, f.h, data))
    else:
        sheet = Image(w, h * len(frames), (0, 0, 0, 255))
        for n, f in enumerate(frames):
            for y in range(f.h):
                for x in range(f.w):
                    sheet.set(x, y + n * h, f.get(x, y))
        if fmt == "additive":
            # premultiply alpha into color: transparent = black
            p = sheet.px
            for i in range(0, len(p), 4):
                a = p[i + 3]
                if a < 255:
                    p[i] = p[i] * a // 255
                    p[i + 1] = p[i + 1] * a // 255
                    p[i + 2] = p[i + 2] * a // 255
                p[i + 3] = 255
        idx, pal = quantize(sheet, 256, 255 if fmt == "alphatest" else None)
        idx_frames = []
        for n, f in enumerate(frames):
            data = bytearray(f.w * f.h)
            for y in range(f.h):
                off = (y + n * h) * w
                data[y * f.w:(y + 1) * f.w] = idx[off:off + f.w]
            idx_frames.append((f.w, f.h, data))
    radius = math.sqrt((w / 2.0) ** 2 + (h / 2.0) ** 2)
    out = bytearray(b"IDSP")
    out += struct.pack("<iiifiiifi", 2, TYPES[kind], FORMATS[fmt], radius, w, h, len(frames), beamlength, sync)
    out += struct.pack("<h", 256)
    for r, g, b in pal[:256]:
        out += bytes((int(r), int(g), int(b)))
    for fw, fh, data in idx_frames:
        out += struct.pack("<i", 0)                         # SPR_SINGLE
        out += struct.pack("<iiii", -(fw // 2), fh // 2, fw, fh)
        out += bytes(data)
    with open(path, "wb") as f:
        f.write(out)
    return len(out)


def _avg_color(frames):
    r = g = b = n = 0
    for f in frames:
        p = f.px
        for i in range(0, len(p), 4):
            a = p[i + 3]
            if a > 32:
                r += p[i]
                g += p[i + 1]
                b += p[i + 2]
                n += 1
    n = max(1, n)
    return (r // n, g // n, b // n)


def read_spr(path):
    with open(path, "rb") as f:
        d = f.read()
    if d[:4] != b"IDSP":
        raise SpriteError("not a sprite file")
    ver, typ, fmt, radius, w, h, nframes, beam, sync = struct.unpack_from("<iiifiiifi", d, 4)
    if ver != 2:
        raise SpriteError("unsupported sprite version %d (GoldSrc uses 2)" % ver)
    o = 40
    (npal,) = struct.unpack_from("<h", d, o)
    o += 2
    pal = [tuple(d[o + i * 3:o + i * 3 + 3]) for i in range(npal)]
    o += npal * 3
    frames = []
    for _ in range(nframes):
        (ft,) = struct.unpack_from("<i", d, o)
        o += 4
        if ft != 0:
            raise SpriteError("frame groups are not supported by the reader")
        ox, oy, fw, fh = struct.unpack_from("<iiii", d, o)
        o += 16
        data = d[o:o + fw * fh]
        o += fw * fh
        img = Image(fw, fh)
        for i, ix in enumerate(data):
            if fmt == 2:
                r, g, b = pal[-1]
                img.px[i * 4:i * 4 + 4] = bytes((r, g, b, ix))
            else:
                r, g, b = pal[ix]
                a = 0 if (fmt == 3 and ix == 255) else 255
                img.px[i * 4:i * 4 + 4] = bytes((r, g, b, a))
        frames.append(img)
    inv = {v: k for k, v in TYPES.items()}
    invf = {v: k for k, v in FORMATS.items()}
    return {"type": inv.get(typ, typ), "format": invf.get(fmt, fmt), "width": w, "height": h, "frames": frames}


# ----------------------------------------------------------------- procedural effects

def _rgb(c):
    return (int(c[0]), int(c[1]), int(c[2]))


def fx_glow(size, color, core=0.25, falloff=2.2, t=0.0):
    img = Image(size, size, (0, 0, 0, 0))
    c = size / 2.0
    for y in range(size):
        for x in range(size):
            d = math.hypot(x + 0.5 - c, y + 0.5 - c) / c
            if d >= 1:
                continue
            a = (1 - d) ** falloff
            if d < core:
                a = 1.0
            wv = min(1.0, a * 1.2)
            col = [min(255, int(color[k] + (255 - color[k]) * max(0.0, 1 - d / core) * 0.8)) for k in range(3)] if d < core else color
            img.set(x, y, (col[0], col[1], col[2], int(255 * wv)))
    return img


def fx_flare(size, color, rays=6, t=0.0, seed=1):
    import random
    rnd = random.Random(seed)
    img = fx_glow(size, color, 0.12, 3.0)
    c = size / 2.0
    angs = [rnd.uniform(0, math.pi * 2) + t for _ in range(rays)]
    lens = [rnd.uniform(0.6, 1.0) for _ in range(rays)]
    for y in range(size):
        for x in range(size):
            dx, dy = x + 0.5 - c, y + 0.5 - c
            d = math.hypot(dx, dy) / c
            if d >= 1 or d < 0.02:
                continue
            a = math.atan2(dy, dx)
            best = 0.0
            for ang, ln in zip(angs, lens):
                da = abs((a - ang + math.pi) % (2 * math.pi) - math.pi)
                width = 0.06 * (1 - d / ln) if d < ln else 0
                if width > 0 and da < width:
                    best = max(best, (1 - da / width) * (1 - d / ln))
            if best > 0:
                old = img.get(x, y)
                v = min(255, old[3] + int(best * 255))
                img.set(x, y, (color[0], color[1], color[2], v))
    return img


def fx_muzzle(size, color=(255, 200, 120), t=0.0, seed=1):
    """Star-shaped muzzle flash (look down the barrel)."""
    import random
    rnd = random.Random(seed)
    img = Image(size, size, (0, 0, 0, 0))
    c = size / 2.0
    prongs = 5
    off = rnd.uniform(0, 6.28)
    lens = [rnd.uniform(0.65, 1.0) for _ in range(prongs)]
    for y in range(size):
        for x in range(size):
            dx, dy = x + 0.5 - c, y + 0.5 - c
            d = math.hypot(dx, dy) / c
            if d >= 1:
                continue
            a = math.atan2(dy, dx) + off
            k = (a % (2 * math.pi / prongs)) / (2 * math.pi / prongs)
            i = int(((a % (2 * math.pi)) / (2 * math.pi)) * prongs) % prongs
            shape = lens[i] * (1 - abs(k - 0.5) * 1.6)
            v = 0.0
            if d < shape:
                v = (1 - d / max(shape, 1e-3)) ** 0.8
            core = max(0.0, 1 - d / 0.3)
            v = min(1.0, v + core)
            if v <= 0:
                continue
            hot = core ** 1.5
            col = [int(color[j] + (255 - color[j]) * hot) for j in range(3)]
            img.set(x, y, (col[0], col[1], col[2], int(255 * v)))
    return img


def fx_smoke(size, color=(140, 140, 140), t=0.0, seed=1):
    from .texgen import fbm
    img = Image(size, size, (0, 0, 0, 0))
    c = size / 2.0
    for y in range(size):
        for x in range(size):
            d = math.hypot(x + 0.5 - c, y + 0.5 - c) / c
            if d >= 1:
                continue
            n = fbm(x / size + t * 0.3, y / size + t * 0.2, 4, 4, seed)
            a = max(0.0, (1 - d) ** 1.4 * (0.4 + n)) * 0.9
            img.set(x, y, (color[0], color[1], color[2], int(min(1.0, a) * 255)))
    return img


def fx_ring(size, color, width=0.12, t=0.5):
    img = Image(size, size, (0, 0, 0, 0))
    c = size / 2.0
    r0 = 0.15 + 0.8 * t
    for y in range(size):
        for x in range(size):
            d = math.hypot(x + 0.5 - c, y + 0.5 - c) / c
            v = max(0.0, 1 - abs(d - r0) / width)
            if v > 0:
                img.set(x, y, (color[0], color[1], color[2], int(255 * v * (1 - t * 0.7))))
    return img


def fx_spark(size, color=(255, 220, 140), t=0.0, seed=1, count=14):
    import random
    rnd = random.Random(seed)
    img = Image(size, size, (0, 0, 0, 0))
    c = size / 2.0
    for _ in range(count):
        ang = rnd.uniform(0, math.pi * 2)
        ln = rnd.uniform(0.3, 0.95) * c
        r0 = ln * t
        r1 = min(c - 1, r0 + ln * 0.35)
        steps = int(r1 - r0) + 2
        for s in range(steps):
            r = r0 + (r1 - r0) * s / steps
            x = int(c + math.cos(ang) * r)
            y = int(c + math.sin(ang) * r)
            v = int(255 * (s / steps) * (1 - t * 0.6))
            if 0 <= x < size and 0 <= y < size:
                old = img.get(x, y)
                if v > old[3]:
                    img.set(x, y, (color[0], color[1], color[2], v))
    return img


EFFECTS = {"glow": fx_glow, "flare": fx_flare, "muzzle": fx_muzzle, "smoke": fx_smoke, "ring": fx_ring, "spark": fx_spark}
