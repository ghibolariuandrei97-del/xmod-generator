# Making maps (.map -> .bsp)

A map script builds **brushes** (convex solids) and **entities**. xmod Generator:

1. runs the script,
2. paints your procedural textures into `<map>.wad`,
3. checks the map (brush validity, limits, spawns, lights, stuck spawns, missing
   textures and **leaks** with a flood fill),
4. writes a Valve220 `.map` (opens in J.A.C.K. / Hammer / TrenchBroom),
5. compiles the `.bsp` with its **built-in compiler** (or with VHLT, if you put its .exe files in
   `tools/`), and
6. validates the finished `.bsp` (every lump, index and engine limit) and can copy it into `cstrike/maps`.

```js
map("de_tiny") {
    .sky = "desert"
    texture("XG_FLOOR", 64, 64) { tiles(32, 2) }
    hollow([-512, -512, 0], [512, 512, 256], floor: "XG_FLOOR", ceiling: "SKY")
    spawn_t([-400, 0, 53]); spawn_ct([400, 0, 53], angle: 180)
    sun()
}
```

## Units and rules of thumb

- 1 unit ~ 1 inch. Grid of 16 or 8 is best (all coordinates are written as integers when possible).
- Player: 32 x 32 wide, **72** tall (36 crouched). Doors >= 64 wide, >= 96 tall.
- Steps: at most **18** high (`stairs()` warns). Jump ~45, crouch-jump ~54.
- Spawn origin = floor height + **37** (the entity box is 72 tall around its origin). The checker warns
  when a spawn's player box touches a brush.
- Keep the playable area inside **+/-4096** units.
- The whole map must be **sealed**: no hole from any entity to the void. The easiest way:
  start with `hollow()` around everything (and `ceiling: "SKY"` for outdoor maps).

## Brushes

All brush shapes take texture options:

| option | meaning |
|--------|---------|
| `tex: "NAME"` | texture for all faces |
| `top:`, `bottom:` | faces pointing up / down |
| `sides:` | all walls |
| `north:` (+Y) `south:` (-Y) `east:` (+X) `west:` (-X) | one direction |
| `texscale: 0.5` or `[u, v]` | texture scale (1 = 1 texel per unit) |
| `texshift: [u, v]` | texture offset |
| `texrot: 45` | texture rotation |
| `align: "world"` / `"face"` | world-aligned (default, like Hammer) or along the face (better on slopes) |

Defaults for many brushes: `.tex = "NAME"`, `.texscale = 0.5`, `.align = "face"` on the map, or
`group(tex: "X", texscale: 2) { ... }`.

| shape | call |
|-------|------|
| box | `box(min, max)` |
| cube | `cube(center, size)` |
| hollow room | `hollow(min, max, thickness: 16, floor:, walls:, ceiling:, open: ["top", "east", ...])` - 6 brushes |
| cylinder / column | `cylinder(base, radius, height, sides: 12, radius2:, axis: "z")` - 1 brush (max 64 sides) |
| cone | `cone(base, radius, height, sides: 12)` |
| pyramid | `pyramid(min, max)` |
| ramp | `wedge(min, max, dir: "+x")` / `ramp(...)` - rises toward `dir` (`+x -x +y -y`) |
| sphere | `sphere(center, radius, segments: 12, rings: 6)` - 1 brush |
| ring / pipe | `ring(center, inner, outer, height, segments: 16, angle: 360)` |
| arch | `arch(center, width, height, thickness, depth, segments: 8, axis: "x")` |
| stairs | `stairs(start, steps: 8, width: 128, rise: 16, run: 24, dir: "+x", solid: true)` |
| spiral stairs | `spiral_stairs(center, steps: 16, inner: 16, outer: 96, rise: 16, turn: 360)` |
| terrain | `terrain(min, [sizeX, sizeY], cells: [8, 8], height: fn(x, y) => ..., base: z)` |
| raw | `brush([[normal, dist], ...])` or `brush(points: [[x, y, z], ...])` (convex hull) |

Transforms (`translate rotate scale mirror array repeat_around transform`) work on brushes
too - rotated brushes stay exact because the planes are rebuilt from the transformed faces.

## Textures and WADs

```js
.wad = ["halflife.wad", "cstrike.wad", "mytextures.wad"]     // searched in the script folder,
                                                               // [paths] cstrike/valve/wad_dirs
texture("XG_WALL", 64, 64) { bricks(32, 16) }                  // generated -> <map>.wad
```

- Names are at most **15 characters**; sizes must be multiples of **16** (<= 512 recommended).
- The generated WAD is embedded into the BSP (`-wadinclude`) - players do not need it.
- Special names: `SKY` (shows the skybox, `.sky = "desert"`), `!WATER...` (water, use
  `water()`), `{NAME` (transparent where the color is pure blue / alpha < 128 - use on
  `func_wall` with render mode "solid"), `AAATRIGGER`, `CLIP`, `NULL`, `ORIGIN`, `HINT`, `SKIP`.
  If a tool texture is missing from your WADs a placeholder is generated.
- Without `tex:` faces get `XG_DEFAULT` (a grey checker).

## Entities

```js
entity("classname", origin: [x, y, z], key: value, ...)          // point entity
entity("func_door", speed: 100, wait: 4) { box(...) }            // brush entity: brushes in the block
.key = value    // inside an entity block sets a key
```

Values: numbers and vectors are converted (`[1, 2, 3]` -> `"1 2 3"`).

### Helpers

| helper | creates |
|--------|---------|
| `spawn_t(origin, angle: 0)` / `spawn_ct(...)` | `info_player_deathmatch` / `info_player_start` |
| `spawn_grid("t"/"ct", center, count: 10, spacing: 64, angle: 0)` | many spawns |
| `light(origin, brightness = 300, color = [255,255,240])` | `light` |
| `spotlight(origin, [pitch, yaw, 0], brightness: 400, cone: 30, cone2: 45)` | `light_spot` |
| `sun(angles: [-60, 45, 0], brightness: 250, color:, ambient: [r,g,b])` | `light_environment` (needs SKY faces) |
| `buyzone(min, max, team: "t"/"ct"/"all")` | `func_buyzone` |
| `bombsite(min, max)` | `func_bomb_target` |
| `hostage(origin)`, `rescue_zone(min, max)` | hostage maps |
| `vip_zone(min, max)`, `escape_zone(min, max)` | as_ / es_ maps |
| `armoury(origin, item: "awp", count: 1)` | `armoury_entity` (ak47 m4a1 awp scout mp5 ... kevlar assaultsuit hegrenade flashbang smokegrenade) |
| `ladder(min, max)` | `func_ladder` volume (put a visible ladder texture brush next to it) |
| `water(min, max, tex: "!WATERBLUE", waves: 0)` | `func_water` |
| `hurt_zone(min, max, damage: 10)` | `trigger_hurt` |
| `teleport(min, max, dest: [x,y,z], angle: 0)` | `trigger_teleport` + destination |
| `trigger("trigger_multiple", min, max, target: "x")` | any trigger volume |
| `prop(origin, model: "models/xyz.mdl", angles:, sequence:)` | model decoration (`cycler_sprite`) |
| `sound(origin, "ambience/wind1.wav", volume: 10, radius: "medium")` | `ambient_generic` |
| `map_params(buying: "all"/"ct"/"t"/"none", bomb_radius: 500)` | `info_map_parameters` |
| `origin_brush(center, size: 16)` | ORIGIN brush inside rotating/door entities |

`lib/prefabs.xgs` adds `crate`, `crate_stack`, `pillar`, `door_wall`, `window_wall`, `railing`,
`tower`, `lamp`, `room`, `outdoor`; `lib/textures.xgs` adds `xg_textures()` (16 ready
textures) and `xg_sign(name, "A")`.

## Map properties

`.sky` / `.skyname`, `.wad`, `.tex .texscale .texshift .texrot .align` (defaults),
`.output = "file name"`, any other `.key = value` goes into worldspawn
(e.g. `._minlight = 0.1`, `.MaxRange = 8192`). `.csg = "..."`, `.bsp`, `.vis`, `.rad` add command
line arguments to that compiler for this map only (e.g. `.rad = "-chop 32"`).

## Compiling

```
xmodgen build de_tiny.xgs                   # profile from the cfg (normal)
xmodgen build de_tiny.xgs -p fast           # quick test (no shadows)
xmodgen build de_tiny.xgs -p final --install
xmodgen build de_tiny.xgs --no-bsp --preview   # only .map/.wad + PNG
```

### Built-in compiler (default)

Nothing to install. It does CSG, the BSP tree, the 3 player collision hulls (standing, crouching,
large - large shares the standing hull like VHLT's `-nohull2`), brush entities (with ORIGIN brushes for
rotating ones), water, sky, embedded textures and lightmaps:

| profile | lighting |
|---------|----------|
| fast | direct light from lights + sun, no shadows (seconds) |
| normal / final | ray-traced shadows from every light and the sun |

Light: `light()` (brightness ~200-400), `spotlight()`, `sun()` (needs `SKY` ceiling) and its
`ambient:` color; worldspawn `._minlight = 0.1` adds a minimum. No VIS yet: every leaf sees every leaf.

Engine budgets checked for you: faces, nodes, clipnodes, leafs, planes, and the GoldSrc **lightmap
budget (~1M pixels)**. If you get "the map needs N lightmap pixels", use `texscale: 2` (or more) on
the biggest floors, outer walls and terrain - it halves the lightmap in both directions.

### VHLT (optional)

Put `hlcsg.exe hlbsp.exe hlvis.exe hlrad.exe` (VHLT v34+) in the `tools` folder (or set
`[paths] tools =`). With `[build] compiler = auto` (default) they are used when present;
`compiler = builtin` / `vhlt` forces one.

| profile | hlvis | hlrad |
|---------|-------|-------|
| fast | -fast | -fast -bounce 1 |
| normal | normal | -bounce 4 -extra |
| final | -full | -bounce 8 -extra -smooth 60 |
| nolight | -fast | skipped |

Extra arguments per tool: `[compilers] hlrad = -chop 32` in the cfg. Each tool's output is
saved next to the map (`*.hlcsg.log` ...). Common errors get a plain-language hint.

## Leaks

The checker flood-fills the empty space from outside the map. If it reaches any entity
you get:

```
error: LEAK: the map is not sealed - info_player_start at [0, 0, 40] can reach the void (near [252, 4, 44])
```

The `near` point is where the air escapes - look for a missing wall there. hlbsp also
writes a `.pts` pointfile you can load in J.A.C.K. (Map > Load Pointfile).

## Existing maps

`xmodgen map2xgs mymap.map` converts any `.map` into a script (every brush as raw planes),
so you can mix hand-made maps with code. `xmodgen inspect mymap.bsp --extract out/` lists
everything in a compiled map and dumps its textures and entities.
