# Making models (.mdl)

xmod Generator writes GoldSrc studio models (`IDST` version 10) **directly** - no
studiomdl needed. The output is checked by reading it back exactly like the engine
does (bones, animation decoding, triangle strips) before it is saved.

```js
model("w_mything") {          // output: build/models/w_mything.mdl
    texture("skin", 64, 64) { fill("steel"); noise(10) }
    box([-8, -8, 0], [8, 8, 16])
    sequence("idle", loop: true) { }
}
```

Names may contain folders: `model("player/xguy/xguy")` writes `models/player/xguy/xguy.mdl`.

## Coordinates and units

- **X = forward, Y = left, Z = up.** 1 unit is about 1 inch. A player is 72 units tall
  (32 wide), a crate is usually 32-64 units.
- Rotations are `[x, y, z]` in degrees, applied X (roll) then Y (pitch) then Z (yaw),
  exactly like the engine (`AngleMatrix`). Positive Y rotation tips +X *down*.
- Triangles are counter-clockwise when seen from outside. All shapes already do this;
  only `quad`, `triangle` and `polygon` need you to give points in that order.

| prefix | what | origin / orientation |
|--------|------|----------------------|
| `v_` | first person view model | origin = the player's eye. X forward, Y left, Z up. Hands + weapon usually 5..30 forward, -5..-12 right (negative Y), -5..-20 down |
| `p_` | weapon in other players' hands | CS merges its bones with the player's skeleton by **bone name** (e.g. "Bip01 R Hand") |
| `w_` | weapon/item lying on the ground | origin on the floor, lying flat |
| props | anything placed in maps (`prop()` in a map script) | origin at the bottom center |

## Textures

```text
texture("name", width, height, flags...) { painting ops }
texture("name", file: "art/skin.png")          // PNG (non-interlaced), BMP or TGA, any colors
texture("glass", 64, 64, masked: true) { ... } // index 255 / alpha < 128 = see-through
```

- Textures are converted to 8-bit (256 colors) automatically (median-cut palette).
- Widths that are not multiples of 4 are resized (studiomdl does the same). Keep sizes <= 512.
- Flags: `masked` (cut-out transparency), `chrome` (environment reflection), `fullbright`
  (ignores lighting), `additive` (glow), `flatshade`, `nomips`. Use as `masked: true` or
  `flags: ["chrome", "fullbright"]`, or `.chrome = true` inside the block.
- Painting operations are listed in [TEXTURES.md](TEXTURES.md).
- A `texture()` declared outside any model/map is global: any model can use it by name.

## Shapes

Every shape takes `tex:` (texture), `bone:` (bone), `uv:` and `uvpx:` (texture region) plus
its own options. Without `tex:` the mesh/model default is used (first declared texture, or a
grey checker `xg_default`).

| shape | call |
|-------|------|
| box | `box(min, max, faces: {top: [u0,v0,u1,v1], ...}, only: ["top", "front"])` |
| cube | `cube(center, size)` (size number or `[x,y,z]`) |
| cylinder | `cylinder(base, radius, height, segments: 12, radius2: r, caps: true, axis: "z", smooth: true, angle: 360, start: 0)` |
| cone | `cone(base, radius, height, segments: 12, axis: "z")` |
| sphere | `sphere(center, radius, segments: 12, rings: 8, scale: [1, 1, 1])` (ellipsoid with scale) |
| hemisphere | `hemisphere(center, radius, segments: 12, rings: 4)` |
| torus | `torus(center, radius, thickness, segments: 16, sides: 8)` |
| tube | `tube(base, outer, inner, height, segments: 12, axis: "z")` - pipe / barrel |
| wedge | `wedge(min, max)` - ramp high at -X |
| extrude | `extrude([[x, y], ...], z0, z1, caps: true)` - any outline (blades, signs, magazines) |
| lathe | `lathe([[radius, z], ...], segments: 12)` - bottles, grips, scopes |
| plane | `plane(center, w, h, axis: "z", double: false)` |
| quad / triangle / polygon | raw faces (counter-clockwise from the front) |

Box faces are named `top` (+Z), `bottom` (-Z), `front` (+X), `back` (-X), `left` (+Y), `right` (-Y).

Extra options on all shapes: `double: true` (also add back faces), `flip: true` (turn inside out).

### Texture coordinates (UV)

- `uv: [u0, v0, u1, v1]` maps the whole shape into that part of the texture (0..1, v=0 is the
  **top** of the image). Use it for atlases: one texture, many parts.
- `uvpx: [x0, y0, x1, y1]` - the same in pixels of the texture.
- `box(..., faces: {front: [0, 0, 0.5, 0.5]})` - a different region per face.
- `box(..., tile: 16)` - repeat the texture every 16 units (GoldSrc GL repeats textures).

## Transforms

```js
translate([10, 0, 0]) { ... }
rotate([0, 0, 45], pivot: [0, 0, 0]) { ... }
scale(2) { ... }  /  scale([1, 1, 0.5]) { ... }
transform(pos: [..], rot: [..], scale: [..]) { ... }
mirror("y") { ... }            // builds the block AND a mirrored copy (left/right halves)
array(5, [0, 10, 0]) { ... }   // 5 copies, 10 units apart
repeat_around(8, center: [0, 0, 0]) { ... }   // 8 copies around Z
```

## Bones

```js
bone("root")                                        // first bone = root
bone("arm", parent: "root", pos: [0, 10, 40], rot: [0, 0, 0])
bone("arm") { box(...) }    // geometry INSIDE a bone block is in that bone's local space
                            // and moves with that bone
mesh(bone: "arm") { ... }   // or: model-space coordinates, assigned to a bone
box(..., bone: "arm")       // or per shape
```

- `pos`/`rot` are relative to the parent bone (the default/bind pose).
- Bones must be declared parent-first. Max 128 bones. Names up to 31 characters.
- A bone declared inside another bone's block gets it as parent automatically.
- Without any `bone()`, a bone named `root` is created.

## Body groups and skins

```js
body("helmet") {                  // pev->body selects submodels
    submodel("on")  { sphere(...) }
    submodel("off") { }            // empty = nothing drawn
}
skinfamily({"skin": "skin_red"})  // pev->skin = 1 swaps texture "skin" with "skin_red"
```

Geometry outside any `body()` goes into an automatic body part called `body`.
With several body parts the body value is: part1 choice + part2 choice * (count of part1) + ...

## Animation

```js
sequence("reload", fps: 30, loop: false, activity: "ACT_RELOAD") {
    key(0,  "mag", pos: [0, 0, -2])                       // bone position (relative to parent)
    key(10, "mag", pos: [0, 0, -30], ease: "in")          // ease: linear smooth step in out
    key(20, "mag", pos: [0, 0, -2], ease: "out")
    key(0,  "gun", rot: [0, 0, 0]); key(15, "gun", rot: [-20, 0, 10], ease: "smooth")
    pose(25, {gun: {rot: [0, 0, 0]}, mag: {pos: [0, 0, -2]}})   // several bones at once
    event(18, 5004, "weapons/ak47_clipin.wav")
}
```

- Frames are numbered from 0; the length is the last key/event + 1, or `frames:`.
- A bone with no keys stays in its bind pose. Position and rotation are interpolated
  separately (a key with only `rot:` does not freeze the position).
- `key(..., relative: true)` adds to the bind pose instead of replacing it.
- Generate animation with loops: `for f in range(31) { key(f, "fan", rot: [0, 0, f * 12]) }`.
- Properties: `.fps .loop .frames .activity .actweight .motion .motiontype .nextseq`.
- `.motion = [120, 0, 0]` = linear movement over the whole sequence (walk/run speed for NPCs).
- Blended sequences (aim up/down): `sequence("aim", blend: "XR", blendstart: -45, blendend: 45) { blend(0) { key(...) } blend(1) { key(...) } }`.
- Import animation from an SMD: `sequence("run", smd: "anims/run.smd", fps: 30)` (bones are matched by name).

### Events

| id | meaning |
|----|---------|
| 5001 | muzzle flash at attachment 0 (options = flash scale/type, e.g. "10") |
| 5011 / 5021 / 5031 | muzzle flash at attachment 1 / 2 / 3 |
| 5004 | play a sound on the client (options = "weapons/xyz.wav") |
| 1004 | play a sound on the server (NPCs) |
| 5002 | spark effect |

### Counter-Strike weapon sequence order

CS plays view-model animations **by index**, so keep this order (from ReGameDLL `weapons.h`):

- knife: `idle, slash1(attack1hit), slash2(attack2hit), draw, stab(stabhit), stab_miss, midslash1, midslash2`
- ak47: `idle, reload, draw, shoot1, shoot2, shoot3`
- m4a1: `idle, shoot1, shoot2, shoot3, reload, draw, add_silencer, idle_unsil, shoot1_unsil, shoot2_unsil, shoot3_unsil, reload_unsil, draw_unsil, detach_silencer`
- deagle: `idle1, shoot1, shoot2, shoot_empty, reload, draw`
- awp: `idle, shoot1, shoot2, shoot3, reload, draw`
- hegrenade / flashbang / smoke: `idle, pullpin, throw, draw`

For other weapons check `regamedll/dlls/weapons.h` (the `enum xxx_e` lists).
AMXX/xmod plugins can play any index with `SendWeaponAnim`.

## Attachments, hitboxes, controllers

```js
attachment("muzzle", bone: "gun", pos: [30, 0, 2])     // position in model space
hitgroup("head", "head")         // automatic hitboxes get CS hit groups
hitbox("chest", "chest", min: [-6, -8, 0], max: [6, 8, 14])   // manual (bone space) - disables auto
controller(0, "turret", type: "ZR", start: -180, end: 180)    // pev->controller[0] turns the bone
.autohitbox = false              // no automatic hitboxes
```

Hit groups: `generic head chest stomach leftarm rightarm leftleg rightleg` (0-7).
Automatic hitboxes: one box around every bone that has vertices.

## Model properties

`.eye = [x, y, z]` (eye position, players/NPCs), `.flags = n`, `.cbox = [[min], [max]]`
(clipping box), `.hull = [[min], [max]]`, `.autohitbox = bool`, `.output = "path/name"`,
`.smd = true` (also export SMD/QC). Read-only: `.name .bones .textures .triangles`.

## Importing and exporting

```js
import_smd("ref/body.smd", scale: 1)          // reference mesh; bones merged by name, materials -> textures
import_obj("mesh.obj", up: "y", scale: 1, tex: "skin")   // Wavefront OBJ (Blender export)
sequence("idle", smd: "anims/idle.smd")       // animation from SMD
```

`xmodgen build x.xgs --smd` (or `.smd = true`) also writes SMD files, BMP textures and a
`.qc` - so the same model can be compiled with Valve's studiomdl or edited in Blender.

## Limits (checked for you)

2048 vertices per submodel (split big meshes into more submodels/body parts), 20000
triangles per mesh, 128 bones, 100 textures, 32 body parts, 32 submodels per body part.
CS 1.6 players run well under ~3000 triangles per model; view models with hands ~3000-9000 (see docs/MODERN.md).

## Counter-Strike player models

A CS player model must contain the standard player skeleton and the exact sequence list
the game asks for by name (`ref_aim_ak47`, `crouch_aim_knife`, `walk`, `run` ... about 100
sequences, many of them 9-way aim blends). Building those animations by hand is a huge job,
so the practical way is:

1. Decompile an existing player model (Crowbar / mdldec) to get its SMD animations and skeleton.
2. Make your new body in a script (or import an SMD/OBJ) using the **same bone names**.
3. Import the animations: `sequence("ref_aim_ak47", smd: "anims/ref_aim_ak47.smd", ...)` for each.

For NPCs, props, view models and world models everything can be done 100% in script - see
`examples/models/`.

## Checking a model

```
xmodgen inspect build/models/v_xknife.mdl         # tree, sequences, textures + validation
xmodgen preview build/models/v_xknife.mdl --seq stab --frame 10
```
