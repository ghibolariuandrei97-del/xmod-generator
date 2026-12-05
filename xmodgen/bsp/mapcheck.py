"""Pre-compile checks for maps: brush validity, limits, entities, textures, leaks."""

import os
from array import array
from collections import deque

from ..lang.errors import Diagnostics

NONSEALING_TEX = {"CLIP", "ORIGIN", "HINT", "SKIP", "AAATRIGGER", "BEVEL", "BOUNDINGBOX", "CONTENTEMPTY",
                  "SOLIDHINT", "SPLITFACE", "CLIPBEVEL", "CLIPHULL1", "CLIPHULL2", "CLIPHULL3", "NOCLIP"}
SPECIAL_TEX = NONSEALING_TEX | {"SKY", "NULL", "BLACK_HIDDEN", "TRANSLUCENT"}

POINT_CLASSES_SOLID_OK = {"light_environment", "info_map_parameters", "info_target", "ambient_generic",
                          "env_fog", "info_null", "game_text", "env_message", "player_weaponstrip",
                          "game_player_equip", "multi_manager", "trigger_auto", "trigger_relay"}

LIMITS = {
    "world_extent": 4096,          # CS 1.6 playable range
    "brushes": 32768,              # VHLT
    "entities": 1024,              # practical CS 1.6 limit with other entities spawned at runtime
    "brush_entities": 400,         # MAX_MAP_MODELS is 512 in the engine
}


def _where(src):
    if not src:
        return ""
    f, l = src
    return "%s:%d" % (os.path.basename(f or "?"), l)


def check_map(md, wad_index=None, leak_check=True, log=None):
    """wad_index: dict TEXNAME_UPPER -> (w, h) of every texture available (wads + generated)."""
    d = Diagnostics()
    brushes = list(md.all_brushes())
    world = md.world.brushes
    if not world:
        d.error("the map has no world brushes")
        return d
    # brushes
    lo = [1e9] * 3
    hi = [-1e9] * 3
    for b in brushes:
        bb = b.bounds()
        if bb is None:
            d.error("brush with no faces", _where(b.source))
            continue
        for k in range(3):
            lo[k] = min(lo[k], bb[0][k])
            hi[k] = max(hi[k], bb[1][k])
            if bb[1][k] - bb[0][k] < 1.0:
                d.warn("brush is thinner than 1 unit on %s (compilers may drop it)" % "xyz"[k], _where(b.source))
        if len(b.faces) > 64:
            d.warn("brush has %d faces (keep under 64 for reliable compiles)" % len(b.faces), _where(b.source))
    ext = LIMITS["world_extent"]
    if any(abs(v) > ext for v in lo + hi):
        d.warn("map extends to %s..%s - CS 1.6 only handles about +/-%d units" % (
            [int(x) for x in lo], [int(x) for x in hi], ext))
    if len(brushes) > LIMITS["brushes"]:
        d.error("too many brushes (%d, max %d)" % (len(brushes), LIMITS["brushes"]))
    if len(md.entities) + 1 > LIMITS["entities"]:
        d.warn("%d entities - CS 1.6 servers start to break above ~%d" % (len(md.entities) + 1, LIMITS["entities"]))
    bents = sum(1 for e in md.entities if e.brushes)
    if bents > LIMITS["brush_entities"]:
        d.error("too many brush entities (%d, the engine allows about %d)" % (bents, LIMITS["brush_entities"]))

    # textures
    missing = {}
    for b in brushes:
        for f in b.faces:
            t = f.tex.upper()
            if wad_index is not None and t not in wad_index and t not in SPECIAL_TEX and not t.startswith("SKY"):
                missing.setdefault(f.tex, _where(b.source))
    for t, w in sorted(missing.items()):
        d.warn("texture '%s' is not in any WAD that was found (the compiler will fail or show it missing)" % t, w)

    # entities
    t_sp = [e for e in md.entities if e.classname == "info_player_deathmatch"]
    ct_sp = [e for e in md.entities if e.classname == "info_player_start"]
    if md.game == "cstrike":
        if not t_sp:
            d.warn("no terrorist spawns (spawn_t / info_player_deathmatch)")
        if not ct_sp:
            d.warn("no counter-terrorist spawns (spawn_ct / info_player_start)")
        if 0 < len(t_sp) < 10 or 0 < len(ct_sp) < 10:
            d.info("spawns: %d T, %d CT (public servers usually want 16+ per team)" % (len(t_sp), len(ct_sp)))
    lights = [e for e in md.entities if e.classname.startswith("light")]
    if not lights and not md.world.kv.get("light"):
        d.warn("no light entities - the map will be completely dark after RAD (add light() or sun())")
    has_sky = any(f.tex.upper().startswith("SKY") for b in world for f in b.faces)
    if any(e.classname == "light_environment" for e in md.entities) and not has_sky:
        d.warn("sun()/light_environment needs SKY textured faces to shine through")
    for e in md.entities:
        if e.classname.startswith("func_") or e.classname.startswith("trigger_"):
            if not e.brushes and e.classname not in ("func_ladder",) and "model" not in e.kv:
                d.error("brush entity '%s' has no brushes" % e.classname, _where(e.source))
        o = e.origin()
        if o is not None and not e.brushes and e.classname not in POINT_CLASSES_SOLID_OK:
            for b in world:
                if all(ft.tex.upper() in NONSEALING_TEX for ft in b.faces):
                    continue
                if b.contains(o, eps=0.5):
                    d.warn("%s at %s is inside a solid brush" % (e.classname, [round(x) for x in o]), _where(e.source))
                    break
        if e.classname in ("info_player_start", "info_player_deathmatch") and o is not None:
            # player hull 32x32x72, origin at center (36 above feet)
            for b in world:
                if all(ft.tex.upper() in NONSEALING_TEX for ft in b.faces):
                    continue
                bb = b.bounds()
                if bb is None:
                    continue
                if (bb[0][0] < o[0] + 16 and bb[1][0] > o[0] - 16 and bb[0][1] < o[1] + 16 and bb[1][1] > o[1] - 16
                        and bb[0][2] < o[2] + 36 and bb[1][2] > o[2] - 36):
                    if _box_hits_brush(b, [o[0] - 16, o[1] - 16, o[2] - 36], [o[0] + 16, o[1] + 16, o[2] + 36]):
                        d.warn("spawn at %s: player box (32x32x72) overlaps a brush - players may get stuck" %
                               [round(x) for x in o], _where(e.source))
                        break
    if leak_check:
        leak = find_leak(md)
        if leak:
            ent, path_pt = leak
            d.error("LEAK: the map is not sealed - %s at %s can reach the void (near %s). "
                    "The compiled map would have no VIS and broken lighting." % (
                        ent.classname, [round(x) for x in ent.origin()], [round(x) for x in path_pt]), _where(ent.source))
    return d


def _box_hits_brush(b, mn, mx):
    for f in b.faces:
        n = f.normal
        # the box corner most 'behind' the plane
        p = [mn[k] if n[k] > 0 else mx[k] for k in range(3)]
        if p[0] * n[0] + p[1] * n[1] + p[2] * n[2] - f.dist >= -0.01:
            return False
    return True


def find_leak(md, max_cells=1_500_000):
    """Coarse voxel flood fill from outside. Returns (entity, point) if an entity is reachable."""
    sealing = []
    for b in md.world.brushes:
        if all(f.tex.upper() in NONSEALING_TEX for f in b.faces):
            continue
        bb = b.bounds()
        if bb:
            sealing.append((b, bb))
    ents = [e for e in md.entities if e.origin() is not None and not e.brushes]
    if not sealing or not ents:
        return None
    lo = [min(bb[0][k] for _, bb in sealing) for k in range(3)]
    hi = [max(bb[1][k] for _, bb in sealing) for k in range(3)]
    size = None
    for cs in (8, 16, 32, 64, 128):
        dims = [int((hi[k] - lo[k]) / cs) + 3 for k in range(3)]
        if dims[0] * dims[1] * dims[2] <= max_cells:
            size = cs
            break
    if size is None:
        return None
    nx, ny, nz = dims
    org = [lo[k] - size for k in range(3)]
    solid = bytearray(nx * ny * nz)

    def idx(i, j, k):
        return (k * ny + j) * nx + i

    for b, bb in sealing:
        i0 = max(0, int((bb[0][0] - org[0]) / size))
        i1 = min(nx - 1, int((bb[1][0] - org[0]) / size))
        j0 = max(0, int((bb[0][1] - org[1]) / size))
        j1 = min(ny - 1, int((bb[1][1] - org[1]) / size))
        k0 = max(0, int((bb[0][2] - org[2]) / size))
        k1 = min(nz - 1, int((bb[1][2] - org[2]) / size))
        axial = b.is_axial_box()
        for k in range(k0, k1 + 1):
            for j in range(j0, j1 + 1):
                if axial:
                    # cells fully covered in the thin direction still count as solid when overlapped
                    base = idx(i0, j, k)
                    solid[base:base + (i1 - i0 + 1)] = b"\x01" * (i1 - i0 + 1)
                    continue
                for i in range(i0, i1 + 1):
                    mn = [org[0] + i * size, org[1] + j * size, org[2] + k * size]
                    mx = [mn[0] + size, mn[1] + size, mn[2] + size]
                    if _box_hits_brush(b, mn, mx):
                        solid[idx(i, j, k)] = 1
    # flood from the boundary
    seen = bytearray(nx * ny * nz)
    parent = array("i", [-1]) * (nx * ny * nz)
    q = deque()
    for k in range(nz):
        for j in range(ny):
            for i in range(nx):
                if i in (0, nx - 1) or j in (0, ny - 1) or k in (0, nz - 1):
                    c = idx(i, j, k)
                    if not solid[c]:
                        seen[c] = 1
                        q.append(c)
    plane = nx * ny
    while q:
        c = q.popleft()
        i = c % nx
        j = (c // nx) % ny
        k = c // plane
        for nb, ok in ((c - 1, i > 0), (c + 1, i < nx - 1), (c - nx, j > 0), (c + nx, j < ny - 1),
                       (c - plane, k > 0), (c + plane, k < nz - 1)):
            if ok and not seen[nb] and not solid[nb]:
                seen[nb] = 1
                parent[nb] = c
                q.append(nb)
    for e in ents:
        o = e.origin()
        i = int((o[0] - org[0]) / size)
        j = int((o[1] - org[1]) / size)
        k = int((o[2] - org[2]) / size)
        if not (0 <= i < nx and 0 <= j < ny and 0 <= k < nz):
            return e, o
        c = idx(i, j, k)
        if seen[c]:
            # walk toward the outside; report the last cell inside the map bounds
            pt = o
            cur = c
            steps = 0
            while parent[cur] >= 0 and steps < 100000:
                ci, cj, ck = cur % nx, (cur // nx) % ny, cur // plane
                p = [org[0] + (ci + 0.5) * size, org[1] + (cj + 0.5) * size, org[2] + (ck + 0.5) * size]
                if not all(lo[t] <= p[t] <= hi[t] for t in range(3)):
                    break
                pt = p
                cur = parent[cur]
                steps += 1
            return e, pt
    return None
