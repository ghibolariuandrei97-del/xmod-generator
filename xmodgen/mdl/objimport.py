"""Wavefront OBJ importer for models."""

import os

from ..mathx import v_norm, v_cross, v_sub
from . import model as M


def import_obj(c, path):
    from ..core.model_api import _model, emit, resolve_texture, _s
    s = _s(c)
    mdl = _model(c).obj
    try:
        with open(path, "r", encoding="latin-1") as f:
            lines = f.read().splitlines()
    except OSError as e:
        raise c.error("cannot read %s: %s" % (path, e))
    up = str(c.opt("up", "y")).lower()
    sc = float(c.opt("scale", 1.0))
    forced_tex = c.opt("tex") or c.opt("texture")
    vs, vts, vns = [], [], []
    groups = {}
    cur_mat = None

    def conv(p):
        x, y, z = p
        if up == "y":
            x, y, z = x, -z, y
        return [x * sc, y * sc, z * sc]

    for ln in lines:
        parts = ln.split("#")[0].split()
        if not parts:
            continue
        t = parts[0]
        if t == "v":
            vs.append(conv([float(x) for x in parts[1:4]]))
        elif t == "vt":
            u = float(parts[1])
            v = float(parts[2]) if len(parts) > 2 else 0.0
            vts.append((u, 1.0 - v))
        elif t == "vn":
            vns.append(v_norm(conv([float(x) for x in parts[1:4]])))
        elif t == "usemtl":
            cur_mat = parts[1] if len(parts) > 1 else None
        elif t == "f":
            corners = []
            for p in parts[1:]:
                ids = p.split("/")

                def ix(k, arr):
                    if len(ids) > k and ids[k]:
                        i = int(ids[k])
                        return i - 1 if i > 0 else len(arr) + i
                    return None
                corners.append((ix(0, vs), ix(1, vts), ix(2, vns)))
            for i in range(1, len(corners) - 1):
                groups.setdefault(cur_mat, []).append((corners[0], corners[i], corners[i + 1]))
    total = 0
    for mat, tris in groups.items():
        tex = forced_tex or mat
        if tex is not None and tex not in mdl.textures and tex not in s.global_textures:
            mdl.warnings.append("OBJ material '%s' has no texture declared - using the current texture" % tex)
            tex = None
        out = []
        for tri in tris:
            pts = [vs[k[0]] for k in tri]
            fn = v_norm(v_cross(v_sub(pts[1], pts[0]), v_sub(pts[2], pts[0])))
            corner = []
            for k, p in zip(tri, pts):
                n = vns[k[2]] if k[2] is not None and k[2] < len(vns) else fn
                uv = vts[k[1]] if k[1] is not None and k[1] < len(vts) else (0.0, 0.0)
                corner.append((p, n, uv))
            out.append(tuple(corner))
        saved = c.kwargs.get("tex")
        if tex is not None:
            c.kwargs["tex"] = tex
        total += emit(c, out)
        if saved is None:
            c.kwargs.pop("tex", None)
        else:
            c.kwargs["tex"] = saved
    return total
