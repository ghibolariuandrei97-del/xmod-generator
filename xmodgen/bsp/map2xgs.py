"""Convert an existing .map file (Valve220 or classic Quake format) into an .xgs script."""

from .brush import parse_face_line, world_axes
from ..mathx import v_norm, v_cross, v_sub, v_dot


def _fmt(v):
    if abs(v - round(v)) < 1e-4:
        return str(int(round(v)))
    return ("%.4f" % v).rstrip("0").rstrip(".")


def _q(s):
    return '"%s"' % s.replace("\\", "\\\\").replace('"', '\\"').replace("${", "$\\{")


def parse_map(text):
    ents = []
    i = 0
    lines = text.splitlines()
    depth = 0
    cur = None
    brush = None
    for raw in lines:
        s = raw.strip()
        if not s or s.startswith("//"):
            continue
        if s == "{":
            depth += 1
            if depth == 1:
                cur = {"kv": {}, "brushes": []}
            elif depth == 2:
                brush = []
            continue
        if s == "}":
            if depth == 2:
                cur["brushes"].append(brush)
            elif depth == 1:
                ents.append(cur)
            depth -= 1
            continue
        if depth == 1 and s.startswith('"'):
            parts = s.split('"')
            if len(parts) >= 4:
                cur["kv"][parts[1]] = parts[3]
        elif depth == 2 and s.startswith("("):
            brush.append(parse_face_line(s))
    return ents


def convert(path, out):
    with open(path, "r", encoding="latin-1") as f:
        ents = parse_map(f.read())
    name = path.replace("\\", "/").split("/")[-1].rsplit(".", 1)[0]
    o = ["// converted from %s by xmodgen map2xgs" % path.replace("\\", "/").split("/")[-1],
         "// every brush is written as raw planes; replace them with box()/hollow()/... as you like", ""]
    o.append("map(%s) {" % _q(name))
    total = 0
    world = ents[0] if ents else {"kv": {}, "brushes": []}
    for k, v in world["kv"].items():
        if k in ("classname", "mapversion"):
            continue
        if k == "wad":
            wads = [w.replace("\\", "/").split("/")[-1] for w in v.split(";") if w]
            o.append("    .wad = [%s]" % ", ".join(_q(w) for w in wads))
            continue
        o.append("    .%s = %s" % (k, _q(v)) if k.isidentifier() else "    // key %s = %s" % (k, v))

    def brush_code(b, indent):
        planes = []
        texs = []
        for pts, tex, *_ in b:
            n = v_norm(v_cross(v_sub(pts[0], pts[1]), v_sub(pts[2], pts[1])))
            d = v_dot(pts[0], n)
            planes.append("[[%s, %s, %s], %s]" % (_fmt(n[0]), _fmt(n[1]), _fmt(n[2]), _fmt(d)))
            texs.append(tex)
        tex = max(set(texs), key=texs.count)
        return indent + "brush([%s], tex: %s)" % (", ".join(planes), _q(tex))

    for b in world["brushes"]:
        o.append(brush_code(b, "    "))
        total += 1
    for e in ents[1:]:
        kv = dict(e["kv"])
        cls = kv.pop("classname", "info_null")
        args = [_q(cls)]
        if "origin" in kv:
            try:
                ov = [float(x) for x in kv.pop("origin").split()]
                args.append("origin: [%s]" % ", ".join(_fmt(x) for x in ov))
            except ValueError:
                pass
        for k, v in kv.items():
            if k.isidentifier():
                args.append("%s: %s" % (k, _q(v)))
        if e["brushes"]:
            o.append("    entity(%s) {" % ", ".join(args))
            for b in e["brushes"]:
                o.append(brush_code(b, "        "))
                total += 1
            o.append("    }")
        else:
            o.append("    entity(%s)" % ", ".join(args))
    o.append("}")
    with open(out, "w") as f:
        f.write("\n".join(o) + "\n")
    return total
