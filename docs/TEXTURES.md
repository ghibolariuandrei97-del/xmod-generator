# Painting textures

`texture("NAME", width, height) { ... }` creates an image and runs painting operations on it,
top to bottom, like layers. Works the same for models and maps.

```js
texture("XG_CRATE", 64, 64) {
    planks(16, color: "wood")          // base
    border(4, "darkwood")              // frame
    line(0, 0, 63, 63, "darkwood", width: 4)
    text(10, 28, "XMOD", "yellow")     // 5x7 pixel font
    grime([40, 30, 20], amount: 0.3)   // dirt
}
```

Pixel coordinates: `(0, 0)` is the top-left corner.

## Colors

- `[r, g, b]` or `[r, g, b, a]` (0-255), `"#ff8800"`, `"#f80"`, `"#ff880080"`, or a gray number `128`
- names: `black white red green blue yellow orange purple pink brown gray grey darkgray lightgray
  cyan magenta sand concrete steel rust wood darkwood grass dirt brick mortar gold silver skin
  olive navy khaki` and `clear` (transparent)
- helpers: `rgb(r, g, b)`, `hex("#rrggbb")`, `mix(c1, c2, t)`

Colors with alpha blend over what is already there.

## Operations

| op | what it does |
|----|--------------|
| `fill(color)` | whole texture |
| `rect(x, y, w, h, color, filled: true, width: 1)` | rectangle |
| `border(width, color)` | frame around the edges |
| `circle(cx, cy, r, color, filled: true, width: 1)` | circle / ring |
| `line(x0, y0, x1, y1, color, width: 1)` | line |
| `gradient(c1, c2, dir: "v" / "h" / "diag" / "radial")` | gradient |
| `checker(size, c1, c2)` | checkerboard |
| `stripes(width, c1, c2, dir: "v" / "h" / "diag")` | stripes (hazard!) |
| `grid(spacing, color, width: 1, offset: 0)` | grid lines |
| `noise(amount, seed: 1, color: false)` | per-pixel noise |
| `clouds(c1, c2, scale: 4, octaves: 4, seed: 1, mix: 1, contrast: 1)` | tileable fractal clouds (concrete, dirt, sky) |
| `bricks(w, h, mortar: 2, color:, mortar_color:, variation: 18, seed:, offset: 0.5, bevel: true)` | brick wall |
| `tiles(size, grout: 2, color:, grout_color:, variation: 10)` | floor tiles |
| `planks(width, color:, variation: 20, vertical: true, seam_color:, grain: true)` | wood planks |
| `metal(color, streaks: 18, dir: "h")` | brushed metal |
| `rivets(spacing, radius, color, margin:)` | rivet grid |
| `scratches(count, color, length: 12)` | scratches |
| `grime(color, amount: 0.5, scale: 4)` | dirt / rust patches (tileable) |
| `camo([c1, c2, c3], scale: 3)` | camouflage |
| `bevel(width: 2, light: 40, dark: 40)` | raised edges |
| `text(x, y, "TEXT", color, scale: 1, spacing: 1)` | pixel font A-Z 0-9 and punctuation; `text_width("TEXT", scale:)` |
| `paste("file.png" or "OTHER_TEXTURE", x:, y:, w:, h:, alpha: 1)` | draw an image / another texture |
| `blur(radius)` | box blur |
| `tint(color, amount)`, `multiply(color)`, `brightness(f)`, `contrast(f)`, `grayscale()`, `invert()` | color adjustments |
| `flip_texture(horizontal: true)`, `symmetry(horizontal: true)` | flip / mirror half |
| `pixel(x, y, color)`, `getpixel(x, y)` | single pixels |
| `shader(fn(x, y, color) => newcolor)` | your own per-pixel function |
| `noise2d(u, v, scale:, octaves:, seed:)` | tileable noise value 0..1 for your own shaders |

Inside a texture block: `.width`, `.height`, `.name` and flags (`.masked = true` ...).

## Custom shader example

```js
texture("XG_RINGS", 64, 64) {
    shader(fn(x, y, c) {
        let d = sqrt((x - 32) ** 2 + (y - 32) ** 2)
        let t = (sin(d * 20) + 1) / 2
        return mix([40, 40, 60], [200, 180, 90], t)
    })
}
```

Shaders run the function for every pixel - fine for 64x64 / 128x128, slow for 512x512.

## Loading images

`texture("skin", file: "art/skin.png")` loads PNG (8/16-bit, RGB/RGBA/gray/palette, not
interlaced), BMP (1/4/8/24/32-bit) and TGA (24/32-bit, raw or RLE). Give `w`/`h` to resize.
You can keep painting on top of a loaded image.

## Rules

- Map textures: names <= 15 characters, sizes multiples of 16. `{NAME` = transparent (alpha < 128 or pure blue).
- Model textures: any size (width is padded to a multiple of 4), <= 512 recommended; `masked: true` for cut-outs.
- Everything is converted to 256 colors automatically.
