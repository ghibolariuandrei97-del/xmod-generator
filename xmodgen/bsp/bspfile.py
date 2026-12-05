"""GoldSrc BSP (version 30) reader and validator."""

import struct

from ..lang.errors import Diagnostics
from ..img.wad import parse_miptex

LUMPS = ["entities", "planes", "textures", "vertexes", "visibility", "nodes", "texinfo", "faces",
         "lighting", "clipnodes", "leafs", "marksurfaces", "edges", "surfedges", "models"]
SIZES = {"planes": 20, "vertexes": 12, "nodes": 24, "texinfo": 40, "faces": 20, "clipnodes": 8,
         "leafs": 28, "marksurfaces": 2, "edges": 4, "surfedges": 4, "models": 64}

# GoldSrc engine limits (bspfile.h / engine)
LIMITS = {
    "models": 400, "planes": 32767, "vertexes": 65535, "nodes": 32767, "texinfo": 8192,
    "faces": 65535, "clipnodes": 32767, "leafs": 8192, "marksurfaces": 65535, "edges": 256000,
    "surfedges": 512000, "textures": 512, "lighting": 0x3000000, "visibility": 0x800000, "entities": 0x80000,
}
CONTENTS = {-1: "empty", -2: "solid", -3: "water", -4: "slime", -5: "lava", -6: "sky", -7: "origin",
            -8: "clip", -9: "current_0", -15: "translucent", -16: "ladder"}


class BSPError(Exception):
    pass


def parse_entities(text):
    ents = []
    i = 0
    n = len(text)
    cur = None
    while i < n:
        ch = text[i]
        if ch == "{":
            cur = {}
            i += 1
        elif ch == "}":
            if cur is not None:
                ents.append(cur)
            cur = None
            i += 1
        elif ch == '"':
            j = text.index('"', i + 1)
            key = text[i + 1:j]
            k = text.index('"', j + 1)
            l = text.index('"', k + 1)
            val = text[k + 1:l]
            if cur is not None:
                cur[key] = val
            i = l + 1
        else:
            i += 1
    return ents


class BSPFile:
    def __init__(self, data, name="map.bsp"):
        self.data = data
        self.name = name
        self.diag = Diagnostics()
        if len(data) < 4 + 15 * 8:
            raise BSPError("file too small to be a BSP")
        (self.version,) = struct.unpack_from("<i", data, 0)
        if self.version != 30:
            if self.version in (29,):
                raise BSPError("this is a Quake 1 BSP (version 29), GoldSrc needs version 30")
            if data[:4] == b"VBSP":
                raise BSPError("this is a Source engine BSP, not GoldSrc")
            raise BSPError("unsupported BSP version %d (GoldSrc uses 30)" % self.version)
        self.lumps = {}
        for i, name in enumerate(LUMPS):
            ofs, ln = struct.unpack_from("<ii", data, 4 + i * 8)
            if ofs < 0 or ln < 0 or ofs + ln > len(data):
                self.diag.error("lump '%s' points outside the file (ofs %d len %d)" % (name, ofs, ln))
                ln = 0
            self.lumps[name] = (ofs, ln)
        self._parse()

    def lump(self, name):
        ofs, ln = self.lumps[name]
        return self.data[ofs:ofs + ln]

    def count(self, name):
        ofs, ln = self.lumps[name]
        sz = SIZES[name]
        if ln % sz:
            self.diag.error("lump '%s' size %d is not a multiple of %d" % (name, ln, sz))
        return ln // sz

    def _parse(self):
        d = self.diag
        ent_raw = self.lump("entities")
        self.entity_text = ent_raw.split(b"\0")[0].decode("latin-1")
        try:
            self.entities = parse_entities(self.entity_text)
        except ValueError:
            d.error("entity lump is malformed")
            self.entities = []
        self.n = {k: self.count(k) for k in SIZES}
        self.planes = [struct.unpack_from("<4fi", self.data, self.lumps["planes"][0] + i * 20) for i in range(self.n["planes"])]
        self.vertexes = [struct.unpack_from("<3f", self.data, self.lumps["vertexes"][0] + i * 12) for i in range(self.n["vertexes"])]
        self.edges = [struct.unpack_from("<2H", self.data, self.lumps["edges"][0] + i * 4) for i in range(self.n["edges"])]
        self.surfedges = list(struct.unpack_from("<%di" % self.n["surfedges"], self.data, self.lumps["surfedges"][0])) if self.n["surfedges"] else []
        self.texinfo = []
        for i in range(self.n["texinfo"]):
            v = struct.unpack_from("<8fii", self.data, self.lumps["texinfo"][0] + i * 40)
            self.texinfo.append((v[0:4], v[4:8], v[8], v[9]))
        self.faces = [struct.unpack_from("<HhiHh4Bi", self.data, self.lumps["faces"][0] + i * 20) for i in range(self.n["faces"])]
        self.nodes = [struct.unpack_from("<i2h3h3hHH", self.data, self.lumps["nodes"][0] + i * 24) for i in range(self.n["nodes"])]
        self.clipnodes = [struct.unpack_from("<i2h", self.data, self.lumps["clipnodes"][0] + i * 8) for i in range(self.n["clipnodes"])]
        self.leafs = [struct.unpack_from("<ii3h3hHH4B", self.data, self.lumps["leafs"][0] + i * 28) for i in range(self.n["leafs"])]
        self.marksurfaces = list(struct.unpack_from("<%dH" % self.n["marksurfaces"], self.data, self.lumps["marksurfaces"][0])) if self.n["marksurfaces"] else []
        self.models = []
        for i in range(self.n["models"]):
            v = struct.unpack_from("<9f4iiii", self.data, self.lumps["models"][0] + i * 64)
            self.models.append({"mins": v[0:3], "maxs": v[3:6], "origin": v[6:9], "headnode": v[9:13],
                                "visleafs": v[13], "firstface": v[14], "numfaces": v[15]})
        # textures
        self.textures = []
        tl = self.lump("textures")
        if len(tl) >= 4:
            (nt,) = struct.unpack_from("<i", tl, 0)
            if nt < 0 or 4 + nt * 4 > len(tl):
                d.error("texture lump header is corrupt")
                nt = 0
            for i in range(nt):
                (o,) = struct.unpack_from("<i", tl, 4 + i * 4)
                if o < 0 or o + 40 > len(tl):
                    self.textures.append({"name": "?", "width": 0, "height": 0, "embedded": False, "tex": None})
                    if o != -1:
                        d.error("texture %d offset out of range" % i)
                    continue
                try:
                    name, w, h, tex = parse_miptex(tl, o)
                except Exception as e:
                    d.error("texture %d is corrupt: %s" % (i, e))
                    name, w, h, tex = "?", 0, 0, None
                self.textures.append({"name": name, "width": w, "height": h, "embedded": tex is not None, "tex": tex})

    def validate(self):
        d = self.diag
        n = self.n
        for k, lim in LIMITS.items():
            cnt = n.get(k) if k in n else (len(self.textures) if k == "textures" else self.lumps[k][1])
            if cnt > lim:
                d.error("%s: %d exceeds the engine limit %d" % (k, cnt, lim))
        if not self.models:
            d.error("BSP has no models (model 0 = world is required)")
            return d
        if not self.entities or self.entities[0].get("classname") != "worldspawn":
            d.error("first entity must be worldspawn")
        nf, ne, nse, nv, np_, nti, nl, nn, ncn, nms = (n["faces"], n["edges"], len(self.surfedges), n["vertexes"],
                                                     n["planes"], n["texinfo"], n["leafs"], n["nodes"], n["clipnodes"],
                                                     len(self.marksurfaces))
        bad = 0
        for i, f in enumerate(self.faces):
            planenum, side, firstedge, numedges, texinfo = f[0], f[1], f[2], f[3], f[4]
            if planenum >= np_ or firstedge < 0 or firstedge + numedges > nse or numedges < 3 or texinfo < 0 or texinfo >= nti:
                bad += 1
                if bad <= 5:
                    d.error("face %d has invalid references (plane %d, edges %d+%d, texinfo %d)" % (i, planenum, firstedge, numedges, texinfo))
        if bad > 5:
            d.error("... %d bad faces in total" % bad)
        # lightmap extents exactly like the engine (CalcSurfaceExtents): > 256 = "Bad surface extents" crash
        import math as _m
        lt = self.lumps["lighting"][1]
        bad_ext = 0
        for i, f in enumerate(self.faces):
            planenum, side, firstedge, numedges, texinfo, lightofs = f[0], f[1], f[2], f[3], f[4], f[9]
            if texinfo < 0 or texinfo >= nti or firstedge + numedges > nse:
                continue
            vecs = self.texinfo[texinfo]
            if vecs[3] & 1:
                continue
            ex = []
            for vec in (vecs[0], vecs[1]):
                vals = []
                for k in range(numedges):
                    se = self.surfedges[firstedge + k]
                    if abs(se) >= ne:
                        break
                    e = self.edges[abs(se)]
                    vi = e[0] if se >= 0 else e[1]
                    if vi >= nv:
                        break
                    p = self.vertexes[vi]
                    vals.append(p[0] * vec[0] + p[1] * vec[1] + p[2] * vec[2] + vec[3])
                if not vals:
                    break
                mn, mx = _m.floor(min(vals) / 16.0), _m.ceil(max(vals) / 16.0)
                ex.append(int(mx - mn))
            if len(ex) == 2:
                if ex[0] * 16 > 256 or ex[1] * 16 > 256:
                    bad_ext += 1
                    if bad_ext <= 3:
                        d.error("face %d has lightmap extents %dx%d (engine limit 256) - the game would crash with 'Bad surface extents'" % (i, ex[0] * 16, ex[1] * 16))
                elif lightofs >= 0 and lightofs + (ex[0] + 1) * (ex[1] + 1) * 3 > lt:
                    d.error("face %d lightmap runs past the end of the lighting lump" % i)
                    break
        for i, se in enumerate(self.surfedges):
            if abs(se) >= ne:
                d.error("surfedge %d references edge %d (only %d edges)" % (i, se, ne))
                break
        for i, e in enumerate(self.edges):
            if e[0] >= nv or e[1] >= nv:
                d.error("edge %d references vertex out of range" % i)
                break
        for i, ti in enumerate(self.texinfo):
            if ti[2] < 0 or ti[2] >= len(self.textures):
                d.error("texinfo %d references texture %d (only %d)" % (i, ti[2], len(self.textures)))
                break
        for i, nd in enumerate(self.nodes):
            if nd[0] >= np_:
                d.error("node %d uses plane %d (only %d)" % (i, nd[0], np_))
                break
            for ch in nd[1:3]:
                if ch >= 0 and ch >= nn:
                    d.error("node %d child %d out of range" % (i, ch))
                    break
                if ch < 0 and (-ch - 1) >= nl:
                    d.error("node %d leaf child %d out of range" % (i, -ch - 1))
                    break
        for i, cn in enumerate(self.clipnodes):
            if cn[0] >= np_:
                d.error("clipnode %d uses plane out of range" % i)
                break
            for ch in cn[1:3]:
                if ch >= ncn:
                    d.error("clipnode %d child %d out of range" % (i, ch))
                    break
        if self.leafs and self.leafs[0][0] != -2:
            d.warn("leaf 0 should be the solid leaf (contents %d)" % self.leafs[0][0])
        for i, lf in enumerate(self.leafs):
            if lf[8] + lf[9] > nms:
                d.error("leaf %d marksurfaces out of range" % i)
                break
        for i, ms in enumerate(self.marksurfaces):
            if ms >= nf:
                d.error("marksurface %d references face %d (only %d)" % (i, ms, nf))
                break
        for i, m in enumerate(self.models):
            if m["firstface"] < 0 or m["firstface"] + m["numfaces"] > nf:
                d.error("model %d face range out of bounds" % i)
            if m["headnode"][0] >= nn:
                d.error("model %d headnode out of range" % i)
        world = self.models[0]
        if self.lumps["visibility"][1] == 0:
            d.warn("no VIS data - every surface is drawn everywhere (slow). Did hlvis run? Is there a leak?")
        if self.lumps["lighting"][1] == 0:
            d.warn("no lighting data - map will render fullbright or black. Did hlrad run?")
        ext = max(max(abs(x) for x in world["mins"]), max(abs(x) for x in world["maxs"]))
        if ext > 4096:
            d.warn("world extends to %d units - beyond +/-4096 entities and physics misbehave in CS 1.6" % ext)
        # entities
        classes = [e.get("classname", "") for e in self.entities]
        if classes.count("info_player_start") == 0 and classes.count("info_player_deathmatch") == 0:
            d.warn("no player spawns in the entity lump")
        for e in self.entities:
            m = e.get("model", "")
            if m.startswith("*"):
                try:
                    if int(m[1:]) >= len(self.models):
                        d.error("entity %s references missing brush model %s" % (e.get("classname"), m))
                except ValueError:
                    d.error("bad brush model reference %s" % m)
        if len(self.entity_text) > LIMITS["entities"]:
            d.warn("entity data is %d bytes (engine limit about %d)" % (len(self.entity_text), LIMITS["entities"]))
        return d

    def summary(self):
        n = self.n
        lines = ["map       : %s (%d bytes, version %d)" % (self.name, len(self.data), self.version)]
        w = self.models[0] if self.models else None
        if w:
            lines.append("bounds    : %s .. %s" % ([round(x) for x in w["mins"]], [round(x) for x in w["maxs"]]))
        lines.append("geometry  : %d faces, %d planes, %d vertexes, %d edges, %d nodes, %d clipnodes, %d leafs" % (
            n["faces"], n["planes"], n["vertexes"], n["edges"], n["nodes"], n["clipnodes"], n["leafs"]))
        lines.append("brush ents: %d models (incl. world)" % len(self.models))
        emb = sum(1 for t in self.textures if t["embedded"])
        lines.append("textures  : %d (%d embedded, %d from WADs)" % (len(self.textures), emb, len(self.textures) - emb))
        lines.append("lighting  : %d bytes   visibility: %d bytes" % (self.lumps["lighting"][1], self.lumps["visibility"][1]))
        lines.append("entities  : %d" % len(self.entities))
        counts = {}
        for e in self.entities:
            counts[e.get("classname", "?")] = counts.get(e.get("classname", "?"), 0) + 1
        for k in sorted(counts):
            lines.append("  %-28s %d" % (k, counts[k]))
        ws = self.entities[0].get("wad", "") if self.entities else ""
        if ws:
            lines.append("wads      : %s" % ws)
        return "\n".join(lines)

    def face_polygons(self, model=0, with_light=False):
        """World polygons for preview: list of (points, texture_name, normal)."""
        out = []
        if model >= len(self.models):
            return out
        m = self.models[model]
        for fi in range(m["firstface"], m["firstface"] + m["numfaces"]):
            if fi >= len(self.faces):
                break
            f = self.faces[fi]
            planenum, side, firstedge, numedges, texinfo = f[0], f[1], f[2], f[3], f[4]
            pts = []
            for k in range(numedges):
                se = self.surfedges[firstedge + k]
                e = self.edges[abs(se)]
                v = e[0] if se >= 0 else e[1]
                pts.append(list(self.vertexes[v]))
            pl = self.planes[planenum]
            nrm = list(pl[0:3])
            if side:
                nrm = [-x for x in nrm]
            ti = self.texinfo[texinfo]
            tname = self.textures[ti[2]]["name"] if 0 <= ti[2] < len(self.textures) else "?"
            light = None
            lofs = f[9]
            if lofs >= 0 and not (ti[3] & 1):
                import math as _m
                ex = []
                for vec in (ti[0], ti[1]):
                    vals = [p[0] * vec[0] + p[1] * vec[1] + p[2] * vec[2] + vec[3] for p in pts]
                    ex.append(int(_m.ceil(max(vals) / 16.0) - _m.floor(min(vals) / 16.0)) + 1)
                n = ex[0] * ex[1]
                lo, ln = self.lumps["lighting"]
                if lofs + n * 3 <= ln:
                    raw = self.data[lo + lofs: lo + lofs + n * 3]
                    light = (sum(raw[0::3]) / n, sum(raw[1::3]) / n, sum(raw[2::3]) / n)
            out.append((pts, tname, nrm, light) if with_light else (pts, tname, nrm))
        return out


def load_bsp(path):
    with open(path, "rb") as f:
        return BSPFile(f.read(), path)
