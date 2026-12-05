"""sprite(), frame(), effect frames, sky(), env_sprite() and model fx()."""

import os

from ..lang.nodes import truthy, to_vec
from ..img.image import Image, ImageError
from ..img import texgen as T
from ..img import sprite as SP
from .session import Ctx
from .texture_api import TextureCtx

API = {}


def api(name, doc):
    def deco(fn):
        API[name] = (fn, doc)
        return fn
    return deco


def _s(c):
    return c.interp.domain


class SpriteDef:
    def __init__(self, name, w, h):
        self.name = name
        self.w = w
        self.h = h
        self.frames = []
        self.kind = "parallel"
        self.fmt = "additive"
        self.color = None
        self.source = None


class SpriteCtx(Ctx):
    kind = "sprite"

    def set_prop(self, s, name, value, node):
        if name == "type":
            self.obj.kind = str(value)
        elif name == "format":
            self.obj.fmt = str(value)
        else:
            raise node.err("sprite has no property '.%s' (type, format)" % name)


class SkyDef:
    def __init__(self, name, size, spec):
        self.name = name
        self.size = size
        self.spec = spec


def _color(c, key, default):
    v = c.opt(key, None)
    if v is None:
        return default
    try:
        return T.parse_color(v, key)[:3]
    except ImageError as e:
        raise c.error(str(e))


def _sprite_name(name):
    n = name.replace("\\", "/")
    if n.lower().endswith(".spr"):
        n = n[:-4]
    if not n.startswith("sprites/"):
        n = "sprites/" + n
    return n


@api("sprite", 'sprite("name", w, h, type: "parallel", format: "additive", effect: "glow"|"flare"|"muzzle"|"smoke"|"ring"|"spark", '
               'frames: 1, color: [..], file: "img.png", files: [...], sheet: "strip.png", cols: N, rows: 1) { frame() { paint ops } ... } - .spr sprite')
def sprite_fn(c):
    s = _s(c)
    if s.find("model", "map", "texture", "sprite") is not None:
        raise c.error("sprite() must be declared at the top level of the script")
    name = _sprite_name(c.arg(0, "name", kind="str"))
    w = int(c.arg(1, "w", c.opt("size", 64)))
    h = int(c.arg(2, "h", w))
    if w > 512 or h > 512 or w < 1 or h < 1:
        raise c.error("sprite size must be 1..512 (got %dx%d)" % (w, h))
    sp = SpriteDef(name, w, h)
    sp.source = (c.node.file, c.node.line)
    sp.kind = str(c.opt("type", "parallel"))
    if sp.kind not in SP.TYPES:
        raise c.error("type must be one of: %s" % ", ".join(SP.TYPES))
    eff = c.opt("effect")
    sp.fmt = str(c.opt("format", "additive" if eff not in ("smoke",) else "indexalpha"))
    if sp.fmt not in SP.FORMATS:
        raise c.error("format must be one of: %s" % ", ".join(SP.FORMATS))
    nfr = int(c.opt("frames", 1))
    col = _color(c, "color", None)
    seed = int(c.opt("seed", 1))
    try:
        if eff is not None:
            if eff not in SP.EFFECTS:
                raise c.error("unknown effect '%s' (%s)" % (eff, ", ".join(SP.EFFECTS)))
            fn = SP.EFFECTS[eff]
            size = min(w, h)
            for i in range(nfr):
                t = i / float(max(1, nfr - 1)) if nfr > 1 else (0.5 if eff == "ring" else 0.0)
                if eff == "glow":
                    pulse = 1.0 - 0.25 * abs(((i / float(max(1, nfr))) * 2) - 1) if nfr > 1 else 1.0
                    img = fn(size, col or (255, 190, 90), 0.2 * pulse, 2.2 / pulse)
                elif eff == "ring":
                    img = fn(size, col or (120, 200, 255), float(c.opt("width", 0.12)), t)
                elif eff == "flare":
                    img = fn(size, col or (255, 230, 180), int(c.opt("rays", 6)), t * 0.6, seed)
                elif eff == "muzzle":
                    img = fn(size, col or (255, 200, 120), t, seed + i)
                elif eff == "smoke":
                    img = fn(size, col or (150, 150, 150), t, seed + i)
                else:
                    img = fn(size, col or (255, 220, 140), t, seed + i)
                sp.frames.append(img)
        files = c.opt("files")
        if c.opt("file"):
            files = [c.opt("file")]
        if files:
            for f in files:
                img = Image.load(s.resolve_path(str(f)))
                if (img.w, img.h) != (w, h) and (c.arg(1, "w", None) is not None):
                    img = img.resized(w, h)
                sp.frames.append(img)
        if c.opt("sheet"):
            sheet = Image.load(s.resolve_path(str(c.opt("sheet"))))
            cols = int(c.opt("cols", 1))
            rows = int(c.opt("rows", 1))
            fw, fh = sheet.w // cols, sheet.h // rows
            for r in range(rows):
                for q in range(cols):
                    img = Image(fw, fh)
                    for y in range(fh):
                        for x in range(fw):
                            img.set(x, y, sheet.get(q * fw + x, r * fh + y))
                    if (fw, fh) != (w, h) and c.arg(1, "w", None) is not None:
                        img = img.resized(w, h)
                    sp.frames.append(img)
    except (ImageError, OSError) as e:
        raise c.error(str(e))
    sp.color = col
    s.run_in(SpriteCtx(sp), c)
    if not sp.frames:
        raise c.error("sprite '%s' has no frames - use effect:, file:, sheet: or frame { ... } blocks" % name)
    if not hasattr(s, "sprites"):
        s.sprites = []
    s.sprites.append(sp)
    return name + ".spr"


@api("frame", 'frame() { paint ops } - one sprite frame (inside sprite()), painted like a texture (transparent start)')
def frame_fn(c):
    s = _s(c)
    sc = s.find("sprite")
    if sc is None:
        raise c.error("frame() must be inside sprite()")
    sp = sc.obj
    img = Image(sp.w, sp.h, (0, 0, 0, 0))
    if c.opt("file"):
        try:
            img = Image.load(s.resolve_path(str(c.opt("file")))).resized(sp.w, sp.h)
        except (ImageError, OSError) as e:
            raise c.error(str(e))
    ctx = TextureCtx("frame%d" % len(sp.frames), img, "sprite", [])
    s.run_in(ctx, c)
    sp.frames.append(ctx.obj)
    return len(sp.frames) - 1


@api("sky", 'sky("name", size: 256, top:, horizon:, ground:, sun: [yaw, pitch], sun_color:, sun_size: 3, glow: 0.6, clouds: 0..1, '
            'cloud_color:, stars: 0..1, moon: [yaw, pitch], mountains: 0..1, mountain_color:, haze: 0.35, seed:, panorama: "equirect.png") - 6-sided skybox')
def sky_fn(c):
    from ..img.sky import SkySpec
    s = _s(c)
    name = c.arg(0, "name", kind="str")
    if len(name) > 24 or not name.replace("_", "").replace("-", "").isalnum():
        raise c.error("sky name must be letters/digits/_ and at most 24 characters")
    size = int(c.opt("size", 256))
    if size not in (64, 128, 256, 512):
        raise c.error("sky size must be 64, 128, 256 or 512 (GoldSrc max 512 per face)")
    o = {}
    for k, d in (("top", (40, 80, 160)), ("horizon", (170, 200, 230)), ("ground", (70, 70, 75)), ("sun_color", (255, 240, 200)),
                 ("cloud_color", (250, 250, 255)), ("moon_color", (235, 235, 220)), ("mountain_color", (60, 70, 85))):
        o[k] = _color(c, k, d)
    if c.opt("cloud_shadow") is not None:
        o["cloud_shadow"] = _color(c, "cloud_shadow", None)
    for k in ("sun_size", "glow", "clouds", "cloud_scale", "stars", "moon_size", "mountains", "mountain_layers", "haze", "seed"):
        if c.opt(k) is not None:
            o[k] = c.opt(k)
    for k in ("sun", "moon"):
        if c.opt(k) is not None:
            o[k] = to_vec(c.opt(k), 2, c, k)
    if c.opt("panorama"):
        try:
            o["panorama"] = Image.load(s.resolve_path(str(c.opt("panorama"))))
        except (ImageError, OSError) as e:
            raise c.error(str(e))
    if not hasattr(s, "skies"):
        s.skies = []
    s.skies.append(SkyDef(name, size, SkySpec(**o)))
    md = s.find("map")
    if md is not None:
        md.obj.world.kv["skyname"] = name
    return name


@api("env_sprite", 'env_sprite(origin, "sprites/x.spr", scale: 1, mode: "additive"|"glow"|"alpha"|"solid", color: [..], alpha: 255, framerate: 10) - glowing sprite in a map')
def env_sprite_fn(c):
    from .map_api import _point
    modes = {"normal": 0, "color": 1, "texture": 2, "glow": 3, "alpha": 4, "solid": 4, "additive": 5}
    mode = str(c.opt("mode", "additive"))
    if mode not in modes:
        raise c.error("mode must be one of: %s" % ", ".join(modes))
    model = str(c.arg(1, "sprite", kind="str"))
    if not model.lower().endswith(".spr"):
        model += ".spr"
    if not model.startswith("sprites/"):
        model = "sprites/" + model
    col = to_vec(c.opt("color", [255, 255, 255]), 3, c, "color")
    extra = {"model": model, "scale": c.opt("scale", 1), "rendermode": modes[mode], "renderamt": c.opt("alpha", 255),
             "rendercolor": "%d %d %d" % tuple(int(x) for x in col), "framerate": c.opt("framerate", 10), "spawnflags": 1}
    e = _point(c, "env_sprite", 0, extra, skip=("scale", "mode", "color", "alpha", "framerate", "sprite"))
    return e and model


@api("fx", 'fx("sprites/x.spr", attachment: 0, on: "attack"|"draw"|"loop"|"manual", scale: 0.4, brightness: 220) - sprite effect at a model attachment, played by the generated xmod plugin')
def fx_fn(c):
    from .model_api import _model
    mdl = _model(c).obj
    spr = str(c.arg(0, "sprite", kind="str"))
    if not spr.lower().endswith(".spr"):
        spr += ".spr"
    if not spr.startswith("sprites/"):
        spr = "sprites/" + spr
    att = int(c.opt("attachment", 0))
    if att >= len(mdl.attachments):
        raise c.error("attachment %d does not exist yet - add attachment() first" % att)
    on = str(c.opt("on", "loop" if truthy(c.opt("loop", False)) else "attack"))
    if on not in ("attack", "draw", "loop", "manual"):
        raise c.error('on: must be "attack", "draw", "loop" or "manual"')
    if not hasattr(mdl, "fx"):
        mdl.fx = []
    mdl.fx.append({"sprite": spr, "attachment": att, "scale": float(c.opt("scale", 0.4)),
                   "bright": int(c.opt("brightness", 220)), "on": on})
    c.used.update(("mode", "sequence", "frame", "life"))       # 2.0.0 options, still accepted
    return len(mdl.fx) - 1


@api("game_weapon", 'game_weapon("weapon_knife") - the generated xmod plugin shows this model instead of that weapon\'s view model (no renaming files)')
def game_weapon_fn(c):
    from .model_api import _model
    mdl = _model(c).obj
    w = str(c.arg(0, "weapon", kind="str"))
    if not w.startswith("weapon_"):
        raise c.error('use a weapon class name like "weapon_knife" or "weapon_ak47"')
    mdl.game_weapon = w
    return w


# ------------------------------------------------------------------- build outputs

def build_sprites_and_skies(session, out_dir, cfg, report, install, preview, log, check_only=False):
    import shutil
    from ..img.sky import render_faces, write_sky, preview_cross
    for sp in getattr(session, "sprites", []):
        path = os.path.join(out_dir, sp.name + ".spr")
        log("sprite '%s'" % sp.name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        try:
            n = SP.write_spr(path, sp.frames, sp.kind, sp.fmt, color=sp.color)
        except SP.SpriteError as e:
            report.diag.error("sprite '%s': %s" % (sp.name, e), "%s:%d" % (os.path.basename(sp.source[0] or "?"), sp.source[1]))
            log("  error: %s" % e)
            continue
        log("  %d frame(s) %dx%d, %s/%s, %.1f KB" % (len(sp.frames), sp.w, sp.h, sp.kind, sp.fmt, n / 1024.0))
        report.outputs.append(("spr", path))
        if preview:
            pp = os.path.splitext(path)[0] + "_preview.png"
            sprite_sheet(SP.read_spr(path), pp)
            report.outputs.append(("png", pp))
        if install:
            _install(cfg, path, sp.name + ".spr", log)
    for sk in getattr(session, "skies", []):
        log("sky '%s' (%dx%d per face)" % (sk.name, sk.size, sk.size))
        faces = render_faces(sk.spec, sk.size)
        paths = write_sky(out_dir, sk.name, faces)
        for p in paths:
            report.outputs.append(("tga", p))
        log("  wrote gfx/env/%s{rt,bk,lf,ft,up,dn}.tga" % sk.name)
        if preview:
            pp = os.path.join(out_dir, "gfx", "env", sk.name + "_preview.png")
            preview_cross(faces, pp)
            report.outputs.append(("png", pp))
        if install:
            for p in paths:
                _install(cfg, p, "gfx/env/" + os.path.basename(p), log)


def _install(cfg, src, rel, log):
    import shutil
    cs = cfg.cstrike_dir
    if not cs or not os.path.isdir(cs):
        log("  install skipped: set [paths] cstrike in xmodgen.cfg")
        return
    dst = os.path.join(cs, rel)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copyfile(src, dst)
    log("  installed to %s" % dst)


def sprite_sheet(info, path):
    frames = info["frames"]
    w, h = info["width"], info["height"]
    cols = min(8, len(frames))
    rows = (len(frames) + cols - 1) // cols
    img = Image(cols * (w + 4) + 4, rows * (h + 4) + 4, (24, 24, 28, 255))
    add = info["format"] in ("additive",)
    for i, f in enumerate(frames):
        ox = 4 + (i % cols) * (w + 4)
        oy = 4 + (i // cols) * (h + 4)
        for y in range(f.h):
            for x in range(f.w):
                r, g, b, a = f.get(x, y)
                bg = (24, 24, 28) if ((x // 8 + y // 8) & 1) else (34, 34, 40)
                if add:
                    col = tuple(min(255, bg[k] + (r, g, b)[k]) for k in range(3))
                else:
                    col = tuple(int(bg[k] + ((r, g, b)[k] - bg[k]) * a / 255) for k in range(3))
                img.set(ox + x, oy + y, col + (255,))
    img.save_png(path)


def _sprite_frames(session):
    return {sp.name + ".spr": len(sp.frames) for sp in getattr(session, "sprites", [])}


def xmod_plugin(mdl, path, sprite_frames=None):
    """Write an xmod (Lua / Metamod) plugin that installs this model in game: replaces a weapon's
    view model (game_weapon) and plays fx() sprites at the model's attachments.

    View models exist only on the player's own screen, so the server cannot read their attachments.
    For v_ models the plugin places the sprite at the attachment's rest-pose position in eye space
    (model space of a v_ model = eye space: X forward, Y left, Z up)."""
    from .model_api import bone_world
    from ..mathx import m_transform
    name = os.path.splitext(os.path.basename(path))[0]
    model_path = "models/" + (mdl.output or mdl.name).replace("\\", "/")
    if not model_path.lower().endswith(".mdl"):
        model_path += ".mdl"
    fx = getattr(mdl, "fx", [])
    sprites = []
    for f in fx:
        if f["sprite"] not in sprites:
            sprites.append(f["sprite"])
    frames = sprite_frames or {}
    rows = []
    loop_every = 1.0
    for f in fx:
        a = mdl.attachments[f["attachment"]]
        p = m_transform(bone_world(mdl, a.bone), a.pos)
        if f["on"] == "loop":
            loop_every = min(loop_every, max(0.2, frames.get(f["sprite"], 1) * 0.1))
        rows.append('  { spr = %d, pos = { %.2f, %.2f, %.2f }, scale = %d, bright = %d, on = "%s" },   -- %s, attachment %d' % (
            sprites.index(f["sprite"]) + 1, p[0], p[1], p[2], max(1, min(255, int(f["scale"] * 10))),
            max(0, min(255, f["bright"])), f["on"], f["sprite"], f["attachment"]))
    weapon = getattr(mdl, "game_weapon", None)
    is_view = os.path.basename(model_path).lower().startswith("v_")
    files = [model_path] + sprites
    L = ["-- %s.lua - xmod plugin generated by xmod Generator for model '%s'" % (name, mdl.name),
         "-- Install: copy this file to cstrike/addons/xmod/plugins/ and add the line  %s.lua  to" % name,
         "--          addons/xmod/configs/plugins.ini; the server also needs: %s" % ", ".join(files),
         "--          (xmodgen build --install does all of this), then type 'xmod reload'.",
         'xmod.register("%s", "1.0", "xmod Generator")' % name, "",
         'local MODEL   = "%s"' % model_path,
         'local WEAPON  = %s    -- weapon whose view model is replaced (nil = none)' % ('"%s"' % weapon if weapon else "nil"),
         "local IS_VIEW = %s" % ("true" if is_view else "false"),
         "local SPRITES = { %s }" % ", ".join('"%s"' % x for x in sprites),
         "-- pos = attachment in model space (v_ models: X forward, Y left, Z up from the eye); scale in 1/10",
         "-- on = attack | draw | loop | manual",
         "local FX = {"] + rows + ["}", "local LOOP_EVERY = %.2f" % loop_every, ""]
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "xmod_plugin.lua")) as tf:
        L.append(tf.read().replace("NAME", name))
    with open(path, "w") as fp:
        fp.write("\n".join(L))
    return path


def install_xmod_plugin(cfg, path, log):
    """Copy the plugin into cstrike/addons/xmod/plugins and list it in configs/plugins.ini (once)."""
    import shutil
    cs = cfg.cstrike_dir
    if not cs or not os.path.isdir(cs):
        return
    xdir = os.path.join(cs, "addons", "xmod")
    if not os.path.isdir(xdir):
        log("  xmod is not installed in %s - copy %s into addons/xmod/plugins yourself" % (cs, os.path.basename(path)))
        return
    os.makedirs(os.path.join(xdir, "plugins"), exist_ok=True)
    shutil.copyfile(path, os.path.join(xdir, "plugins", os.path.basename(path)))
    ini = os.path.join(xdir, "configs", "plugins.ini")
    line = os.path.basename(path)
    try:
        text = open(ini).read() if os.path.exists(ini) else ""
        if line not in [l.strip() for l in text.splitlines()]:
            with open(ini, "a") as f:
                f.write(("" if text.endswith("\n") or not text else "\n") + line + "\n")
            log("  added %s to addons/xmod/configs/plugins.ini" % line)
    except OSError as e:
        log("  could not update plugins.ini: %s" % e)
    log("  installed xmod plugin %s (type 'xmod reload' in the server console)" % line)
