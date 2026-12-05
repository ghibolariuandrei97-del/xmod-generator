"""Triangle strip / fan builder - a port of studiomdl's tristrip.c logic.

Input triangles are already in studiomdl's stored (reversed) winding. Each
triangle is a tuple of 3 'trivert' tuples (vertindex, normindex, s, t).
Output is the flat list of shorts for the mesh's triangle command list.
"""

MAX_STRIP = 120


def build_commands(tris):
    n = len(tris)
    neighbor_tri = [[-1, -1, -1] for _ in range(n)]
    neighbor_edge = [[-1, -1, -1] for _ in range(n)]
    used_edges = [0] * n

    # edge lookup: (a, b) -> list of (tri, k) where tri[k] == a and tri[k+1] == b
    edge_map = {}
    for j, t in enumerate(tris):
        for k in range(3):
            edge_map.setdefault((t[k], t[(k + 1) % 3]), []).append((j, k))

    for i, t in enumerate(tris):
        for k in range(3):
            if used_edges[i] & (1 << k):
                continue
            m1 = t[(k + 1) % 3]
            m2 = t[k]
            for j, k2 in edge_map.get((m1, m2), ()):
                if j <= i or used_edges[j] & (1 << k2):
                    continue
                neighbor_tri[i][k] = j
                neighbor_edge[i][k] = k2
                neighbor_tri[j][k2] = i
                neighbor_edge[j][k2] = k
                used_edges[i] |= 1 << k
                used_edges[j] |= 1 << k2
                break

    used = [False] * n

    def strip_length(start, startv):
        verts = [startv % 3, (startv + 1) % 3, (startv + 2) % 3]
        trisl = [start, start, start]
        temp = {start}
        cur, cv = start, startv
        while len(verts) < MAX_STRIP:
            if len(verts) & 1:
                j = neighbor_tri[cur][(cv + 1) % 3]
                k = neighbor_edge[cur][(cv + 1) % 3]
            else:
                j = neighbor_tri[cur][(cv + 2) % 3]
                k = neighbor_edge[cur][(cv + 2) % 3]
            if j == -1 or used[j] or j in temp:
                break
            verts.append((k + 2) % 3)
            trisl.append(j)
            temp.add(j)
            cur, cv = j, k
        return verts, trisl

    def fan_length(start, startv):
        verts = [startv % 3, (startv + 1) % 3, (startv + 2) % 3]
        trisl = [start, start, start]
        temp = {start}
        cur, cv = start, startv
        while len(verts) < MAX_STRIP:
            j = neighbor_tri[cur][(cv + 2) % 3]
            k = neighbor_edge[cur][(cv + 2) % 3]
            if j == -1 or used[j] or j in temp:
                break
            verts.append((k + 2) % 3)
            trisl.append(j)
            temp.add(j)
            cur, cv = j, k
        return verts, trisl

    cmds = []
    for i in range(n):
        if used[i]:
            continue
        best = None
        best_type = 0
        for typ in (0, 1):
            for sv in range(3):
                verts, trisl = fan_length(i, sv) if typ else strip_length(i, sv)
                if best is None or len(verts) > len(best[0]):
                    best = (verts, trisl)
                    best_type = typ
        verts, trisl = best
        for t in trisl:
            used[t] = True
        cmds.append(-len(verts) if best_type == 1 else len(verts))
        for v, t in zip(verts, trisl):
            vi, ni, s, tt = tris[t][v]
            cmds.extend((vi, ni, s, tt))
    cmds.append(0)
    return cmds


def decode_commands(cmds_iter):
    """Decode a command list back into triangles (list of 3 trivert tuples),
    using the GL strip/fan rules the engine uses."""
    tris = []
    it = iter(cmds_iter)
    while True:
        count = next(it)
        if count == 0:
            break
        fan = count < 0
        count = abs(count)
        vs = []
        for _ in range(count):
            vs.append((next(it), next(it), next(it), next(it)))
        for i in range(2, count):
            if fan:
                tris.append((vs[0], vs[i - 1], vs[i]))
            elif i % 2 == 0:
                tris.append((vs[i - 2], vs[i - 1], vs[i]))
            else:
                tris.append((vs[i - 1], vs[i - 2], vs[i]))
    return tris
