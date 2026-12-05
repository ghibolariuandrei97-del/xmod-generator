"""SMD (Valve studiomdl source) import and export, plus .qc export."""

import math
import os

from ..lang.nodes import truthy
from ..img.image import Image, ImageError, quantize, save_bmp8
from ..img import texgen as T
from . import model as M


class SMDError(Exception):
    pass


def parse_smd(path):
    try:
        with open(path, "r", encoding="latin-1") as f:
            lines = f.read().splitlines()
    except OSError as e:
        raise SMDError("cannot read %s: %s" % (path, e))
    nodes = []
    frames = []
    tris = []
    i = 0
    n = len(lines)

    def clean(s):
        return s.split("//")[0].strip()

    while i < n:
        ln = clean(lines[i])
        i += 1
        if not ln or ln.startswith("version"):
            continue
        if ln == "nodes":
            while i < n and clean(lines[i]) != "end":
                parts = clean(lines[i])
                i += 1
                if not parts:
                    continue
                q1 = parts.index('"')
                q2 = parts.index('"', q1 + 1)
                idx = int(parts[:q1])
                name = parts[q1 + 1:q2]
                parent = int(parts[q2 + 1:].split()[0])
                nodes.append((idx, name, parent))
            i += 1
        elif ln == "skeleton":
            cur = None
            while i < n and clean(lines[i]) != "end":
                parts = clean(lines[i]).split()
                i += 1
                if not parts:
                    continue
                if parts[0] == "time":
                    cur = {}
                    frames.append(cur)
                    continue
                if cur is None:
                    raise SMDError("%s: skeleton data before 'time'" % path)
                vals = [float(x) for x in parts[1:7]]
                cur[int(parts[0])] = (vals[0:3], vals[3:6])
            i += 1
        elif ln == "triangles":
            while i < n:
                mat = clean(lines[i])
                i += 1
                if mat == "end" or i >= n:
                    break
                vs = []
                for _ in range(3):
                    parts = clean(lines[i]).split()
                    i += 1
                    if len(parts) < 9:
                        raise SMDError("%s:%d: bad triangle vertex line" % (path, i))
                    vs.append((int(parts[0]), [float(x) for x in parts[1:4]], [float(x) for x in parts[4:7]],
                               (float(parts[7]), float(parts[8]))))
                tris.append((mat, vs))
        else:
            continue
    return nodes, frames, tris


def import_reference(c, path):
    from ..core.model_api import _model, current_submodel, resolve_texture, _s
    s = _s(c)
    mdl = _model(c).obj
    try:
        nodes, frames, tris = parse_smd(path)
    except (SMDError, ValueError) as e:
        raise c.error(str(e))
    if not nodes:
        raise c.error("%s has no 'nodes' section" % path)
    sc = float(c.opt("scale", 1.0))
    first = frames[0] if frames else {}
    node_to_bone = {}
    for idx, name, parent in nodes:
        bi = mdl.bone_index(name)
        if bi < 0:
            pb = node_to_bone.get(parent, -1) if parent >= 0 else -1
            pos, rot = first.get(idx, ([0, 0, 0], [0, 0, 0]))
            b = M.Bone(name, pb, [p * sc for p in pos], [math.degrees(r) for r in rot])
            mdl.bones.append(b)
            bi = len(mdl.bones) - 1
        node_to_bone[idx] = bi
    smd_dir = os.path.dirname(path)
    for mat in sorted(set(t[0] for t in tris)):
        if mat not in mdl.textures and mat not in s.global_textures:
            img = None
            for cand in (mat, os.path.splitext(mat)[0] + ".png", os.path.splitext(mat)[0] + ".bmp"):
                p = os.path.join(smd_dir, cand)
                if os.path.isfile(p):
                    try:
                        img = Image.load(p)
                    except ImageError:
                        img = None
                    break
            if img is None:
                img = Image(64, 64)
                T.checker(img, 8, (220, 60, 200, 255), (40, 40, 40, 255))
                mdl.warnings.append("texture '%s' for %s not found - using a placeholder" % (mat, os.path.basename(path)))
            mdl.textures[mat] = M.Texture(mat, img, 0)
    sub = current_submodel(c)
    count = 0
    for mat, vs in tris:
        resolve_texture(c, mat)
        corners = []
        for bone, p, nrm, uv in vs:
            corners.append(([x * sc for x in p], nrm, (uv[0], 1.0 - uv[1]), node_to_bone.get(bone, 0)))
        t = s.transform_tris([tuple((cc[0], cc[1], cc[2]) for cc in corners)])[0]
        mesh = sub.mesh_for(mat)
        mesh.tris.append(tuple(M.Vertex(list(t[k][0]), list(t[k][1]), t[k][2], corners[k][3]) for k in range(3)))
        count += 1
    return count


def import_animation(c, mdl, seq, path):
    try:
        nodes, frames, _ = parse_smd(path)
    except (SMDError, ValueError) as e:
        raise c.error(str(e))
    if not frames:
        raise c.error("%s has no skeleton frames" % path)
    sc = float(c.opt("scale", 1.0))
    mapping = {}
    for idx, name, parent in nodes:
        bi = mdl.bone_index(name)
        if bi < 0:
            mdl.warnings.append("animation %s: bone '%s' is not in the model - ignored" % (os.path.basename(path), name))
            continue
        mapping[idx] = bi
    data = []
    prev = [(list(b.pos), list(b.rot)) for b in mdl.bones]
    for fr in frames:
        row = list(prev)
        for idx, (pos, rot) in fr.items():
            bi = mapping.get(idx)
            if bi is None:
                continue
            row[bi] = ([p * sc for p in pos], [math.degrees(r) for r in rot])
        data.append(row)
        prev = row
    seq.frame_data[0] = data
    if seq.frames is None:
        seq.frames = len(data)


# ---- export -------------------------------------------------------------------------

def write_reference_smd(mdl, path):
    out = ["version 1", "nodes"]
    for i, b in enumerate(mdl.bones):
        out.append('%d "%s" %d' % (i, b.name, b.parent))
    out += ["end", "skeleton", "time 0"]
    for i, b in enumerate(mdl.bones):
        out.append("%d %.6f %.6f %.6f %.6f %.6f %.6f" % ((i,) + tuple(b.pos) + tuple(math.radians(r) for r in b.rot)))
    out += ["end", "triangles"]
    for bp in mdl.bodyparts:
        for sm in bp.submodels:
            for tname, mesh in sm.meshes.items():
                mat = tname if tname.lower().endswith(".bmp") else tname + ".bmp"
                for tri in mesh.tris:
                    out.append(mat)
                    for v in tri:
                        out.append("%d %.6f %.6f %.6f %.6f %.6f %.6f %.6f %.6f" % (
                            v.bone, v.pos[0], v.pos[1], v.pos[2], v.normal[0], v.normal[1], v.normal[2],
                            v.uv[0], 1.0 - v.uv[1]))
    out.append("end")
    with open(path, "w") as f:
        f.write("\n".join(out) + "\n")


def write_submodel_smd(mdl, sm, path):
    out = ["version 1", "nodes"]
    for i, b in enumerate(mdl.bones):
        out.append('%d "%s" %d' % (i, b.name, b.parent))
    out += ["end", "skeleton", "time 0"]
    for i, b in enumerate(mdl.bones):
        out.append("%d %.6f %.6f %.6f %.6f %.6f %.6f" % ((i,) + tuple(b.pos) + tuple(math.radians(r) for r in b.rot)))
    out += ["end", "triangles"]
    for tname, mesh in sm.meshes.items():
        mat = tname if tname.lower().endswith(".bmp") else tname + ".bmp"
        for tri in mesh.tris:
            out.append(mat)
            for v in tri:
                out.append("%d %.6f %.6f %.6f %.6f %.6f %.6f %.6f %.6f" % (
                    v.bone, v.pos[0], v.pos[1], v.pos[2], v.normal[0], v.normal[1], v.normal[2], v.uv[0], 1.0 - v.uv[1]))
    out.append("end")
    with open(path, "w") as f:
        f.write("\n".join(out) + "\n")


def write_animation_smd(mdl, seq, path):
    from .writer import evaluate_sequence
    nframes, blends = evaluate_sequence(mdl, seq)
    out = ["version 1", "nodes"]
    for i, b in enumerate(mdl.bones):
        out.append('%d "%s" %d' % (i, b.name, b.parent))
    out += ["end", "skeleton"]
    for f, row in enumerate(blends[0]):
        out.append("time %d" % f)
        for i, (pos, rot) in enumerate(row):
            out.append("%d %.6f %.6f %.6f %.6f %.6f %.6f" % ((i,) + tuple(pos) + tuple(math.radians(r) for r in rot)))
    out.append("end")
    with open(path, "w") as f:
        f.write("\n".join(out) + "\n")


def export_qc(mdl, out_dir):
    """Write SMDs, BMP textures and a .qc so the model can also be built with Valve's studiomdl."""
    os.makedirs(out_dir, exist_ok=True)
    base = os.path.basename(mdl.output or mdl.name)
    if base.lower().endswith(".mdl"):
        base = base[:-4]
    for tname, tex in mdl.textures.items():
        masked = bool(tex.flags & M.TEXTURE_FLAGS["masked"])
        img = tex.image
        if img.w % 4:
            img = img.resized((img.w + 3) & ~3, img.h)
        idx, pal = quantize(img, 256, 255 if masked else None)
        fn = tname if tname.lower().endswith(".bmp") else tname + ".bmp"
        save_bmp8(os.path.join(out_dir, fn), img.w, img.h, idx, pal)
    qc = ['$modelname "%s.mdl"' % base, '$cd "."', '$cdtexture "."', "$scale 1.0"]
    if any(abs(x) > 1e-6 for x in mdl.eye):
        qc.append("$eyeposition %g %g %g" % tuple(mdl.eye))
    for bp in mdl.bodyparts:
        if len(bp.submodels) == 1:
            fn = "%s_%s" % (base, bp.submodels[0].name)
            write_submodel_smd(mdl, bp.submodels[0], os.path.join(out_dir, fn + ".smd"))
            qc.append('$body "%s" "%s"' % (bp.name, fn))
        else:
            qc.append('$bodygroup "%s"' % bp.name)
            qc.append("{")
            for sm in bp.submodels:
                if not sm.meshes:
                    qc.append("    blank")
                    continue
                fn = "%s_%s_%s" % (base, bp.name, sm.name)
                write_submodel_smd(mdl, sm, os.path.join(out_dir, fn + ".smd"))
                qc.append('    studio "%s"' % fn)
            qc.append("}")
    for tname, tex in mdl.textures.items():
        flags = [k for k, v in M.TEXTURE_FLAGS.items() if tex.flags & v and k in ("chrome", "fullbright", "masked", "additive", "flatshade")]
        fn = tname if tname.lower().endswith(".bmp") else tname + ".bmp"
        for fl in flags:
            qc.append('$texrendermode "%s" %s' % (fn, fl))
    for a in mdl.attachments:
        qc.append('$attachment %d "%s" %g %g %g' % (mdl.attachments.index(a), mdl.bones[a.bone].name, a.pos[0], a.pos[1], a.pos[2]))
    for seq in mdl.sequences:
        fn = "%s_anim_%s" % (base, seq.name)
        write_animation_smd(mdl, seq, os.path.join(out_dir, fn + ".smd"))
        line = '$sequence "%s" "%s" fps %g' % (seq.name, fn, seq.fps)
        if seq.loop:
            line += " loop"
        for fr, ev, opt in seq.events:
            line += ' { event %d %d "%s" }' % (ev, fr, opt)
        qc.append(line)
    path = os.path.join(out_dir, base + ".qc")
    with open(path, "w") as f:
        f.write("// generated by xmod Generator\n" + "\n".join(qc) + "\n")
    return path
