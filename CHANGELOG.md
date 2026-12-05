# Changelog

## 2.1.0 - 2026-12-05

- `detail(solid:, masked:) { }`: decoration as its own brush entity (func_wall / func_illusionary) - keeps
  big maps under the GoldSrc leaf/clipnode limits; `masked: true` for {see-through textures.
- Brush option `collision: false | "box"` (also in `group()`).
- Compiler: when clipnodes exceed 32767 it simplifies the collision of round decoration and recompiles
  (clear error instead of a crash); previews draw {masked textures without the blue.
- New example: `zm_hollowmire` - big Zombie Plague map (church, graveyard, town, farm, story texts, blood moon).
- `rock(flat:)` no longer reports a false "unknown option" warning.

## 2.0.1 - 2026-12-05

- Model plugins are now **xmod** (Lua) plugins instead of AMX Mod X: `<model>_xmod.lua` precaches the model and
  sprites, swaps a weapon's view model (`game_weapon("weapon_knife")`) and plays `fx()` sprites
  (`on: "attack"|"draw"|"loop"|"manual"`); `--install` copies it into `addons/xmod/plugins` and `plugins.ini`.
- `_preview_ingame.png` for view models: rendered from the eye with fov 90, exactly like in game.
- New material kind `damascus` (folded steel); `atlas:` option gives a material its own texture page.
- `geo.sweep(scales:)` accepts fewer values than path points.
- `v_runeblade` example (Warcraft-style dagger) repositioned for the in-game view; `de_craxor` uses its own sky.

## 2.0.0 - 2026-12-05 - modern quality

- **Mesh engine** (`geo.*`, `add()`): rounded boxes, beveled cylinders/extrusions, capsules, tubes,
  spheres, tori, lathe, sweep along splines, loft, grids, 2D shapes and curves; Catmull-Clark
  subdivision with creases; booleans with operators (`-` subtract, `*` intersect, `|` union, `+` merge);
  move/rotate/scale/mirror/bend/twist/taper/displace/warp; auto-smooth normals with sharp edges.
- **Procedural materials + baking** (`material()`, `bake()`): 24 kinds; automatic UV unwrapping,
  atlas packing, ambient occlusion, edge wear, cavity dirt, fake reflections, relief, glow (fullbright).
- **Automatic vertex-limit handling**: body parts over 2048 vertices are split automatically.
- **Hands**: `hand()` with 15 finger bones, `hand_pose()` with 8 named poses or custom curls.
- **Animation**: Catmull-Rom spline keys (`ease: "spline"`, `sequence(interp: "spline")`), `twist_bone()`.
- **Sprites**: `.spr` writer/reader, `sprite()` with effects (glow, flare, muzzle, smoke, spark, ring),
  painted `frame()`s, image files and sprite sheets; `env_sprite()`; model `fx()` + generated AMXX helper.
- **Skies**: `sky()` - procedural or panorama skyboxes written as engine-oriented TGAs.
- **Maps**: terrain noise + slope/height texturing, `bevel_box()`, `rock()`, `texlight()`,
  automatic lightmap budget handling (recompiles with coarser lightmaps on the largest faces).
- **Tools**: `xmodgen pack`, `inspect`/`preview` for `.spr`, generated `docs/REFERENCE.md`.
- `smoothstep(edge0, edge1, x)` 3-argument form.
- Booleans only fragment polygons near the cutter (far fewer triangles).
- New examples: `v_xknife_pro`, `v_xrifle`, `de_xmod_valley`, `fx/fx_showcase`.
- `skills.md` rewritten from scratch.

## 1.1.0 - 2026-12-05

- **Built-in BSP compiler (xbsp)** - maps compile to .bsp with no other tools:
  CSG, brush-BSP with face-aware splitting, hidden face removal, lightmap-safe face subdivision,
  clip hulls for standing/crouching players, brush entities + ORIGIN brushes, water, sky,
  embedded textures, lighting (point lights, spotlights, sun, ambient) with ray-traced shadows.
- Engine-accurate BSP checks: lightmap extents ("Bad surface extents"), lightmap lump bounds,
  GoldSrc lightmap budget, Valve limits (leafs 8192, texinfo 8192, models 400).
- BSP previews show the compiled lighting.
- `START.bat` menu, automatic Counter-Strike folder detection, `tools/` folder auto-detection.
- Fixed: `sides: 8` on cylinders was also used as a texture name.
- New example: `examples/maps/de_ninja_village.xgs` (huge 6000x6000 village valley).

## 1.0.0 - 2026-12-05

First release.

- XGS scripting language: variables, constants, functions, closures, lambdas, block parameters,
  lists/dicts/vectors, string interpolation, imports/modules, loops, clear errors with hints.
- Native GoldSrc model compiler (.mdl v10): bones, meshes, 15 primitives, transforms, atlas UVs,
  textures with flags, body groups, skin families, keyframe animation with easing, blends,
  events, attachments, automatic hitboxes with CS hit groups, bone controllers.
- Model reader/validator that decodes like the engine; PNG previews of any frame/skin/body.
- SMD/OBJ import, SMD + QC + BMP export for Valve's studiomdl.
- Map builder: boxes, rooms, cylinders, cones, spheres, ramps, arches, rings, stairs, spiral
  stairs, terrain, raw brushes, all with transforms and per-face texture control.
- 25+ entity helpers for Counter-Strike (spawns, buy zones, bomb sites, hostages, armoury,
  water, ladders, lights, sun, teleports...).
- Procedural textures (30+ painting ops), WAD3 writer/reader, image loading (PNG/BMP/TGA).
- Map checker: brush validity, limits, missing textures, stuck spawns, lights, leak flood fill.
- VHLT driver (hlcsg/hlbsp/hlvis/hlrad) with profiles, log capture and error hints.
- BSP v30 reader/validator, texture/entity extraction, previews; .map -> .xgs converter.
- CLI: build, check, run, inspect, preview, new, map2xgs, doctor, init, docs, repl.
- Libraries: lib/textures, lib/prefabs, lib/modelkit. Examples for maps and models.
