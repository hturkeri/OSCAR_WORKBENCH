"""Display-only merging of the PLANAR pieces of a polyMesh face.

The PLANAR stage of polyMesher cuts a warped polygon face along diagonals into several pieces; the pieces are
consecutive faces of the written mesh and their runs are listed in <case>/duzlem_parcalar.json
({"sema": "polyMesher.duzlem_parcalar/1", "yuz": nFaces, "gruplar": [[first face, number of pieces], ...]}, 0-based,
in the order of the written files). For the view the pieces of a group are shown again as ONE polygon: the
diagonals shared by two pieces are dropped, the remaining edges are chained into the outer ring in the orientation of
the pieces (= that of the original face), and the polygon gets one (Newell) normal so that it is shaded flat. The mesh
files and the mesh arrays are not changed; a merged polygon stands for the first piece of its group (patch, cell).

Everything is vectorised with numpy; the only Python loop runs over the ring positions (the longest ring, a few tens).
A group is merged only when it checks out (pieces of the same owner / neighbour / patch, every shared edge used twice
in opposite directions, the remaining edges form one closed ring); any other group is drawn as its pieces, as before."""
import json
import os
import re

import numpy as np

SCHEMA = "polyMesher.duzlem_parcalar/1"
FILE = "duzlem_parcalar.json"


def pieces_file(polymesh_dir):
    """<case>/duzlem_parcalar.json of <case>/constant/polyMesh, or constant/<region>/duzlem_parcalar.json of a region
    mesh constant/<region>/polyMesh (whether or not it exists)."""
    return os.path.join(side_dir(polymesh_dir), FILE)


def side_dir(polymesh_dir):
    """Folder of the files polyMesher writes next to a mesh: the case, or constant/<region> for a region mesh."""
    parent = os.path.dirname(os.path.abspath(polymesh_dir))
    above = os.path.dirname(parent)
    return parent if os.path.basename(above) == "constant" else above


def read_groups(path, n_faces):
    """(first int64 (G,), count int64 (G,)) of the piece groups in path, or (None, reason) when the file is missing,
    unreadable, of another schema, of another mesh (face count) or not a sorted, non-overlapping run list. Fast path:
    the backend writes "gruplar" last, so only the header goes through json and the numbers through numpy."""
    if not path or not os.path.isfile(path):
        return None, "yok"
    try:
        with open(path, "r", encoding="utf-8") as f:
            text = f.read()
        k = text.find('"gruplar"')
        arr = None
        if k > 0:
            head = text[:k].rstrip().rstrip(",")
            try:
                hdr = json.loads(head + "}")
                a0 = text.index("[", k)
                a1 = text.rindex("]")
                body = text[a0 + 1:a1]
                tail = text[a1 + 1:].strip()
                if tail == "}" and re.fullmatch(r"[\s\d,\[\]]*", body):
                    nums = np.array(re.sub(r"[\[\],]", " ", body).split(), dtype=np.int64)
                    if len(nums) % 2 == 0 and body.count("[") == len(nums) // 2:
                        arr = nums.reshape(-1, 2)
            except (ValueError, json.JSONDecodeError):
                arr = None
        if arr is None:  # any other layout: the plain JSON parse
            hdr = json.loads(text)
            g = hdr.get("gruplar")
            if not isinstance(g, list) or any(not isinstance(x, list) or len(x) != 2 for x in g):
                return None, "gruplar listesi bozuk"
            arr = np.asarray(g, dtype=np.int64).reshape(-1, 2)
    except (OSError, ValueError, TypeError, json.JSONDecodeError) as e:
        return None, f"okunamadı ({e})"
    if not isinstance(hdr, dict) or hdr.get("sema") != SCHEMA:
        return None, "şema farklı"
    try:
        nf = int(hdr.get("yuz", -1))
    except (TypeError, ValueError):
        nf = -1
    if nf != n_faces:
        return None, f"yüz sayısı {hdr.get('yuz')} != ağ {n_faces} (dosya bu ağa ait değil)"
    first, cnt = arr[:, 0].copy(), arr[:, 1].copy()
    if len(first) and (np.any(cnt < 2) or np.any(first < 0) or np.any(first + cnt > n_faces)
                       or np.any(first[1:] < first[:-1] + cnt[:-1])):
        return None, "gruplar sıralı / ayrık değil ya da aralık dışında"
    return (first, cnt), ""


class PieceGroups:
    """Piece groups of one mesh: arrays first / cnt plus the per-group check against the face topology (owner,
    neighbour, patch), done once."""

    def __init__(self, first, cnt, mesh=None):
        self.first = np.asarray(first, dtype=np.int64)
        self.cnt = np.asarray(cnt, dtype=np.int64)
        self.ok = np.ones(len(self.first), dtype=bool)
        if mesh is not None and len(self.first):
            self.ok &= same_cells(mesh, self.first, self.cnt)
        self.source = None

    def __len__(self):
        return len(self.first)

    @classmethod
    def load(cls, polymesh_dir, mesh):
        """PieceGroups of the case of polymesh_dir, or (None, reason)."""
        p = pieces_file(polymesh_dir)
        r, why = read_groups(p, mesh.n_faces)
        if r is None:
            return None, why
        g = cls(r[0], r[1], mesh)
        g.source = p
        return g, ""


def _members(first, cnt):
    """(group of every piece, face of every piece) for the groups first / cnt."""
    gi = np.repeat(np.arange(len(first)), cnt)
    start = np.cumsum(cnt) - cnt
    return gi, np.repeat(first, cnt) + (np.arange(int(cnt.sum())) - np.repeat(start, cnt))


def same_cells(mesh, first, cnt):
    """Per group: all pieces have the owner, the neighbour (internal faces) and the patch of the first piece."""
    gi, f = _members(first, cnt)
    f0 = first[gi]
    bad = mesh.owner[f] != mesh.owner[f0]
    bad |= mesh.face_patch[f] != mesh.face_patch[f0]
    n_int = mesh.n_int
    both = (f < n_int) & (f0 < n_int)
    bad[both] |= mesh.neigh[f[both]] != mesh.neigh[f0[both]]
    bad |= (f < n_int) != (f0 < n_int)
    ok = np.ones(len(first), dtype=bool)
    ok[gi[bad]] = False
    return ok


def merge_rings(sizes, cstart, conn, first, cnt, n_points):
    """Outer rings of the groups first / cnt (pieces = consecutive faces). Returns (ok (G,), offsets (n_ok + 1,),
    ring vertex labels) for the groups with ok True, in group order. The ring starts at the first vertex of the first
    piece and runs in the direction of the pieces."""
    G = len(first)
    if G == 0:
        return np.zeros(0, bool), np.zeros(1, np.int64), np.zeros(0, np.int64)
    gi, f = _members(first, cnt)
    sz = sizes[f].astype(np.int64)
    eoff = np.zeros(len(f) + 1, np.int64)
    np.cumsum(sz, out=eoff[1:])
    E = int(eoff[-1])
    loc = np.arange(E) - np.repeat(eoff[:-1], sz)
    base = np.repeat(cstart[f].astype(np.int64), sz)
    a = conn[base + loc].astype(np.int64)
    loc1 = loc + 1
    loc1[loc1 == np.repeat(sz, sz)] = 0
    b = conn[base + loc1].astype(np.int64)
    eg = np.repeat(gi, sz)
    ok = np.ones(G, bool)
    # shared diagonals: the same undirected edge twice in a group, in opposite directions
    lo, hi = np.minimum(a, b), np.maximum(a, b)
    o = np.lexsort((hi, lo, eg))
    eg_s, lo_s, hi_s, a_s = eg[o], lo[o], hi[o], a[o]
    same = (eg_s[1:] == eg_s[:-1]) & (lo_s[1:] == lo_s[:-1]) & (hi_s[1:] == hi_s[:-1])
    dup = np.zeros(E, bool)
    dup[1:] |= same
    dup[:-1] |= same
    if len(same):
        triple = same[1:] & same[:-1]  # an edge used three or more times
        ok[eg_s[1:-1][triple]] = False
        ok[eg_s[1:][same & (a_s[1:] == a_s[:-1])]] = False  # same direction twice: pieces not oriented alike
    keep = np.ones(E, bool)
    keep[o[dup]] = False
    ga, aa, bb = eg[keep], a[keep], b[keep]
    # every ring vertex has one outgoing and one incoming edge
    key = ga * np.int64(n_points) + aa
    o = np.argsort(key, kind="stable")
    key_s, b_s = key[o], bb[o]
    ok[ga[o][1:][key_s[1:] == key_s[:-1]]] = False
    kin = np.sort(ga * np.int64(n_points) + bb)
    ok[(kin[1:] // n_points)[kin[1:] == kin[:-1]]] = False
    L = np.bincount(ga, minlength=G)
    ok &= L >= 3
    # walk the ring from the first vertex of the first piece
    start = conn[cstart[first].astype(np.int64)].astype(np.int64)
    roff = np.zeros(G + 1, np.int64)
    np.cumsum(L, out=roff[1:])
    ring = np.empty(int(roff[-1]), np.int64)
    cur = start.copy()
    act = np.flatnonzero(ok)
    nk = len(key_s)
    for s in range(int(L.max()) if G else 0):
        act = act[L[act] > s]
        if not len(act):
            break
        ring[roff[act] + s] = cur[act]
        q = act.astype(np.int64) * np.int64(n_points) + cur[act]
        p = np.searchsorted(key_s, q)
        hit = p < nk
        hit[hit] = key_s[p[hit]] == q[hit]
        bad = act[~hit]
        ok[bad] = False
        act, p = act[hit], p[hit]
        nxt = b_s[p]
        early = (nxt == start[act]) & (s + 1 < L[act])  # closed before using every edge: more than one loop
        ok[act[early]] = False
        cur[act] = nxt
        act = act[~early]
    closed = cur == start
    ok &= closed
    sel = np.repeat(ok, L)
    Lk = L[ok]
    offs = np.zeros(len(Lk) + 1, np.int64)
    np.cumsum(Lk, out=offs[1:])
    return ok, offs, ring[sel]


def merged_polys(mesh, idx, groups):
    """Polygons for drawing the faces idx (unique face labels, any order) with the complete, valid groups of
    `groups` merged. Returns (pos, offsets, conn, n_merged): polygon k stands for face idx[pos[k]] (for a merged
    polygon: the first piece of its group), offsets (n + 1) / conn vertex labels; the faces not in a merged group come
    first, in their order in idx, then the merged polygons in group order."""
    idx = np.asarray(idx)
    if groups is None or not len(groups) or not len(idx):
        o, c = mesh.poly_arrays(idx)
        return np.arange(len(idx)), o, c, 0
    first, cnt = groups.first, groups.cnt
    g = np.searchsorted(first, idx, side="right") - 1
    gc = np.maximum(g, 0)
    inn = (g >= 0) & (idx < first[gc] + cnt[gc])
    present = np.bincount(g[inn], minlength=len(first))
    full = (present == cnt) & groups.ok
    head = inn & full[gc] & (idx == first[gc])
    cand = np.flatnonzero(full)
    ok, roff, ring = merge_rings(mesh.sizes, mesh.cstart, mesh.conn, first[cand], cnt[cand], len(mesh.pts))
    good = np.zeros(len(first), bool)
    good[cand[ok]] = True
    drop = inn & good[gc]
    keep_pos = np.flatnonzero(~drop)
    # position in idx of the first piece of every merged group, in group order
    hpos = np.flatnonzero(head & good[gc])
    hpos = hpos[np.argsort(g[hpos], kind="stable")]
    o1, c1 = mesh.poly_arrays(idx[keep_pos])
    offsets = np.concatenate([o1, o1[-1] + roff[1:]])
    conn = np.concatenate([c1.astype(np.int64, copy=False), ring])
    return np.concatenate([keep_pos, hpos]), offsets, conn, len(hpos)


def newell_normals(pts, offsets, conn, chunk=500_000, centre=None):
    """Unit Newell normal (float32 (n, 3)) of every polygon offsets / conn, computed in chunks of polygons (bounded
    temporary memory). Sum of P_i x P_i+1 in float64 about the centre of the bounding box: the terms of a face of
    size h at distance D lose about eps * D / h of the normal (1e-10 for D / h = 1e6), so no per-face shift is needed."""
    n = len(offsets) - 1
    out = np.zeros((n, 3), np.float32)
    if n == 0:
        return out
    c0 = centre if centre is not None else (0.5 * (pts.min(0) + pts.max(0)) if len(pts) else np.zeros(3))
    for k0 in range(0, n, chunk):
        k1 = min(n, k0 + chunk)
        e0, e1 = int(offsets[k0]), int(offsets[k1])
        rel = (offsets[k0:k1] - e0).astype(np.int64)
        P = np.ascontiguousarray((pts[conn[e0:e1]] - c0).T)  # (3, E): contiguous component rows
        last = np.r_[rel[1:], e1 - e0] - 1  # edge last -> first of each polygon; the others: e -> e + 1
        s = np.empty((k1 - k0, 3))
        x = np.empty(e1 - e0)
        for i, (j, k) in enumerate(((1, 2), (2, 0), (0, 1))):
            np.subtract(P[j, :-1] * P[k, 1:], P[k, :-1] * P[j, 1:], out=x[:-1])
            x[last] = P[j, last] * P[k, rel] - P[k, last] * P[j, rel]
            s[:, i] = np.add.reduceat(x, rel)
        del P, x
        ln = np.sqrt(np.einsum("ij,ij->i", s, s))
        ln[ln == 0] = 1.0
        out[k0:k1] = s / ln[:, None]
    return out
