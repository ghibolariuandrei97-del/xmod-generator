"""xmod Generator test suite - plain Python, no dependencies.

    python tests/run_tests.py
"""

import math
import os
import random
import struct
import sys
import tempfile
import traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from xmodgen.core.build import run_script, build, load_config          # noqa: E402
from xmodgen.core.session import Session                                # noqa: E402
from xmodgen.core.build import create_interpreter                       # noqa: E402
from xmodgen.lang.errors import XGSError                                # noqa: E402
from xmodgen.mdl.writer import write_mdl                                # noqa: E402
from xmodgen.mdl.reader import StudioModel                              # noqa: E402
from xmodgen.mdl.strips import build_commands, decode_commands          # noqa: E402
from xmodgen.mathx import v_norm, v_cross, v_sub, v_dot                 # noqa: E402

TESTS = []
TMP = tempfile.mkdtemp(prefix="xmodgen_test_")


def test(fn):
    TESTS.append(fn)
    return fn


def script(src, name="t.xgs"):
    p = os.path.join(TMP, name)
    with open(p, "w") as f:
        f.write(src)
    return p


def run(src):
    out = []
    s = Session(script(src))
    it = create_interpreter(s, log=out.append)
    it.run_file(s.script_path)
    return s, out


def expect_error(src, fragment):
    try:
        run(src)
    except XGSError as e:
        assert fragment in e.format(), "expected %r in:\n%s" % (fragment, e.format())
        return
    raise AssertionError("expected an error containing %r" % fragment)


# ---------------------------------------------------------------- language
@test
def lang_basics():
    s, out = run('''
        let a = 5
        fn f(x, y = 2) { return x * y + a }
        print(f(3), f(3, y: 10), "${a + 1}", [1, 2] + [3, 4], 2 ** 8, 7 % 4)
        let d = {k: [1, 2, 3]}
        d.k.push(4)
        print(d.k.len(), d.get("z", "none"), "x" in ["x"], not false)
        let acc = []
        for i, v in ["a", "b"] { acc.push("${i}${v}") }
        print(acc.join(","))
        let s = 0
        while true { s += 1; if s > 4 { break } }
        print(s)
        fn mk(n) { return fn(x) => x + n }
        print(mk(10)(5), map(range(4), fn(x) => x * x))
    ''')
    assert out == ["11 35 6 [4, 6] 256 3", "4 none true true", "0a,1b", "5", "15 [0, 1, 4, 9]"], out


@test
def lang_errors():
    expect_error("let x = [1, 2\nprint(x)\n", "expected ',' or ']'")
    expect_error("print(undefined_thing)\n", "unknown name")
    expect_error("fn f(a) { return a.b }\nf(1)\n", "has no member")
    expect_error("const C = 1\nC = 2\n", "cannot change constant")
    expect_error("let l = [1]\nprint(l[5])\n", "out of range")
    expect_error("box([0,0,0],[1,1,1])\n", "must be used inside")
    expect_error('model("m") { key(0, "root", rot: [0,0,0]) }\n', "inside sequence")


@test
def lang_block_param():
    s, out = run('''
        fn twice(body) { body(); body() }
        let n = 0
        twice() { n += 1 }
        print(n)
    ''')
    assert out == ["2"], out


@test
def lang_import():
    script('fn helper() { return 42 }\nconst K = 7\n', "mylib.xgs")
    s, out = run('import "mylib"\nimport "mylib" as M\nprint(helper(), K, M.helper())\n')
    assert out == ["42 7 42"], out


# ---------------------------------------------------------------- textures / wad
@test
def textures_and_wad():
    from xmodgen.img.wad import image_to_wadtexture, write_wad, WadFile
    from xmodgen.img.image import Image
    from xmodgen.img import texgen as T
    img = Image(64, 32)
    T.bricks(img, 16, 8, 1, (150, 70, 50, 255), (180, 180, 170, 255))
    T.text(img, 2, 2, "HI", (255, 255, 0, 255))
    wt = image_to_wadtexture("TESTTEX", img)
    p = os.path.join(TMP, "t.wad")
    write_wad(p, [wt, image_to_wadtexture("{FENCE", img)])
    w = WadFile(p)
    assert sorted(w.names()) == ["TESTTEX", "{FENCE"]
    assert w.size_of("testtex") == (64, 32)
    t2 = w.get("TESTTEX")
    assert t2.mips[0] == wt.mips[0] and len(t2.mips[3]) == 8 * 4
    back = t2.to_image()
    assert back.w == 64


@test
def png_roundtrip():
    from xmodgen.img.image import Image
    im = Image(17, 9)
    for y in range(9):
        for x in range(17):
            im.set(x, y, (x * 15, y * 28, (x * y) % 256, 255 if x % 3 else 100))
    p = os.path.join(TMP, "a.png")
    im.save_png(p)
    assert Image.load(p).px == im.px


# ---------------------------------------------------------------- models
SIMPLE_MODEL = '''
model("m") {
    texture("t", 32, 32) { fill("red"); rect(0, 0, 16, 16, "blue") }
    texture("t2", 32, 32) { fill("green") }
    bone("root")
    bone("arm", parent: "root", pos: [0, 0, 10], rot: [0, 0, 30])
    box([-4, -4, 0], [4, 4, 10])
    bone("arm") { cylinder([0, 0, 0], 2, 8, segments: 6) }
    body("extra") { submodel("a") { sphere([0, 0, 20], 3) } submodel("none") { } }
    skinfamily({"t": "t2"})
    attachment("tip", bone: "arm", pos: [0, 0, 18])
    sequence("idle", loop: true) { }
    sequence("wave", fps: 20) {
        key(0, "arm", rot: [0, 0, 30])
        key(10, "arm", rot: [45, -20, 90], pos: [1, 2, 12])
        key(20, "arm", rot: [0, 0, 30])
        event(5, 5004, "x.wav")
    }
}
'''


@test
def model_roundtrip():
    s, _ = run(SIMPLE_MODEL)
    data, stats = write_mdl(s.models[0])
    sm = StudioModel(data)
    d = sm.validate()
    assert not d.errors, d.items
    assert sm.numbones == 2 and sm.numseq == 2 and sm.numtextures == 2 and sm.numskinfamilies == 2
    assert sm.numbodyparts == 2 and sm.bodyparts[1]["nummodels"] == 2 and sm.bodyparts[1]["base"] == 1
    assert sm.sequences[1]["numframes"] == 21 and sm.sequences[1]["events"][0] == (5, 5004, "x.wav")
    # header size / struct sizes match studio.h
    assert struct.unpack_from("<i", data, 72)[0] == len(data)
    # textures are the last thing in the file
    assert sm.texturedataindex > sm.seqindex and sm.texturedataindex > sm.bodypartindex
    # animation decodes to the keyed values at frame 10
    mats = sm.pose(1, 10)
    from xmodgen.mathx import angle_matrix, m_concat
    m = angle_matrix([45, -20, 90])
    m[0][3], m[1][3], m[2][3] = 1, 2, 12
    for i in range(3):
        for j in range(4):
            assert abs(mats[1][i][j] - m[i][j]) < 0.02, (mats[1], m)


@test
def model_vertices_in_place():
    """Vertices written in bone space must come back to their model-space position."""
    s, _ = run(SIMPLE_MODEL)
    mdl = s.models[0]
    data, _ = write_mdl(mdl)
    sm = StudioModel(data)
    want = sorted(tuple(round(c, 2) for c in v.pos) for t in mdl.bodyparts[0].submodels[0].meshes["t"].tris for v in t)
    got = sorted(tuple(round(c, 2) for c in p) for tri in sm.triangles(0, 0, 0) for p in tri[0:3]
                 if tri[9] == 0)
    assert want and set(want) <= set(got), set(want) - set(got)


@test
def strips_preserve_winding():
    rnd = random.Random(3)
    tris = []
    # grid mesh
    n = 6
    for y in range(n):
        for x in range(n):
            a = (y * (n + 1) + x, 0, x, y)
            b = (y * (n + 1) + x + 1, 0, x + 1, y)
            c = ((y + 1) * (n + 1) + x + 1, 0, x + 1, y + 1)
            d = ((y + 1) * (n + 1) + x, 0, x, y + 1)
            tris.append((a, b, c))
            tris.append((a, c, d))
    rnd.shuffle(tris)
    cmds = build_commands(tris)
    back = decode_commands(cmds)
    assert len(back) == len(tris)

    def canon(t):
        i = t.index(min(t))
        return t[i:] + t[:i]
    assert sorted(canon(t) for t in back) == sorted(canon(t) for t in tris)
    assert len([c for c in cmds if c != 0]) < len(tris) * 13  # strips actually merge triangles


@test
def model_errors():
    expect_error('model("m") { box([0,0,0],[1,1,1], tex: "nope") }', "unknown texture")
    expect_error('model("m") { bone("a", parent: "zzz") }', "unknown parent bone")
    expect_error('model("m") { sequence("s") { key(0, "nobone", rot: [0,0,0]) } }', "unknown bone")


# ---------------------------------------------------------------- maps
MAP = '''
map("t") {
    texture("XG", 32, 32) { fill("gray") }
    .tex = "XG"
    hollow([-256, -256, 0], [256, 256, 256], ceiling: "SKY")
    cylinder([0, 0, 16], 32, 64, sides: 10)
    wedge([-200, -200, 16], [-100, -100, 64], dir: "-y")
    sphere([100, 100, 80], 24)
    arch([0, -150, 16], 64, 48, 8, 16)
    stairs([100, -200, 16], steps: 4)
    rotate([0, 0, 30]) { box([-20, 120, 16], [20, 160, 40]) }
    mirror("x") { box([150, 0, 16], [180, 30, 40]) }
    terrain([-240, 100, 16], [96, 96], cells: [3, 3], height: fn(x, y) => 8 + x * 0.05, base: 16)
    brush(points: [[0, 0, 100], [20, 0, 100], [0, 20, 100], [5, 5, 130]])
    spawn_t([-150, 0, 53]); spawn_ct([150, -100, 53]); light([0, 0, 200])
    entity("func_door", speed: 100) { box([-40, 200, 16], [40, 216, 128]) }
}
'''


def _parse_map_brushes(path):
    from xmodgen.bsp.brush import parse_face_line, brush_from_planes
    lines = open(path).read().splitlines()
    brushes, cur, depth = [], None, 0
    for ln in lines:
        s = ln.strip()
        if s == "{":
            depth += 1
            if depth == 2:
                cur = []
            continue
        if s == "}":
            if depth == 2:
                brushes.append(cur)
            depth -= 1
            continue
        if depth == 2 and s.startswith("("):
            cur.append(s)
    out = []
    for b in brushes:
        planes = []
        for l in b:
            pts = parse_face_line(l)[0]
            # hlcsg / qcsg convention
            n = v_norm(v_cross(v_sub(pts[0], pts[1]), v_sub(pts[2], pts[1])))
            planes.append((n, v_dot(pts[0], n)))
        br = brush_from_planes(planes)
        out.append((br, br.compute_windings()))
    return out


@test
def map_brushes_valid():
    p = script(MAP, "m.xgs")
    out_dir = os.path.join(TMP, "mapout")
    rep = build(p, out_dir, load_config(None), compile_bsp=False, log=lambda s: None)
    assert not rep.failed, rep.diag.items
    mp = [x for k, x in rep.outputs if k == "map"][0]
    parsed = _parse_map_brushes(mp)
    assert len(parsed) > 20
    for br, probs in parsed:
        assert not probs, probs
        assert all(f.winding for f in br.faces)


@test
def map_leak_detected():
    s, _ = run('map("l") { hollow([-128,-128,0],[128,128,128], tex: "X", open: ["top"]); spawn_ct([0,0,60]) }')
    from xmodgen.bsp.mapcheck import check_map
    d = check_map(s.maps[0], None)
    assert any("LEAK" in m for _, m, _ in d.items), d.items
    s, _ = run('map("l") { hollow([-128,-128,0],[128,128,128], tex: "X"); spawn_ct([0,0,60]) }')
    d = check_map(s.maps[0], None)
    assert not any("LEAK" in m for _, m, _ in d.items), d.items


@test
def map2xgs_roundtrip():
    from xmodgen.bsp.map2xgs import convert
    p = script(MAP, "m2.xgs")
    out_dir = os.path.join(TMP, "m2out")
    rep = build(p, out_dir, load_config(None), compile_bsp=False, log=lambda s: None)
    mp = [x for k, x in rep.outputs if k == "map"][0]
    x = os.path.join(TMP, "conv.xgs")
    n = convert(mp, x)
    s = run_script(x)
    assert len(list(s.maps[0].all_brushes())) == n


@test
def bsp_reader_synthetic():
    """Build a tiny but structurally valid BSP and validate it."""
    from xmodgen.bsp.bspfile import BSPFile
    ents = b'{\n"classname" "worldspawn"\n}\n{\n"classname" "info_player_start"\n"origin" "0 0 0"\n}\n\0'
    planes = struct.pack("<4fi", 0, 0, 1, 0, 2)
    tex = struct.pack("<ii", 1, 8) + b"TEST".ljust(16, b"\0") + struct.pack("<II4I", 16, 16, 0, 0, 0, 0)
    verts = b"".join(struct.pack("<3f", *v) for v in ([0, 0, 0], [16, 0, 0], [16, 16, 0], [0, 16, 0]))
    nodes = struct.pack("<i2h3h3hHH", 0, -1, -2, 0, 0, 0, 16, 16, 0, 0, 1)
    texinfo = struct.pack("<8fii", 1, 0, 0, 0, 0, 1, 0, 0, 0, 0)
    faces = struct.pack("<HhiHh4Bi", 0, 0, 0, 4, 0, 0, 255, 255, 255, -1)
    clip = struct.pack("<i2h", 0, -1, -2)
    leafs = struct.pack("<ii3h3hHH4B", -2, -1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0) + \
        struct.pack("<ii3h3hHH4B", -1, -1, 0, 0, 0, 16, 16, 16, 0, 1, 0, 0, 0, 0)
    marks = struct.pack("<H", 0)
    edges = struct.pack("<2H", 0, 0) + b"".join(struct.pack("<2H", a, b) for a, b in ((0, 1), (1, 2), (2, 3), (3, 0)))
    surf = struct.pack("<4i", 1, 2, 3, 4)
    models = struct.pack("<9f4iiii", 0, 0, 0, 16, 16, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0, 1)
    lumps = [ents, planes, tex, verts, b"", nodes, texinfo, faces, b"", clip, leafs, marks, edges, surf, models]
    ofs = 4 + 15 * 8
    hdr = struct.pack("<i", 30)
    body = b""
    for l in lumps:
        hdr += struct.pack("<ii", ofs + len(body), len(l))
        body += l
        while len(body) % 4:
            body += b"\0"
    b = BSPFile(hdr + body, "t.bsp")
    d = b.validate()
    assert not d.errors, d.items
    assert len(b.face_polygons(0)) == 1 and b.textures[0]["name"] == "TEST"


@test
def builtin_bsp_compiler():
    """Compile a map with the built-in compiler and check hull 0 / hull 1 contents at known points."""
    from xmodgen.bsp.bspfile import load_bsp
    p = script('''
map("xb") {
    texture("XG_W", 64, 64) { bricks() }
    hollow([-256, -256, 0], [256, 256, 192], tex: "XG_W", ceiling: "SKY")
    box([-32, -32, 16], [32, 32, 64], tex: "XG_W")
    cylinder([120, 120, 16], 24, 96, sides: 8, tex: "XG_W")
    entity("func_door", speed: 100) { box([-200, -200, 16], [-190, -150, 112], tex: "XG_W") }
    water([-240, -100, 16], [-160, -20, 40])
    spawn_ct([0, 100, 53]); spawn_t([0, -100, 53]); light([0, 0, 150], 300); sun()
}
''', "xb.xgs")
    rep = build(p, os.path.join(TMP, "xbout"), load_config(None), log=lambda s: None)
    assert not rep.failed, rep.diag.items
    bp = [x for k, x in rep.outputs if k == "bsp"][0]
    b = load_bsp(bp)
    assert not b.validate().errors
    planes = b.planes

    def hull(p, node, clip):
        while node >= 0:
            n = (b.clipnodes if clip else b.nodes)[node]
            pl = planes[n[0]]
            node = n[1] if pl[0] * p[0] + pl[1] * p[1] + pl[2] * p[2] - pl[3] >= 0 else n[2]
        return node if clip else b.leafs[-node - 1][0]
    m = b.models[0]
    assert hull([0, 0, 100], m["headnode"][0], False) == -1      # air
    assert hull([0, 0, 40], m["headnode"][0], False) == -2       # inside the box
    assert hull([250, 0, 100], m["headnode"][0], False) == -2    # inside a wall
    assert hull([0, 0, 186], m["headnode"][0], False) == -6      # inside the sky brush
    assert hull([0, 0, 70], m["headnode"][1], True) == -2        # player standing on the box would overlap
    assert hull([0, 0, 101], m["headnode"][1], True) == -1       # ... but fits above it
    assert len(b.models) == 3 and b.lumps["lighting"][1] > 0
    ents = [e.get("classname") for e in b.entities]
    assert "func_door" in ents and "func_water" in ents
    # every face is on exactly one node and seen from at least one leaf
    ref = [0] * len(b.faces)
    for n in b.nodes:
        for f in range(n[9], n[9] + n[10]):
            ref[f] += 1
    assert all(r == 1 for r in ref)
    world_faces = set(range(m["firstface"], m["firstface"] + m["numfaces"]))
    assert world_faces <= set(b.marksurfaces)



# ---------------------------------------------------------------- 2.0: mesh engine, sprites, skies
def _tri_stats(m):
    from collections import Counter
    vol = 0.0
    e = Counter()
    for fi, (a, b, c), _ in m.triangles():
        A, B, C = m.verts[a], m.verts[b], m.verts[c]
        vol += (A[0] * (B[1] * C[2] - B[2] * C[1]) - A[1] * (B[0] * C[2] - B[2] * C[0]) + A[2] * (B[0] * C[1] - B[1] * C[0])) / 6.0
        for x, y in ((a, b), (b, c), (c, a)):
            e[(x, y)] += 1
    open_edges = sum(1 for (x, y) in e if (y, x) not in e)
    return vol, open_edges


@test
def mesh_primitives_closed():
    from xmodgen.mesh import build as B
    shapes = [B.rounded_box([-2, -1, 0], [2, 1, 3], radius=0.4, segments=3),
              B.cylinder([0, 0, 0], 1, 3, segments=24, bevel=0.2),
              B.capsule([0, 0, 0], [0, 0, 4], 1, segments=16),
              B.torus([0, 0, 0], 3, 0.6),
              B.tube([0, 0, 0], 2, 1, 3, segments=20, bevel=0.2),
              B.sweep(B.circle2d(0.3, 8), B.catmull_rom([[0, 0, 0], [2, 1, 1], [4, 0, 2]], 6)),
              B.extrude(B.rounded_rect2d(3, 2, 0.5), 1, bevel=0.2)]
    for i, m in enumerate(shapes):
        vol, open_edges = _tri_stats(m)
        assert open_edges == 0, (i, open_edges)
        assert vol > 0, (i, vol)          # outward winding
    sub = shapes[0].subdivided(1, 40)
    assert _tri_stats(sub)[1] == 0


@test
def mesh_boolean_volumes():
    from xmodgen.mesh import build as B, csg
    a = B.box([-2, -2, -2], [2, 2, 2])
    b = B.cylinder([0, 0, -3], 1, 6, segments=24)
    va = _tri_stats(a)[0]
    vs = _tri_stats(csg.subtract(a, b))[0]
    vi = _tri_stats(csg.intersect(a, b))[0]
    assert abs(va - (vs + vi)) < 1e-6
    assert abs(vi - 4 * 12 * math.sin(math.pi / 12)) < 0.05
    # far geometry is not fragmented
    t = B.tube([0, 0, 0], 1.15, 0.55, 9, segments=24, axis="x")
    n0 = sum(1 for _ in t.triangles())
    far = csg.subtract(t, B.box([20, 20, 20], [21, 21, 21]))
    assert sum(1 for _ in far.triangles()) == n0


@test
def model_mesh_bake_and_split():
    s, out = run("""
model("w_meshy") {
    material("steel", "metal")
    material("paint", "painted", color: [80, 90, 60])
    add((geo.rounded_box([-8, -6, 0], [8, 6, 10], radius: 1.5) - geo.cylinder([0, 0, -1], 3, 12)).material("paint"))
    add(geo.sphere([0, 0, 14], 4, segments: 64, rings: 40).material("steel"))
    sequence("idle") { }
}
""")
    mdl = s.models[0]
    data, stats = write_mdl(mdl)
    sm = StudioModel(data, "w_meshy")
    assert not sm.validate().errors
    assert stats["textures"] == 1                   # one baked atlas, no stray default texture
    assert stats["vertices"] > 2048 and any("split automatically" in w for w in mdl.warnings)


@test
def hands_and_poses():
    s, out = run("""
model("v_hands") {
    bone("root")
    hand("right")
    hand("left", pos: [0, 10, 0])
    sequence("grip", interp: "spline") { hand_pose(0, "right", "open"); hand_pose(10, "right", "grip"); hand_pose(0, "left", "fist") }
}
""")
    mdl = s.models[0]
    assert len(mdl.bones) == 1 + 16 * 2
    data, stats = write_mdl(mdl)
    assert not StudioModel(data, "v").validate().errors
    expect_error('model("x") { bone("root") ; sequence("a") { hand_pose(0, "right", "grip") } }', "no right hand")
    expect_error('model("x") { bone("root") ; hand("right") ; sequence("a") { hand_pose(0, "right", "wave") } }', "unknown hand pose")


@test
def sprite_roundtrip():
    from xmodgen.img import sprite as SP
    from xmodgen.img.image import Image
    frames = [SP.fx_glow(32, (255, 120, 40)), SP.fx_ring(32, (90, 200, 255), 0.12, 0.5)]
    p = os.path.join(TMP, "t.spr")
    SP.write_spr(p, frames, "parallel", "additive")
    info = SP.read_spr(p)
    assert info["format"] == "additive" and info["width"] == 32 and len(info["frames"]) == 2
    with open(p, "rb") as f:
        d = f.read()
    assert d[:4] == b"IDSP" and struct.unpack_from("<i", d, 4)[0] == 2
    c = info["frames"][0].get(16, 16)
    assert c[0] > 200                                  # bright core survives quantization
    img = Image(16, 16, (0, 0, 0, 0))
    img.set(8, 8, (255, 255, 255, 255))
    SP.write_spr(p, [img], "oriented", "alphatest")
    info = SP.read_spr(p)
    assert info["frames"][0].get(0, 0)[3] == 0 and info["frames"][0].get(8, 8)[3] == 255
    expect_error('sprite("x", 64, effect: "boom")', "unknown effect")


@test
def sky_faces_seamless():
    from xmodgen.img import sky as SK
    # neighbouring cube faces must meet: every edge direction of one face is also on another face's edge
    def edge_dirs(axis, n=9):
        out = []
        for i in range(n):
            u = -1 + 2.0 * i / (n - 1)
            for s, t in ((u, -1), (u, 1), (-1, u), (1, u)):
                out.append(SK.face_dir(axis, s, t))
        return out
    alld = {a: edge_dirs(a) for a in range(6)}
    for a in range(6):
        for d in alld[a]:
            hit = any(min(sum((d[k] - e[k]) ** 2 for k in range(3)) for e in alld[b]) < 1e-9 for b in range(6) if b != a)
            assert hit
    # +Z is the "up" face and the faces cover all 6 directions
    assert SK.SUFFIX[SK.TEX_ORDER[4]] == "up" and SK.face_dir(4, 0, 0)[2] > 0.99
    dirs = [SK.face_dir(a, 0, 0) for a in range(6)]
    for axis in range(3):
        assert any(d[axis] > 0.99 for d in dirs) and any(d[axis] < -0.99 for d in dirs)
    faces = SK.render_faces(SK.SkySpec(sun=(30, 10), clouds=0.4, mountains=0.6), 64)
    assert sorted(faces) == sorted(SK.SUFFIX)


@test
def map_terrain_bevel_texlight():
    s, out = run("""
map("t_terr") {
    texture("G", 16, 16) { fill([60, 120, 40]) }
    texture("R", 16, 16) { fill([120, 110, 100]) }
    texture("L", 16, 16) { fill([255, 255, 220]) }
    hollow([-600, -600, -300], [600, 600, 600], tex: "SKY")
    terrain([-512, -512, 0], [1024, 1024], cells: [8, 8], noise: 120, base: -200, tex: "G", cliff: "R", cliff_slope: 0.95)
    bevel_box([-40, -40, 150], [40, 40, 180], bevel: 8, tex: "L")
    rock([200, 200, 100], size: 80, seed: 2, tex: "R")
    texlight("L", brightness: 150)
    spawn_t([0, 0, 300])
}
""")
    md = s.maps[0]
    texs = set(f.tex for b in md.world.brushes for f in b.faces)
    assert "R" in texs and "G" in texs
    bevel = [b for b in md.world.brushes if any(f.tex == "L" for f in b.faces)][0]
    assert len(bevel.faces) == 26                   # 6 sides + 12 edge chamfers + 8 corners
    from xmodgen.bsp.xbsp import expand_texlights
    n = expand_texlights(md, log=lambda *a: None)
    assert n >= 1 and any(e.classname == "light" for e in md.entities)


@test
def lightmap_budget_auto():
    from xmodgen.bsp import xbsp
    src = script("""
map("t_big") {
    texture("F", 16, 16) { fill([128, 128, 128]) }
    hollow([-4000, -4000, -16], [4000, 4000, 2400], tex: "F")
    light([0, 0, 400], 900)
    spawn_t([0, 0, 40])
}
""", "t_big.xgs")
    logs = []
    rep = build(src, os.path.join(TMP, "big"), load_config(None), log=logs.append)
    assert not rep.failed, rep.diag.errors
    assert any("auto lightmap budget" in l for l in logs)


@test
def xmod_plugin_and_ingame_preview():
    src = script("""
sprite("t_glow", 32, effect: "glow")
model("v_tplug") {
    material("steel", "damascus", atlas: "blade")
    bone("root")
    bone("gun", pos: [12, -6, -8])
    bone("gun") { add(geo.rounded_box([0, -1, -1], [10, 1, 1], radius: 0.3).material("steel")) }
    attachment("tip", bone: "gun", pos: [10, 0, 0])
    game_weapon("weapon_knife")
    fx("t_glow", attachment: 0, on: "attack", scale: 0.5)
    sequence("idle") { }
}
""", "v_tplug.xgs")
    out = os.path.join(TMP, "plug")
    rep = build(src, out, load_config(None), preview=True, log=lambda s: None)
    assert not rep.failed, rep.diag.errors
    lua = open(os.path.join(out, "models", "v_tplug_xmod.lua")).read()
    assert 'local MODEL   = "models/v_tplug.mdl"' in lua and 'local WEAPON  = "weapon_knife"' in lua
    assert "pos = { 22.00, -6.00, -8.00 }" in lua and 'on = "attack"' in lua and "sprites/t_glow.spr" in lua
    assert "ham:item_deploy:" in lua and "xmod.precache.model" in lua and "amx" not in lua.lower()
    assert lua.count("function") >= 6 and lua.count(" end") >= 10
    assert os.path.exists(os.path.join(out, "models", "v_tplug_preview_ingame.png"))
    expect_error('model("x") { game_weapon("knife") }', "weapon class name")


@test
def detail_entities_and_collision():
    s, out = run("""
map("t_detail") {
    texture("W", 16, 16) { fill([90, 90, 90]) }
    texture("{FENCE", 16, 16) { fill([0, 0, 255]); rect(6, 0, 4, 16, [20, 20, 20]) }
    hollow([-512, -512, 0], [512, 512, 256], tex: "W")
    detail() { box([0, 0, 16], [32, 32, 48], tex: "W"); cylinder([100, 0, 16], 16, 64, tex: "W") }
    detail(solid: false) { box([-100, 0, 16], [-90, 10, 17], tex: "W") }
    detail(masked: true) { box([-200, -200, 16], [-196, 200, 80], tex: "{FENCE") }
    box([200, 200, 16], [232, 232, 48], tex: "W", collision: false)
    group(collision: "box") { cylinder([300, 0, 16], 16, 64, tex: "W") }
    spawn_t([0, 200, 60])
}
""")
    md = s.maps[0]
    cls = [e.classname for e in md.entities if e.brushes]
    assert cls.count("func_wall") == 2 and cls.count("func_illusionary") == 1
    masked = [e for e in md.entities if e.kv.get("rendermode") == "4"]
    assert len(masked) == 1 and masked[0].kv.get("renderamt") == "255"
    flags = [b.flags for b in md.world.brushes]
    assert any("nonsolid" in f for f in flags) and any("clipbox" in f for f in flags)
    src = script(open(os.path.join(TMP, "t.xgs")).read(), "t_detail.xgs")
    rep = build(src, os.path.join(TMP, "detail"), load_config(None), log=lambda s: None)
    assert not rep.failed, rep.diag.errors

# ---------------------------------------------------------------- examples
@test
def examples_build():
    ex = os.path.join(ROOT, "examples")
    n = 0
    for sub in ("models", "maps", "fx"):
        for f in sorted(os.listdir(os.path.join(ex, sub))):
            if f.endswith(".xgs"):
                rep = build(os.path.join(ex, sub, f), os.path.join(TMP, "ex"), load_config(None),
                            compile_bsp=False, log=lambda s: None)
                assert not rep.failed, (f, rep.diag.errors)
                n += 1
    assert n >= 9


def main():
    ok = fail = 0
    for t in TESTS:
        try:
            t()
            print("  ok    %s" % t.__name__)
            ok += 1
        except Exception:
            print("  FAIL  %s" % t.__name__)
            traceback.print_exc()
            fail += 1
    print("%d passed, %d failed" % (ok, fail))
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
