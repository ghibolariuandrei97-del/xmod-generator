"""Procedural texture painting operations.

All functions draw onto an Image (RGBA). They are exposed to scripts inside
texture("NAME", w, h) { ... } blocks of both maps and models.
"""

import math

from .image import Image, ImageError
from .font5x7 import FONT

NAMED_COLORS = {
    "black": (0, 0, 0), "white": (255, 255, 255), "red": (200, 30, 30), "green": (40, 160, 40),
    "blue": (40, 60, 200), "yellow": (230, 200, 40), "orange": (230, 120, 30), "purple": (130, 50, 160),
    "pink": (230, 120, 170), "brown": (110, 70, 40), "gray": (128, 128, 128), "grey": (128, 128, 128),
    "darkgray": (64, 64, 64), "lightgray": (192, 192, 192), "cyan": (40, 200, 210), "magenta": (200, 40, 200),
    "sand": (194, 170, 120), "concrete": (140, 138, 132), "steel": (120, 128, 138), "rust": (140, 70, 35),
    "wood": (130, 90, 50), "darkwood": (80, 52, 30), "grass": (70, 110, 40), "dirt": (100, 80, 55),
    "brick": (150, 70, 50), "mortar": (175, 170, 160), "gold": (212, 175, 55), "silver": (190, 190, 200),
    "skin": (225, 180, 150), "olive": (100, 105, 50), "navy": (20, 30, 80), "khaki": (170, 160, 110),
    "clear": (0, 0, 255, 0), "transparent": (0, 0, 255, 0),
}


def parse_color(v, what="color"):
    """Accepts [r,g,b], [r,g,b,a], "#rrggbb", "#rrggbbaa", a named color, or a gray number."""
    if isinstance(v, str):
        s = v.strip().lower()
        if s in NAMED_COLORS:
            c = NAMED_COLORS[s]
            return c if len(c) == 4 else c + (255,)
        if s.startswith("#") and len(s) in (7, 9, 4):
            try:
                if len(s) == 4:
                    return (int(s[1] * 2, 16), int(s[2] * 2, 16), int(s[3] * 2, 16), 255)
                r, g, b = int(s[1:3], 16), int(s[3:5], 16), int(s[5:7], 16)
                a = int(s[7:9], 16) if len(s) == 9 else 255
                return (r, g, b, a)
            except ValueError:
                pass
        raise ImageError("unknown %s %r (use [r,g,b], \"#rrggbb\" or a name like \"red\")" % (what, v))
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        g = _c8(v)
        return (g, g, g, 255)
    if isinstance(v, (list, tuple)) and len(v) in (3, 4):
        vals = [_c8(x) for x in v]
        if len(vals) == 3:
            vals.append(255)
        return tuple(vals)
    raise ImageError("bad %s %r" % (what, v))


def _c8(x):
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        raise ImageError("color components must be numbers 0-255")
    return max(0, min(255, int(round(x))))


# ---- noise ------------------------------------------------------------------------

def _hash(x, y, seed):
    h = (x * 374761393 + y * 668265263 + seed * 2147483647) & 0xFFFFFFFF
    h = ((h ^ (h >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((h ^ (h >> 16)) & 0xFFFFFF) / float(0xFFFFFF)


def value_noise(u, v, period, seed):
    """Tileable value noise; u, v in lattice units, wraps every `period` cells."""
    x0 = math.floor(u)
    y0 = math.floor(v)
    fx = u - x0
    fy = v - y0
    fx = fx * fx * (3 - 2 * fx)
    fy = fy * fy * (3 - 2 * fy)
    x0i = int(x0) % period
    y0i = int(y0) % period
    x1i = (x0i + 1) % period
    y1i = (y0i + 1) % period
    a = _hash(x0i, y0i, seed)
    b = _hash(x1i, y0i, seed)
    c = _hash(x0i, y1i, seed)
    d = _hash(x1i, y1i, seed)
    return (a + (b - a) * fx) + ((c + (d - c) * fx) - (a + (b - a) * fx)) * fy


def fbm(nx, ny, scale, octaves, seed, persistence=0.5):
    """nx, ny in 0..1 (texture space). Tileable. Returns 0..1."""
    total = 0.0
    amp = 1.0
    norm = 0.0
    s = max(1, int(scale))
    for o in range(octaves):
        total += value_noise(nx * s, ny * s, s, seed + o * 1013) * amp
        norm += amp
        amp *= persistence
        s *= 2
    return total / norm


def noise_field(w, h, scale, octaves, seed):
    return [[fbm(x / w, y / h, scale, octaves, seed) for x in range(w)] for y in range(h)]


# ---- painting ops -------------------------------------------------------------------

def fill(img, color):
    c = bytes(color)
    img.px[:] = c * (img.w * img.h)


def rect(img, x, y, w, h, color, filled=True, width=1):
    x, y, w, h = int(x), int(y), int(w), int(h)
    if filled:
        for yy in range(max(0, y), min(img.h, y + h)):
            for xx in range(max(0, x), min(img.w, x + w)):
                img.blend(xx, yy, color)
    else:
        for i in range(int(width)):
            rect(img, x + i, y + i, w - 2 * i, 1, color)
            rect(img, x + i, y + h - 1 - i, w - 2 * i, 1, color)
            rect(img, x + i, y + i, 1, h - 2 * i, color)
            rect(img, x + w - 1 - i, y + i, 1, h - 2 * i, color)


def circle(img, cx, cy, r, color, filled=True, width=1):
    r2 = r * r
    ri = (r - width) ** 2 if not filled else -1
    for yy in range(max(0, int(cy - r - 1)), min(img.h, int(cy + r + 2))):
        for xx in range(max(0, int(cx - r - 1)), min(img.w, int(cx + r + 2))):
            d = (xx + 0.5 - cx) ** 2 + (yy + 0.5 - cy) ** 2
            if d <= r2 and d >= ri:
                img.blend(xx, yy, color)


def line(img, x0, y0, x1, y1, color, width=1):
    dx, dy = x1 - x0, y1 - y0
    n = int(max(abs(dx), abs(dy))) + 1
    hw = max(0.5, width / 2.0)
    for i in range(n + 1):
        t = i / float(n)
        x = x0 + dx * t
        y = y0 + dy * t
        if width <= 1:
            img.blend(int(x), int(y), color)
        else:
            circle(img, x, y, hw, color)


def gradient(img, c1, c2, direction="v"):
    w, h = img.w, img.h
    for y in range(h):
        for x in range(w):
            if direction == "h":
                t = x / max(1, w - 1)
            elif direction == "radial":
                t = min(1.0, math.hypot(x - w / 2, y - h / 2) / (0.5 * math.hypot(w, h)))
            elif direction == "diag":
                t = (x + y) / max(1, w + h - 2)
            else:
                t = y / max(1, h - 1)
            img.set(x, y, tuple(int(c1[k] + (c2[k] - c1[k]) * t) for k in range(4)))


def noise(img, amount, seed=1, mono=True):
    import random
    r = random.Random(seed)
    p = img.px
    for i in range(0, len(p), 4):
        if mono:
            d = int(r.uniform(-amount, amount))
            p[i] = max(0, min(255, p[i] + d))
            p[i + 1] = max(0, min(255, p[i + 1] + d))
            p[i + 2] = max(0, min(255, p[i + 2] + d))
        else:
            for k in range(3):
                p[i + k] = max(0, min(255, p[i + k] + int(r.uniform(-amount, amount))))


def clouds(img, c1, c2, scale=4, octaves=4, seed=1, mix=1.0, contrast=1.0):
    w, h = img.w, img.h
    for y in range(h):
        for x in range(w):
            t = fbm(x / w, y / h, scale, octaves, seed)
            t = max(0.0, min(1.0, (t - 0.5) * contrast + 0.5))
            col = tuple(int(c1[k] + (c2[k] - c1[k]) * t) for k in range(3)) + (255,)
            img.blend(x, y, col, mix)


def checker(img, size, c1, c2):
    size = max(1, int(size))
    for y in range(img.h):
        for x in range(img.w):
            img.set(x, y, c1 if ((x // size) + (y // size)) % 2 == 0 else c2)


def stripes(img, width, c1, c2, direction="v"):
    width = max(1, int(width))
    for y in range(img.h):
        for x in range(img.w):
            k = x if direction == "v" else (y if direction == "h" else x + y)
            img.set(x, y, c1 if (k // width) % 2 == 0 else c2)


def grid(img, spacing, color, width=1, offset=0):
    spacing = max(2, int(spacing))
    for y in range(img.h):
        for x in range(img.w):
            if (x + offset) % spacing < width or (y + offset) % spacing < width:
                img.blend(x, y, color)


def _vary(c, amount, rnd):
    d = rnd.uniform(-amount, amount)
    return tuple(max(0, min(255, int(c[k] + d))) for k in range(3)) + (255,)


def bricks(img, bw, bh, mortar, color, mortar_color, variation=18, seed=3, offset=0.5, bevel=True):
    import random
    rnd = random.Random(seed)
    bw, bh, mortar = max(4, int(bw)), max(4, int(bh)), max(0, int(mortar))
    rows = (img.h + bh - 1) // bh
    cols = (img.w + bw - 1) // bw + 1
    colors = {(r, c): _vary(color, variation, rnd) for r in range(rows) for c in range(-1, cols + 1)}
    for y in range(img.h):
        row = y // bh
        yy = y % bh
        shift = int(bw * offset) if row % 2 else 0
        for x in range(img.w):
            xs = (x + shift) % img.w if img.w % bw == 0 else x + shift
            col = xs // bw
            xx = xs % bw
            if yy < mortar or xx < mortar:
                img.set(x, y, mortar_color)
            else:
                c = colors.get((row, col % max(1, img.w // bw) if img.w % bw == 0 else col), color)
                if bevel:
                    if yy == mortar or xx == mortar:
                        c = tuple(min(255, v + 22) for v in c[:3]) + (255,)
                    elif yy == bh - 1 or xx == bw - 1:
                        c = tuple(max(0, v - 25) for v in c[:3]) + (255,)
                img.set(x, y, c)


def tiles(img, size, grout, color, grout_color, variation=10, seed=5):
    bricks(img, size, size, grout, color, grout_color, variation, seed, offset=0.0)


def planks(img, width, color, variation=20, seam_color=None, vertical=True, seed=7, grain=True):
    import random
    rnd = random.Random(seed)
    width = max(4, int(width))
    seam = seam_color or tuple(max(0, v - 50) for v in color[:3]) + (255,)
    n = (img.w if vertical else img.h) // width + 2
    cols = [_vary(color, variation, rnd) for _ in range(n)]
    ends = [rnd.randint(0, (img.h if vertical else img.w) - 1) for _ in range(n)]
    for y in range(img.h):
        for x in range(img.w):
            a, b = (x, y) if vertical else (y, x)
            k = a // width
            if a % width == 0 or b == ends[k]:
                img.set(x, y, seam)
                continue
            c = cols[k]
            if grain:
                g = math.sin((b * 0.35) + fbm(a / 64.0, b / 64.0, 4, 2, seed + k) * 9.0) * 10
                c = tuple(max(0, min(255, int(v + g))) for v in c[:3]) + (255,)
            img.set(x, y, c)


def metal(img, color, streaks=18, direction="h", seed=9):
    import random
    rnd = random.Random(seed)
    if direction == "h":
        lines = [rnd.uniform(-streaks, streaks) for _ in range(img.h)]
        for y in range(img.h):
            for x in range(img.w):
                d = lines[y] + rnd.uniform(-4, 4)
                img.set(x, y, tuple(max(0, min(255, int(color[k] + d))) for k in range(3)) + (255,))
    else:
        lines = [rnd.uniform(-streaks, streaks) for _ in range(img.w)]
        for y in range(img.h):
            for x in range(img.w):
                d = lines[x] + rnd.uniform(-4, 4)
                img.set(x, y, tuple(max(0, min(255, int(color[k] + d))) for k in range(3)) + (255,))


def rivets(img, spacing, radius, color, margin=None):
    spacing = max(4, int(spacing))
    margin = spacing // 2 if margin is None else int(margin)
    hi = tuple(min(255, v + 50) for v in color[:3]) + (255,)
    lo = tuple(max(0, v - 50) for v in color[:3]) + (255,)
    for y in range(margin, img.h, spacing):
        for x in range(margin, img.w, spacing):
            circle(img, x + 0.5, y + 0.5, radius, lo)
            circle(img, x, y, radius * 0.8, color)
            circle(img, x - radius * 0.3, y - radius * 0.3, max(0.8, radius * 0.3), hi)


def scratches(img, count, color, length=12, seed=11):
    import random
    rnd = random.Random(seed)
    for _ in range(int(count)):
        x0, y0 = rnd.uniform(0, img.w), rnd.uniform(0, img.h)
        a = rnd.uniform(0, math.pi * 2)
        l = rnd.uniform(length * 0.4, length)
        col = tuple(color[:3]) + (rnd.randint(60, 160),)
        line(img, x0, y0, x0 + math.cos(a) * l, y0 + math.sin(a) * l, col, 1)


def grime(img, color, amount=0.5, scale=4, seed=13):
    for y in range(img.h):
        for x in range(img.w):
            t = fbm(x / img.w, y / img.h, scale, 4, seed)
            t = max(0.0, (t - (1.0 - amount)) / max(0.01, amount))
            if t > 0:
                img.blend(x, y, color, min(1.0, t))


def bevel(img, width=2, light=40, dark=40):
    width = int(width)
    for y in range(img.h):
        for x in range(img.w):
            d = None
            if x < width or y < width:
                d = light
            elif x >= img.w - width or y >= img.h - width:
                d = -dark
            if d is not None:
                c = img.get(x, y)
                img.set(x, y, (max(0, min(255, c[0] + d)), max(0, min(255, c[1] + d)), max(0, min(255, c[2] + d)), c[3]))


def text(img, x, y, s, color, scale=1, spacing=1):
    cx = int(x)
    scale = max(1, int(scale))
    for ch in s.upper():
        glyph = FONT.get(ch, FONT.get("?"))
        if ch == "\n":
            y += (7 + spacing + 1) * scale
            cx = int(x)
            continue
        for row in range(7):
            bits = glyph[row]
            for col in range(5):
                if bits & (1 << (4 - col)):
                    rect(img, cx + col * scale, int(y) + row * scale, scale, scale, color)
        cx += (5 + spacing) * scale


def text_width(s, scale=1, spacing=1):
    return len(s) * (5 + spacing) * scale - spacing * scale


def blur(img, radius=1):
    r = max(1, int(radius))
    w, h = img.w, img.h
    src = img.copy()
    for y in range(h):
        for x in range(w):
            acc = [0, 0, 0, 0]
            n = 0
            for dy in range(-r, r + 1):
                for dx in range(-r, r + 1):
                    c = src.get(x + dx, y + dy)
                    acc[0] += c[0]
                    acc[1] += c[1]
                    acc[2] += c[2]
                    acc[3] += c[3]
                    n += 1
            img.set(x, y, tuple(v // n for v in acc))


def adjust(img, fn):
    p = img.px
    for i in range(0, len(p), 4):
        r, g, b = fn(p[i], p[i + 1], p[i + 2])
        p[i] = max(0, min(255, int(r)))
        p[i + 1] = max(0, min(255, int(g)))
        p[i + 2] = max(0, min(255, int(b)))


def tint(img, color, amount=0.5):
    adjust(img, lambda r, g, b: (r + (color[0] - r) * amount, g + (color[1] - g) * amount, b + (color[2] - b) * amount))


def multiply(img, color):
    adjust(img, lambda r, g, b: (r * color[0] / 255.0, g * color[1] / 255.0, b * color[2] / 255.0))


def brightness(img, f):
    adjust(img, lambda r, g, b: (r * f, g * f, b * f))


def contrast(img, f):
    adjust(img, lambda r, g, b: ((r - 128) * f + 128, (g - 128) * f + 128, (b - 128) * f + 128))


def grayscale(img):
    adjust(img, lambda r, g, b: (lambda l: (l, l, l))(0.3 * r + 0.59 * g + 0.11 * b))


def invert(img):
    adjust(img, lambda r, g, b: (255 - r, 255 - g, 255 - b))


def flip(img, horizontal=True):
    src = img.copy()
    for y in range(img.h):
        for x in range(img.w):
            img.set(x, y, src.get(img.w - 1 - x, y) if horizontal else src.get(x, img.h - 1 - y))


def mirror(img, horizontal=True):
    """Make the image symmetric by mirroring its left (or top) half."""
    for y in range(img.h):
        for x in range(img.w):
            if horizontal and x >= img.w // 2:
                img.set(x, y, img.get(img.w - 1 - x, y))
            elif not horizontal and y >= img.h // 2:
                img.set(x, y, img.get(x, img.h - 1 - y))


def paste(img, src, x=0, y=0, w=None, h=None, alpha=1.0):
    if w is not None or h is not None:
        src = src.resized(int(w or src.w), int(h or src.h))
    for yy in range(src.h):
        for xx in range(src.w):
            img.blend(int(x) + xx, int(y) + yy, src.get(xx, yy), alpha)


def camo(img, colors, scale=3, seed=21):
    n = len(colors)
    for y in range(img.h):
        for x in range(img.w):
            t = fbm(x / img.w, y / img.h, scale, 3, seed)
            k = min(n - 1, int(t * n * 1.15 - 0.07 * n)) if n > 1 else 0
            img.set(x, y, colors[max(0, k)])
