# xmod Generator 1.1.0

**New in 1.1: built-in .bsp compiler - nothing else to install.** Download, extract, double-click `START.bat`.

---

# xmod Generator 1.0.0

**Build Counter-Strike 1.6 / GoldSrc models (`.mdl`) and maps (`.bsp`) using only scripts.**

xmod Generator is a compiler with its own scripting language, **XGS**. Describe weapons, props,
NPCs or whole maps in code - shapes, bones, animations, textures, brushes, entities - and it
builds the game files, checks them for errors and renders PNG previews.

## Download

- **`xmod-generator-1.0.0.zip`** - the full program (pure Python, nothing to install besides Python 3.8+)
- **`xmod-generator-skills.md`** - one file with the whole language + API, to give to an AI so it can write scripts for you

## Install (Windows)

1. Install Python 3.8+ from python.org (on 32-bit Windows use the *Windows installer (32-bit)*), tick **Add python.exe to PATH**.
2. Extract the zip, e.g. to `C:\xmodgen`, open a command prompt there.
3. `xmodgen doctor`
4. For `.bsp` output: install **VHLT** (v34+), run `xmodgen init` and set `tools =` and `cstrike =` in `xmodgen.cfg`.

```bat
xmodgen new model w_box
xmodgen build w_box.xgs --preview
xmodgen build examples\maps\de_xmod_dust.xgs -p fast --install
```

## What's inside

**XGS language** - variables, constants, functions, closures, lambdas, loops, lists/dicts, vector math,
string interpolation, imports, functions that take `{ blocks }`, errors with line/column, hints and call stacks.

**Models** - native `.mdl` v10 writer (no studiomdl): 15 shapes, transforms, bones, atlas UVs, textures with
flags, body groups, skins, keyframe animation with easing, blends, events, attachments, CS hit groups,
controllers. SMD/OBJ import, SMD/QC/BMP export. Every model is read back with engine-identical decoding.

**Maps** - rooms, columns, cones, ramps, spheres, rings, arches, stairs, spiral stairs, terrain, raw brushes;
per-face textures; 25+ CS entity helpers (spawns, buy zones, bomb sites, hostages, armoury, water, ladders,
lights, sun, teleports...). Generated textures go into a WAD embedded in the BSP. A checker finds
invalid brushes, stuck spawns, missing textures/lights and **leaks (with the hole position)** before compiling.
VHLT is driven automatically with fast/normal/final profiles; the finished `.bsp` is validated lump by lump.

**Textures** - 30+ painting ops (bricks, tiles, planks, metal, clouds, grime, camo, text, shaders...), PNG/BMP/TGA loading, WAD3.

**Tools** - `build`, `check`, `inspect` (.mdl/.bsp/.wad + extraction), `preview`, `new`, `map2xgs` (.map -> script), `doctor`, `docs`, `repl`.

**Libraries & examples** - `lib/textures`, `lib/prefabs`, `lib/modelkit`; example knife view model, animated
soldier NPC, crate prop, de_ / aim_ / fy_ maps and a texture gallery.

## Notes

- `.bsp` files are compiled by VHLT, which xmod Generator writes for, runs and checks. Without VHLT you get the
  `.map` + `.wad` (open/compile in J.A.C.K. or Hammer).
- Counter-Strike *player* models need ~100 standard animations: build the body in script and import the
  animations from SMD. View models, world models, props and NPCs are fully scriptable.
- Tested: 15 automated tests (`python tests/run_tests.py`), model struct layout cross-checked against the HL SDK `studio.h`.
