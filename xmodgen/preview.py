"""Tiny software renderer -> PNG previews of models and maps (no GPU needed)."""

import math
from array import array

from .img.image import Image
from .mathx import v_norm, v_cross, v_sub, v_dot

VIEWS = {
    "iso": (35.0, -135.0),     # pitch, yaw (degrees): camera looks from front-right-above
    "front": (0.0, 180.0),     # looking at the model's front (+X side)
    "side": (0.0, -90.0),      # looking from the right (-Y side)
    "back": (0.0, 0.0),
    "top": (90.0, 90.0),
}


SKY_COLOR = (110, 160, 220)


class Tri:
    __slots__ = ("p", "n", "uv", "tex", "color", "lit")

    def __init__(self, p, n=None, uv=None, tex=None, color=(180, 180, 180), lit=False):
        self.lit = lit
        self.p = p
        self.n = n
        self.uv = uv
        self.tex = tex
        self.color = color


def _camera(pitch, yaw):
    p, y = math.radians(pitch), math.radians(yaw)
    # forward vector the camera looks along
    fwd = [math.cos(p) * math.cos(y), math.cos(p) * math.sin(y), -math.sin(p)]
    up0 = [0.0, 0.0, 1.0] if abs(fwd[2]) < 0.99 else [math.cos(y), math.sin(y), 0.0]
    right = v_norm(v_cross(fwd, up0))
    up = v_norm(v_cross(right, fwd))
    return fwd, right, up


def render(tris, width=480, height=480, view="iso", background=(38, 40, 46), light=(0.4, -0.5, 0.75), wire=False):
    pitch, yaw = VIEWS.get(view, VIEWS["iso"]) if isinstance(view, str) else view
    fwd, right, up = _camera(pitch, yaw)
    img = Image(width, height, background + (255,))
    if not tris:
        return img
    # project
    xs, ys = [], []
    proj = []
    for t in tris:
        q = []
        for p in t.p:
            sx = v_dot(p, right)
            sy = v_dot(p, up)
            sz = v_dot(p, fwd)
            q.append((sx, sy, sz))
            xs.append(sx)
            ys.append(sy)
        proj.append(q)
    minx, maxx, miny, maxy = min(xs), max(xs), min(ys), max(ys)
    span = max(maxx - minx, maxy - miny, 1e-3)
    scale = min(width, height) * 0.9 / span
    cx = (minx + maxx) / 2.0
    cy = (miny + maxy) / 2.0
    zbuf = array("f", [1e30]) * (width * height)
    px = img.px
    L = v_norm(list(light))
    for t, q in zip(tris, proj):
        pts = [((a[0] - cx) * scale + width / 2.0, height / 2.0 - (a[1] - cy) * scale, a[2]) for a in q]
        (x0, y0, z0), (x1, y1, z1), (x2, y2, z2) = pts
        area = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
        if abs(area) < 1e-9:
            continue
        # back-face culling: counter-clockwise (outward) triangles appear clockwise in screen space (y down)
        if area > 0:
            continue
        n = t.n or v_norm(v_cross(v_sub(t.p[1], t.p[0]), v_sub(t.p[2], t.p[0])))
        shade = 1.0 if t.lit else 0.35 + 0.65 * max(0.0, v_dot(n, L))
        bx0 = max(0, int(min(x0, x1, x2)))
        bx1 = min(width - 1, int(max(x0, x1, x2)) + 1)
        by0 = max(0, int(min(y0, y1, y2)))
        by1 = min(height - 1, int(max(y0, y1, y2)) + 1)
        inv = 1.0 / area
        tex = t.tex
        uv = t.uv
        base = t.color
        for y in range(by0, by1 + 1):
            fy = y + 0.5
            for x in range(bx0, bx1 + 1):
                fx = x + 0.5
                w0 = ((x1 - fx) * (y2 - fy) - (x2 - fx) * (y1 - fy)) * inv
                w1 = ((x2 - fx) * (y0 - fy) - (x0 - fx) * (y2 - fy)) * inv
                w2 = 1.0 - w0 - w1
                if w0 < -1e-6 or w1 < -1e-6 or w2 < -1e-6:
                    continue
                z = w0 * z0 + w1 * z1 + w2 * z2
                zi = y * width + x
                if z >= zbuf[zi]:
                    continue
                if tex is not None and uv is not None:
                    u = w0 * uv[0][0] + w1 * uv[1][0] + w2 * uv[2][0]
                    v = w0 * uv[0][1] + w1 * uv[1][1] + w2 * uv[2][1]
                    c = tex.get(int(u * tex.w) % tex.w, int(v * tex.h) % tex.h)
                    if c[3] < 128:
                        continue
                    r, g, b = c[0], c[1], c[2]
                else:
                    r, g, b = base
                zbuf[zi] = z
                o = zi * 4
                px[o] = min(255, int(r * shade))
                px[o + 1] = min(255, int(g * shade))
                px[o + 2] = min(255, int(b * shade))
        if wire:
            for (ax, ay, _), (bx, by, _) in ((pts[0], pts[1]), (pts[1], pts[2]), (pts[2], pts[0])):
                steps = int(max(abs(bx - ax), abs(by - ay))) + 1
                for i in range(steps + 1):
                    xx = int(ax + (bx - ax) * i / steps)
                    yy = int(ay + (by - ay) * i / steps)
                    if 0 <= xx < width and 0 <= yy < height:
                        img.set(xx, yy, (20, 20, 20, 255))
    return img


def compose(images, cols=2, labels=None, pad=4, background=(20, 20, 24)):
    from .img import texgen as T
    w = images[0].w
    h = images[0].h
    rows = (len(images) + cols - 1) // cols
    out = Image(cols * w + (cols + 1) * pad, rows * h + (rows + 1) * pad, background + (255,))
    for i, im in enumerate(images):
        x = pad + (i % cols) * (w + pad)
        y = pad + (i // cols) * (h + pad)
        T.paste(out, im, x, y)
        if labels:
            T.text(out, x + 6, y + 6, labels[i], (230, 230, 230, 255), 2)
    return out


def _name_color(name):
    if name.startswith("!"):
        return (40, 110, 150)
    if name.upper() in ("AAATRIGGER",):
        return (200, 120, 40)
    h = 0
    for ch in name.upper():
        h = (h * 131 + ord(ch)) & 0xFFFFFF
    return (90 + (h & 0x7F), 90 + ((h >> 8) & 0x7F), 90 + ((h >> 16) & 0x7F))


def model_tris(sm, body=0, seq=0, frame=0, skin=0):
    """Triangles from a parsed StudioModel."""
    images = {}
    out = []
    for (p0, p1, p2, n0, n1, n2, uv0, uv1, uv2, ti) in sm.triangles(body, seq, frame, skin):
        if ti not in images:
            try:
                images[ti] = sm.texture_image(ti)
            except Exception:
                images[ti] = None
        n = v_norm([n0[k] + n1[k] + n2[k] for k in range(3)])
        out.append(Tri([p0, p1, p2], n, [uv0, uv1, uv2], images[ti]))
    return out


def render_first_person(tris, width=640, height=480, fov=90.0, light=(0.4, -0.5, 0.75)):
    """What a view model (v_) looks like in game: camera at the eye (model origin), looking +X,
    horizontal field of view `fov` (CS default 90 on a 4:3 screen)."""
    img = Image(width, height, (0, 0, 0, 255))
    hor = int(height * 0.55)
    for y in range(height):                       # simple sky / ground backdrop
        c = (120, 165, 220) if y < hor else (86, 120, 60)
        if y < hor:
            t = y / float(hor)
            c = (int(90 + 60 * t), int(135 + 50 * t), int(205 + 30 * t))
        for x in range(width):
            o = (y * width + x) * 4
            img.px[o], img.px[o + 1], img.px[o + 2] = c
    f = (width / 2.0) / math.tan(math.radians(fov) / 2.0)
    zbuf = array("f", [1e30]) * (width * height)
    px = img.px
    L = v_norm(list(light))
    for t in tris:
        pts = []
        ok = True
        for p in t.p:
            d = p[0]
            if d < 1.0:
                ok = False
                break
            pts.append((width / 2.0 - p[1] / d * f, height / 2.0 - p[2] / d * f, d))
        if not ok:
            continue
        (x0, y0, z0), (x1, y1, z1), (x2, y2, z2) = pts
        area = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
        if area >= 0 or abs(area) < 1e-9:
            continue
        n = t.n or v_norm(v_cross(v_sub(t.p[1], t.p[0]), v_sub(t.p[2], t.p[0])))
        shade = 1.0 if t.lit else 0.45 + 0.55 * max(0.0, v_dot(n, L))
        bx0, bx1 = max(0, int(min(x0, x1, x2))), min(width - 1, int(max(x0, x1, x2)) + 1)
        by0, by1 = max(0, int(min(y0, y1, y2))), min(height - 1, int(max(y0, y1, y2)) + 1)
        inv = 1.0 / area
        tex, uv = t.tex, t.uv
        for y in range(by0, by1 + 1):
            fy = y + 0.5
            for x in range(bx0, bx1 + 1):
                fx = x + 0.5
                w0 = ((x1 - fx) * (y2 - fy) - (x2 - fx) * (y1 - fy)) * inv
                w1 = ((x2 - fx) * (y0 - fy) - (x0 - fx) * (y2 - fy)) * inv
                w2 = 1.0 - w0 - w1
                if w0 < -1e-6 or w1 < -1e-6 or w2 < -1e-6:
                    continue
                z = w0 * z0 + w1 * z1 + w2 * z2
                zi = y * width + x
                if z >= zbuf[zi]:
                    continue
                if tex is not None and uv is not None:
                    # perspective-correct texture lookup
                    a0, a1, a2 = w0 / z0, w1 / z1, w2 / z2
                    s = a0 + a1 + a2
                    u = (a0 * uv[0][0] + a1 * uv[1][0] + a2 * uv[2][0]) / s
                    v = (a0 * uv[0][1] + a1 * uv[1][1] + a2 * uv[2][1]) / s
                    c = tex.get(int(u * tex.w) % tex.w, int(v * tex.h) % tex.h)
                    if c[3] < 128:
                        continue
                    r, g, b = c[0], c[1], c[2]
                else:
                    r, g, b = t.color
                zbuf[zi] = z
                o = zi * 4
                px[o] = min(255, int(r * shade))
                px[o + 1] = min(255, int(g * shade))
                px[o + 2] = min(255, int(b * shade))
    return img


def preview_model(sm, path, size=360, seq=0, frame=0, body=0, skin=0):
    tris = model_tris(sm, body, seq, frame, skin)
    views = ["iso", "front", "side", "top"]
    imgs = [render(tris, size, size, v) for v in views]
    compose(imgs, 2, [v.upper() for v in views]).save_png(path)
    base = str(getattr(sm, "name", "") or "").replace("\\", "/").split("/")[-1].lower()
    if base.startswith("v_"):
        # extra picture: the view model as seen in game (eye camera, fov 90, 4:3)
        w = size * 2
        fp = render_first_person(tris, w, w * 3 // 4)
        fp.save_png(path[:-4] + "_ingame.png" if path.lower().endswith(".png") else path + "_ingame.png")


def _poly_tris(pts):
    return [(pts[0], pts[i], pts[i + 1]) for i in range(1, len(pts) - 1)]


def _tex_color(name, img):
    """Average color of a texture; for {masked textures the transparent blue pixels are ignored."""
    if img is None:
        return _name_color(name)
    if not name.startswith("{"):
        return img.average_color()
    r = g = b = n = 0
    p = img.px
    for i in range(0, len(p), 4):
        if p[i + 3] < 128 or (p[i] < 40 and p[i + 1] < 40 and p[i + 2] > 200):
            continue
        r += p[i]; g += p[i + 1]; b += p[i + 2]; n += 1
    return (r // n, g // n, b // n) if n else _name_color(name)


def map_tris_from_brushes(md, tex_images=None):
    tex_images = tex_images or {}
    out = []
    skip = {"AAATRIGGER", "CLIP", "ORIGIN", "NULL", "SKIP", "HINT"}
    for ent in [md.world] + md.entities:
        for b in ent.brushes:
            for f in b.faces:
                if f.tex.upper() in skip or not f.winding:
                    continue
                img = tex_images.get(f.tex.upper())
                color = _tex_color(f.tex, img)
                if f.tex.upper().startswith("SKY"):
                    color = SKY_COLOR
                for a, bb, c in _poly_tris(f.winding):
                    out.append(Tri([a, bb, c], f.normal, None, None, color))
    return out


def map_tris_from_bsp(bsp, tex_images=None):
    tex_images = dict(tex_images or {})
    for t in bsp.textures:
        if t["embedded"] and t["name"].upper() not in tex_images:
            try:
                tex_images[t["name"].upper()] = t["tex"].to_image()
            except Exception:
                pass
    out = []
    for pts, tname, n, light in bsp.face_polygons(0, with_light=True):
        if tname.upper() in ("AAATRIGGER", "CLIP", "ORIGIN", "NULL", "SKIP", "HINT"):
            continue
        img = tex_images.get(tname.upper())
        color = _tex_color(tname, img)
        if light is not None:
            # show the compiled lightmap: GoldSrc treats 128 as 'normal' brightness
            color = tuple(min(255, int(color[k] * light[k] / 110.0)) for k in range(3))
        if tname.upper().startswith("SKY"):
            color = SKY_COLOR
        # BSP faces are wound clockwise from the front - reverse for our CCW convention
        rp = list(reversed(pts))
        for a, b, c in _poly_tris(rp):
            out.append(Tri([a, b, c], n, None, None, color, lit=light is not None))
    return out


def preview_map(tris, path, size=520):
    """Two views: an 'x-ray' iso view with roofs/ceilings/sky removed so you can see inside, and top-down."""
    if not tris:
        compose([render([], size, size)], 1).save_png(path)
        return
    top_z = max(p[2] for t in tris for p in t.p)
    def keep(t):
        if t.color == SKY_COLOR:
            return False
        if t.n and t.n[2] < -0.7:
            return False
        if t.n and t.n[2] > 0.7 and min(p[2] for p in t.p) >= top_z - 1:
            return False
        return True
    open_tris = [t for t in tris if keep(t)]
    imgs = [render(open_tris, size, size, (55.0, -135.0)), render(open_tris, size, size, "top")]
    compose(imgs, 2, ["ISO (ROOF HIDDEN)", "TOP (ROOF HIDDEN)"]).save_png(path)
