# Changelog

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
