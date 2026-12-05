"""Native GoldSrc studio model (.mdl, IDST version 10) writer.

Layout and encoding mirror Valve's studiomdl (HL SDK utils/studiomdl):
  header, bones, bone controllers, attachments, hitboxes, sequences, events,
  pivots, sequence groups, animations, bodyparts, models, vertex/normal info,
  vertices, normals, meshes, triangle commands, textures, skin refs,
  texture pixel data (always last - engines may drop everything after
  texturedataindex).
"""

import math
import struct

from ..mathx import (angle_matrix, m_concat, m_transform, m_rotate, m_invert, v_norm)
from ..img.image import quantize
from . import model as M
from .strips import build_commands


class MDLWriteError(Exception):
    pass


def _name(s, n):
    b = s.encode("ascii", "replace")[: n - 1]
    return b.ljust(n, b"\0")


def _align(buf):
    while len(buf) % 4:
        buf.append(0)


def ease(t, kind):
    if kind == "step":
        return 0.0
    if kind == "smooth":
        return t * t * (3 - 2 * t)
    if kind == "in":
        return t * t
    if kind == "out":
        return 1 - (1 - t) * (1 - t)
    return t


def sample_track(keys, frame, attr, default):
    """keys: sorted list of Key with attr set. ease 'spline' = Catmull-Rom through the neighbour keys."""
    if not keys:
        return default
    if frame <= keys[0].frame:
        return getattr(keys[0], attr)
    if frame >= keys[-1].frame:
        return getattr(keys[-1], attr)
    for i in range(len(keys) - 1):
        a, b = keys[i], keys[i + 1]
        if a.frame <= frame <= b.frame:
            span = b.frame - a.frame
            t = 0.0 if span == 0 else (frame - a.frame) / float(span)
            va, vb = getattr(a, attr), getattr(b, attr)
            if b.ease == "spline":
                p0 = getattr(keys[i - 1], attr) if i > 0 else va
                p3 = getattr(keys[i + 2], attr) if i + 2 < len(keys) else vb
                t2, t3 = t * t, t * t * t
                return [0.5 * (2 * va[k] + (-p0[k] + vb[k]) * t + (2 * p0[k] - 5 * va[k] + 4 * vb[k] - p3[k]) * t2
                               + (-p0[k] + 3 * va[k] - 3 * vb[k] + p3[k]) * t3) for k in range(3)]
            t = ease(t, b.ease)
            return [va[k] + (vb[k] - va[k]) * t for k in range(3)]
    return getattr(keys[-1], attr)


def sequence_frame_count(seq):
    if seq.frames:
        return max(1, int(seq.frames))
    n = 1
    for b, blend in enumerate(seq.blends):
        fd = seq.frame_data[b] if b < len(seq.frame_data) else None
        if fd:
            n = max(n, len(fd))
        for keys in blend.values():
            for k in keys:
                n = max(n, int(math.ceil(k.frame)) + 1)
    for ev in seq.events:
        n = max(n, ev[0] + 1)
    return n


def evaluate_sequence(mdl, seq):
    """Returns per blend: list[frame] -> list[bone] -> (pos[3], rot_deg[3])."""
    nframes = sequence_frame_count(seq)
    out = []
    for b, blend in enumerate(seq.blends):
        fd = seq.frame_data[b] if b < len(seq.frame_data) else None
        tracks = {}
        for bi, keys in blend.items():
            pk = sorted([k for k in keys if k.pos is not None], key=lambda k: k.frame)
            rk = sorted([k for k in keys if k.rot is not None], key=lambda k: k.frame)
            tracks[bi] = (pk, rk)
        frames = []
        for f in range(nframes):
            row = []
            for bi, bone in enumerate(mdl.bones):
                if fd:
                    src = fd[min(f, len(fd) - 1)]
                    pos, rot = src[bi] if bi < len(src) else (bone.pos, bone.rot)
                else:
                    pos, rot = bone.pos, bone.rot
                if bi in tracks:
                    pk, rk = tracks[bi]
                    pos = sample_track(pk, f, "pos", pos)
                    rot = sample_track(rk, f, "rot", rot)
                row.append((list(pos), list(rot)))
            for (hi, src, amount) in getattr(mdl, "helpers", ()):
                sb = mdl.bones[src]
                srot = row[src][1]
                hb = mdl.bones[hi]
                row[hi] = (list(row[hi][0]), [hb.rot[k] + (srot[k] - sb.rot[k]) * amount for k in range(3)])
            frames.append(row)
        out.append(frames)
    return nframes, out


def bone_world_matrices(bones, pose):
    """pose: list of (pos, rot_deg) per bone."""
    mats = []
    for i, b in enumerate(bones):
        pos, rot = pose[i]
        m = angle_matrix(rot)
        m[0][3], m[1][3], m[2][3] = pos
        if b.parent >= 0:
            m = m_concat(mats[b.parent], m)
        mats.append(m)
    return mats


def _wrap_pi(v):
    while v >= math.pi:
        v -= math.pi * 2
    while v < -math.pi:
        v += math.pi * 2
    return v


def encode_channel(values):
    """RLE-encode int16 values into mstudioanimvalue_t shorts (as Python ints)."""
    out = []
    i = 0
    n = len(values)
    while i < n:
        run_vals = [values[i]]
        total = 1
        i += 1
        while i < n and total < 255:
            v = values[i]
            if v == run_vals[-1]:
                total += 1
                i += 1
                continue
            if total > len(run_vals):
                break  # tail repeat in progress - start a new run
            run_vals.append(v)
            total += 1
            i += 1
        out.append(("hdr", len(run_vals), total))
        out.extend(("val", v) for v in run_vals)
    data = bytearray()
    for item in out:
        if item[0] == "hdr":
            data += struct.pack("<BB", item[1], item[2])
        else:
            data += struct.pack("<h", item[1])
    return bytes(data)


def prepare_texture(tex, warnings):
    img = tex.image
    w, h = img.w, img.h
    if w > 1024 or h > 1024:
        raise MDLWriteError("texture '%s' is %dx%d - maximum is 1024 (512 recommended)" % (tex.name, w, h))
    if w % 4:
        nw = (w + 3) & ~3
        warnings.append("texture '%s' width %d is not a multiple of 4 - resized to %d" % (tex.name, w, nw))
        img = img.resized(nw, h)
        w = nw
    masked = bool(tex.flags & M.TEXTURE_FLAGS["masked"])
    if masked:
        img = img.blue_to_alpha()
    idx, pal = quantize(img, 256, 255 if masked else None)
    return w, h, idx, pal


def _vkey(v):
    p = v.pos
    return (round(p[0], 4), round(p[1], 4), round(p[2], 4), v.bone)


def auto_split(mdl, limit=2000):
    """GoldSrc allows 2048 vertices per submodel. Big single-choice body parts are split into
    extra body parts automatically (each is drawn, so the model looks the same)."""
    new_parts = []
    for bp in mdl.bodyparts:
        for sm in bp.submodels:
            keys = set()
            for mesh in sm.meshes.values():
                for t in mesh.tris:
                    for v in t:
                        keys.add(_vkey(v))
            if len(keys) <= M.MAXSTUDIOVERTS:
                continue
            if len(bp.submodels) > 1:
                raise MDLWriteError("submodel '%s' of body group '%s' has %d vertices (max %d per submodel); split body groups "
                                    "can't be split automatically - use fewer segments or simpler shapes in that group"
                                    % (sm.name, bp.name, len(keys), M.MAXSTUDIOVERTS))
            chunks = []
            cur = M.SubModel(sm.name)
            cur_keys = set()
            for tname, mesh in sm.meshes.items():
                for t in mesh.tris:
                    tk = [_vkey(v) for v in t]
                    extra = sum(1 for k in tk if k not in cur_keys)
                    if len(cur_keys) + extra > limit:
                        chunks.append(cur)
                        cur = M.SubModel(sm.name)
                        cur_keys = set()
                    cur.mesh_for(tname).tris.append(t)
                    cur_keys.update(tk)
            chunks.append(cur)
            sm.meshes = chunks[0].meshes
            for i, ch in enumerate(chunks[1:]):
                part = M.BodyPart("%s_part%d" % (bp.name, i + 2))
                ch.name = "%s_%d" % (sm.name, i + 2)
                part.submodels.append(ch)
                new_parts.append(part)
            mdl.warnings.append("note: '%s' had %d vertices - split automatically into %d parts (GoldSrc max 2048 per part)"
                                % (bp.name, len(keys), len(chunks)))
    mdl.bodyparts.extend(new_parts)
    if len(mdl.bodyparts) > M.MAXSTUDIOBODYPARTS:
        raise MDLWriteError("model is too big: %d parts needed (GoldSrc max 32 x 2048 vertices)" % len(mdl.bodyparts))


def write_mdl(mdl):
    """Compile ModelData -> (bytes, stats). Raises MDLWriteError on fatal problems."""
    warnings = mdl.warnings
    mdl.ensure_root_bone()
    auto_split(mdl)
    bones = mdl.bones
    nb = len(bones)
    if nb > M.MAXSTUDIOBONES:
        raise MDLWriteError("too many bones (%d, max %d)" % (nb, M.MAXSTUDIOBONES))
    for i, b in enumerate(bones):
        if b.parent >= i:
            raise MDLWriteError("bone '%s' must be declared after its parent" % b.name)

    if not mdl.bodyparts or not any(sm.meshes for bp in mdl.bodyparts for sm in bp.submodels):
        raise MDLWriteError("model has no geometry - add a mesh() with some shapes")

    if not mdl.sequences:
        s = M.Sequence("idle")
        s.frames = 1
        s.loop = True
        mdl.sequences.append(s)

    # ---- textures ----------------------------------------------------------------
    tex_names = list(mdl.textures.keys())
    used_textures = set()
    for bp in mdl.bodyparts:
        for sm in bp.submodels:
            for tname in sm.meshes:
                if tname not in mdl.textures:
                    raise MDLWriteError("mesh uses unknown texture '%s' - declare it with texture(\"%s\", w, h) { ... }" % (tname, tname))
                used_textures.add(tname)
    for fam in mdl.skin_families:
        for a, b in fam.items():
            if a not in mdl.textures or b not in mdl.textures:
                raise MDLWriteError("skin family references unknown texture '%s'" % (a if a not in mdl.textures else b))
    for t in tex_names:
        if t not in used_textures and not any(t in fam.values() for fam in mdl.skin_families):
            warnings.append("texture '%s' is declared but never used" % t)
    if len(tex_names) > M.MAXSTUDIOSKINS:
        raise MDLWriteError("too many textures (%d, max %d)" % (len(tex_names), M.MAXSTUDIOSKINS))
    tex_index = {n: i for i, n in enumerate(tex_names)}
    prepared = [prepare_texture(mdl.textures[n], warnings) for n in tex_names]

    # ---- default pose ------------------------------------------------------------
    default_pose = [(b.pos, b.rot) for b in bones]
    world = bone_world_matrices(bones, default_pose)
    inv_world = [m_invert(m) for m in world]

    # ---- geometry ------------------------------------------------------------------
    bone_local_bounds = [None] * nb
    built_models = []   # per bodypart: list of dicts
    total_tris = 0
    for bp in mdl.bodyparts:
        if not bp.submodels:
            raise MDLWriteError("body part '%s' has no submodels" % bp.name)
        if len(bp.submodels) > M.MAXSTUDIOMODELS:
            raise MDLWriteError("body part '%s' has too many submodels" % bp.name)
        bms = []
        for sm in bp.submodels:
            verts = []
            vmap = {}
            meshes = []
            radius = 0.0
            for tname, mesh in sm.meshes.items():
                if not mesh.tris:
                    continue
                tw, th = prepared[tex_index[tname]][0], prepared[tex_index[tname]][1]
                norms = []
                nmap = {}
                tris = []
                for tri in mesh.tris:
                    tv = []
                    for v in (tri[2], tri[1], tri[0]):  # studiomdl stores triangles reversed
                        if v.bone < 0 or v.bone >= nb:
                            raise MDLWriteError("vertex uses invalid bone index %d" % v.bone)
                        p = v.pos
                        key = (round(p[0], 4), round(p[1], 4), round(p[2], 4), v.bone)
                        vi = vmap.get(key)
                        if vi is None:
                            vi = len(verts)
                            vmap[key] = vi
                            local = m_transform(inv_world[v.bone], p)
                            verts.append((local, v.bone))
                            radius = max(radius, math.sqrt(p[0] ** 2 + p[1] ** 2 + p[2] ** 2))
                            bb = bone_local_bounds[v.bone]
                            if bb is None:
                                bone_local_bounds[v.bone] = [list(local), list(local)]
                            else:
                                for k in range(3):
                                    bb[0][k] = min(bb[0][k], local[k])
                                    bb[1][k] = max(bb[1][k], local[k])
                        n = v_norm(v.normal)
                        nkey = (round(n[0], 3), round(n[1], 3), round(n[2], 3), v.bone)
                        ni = nmap.get(nkey)
                        if ni is None:
                            ni = len(norms)
                            nmap[nkey] = ni
                            norms.append((v_norm(m_rotate(inv_world[v.bone], n)), v.bone))
                        s = int(round(v.uv[0] * (tw - 1)))
                        t = int(round(v.uv[1] * (th - 1)))
                        s = max(-32768, min(32767, s))
                        t = max(-32768, min(32767, t))
                        tv.append((vi, ni, s, t))
                    tris.append(tuple(tv))
                if len(tris) > M.MAXSTUDIOTRIANGLES:
                    raise MDLWriteError("mesh '%s' in '%s' has too many triangles (%d)" % (tname, sm.name, len(tris)))
                meshes.append({"skinref": tex_index[tname], "tris": tris, "norms": norms})
                total_tris += len(tris)
            if len(verts) > M.MAXSTUDIOVERTS:
                raise MDLWriteError("submodel '%s' has %d vertices (max %d) - split it into more submodels/body parts"
                                    % (sm.name, len(verts), M.MAXSTUDIOVERTS))
            if len(meshes) > M.MAXSTUDIOMESHES:
                raise MDLWriteError("submodel '%s' has too many meshes" % sm.name)
            bms.append({"name": sm.name, "verts": verts, "meshes": meshes, "radius": radius})
        built_models.append((bp, bms))

    # ---- animations ---------------------------------------------------------------
    seq_frames = []
    for seq in mdl.sequences:
        nframes, blends = evaluate_sequence(mdl, seq)
        seq_frames.append((nframes, blends))

    pos_scale = [[1.0 / 32.0] * 3 for _ in range(nb)]
    rot_scale = [[1.0 / 32.0] * 3 for _ in range(nb)]
    for bi, bone in enumerate(bones):
        base_rot = [math.radians(a) for a in bone.rot]
        for k in range(6):
            minv, maxv = 999999.0, -999999.0
            for nframes, blends in seq_frames:
                for frames in blends:
                    for row in frames:
                        pos, rot = row[bi]
                        if k < 3:
                            v = pos[k] - bone.pos[k]
                        else:
                            v = _wrap_pi(math.radians(rot[k - 3]) - base_rot[k - 3])
                        minv = min(minv, v)
                        maxv = max(maxv, v)
            if minv < maxv:
                sc = (minv / -32768.0) if -minv > maxv else (maxv / 32767.0)
            else:
                sc = 1.0 / 32.0
            if sc <= 0:
                sc = 1.0 / 32.0
            if k < 3:
                pos_scale[bi][k] = sc
            else:
                rot_scale[bi][k - 3] = sc

    # ---- build file -------------------------------------------------------------------
    buf = bytearray(244)
    hdr = {}

    # bones
    hdr["boneindex"] = len(buf)
    for i, b in enumerate(bones):
        buf += _name(b.name, 32)
        buf += struct.pack("<ii", b.parent, 0)
        buf += struct.pack("<6i", *b.controllers)
        buf += struct.pack("<6f", b.pos[0], b.pos[1], b.pos[2],
                           math.radians(b.rot[0]), math.radians(b.rot[1]), math.radians(b.rot[2]))
        buf += struct.pack("<6f", *(pos_scale[i] + rot_scale[i]))
    _align(buf)

    # bone controllers
    hdr["bonecontrollerindex"] = len(buf)
    for c in mdl.controllers:
        buf += struct.pack("<iiffii", c.bone, c.type, c.start, c.end, c.rest, c.index)
    _align(buf)

    # attachments
    hdr["attachmentindex"] = len(buf)
    for a in mdl.attachments:
        org = m_transform(inv_world[a.bone], a.pos) if not getattr(a, "local", False) else a.pos
        buf += _name(a.name, 32) + struct.pack("<ii", 0, a.bone)
        buf += struct.pack("<3f", *org) + struct.pack("<9f", *([0.0] * 9))
    _align(buf)

    # hitboxes
    hitboxes = list(mdl.hitboxes)
    if not hitboxes and mdl.auto_hitboxes:
        groups = getattr(mdl, "hitgroups", {})
        for bi in range(nb):
            bb = bone_local_bounds[bi]
            if bb is None:
                continue
            mn = [min(bb[0][k], bb[1][k] - 1.0) for k in range(3)]
            mx = [max(bb[1][k], bb[0][k] + 1.0) for k in range(3)]
            hitboxes.append(M.Hitbox(bi, groups.get(bi, 0), mn, mx))
    hdr["hitboxindex"] = len(buf)
    for h in hitboxes:
        buf += struct.pack("<ii3f3f", h.bone, h.group, *(list(h.bbmin) + list(h.bbmax)))
    _align(buf)

    # sequences (descs written later once anim offsets known) - reserve
    hdr["seqindex"] = len(buf)
    seq_desc_ofs = len(buf)
    buf += bytes(176 * len(mdl.sequences))
    _align(buf)

    # events
    event_ofs = []
    for seq in mdl.sequences:
        event_ofs.append(len(buf))
        for fr, ev, opt in sorted(seq.events, key=lambda e: e[0]):
            buf += struct.pack("<iii", int(fr), int(ev), 0) + _name(opt, 64)
    _align(buf)

    # pivots
    pivot_ofs = []
    for seq in mdl.sequences:
        pivot_ofs.append(len(buf))
        for org, st, en in seq.pivots:
            buf += struct.pack("<3fii", org[0], org[1], org[2], st, en)
    _align(buf)

    # sequence group (single, embedded)
    hdr["seqgroupindex"] = len(buf)
    buf += _name("default", 32) + _name("", 64) + struct.pack("<ii", 0, 0)
    _align(buf)

    # animations
    anim_ofs = []
    seq_bounds = []
    for si, seq in enumerate(mdl.sequences):
        nframes, blends = seq_frames[si]
        anim_ofs.append(len(buf))
        bmin = [99999.0] * 3
        bmax = [-99999.0] * 3
        nblend = len(blends)
        structs = bytearray(12 * nb * nblend)
        values = bytearray()
        for b_i, frames in enumerate(blends):
            for bi, bone in enumerate(bones):
                base_rot = [math.radians(a) for a in bone.rot]
                offs = [0] * 6
                for k in range(6):
                    ints = []
                    for row in frames:
                        pos, rot = row[bi]
                        if k < 3:
                            v = (pos[k] - bone.pos[k]) / pos_scale[bi][k]
                        else:
                            v = _wrap_pi(math.radians(rot[k - 3]) - base_rot[k - 3]) / rot_scale[bi][k - 3]
                        ints.append(max(-32768, min(32767, int(round(v)))))
                    if not any(ints):
                        continue
                    data = encode_channel(ints)
                    struct_pos = (b_i * nb + bi) * 12
                    rel = 12 * nb * nblend + len(values) - struct_pos
                    if rel > 65535:
                        raise MDLWriteError("sequence '%s' is too long/complex for one animation block "
                                            "(split it or reduce frames)" % seq.name)
                    offs[k] = rel
                    values += data
                structs[(b_i * nb + bi) * 12:(b_i * nb + bi + 1) * 12] = struct.pack("<6H", *offs)
        buf += structs + values
        _align(buf)
        for frames in blends:
            # bounds
            for row in frames[:: max(1, len(frames) // 64)] + [frames[-1]]:
                mats = bone_world_matrices(bones, row)
                for bi in range(nb):
                    bb = bone_local_bounds[bi]
                    if bb is None:
                        continue
                    for cx in (bb[0][0], bb[1][0]):
                        for cy in (bb[0][1], bb[1][1]):
                            for cz in (bb[0][2], bb[1][2]):
                                p = m_transform(mats[bi], [cx, cy, cz])
                                for k in range(3):
                                    bmin[k] = min(bmin[k], p[k])
                                    bmax[k] = max(bmax[k], p[k])
        if bmin[0] > bmax[0]:
            bmin, bmax = [0.0] * 3, [0.0] * 3
        seq_bounds.append((bmin, bmax))

    # bodyparts
    hdr["bodypartindex"] = len(buf)
    bodypart_ofs = len(buf)
    buf += bytes(76 * len(built_models))
    _align(buf)
    model_struct_ofs = []
    for bp, bms in built_models:
        model_struct_ofs.append(len(buf))
        buf += bytes(112 * len(bms))
    _align(buf)

    model_fields = []  # per model: dict of offsets
    for bp, bms in built_models:
        for bm in bms:
            f = {}
            # vertex bone info
            f["vertinfoindex"] = len(buf)
            buf += bytes(b for _, b in bm["verts"])
            _align(buf)
            f["norminfoindex"] = len(buf)
            for mesh in bm["meshes"]:
                buf += bytes(b for _, b in mesh["norms"])
            _align(buf)
            f["vertindex"] = len(buf)
            for p, _ in bm["verts"]:
                buf += struct.pack("<3f", *p)
            f["normindex"] = len(buf)
            for mesh in bm["meshes"]:
                for n, _ in mesh["norms"]:
                    buf += struct.pack("<3f", *n)
            _align(buf)
            f["meshindex"] = len(buf)
            mesh_struct_ofs = len(buf)
            buf += bytes(20 * len(bm["meshes"]))
            _align(buf)
            norm_base = 0
            mesh_structs = []
            for mesh in bm["meshes"]:
                tri_ofs = len(buf)
                # remap normal indices to model-wide normal array
                tris = [tuple((vi, ni + norm_base, s, t) for (vi, ni, s, t) in tri) for tri in mesh["tris"]]
                cmds = build_commands(tris)
                buf += struct.pack("<%dh" % len(cmds), *cmds)
                _align(buf)
                mesh_structs.append(struct.pack("<iiiii", len(mesh["tris"]), tri_ofs, mesh["skinref"],
                                                len(mesh["norms"]), 0))
                norm_base += len(mesh["norms"])
            buf[mesh_struct_ofs:mesh_struct_ofs + 20 * len(mesh_structs)] = b"".join(mesh_structs)
            f["numnorms"] = norm_base
            model_fields.append(f)

    # fill bodypart + model structs
    mi = 0
    base = 1
    for pi, (bp, bms) in enumerate(built_models):
        o = bodypart_ofs + pi * 76
        buf[o:o + 76] = _name(bp.name, 64) + struct.pack("<iii", len(bms), base, model_struct_ofs[pi])
        base *= len(bms)
        for j, bm in enumerate(bms):
            f = model_fields[mi]
            mi += 1
            o = model_struct_ofs[pi] + j * 112
            buf[o:o + 112] = (_name(bm["name"], 64) + struct.pack(
                "<ifiiiiiiiiii", 0, bm["radius"], len(bm["meshes"]), f["meshindex"],
                len(bm["verts"]), f["vertinfoindex"], f["vertindex"],
                f["numnorms"], f["norminfoindex"], f["normindex"], 0, 0))

    # textures
    hdr["textureindex"] = len(buf)
    tex_struct_ofs = len(buf)
    buf += bytes(80 * len(tex_names))
    _align(buf)
    # skin families
    hdr["skinindex"] = len(buf)
    families = [list(range(len(tex_names)))]
    for fam in mdl.skin_families:
        row = []
        for i, n in enumerate(tex_names):
            row.append(tex_index[fam[n]] if n in fam else i)
        families.append(row)
    for row in families:
        buf += struct.pack("<%dh" % len(row), *row)
    _align(buf)
    hdr["texturedataindex"] = len(buf)
    for i, n in enumerate(tex_names):
        w, h, idx, pal = prepared[i]
        data_ofs = len(buf)
        buf += bytes(idx)
        for r, g, b in pal[:256]:
            buf += bytes((r, g, b))
        o = tex_struct_ofs + i * 80
        buf[o:o + 80] = _name(n, 64) + struct.pack("<iiii", mdl.textures[n].flags, w, h, data_ofs)
    _align(buf)

    # sequence descriptors
    for si, seq in enumerate(mdl.sequences):
        nframes, blends = seq_frames[si]
        bmin, bmax = seq_bounds[si]
        d = _name(seq.name, 32)
        d += struct.pack("<fiiiii", float(seq.fps), 1 if seq.loop else 0, seq.activity, seq.actweight,
                         len(seq.events), event_ofs[si])
        d += struct.pack("<iii", nframes, len(seq.pivots), pivot_ofs[si])
        d += struct.pack("<ii", seq.motiontype, 0)
        d += struct.pack("<3f", *seq.linear)
        d += struct.pack("<ii", 0, 0)
        d += struct.pack("<3f3f", *(bmin + bmax))
        d += struct.pack("<ii", len(blends), anim_ofs[si])
        d += struct.pack("<2i2f2f", seq.blendtype[0], seq.blendtype[1], seq.blendstart[0], seq.blendstart[1],
                         seq.blendend[0], seq.blendend[1])
        d += struct.pack("<iiiiii", 0, 0, seq.entrynode, seq.exitnode, seq.nodeflags, seq.nextseq)
        assert len(d) == 176, len(d)
        o = seq_desc_ofs + si * 176
        buf[o:o + 176] = d

    # header
    hull_min, hull_max = mdl.hull_min, mdl.hull_max
    cmin, cmax = (mdl.bbox if mdl.bbox else ([0.0] * 3, [0.0] * 3))
    name = (mdl.output or mdl.name)
    if not name.lower().endswith(".mdl"):
        name += ".mdl"
    h = b"IDST" + struct.pack("<i", 10) + _name(name, 64) + struct.pack("<i", len(buf))
    h += struct.pack("<3f3f3f3f3f", *(list(mdl.eye) + list(hull_min) + list(hull_max) + list(cmin) + list(cmax)))
    h += struct.pack("<i", mdl.flags)
    h += struct.pack("<ii", nb, hdr["boneindex"])
    h += struct.pack("<ii", len(mdl.controllers), hdr["bonecontrollerindex"])
    h += struct.pack("<ii", len(hitboxes), hdr["hitboxindex"])
    h += struct.pack("<ii", len(mdl.sequences), hdr["seqindex"])
    h += struct.pack("<ii", 1, hdr["seqgroupindex"])
    h += struct.pack("<iii", len(tex_names), hdr["textureindex"], hdr["texturedataindex"])
    h += struct.pack("<iii", len(tex_names), len(families), hdr["skinindex"])
    h += struct.pack("<ii", len(built_models), hdr["bodypartindex"])
    h += struct.pack("<ii", len(mdl.attachments), hdr["attachmentindex"])
    h += struct.pack("<iiii", 0, 0, 0, 0)
    h += struct.pack("<ii", 0, 0)
    assert len(h) == 244, len(h)
    buf[0:244] = h

    stats = {
        "bones": nb, "textures": len(tex_names), "sequences": len(mdl.sequences),
        "bodyparts": len(built_models), "triangles": total_tris,
        "vertices": sum(len(bm["verts"]) for _, bms in built_models for bm in bms),
        "hitboxes": len(hitboxes), "skin_families": len(families), "size": len(buf),
    }
    return bytes(buf), stats
