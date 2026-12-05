# xmod Generator 2.0 - the complete AI skill file

> Give this whole file to an AI together with a request ("make me a modern knife", "make a small
> de_ map with a sunset sky"). It is the single, self-contained reference for writing **XGS scripts**
> that xmod Generator compiles into Counter-Strike 1.6 / GoldSrc files:
> **models `.mdl`**, **maps `.bsp`**, **sprites `.spr`** and **skyboxes** (`gfx/env/*.tga`).
> Version 2.0.0 - https://github.com/ghibolariuandrei97-del/xmod-generator

Contents:
0. How the AI must answer  1. What the program does  2. Command line  3. The XGS language
4. Coordinates, units, transforms, colors  5. Textures  6. Models (classic shapes, bones, animation)
7. Modern models: meshes, materials, baking  8. Hands and animation quality  9. Sprites  10. Skies
11. Maps  12. Modern maps: terrain, bevels, rocks, texture lights  13. External images
14. Libraries  15. Engine limits and what is impossible  16. Quality guidelines (modeling, animation,
maps, textures)  17. Common mistakes  18. Complete examples  19. Final checklist

---

## 0. How the AI must answer

1. Output **one complete `.xgs` file** in a code block (more only if asked). First line: a `//`
   comment with the file name and what it builds; second line: how to build it
   (`xmodgen build NAME.xgs --preview`).
2. Use **only** functions and options from this file. Unknown named options are ignored with a
   warning; unknown functions are errors. Never invent APIs from other engines (no Blender/Unity/Source).
3. One statement per line, or separate them with `;`. A `}` may be followed by another statement on
   the same line (`grip(0); key(...)` is fine).
4. **Default to modern quality** (sections 7, 8, 12, 16): smooth `geo.*` meshes with bevels, named
   `material()`s instead of flat colors, real `hand()`s on view models, `ease: "smooth"` keys,
   chamfered architecture and organic terrain in maps. Use the classic 1.x shapes (`box`,
   `cylinder`... in section 6.2) only for very simple or intentionally low-poly things.
5. Keep game budgets (the builder prints the triangle count): view models with one hand
   **2500-5000 triangles**, with two hands **5000-9000**, world/pickup models 300-1500, props 200-3000;
   maps sealed and under the limits of section 15.
6. View models (`v_`) must keep the **sequence order** of the CS weapon they replace (section 6.6).
7. After the code block write 2-5 short lines: what to tweak (colors, sizes) and how to preview
   (`xmodgen preview build/models/NAME.mdl --seq NAME --frame N`). If the user asks for something
   the file formats cannot do, say so plainly and give the closest workaround (section 15).
8. Prefer functions, loops and libraries over copy-paste; give parts meaningful `let` names.

---

## 1. What the program does

`xmodgen build script.xgs` runs the script. Every `model()`, `map()`, `sprite()` and `sky()` in it is
built, validated like the engine would load it, and written to `build/` next to the script:

| output | path |
|--------|------|
| models | `build/models/<name>.mdl` (+ `_preview.png`, `_preview_ingame.png` for v_ models, `_xmod.lua` if the model uses `fx()` / `game_weapon()`) |
| maps | `build/maps/<name>.bsp` (+ `.map`, `.wad`, `_preview.png`) - compiled by the built-in compiler |
| sprites | `build/sprites/<name>.spr` (+ `_preview.png`) |
| skies | `build/gfx/env/<name>rt/bk/lf/ft/up/dn.tga` (+ `<name>_preview.png`) |

`--install` copies everything into the Counter-Strike folder (`cstrike/models`, `maps`, `sprites`,
`gfx/env`) and installs generated **xmod** plugins (`addons/xmod/plugins` + `configs/plugins.ini`).
xmod is Andrew's Lua scripting platform for Metamod (https://github.com/ghibolariuandrei97-del/xmod);
xmod Generator writes xmod plugins, never AMX Mod X plugins. Pure Python 3.8+, no other tools needed (VHLT is used automatically if placed in `tools/`).

---

## 2. Command line

```text
xmodgen build file.xgs [--preview] [-p fast|normal|final|nolight] [--no-bsp] [--install] [--smd] [--only NAME ...] [--force]
xmodgen check file.xgs              run + validate everything, write nothing
xmodgen run file.xgs                only run (prints, syntax)
xmodgen inspect file.mdl|.bsp|.wad|.spr [--extract DIR]
xmodgen preview file.mdl|.bsp|.spr|.xgs [--seq NAME|N] [--frame N] [--skin N] [--body N] [--size PX]
xmodgen pack build_folder [-o file.zip]   zip models/maps/sprites/gfx + maps/<name>.res download lists
xmodgen new map|model|weapon NAME   starter script
xmodgen map2xgs file.map            convert an existing .map into a script
xmodgen doctor | init | docs | repl
```

Windows users can double-click `START.bat` (menu: new map/model, build, preview). Config file
`xmodgen.cfg`: `[paths] cstrike= valve= wad_dirs= tools=`, `[build] profile= install= output=`.

---

## 3. The XGS language

```js
// comments: //  #  /* ... */
let x = 10                     // variable (block scoped)
const SIZE = 64                // constant
x += 5                         // = += -= *= /= %= **=
let a, b = [1, 2]              // unpack

fn area(w, h = w) { return w * h }       // defaults may use earlier parameters
print(area(3), area(3, 4), area(w: 2, h: 5))   // positional or named arguments
fn total(...nums) { return sum(nums) }   // rest parameter
let dbl = fn(v) => v * 2                 // lambda
fn at(pos, body) { translate(pos) { body() } }   // a parameter named body receives a trailing { block }

if x > 3 { print("big") } elif x == 3 { print("three") } else { print("small") }
for i in range(10) { }        // 0..9 ; range(a, b, step) ; for i in 5 { } -> 0..4
for i, v in ["a", "b"] { }    // index, value ;  for k, v in dict { }
let n = 0
while n < 3 { n += 1 }
repeat 3 { }                  // also: repeat 3 as i { } ; break ; continue
```

- Types: number, string (`"a"`, `'a'`, `"""multi-line"""`, `r"raw\path"`, interpolation `"n=${n+1}"`),
  bool, `nil`, list `[1, 2]`, dict `{a: 1, "b c": 2}`, function, mesh (section 7).
- Falsy: `nil false 0 "" [] {}`. Ternary: `cond ? a : b`.
- Operators (low to high): `?:`, `or ||`, `and &&`, `not !`, `== != < > <= >= in`, `..` (join lists or
  strings), `+ -`, `* / %`, unary `-`, `**`, then call / index / slice / member.
- **Vectors are lists**: `[1,2,3] + [1,1,1]`, `v * 2`, `-v`, `v.x v.y v.z` (assignable). `+` between two
  lists of different length is an error - join lists with `concat(a, b)` or `a .. b`.
- `import "prefabs"` includes `lib/prefabs.xgs`; `import "parts" as P` makes a module (`P.fn()`);
  imports look next to the script first, then in `lib/`.
- Inside object blocks (`model`, `map`, `texture`, `sequence`, `entity`, `sprite`) `.prop = value` sets a
  property of the innermost object; `.prop` reads it.
- List methods: `push pop insert remove index contains len join map filter each reduce sort reverse
  copy slice extend clear first last sum`. String: `upper lower len trim split contains startswith
  endswith replace find slice repeat pad lpad`. Dict: `keys values items has get remove len copy merge`.

Built-in functions (angles in **degrees**):
`print warn error assert type str num int bool len format` ;
`sin cos tan asin acos atan atan2 sqrt abs floor ceil round(v, step) snap(v, grid) pow exp log sign
rad deg frac min max sum clamp lerp smoothstep(t) smoothstep(edge0, edge1, x) map_range(v, a0, a1, b0, b1)` ;
constants `pi PI inf` ; random (repeatable): `seed(n) random() randf(a, b) randint(a, b) choice(list) shuffle(list)` ;
vectors: `vec(x,y,z) dot cross length distance normalize rotate_point(v, [rx,ry,rz], pivot) polar(r, deg, z)` ;
lists: `range linspace(a, b, n) list(n, v) push pop concat keys values has get map(list, fn) filter
reverse sorted join split upper lower zip copy call defined("name")` ; `help("name")` in the REPL.

---

## 4. Coordinates, units, transforms, colors

- **X forward, Y left, Z up.** 1 unit ~ 1 inch (player 72 tall, 32 wide; eye height 64 standing).
- Rotations `[x, y, z]` in degrees, applied X then Y then Z. Z = yaw (turn left), Y = pitch
  (+Y tips +X **down**), X = roll.
- Transform blocks work around classic shapes, meshes created inside them are **not** affected -
  transform meshes with their own methods (`.move .rotate .scale`):

```text
translate([x,y,z]) { }          rotate([x,y,z], pivot: [..]) { }        scale(s or [sx,sy,sz], pivot:) { }
transform(pos:, rot:, scale:) { }      mirror("x"|"y"|"z", at: 0, keep: true) { }
array(count, [dx,dy,dz]) { }           repeat_around(count, center: [..], axis: "z") { }
```

Colors: `[r,g,b]`, `[r,g,b,a]`, `"#rrggbb"`, `"#rgb"`, a gray number, or names: black white red green
blue yellow orange purple pink brown gray darkgray lightgray cyan magenta sand concrete steel rust wood
darkwood grass dirt brick mortar gold silver skin olive navy khaki clear. Helpers `rgb(r,g,b,a)`,
`hex("#..")`, `mix(c1, c2, t)`.

---

## 5. Textures (painted in code or loaded from images)

```text
texture("NAME", w, h) { paint ops }                       painted
texture("NAME", file: "img.png") { ops }                  loaded (PNG, BMP, TGA), optional w, h = resize
texture("glass", 64, 64, masked: true) { }                model flags: masked chrome fullbright additive flatshade nomips
```

Declared inside `model()` -> model texture; inside `map()` -> written to the map's WAD and embedded in the
BSP; at top level -> global (any model can use it by name).

Paint ops (pixel 0,0 = top-left): `fill(c)` `rect(x,y,w,h,c, filled:, width:)` `border(width, c)`
`circle(cx,cy,r,c, filled:, width:)` `line(x0,y0,x1,y1,c, width:)` `gradient(c1, c2, dir: "v"|"h"|"diag"|"radial")`
`checker(size,c1,c2)` `stripes(width,c1,c2, dir:)` `grid(spacing,c, width:, offset:)` `noise(amount, seed:, color:)`
`clouds(c1,c2, scale: 4, octaves: 4, seed:, mix: 1, contrast: 1)` `bricks(w: 32, h: 16, mortar: 2, color:, mortar_color:, variation:, seed:, bevel: true)`
`tiles(size: 32, grout: 2, color:, grout_color:, variation:)` `planks(width: 16, color: "wood", variation:, vertical: true)`
`metal(color: "steel", streaks: 18, dir: "h")` `rivets(spacing, radius, color, margin:)` `scratches(count, color, length: 12)`
`grime(color, amount: 0.5, scale: 4)` `camo([colors], scale: 3)` `bevel(width: 2, light: 40, dark: 40)`
`text(x, y, "TXT", color, scale: 1)` `text_width("TXT", scale:)` `paste("file.png" or "TEXNAME", x:, y:, w:, h:, alpha:)`
`blur(r)` `tint(c, amount)` `multiply(c)` `brightness(f)` `contrast(f)` `grayscale()` `invert()`
`flip_texture(horizontal:)` `symmetry(horizontal:)` `pixel(x,y,c)` `getpixel(x,y)`
`shader(fn(x, y, color) => color)` `noise2d(u, v, scale:, octaves:, seed:)` (0..1, tileable).

Rules: everything becomes 256 colors automatically. Map textures: names <= 15 characters, sizes multiples
of 16, max 512. `{NAME` textures are transparent where alpha < 128 (or pure blue). Model textures <= 512
recommended. For modern models you normally do **not** paint textures by hand - use `material()` (7.3).

---

## 6. Models - structure, classic shapes, bones, animation

### 6.1 Structure

```text
model("name") {                         "v_x" view, "w_x" world, "p_x" player-held, "folder/name" -> build/models/folder/
    .eye = [0, 0, 64]                   props: eye flags cbox hull autohitbox output texture bone smd
    material(...) / texture(...)        surfaces
    bone("root")                        first bone (auto-created if missing)
    bone("arm", parent: "root", pos: [x,y,z], rot: [x,y,z])   bind pose, relative to the parent
    bone("arm") { geometry }            geometry in the bone's LOCAL space (moves with it)
    body("helmet") { submodel("on") { ... } submodel("off") { } }     pev->body groups
    skinfamily({"skin": "skin_red"})    pev->skin = 1 swaps textures
    attachment("muzzle", bone: "gun", pos: [x,y,z])   model-space point (first 4 are used by the engine)
    hitgroup("head", "head") / hitbox("chest", "chest", min:, max:)
    controller(0, "turret", type: "ZR", start: -180, end: 180)
    sequence("idle", loop: true) { keys }
}
```

Bones: parent before child, max 128, names <= 31 chars. A bone declared inside a bone block defaults to
that parent. Read-only props: `.name .bones .textures .triangles`.

### 6.2 Classic shapes (1.x, flat-shaded low poly)

All accept `tex:`, `bone:`, `uv: [u0,v0,u1,v1]`, `uvpx: [x0,y0,x1,y1]`, `double: true`, `flip: true`.
`box(min, max, faces: {...}, only: [...], tile:)`, `cube(center, size)`,
`cylinder(base, radius, height, segments: 12, radius2:, caps:, axis: "z"|"x"|"y", smooth:, angle:, start:)`,
`cone(base, radius, height, segments:, axis:)`, `sphere(center, radius, segments: 12, rings: 8, scale:)`,
`hemisphere(...)`, `torus(center, radius, thickness, segments: 16, sides: 8)`, `tube(base, outer, inner, height, segments:, axis:)`,
`wedge(min, max)`, `extrude([[x,y],...], z0, z1, caps:)`, `lathe([[radius, z],...], segments:, axis:)`,
`plane(center, w, h, axis:)`, `quad(a,b,c,d)`, `triangle(a,b,c)`, `polygon([...])`.
Library helpers (`import "modelkit"`): `beam rod gun_barrel gun_scope gun_mag gun_rail xg_humanoid ...` (section 14).

### 6.3 Animation

```text
sequence("name", fps: 30, frames: n, loop: false, interp: "spline", activity: "ACT_IDLE",
         motion: [dx,dy,dz], blend: "XR", blendstart: -45, blendend: 45, smd: "file.smd") {
    key(frame, "bone", pos: [x,y,z], rot: [x,y,z], ease: "linear"|"smooth"|"in"|"out"|"step"|"spline", relative: false)
    pose(frame, {bone1: {rot: [..]}, bone2: {pos: [..]}}, ease:)
    hand_pose(frame, "right", "grip")          section 8
    event(frame, id, "options")
    blend(i) { key(...) }
}
```

- Length = last key/event frame + 1 (or `frames:`). Bones without keys stay in the bind pose (so give
  hands a `hand_pose` in **every** sequence). pos and rot tracks are independent. `relative: true` adds
  to the bind pose.
- `ease` describes how the motion **arrives at that key**. `"spline"` = smooth curve through the
  neighbouring keys (Catmull-Rom); `interp: "spline"` on the sequence makes it the default for keys
  without `ease:`.
- Events: **5001** muzzle flash at attachment 0 (`"XY"`: X = scale x0.1, Y = 0/1/2 picks
  `sprites/muzzleflash1/2/3.spr`, e.g. `"30"`), 5011/5021/5031 flash at attachment 1/2/3, **5004** client
  sound (`"weapons/ak47_clipout.wav"`), 1004 server sound, 5002 sparks.

### 6.4 Import / export
`import_smd("ref.smd", scale: 1)`, `import_obj("m.obj", up: "y", scale: 1, tex: "skin")`,
`sequence("run", smd: "run.smd")`, `--smd` writes SMD/QC/BMP for Valve's studiomdl.

### 6.5 Model conventions
- **v_ view model**: origin = the player's eye, X forward, CS field of view 90 degrees. Keep the held object
  **10-20 units in front of the eye**, 6-10 to the right (Y -6..-10), 8-12 below (Z -8..-12); closer than
  ~10 units fills the screen. Arms enter from the lower right. Turn blades so their **flat side faces the
  camera** (rotate the knife bone around its long axis), otherwise you only see the thin edge.
  **Always check `build/models/<name>_preview_ingame.png`** - it renders exactly what the player sees
  (eye camera, fov 90, 4:3) and catches "too close / too far / edge-on" before testing in game.
- **w_ world model**: lying on the floor, origin on the ground. **p_**: held by the player model.
- Muzzle `attachment()` exactly at the barrel tip, it is where 5001 flashes appear.

### 6.6 CS view-model sequence ORDER (played by index; names are free)
- knife: idle, slash1, slash2, draw, stab, stab_miss, midslash1, midslash2
- ak47: idle, reload, draw, shoot1, shoot2, shoot3
- m4a1: idle, shoot1, shoot2, shoot3, reload, draw, add_silencer, idle_unsil, shoot1_unsil, shoot2_unsil, shoot3_unsil, reload_unsil, draw_unsil, detach_silencer
- deagle: idle1, shoot1, shoot2, shoot_empty, reload, draw
- awp: idle, shoot1, shoot2, shoot3, reload, draw
- hegrenade / flashbang / smokegrenade: idle, pullpin, throw, draw
- others: ReGameDLL `weapons.h` animation enums.

---

## 7. Modern models: meshes, materials, baking

### 7.1 Mesh values
`geo.*` functions return **mesh values** (smooth polygon meshes). Nothing is drawn until you `add()` it.

```text
let body = geo.rounded_box([-8, -6, 0], [8, 6, 10], radius: 1.5)      a mesh
add(body.material("paint"))                                         put it in the model (current bone)
bone("slide") { add(geo.box([..], [..]).material("steel")) }        add inside a bone block = bone space
add(mesh, tex: "painted_texture", uv_scale: 1)                       use a normal texture instead of a material
```

Constructors (`segments` = roundness; 16-32 for visible round parts, 8-12 for small ones):

| function | notes |
|----------|-------|
| `geo.box(min, max)` | sharp box |
| `geo.rounded_box(min, max, radius: 1, segments: 3)` | soft edges - **the default building block** |
| `geo.cylinder(base, radius, height, segments: 32, bevel: 0, bevel_segments: 2, radius2:, axis: "z", caps: true)` | `bevel` rounds the cap edges; `radius2` = top radius |
| `geo.cone(base, radius, height, segments:, axis:)` | |
| `geo.sphere(center, radius, segments: 32, rings: 16, scale: [1,1,1])` | `scale` makes ellipsoids |
| `geo.capsule(a, b, radius, radius2:, segments: 24, rings: 6)` | rod with round ends between two points - limbs, fingers, handles |
| `geo.torus(center, radius, thickness, segments: 32, sides: 12)` | rings |
| `geo.tube(base, outer, inner, height, segments: 32, bevel: 0, axis:)` | hollow pipe, sleeves, handguards |
| `geo.lathe([[radius, h], ...], segments: 32, axis: "z", base: [..], closed: false, angle: 360)` | turned profiles: bottles, barrels, pommels |
| `geo.extrude(shape2d, depth, bevel: 0, bevel_segments: 2, z: 0)` | 2D outline (XY) pushed along +Z from `z`; **bevel** gives soft edges; blades, plates, stocks |
| `geo.sweep(shape2d, path3d, twist: 0, scale_end: 1, scales: [..], caps: true, closed: false)` | a profile along a 3D path: cables, trigger guards, tubes, curved magazines |
| `geo.loft([[ring of 3D points], ...], caps: true)` | skin between rings with equal point counts |
| `geo.grid(width, height, nx:, ny:, center:)` | flat subdivided sheet |
| `geo.merge(a, b, ...)`, `geo.union(a, b)`, `geo.subtract(a, b)`, `geo.intersect(a, b)` | |

2D/curve helpers (lists of points): `geo.circle2d(r, n: 32)`, `geo.ellipse2d(rx, ry, n:)`, `geo.rect2d(w, h)`,
`geo.rounded_rect2d(w, h, r, segments: 4)`, `geo.spline(points, n: 8, closed: false)` (smooth curve
through 2D or 3D points), `geo.bezier(control_points, n: 16)`, `geo.offset2d(shape, distance)`,
`geo.resample(path, n)`. Join outlines with `concat(a, b)`. Outlines should be counter-clockwise.

### 7.2 Mesh methods and operators
All return a **new** mesh:
`.move(offset)` `.rotate([x,y,z], pivot:)` `.scale(f or [x,y,z], pivot:)` `.transform(scale:, rot:, pos:)`
`.mirror("x"|"y"|"z", at: 0, keep: true)` (keep both halves, seam welded) `.weld(dist)` `.flip()` `.copy()`
`.subdivide(levels: 1, crease: angle)` (Catmull-Clark, max 3, edges sharper than crease stay hard)
`.smooth(angle: 60)` `.sharp(angle: 45)` `.flat()` `.taper(axis, amount)` `.twist(axis, degrees)`
`.bend(axis, degrees, up: "z")` `.displace(amount, scale: 8, seed:)` (noise - rocks, organic)
`.warp(fn(p) => new_p)` `.material(name, where: fn(center, normal) => bool)`
`.uv_box(s) .uv_planar(axis, s) .uv_cylinder(axis) .uv_sphere() .uv_fit([u0,v0,u1,v1])` (only for `tex:` meshes)
Info: `.verts .faces .tris .bounds .size .center .points`.

Operators: `a + b` merge (no boolean), `a - b` **subtract** (holes, ports, grooves), `a * b` intersect,
`a | b` union. Booleans only cut polygons near the cutter, so far parts keep their triangle count, but
every cut still adds triangles - use few, purposeful cuts. Cut surfaces take the material of the target.

Normals: edges flatter than ~40 degrees are shaded smooth, sharper edges stay crisp automatically.

### 7.3 Materials (procedural, baked into the texture)

```text
material("name", "kind", color: [r,g,b], ...options)        declare once in the model, then .material("name")
material("name", fn(p, n, info) { return [r, g, b] })       custom: p position, n normal, info.ao, info.curv
```

| kind | options (defaults) | use |
|------|--------------------|-----|
| `metal` | color, brushed 0.5, scratches 0.4, wear 0.6, shine 0.35, dir "x" | blades, steel parts |
| `damascus` | color (light layers), dark (dark layers), layers 1, warp 1, shine 0.5, wear 0.5 | folded-steel blades - looks expensive, never plain |
| `gunmetal` | dark blued steel, wear 0.8 | receivers, slides |
| `chrome`, `gold`, `brass`, `copper` | metals with stronger reflections | trim, shells, jewelry |
| `painted` | color, metal (bare color under chips), wear 0.5, chips 0.4, dirt 0.4 | painted metal, vehicles |
| `polymer` | color, noise, wear, stipple 0.4 | modern gun furniture |
| `plastic` | color, noise, wear | |
| `rubber`, `grip` | color, pattern "knurl", density, relief | grips, handles |
| `wood` | color, dark, grain 1, rings 0.6, dir "x", varnish 0.3 | stocks, crates |
| `leather` | color, grain 0.6, wear 0.4 | wraps, holsters |
| `fabric` | color, density 2.5, relief 0.4 | sleeves, straps |
| `carbon` | carbon-fiber weave | |
| `camo` | colors: [4 colors], scale | |
| `skin`, `glove` | color (+ blush, pores / grain) | hands, faces |
| `stone`, `concrete`, `plates`, `bone` | | props |
| `glow` | color, glow: true -> **fullbright** texture | runes, LEDs, sights, energy |
| `solid` | plain color + baked shading | |

Every material automatically gets: ambient occlusion (dark creases), edge wear (bright worn edges or paint
chips on convex edges), cavity dirt, fake reflection and light gradient, fine relief noise. Options
`wear`, `scratches`, `dirt`, `chips` go 0..1. `flags: ["fullbright"|"chrome"|"masked"|"additive"]` puts the
material into its own texture page with that GoldSrc flag. `atlas: "blade"` gives the material (all materials
with the same atlas name) **its own texture page** - use it for the hero part close to the camera (blade, sight)
so it gets 3-4x more pixels.

### 7.4 Baking
Materials are baked automatically at the end of `model()` into one 512x512 atlas (UVs are unwrapped and
packed for you). Call `bake("name", size: 512, ao: 24, light: [0.35, 0.3, 0.88], fill: 0.62)` yourself
only to change settings; `model("x", bake_size: 256)` for small props. Sizes 64-512 (1024 works but is
heavy for GoldSrc). Materials with different flags go to separate atlases (e.g. `name_fu` fullbright).

### 7.5 Vertex limit is automatic
A body part with more than 2048 vertices is split into extra body parts (`body_part2`, ...) with a note.
You never need to split by hand, but keep the total triangle budget in mind (section 16).

---

## 8. Hands and animation quality

```text
hand("right"|"left", parent: "arm", pos: [x,y,z], rot: [x,y,z], scale: 1, material: "skin", nails:, segments: 10)
hand_pose(frame, "right"|"left", pose, amount: 1, ease: "smooth")      inside sequence()
twist_bone("name", parent: "forearm", follow: "r_hand", amount: 0.5)
```

- `hand()` adds 16 bones: `r_hand` (or `l_hand`) and `r_thumb1..3, r_index1..3, r_middle1..3, r_ring1..3,
  r_pinky1..3`, with capsule finger segments, palm, thumb mound, wrist and nails. ~1800 triangles at
  `segments: 10`, ~1500 at 8 (use 8 for view models with two hands).
- **Hand space** (the `r_hand` bone): +X = fingers, +Y = thumb side for the right hand, +Z = back of the hand.
  Fingers curl toward -Z. In the `grip` pose the fingers wrap around a line parallel to the hand's Y axis
  at about **[4.4, 0, -1.25] x scale** - put the held object's center there (a `bone(..., parent: "r_hand",
  pos: [4.4, 0, -1.25])` holds it perfectly).
- `rot: [90, 0, 0]` turns the hand so that grip axis points up (knife/pistol grip held upright);
  `rot: [0, 0, -60..-90]` lays a hand over a horizontal handguard.
- Poses: `open relaxed grip fist point trigger pinch flat`, or a dict of per-finger curls in degrees
  `{index: [prox, mid, dist], middle: [...], ring:, pinky:, thumb: [yaw, curl1, curl2], spread: 0..1}`
  (missing fingers use "relaxed"). `amount` scales the curl. Bones without keys go back to the open bind
  pose, so **call `hand_pose` at frame 0 of every sequence**; animate by adding more `hand_pose` keys
  (e.g. `grip` -> `open` while reloading).
- Forearms: add a `bone("r_fore", parent: "r_hand")` with a capsule from `[-12,0,0]` to `[-0.5,0,0]` and a
  sleeve `geo.tube(..., axis: "x")`, or build an arm bone and parent the hand to it.
- Smoothness tips: `ease: "smooth"` for settles, `"out"` for fast starts (recoil kick), `"in"` for hits,
  `interp: "spline"` for idles and draws; overshoot slightly then settle; recoil = 2 frames back + 8-12 frames
  return; keep idle motion under 0.5 units.

---

## 9. Sprites (.spr)

```text
sprite("name", w, h, type: "parallel", format: "additive",
       effect: "glow"|"flare"|"muzzle"|"smoke"|"ring"|"spark", frames: 1, color: [r,g,b], seed:, rays:, width:,
       file: "img.png" | files: ["a.png", ...] | sheet: "strip.png", cols: N, rows: 1) {
    frame() { paint ops }        extra hand-painted frames (start transparent)
    frame(file: "f.png") { }     a frame from an image (resized to w x h)
}
```

- Declare sprites at the **top level** of a script. Output `build/sprites/<name>.spr` (`sprites/` is added).
  Max 512x512 per frame. `w` only -> square.
- `format`: `additive` (black = invisible, best for fire, glows, flashes, magic), `indexalpha` (one color,
  shape from brightness/alpha - smoke, decal-like), `alphatest` (cut-out, alpha < 128 invisible), `normal`.
- `type`: `parallel` (faces the camera - default), `parallel_upright` (only turns around Z - torches, trees),
  `facing_upright`, `oriented` (uses entity angles - flat decals, rings on the ground), `parallel_oriented`.
- Effects with `frames: N` animate (glow pulses, ring grows, sparks fly out, muzzle varies, smoke churns).
- **Using sprites in maps**: `env_sprite(origin, "sprites/name.spr", scale: 0.5, mode: "additive", color:, framerate: 10)`.
- **Using sprites on models** (the `.mdl` format cannot contain sprites, so a server plugin shows them):

```text
game_weapon("weapon_knife")                     inside model(): the plugin swaps that weapon's view model for this model
fx("sprites/name.spr", attachment: 0, on: "attack"|"draw"|"loop"|"manual", scale: 0.4, brightness: 220)
```

  The build writes `<model>_xmod.lua`, an **xmod** plugin (Lua, Metamod) that precaches the model and sprites,
  sets the player's view model when the weapon is drawn (`ham:item_deploy`), and shows each sprite with
  TE_SPRITE: `attack` on primary/secondary attack, `draw` when drawn, `loop` repeatedly while held,
  `manual` only via `xmod.call("<model>_xmod.fx", id, "manual")` from other plugins. For `v_` models the
  sprite is placed at the attachment's rest-pose point in eye space and sent only to the holder (others never
  see a view model). `--install` copies the plugin and adds it to `addons/xmod/configs/plugins.ini`.
- A custom **weapon muzzle flash for every gun** = build your sprite and install it as
  `sprites/muzzleflash1.spr` (2, 3); event 5001 option picks which one.

---

## 10. Skies

```text
sky("name", size: 256, top: [..], horizon: [..], ground: [..], sun: [yaw, pitch], sun_color:, sun_size: 3,
    glow: 0.6, clouds: 0..1, cloud_color:, cloud_shadow:, cloud_scale: 1, stars: 0..1, moon: [yaw, pitch],
    moon_color:, moon_size: 2.5, mountains: 0..1, mountain_color:, mountain_layers: 2, haze: 0.35, seed:,
    panorama: "equirect.png")
```

- Writes `gfx/env/<name>{rt,bk,lf,ft,up,dn}.tga` (24-bit) in the exact orientation the engine samples,
  so faces meet without seams. `size`: 64/128/256/512 (256 is standard).
- Inside `map()` it also sets the map's sky name; elsewhere set `.sky = "name"` in the map. The map needs
  `SKY` textured faces (ceiling/outer shell) to show it. Make the light come from the sun you painted:
  `sun()` angles give the direction the light **travels**, so sky `sun: [yaw, pitch]` matches
  `sun(angles: [-pitch (or steeper), yaw + 180, 0])`.
- `panorama:` takes an equirectangular image (2:1, e.g. 2048x1024 PNG) and converts it to the 6 faces.
- Name <= 24 chars, letters/digits/_. Install with `--install` (copies to `cstrike/gfx/env`).

---

## 11. Maps

### 11.1 Structure

```text
map("de_name") {
    .sky = "desert"                         skybox name (or use sky() inside)
    .wad = ["halflife.wad", "cstrike.wad"]  WADs to search (default)
    .tex = "XG_WALL"; .texscale = 1; .align = "world"     brush defaults
    .anykey = value                         worldspawn keys
    texture("XG_WALL", 64, 64) { bricks() } -> embedded in the bsp
    brushes, entities ...
}
```

### 11.2 Brushes
Texture options for every brush: `tex:`, `top:`, `bottom:`, `sides:`, `north:` (+Y) `south:` (-Y) `east:` (+X)
`west:` (-X), `texscale: n|[u,v]`, `texshift: [u,v]`, `texrot: deg`, `align: "world"|"face"`.
`group(tex:, texscale:, texshift:, texrot:, align:, collision:) { brushes }` shares settings.
`collision: false` (walk through, bullets still hit) or `collision: "box"` (simple box collision) on any brush or group.

**Big, detailed maps - read this.** GoldSrc allows only 8192 leafs and 32767 clipnodes. Every small brush
standing alone in the world adds both. Put decoration into `detail() { brushes }` blocks:

```text
detail() { tombstones, trees, cars, pews, crates ... }      own func_wall: solid, keeps the world BSP small
detail(solid: false) { blood decals, candles ... }          func_illusionary: walk through
detail(masked: true) { box(..., tex: "{FENCE") }            {TEXTURE see-through pixels (fences, grates, plants)
```

- Use **masked textures** (`texture("{NAME", ...) { fill([0, 0, 255]); ... }` - pure blue = see-through) on one
  thin brush instead of hundreds of bars/stalks/leaves.
- Use generated **models as props** (`prop(origin, model: "models/x.mdl")`) for repeated round details (lanterns,
  skulls, bottles) - they cost no BSP at all (they are not solid; keep under ~150 props).
- The compiler simplifies the collision of round decoration automatically when clipnodes run out, and
  fixes the lightmap budget; the leaf limit must be respected with `detail()`.

| brush | signature |
|-------|-----------|
| box / cube | `box(min, max)`, `cube(center, size)` |
| hollow | `hollow(min, max, thickness: 16, floor:, walls:, ceiling:, tex:, open: ["top", ...])` - sealed room |
| **bevel_box** | `bevel_box(min, max, bevel: 8)` - box with chamfered edges and corners (one brush, 26 faces) |
| cylinder / cone | `cylinder(base, radius, height, sides: 12, radius2:, axis:)` (<= 64 sides), `cone(...)` |
| pyramid / wedge / ramp | `pyramid(min, max)`, `wedge(min, max, dir: "+x"|"-x"|"+y"|"-y")` |
| sphere / ring / arch | `sphere(center, r, segments:, rings:)`, `ring(center, inner, outer, height, segments:, start:, angle:)`, `arch(center, width, height, thickness, depth, segments:, axis:)` |
| stairs | `stairs(start, steps: 8, width: 128, rise: 16, run: 24, dir: "+x")`, `spiral_stairs(center, steps:, inner:, outer:, rise:, turn:)` |
| **terrain** | section 12 |
| **rock** | `rock(center, size: 64 or [x,y,z], seed: 1, points: 18, flat: 0.6)` - irregular boulder |
| brush | `brush([[normal, dist], ...])` or `brush(points: [[x,y,z], ...])` (convex hull, <= 40 points) |

### 11.3 Entities
`entity("class", origin: [..], key: value ...)` point entity; `entity("func_x", key: v) { brushes }` brush
entity (`.key = value` inside, `origin_brush(center, size: 16)` for rotation centers).
Helpers: `spawn_t(origin, angle:)` `spawn_ct(...)` `spawn_grid("t"|"ct", center, count: 10, spacing: 64, angle:)`
`light(origin, brightness = 300, color)` `spotlight(origin, [pitch, yaw, 0], brightness:, cone:, cone2:, color:)`
`sun(angles: [-60, 45, 0], brightness: 250, color:, ambient: [r,g,b])` `texlight("TEX", color:, brightness:, spacing:)`
`buyzone(min, max, team: "t"|"ct"|"all")` `bombsite(min, max)` `hostage(origin)` `rescue_zone(min, max)`
`vip_zone` `escape_zone` `armoury(origin, item: "ak47", count: 1)` `ladder(min, max)` `water(min, max, tex: "!WATERBLUE")`
`hurt_zone(min, max, damage: 10)` `teleport(min, max, dest: [..], angle:, name:)` `trigger("class", min, max, key: v)`
`prop(origin, model: "models/x.mdl", angles:, sequence:, scale:)` `env_sprite(origin, "sprites/x.spr", ...)`
`sound(origin, "file.wav", volume: 10, radius: "small"|"medium"|"large"|"everywhere")`
`map_params(buying: "all"|"ct"|"t"|"none", bomb_radius: 500)`.

### 11.4 Map rules (checked before compiling)
- **Sealed**: no hole from any entity to the void (a LEAK error shows the position). Wrap everything in
  `hollow()` (or `outdoor()` from prefabs) - use `tex: "SKY"` for outdoor shells.
- Spawn origin = floor top + 37 (+ a little more on uneven ground); the 32x32x72 box must not touch brushes.
  16+ spawns per team for public servers; buy zones around spawns; bomb sites on de_ maps.
- Needs light: `light()`, `texlight()`, or `sun()` + `SKY` faces. Stay within +/-4096. Steps <= 18 high.
- Brush entities need brushes. Texture names must exist (generated, or in halflife.wad/cstrike.wad).

### 11.5 Compiling
Built-in compiler: CSG, BSP, collision hulls, lightmaps with ray-traced shadows (`-p fast` = no shadows).
**Lightmap budget is automatic**: if a map needs more lightmap pixels than GoldSrc can hold (~1M), the
compiler doubles the texture scale of the largest surfaces and recompiles, and tells you. You can still set
`texscale: 2` yourself on huge floors. No VIS: keep maps compact (or add VHLT to `tools/`).

---

## 12. Modern maps: terrain, bevels, rocks, texture lights

```text
terrain(min, [size_x, size_y], cells: [nx, ny], height: fn(x, y) => h or [[...]], base: z,
        noise: 0, noise_scale: 3, seed: 1, edge: 0, tex: "GRASS", cliff: "ROCK", cliff_slope: 0.75,
        high: "SNOW", high_z: z)
```

- Built from triangular prisms (real brushes - players walk on it). `x, y` passed to `height` are local
  (0..size). Heights are relative to `min.z`; `base` is the flat bottom (must be below every height).
- `noise` adds fractal hills of that height (+/-); `edge: N` fades noise out over N cells near the border.
- Triangles steeper than `cliff_slope` (normal z) get the `cliff` texture; above `high_z` get `high`.
- Cells: 8-24 per side (each cell = 2 brushes); 128-160 units per cell is a good density.
- `bevel_box` for walls, ledges, steps, frames (chamfers catch light - looks modern). `rock()` for boulders
  half-buried in terrain. `texlight("LAMP", brightness: 200)` turns every face using that texture into a
  light (lamps, windows, screens) - pair with `env_sprite` glows for halos.
- Lighting tricks: warm `sun()` + cool `ambient`, a few colored `light()`s, `spotlight()` pools,
  `texlight` strips; never leave pure black corners (ambient 40-70).

---

## 13. External images everywhere

PNG (8/24/32-bit), BMP, TGA work in: `texture(file:)` (models and maps), `paste()`, `sprite(file:, files:, sheet:)`,
`frame(file:)`, `sky(panorama:)`, OBJ/SMD imports. Paths are relative to the script. Transparency comes
from alpha. JPEG is not supported - convert to PNG first. Images are resized when you give sizes and are
reduced to 256 colors automatically.

---

## 14. Libraries

`import "textures"`: `xg_textures(size = 64)` -> XG_BRICK XG_BRICK_OLD XG_CONCRETE XG_PLASTER XG_SAND XG_DIRT
XG_GRASS XG_TILE XG_WOOD XG_METAL XG_RUST XG_CRATE XG_GRATE XG_HAZARD XG_DOOR XG_LIGHT; `xg_sign(name, label, bg, fg)`.

`import "prefabs"` (maps, pos = bottom center): `crate(pos, size = 64, tex)` `crate_stack(pos, rows = 3, size = 64, tex)`
`pillar(base, radius = 24, height = 192, tex, trim)` `door_wall(min, max, door_w, door_h, door_at, axis, tex)`
`window_wall(min, max, win_w, win_h, sill, axis, tex)` `railing(a, b, height = 40, post_every = 64, tex)`
`tower(base, size, height, tex, leg_tex)` `lamp(pos, brightness, color)` `room(min, max, floor, walls, ceiling, lamps, brightness)`
`outdoor(min, max, ground, walls, sun_angles)` (32 thick, floor top = min.z + 32).

`import "modelkit"` (classic models): `beam(a, b, w, h, tex)` `rod(a, b, r, segments, tex)` `gun_barrel(start, length, r, tex)`
`gun_scope(pos, length, r, tex)` `gun_mag(pos, w, d, h, curve, tex)` `gun_rail(start, length, tex)`
`xg_human_texture(...)` `xg_humanoid(tex)` (17 bones) `xg_hitgroups()` `xg_idle()` `xg_walk()` `xg_die()`.

---

## 15. Engine limits and what is impossible (explain these honestly)

| limit | why | what xmod Generator does / workaround |
|-------|-----|------------------------------------|
| one bone per vertex, no weights | `.mdl` v10 stores a single bone index per vertex | overlapping capsule joints, `twist_bone()` helpers, more bones |
| no normal/specular/PBR maps | one 8-bit diffuse texture per material, vertex lighting | details, wear, AO and reflections are **baked** into the texture |
| 256 colors per texture, ~512 px | 8-bit palette format | automatic palette; split very different materials into flag groups |
| 2048 vertices per body part | engine array size | **automatic split** into extra body parts |
| ~3000-9000 triangles sensible per view model | 2003-era renderer, CPU skinning | budget, fewer segments on small parts |
| 128 bones, 32 body parts, 4 usable attachments | engine limits | hands use 16 bones each |
| sprites cannot be embedded in a model | `.mdl` has no sprite chunk | attachments + 5001 events (muzzleflashN.spr), `fx()` + generated xmod plugin, `env_sprite` in maps |
| server cannot read a view model's animated attachments | v_ models exist only on the client | the xmod plugin uses the rest-pose point in eye space (close, not frame-exact) |
| no displacement / curved surfaces in BSP | BSP is convex brushes only | terrain made of prisms, cylinders/arches as brush sets |
| ~1M lightmap pixels per map, no bounce light, no VIS in the built-in compiler | GoldSrc lightmap pages; xbsp is new | automatic budget fix; ambient light; keep maps compact or use VHLT |
| 8192 leafs, 32767 clipnodes, ~65k faces per map | GoldSrc BSP arrays | `detail()` brush entities, masked textures, props; automatic collision simplification |
| custom decals | they live in `decals.wad` shared by all maps | use `{TEXTURE` on thin brushes / `env_sprite` instead |
| JPEG images | no decoder included | convert to PNG |
| CS player models need ~100 standard animations | game code plays them by name/index | build the body in script, import the animations with SMD |

---

## 16. Quality guidelines

**Modeling**
- Start every hard-surface part from `geo.rounded_box` / beveled `cylinder` / beveled `extrude`, never from
  sharp boxes - a 0.1-0.5 unit bevel is what makes things look modern under GoldSrc vertex lighting.
- Silhouette first: big readable shapes, then 2-4 detail cuts (`-` booleans for ports, holes, grooves) and
  small add-ons (rails, screws as tiny cylinders, straps via `sweep`).
- Curves: build outlines with `geo.spline` and `geo.extrude(..., bevel:)`; tubes/cables with `geo.sweep`.
- Segments: 24-32 for barrels/scopes close to the camera, 12-16 for grips/fingers, 8 for screws.
- Organic: capsules + `subdivide(1)`, `displace()` for rocks/bark, `mirror("y")` for symmetric objects.
- Scale: CS rifle ~30-40 units long, pistol ~10, knife blade 7-9, hand ~7 from wrist to fingertip.

**Materials / textures**
- Name materials by role (`steel`, `paint`, `grip`, `glove`), 4-8 per model. Contrast dark polymers with
  brighter metal edges; use `painted` for chipped colored metal, `glow` for anything that should light up.
- Keep colors mid-range (40-220): extremes lose detail after 8-bit conversion.

**Animation**
- Always key every moving bone at frame 0 and at the end; loops end on the start pose.
- Use `ease: "out"` for the start of fast actions, `"smooth"` to settle, `interp: "spline"` for idles.
- Weapons: draw 12-20 frames at 30 fps, shoot 8-12 frames, reload 60-100 frames with sound events.

**Maps**
- Gameplay first: 2-3 lanes, cover every 300-500 units, sight lines under ~2000 units.
- Use `bevel_box` for architecture, `terrain` + `rock` outdoors, `texlight` + `env_sprite` for lamps,
  a `sky()` that matches the `sun()`, warm/cool light contrast.
- Keep outdoor shells only a little bigger than the playable area (lightmap budget, no VIS).

---

## 17. Common mistakes -> fixes

| message / symptom | fix |
|-------------------|-----|
| `unexpected 'x' after statement` | one statement per line or `;` |
| `vector size mismatch (25 vs 2) in '+'` | joining point lists with `+` - use `concat(a, b)` |
| `frame { }` syntax error | blocks without arguments still need `()`: `frame() { }` |
| a mesh does not appear | meshes must be `add()`ed; transforms blocks do not move meshes - use `.move/.rotate` |
| blade/plate lies the wrong way | `extrude` outlines are in XY and pushed along Z - rotate with `.rotate([90,0,0])` to stand up |
| fingers open in some sequences | add `hand_pose(0, side, pose)` to every sequence |
| `no right hand in this model` | call `hand("right")` before `hand_pose` |
| huge triangle count warning | lower `segments`, fewer booleans, `hand(segments: 8)` |
| `must be used inside model() or map()` | put shapes/entities in the right block; `sprite()` only at top level |
| `map textures must have sizes that are multiples of 16` | 16/32/64/128... |
| `LEAK ... near [x, y, z]` | close the hole near that point |
| `spawn ... overlaps a brush` | raise the spawn (terrain!) or move it |
| `terrain height ... goes below base` | lower `base:` |
| `sky size must be 64, 128, 256 or 512` | use one of those |
| `unknown option 'x'` warning | misspelled named argument - it was ignored |

---

## 18. Complete examples (all build as-is)

### 18.1 Modern knife view model (mesh blade, gloved hand with grip pose)
```js
// v_xknife_pro.xgs - xmodgen build v_xknife_pro.xgs --preview
model("v_xknife_pro") {
    material("steel", "metal", color: [190, 195, 205], brushed: 0.7, scratches: 0.5, wear: 0.4)
    material("dark", "gunmetal")
    material("grip", "grip", color: [45, 48, 44])
    material("glove", "glove", color: [52, 50, 46])
    material("sleeve", "fabric", color: [70, 78, 62])

    bone("root")
    bone("arm", pos: [5, -7, -11], rot: [0, -6, 3])
    bone("arm") {
        add(geo.tube([-15, 0, 0], 2.5, 1.7, 11, axis: "x", segments: 24, bevel: 0.5).material("sleeve"))
        add(geo.capsule([-14, 0, 0], [-1, 0, 0], 1.7, radius2: 1.45, segments: 18).material("glove"))
    }
    hand("right", parent: "arm", pos: [0.3, 0, 0], rot: [90, 0, 0], material: "glove", segments: 8)

    bone("knife", parent: "r_hand", pos: [4.4, 0, -1.25])      // the grip axis of the hand
    bone("knife") {
        add(geo.capsule([0, -2.6, 0], [0, 2.3, 0], 0.68, segments: 18, rings: 3).scale([1, 1, 0.8]).material("grip"))
        add(geo.cylinder([0, -3.1, 0], 0.62, 0.7, axis: "y", segments: 18, bevel: 0.15).material("dark"))
        add(geo.rounded_box([-1.0, 2.3, -0.38], [1.0, 2.75, 0.38], radius: 0.15, segments: 2).material("dark"))
        let edge = geo.spline([[0.55, 2.75], [0.65, 7], [0.3, 10.6], [-0.35, 12.2]], n: 8)
        let outline = concat(edge, [[-0.5, 10.0], [-0.5, 2.75]])
        add(geo.extrude(outline, 0.26, bevel: 0.1, z: -0.13).material("steel"))
    }

    fn grip(f) { hand_pose(f, "right", "grip") }
    // CS knife order: idle, slash1, slash2, draw, stab, stab_miss, midslash1, midslash2
    sequence("idle", fps: 12, loop: true) {
        grip(0)
        key(0, "arm", rot: [0, -6, 3]); key(20, "arm", rot: [1, -8, 4], ease: "smooth"); key(40, "arm", rot: [0, -6, 3], ease: "smooth")
    }
    sequence("slash1", fps: 30) { grip(0); key(0, "arm", rot: [0, -6, 3]); key(6, "arm", rot: [-15, -25, 45], ease: "in"); key(18, "arm", rot: [0, -6, 3], ease: "smooth") }
    sequence("slash2", fps: 30) { grip(0); key(0, "arm", rot: [0, -6, 3]); key(6, "arm", rot: [15, -25, -40], ease: "in"); key(18, "arm", rot: [0, -6, 3], ease: "smooth") }
    sequence("draw", fps: 30) {
        grip(0)
        key(0, "arm", pos: [1, -7, -28], rot: [0, 50, 0]); key(14, "arm", pos: [5, -7, -11], rot: [0, -6, 3], ease: "out")
        event(1, 5004, "weapons/knife_deploy1.wav")
    }
    sequence("stab", fps: 30) { grip(0); key(0, "arm", pos: [5, -7, -11]); key(8, "arm", pos: [1, -7, -9], rot: [0, -10, 3], ease: "out"); key(14, "arm", pos: [15, -6, -9], rot: [0, -14, 3], ease: "in"); key(26, "arm", pos: [5, -7, -11], rot: [0, -6, 3], ease: "smooth") }
    sequence("stab_miss", fps: 30) { grip(0); key(0, "arm", pos: [5, -7, -11]); key(10, "arm", pos: [15, -6, -9], ease: "in"); key(24, "arm", pos: [5, -7, -11], ease: "smooth") }
    sequence("midslash1", fps: 30) { grip(0); key(0, "arm", rot: [0, -6, 3]); key(7, "arm", rot: [-10, -20, 35], ease: "in"); key(20, "arm", rot: [0, -6, 3], ease: "smooth") }
    sequence("midslash2", fps: 30) { grip(0); key(0, "arm", rot: [0, -6, 3]); key(7, "arm", rot: [10, -20, -35], ease: "in"); key(20, "arm", rot: [0, -6, 3], ease: "smooth") }
}
```

### 18.2 Sprite-enhanced rifle view model (booleans, materials, two hands, muzzle sprite + fx)
```js
// v_xrifle.xgs - xmodgen build v_xrifle.xgs --preview   (AK-47 order: idle, reload, draw, shoot1-3)
sprite("xg_rifle_flash", 64, effect: "muzzle", frames: 3, color: [255, 190, 110])

model("v_xrifle") {
    material("metal", "gunmetal")
    material("poly", "polymer", color: [58, 60, 56])
    material("tan", "polymer", color: [150, 128, 96])
    material("steel", "metal", color: [120, 124, 130])
    material("glove", "glove", color: [48, 46, 42])
    material("sleeve", "fabric", color: [66, 72, 58])

    bone("root")
    bone("gun", pos: [11, -4.5, -6.2])
    bone("mag", parent: "gun", pos: [1.6, 0, -1.6])
    bone("gun") {
        let receiver = geo.rounded_box([-6, -1, -1.6], [6, 1, 1.3], radius: 0.35, segments: 2)
        add((receiver - geo.box([-1, -1.3, 0.1], [2.2, -0.6, 0.9])).material("metal"))   // ejection port
        add(geo.box([-5.5, -0.55, 1.3], [7, 0.55, 1.6]).material("metal"))
        for i in range(0, 12) { add(geo.box([-5.3 + i * 1.05, -0.62, 1.6], [-4.9 + i * 1.05, 0.62, 1.85]).material("metal")) }
        add(geo.tube([-1.5, 0, 2.9], 0.9, 0.7, 3.2, axis: "x", segments: 16, bevel: 0.15).material("poly"))
        add(geo.rounded_box([-1, -0.5, 1.85], [1.2, 0.5, 2.2], radius: 0.15).material("poly"))
        add(geo.cylinder([6, 0, 0.3], 0.42, 16, axis: "x", segments: 20, bevel: 0.1).material("steel"))
        let guard = geo.tube([6, 0, 0.3], 1.15, 0.55, 9, axis: "x", segments: 16, bevel: 0.2)
        for i in range(0, 3) {
            guard = guard - geo.capsule([8 + i * 2.4, -2, 0.3], [8.8 + i * 2.4, -2, 0.3], 0.32, segments: 6).scale([1, 2.5, 1], pivot: [0, 0, 0.3])
        }
        add(guard.material("tan"))
        add(geo.cylinder([21, 0, 0.3], 0.7, 1.8, axis: "x", segments: 20, bevel: 0.15).material("metal"))
        add(geo.capsule([-3.0, 0, -1.4], [-4.3, 0, -5.2], 0.7, radius2: 0.62, segments: 16).scale([1, 0.8, 1]).material("poly"))
        add(geo.sweep(geo.circle2d(0.16, 8), geo.spline([[-2.6, 0, -1.6], [-2.4, 0, -2.8], [-0.4, 0, -2.6], [0.2, 0, -1.6]], n: 8)).material("metal"))
        let stock = geo.extrude([[-6, 1.1], [-6, -1.4], [-14.5, -3.4], [-16.2, -3.4], [-16.2, 1.3]], 1.6, bevel: 0.3, z: -0.8)
        add(stock.rotate([90, 0, 0]).material("poly"))
    }
    bone("mag") {
        add(geo.sweep(geo.rounded_rect2d(0.9, 2.2, 0.25), geo.spline([[0, 0, 0], [0.4, 0, -3], [1.4, 0, -6]], n: 8)).material("tan"))
    }
    hand("right", parent: "gun", pos: [-8.0, -1.25, -3.3], rot: [90, 0, 0], material: "glove", segments: 8)
    hand("left", parent: "gun", pos: [9.5, 4.2, 1.55], rot: [0, 0, -60], material: "glove", segments: 8)
    bone("r_fore", parent: "r_hand", pos: [0, 0, 0])
    bone("r_fore") { add(geo.capsule([-12, 0, 0], [-0.5, 0, 0], 1.6, radius2: 1.35, segments: 10).material("glove"))
                     add(geo.tube([-14, 0, 0], 2.4, 1.6, 9, axis: "x", segments: 12, bevel: 0.4).material("sleeve")) }
    bone("l_fore", parent: "l_hand", pos: [0, 0, 0])
    bone("l_fore") { add(geo.capsule([-12, 0, 0], [-0.5, 0, 0], 1.6, radius2: 1.35, segments: 10).material("glove"))
                     add(geo.tube([-14, 0, 0], 2.4, 1.6, 9, axis: "x", segments: 12, bevel: 0.4).material("sleeve")) }

    attachment("muzzle", bone: "gun", pos: [23.2, 0, 0.3])
    game_weapon("weapon_ak47")                                // generated xmod plugin shows this model for the AK-47
    fx("xg_rifle_flash", attachment: 0, on: "attack", scale: 0.5)   // writes build/models/v_xrifle_xmod.lua

    fn hold(f) { hand_pose(f, "right", "trigger"); hand_pose(f, "left", "grip") }
    fn shoot(name) {
        sequence(name, fps: 30) {
            hold(0)
            key(0, "gun", pos: [11, -4.5, -6.2], rot: [0, 0, 0])
            key(2, "gun", pos: [9.8, -4.5, -5.9], rot: [0, -3, 0.5], ease: "out")
            key(10, "gun", pos: [11, -4.5, -6.2], rot: [0, 0, 0], ease: "smooth")
            event(0, 5001, "30")
        }
    }
    sequence("idle", fps: 10, loop: true, interp: "spline") {
        hold(0)
        key(0, "gun", pos: [11, -4.5, -6.2]); key(15, "gun", pos: [11, -4.5, -6.45]); key(30, "gun", pos: [11, -4.5, -6.2])
    }
    sequence("reload", fps: 30) {
        hold(0)
        key(0, "gun", rot: [0, 0, 0]); key(12, "gun", rot: [-25, 8, 0], ease: "smooth"); key(70, "gun", rot: [-25, 8, 0]); key(85, "gun", rot: [0, 0, 0], ease: "smooth")
        key(0, "mag", pos: [1.6, 0, -1.6]); key(18, "mag", pos: [1.6, 0, -1.6]); key(28, "mag", pos: [1.0, 0, -12], ease: "in")
        key(50, "mag", pos: [1.0, 0, -12]); key(62, "mag", pos: [1.6, 0, -1.6], ease: "out")
        hand_pose(20, "left", "grip"); hand_pose(26, "left", "open"); hand_pose(56, "left", "open"); hand_pose(64, "left", "grip")
        event(20, 5004, "weapons/ak47_clipout.wav"); event(60, 5004, "weapons/ak47_clipin.wav")
    }
    sequence("draw", fps: 30) {
        hold(0)
        key(0, "gun", pos: [8, -4.5, -18], rot: [-40, 0, 0]); key(16, "gun", pos: [11, -4.5, -6.2], rot: [0, 0, 0], ease: "out")
    }
    shoot("shoot1"); shoot("shoot2"); shoot("shoot3")
}
```

### 18.3 Glowing rune prop (custom material function + glow + sprite aura)
```js
// w_xrune_stone.xgs - stone with glowing carved ring, plus an aura sprite for env_sprite
sprite("xg_rune_aura", 64, effect: "glow", color: [90, 200, 255], frames: 8)

model("w_xrune_stone", bake_size: 256) {
    material("stone", "stone")
    material("rune", "glow", color: [90, 210, 255])
    let rock = geo.sphere([0, 0, 12], 12, segments: 24, rings: 14, scale: [1, 0.8, 1.2]).displace(1.5, scale: 6, seed: 3)
    let groove = geo.torus([0, 0, 13], 10.5, 0.9, segments: 40, sides: 8).rotate([90, 0, 0], pivot: [0, 0, 13])
    add((rock - groove).material("stone"))
    add(geo.torus([0, 0, 13], 10.5, 0.55, segments: 40, sides: 8).rotate([90, 0, 0], pivot: [0, 0, 13]).material("rune"))
    sequence("idle", loop: true) { }
}
```

### 18.4 Small modern map with a custom sky
```js
// de_xmod_valley.xgs - xmodgen build de_xmod_valley.xgs --preview --install
import "textures"
import "prefabs"
seed(7)

map("de_xmod_valley") {
    xg_textures()
    texture("XV_LAMP", 16, 16) { fill([255, 236, 190]); border(1, [210, 190, 150]) }
    texture("XV_ROCK", 64, 64) { clouds([95, 88, 80], [140, 130, 118], scale: 6); noise(10) }

    sky("xv_sunset", size: 256, top: [35, 50, 110], horizon: [255, 165, 100], ground: [50, 40, 45],
        sun: [30, 7], sun_color: [255, 210, 140], clouds: 0.45, cloud_color: [255, 200, 170],
        mountains: 0.9, mountain_color: [60, 50, 70], seed: 11)
    sun(angles: [-25, 210, 0], brightness: 210, color: [255, 205, 160], ambient: [70, 60, 75])

    hollow([-1300, -1300, -300], [1300, 1300, 1000], thickness: 32, tex: "SKY", floor: "XG_DIRT")
    terrain([-1280, -1280, 0], [2560, 2560], cells: [20, 20], base: -260, tex: "XG_GRASS", cliff: "XV_ROCK",
            cliff_slope: 0.8, noise: 45, seed: 5,
            height: fn(x, y) {
                let dx = abs(x - 1280) / 1280
                let dy = abs(y - 1280) / 1280
                return smoothstep(0.5, 1.0, max(dx, dy)) * 380 - 70
            })

    group(tex: "XG_CONCRETE") {
        bevel_box([-260, -260, -24], [260, 260, 8], bevel: 6)
        bevel_box([-260, 180, 8], [-60, 212, 120], bevel: 4)
        bevel_box([60, 180, 8], [260, 212, 120], bevel: 4)
        bevel_box([-260, -212, 8], [-228, 60, 96], bevel: 4)
    }
    crate_stack([150, -120, 8], rows: 2, size: 56)
    crate([-150, 40, 8], size: 64)
    bevel_box([-8, -8, 8], [8, 8, 190], bevel: 3, tex: "XG_METAL")
    bevel_box([-14, -14, 190], [14, 14, 202], bevel: 3, tex: "XV_LAMP")
    texlight("XV_LAMP", color: [255, 225, 170], brightness: 260)
    env_sprite([0, 0, 214], "sprites/xv_glow.spr", scale: 0.6, mode: "additive", color: [255, 200, 140])
    bombsite([-250, -200, 8], [250, 170, 140])

    for i in range(10) {
        let a = i * 36 + randint(-10, 10)
        let r = randint(560, 820)
        rock([cos(a) * r, sin(a) * r, -10], size: randint(70, 140), seed: i + 3, tex: "XV_ROCK")
    }
    spawn_grid("t", [-700, 0, 120], count: 10, spacing: 56)
    spawn_grid("ct", [700, 0, 120], count: 10, spacing: 56, angle: 180)
    buyzone([-900, -300, -100], [-500, 300, 400], team: "t")
    buyzone([500, -300, -100], [900, 300, 400], team: "ct")
}
sprite("xv_glow", 64, effect: "glow", color: [255, 190, 120])
```

### 18.5 A big Zombie Plague map
The repository contains `examples/maps/zm_hollowmire.xgs` (about 600 lines): a 6144 x 5120 cursed town
under a blood moon - church with bell tower and altar, plague graveyard with mausoleum and open graves,
town with shops, clinic, bus depot and barricades, a farm with barn, silo and corn field, story texts
(`trigger_multiple` + `game_text`), generated prop models, fire/candle sprites, texture lights and a bloody
signature on the church wall. Read it as the reference for large maps: area constants, helper functions
(`tombstone`, `dead_tree`, `car`, `fence`), `detail()` blocks and masked textures.

### 18.6 Sprites and a night sky on their own
```js
// fx_pack.xgs - sprites + sky only (no model/map needed)
sprite("xg_fire_glow", 64, effect: "glow", color: [255, 150, 60], frames: 6)
sprite("xg_shock", 128, effect: "ring", color: [120, 200, 255], frames: 10, type: "oriented")
sprite("xg_puff", 64, effect: "smoke", frames: 6, format: "indexalpha")
sprite("xg_logo", 64, 64, format: "alphatest") {
    frame() { circle(32, 32, 28, [40, 120, 220]); text(18, 28, "XG", "white", scale: 2) }
}
sky("xg_night", size: 256, top: [5, 8, 25], horizon: [40, 50, 90], ground: [10, 10, 15], stars: 0.8,
    moon: [120, 35], clouds: 0.2, cloud_color: [70, 80, 110], mountains: 0.6, mountain_color: [15, 15, 25])
```

---

## 19. Final checklist (check before answering)
- [ ] every `{` closed; one statement per line or `;`; block calls without arguments use `()`
- [ ] vectors have 3 numbers (2 for 2D outlines); outlines joined with `concat`
- [ ] meshes are `add()`ed and have a `.material()` (declared with `material()`) or `tex:`
- [ ] models: bones parent-first, hands posed in every sequence, CS sequence order for `v_` models,
      attachment at the muzzle, triangle count reasonable, v_ object 10-20 units in front of the eye
- [ ] plugins are **xmod** (Lua) plugins - never AMX Mod X
- [ ] maps: sealed shell, spawns above the ground, lights / sun + SKY, buy zones and bomb sites for de_
- [ ] sprites at top level; sky sizes 64/128/256/512; sky sun matches `sun()`
- [ ] only functions and options from this file; say clearly when something is impossible (section 15)
