"""Bağımsız mesh denetimleri (numpy): yön tutarlılığı, hücre hacimleri, yinelenen yüzler, örnekleme ile
BL/çekirdek çakışma-boşluk denetimi (genelleştirilmiş sarım sayısı), yama yüzlerinin CAD yüzeyi üzerinde olması.

tools/kabul_testi.py tarafından kullanılır; backend'in kendi iddialarından bağımsızdır.
"""
from __future__ import annotations

import numpy as np


def _ragged(offs, rows):
    rows = np.asarray(rows, np.int64)
    starts = offs[rows]
    cnt = offs[rows + 1] - starts
    rid = np.repeat(np.arange(len(rows), dtype=np.int64), cnt)
    first = np.cumsum(cnt) - cnt
    pos = np.repeat(starts - first, cnt) + np.arange(int(cnt.sum()), dtype=np.int64)
    return pos, rid, cnt


def yuz_geometrisi(mesh):
    """Yüz merkezleri (köşe ortalaması) ve alan vektörleri (merkez etrafında üçgen yelpazesi; düzlemsel olmayan
    yüzlerde de kapalı hücre için tutarlı)."""
    fo, fn = mesh.face_offsets, mesh.face_nodes
    sz = np.diff(fo)
    fid = np.repeat(np.arange(len(sz)), sz)
    p = mesh.points[fn]
    c = np.stack([np.bincount(fid, p[:, k], len(sz)) for k in range(3)], 1) / np.maximum(sz, 1)[:, None]
    nxt = np.arange(1, len(fn) + 1)
    nxt[fo[1:] - 1] = fo[:-1]
    q = mesh.points[fn[nxt]]
    cr = np.cross(p - c[fid], q - c[fid]) * 0.5
    S = np.stack([np.bincount(fid, cr[:, k], len(sz)) for k in range(3)], 1)
    return c, S


def hucre_hacimleri(mesh, fc=None):
    """Hücre hacimleri: her yüz, merkezi etrafında üçgen yelpazesine bölünür; V_c = sum (c-r).((a-r)x(b-r))/6
    (sahip +, komşu -).  Kapalı ve yönü tutarlı hücrede kesin; ters yönlü / bükülmüş hücre negatif çıkar."""
    if fc is None:
        fc, _ = yuz_geometrisi(mesh)
    fo, fn = mesh.face_offsets, mesh.face_nodes
    sz = np.diff(fo)
    fid = np.repeat(np.arange(len(sz)), sz)
    nxt = np.arange(1, len(fn) + 1)
    nxt[fo[1:] - 1] = fo[:-1]
    ref = 0.5 * (mesh.points.min(0) + mesh.points.max(0))
    a = mesh.points[fn] - ref
    b = mesh.points[fn[nxt]] - ref
    c = fc[fid] - ref
    v = np.bincount(fid, np.einsum("ij,ij->i", c, np.cross(a, b)), len(sz)) / 6.0
    vol = np.bincount(mesh.owner, v, mesh.n_cells)
    if mesh.n_internal:
        vol -= np.bincount(mesh.neighbour, v[:mesh.n_internal], mesh.n_cells)
    return vol


def yon_tutarliligi(mesh, chunk=200000):
    """Her hücrede, yüzleri hücreden dışarı yönlendirildiğinde (komşu tarafında ters çevrilerek) her kenar bir
    yönde bir kez, ters yönde bir kez geçilmeli.  Tutarsız hücrelerin kimlikleri."""
    offs, cf = mesh.cell_faces
    fo, fn, sz = mesh.face_offsets, mesh.face_nodes, mesh.face_sizes
    NP = np.int64(mesh.n_points)
    bad = []
    for c0 in range(0, mesh.n_cells, chunk):
        c1 = min(mesh.n_cells, c0 + chunk)
        faces = cf[offs[c0]:offs[c1]]
        cells = np.repeat(np.arange(c0, c1, dtype=np.int64), np.diff(offs[c0:c1 + 1]))
        flip = mesh.owner[faces] != cells          # komşu tarafı: yüz ters
        fs = sz[faces]
        tot = int(fs.sum())
        start = np.repeat(fo[faces], fs)
        j = np.arange(tot) - np.repeat(np.cumsum(fs) - fs, fs)
        jn = (j + 1) % np.repeat(fs, fs)
        a = fn[start + j]
        b = fn[start + jn]
        fl = np.repeat(flip, fs)
        a, b = np.where(fl, b, a), np.where(fl, a, b)
        sign = np.where(a < b, 1, -1)
        ec = np.repeat(cells, fs) - c0
        key = (ec * NP + np.minimum(a, b)) * NP + np.maximum(a, b)
        u, inv, cnt = np.unique(key, return_inverse=True, return_counts=True)
        ssum = np.bincount(inv, sign, len(u))
        badk = u[(cnt != 2) | (ssum != 0)]
        if len(badk):
            bad.append(np.unique(badk // (NP * NP)) + c0)
    return np.concatenate(bad) if bad else np.zeros(0, np.int64)


def yinelenen_yuzler(mesh):
    """Aynı düğüm kümesine sahip yüz çiftleri (yüz kimlikleri)."""
    fo, fn, sz = mesh.face_offsets, mesh.face_nodes, mesh.face_sizes
    fid = np.repeat(np.arange(len(sz)), sz)
    o = np.lexsort((fn, fid))
    s = fn[o]
    # yüz başına sıralı düğüm listesinin hash'i
    h1 = np.bincount(fid, (s * 2654435761 % 1000003).astype(float), len(sz))
    h2 = np.bincount(fid, ((s + 7) ** 2 % 999983).astype(float), len(sz))
    key = np.stack([sz, h1, h2], 1)
    u, inv, cnt = np.unique(key, axis=0, return_inverse=True, return_counts=True)
    cand = np.flatnonzero(cnt[inv.ravel()] > 1)
    dups = []
    seen = {}
    for f in cand:
        k = tuple(sorted(fn[fo[f]:fo[f + 1]].tolist()))
        if k in seen:
            dups.append((seen[k], int(f)))
        else:
            seen[k] = int(f)
    return dups


def sahipsiz(mesh):
    """Hiçbir hücreye bağlı olmayan hücre kimlikleri ve geçersiz owner/neighbour sayısı."""
    used = np.zeros(mesh.n_cells, bool)
    used[mesh.owner] = True
    used[mesh.neighbour] = True
    return np.flatnonzero(~used)


# -------------------------------------------------------------------------------- sarım sayısı ile örnekleme
def _solid_angle(a, b, c):
    la, lb, lc = (np.linalg.norm(x, axis=1) for x in (a, b, c))
    num = np.einsum("ij,ij->i", a, np.cross(b, c))
    den = la * lb * lc + np.einsum("ij,ij->i", a, b) * lc + np.einsum("ij,ij->i", a, c) * lb + \
        np.einsum("ij,ij->i", b, c) * la
    return 2.0 * np.arctan2(num, den)


def hucre_kutulari(mesh):
    offs, cf = mesh.cell_faces
    pos, rid, cnt = _ragged(mesh.face_offsets, cf)
    nodes = mesh.face_nodes[pos]
    cell_of = np.repeat(np.repeat(np.arange(mesh.n_cells), np.diff(offs)), cnt)
    P = mesh.points[nodes]
    lo = np.full((mesh.n_cells, 3), np.inf)
    hi = np.full((mesh.n_cells, 3), -np.inf)
    for k in range(3):
        np.minimum.at(lo[:, k], cell_of, P[:, k])
        np.maximum.at(hi[:, k], cell_of, P[:, k])
    return lo, hi


def sarim_sayilari(mesh, pts, fc=None, kutular=None, chunk=256):
    """Her örnek nokta için: aday hücrelerin (kutu içeren) genelleştirilmiş sarım sayıları.

    Döndürür: (toplam_sarim (M,), icinde_sayisi (M,) |w-1|<0.02, kesirli_sayisi (M,) 0.02<|w|<0.98 veya |w|>1.02)
    Geçerli, çakışmasız, boşluksuz bir mesh'te alan içindeki her nokta tam bir hücrenin içindedir (w=1) ve diğer
    bütün hücreler için w=0.  İki hücre w=1 verirse çakışma (iki kez doldurulmuş hacim), hiçbiri vermezse boşluk
    ya da alan dışı; kesirli w bükülmüş (tangled) hücre."""
    if fc is None:
        fc, _ = yuz_geometrisi(mesh)
    lo, hi = kutular if kutular is not None else hucre_kutulari(mesh)
    pad = 1e-9 * (hi.max() - lo.min())
    offs, cf = mesh.cell_faces
    fo, fn, sz = mesh.face_offsets, mesh.face_nodes, mesh.face_sizes
    M = len(pts)
    tot = np.zeros(M)
    n_in = np.zeros(M, np.int64)
    n_frac = np.zeros(M, np.int64)
    # düzgün ızgara: hücre kutuları kapsadıkları ızgara gözlerine kaydedilir; nokta yalnız kendi gözündeki adaylara bakar
    ext = hi - lo
    h = float(np.percentile(ext.max(1), 90)) if len(ext) else 1.0
    g0 = lo.min(0) - pad
    ng = np.maximum(np.ceil((hi.max(0) + pad - g0) / h).astype(np.int64), 1)
    i0 = np.clip(((lo - pad - g0) / h).astype(np.int64), 0, ng - 1)
    i1 = np.clip(((hi + pad - g0) / h).astype(np.int64), 0, ng - 1)
    span = i1 - i0 + 1
    ncell_reg = span.prod(1)
    cid = np.repeat(np.arange(len(lo)), ncell_reg)
    loc = np.arange(int(ncell_reg.sum())) - np.repeat(np.cumsum(ncell_reg) - ncell_reg, ncell_reg)
    sp = span[cid]
    ix = i0[cid, 0] + loc % sp[:, 0]
    iy = i0[cid, 1] + (loc // sp[:, 0]) % sp[:, 1]
    iz = i0[cid, 2] + loc // (sp[:, 0] * sp[:, 1])
    gkey = (ix * ng[1] + iy) * ng[2] + iz
    o = np.argsort(gkey, kind="stable")
    gkey, gcell = gkey[o], cid[o]
    for s in range(0, M, chunk):
        p = pts[s:s + chunk]
        q = np.clip(((p - g0) / h).astype(np.int64), 0, ng - 1)
        pk = (q[:, 0] * ng[1] + q[:, 1]) * ng[2] + q[:, 2]
        a0 = np.searchsorted(gkey, pk, "left")
        a1 = np.searchsorted(gkey, pk, "right")
        cnt = a1 - a0
        pi = np.repeat(np.arange(len(p)), cnt)
        ci = gcell[np.repeat(a0 - (np.cumsum(cnt) - cnt), cnt) + np.arange(int(cnt.sum()))]
        keep = np.all((p[pi] >= lo[ci] - pad) & (p[pi] <= hi[ci] + pad), axis=1)
        pi, ci = pi[keep], ci[keep]
        if not len(pi):
            continue
        # aday çiftlerin yüzleri
        fpos, prow, fcnt = _ragged(offs, ci)
        F = cf[fpos]
        sgn = np.where(mesh.owner[F] == ci[prow], 1.0, -1.0)
        npos, frow, ns = _ragged(fo, F)
        a_node = fn[npos]
        start = np.repeat(np.cumsum(ns) - ns, ns)
        j = np.arange(len(npos)) - start
        b_node = fn[npos - j + (j + 1) % np.repeat(ns, ns)]
        pp = p[pi[prow[frow]]]
        A = mesh.points[a_node] - pp
        B = mesh.points[b_node] - pp
        C = fc[F[frow]] - pp
        om = _solid_angle(C, A, B) * sgn[frow]
        w_pair = np.bincount(prow[frow], om, len(pi)) / (4 * np.pi)
        np.add.at(tot, s + pi, w_pair)
        np.add.at(n_in, s + pi, (np.abs(w_pair - 1) < 0.02).astype(np.int64))
        fr = (np.abs(w_pair) > 0.02) & (np.abs(w_pair - 1) > 0.02)
        np.add.at(n_frac, s + pi, fr.astype(np.int64))
    return tot, n_in, n_frac


def bl_ornek_noktalari(mesh, yur, olc_, N, rng, n_max=3000):
    """BL üst arayüzünün iki yanında ve BL hücrelerinin içinde örnek noktalar.

    Her tanınan yüzün en üst tanınan seviyesi k=min(derinlik, N) için: kapak merkezi c_k, sütun yönü
    u = c_k - c_(k-1);  noktalar c_k - 0.25 u (BL üst hücresi içinde) ve c_k + 0.25 u (çekirdek tarafı).
    Ayrıca her katman hücresinde merkez ile rastgele bir düğüm arasında bir nokta."""
    fon = olc_.fon
    F = len(yur.faces)
    D = yur.max_depth
    X = olc_.X / olc_.scale  # mm -> mesh birimi
    cnt = np.bincount(fon, minlength=F)
    cap = np.full((D + 1, F, 3), np.nan)
    for l in range(D + 1):
        for k in range(3):
            cap[l, :, k] = np.bincount(fon, np.nan_to_num(X[l, :, k]), F) / np.maximum(cnt, 1)
    k = np.minimum(yur.depth, N)
    has = np.flatnonzero(k >= 1)
    if len(has) > n_max // 3:
        has = rng.choice(has, n_max // 3, replace=False)
    ck = cap[k[has], has]
    ck1 = cap[k[has] - 1, has]
    u = ck - ck1
    pts = [ck - 0.25 * u, ck + 0.25 * u]
    etiket = [np.zeros(len(has), np.int8), np.ones(len(has), np.int8)]
    # katman hücrelerinin içi: alt ve üst kapak merkezlerinin ortası, merkezden yana rastgele kaydırma
    lev = rng.integers(1, np.maximum(k[has], 1) + 1)
    lo_ = cap[lev - 1, has]
    hi_ = cap[lev, has]
    mid = 0.5 * (lo_ + hi_)
    pts.append(mid)
    etiket.append(np.full(len(has), 2, np.int8))
    P = np.concatenate(pts)
    E = np.concatenate(etiket)
    ok = np.all(np.isfinite(P), axis=1)
    return P[ok], E[ok]


# -------------------------------------------------------------------------------- CAD yüzeyi yüklemleri
def yuzey_uzakligi(s, X):
    p = np.asarray(s["nokta"], float)
    d = X - p
    if s["tur"] == "duzlem":
        return np.abs(d @ np.asarray(s["normal"], float))
    a = np.asarray(s["eksen"], float)
    t = d @ a
    rad = d - t[:, None] * a
    return np.abs(np.linalg.norm(rad, axis=1) - s["yaricap"])


def yama_cad_denetimi(mesh, patch_name, yuzeyler, to_cad, tol):
    """Yamanın her yüzünün bütün düğümleri, yüzey listesinden EN AZ BİRİNİN üzerinde mi (yüz başına tek yüzey)?
    to_cad: mesh koordinatı -> CAD birimi çarpanı.  Döndürür (kötü yüz sayısı, maks uzaklık)."""
    k = mesh.patch_index(patch_name)
    p = mesh.patches[k]
    faces = np.arange(p.start, p.stop)
    pos, rid, cnt = _ragged(mesh.face_offsets, faces)
    X = mesh.points[mesh.face_nodes[pos]] * to_cad
    best = np.full(len(faces), np.inf)
    for s in yuzeyler:
        d = yuzey_uzakligi(s, X)
        dm = np.full(len(faces), -np.inf)
        np.maximum.at(dm, rid, d)
        best = np.minimum(best, dm)
    return int(np.count_nonzero(best > tol)), float(best.max()) if len(best) else 0.0
