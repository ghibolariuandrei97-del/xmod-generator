# xmod Generator - complete skill file for AI assistants

> Give this file to an AI (ChatGPT, Claude, ...) together with your request.
> It contains everything needed to write correct **xmod Generator** scripts (`.xgs`) that
> build Counter-Strike 1.6 / GoldSrc **models (.mdl)** and **maps (.bsp)**.
> Version 1.1.0. Repository: https://github.com/ghibolariuandrei97-del/xmod-generator

---

## 0. How to answer requests (rules for the AI)

1. Output **one complete `.xgs` file** in a code block (unless asked for several). Start it with a
   `//` comment saying what it builds and how to build it (`xmodgen build file.xgs --preview`).
2. Use **only** functions listed in this file. Do not invent functions or options - unknown named
   options produce warnings and are ignored.
3. One statement per line, or separate with `;`. A statement ending in `}` may be followed by
   another statement on the same line.
4. Coordinates: **X forward, Y left, Z up**, 1 unit ~ 1 inch, angles in **degrees**.
5. Maps must be **sealed** (wrap everything in `hollow()` / `outdoor()`), have spawns at
   `floor + 37`, lights (`light()` / `sun()` with `SKY` ceiling), and texture names <= 15 chars with
   sizes that are multiples of 16.
6. Models need at least one texture (or a grey default is used) and at least one sequence
   (an `idle` is added if none). Counter-Strike view models must keep the **sequence order** the
   weapon code expects (section 6.6).
7. Prefer loops, functions and the libraries (`import "prefabs"`, `import "textures"`,
   `import "modelkit"`) over copy-pasted code.
8. After the script, add 2-4 lines: what to tweak, and how to preview
   (`xmodgen preview build/models/name.mdl --seq name --frame n`).

---

## 1. Command line

```
xmodgen build file.xgs [--preview] [-p fast|normal|final|nolight] [--no-bsp] [--install] [--smd] [--only NAME...] [--force]
xmodgen check file.xgs          # run + validate, write nothing
xmodgen run file.xgs            # just run (prints)
xmodgen inspect file.mdl|.bsp|.wad [--extract DIR]
xmodgen preview file.mdl|.bsp|.xgs [--seq NAME|N] [--frame N] [--skin N] [--body N] [--size PX]
xmodgen new map|model|weapon NAME
xmodgen map2xgs file.map        # convert a map to a script
xmodgen doctor | init | docs | repl
```

Outputs go to `build/` next to the script: `build/models/<name>.mdl`, `build/maps/<name>.map`,
`.wad`, `.bsp`, previews `*_preview.png`, SMD sources in `build/src/`.
Config `xmodgen.cfg`: `[paths] tools=` (VHLT folder with hlcsg/hlbsp/hlvis/hlrad), `cstrike=`, `valve=`,
`wad_dirs=`; `[build] profile=, install=, output=, threads=`; `[compilers] hlrad=` extra args.

---

## 2. The XGS language

```js
// comments: //, #, /* */
let x = 10                // variable (block scoped)
const SIZE = 64           // constant
x += 5                    // = += -= *= /= %= **=
let a, b = [1, 2]         // unpack

fn area(w, h = w) { return w * h }       // defaults may use earlier params
area(3); area(3, 4); area(w: 2, h: 5)    // positional / named
fn total(...nums) { return sum(nums) }   // rest params
let dbl = fn(v) => v * 2                 // lambda
fn wrap(pos, body) { translate(pos) { body() } }   // 'body' param receives a trailing block
wrap([0, 0, 64]) { box([0,0,0], [8,8,8]) }

if c { } elif d { } else { }
for i in range(10) { }        // 0..9 ; range(a, b, step)
for i, v in list { }          // index, value
for k, v in dict { }
for i in 5 { }                // 0..4
while cond { }   repeat 3 { }   repeat 3 as i { }   break   continue

import "prefabs"              // include lib/prefabs.xgs (globals)
import "parts" as P           // module: P.fn()
```

Types: number, string (`"..."`, `'...'`, `"""multi-line"""`, `r"raw\path"`, interpolation
`"n=${n+1}"`), bool, `nil`, list `[1,2]`, dict `{a: 1, "b c": 2}`, function.
Falsy: `nil false 0 "" [] {}`.

Operators (low->high): `?:`, `or ||`, `and &&`, `not !`, `== != < > <= >= in not in`,
`..` (join lists/strings), `+ -`, `* / %`, unary `-`, `**`, then call/index/slice/member.
`+` with a string converts the other side to text.

**Vectors** are lists: `[1,2,3] + [1,1,1]`, `v * 2`, `v - 1`, `-v`, `v.x v.y v.z` (assignable).

List methods: `push pop insert remove index contains len join map filter each reduce sort reverse
copy slice extend clear first last sum`. String: `upper lower len trim split contains startswith
endswith replace find slice repeat pad lpad`. Dict: `keys values items has get remove len copy merge`.

Blocks marked `text` below are signature listings (`[..]` means "your values"); blocks marked `js` are runnable.

Object blocks: `model()`, `map()`, `texture()`, `sequence()`, `entity()` ... take `{ }`.
Inside, `.prop = value` sets a property of the innermost object and `.prop` reads it.

### Core functions
`print warn error assert type str num int bool len format`
math (degrees): `sin cos tan asin acos atan atan2 sqrt abs floor ceil round(v, step) snap(v, grid)
pow exp log sign rad deg frac min max sum clamp lerp smoothstep map_range` ; constants `pi`, `PI`, `inf`
random: `seed(n) random() randf(a,b) randint(a,b) choice(list) shuffle(list)`
vectors: `vec(x,y,z) dot cross length distance normalize rotate_point(v, [rx,ry,rz], pivot) polar(r, deg, z)`
lists: `range linspace list(n, v) push pop concat keys values has get map(list, fn) filter reverse
sorted join split upper lower zip copy call defined("name")` ; `help("name")`

---

## 3. Shared: transforms and colors

Transforms wrap any shapes/brushes (nesting multiplies them):
```text
translate([x,y,z]) { }
rotate([x,y,z], pivot: [..]) { }        // X then Y then Z; Z = yaw; +Y tips +X down
scale(s or [sx,sy,sz], pivot: [..]) { }
transform(pos:, rot:, scale:) { }       // scale, rotate, then move
mirror("x"|"y"|"z", at: 0, keep: true) { }   // block + mirrored copy
array(count, [dx,dy,dz]) { }           // copies offset further each time
repeat_around(count, center: [..], axis: "z") { }
```

Colors: `[r,g,b]`, `[r,g,b,a]`, `"#rrggbb"`, `"#rgb"`, gray number, or names: black white red green
blue yellow orange purple pink brown gray darkgray lightgray cyan magenta sand concrete steel rust
wood darkwood grass dirt brick mortar gold silver skin olive navy khaki clear.
Helpers: `rgb(r,g,b,a)`, `hex("#..")`, `mix(c1, c2, t)`.

---

## 4. Textures (models and maps)

```text
texture("NAME", w, h) { ops }                       // painted
texture("NAME", file: "img.png", w?, h?) { ops }   // loaded (PNG/BMP/TGA), optional resize
texture("glass", 64, 64, masked: true) { }         // model flags: masked chrome fullbright additive flatshade nomips
```
Declared inside `model()` -> model texture; inside `map()` -> goes into `<map>.wad`; at top level ->
global, usable by name from any model.

Painting ops (pixel (0,0) = top-left):
`fill(c)` `rect(x,y,w,h,c, filled:, width:)` `border(width, c)` `circle(cx,cy,r,c, filled:, width:)`
`line(x0,y0,x1,y1,c, width:)` `gradient(c1,c2, dir: "v"|"h"|"diag"|"radial")` `checker(size,c1,c2)`
`stripes(width,c1,c2, dir:)` `grid(spacing,c, width:, offset:)` `noise(amount, seed:, color:)`
`clouds(c1,c2, scale:4, octaves:4, seed:, mix:1, contrast:1)`
`bricks(w:32,h:16, mortar:2, color:"brick", mortar_color:"mortar", variation:18, seed:, offset:0.5, bevel:true)`
`tiles(size:32, grout:2, color:, grout_color:, variation:)` `planks(width:16, color:"wood", variation:, vertical:true, seam_color:, grain:true)`
`metal(color:"steel", streaks:18, dir:"h")` `rivets(spacing, radius, color, margin:)` `scratches(count, color, length:12)`
`grime(color, amount:0.5, scale:4)` `camo([colors], scale:3)` `bevel(width:2, light:40, dark:40)`
`text(x,y,"TXT",color, scale:1, spacing:1)` `text_width("TXT", scale:)` `paste("file.png"|"TEX", x:,y:,w:,h:, alpha:)`
`blur(r)` `tint(c, amount)` `multiply(c)` `brightness(f)` `contrast(f)` `grayscale()` `invert()`
`flip_texture(horizontal:)` `symmetry(horizontal:)` `pixel(x,y,c)` `getpixel(x,y)`
`shader(fn(x, y, color) => color)` `noise2d(u, v, scale:, octaves:, seed:)` (0..1, tileable).
Props inside: `.width .height .name`, `.masked = true` etc.

Rules: map textures names <= 15 chars, sizes multiple of 16 (<=512); `{NAME` transparent where alpha<128
or pure blue `[0,0,255]`. Model textures any size (<=512 recommended), `masked` uses the same rule.
All textures become 256-color automatically.

---

## 5. Models

### 5.1 Structure
```text
model("name") {                       // "v_x", "w_x", "p_x", "folder/sub/name" -> build/models/...
    .eye = [0, 0, 64]                 // props: eye flags cbox hull autohitbox output texture bone smd
    texture(...) { }
    bone("root")                      // first bone; auto-created if none
    bone("arm", parent: "root", pos: [x,y,z], rot: [x,y,z])   // pos/rot relative to parent (bind pose)
    bone("arm") { shapes }            // shapes in the bone's LOCAL space, moving with it
    mesh(tex: "skin", bone: "arm") { shapes }   // model-space shapes assigned to a texture/bone
    body("helmet") { submodel("on") { shapes } submodel("off") { } }   // pev->body
    skinfamily({"skin": "skin_red"})  // pev->skin = 1 swaps textures
    attachment("muzzle", bone: "gun", pos: [x,y,z])   // model-space position
    hitgroup("head", "head")          // auto hitbox group: generic head chest stomach leftarm rightarm leftleg rightleg
    hitbox("chest", "chest", min: [..], max: [..])   // manual, bone space (disables auto hitboxes)
    controller(0, "turret", type: "ZR", start: -180, end: 180, loop: false)
    sequence("idle", loop: true) { }
}
```
Bones: declare parent first, <= 128, names <= 31 chars. A bone declared inside a bone block defaults
to that bone as parent. Read-only props: `.name .bones .textures .triangles`.

### 5.2 Shapes (all accept `tex:`, `bone:`, `uv: [u0,v0,u1,v1]`, `uvpx: [x0,y0,x1,y1]`, `double: true`, `flip: true`)
| shape | signature |
|-------|-----------|
| box | `box(min, max, faces: {top/bottom/front/back/left/right: [uv rect]}, only: [faces], tile: units)` |
| cube | `cube(center, size)` |
| cylinder | `cylinder(base, radius, height, segments: 12, radius2:, caps: true, axis: "z"|"x"|"y", smooth: true, angle: 360, start: 0, cap_uv:)` |
| cone | `cone(base, radius, height, segments: 12, axis:)` |
| sphere | `sphere(center, radius, segments: 12, rings: 8, scale: [sx,sy,sz], smooth:)` |
| hemisphere | `hemisphere(center, radius, segments: 12, rings: 4, scale:)` |
| torus | `torus(center, radius, thickness, segments: 16, sides: 8)` |
| tube | `tube(base, outer, inner, height, segments: 12, axis:)` |
| wedge | `wedge(min, max)` (high at -X) |
| extrude | `extrude([[x,y],...], z0, z1, caps: true)` (XY outline; rotate to stand it up) |
| lathe | `lathe([[radius, z],...], segments: 12, axis:, base:, smooth:)` |
| plane | `plane(center, width, height, axis: "z")` |
| quad / triangle / polygon | `quad(a,b,c,d)`, `triangle(a,b,c, uvs: [[u,v]x3])`, `polygon([[x,y,z]...])` CCW from the front |
Box faces: top +Z, bottom -Z, front +X, back -X, left +Y, right -Y. UV v=0 is the TOP of the image.
`cylinder`/`cone` along X: `axis: "x"` (base = start point). Default texture = first declared.

### 5.3 Animation
```text
sequence("name", fps: 30, frames: n, loop: false, activity: "ACT_IDLE", actweight: 1,
         motion: [dx,dy,dz], motiontype: "LX LY", blend: "XR", blendstart: -45, blendend: 45, smd: "file.smd") {
    key(frame, "bone", pos: [x,y,z], rot: [x,y,z], ease: "linear"|"smooth"|"step"|"in"|"out", relative: false)
    pose(frame, {bone1: {rot: [..]}, bone2: {pos: [..]}}, ease:)
    event(frame, id, "options")
    blend(i) { key(...) }       // keys for blend i of a blended sequence
    .fps .loop .frames .activity .actweight .motion .motiontype .nextseq
}
```
- Length = last key/event frame + 1 unless `frames:`. Bones without keys stay in bind pose.
  pos and rot tracks are independent. `relative: true` adds to the bind pose.
- Events: 5001 muzzle flash (attachment 0, options e.g. "10"), 5011/5021/5031 flash at attachment
  1/2/3, 5004 client sound ("weapons/x.wav"), 1004 server sound, 5002 sparks.
- Activities: ACT_IDLE ACT_WALK ACT_RUN ACT_RANGE_ATTACK1 ACT_MELEE_ATTACK1 ACT_RELOAD ACT_DIESIMPLE
  ACT_DIEBACKWARD ACT_DIEFORWARD ACT_FLINCH_HEAD ... (HL activity.h names).
- Generate motion with loops: `for f in range(31) { key(f, "fan", rot: [0, 0, f * 12]) }`.

### 5.4 Import / export
`import_smd("ref.smd", scale: 1)` (bones merged by name; materials -> textures; BMP/PNG next to it is loaded),
`import_obj("m.obj", up: "y", scale: 1, tex: "skin")`, `sequence("run", smd: "run.smd")`.
`--smd` / `.smd = true` writes SMDs + BMPs + .qc for Valve's studiomdl.

### 5.5 Conventions
- **v_ (view model)**: origin = eye. Visible area roughly X 5..30, Y -2..-14 (right side is -Y),
  Z -4..-20. Arms come from below/behind. Muzzle attachment at the barrel tip.
- **p_**: CS merges bones by name with the player skeleton (e.g. "Bip01 R Hand").
- **w_**: lying on the ground, origin at the floor.
- Limits: 2048 verts per submodel, 20000 tris per mesh, 128 bones, 100 textures, 32 body parts.
  Budgets: weapons 1000-2500 tris, players <= 3000.

### 5.6 Counter-Strike view model sequence ORDER (played by index)
- knife: idle, slash1, slash2, draw, stab, stab_miss, midslash1, midslash2
- ak47: idle, reload, draw, shoot1, shoot2, shoot3
- m4a1: idle, shoot1, shoot2, shoot3, reload, draw, add_silencer, idle_unsil, shoot1_unsil, shoot2_unsil, shoot3_unsil, reload_unsil, draw_unsil, detach_silencer
- deagle: idle1, shoot1, shoot2, shoot_empty, reload, draw
- awp: idle, shoot1, shoot2, shoot3, reload, draw
- hegrenade/flashbang/smokegrenade: idle, pullpin, throw, draw
(others: ReGameDLL `weapons.h` enums). Names are free; only the order matters.

### 5.7 CS player models
Need ~100 named sequences with 9-way aim blends - build the body in script with the standard bone
names and import the animations with `sequence("ref_aim_ak47", smd: "...")`. NPCs/props are fully scriptable.

---

## 6. Maps

### 6.1 Structure
```text
map("de_name") {
    .sky = "desert"                         // skybox name (needs SKY faces)
    .wad = ["halflife.wad", "cstrike.wad"]  // found via script dir / cfg paths (default: these two)
    .tex = "XG_WALL"; .texscale = 1; .align = "world"   // brush defaults
    .anykey = value                         // worldspawn keys; .csg/.bsp/.vis/.rad = "extra args"
    texture("XG_WALL", 64, 64) { bricks() } // -> <map>.wad, embedded in the bsp
    ... brushes and entities ...
}
```

### 6.2 Brushes (all accept the texture options below)
Texture options: `tex:`, `top:`, `bottom:`, `sides:`, `north:` (+Y) `south:` (-Y) `east:` (+X)
`west:` (-X), `texscale: n|[u,v]`, `texshift: [u,v]`, `texrot: deg`, `align: "world"|"face"`.
`group(tex:, texscale:, texshift:, texrot:, align:) { }` sets defaults for many brushes.

| brush | signature |
|-------|-----------|
| box | `box(min, max)` (>= 1 unit thick) |
| cube | `cube(center, size)` |
| hollow | `hollow(min, max, thickness: 16, floor:, walls:, ceiling:, open: ["top","bottom","north","south","east","west"])` |
| cylinder | `cylinder(base, radius, height, sides: 12, radius2:, axis:)` (<= 64 sides) |
| cone | `cone(base, radius, height, sides: 12)` |
| pyramid | `pyramid(min, max)` |
| wedge / ramp | `wedge(min, max, dir: "+x"|"-x"|"+y"|"-y")` rises toward dir |
| sphere | `sphere(center, radius, segments: 12, rings: 6)` (segments*rings <= 160) |
| ring | `ring(center, inner, outer, height, segments: 16, start: 0, angle: 360)` |
| arch | `arch(center, width, height, thickness, depth, segments: 8, axis: "x"|"y")` |
| stairs | `stairs(start, steps: 8, width: 128, rise: 16, run: 24, dir: "+x", solid: true)` (start = min corner of first step) |
| spiral_stairs | `spiral_stairs(center, steps: 16, inner: 16, outer: 96, rise: 16, turn: 360, start: 0, pole: true)` |
| terrain | `terrain(min, [sx, sy], cells: [nx, ny], height: fn(x, y) => h or [[...]], base: z)` |
| brush | `brush([[normal, dist], ...])` or `brush(points: [[x,y,z]...])` (convex hull, <= 40 points) |

### 6.3 Entities
`entity("class", origin: [..], key: value...)` point; `entity("func_x", key: v) { brushes }` brush entity
(inside: `.key = value`, `origin_brush(center, size: 16)` for rotation centers).

Helpers:
`spawn_t(origin, angle:)` `spawn_ct(origin, angle:)` `spawn_grid("t"|"ct", center, count: 10, spacing: 64, angle:)`
`light(origin, brightness = 300, color = [255,255,240])` `spotlight(origin, [pitch,yaw,0], brightness:, cone:, cone2:, color:)`
`sun(origin?, angles: [-60, 45, 0], brightness: 250, color:, ambient: [r,g,b])`
`buyzone(min, max, team: "t"|"ct"|"all")` `bombsite(min, max)` `hostage(origin, angle:)` `rescue_zone(min, max)`
`vip_zone(min, max)` `escape_zone(min, max)` `armoury(origin, item: "ak47", count: 1)`
(items: mp5 tmp p90 mac10 ak47 sg552 m4a1 aug scout g3sg1 awp m3 xm1014 m249 flashbang hegrenade kevlar assaultsuit smokegrenade)
`ladder(min, max)` `water(min, max, tex: "!WATERBLUE", waves: 0)` `hurt_zone(min, max, damage: 10)`
`teleport(min, max, dest: [..], angle:, name:)` `trigger("classname", min, max, key: v...)`
`prop(origin, model: "models/x.mdl", angles:, sequence:, scale:, classname:)` `sound(origin, "file.wav", volume: 10, radius: "small"|"medium"|"large"|"everywhere")`
`map_params(origin?, buying: "all"|"ct"|"t"|"none", bomb_radius: 500)`
Vectors become `"x y z"`, numbers become text.

### 6.4 Map rules (the checker enforces these)
- Sealed: no path from any entity to the void (reported as LEAK with the hole position).
- Spawn origin = floor top + 37; 32x32x72 box must not touch brushes. 16+ spawns per team for public servers.
- Need lights; `sun()` needs `SKY` ceiling faces. Stairs rise <= 18. Stay within +/-4096.
- Brush entities need brushes. Texture names must exist in the WADs or be generated.
- Special textures: SKY, AAATRIGGER, CLIP, NULL, ORIGIN, HINT, SKIP, `!water`, `{transparent` (placeholders are generated if missing).

### 6.5 Compiling
The built-in compiler makes the .bsp (no tools needed): profile fast = no shadows, normal/final = shadows.
GoldSrc lightmap budget ~1M pixels: on huge floors/walls/terrain add `texscale: 2` (or 4) - required for
maps bigger than ~4000x4000. No VIS (keep maps reasonable). If VHLT .exe files are in `tools/`, they are used
instead (profiles fast/normal/final/nolight map to hlvis/hlrad options).

---

## 7. Libraries

`import "textures"`:
- `xg_textures(size = 64)` defines XG_BRICK XG_BRICK_OLD XG_CONCRETE XG_PLASTER XG_SAND XG_DIRT XG_GRASS XG_TILE
  XG_WOOD XG_METAL XG_RUST XG_CRATE XG_GRATE XG_HAZARD XG_DOOR (64x128) XG_LIGHT (16x16)
- `xg_sign(name, label, bg = [30,70,140], fg = "white")` 64x64 sign with big text

`import "prefabs"` (maps; pos = bottom center):
`crate(pos, size = 64, tex = "XG_CRATE")`, `crate_stack(pos, rows = 3, size = 64, tex)`,
`pillar(base, radius = 24, height = 192, tex = "XG_CONCRETE", trim = "XG_METAL")`,
`door_wall(min, max, door_w = 64, door_h = 112, door_at = nil, axis = "x", tex)`,
`window_wall(min, max, win_w = 96, win_h = 64, sill = 48, axis = "x", tex)`,
`railing(a, b, height = 40, post_every = 64, tex)`, `tower(base, size = 128, height = 192, tex, leg_tex)`,
`lamp(pos, brightness = 250, color)` (pos = ceiling point), `room(min, max, floor, walls, ceiling, lamps = 1, brightness = 220)`,
`outdoor(min, max, ground = "XG_SAND", walls = "XG_PLASTER", sun_angles)` (32-thick shell, floor top = min.z + 32)

`import "modelkit"` (models):
`beam(a, b, w = 2, h = 2, tex)` box between points, `rod(a, b, r = 1, segments = 8, tex)`,
`gun_barrel(start, length, r = 0.8, tex)`, `gun_scope(pos, length = 12, r = 1.4, tex)`,
`gun_mag(pos, w, d, h, curve = 15, tex)`, `gun_rail(start, length, tex)`,
`xg_human_texture(name = "xg_human", shirt, pants, skin, boots)` 128x128 atlas,
`xg_humanoid(tex = "xg_human")` 17 bones: pelvis spine chest neck head l_/r_upperarm forearm hand thigh calf foot,
`xg_hitgroups()`, `xg_idle(name, frames = 40)`, `xg_walk(name, frames = 24, swing = 28, speed = 120, fps = 30)`,
`xg_die(name, frames = 20)`. Atlas UV consts: UV_SHIRT UV_PANTS UV_SKIN UV_FACE UV_BOOTS.

---

## 8. Common errors -> fixes

| message | fix |
|---------|-----|
| `unexpected 'x' after statement` | put statements on separate lines or use `;` |
| `must be used inside model() or map()` | shapes/entities need the right block around them |
| `'max' must be a 3-number vector` | pass `[x, y, z]` |
| `unknown texture 'x'` | declare `texture("x", w, h) { }` before using it (models) |
| `map textures must have sizes that are multiples of 16` | use 16/32/64/128... |
| `brush is thinner than 1 unit` / `no volume` | min must be < max on every axis |
| `LEAK ... near [x, y, z]` | close the hole near that point (missing wall/ceiling) |
| `spawn ... overlaps a brush` | raise spawn to floor + 37 or move it away from walls |
| `submodel has N vertices (max 2048)` | split the mesh into more `body()`/`submodel()` parts or lower segments |
| `unknown option 'x'` (warning) | misspelled named argument - it was ignored |

---

## 9. Complete examples

### 9.1 World prop with animation, skins and body group
```js
// w_xcrate.xgs - xmodgen build w_xcrate.xgs --preview
model("w_xcrate") {
    fn skin(name, wood) { texture(name, 64, 64) { planks(16, color: wood); border(4, "darkwood") } }
    skin("crate", "wood"); skin("crate_red", [140, 50, 40])
    bone("root")
    bone("lid", pos: [-16, 0, 32])                 // hinge at the back edge
    box([-16, -16, 0], [16, 16, 30], tex: "crate")
    bone("lid") { box([0, -16.5, -2], [32.5, 16.5, 3], tex: "crate") }
    skinfamily({"crate": "crate_red"})
    sequence("idle", loop: true) { }
    sequence("open", fps: 20) {
        key(0, "lid", rot: [0, 0, 0])
        key(12, "lid", rot: [0, -105, 0], ease: "out")
        event(0, 1004, "doors/doorstop1.wav")
    }
}
```

### 9.2 View model (pistol style)
```js
model("v_xpistol") {
    texture("gun", 128, 64) { metal("steel"); grime([40, 40, 40], amount: 0.3) }
    texture("hand", 64, 64) { fill([60, 70, 50]); rect(0, 40, 64, 24, "skin") }
    bone("root")
    bone("gun", pos: [16, -6, -9])
    bone("slide", parent: "gun", pos: [0, 0, 2])
    bone("gun") {
        box([-2, -1.5, -6], [9, 1.5, 0], tex: "gun")
        cylinder([9, 0, 1], 0.8, 5, axis: "x", segments: 8, tex: "gun")
        box([-5, -2.5, -9], [2, 2.5, -3], tex: "hand", uv: [0, 0.6, 1, 1])
    }
    bone("slide") { box([-3, -1.6, -1], [11, 1.6, 1.5], tex: "gun") }
    attachment("muzzle", bone: "gun", pos: [30, -6, -8])
    // deagle order: idle1, shoot1, shoot2, shoot_empty, reload, draw
    sequence("idle1", fps: 10, loop: true) { }
    fn shot(name) {
        sequence(name, fps: 30) {
            key(0, "slide", pos: [0, 0, 2]); key(2, "slide", pos: [-3, 0, 2]); key(6, "slide", pos: [0, 0, 2])
            key(0, "gun", rot: [0, 0, 0]); key(2, "gun", rot: [0, -8, 0]); key(12, "gun", rot: [0, 0, 0], ease: "smooth")
            event(0, 5001, "10")
        }
    }
    shot("shoot1"); shot("shoot2"); shot("shoot_empty")
    sequence("reload", fps: 30) {
        key(0, "gun", rot: [0, 0, 0]); key(10, "gun", rot: [30, -20, 0], ease: "out"); key(40, "gun", rot: [0, 0, 0], ease: "smooth")
        event(15, 5004, "weapons/de_clipout.wav"); event(28, 5004, "weapons/de_clipin.wav")
    }
    sequence("draw", fps: 30) {
        key(0, "gun", pos: [16, -6, -30], rot: [0, 40, 0]); key(15, "gun", pos: [16, -6, -9], rot: [0, 0, 0], ease: "out")
    }
}
```

### 9.3 NPC with the model kit
```js
import "modelkit"
model("x_guard") {
    .eye = [0, 0, 64]
    xg_human_texture("xg_human", shirt: [40, 50, 90])
    xg_humanoid("xg_human")
    xg_hitgroups()
    xg_idle("idle"); xg_walk("walk", speed: 110); xg_die("die")
}
```

### 9.4 Bomb defusal map
```js
import "textures"
import "prefabs"
const F = 32                                    // outdoor() floor top
map("de_xsmall") {
    .sky = "desert"
    xg_textures()
    outdoor([-1024, -768, 0], [1024, 768, 448], ground: "XG_SAND", walls: "XG_PLASTER")
    group(tex: "XG_PLASTER") {
        box([-300, 150, F], [300, 500, 300], top: "XG_CONCRETE")
        box([-300, -500, F], [300, -150, 300], top: "XG_CONCRETE")
    }
    door_wall([-16, -150, F], [16, 150, 220], door_w: 96, door_h: 128, axis: "y", tex: "XG_BRICK")
    bombsite([600, 300, F], [950, 700, F + 128]); crate_stack([780, 500, F], rows: 2)
    bombsite([600, -700, F], [950, -300, F + 128]); crate([800, -500, F]); crate([800, -500, F + 64], size: 48)
    spawn_grid("t", [-880, 0, F + 37], count: 16, spacing: 56)
    spawn_grid("ct", [860, 0, F + 37], count: 16, spacing: 56, angle: 180)
    buyzone([-1000, -300, F], [-700, 300, F + 128], team: "t")
    buyzone([700, -250, F], [1000, 250, F + 128], team: "ct")
    map_params(buying: "all")
}
```

### 9.5 Procedural texture with a shader
```js
texture("XG_RINGS", 64, 64) {
    shader(fn(x, y, c) {
        let d = sqrt((x - 32) ** 2 + (y - 32) ** 2)
        return mix([40, 40, 60], [200, 180, 90], (sin(d * 20) + 1) / 2)
    })
}
```

---

## 10. Checklist before answering
- [ ] every `{` closed; one statement per line or `;`
- [ ] vectors have 3 numbers (2 for extrude/lathe points)
- [ ] textures declared before use; map texture names <= 15 chars, sizes multiple of 16
- [ ] models: bones parent-first, at least one sequence, CS sequence order for v_ models
- [ ] maps: sealed shell, spawns at floor + 37, lights/sun + SKY, buy zones/bomb sites for de_ maps
- [ ] only functions and options from this file
