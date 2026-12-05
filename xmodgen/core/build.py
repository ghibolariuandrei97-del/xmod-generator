"""Runs a script and compiles everything it declared."""

import os
import shutil
import time

from ..lang.interpreter import Interpreter
from ..lang.stdlib import LIB, CONSTANTS
from ..lang.errors import XGSError, Diagnostics
from ..lang.nodes import Builtin
from .session import Session
from . import texture_api, model_api, map_api, transform_api, mesh_api, anatomy_api, sprite_api
from .config import Config, find_config
from .. import __version__

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LIB_DIR = os.path.join(HERE, "lib")


def shape_dispatcher(name):
    m = model_api.SHAPES.get(name)
    p = map_api.SHAPES.get(name)

    def fn(c):
        dom = c.interp.domain.domain()
        if dom == "model" and m:
            return m[0](c)
        if dom == "map" and p:
            return p[0](c)
        if dom == "texture":
            raise c.error("shapes cannot be used inside texture() - use rect/circle/line to paint")
        where = " or ".join(x for x, ok in (("model()", m), ("map()", p)) if ok)
        raise c.error("must be used inside %s" % where)
    doc = (m[1] if m else "") + ((" | map: " + p[1]) if p and m else (p[1] if p else ""))
    return fn, doc


def all_api_docs():
    """name -> (category, doc) - used for docs and the REPL 'help'."""
    out = {}
    for name, (fn, doc) in LIB.items():
        out[name] = ("core", doc)
    for name, (fn, doc) in texture_api.API.items():
        out[name] = ("texture", doc)
    for name, (fn, doc) in transform_api.API.items():
        out[name] = ("transform", doc)
    for name, (fn, doc) in model_api.API.items():
        out[name] = ("model", doc)
    for name, (fn, doc) in map_api.API.items():
        out[name] = ("map", doc)
    for name, (fn, doc) in mesh_api.API.items():
        out[name] = ("mesh", doc)
    for name, (fn, doc) in anatomy_api.API.items():
        out[name] = ("anatomy", doc)
    for name, (fn, doc) in sprite_api.API.items():
        out[name] = ("map" if name == "env_sprite" else ("mesh" if name in ("fx", "game_weapon") else "sprite"), doc)
    for name, (fn, doc) in mesh_api.GEO.items():
        out["geo." + name] = ("geo", doc)
    for name in set(model_api.SHAPES) | set(map_api.SHAPES):
        out[name] = ("shape", shape_dispatcher(name)[1])
    return out


def create_interpreter(session, log=print):
    it = Interpreter(domain=session, search_paths=[LIB_DIR], out=log)
    session.interp = it
    it.register_module(LIB)
    for mod in (texture_api.API, transform_api.API, model_api.API, map_api.API, mesh_api.API, anatomy_api.API, sprite_api.API):
        it.register_module(mod)
    it.globals.declare("geo", mesh_api.GEO_NS, True)
    for name in set(model_api.SHAPES) | set(map_api.SHAPES):
        fn, doc = shape_dispatcher(name)
        it.register(name, fn, doc)
    for k, v in CONSTANTS.items():
        it.globals.declare(k, v, True)
    it.globals.declare("XMODGEN_VERSION", __version__, True)

    def help_fn(c):
        docs = all_api_docs()
        if c.args:
            n = str(c.args[0])
            if n in docs:
                log("%s  [%s]" % (docs[n][1], docs[n][0]))
            else:
                log("no help for '%s'" % n)
        else:
            cats = {}
            for n, (cat, _) in sorted(docs.items()):
                cats.setdefault(cat, []).append(n)
            for cat, names in cats.items():
                log("%s: %s" % (cat, ", ".join(names)))
    it.register("help", help_fn, "help(\"name\") - show documentation")
    return it


def load_config(script_path=None, explicit=None):
    if explicit:
        return Config(explicit)
    dirs = []
    if script_path:
        d = os.path.dirname(os.path.abspath(script_path))
        dirs += [d, os.path.dirname(d)]
    dirs += [os.getcwd(), HERE]
    return Config(find_config(dirs))


def run_script(path, cfg=None, log=print, max_steps=None):
    session = Session(path, None, cfg, log)
    it = create_interpreter(session, log)
    if max_steps:
        it.max_steps = max_steps
    it.run_file(path)
    return session


def safe_rel(name):
    """'player/xmod/xmod' -> safe relative path parts."""
    parts = [p for p in name.replace("\\", "/").split("/") if p not in ("", ".", "..")]
    return os.path.join(*parts) if parts else "unnamed"


class BuildReport:
    def __init__(self):
        self.outputs = []     # (kind, path)
        self.diag = Diagnostics()
        self.failed = False


def build(script, out_dir=None, cfg=None, profile=None, compile_bsp=True, install=None, preview=False,
          check_only=False, force=False, log=print, smd=False, only=None):
    t0 = time.time()
    cfg = cfg or load_config(script)
    report = BuildReport()
    base_dir = os.path.dirname(os.path.abspath(script))
    out_dir = out_dir or os.path.join(base_dir, cfg.get("build", "output", "build"))
    profile = profile or cfg.get("build", "profile", "normal")
    if install is None:
        install = cfg.get("build", "install", "false").lower() in ("1", "true", "yes")
    log("xmod Generator %s - %s" % (__version__, os.path.basename(script)))
    try:
        session = run_script(script, cfg, log)
    except XGSError as e:
        log(e.format())
        report.failed = True
        return report
    report.diag.extend(session.diag)
    if not only and not check_only:
        sprite_api.build_sprites_and_skies(session, out_dir, cfg, report, install, preview, log)
    if not session.models and not session.maps and not getattr(session, "sprites", None) and not getattr(session, "skies", None):
        log("note: the script did not declare any model() or map()")
    targets = [("model", m) for m in session.models] + [("map", m) for m in session.maps]
    if only:
        targets = [t for t in targets if t[1].name in only]
    from .sprite_api import _sprite_frames
    for m in session.models:
        m._sprite_frames = _sprite_frames(session)
    for kind, obj in targets:
        try:
            if kind == "model":
                _build_model(obj, out_dir, cfg, report, check_only, install, preview, log, smd or getattr(obj, "export_smd", False))
            else:
                _build_map(obj, out_dir, cfg, report, profile, compile_bsp, check_only, install, preview, force, log)
        except XGSError as e:
            log(e.format())
            report.failed = True
    log("done in %.1fs - %d error(s), %d warning(s)" % (time.time() - t0, len(report.diag.errors), len(report.diag.warnings)))
    if report.diag.errors:
        report.failed = True
    return report


def _print_diag(d, log, limit=40):
    shown = 0
    for level, msg, where in d.items:
        if shown >= limit:
            log("  ... and %d more" % (len(d.items) - limit))
            break
        log("  %-8s %s%s" % (level + ":", msg, (" [%s]" % where) if where else ""))
        shown += 1


def _build_model(mdl, out_dir, cfg, report, check_only, install, preview, log, smd):
    from ..mdl.writer import write_mdl, MDLWriteError
    from ..mdl.reader import StudioModel
    log("model '%s'" % mdl.name)
    try:
        data, stats = write_mdl(mdl)
    except MDLWriteError as e:
        where = "%s:%d" % (os.path.basename(mdl.source[0] or "?"), mdl.source[1]) if mdl.source else ""
        report.diag.error("model '%s': %s" % (mdl.name, e), where)
        log("  error: %s" % e)
        return
    d = Diagnostics()
    for w in mdl.warnings:
        d.warn(w)
    sm = StudioModel(data, mdl.name)
    d.extend(sm.validate())
    log("  %d bones, %d tris, %d verts, %d textures, %d sequences, %d hitboxes, %.1f KB" % (
        stats["bones"], stats["triangles"], stats["vertices"], stats["textures"], stats["sequences"],
        stats["hitboxes"], stats["size"] / 1024.0))
    _print_diag(d, log)
    report.diag.extend(d)
    if d.errors:
        log("  model has errors - not written")
        return
    if check_only:
        return
    rel = safe_rel(mdl.output or mdl.name)
    if not rel.lower().endswith(".mdl"):
        rel += ".mdl"
    path = os.path.join(out_dir, "models", rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    report.outputs.append(("mdl", path))
    log("  wrote %s" % os.path.relpath(path))
    if getattr(mdl, "fx", None) or getattr(mdl, "game_weapon", None):
        from .sprite_api import xmod_plugin, install_xmod_plugin
        xp = xmod_plugin(mdl, os.path.splitext(path)[0] + "_xmod.lua", getattr(mdl, "_sprite_frames", None))
        report.outputs.append(("lua", xp))
        log("  wrote xmod plugin %s" % os.path.relpath(xp))
        if install:
            install_xmod_plugin(cfg, xp, log)
    if smd:
        from ..mdl.smd import export_qc
        qc = export_qc(mdl, os.path.join(out_dir, "src", os.path.splitext(os.path.basename(rel))[0]))
        report.outputs.append(("qc", qc))
        log("  wrote studiomdl sources %s" % os.path.relpath(qc))
    if preview:
        from ..preview import preview_model
        pp = os.path.splitext(path)[0] + "_preview.png"
        preview_model(sm, pp)
        report.outputs.append(("png", pp))
        log("  preview %s" % os.path.relpath(pp))
    if install:
        cs = cfg.cstrike_dir
        if not cs or not os.path.isdir(cs):
            log("  install skipped: set [paths] cstrike in xmodgen.cfg")
        else:
            dst = os.path.join(cs, "models", rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copyfile(path, dst)
            log("  installed to %s" % dst)


def _builtin_bsp(md, maps_dir, name, cfg, report, profile, install, gen, wad_paths, d, log):
    from ..bsp.xbsp import compile_bsp, CompileError
    from ..bsp.bspfile import load_bsp, BSPError
    from ..img.wad import WadFile
    log("  compiling with the built-in compiler (xbsp), profile '%s'" % profile)
    textures = {}
    for p in reversed(wad_paths):
        try:
            wf = WadFile(p)
        except Exception:
            continue
        for tn in wf.names():
            w, h = wf.size_of(tn)
            textures[tn.upper()] = (w, h, None)
    for t in gen:
        textures[t.name.upper()] = (t.width, t.height, t)
    wad_names = [os.path.basename(p) for p in wad_paths if os.path.abspath(p) != os.path.abspath(os.path.join(maps_dir, name + ".wad"))]
    bsp_path = os.path.join(maps_dir, name + ".bsp")
    try:
        compile_bsp(md, bsp_path, textures, wad_names, log, shadows=(profile not in ("fast", "nolight")))
    except CompileError as e:
        report.diag.error("map '%s': %s" % (md.name, e))
        log("  compile FAILED: %s" % e)
        return
    try:
        bsp = load_bsp(bsp_path)
        bd = bsp.validate()
        bd.items = [it for it in bd.items if "no VIS data" not in it[1]]
        log("  " + bsp.summary().replace("\n", "\n  "))
        _print_diag(bd, log)
        report.diag.extend(bd)
        if bd.errors:
            return
    except BSPError as e:
        report.diag.error("compiled BSP is invalid: %s" % e)
        return
    report.outputs.append(("bsp", bsp_path))
    log("  wrote %s" % os.path.relpath(bsp_path))
    if install:
        cs = cfg.cstrike_dir
        if not cs or not os.path.isdir(cs):
            log("  install skipped: Counter-Strike folder not found (set [paths] cstrike in xmodgen.cfg)")
        else:
            dst = os.path.join(cs, "maps", os.path.basename(bsp_path))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copyfile(bsp_path, dst)
            log("  installed to %s" % dst)


def find_wad(name, cfg, script_dir):
    if os.path.isabs(name) and os.path.isfile(name):
        return name
    base = os.path.basename(name.replace("\\", "/"))
    for d in [script_dir] + cfg.wad_dirs():
        for cand in (os.path.join(d, name), os.path.join(d, base)):
            if os.path.isfile(cand):
                return os.path.abspath(cand)
    return None


TOOL_TEXTURES = {
    "XG_DEFAULT": ("checker", (150, 150, 150), (110, 110, 110)),
    "AAATRIGGER": ("solid", (220, 120, 40), None),
    "ORIGIN": ("solid", (240, 140, 0), None),
    "CLIP": ("solid", (190, 60, 160), None),
    "NULL": ("solid", (40, 40, 160), None),
    "SKIP": ("solid", (120, 40, 40), None),
    "HINT": ("solid", (200, 40, 40), None),
    "BEVEL": ("solid", (40, 160, 40), None),
    "SKY": ("solid", (110, 160, 220), None),
}


def auto_textures(used, wad_index, defined):
    from ..img.image import Image
    from ..img import texgen as T
    out = {}
    have = set(k.upper() for k in defined) | set(wad_index or {})
    for name in sorted(used):
        if name in have:
            continue
        if name.startswith("!"):
            img = Image(64, 64, (30, 90, 140, 255))
            T.clouds(img, (25, 80, 130, 255), (60, 130, 180, 255), 4)
            out[name] = img
            continue
        if name not in TOOL_TEXTURES:
            continue
        kind, c1, c2 = TOOL_TEXTURES[name]
        img = Image(64, 64, c1 + (255,))
        if kind == "checker":
            T.checker(img, 16, c1 + (255,), c2 + (255,))
        else:
            T.text(img, 4, 28, name[:9], (255, 255, 255, 255))
        out[name] = img
    return out


def _build_map(md, out_dir, cfg, report, profile, compile_bsp, check_only, install, preview, force, log):
    from ..img.wad import image_to_wadtexture, write_wad, WadFile
    from ..bsp.mapdata import write_map
    from ..bsp.mapcheck import check_map
    from ..img.image import ImageError
    log("map '%s'" % md.name)
    script_dir = os.path.dirname(md.source[0]) if md.source and md.source[0] else os.getcwd()
    name = safe_rel(md.output or md.name).replace(os.sep, "_")
    maps_dir = os.path.join(out_dir, "maps")
    os.makedirs(maps_dir, exist_ok=True)
    d = Diagnostics()
    for w in md.warnings:
        d.warn(w)
    # WADs
    wad_names = list(md.wads)
    if not wad_names:
        wad_names = ["halflife.wad", "cstrike.wad"]
    wad_paths = []
    wad_index = {}
    any_found = False
    tex_images = {}
    for wn in wad_names:
        p = find_wad(wn, cfg, script_dir)
        if p is None:
            if wn in md.wads:
                d.warn("WAD '%s' not found (set [paths] cstrike/valve/wad_dirs in xmodgen.cfg)" % wn)
            continue
        any_found = True
        wad_paths.append(p)
        try:
            wf = WadFile(p)
            for tn in wf.names():
                wad_index[tn.upper()] = wf.size_of(tn)
        except (ImageError, OSError) as e:
            d.warn("cannot read WAD %s: %s" % (wn, e))
    # tool / fallback textures the script used but no WAD provides
    used = set(f.tex.upper() for b in md.all_brushes() for f in b.faces)
    for tname, img in auto_textures(used, wad_index, md.textures).items():
        md.textures[tname] = img
        d.info("generated placeholder texture %s (not found in your WADs)" % tname)
    gen = []
    for tname, img in md.textures.items():
        try:
            gen.append(image_to_wadtexture(tname, img))
            wad_index[tname.upper()] = (img.w, img.h)
            tex_images[tname.upper()] = img
        except ImageError as e:
            d.error(str(e))
    gen_wad = os.path.join(maps_dir, name + ".wad")
    if gen and not check_only:
        write_wad(gen_wad, gen)
        wad_paths.insert(0, os.path.abspath(gen_wad))
        report.outputs.append(("wad", gen_wad))
    log("  %d world brushes, %d entities (%d brush entities), %d generated textures" % (
        len(md.world.brushes), len(md.entities), sum(1 for e in md.entities if e.brushes), len(gen)))
    d.extend(check_map(md, wad_index if any_found else None, leak_check=True))
    _print_diag(d, log)
    report.diag.extend(d)
    if d.errors and not force:
        log("  map has errors - fix them (or use --force to write it anyway)")
        return
    if check_only:
        return
    map_path = os.path.join(maps_dir, name + ".map")
    write_map(md, map_path, wad_paths)
    report.outputs.append(("map", map_path))
    log("  wrote %s" % os.path.relpath(map_path))
    if preview:
        from ..preview import map_tris_from_brushes, preview_map
        pp = os.path.join(maps_dir, name + "_preview.png")
        preview_map(map_tris_from_brushes(md, tex_images), pp)
        report.outputs.append(("png", pp))
        log("  preview %s" % os.path.relpath(pp))
    if not compile_bsp:
        return
    choice = cfg.get("build", "compiler", "auto").lower()
    use_builtin = choice == "builtin" or (choice != "vhlt" and not cfg.tool("hlcsg"))
    if choice == "vhlt" and not cfg.tool("hlcsg"):
        log("  [build] compiler = vhlt but hlcsg was not found - using the built-in compiler")
    if use_builtin:
        _builtin_bsp(md, maps_dir, name, cfg, report, profile, install, gen, wad_paths, d, log)
        return
    from ..bsp.compiler import run_compilers, hint
    from ..bsp.bspfile import load_bsp, BSPError
    log("  compiling with profile '%s'" % profile)
    threads = int(cfg.get("build", "threads", "0") or 0)
    res = run_compilers(cfg, map_path, profile, log, threads, md.compile_args)
    errs = [m for m in res.messages if m[0] == "error"]
    warns = [m for m in res.messages if m[0] == "warning"]
    for level, tool, txt in errs[:20] + warns[:15]:
        h = hint(txt)
        log("  %-8s [%s] %s%s" % (level + ":", tool, txt, ("\n           hint: " + h) if h else ""))
        (report.diag.error if level == "error" else report.diag.warn)("[%s] %s" % (tool, txt))
    if len(warns) > 15:
        log("  ... %d more compiler warnings in the .log files" % (len(warns) - 15))
    if not res.ok or not res.bsp_path:
        report.diag.error("map '%s' failed to compile" % md.name)
        log("  compile FAILED")
        return
    try:
        bsp = load_bsp(res.bsp_path)
        bd = bsp.validate()
        log("  " + bsp.summary().replace("\n", "\n  "))
        _print_diag(bd, log)
        report.diag.extend(bd)
    except BSPError as e:
        report.diag.error("compiled BSP is invalid: %s" % e)
        return
    report.outputs.append(("bsp", res.bsp_path))
    log("  wrote %s" % os.path.relpath(res.bsp_path))
    if install:
        cs = cfg.cstrike_dir
        if not cs or not os.path.isdir(cs):
            log("  install skipped: set [paths] cstrike in xmodgen.cfg")
        else:
            dst = os.path.join(cs, "maps", os.path.basename(res.bsp_path))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copyfile(res.bsp_path, dst)
            log("  installed to %s" % dst)
