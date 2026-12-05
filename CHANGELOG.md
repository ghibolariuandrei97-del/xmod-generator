# Changelog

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
