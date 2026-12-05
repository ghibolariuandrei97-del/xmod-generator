# XGS - the xmod Generator Script language

XGS is a small, friendly scripting language made for one job: describing GoldSrc
content (models, maps and textures) in code. Files use the `.xgs` extension.
If you know JavaScript, Lua or Python you can read it right away.

```js
// comments: // line, # line, /* block */
let size = 64                      // variable
const NAME = "w_box"               // constant (cannot be changed)

fn crate(pos, s = 32) {            // function with a default parameter
    box(pos, pos + [s, s, s])
}

model(NAME) {                      // a call followed by a { block }
    for i in range(3) { crate([i * 40, 0, 0]) }
}
```

## Statements and lines

- One statement per line. Use `;` to put several on one line: `fill("red"); noise(10)`.
- A statement that ends with a `{ block }` may be followed by another one on the same line:
  `submodel("a") { box(...) } submodel("b") { }`.
- Inside `( )` and `[ ]` you can break lines freely. After an operator (`+`, `,`, `=`...) the
  expression continues on the next line.

## Values

| type     | examples                          | notes |
|----------|-----------------------------------|-------|
| number   | `5`, `-2.5`, `1e3`, `0xFF`, `1_000` | ints and floats |
| string   | `"text"`, `'text'`, `"""multi line"""` | `\n \t \" \\` escapes; unknown escapes stay as written, so `"C:\maps"` works |
| raw string | `r"C:\new\path"`                | no escapes at all |
| bool     | `true`, `false`                   | |
| nil      | `nil`                             | "nothing" |
| list     | `[1, 2, 3]`, `[]`                 | also used as vectors `[x, y, z]` |
| dict     | `{hp: 100, "my key": 1}`          | keys are names or strings |
| function | `fn(x) => x * 2`, `fn(x) { return x }` | first-class |

String interpolation: `"crate ${i} at ${pos.x}"` - any expression inside `${ }`.

Truthiness: `nil`, `false`, `0`, `""`, `[]`, `{}` are false; everything else is true.

## Vectors

Lists of numbers act as vectors:

```js
let a = [1, 2, 3]
a + [1, 1, 1]      // [2, 3, 4]   element-wise
a * 2              // [2, 4, 6]   scale
a - 1              // [0, 1, 2]
-a                 // [-1, -2, -3]
a.x, a.y, a.z      // 1, 2, 3     (also assignable: a.z = 10)
length(a), normalize(a), dot(a, b), cross(a, b), distance(a, b), lerp(a, b, 0.5)
```

Joining lists uses `..` (or `concat()`): `[1, 2] .. [3]` gives `[1, 2, 3]`.
`..` also joins strings: `"v_" .. name`. `+` with a string converts the other side to text.

## Operators (lowest to highest priority)

| operators | meaning |
|-----------|---------|
| `c ? a : b` | ternary |
| `or`, `\|\|` | logical or (returns the deciding value) |
| `and`, `&&` | logical and |
| `not`, `!` | logical not |
| `== != < > <= >= in not in` | comparison, membership |
| `..` | join lists / strings |
| `+ -` | add, subtract |
| `* / %` | multiply, divide, modulo |
| `-x` | negate |
| `**` | power (right-associative) |
| `f(x)  a[i]  a[1:3]  a.b` | call, index, slice, member |

Assignment: `=  +=  -=  *=  /=  %=  **=` on variables, `list[i]`, `dict.key`, `dict["key"]`.

## Variables and scope

```js
let x = 1          // declare in the current block
x = 2              // assign (creates a variable if it does not exist yet)
const MAX = 10     // cannot be reassigned
let a, b = [1, 2]  // unpack a list
```

Blocks `{ }` create a new scope. Functions see the variables of the place where they were defined (closures).

## Control flow

```js
if hp <= 0 { print("dead") } elif hp < 30 { print("low") } else { print("ok") }

for i in range(10) { ... }               // 0..9
for i in range(2, 20, 4) { ... }         // 2, 6, 10, 14, 18
for item in ["a", "b"] { ... }
for i, item in ["a", "b"] { ... }        // index + value
for key in dict { ... }  /  for key, value in dict { ... }
for i in 5 { ... }                       // a number loops 0..4

while x < 100 { x *= 2 }
repeat 4 { ... }                         // 4 times
repeat 4 as i { ... }                    // with counter
break / continue
```

## Functions

```js
fn area(w, h = w) { return w * h }        // defaults can use earlier params
area(3)            // 9
area(3, 4)         // 12
area(w: 2, h: 5)   // named arguments
fn sum_all(...nums) { return sum(nums) }  // rest parameter -> list
let double = fn(x) => x * 2               // lambda
[1, 2, 3].map(fn(x) => x + 1)
```

### Functions that take a block

If a function has a parameter named `body`, a trailing `{ block }` is passed to it.
Call `body()` to run it - you can wrap any build code:

```js
fn on_pedestal(pos, body) {
    box(pos - [24, 24, 0], pos + [24, 24, 16])
    translate(pos + [0, 0, 16]) { body() }
}
on_pedestal([0, 0, 0]) { cylinder([0, 0, 0], 8, 32) }
```

## Methods

Lists: `push(x...) pop() insert(i, x) remove(x) index(x) contains(x) len() join(sep)
map(fn) filter(fn) each(fn) reduce(fn, init) sort(key:, reverse:) reverse() copy() slice(a, b)
extend(list) clear() first() last() sum()`

Strings: `upper() lower() len() trim() split(sep) contains(s) startswith(s) endswith(s)
replace(a, b) find(s) slice(a, b) repeat(n) pad(n) lpad(n, ch)`

Dicts: `keys() values() items() has(k) get(k, default) remove(k) len() copy() merge(d)`
(if the dict has a key with the same name, the key wins: use `d.get("keys")`).

## Object blocks and properties

Builder functions like `model()`, `map()`, `texture()`, `sequence()`, `bone()`, `entity()`
take a trailing block. Inside it, `.name = value` sets a property of that object and
`.name` reads it:

```js
model("v_gun") {
    .eye = [0, 0, 0]
    box([0, -1, -1], [10, 1, 1])
    sequence("shoot", fps: 30) {
        .loop = false
        print(.fps)          // 30
    }
}
```

## Imports

```js
import "prefabs"            // runs lib/prefabs.xgs once; its functions become global
import "parts/gun" as gun   // module: gun.barrel(...), gun.SIZE
```

Search order: the importing file's folder, then the `lib/` folder of xmod Generator.
`.xgs` is added automatically.

## Errors

Errors stop the build and show the file, line, column, the source line with a `^` marker,
a hint and the call stack:

```
crate.xgs:12:9: runtime error: box(): 'max' must be a 3-number vector like [x, y, z], got [1, 2]
        box([0, 0, 0], [1, 2])
        ^
  in pillar (called at crate.xgs:20)
```

`warn("text")` prints a warning and keeps going; `error("text")` stops; `assert(cond, "msg")`.
Misspelled named options (`segmets: 8`) are reported as warnings.

## Built-in functions

See [API.md](API.md) for every function (`xmodgen docs` regenerates it), or call `help("name")`
in a script / the REPL (`xmodgen repl`).

Angles are always in **degrees** (`sin(90) == 1`).
