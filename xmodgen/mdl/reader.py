"""GoldSrc .mdl (v10) reader + validator. Decodes data the same way the engine does."""

import math
import struct

from ..mathx import angle_quaternion, quaternion_matrix, m_concat, m_transform, m_rotate
from ..lang.errors import Diagnostics
from .strips import decode_commands
from . import model as M


class MDLReadError(Exception):
    pass


def _cstr(b):
    return b.split(b"\0")[0].decode("ascii", "replace")


class StudioModel:
    def __init__(self, data, name="model.mdl"):
        self.data = data
        self.fname = name
        self.diag = Diagnostics()
        self._parse()

    def _u(self, fmt, ofs):
        size = struct.calcsize(fmt)
        if ofs < 0 or ofs + size > len(self.data):
            raise MDLReadError("read past end of file at offset %d" % ofs)
        return struct.unpack_from(fmt, self.data, ofs)

    def _check_range(self, what, ofs, count, size):
        if count < 0:
            self.diag.error("%s: negative count %d" % (what, count))
            return False
        if count and (ofs <= 0 or ofs + count * size > len(self.data)):
            self.diag.error("%s: data out of file bounds (offset %d, %d x %d bytes, file %d)" % (what, ofs, count, size, len(self.data)))
            return False
        return True

    def _parse(self):
        d = self.data
        if len(d) < 244:
            raise MDLReadError("file too small to be a model")
        ident, ver = struct.unpack_from("<4si", d, 0)
        if ident == b"IDSQ":
            raise MDLReadError("this is a sequence-group file (xxx01.mdl), not a model")
        if ident != b"IDST":
            raise MDLReadError("not a studio model (bad magic %r)" % ident)
        if ver != 10:
            raise MDLReadError("unsupported version %d (GoldSrc uses 10)" % ver)
        self.name = _cstr(d[8:72])
        (self.length,) = self._u("<i", 72)
        f = self._u("<15f", 76)
        self.eye = list(f[0:3])
        self.hull_min, self.hull_max = list(f[3:6]), list(f[6:9])
        self.bbmin, self.bbmax = list(f[9:12]), list(f[12:15])
        vals = self._u("<27i", 136)
        (self.flags, self.numbones, self.boneindex, self.numbonecontrollers, self.bonecontrollerindex,
         self.numhitboxes, self.hitboxindex, self.numseq, self.seqindex, self.numseqgroups, self.seqgroupindex,
         self.numtextures, self.textureindex, self.texturedataindex, self.numskinref, self.numskinfamilies,
         self.skinindex, self.numbodyparts, self.bodypartindex, self.numattachments, self.attachmentindex,
         self.soundtable, self.soundindex, self.soundgroups, self.soundgroupindex, self.numtransitions,
         self.transitionindex) = vals
        if self.length != len(d):
            self.diag.warn("header length %d does not match file size %d" % (self.length, len(d)))

        # bones
        self.bones = []
        if self._check_range("bones", self.boneindex, self.numbones, 112):
            for i in range(self.numbones):
                o = self.boneindex + i * 112
                name = _cstr(d[o:o + 32])
                parent, flags = self._u("<ii", o + 32)
                ctl = list(self._u("<6i", o + 40))
                value = list(self._u("<6f", o + 64))
                scale = list(self._u("<6f", o + 88))
                if parent >= i:
                    self.diag.error("bone %d '%s' has parent %d which is not before it" % (i, name, parent))
                self.bones.append({"name": name, "parent": parent, "ctl": ctl, "value": value, "scale": scale})
        if self.numbones > M.MAXSTUDIOBONES:
            self.diag.error("too many bones (%d)" % self.numbones)

        self.controllers = []
        if self._check_range("bone controllers", self.bonecontrollerindex, self.numbonecontrollers, 24):
            for i in range(self.numbonecontrollers):
                self.controllers.append(self._u("<iiffii", self.bonecontrollerindex + i * 24))

        self.hitboxes = []
        if self._check_range("hitboxes", self.hitboxindex, self.numhitboxes, 32):
            for i in range(self.numhitboxes):
                b, g, *bb = self._u("<ii6f", self.hitboxindex + i * 32)
                if b < 0 or b >= self.numbones:
                    self.diag.error("hitbox %d uses invalid bone %d" % (i, b))
                self.hitboxes.append((b, g, bb[:3], bb[3:]))

        self.attachments = []
        if self._check_range("attachments", self.attachmentindex, self.numattachments, 88):
            for i in range(self.numattachments):
                o = self.attachmentindex + i * 88
                name = _cstr(d[o:o + 32])
                typ, bone = self._u("<ii", o + 32)
                org = list(self._u("<3f", o + 40))
                self.attachments.append((name, bone, org))

        # sequences
        self.sequences = []
        if self._check_range("sequences", self.seqindex, self.numseq, 176):
            for i in range(self.numseq):
                o = self.seqindex + i * 176
                s = {"name": _cstr(d[o:o + 32])}
                (s["fps"], s["flags"], s["activity"], s["actweight"], s["numevents"], s["eventindex"],
                 s["numframes"], s["numpivots"], s["pivotindex"], s["motiontype"], s["motionbone"]) = \
                    self._u("<fiiiiiiiiii", o + 32)
                s["linear"] = list(self._u("<3f", o + 76))
                s["bbmin"] = list(self._u("<3f", o + 96))
                s["bbmax"] = list(self._u("<3f", o + 108))
                s["numblends"], s["animindex"] = self._u("<ii", o + 120)
                s["blendtype"] = list(self._u("<2i", o + 128))
                s["blendstart"] = list(self._u("<2f", o + 136))
                s["blendend"] = list(self._u("<2f", o + 144))
                s["seqgroup"] = self._u("<i", o + 156)[0]
                s["nextseq"] = self._u("<i", o + 172)[0]
                s["events"] = []
                if s["numframes"] < 1:
                    self.diag.error("sequence '%s' has %d frames" % (s["name"], s["numframes"]))
                if self._check_range("events of '%s'" % s["name"], s["eventindex"], s["numevents"], 76):
                    for e in range(s["numevents"]):
                        eo = s["eventindex"] + e * 76
                        fr, ev, ty = self._u("<iii", eo)
                        s["events"].append((fr, ev, _cstr(d[eo + 12:eo + 76])))
                if s["seqgroup"] != 0:
                    self.diag.warn("sequence '%s' uses external sequence group %d (not checked)" % (s["name"], s["seqgroup"]))
                elif not self._check_range("animation of '%s'" % s["name"], s["animindex"], self.numbones * max(1, s["numblends"]), 12):
                    pass
                self.sequences.append(s)

        # textures
        self.textures = []
        if self._check_range("textures", self.textureindex, self.numtextures, 80):
            for i in range(self.numtextures):
                o = self.textureindex + i * 80
                name = _cstr(d[o:o + 64])
                flags, w, h, idx = self._u("<iiii", o + 64)
                t = {"name": name, "flags": flags, "width": w, "height": h, "index": idx}
                if w <= 0 or h <= 0:
                    self.diag.error("texture '%s' has invalid size %dx%d" % (name, w, h))
                elif idx + w * h + 768 > len(d):
                    self.diag.error("texture '%s' pixel data is outside the file" % name)
                elif idx < self.texturedataindex:
                    self.diag.warn("texture '%s' data is before texturedataindex (engines may discard it)" % name)
                self.textures.append(t)
        self.skins = []
        if self.numskinref and self._check_range("skin table", self.skinindex, self.numskinref * self.numskinfamilies, 2):
            for fam in range(self.numskinfamilies):
                row = list(self._u("<%dh" % self.numskinref, self.skinindex + fam * self.numskinref * 2))
                for v in row:
                    if v < 0 or v >= max(1, self.numtextures):
                        self.diag.error("skin family %d references invalid texture %d" % (fam, v))
                self.skins.append(row)

        # bodyparts / models / meshes
        self.bodyparts = []
        if self._check_range("bodyparts", self.bodypartindex, self.numbodyparts, 76):
            for i in range(self.numbodyparts):
                o = self.bodypartindex + i * 76
                bp = {"name": _cstr(d[o:o + 64])}
                bp["nummodels"], bp["base"], bp["modelindex"] = self._u("<iii", o + 64)
                bp["models"] = []
                if self._check_range("models of '%s'" % bp["name"], bp["modelindex"], bp["nummodels"], 112):
                    for j in range(bp["nummodels"]):
                        bp["models"].append(self._parse_model(bp["modelindex"] + j * 112))
                self.bodyparts.append(bp)

    def _parse_model(self, o):
        d = self.data
        m = {"name": _cstr(d[o:o + 64])}
        (m["type"], m["radius"], m["nummesh"], m["meshindex"], m["numverts"], m["vertinfoindex"],
         m["vertindex"], m["numnorms"], m["norminfoindex"], m["normindex"], m["numgroups"],
         m["groupindex"]) = self._u("<ifiiiiiiiiii", o + 64)
        m["verts"], m["vertbones"], m["norms"], m["normbones"], m["meshes"] = [], [], [], [], []
        if m["numverts"] > M.MAXSTUDIOVERTS:
            self.diag.error("model '%s' has too many vertices (%d)" % (m["name"], m["numverts"]))
        if self._check_range("vertices of '%s'" % m["name"], m["vertindex"], m["numverts"], 12) and \
                self._check_range("vertex bones of '%s'" % m["name"], m["vertinfoindex"], m["numverts"], 1):
            for i in range(m["numverts"]):
                m["verts"].append(list(self._u("<3f", m["vertindex"] + i * 12)))
                b = d[m["vertinfoindex"] + i]
                if b >= self.numbones:
                    self.diag.error("vertex %d of '%s' uses invalid bone %d" % (i, m["name"], b))
                m["vertbones"].append(b)
        if self._check_range("normals of '%s'" % m["name"], m["normindex"], m["numnorms"], 12) and \
                self._check_range("normal bones of '%s'" % m["name"], m["norminfoindex"], m["numnorms"], 1):
            for i in range(m["numnorms"]):
                m["norms"].append(list(self._u("<3f", m["normindex"] + i * 12)))
                m["normbones"].append(d[m["norminfoindex"] + i])
        norm_sum = 0
        if self._check_range("meshes of '%s'" % m["name"], m["meshindex"], m["nummesh"], 20):
            for k in range(m["nummesh"]):
                numtris, triindex, skinref, numnorms, _ = self._u("<iiiii", m["meshindex"] + k * 20)
                norm_sum += numnorms
                if skinref < 0 or skinref >= max(1, self.numskinref):
                    self.diag.error("mesh %d of '%s' uses invalid skinref %d" % (k, m["name"], skinref))
                cmds = []
                pos = triindex
                try:
                    while True:
                        (c,) = self._u("<h", pos)
                        pos += 2
                        cmds.append(c)
                        if c == 0:
                            break
                        for _ in range(abs(c) * 4):
                            cmds.append(self._u("<h", pos)[0])
                            pos += 2
                    tris = decode_commands(cmds)
                except MDLReadError:
                    self.diag.error("triangle commands of mesh %d in '%s' run past end of file" % (k, m["name"]))
                    tris = []
                for t in tris:
                    for vi, ni, s, tt in t:
                        if vi < 0 or vi >= m["numverts"]:
                            self.diag.error("mesh %d of '%s' references vertex %d (only %d)" % (k, m["name"], vi, m["numverts"]))
                            break
                        if ni < 0 or ni >= m["numnorms"]:
                            self.diag.error("mesh %d of '%s' references normal %d (only %d)" % (k, m["name"], ni, m["numnorms"]))
                            break
                m["meshes"].append({"numtris": numtris, "skinref": skinref, "numnorms": numnorms, "tris": tris})
        if norm_sum != m["numnorms"]:
            self.diag.error("model '%s': mesh normal counts (%d) do not add up to model normals (%d)" % (m["name"], norm_sum, m["numnorms"]))
        return m

    # ---- animation (engine logic) -----------------------------------------------
    def _anim_value(self, panim_ofs, channel, frame):
        (offset,) = self._u("<H", panim_ofs + channel * 2)
        if offset == 0:
            return 0
        p = panim_ofs + offset
        k = frame
        guard = 0
        while True:
            valid, total = self._u("<BB", p)
            if total == 0:
                raise MDLReadError("corrupt animation data (zero-length run)")
            if total > k:
                break
            k -= total
            p += (valid + 1) * 2
            guard += 1
            if guard > 100000:
                raise MDLReadError("corrupt animation data")
        if valid > k:
            return self._u("<h", p + (k + 1) * 2)[0]
        return self._u("<h", p + valid * 2)[0]

    def pose(self, seq_index=0, frame=0, blend=0):
        """Bone world matrices for a frame (engine-style decode, no interpolation)."""
        s = self.sequences[seq_index]
        frame = max(0, min(int(frame), s["numframes"] - 1))
        blend = max(0, min(blend, s["numblends"] - 1))
        base = s["animindex"] + blend * self.numbones * 12
        mats = []
        for i, b in enumerate(self.bones):
            panim = base + i * 12
            pos = [b["value"][k] + self._anim_value(panim, k, frame) * b["scale"][k] for k in range(3)]
            ang = [b["value"][k + 3] + self._anim_value(panim, k + 3, frame) * b["scale"][k + 3] for k in range(3)]
            m = quaternion_matrix(angle_quaternion(ang), pos)
            if b["parent"] >= 0:
                m = m_concat(mats[b["parent"]], m)
            mats.append(m)
        return mats

    def check_animations(self):
        for si, s in enumerate(self.sequences):
            if s["seqgroup"] != 0:
                continue
            try:
                for f in range(s["numframes"]):
                    for b in range(max(1, s["numblends"])):
                        self.pose(si, f, b)
            except (MDLReadError, struct.error) as e:
                self.diag.error("sequence '%s': %s" % (s["name"], e))

    def triangles(self, body=0, seq=0, frame=0, skin=0):
        """World-space triangles for preview: list of (p0,p1,p2, n0,n1,n2, uv0,uv1,uv2, texture_index)."""
        mats = self.pose(seq, frame) if self.sequences else [[[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0]]] * self.numbones
        out = []
        for bp in self.bodyparts:
            if not bp["models"]:
                continue
            idx = (body // max(1, bp["base"])) % bp["nummodels"]
            m = bp["models"][idx]
            xv = [m_transform(mats[m["vertbones"][i]], v) for i, v in enumerate(m["verts"])]
            xn = [m_rotate(mats[m["normbones"][i]], n) for i, n in enumerate(m["norms"])]
            for mesh in m["meshes"]:
                ti = mesh["skinref"]
                if self.skins and skin < len(self.skins) and ti < len(self.skins[skin]):
                    ti = self.skins[skin][ti]
                tex = self.textures[ti] if 0 <= ti < len(self.textures) else None
                tw = tex["width"] if tex else 1
                th = tex["height"] if tex else 1
                for tri in mesh["tris"]:
                    try:
                        ps = [xv[v[0]] for v in tri]
                        ns = [xn[v[1]] for v in tri]
                    except IndexError:
                        continue
                    uvs = [(v[2] / float(tw), v[3] / float(th)) for v in tri]
                    # stored winding is reversed relative to the outward (CCW) winding
                    out.append((ps[2], ps[1], ps[0], ns[2], ns[1], ns[0], uvs[2], uvs[1], uvs[0], ti))
        return out

    def texture_image(self, ti):
        from ..img.image import Image
        t = self.textures[ti]
        w, h, o = t["width"], t["height"], t["index"]
        pix = self.data[o:o + w * h]
        pal = self.data[o + w * h:o + w * h + 768]
        img = Image(w, h)
        masked = t["flags"] & M.TEXTURE_FLAGS["masked"]
        p = img.px
        for i, idx in enumerate(pix):
            p[i * 4] = pal[idx * 3]
            p[i * 4 + 1] = pal[idx * 3 + 1]
            p[i * 4 + 2] = pal[idx * 3 + 2]
            p[i * 4 + 3] = 0 if (masked and idx == 255) else 255
        return img

    def validate(self):
        self.check_animations()
        if not self.bodyparts:
            self.diag.warn("model has no body parts")
        if not self.sequences:
            self.diag.error("model has no sequences (engines need at least one)")
        if self.numtextures == 0:
            self.diag.warn("model has no embedded textures (needs an external T.mdl)")
        if self.numseqgroups < 1:
            self.diag.error("model has no sequence group")
        tri_total = sum(len(me["tris"]) for bp in self.bodyparts for m in bp["models"] for me in m["meshes"])
        if tri_total > 10000:
            self.diag.warn("%d triangles - heavy for CS 1.6 (view models with hands ~3000-9000, world models ~300-1500, players ~3000)" % tri_total)
        return self.diag

    def summary(self):
        lines = []
        lines.append("model     : %s (%d bytes)" % (self.name, len(self.data)))
        lines.append("bones     : %d   controllers: %d   hitboxes: %d   attachments: %d" % (
            self.numbones, self.numbonecontrollers, self.numhitboxes, self.numattachments))
        tri_total = sum(len(me["tris"]) for bp in self.bodyparts for m in bp["models"] for me in m["meshes"])
        v_total = sum(m["numverts"] for bp in self.bodyparts for m in bp["models"])
        lines.append("geometry  : %d body parts, %d vertices, %d triangles" % (self.numbodyparts, v_total, tri_total))
        for bp in self.bodyparts:
            lines.append("  body '%s': %s" % (bp["name"], ", ".join("%s(%d tris)" % (m["name"], sum(len(me["tris"]) for me in m["meshes"])) for m in bp["models"])))
        lines.append("textures  : %d, skin families: %d" % (self.numtextures, self.numskinfamilies))
        for t in self.textures:
            fl = [k for k, v in M.TEXTURE_FLAGS.items() if t["flags"] & v]
            lines.append("  %-24s %4dx%-4d %s" % (t["name"], t["width"], t["height"], " ".join(fl)))
        lines.append("sequences : %d" % self.numseq)
        for i, s in enumerate(self.sequences):
            lines.append("  %3d %-24s %4d frames @ %5.1f fps%s%s" % (
                i, s["name"], s["numframes"], s["fps"], "  loop" if s["flags"] & 1 else "",
                ("  events:" + ",".join(str(e[1]) for e in s["events"])) if s["events"] else ""))
        if self.bones:
            lines.append("bone tree :")
            for i, b in enumerate(self.bones):
                depth = 0
                p = b["parent"]
                while p >= 0 and depth < 64:
                    depth += 1
                    p = self.bones[p]["parent"]
                lines.append("  " + "  " * depth + "%d %s" % (i, b["name"]))
        return "\n".join(lines)


def load_mdl(path):
    with open(path, "rb") as f:
        data = f.read()
    return StudioModel(data, path)
