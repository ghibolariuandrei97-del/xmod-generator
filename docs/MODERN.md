# Modern quality guide (xmod Generator 2.0)

This page shows the 2.0 way of building good-looking GoldSrc content. The full reference for every
function is [REFERENCE.md](REFERENCE.md); the complete AI-ready guide is [../skills.md](../skills.md).

## 1. Smooth meshes instead of boxes

```js
model("w_demo") {
    material("steel", "metal")
    material("paint", "painted", color: [80, 90, 60])
    let body = geo.rounded_box([-8, -6, 0], [8, 6, 10], radius: 1.5)     // soft edges
    let hole = geo.cylinder([0, 0, -1], 3, 12, segments: 32)
    add((body - hole).material("paint"))                                 // boolean cut
    add(geo.cylinder([12, 0, 0], 2.5, 14, segments: 32, bevel: 0.5).material("steel"))
}
```

- `geo.*` builds a mesh value; `add()` puts it in the model (in the current bone's space).
- Operators: `+` merge, `-` subtract, `*` intersect, `|` union.
- Methods return new meshes: `.move .rotate .scale .mirror .subdivide .bend .twist .taper .displace ...`
- Curves: `geo.spline(points)` + `geo.extrude(outline, depth, bevel:)` or `geo.sweep(profile, path)`.

## 2. Materials are painted for you

Declare `material("name", "kind", options)` and assign it with `.material("name")`. At the end of the
model every surface is unwrapped, packed into one 512x512 atlas and painted with the material, ambient
occlusion, edge wear, cavity dirt and fake reflections. Kinds: metal, gunmetal, chrome, gold, brass,
copper, painted, polymer, plastic, rubber, grip, wood, leather, fabric, carbon, camo, skin, glove,
stone, concrete, plates, bone, glow (fullbright), solid - or your own `fn(p, n, info) => color`.

## 3. No vertex-limit errors

Body parts over 2048 vertices are split automatically. Watch the triangle count printed by the build.

## 4. Hands

```js
hand("right", parent: "arm", rot: [90, 0, 0], material: "glove", segments: 8)
bone("knife", parent: "r_hand", pos: [4.4, 0, -1.25])      // the center of the grip
sequence("idle", loop: true) { hand_pose(0, "right", "grip") }
```

Poses: open, relaxed, grip, fist, point, trigger, pinch, flat, or `{index: [a, b, c], ...}`.
Pose every sequence at frame 0. Use `ease: "spline"` / `interp: "spline"` for fluid motion.

## 5. Sprites and skies

```js
sprite("xg_glow", 64, effect: "glow", color: [255, 160, 60], frames: 6)      // sprites/xg_glow.spr
sky("xg_dusk", size: 256, horizon: [250, 150, 90], sun: [40, 6], clouds: 0.5, mountains: 0.8)
```

Maps use sprites with `env_sprite(origin, "sprites/xg_glow.spr")`; models with `fx("xg_glow", attachment: 0, on: "attack")`
and `game_weapon("weapon_knife")` - the build writes `<model>_xmod.lua`, an xmod plugin that swaps the weapon's
view model and shows the sprites (`--install` puts it into `addons/xmod/plugins`).

For view models also look at `<model>_preview_ingame.png`: it shows the model exactly as the player sees it.

## 6. Organic maps

```js
terrain([-1024, -1024, 0], [2048, 2048], cells: [16, 16], noise: 80, base: -200,
        tex: "GRASS", cliff: "ROCK", cliff_slope: 0.8)
bevel_box([-200, -200, 0], [200, 200, 16], bevel: 6)
rock([300, 100, 0], size: 96, seed: 3)
texlight("LAMP", brightness: 200)
```

The compiler fixes the lightmap budget automatically on very large maps.

## 7. What the formats cannot do

No vertex weights (one bone per vertex), no normal/specular maps (everything is baked into an 8-bit
texture), sprites cannot be stored inside a `.mdl`, no curved BSP surfaces, decals live in `decals.wad`.
See the table in [../skills.md](../skills.md#15-engine-limits-and-what-is-impossible-explain-these-honestly).

## Examples

- `examples/models/v_xknife_pro.xgs` - knife + gloved hand
- `examples/models/v_xrifle.xgs` - rifle, two hands, booleans, muzzle sprite + fx
- `examples/models/w_xrune_stone.xgs` - displaced stone with a glowing rune ring
- `examples/maps/de_xmod_valley.xgs` - terrain, cliffs, rocks, bevels, texture lights, custom sky
- `examples/fx/fx_showcase.xgs` - every sprite effect and a sky
