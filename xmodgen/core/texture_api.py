"""texture() blocks and painting operations (shared by models and maps)."""

from ..img.image import Image, ImageError
from ..img import texgen as T
from ..lang.nodes import truthy, callable_value
from .session import Ctx

API = {}


def api(name, doc):
    def deco(fn):
        API[name] = (fn, doc)
        return fn
    return deco


class TextureCtx(Ctx):
    kind = "texture"

    def __init__(self, name, image, owner, flags):
        super().__init__(image)
        self.name = name
        self.owner = owner      # 'model', 'map' or 'global'
        self.flags = flags      # list of flag names (models)

    def set_prop(self, session, name, value, node):
        if name in ("flags",):
            self.flags = value if isinstance(value, list) else [value]
            return
        if name in ("masked", "chrome", "fullbright", "additive", "flatshade", "nomips", "alpha"):
            if truthy(value) and name not in self.flags:
                self.flags.append(name)
            elif not truthy(value) and name in self.flags:
                self.flags.remove(name)
            return
        raise node.err("texture has no property '.%s' (try .masked, .chrome, .fullbright, .additive, .flags)" % name)

    def get_prop(self, session, name, node):
        if name == "width":
            return self.obj.w
        if name == "height":
            return self.obj.h
        if name == "name":
            return self.name
        if name == "flags":
            return list(self.flags)
        raise node.err("texture has no property '.%s'" % name)


def _session(c):
    return c.interp.domain


def _img(c):
    s = _session(c)
    ctx = s.find("texture")
    if ctx is None:
        raise c.error("must be used inside a texture(\"NAME\", w, h) { ... } block")
    return ctx.obj


def _col(c, i, name, default=Ellipsis):
    v = c.arg(i, name, default)
    if v is None:
        return None
    try:
        return T.parse_color(v, name)
    except ImageError as e:
        raise c.error(str(e))


def _num(c, i, name, default=Ellipsis):
    return c.arg(i, name, default, kind="num") if default is Ellipsis or (name in c.kwargs or (i is not None and i < len(c.args))) else default


@api("texture", 'texture("NAME", w, h, file: "img.png", flags: [...]) { paint ops } - declare a texture')
def texture(c):
    s = _session(c)
    name = c.arg(0, "name", kind="str")
    path = c.opt("file")
    w = c.arg(1, "w", None)
    h = c.arg(2, "h", None)
    try:
        if path:
            img = Image.load(s.resolve_path(path))
            if w is not None or h is not None:
                img = img.resized(int(w or img.w), int(h or img.h))
        else:
            if w is None:
                w = 64
            if h is None:
                h = w
            img = Image(int(w), int(h), T.parse_color(c.opt("color", [128, 128, 128])))
    except (ImageError, OSError) as e:
        raise c.error(str(e))
    flags = c.opt("flags", [])
    if isinstance(flags, str):
        flags = [flags]
    for f in ("masked", "chrome", "fullbright", "additive", "flatshade", "nomips"):
        if truthy(c.opt(f, False)):
            flags.append(f)
    dom = s.domain()
    owner = "model" if dom == "model" else ("map" if dom == "map" else "global")
    ctx = TextureCtx(name, img, owner, list(flags))
    s.run_in(ctx, c)
    if owner == "model":
        s.find("model").obj_add_texture(name, ctx.obj, ctx.flags, c)
    elif owner == "map":
        s.find("map").obj_add_texture(name, ctx.obj, c)
    else:
        s.global_textures[name] = (ctx.obj, ctx.flags)
    return name


@api("fill", "fill(color) - fill the whole texture")
def fill(c):
    T.fill(_img(c), _col(c, 0, "color"))


@api("noise", "noise(amount=20, seed: 1, color: false) - random per-pixel noise")
def noise(c):
    T.noise(_img(c), c.arg(0, "amount", 20, kind="num"), int(c.opt("seed", 1)), not truthy(c.opt("color", False)))


@api("clouds", "clouds(c1, c2, scale: 4, octaves: 4, seed: 1, mix: 1, contrast: 1) - tileable fractal noise")
def clouds(c):
    T.clouds(_img(c), _col(c, 0, "c1"), _col(c, 1, "c2"), c.opt("scale", 4, "num"), int(c.opt("octaves", 4)),
             int(c.opt("seed", 1)), c.opt("mix", 1.0, "num"), c.opt("contrast", 1.0, "num"))


@api("gradient", 'gradient(c1, c2, dir: "v"|"h"|"diag"|"radial")')
def gradient(c):
    T.gradient(_img(c), _col(c, 0, "c1"), _col(c, 1, "c2"), c.arg(2, "dir", "v"))


@api("rect", "rect(x, y, w, h, color, filled: true, width: 1)")
def rect(c):
    T.rect(_img(c), c.arg(0, "x", kind="num"), c.arg(1, "y", kind="num"), c.arg(2, "w", kind="num"),
           c.arg(3, "h", kind="num"), _col(c, 4, "color"), truthy(c.opt("filled", True)), c.opt("width", 1, "num"))


@api("border", "border(width, color) - frame around the edges")
def border(c):
    img = _img(c)
    T.rect(img, 0, 0, img.w, img.h, _col(c, 1, "color"), False, c.arg(0, "width", kind="num"))


@api("circle", "circle(cx, cy, r, color, filled: true, width: 1)")
def circle(c):
    T.circle(_img(c), c.arg(0, "cx", kind="num"), c.arg(1, "cy", kind="num"), c.arg(2, "r", kind="num"),
             _col(c, 3, "color"), truthy(c.opt("filled", True)), c.opt("width", 1, "num"))


@api("line", "line(x0, y0, x1, y1, color, width: 1)")
def line(c):
    T.line(_img(c), c.arg(0, "x0", kind="num"), c.arg(1, "y0", kind="num"), c.arg(2, "x1", kind="num"),
           c.arg(3, "y1", kind="num"), _col(c, 4, "color"), c.opt("width", 1, "num"))


@api("checker", "checker(size, c1, c2)")
def checker(c):
    T.checker(_img(c), c.arg(0, "size", kind="num"), _col(c, 1, "c1"), _col(c, 2, "c2"))


@api("stripes", 'stripes(width, c1, c2, dir: "v"|"h"|"diag")')
def stripes(c):
    T.stripes(_img(c), c.arg(0, "width", kind="num"), _col(c, 1, "c1"), _col(c, 2, "c2"), c.opt("dir", "v"))


@api("grid", "grid(spacing, color, width: 1, offset: 0)")
def grid(c):
    T.grid(_img(c), c.arg(0, "spacing", kind="num"), _col(c, 1, "color"), int(c.opt("width", 1)), int(c.opt("offset", 0)))


@api("bricks", "bricks(w: 32, h: 16, mortar: 2, color: \"brick\", mortar_color: \"mortar\", variation: 18, seed: 3, bevel: true)")
def bricks(c):
    T.bricks(_img(c), c.arg(0, "w", 32, kind="num"), c.arg(1, "h", 16, kind="num"), c.opt("mortar", 2, "num"),
             T.parse_color(c.opt("color", "brick")), T.parse_color(c.opt("mortar_color", "mortar")),
             c.opt("variation", 18, "num"), int(c.opt("seed", 3)), c.opt("offset", 0.5, "num"), truthy(c.opt("bevel", True)))


@api("tiles", "tiles(size: 32, grout: 2, color: \"lightgray\", grout_color: \"darkgray\", variation: 10)")
def tiles(c):
    T.tiles(_img(c), c.arg(0, "size", 32, kind="num"), c.opt("grout", 2, "num"), T.parse_color(c.opt("color", "lightgray")),
            T.parse_color(c.opt("grout_color", "darkgray")), c.opt("variation", 10, "num"), int(c.opt("seed", 5)))


@api("planks", "planks(width: 16, color: \"wood\", variation: 20, vertical: true, seed: 7)")
def planks(c):
    sc = c.opt("seam_color")
    T.planks(_img(c), c.arg(0, "width", 16, kind="num"), T.parse_color(c.opt("color", "wood")), c.opt("variation", 20, "num"),
             T.parse_color(sc) if sc is not None else None, truthy(c.opt("vertical", True)), int(c.opt("seed", 7)),
             truthy(c.opt("grain", True)))


@api("metal", 'metal(color: "steel", streaks: 18, dir: "h", seed: 9) - brushed metal')
def metal(c):
    T.metal(_img(c), T.parse_color(c.arg(0, "color", "steel")), c.opt("streaks", 18, "num"), c.opt("dir", "h"), int(c.opt("seed", 9)))


@api("rivets", "rivets(spacing, radius, color, margin: spacing/2)")
def rivets(c):
    T.rivets(_img(c), c.arg(0, "spacing", kind="num"), c.arg(1, "radius", kind="num"), _col(c, 2, "color"), c.opt("margin"))


@api("scratches", "scratches(count, color, length: 12, seed: 11)")
def scratches(c):
    T.scratches(_img(c), c.arg(0, "count", kind="num"), _col(c, 1, "color"), c.opt("length", 12, "num"), int(c.opt("seed", 11)))


@api("grime", "grime(color, amount: 0.5, scale: 4, seed: 13) - dirt / rust patches")
def grime(c):
    T.grime(_img(c), _col(c, 0, "color"), c.opt("amount", 0.5, "num"), c.opt("scale", 4, "num"), int(c.opt("seed", 13)))


@api("bevel", "bevel(width: 2, light: 40, dark: 40) - raised edge look")
def bevel(c):
    T.bevel(_img(c), c.arg(0, "width", 2, kind="num"), c.opt("light", 40, "num"), c.opt("dark", 40, "num"))


@api("text", 'text(x, y, "TEXT", color, scale: 1) - 5x7 pixel font')
def text(c):
    T.text(_img(c), c.arg(0, "x", kind="num"), c.arg(1, "y", kind="num"), str(c.arg(2, "text")), _col(c, 3, "color"),
           c.opt("scale", 1, "num"), int(c.opt("spacing", 1)))


@api("text_width", 'text_width("TEXT", scale: 1) - width in pixels of text()')
def text_width(c):
    return T.text_width(str(c.arg(0, "text")), int(c.opt("scale", 1)), int(c.opt("spacing", 1)))


@api("blur", "blur(radius: 1)")
def blur(c):
    T.blur(_img(c), c.arg(0, "radius", 1, kind="num"))


@api("tint", "tint(color, amount: 0.5)")
def tint(c):
    T.tint(_img(c), _col(c, 0, "color"), c.arg(1, "amount", 0.5, kind="num"))


@api("multiply", "multiply(color)")
def multiply(c):
    T.multiply(_img(c), _col(c, 0, "color"))


@api("brightness", "brightness(factor) - 1 = unchanged")
def brightness(c):
    T.brightness(_img(c), c.arg(0, "factor", kind="num"))


@api("contrast", "contrast(factor) - 1 = unchanged")
def contrast(c):
    T.contrast(_img(c), c.arg(0, "factor", kind="num"))


@api("grayscale", "grayscale()")
def grayscale(c):
    T.grayscale(_img(c))


@api("invert", "invert()")
def invert(c):
    T.invert(_img(c))


@api("flip_texture", "flip_texture(horizontal: true)")
def flip_texture(c):
    T.flip(_img(c), truthy(c.arg(0, "horizontal", True)))


@api("symmetry", "symmetry(horizontal: true) - mirror left half onto right half")
def symmetry(c):
    T.mirror(_img(c), truthy(c.arg(0, "horizontal", True)))


@api("paste", 'paste("file.png" or "TEXTURE_NAME", x: 0, y: 0, w:, h:, alpha: 1) - draw an image')
def paste(c):
    s = _session(c)
    src = c.arg(0, "image", kind="str")
    img = None
    if src in s.global_textures:
        img = s.global_textures[src][0]
    else:
        m = s.find("model")
        if m is not None and src in m.obj.textures:
            img = m.obj.textures[src].image
    if img is None:
        try:
            img = Image.load(s.resolve_path(src))
        except (ImageError, OSError) as e:
            raise c.error(str(e))
    T.paste(_img(c), img, c.opt("x", 0, "num"), c.opt("y", 0, "num"), c.opt("w"), c.opt("h"), c.opt("alpha", 1.0, "num"))


@api("camo", "camo([colors...], scale: 3, seed: 21) - camouflage pattern")
def camo(c):
    cols = [T.parse_color(x) for x in c.arg(0, "colors", kind="list")]
    if not cols:
        raise c.error("needs at least one color")
    T.camo(_img(c), cols, c.opt("scale", 3, "num"), int(c.opt("seed", 21)))


@api("pixel", "pixel(x, y, color) - set one pixel")
def pixel(c):
    img = _img(c)
    img.set(int(c.arg(0, "x", kind="num")), int(c.arg(1, "y", kind="num")), _col(c, 2, "color"))


@api("getpixel", "getpixel(x, y) -> [r, g, b, a]")
def getpixel(c):
    return list(_img(c).get(int(c.arg(0, "x", kind="num")), int(c.arg(1, "y", kind="num"))))


@api("shader", "shader(fn(x, y, color) -> color) - run a function for every pixel (slow on big textures)")
def shader(c):
    img = _img(c)
    fn = c.arg(0, "fn")
    if not callable_value(fn):
        raise c.error("expects a function fn(x, y, color)")
    for y in range(img.h):
        for x in range(img.w):
            r = c.interp.call_value(fn, [x, y, list(img.get(x, y))], c.node)
            if r is not None:
                try:
                    img.set(x, y, T.parse_color(r))
                except ImageError as e:
                    raise c.error(str(e))


@api("noise2d", "noise2d(x, y, scale: 4, octaves: 4, seed: 1) -> 0..1 tileable fractal noise for texture coords (x,y in 0..1)")
def noise2d(c):
    return T.fbm(c.arg(0, "x", kind="num"), c.arg(1, "y", kind="num"), c.opt("scale", 4, "num"), int(c.opt("octaves", 4)), int(c.opt("seed", 1)))


@api("rgb", "rgb(r, g, b, a=255) -> color list")
def rgb(c):
    vals = [c.arg(i, n, kind="num") for i, n in enumerate(("r", "g", "b"))]
    a = c.arg(3, "a", 255, kind="num")
    return [int(max(0, min(255, v))) for v in vals] + ([int(a)] if a != 255 else [])


@api("hex", 'hex("#rrggbb") -> color list')
def hexcol(c):
    try:
        return list(T.parse_color(c.arg(0, "hex", kind="str")))
    except ImageError as e:
        raise c.error(str(e))


@api("mix", "mix(c1, c2, t) -> color between c1 and c2")
def mix(c):
    a = _col(c, 0, "c1")
    b = _col(c, 1, "c2")
    t = c.arg(2, "t", kind="num")
    return [int(a[k] + (b[k] - a[k]) * t) for k in range(4)]
