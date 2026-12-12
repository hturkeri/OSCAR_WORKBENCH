#!/usr/bin/env python3
"""OSCAR Private — OP-B1 test üreteci: bölgeli ağ (bolgeler.json) üretimi ve bağımsız tek parça birleştirici.

Kullanım:
    python3 -B tests/bolge_uret.py bol --ag D --cikti C --bolge K [--kesim duzlem|teta] [--eksen x|y|z]
                                   [--merkez X Y Z] [--sira 2,0,1] [--oteleme] [--donme]
    python3 -B tests/bolge_uret.py sektor --cikti C --kopya N [--aci DERECE] [--n NR NT NZ] [--r0 R0] [--r1 R1] [--uzunluk L]
    python3 -B tests/bolge_uret.py birlestir --manifest M --cikti D
    python3 -B tests/bolge_uret.py kutu --cikti D (--hex NX NY NZ | --poli BX BY BZ)

  bol       Tek parça ağı (D: polyMesh, ikili/ascii) hücre merkezine göre K bölgeye ayırır. duzlem: --eksen koordinatının
            nicelikleri (eşit hücre sayısı); teta: --eksen etrafında açı θ = atan2 (eksen merkezi --merkez, vars. sınır
            kutusu merkezi) nicelikleri. Her bölge C/bolgeler/b<k>/constant/polyMesh (ikili, label=32) olarak yazılır:
            hücreler/noktalar özgün numara sırasıyla, iç yüzler (üst üçgen) özgün sırayla, özgün yamaların TAMAMI özgün
            sırada (bölgede yüzü olmasa da), ardından komşu bölge başına arayüz yaması 'arayuz_<a>_<b>' (a<b; yüzler özgün
            yüz numarası artan; her taraf kendi hücresinden dışarı: a tarafı ve b tarafı ters sıralı [p0, p(n-1) ... p1]).
            C/bolgeler.json: örnekler --sira sırasıyla (vars. 0..K-1), arayüz a = küçük bölge. --oteleme: tek numaralı
            bölgelerin noktaları -v ötelenmiş saklanır ve manifestte +v öteleme verilir; --donme: aynı şekilde 2 (mod 3)
            bölgeleri -α döndürülmüş saklanır, manifestte +α dönme (dönüşüm yolunu sınar; arayüz noktaları bit aynı değil).
  sektor    Halka sektörü ağı (r, θ, z altıyüzlü; açı --aci, vars. 360/N) tek artefakt C/sektor/constant/polyMesh +
            C/bolgeler.json: N dönel örnek (z ekseni, açı k·aci; k=0 özdeş), ardışık örnekler arası arayüz
            (s<k>/arayuz_sag <-> s<k+1>/arayuz_sol); N·aci = 360 ise halka kapalı (son -> ilk).
  birlestir Manifest + bölge ağlarından GLOBAL NUMARALAMA sözleşmesine (src/parallel/decomposition/decomp_regions.hpp) göre tek parça polyMesh
            yazar (bağımsız Python uygulaması; bayt-aynılık testinin referansı). Dönüşüm aritmetiği çözücüyle aynı sırada.
  kutu      tests/ag_uret.py hex/poli kutu kanal ağı (inlet/outlet/walls).
Yalnız standart kütüphane + numpy. Çıkış kodu 0 tamam, 1 hata, 2 kullanım.
"""
import json
import math
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np  # noqa: E402

import ag_uret as A  # noqa: E402


# ------------------------------------------------------------------ yardımcılar
def merkezler(ag):
    """Yaklaşık hücre merkezi: yüz nokta ortalamalarının ortalaması."""
    k = np.diff(ag.off)
    fs = np.add.reduceat(ag.points[ag.conn], ag.off[:-1], axis=0) / k[:, None]
    c = np.zeros((ag.ncells, 3))
    n = np.zeros(ag.ncells)
    np.add.at(c, ag.owner, fs)
    np.add.at(n, ag.owner, 1)
    nI = len(ag.neighbour)
    np.add.at(c, ag.neighbour, fs[:nI])
    np.add.at(n, ag.neighbour, 1)
    return c / n[:, None]


def dondur_matris(eksen, aci_der):
    """Çözücüdeki RegionTransform::finalize ile aynı işlem sırası."""
    ax, ay, az = (float(v) for v in eksen)
    ln = math.sqrt(ax * ax + ay * ay + az * az)
    nx, ny, nz = ax / ln, ay / ln, az / ln
    th = float(aci_der) * (3.14159265358979323846 / 180.0)
    c, s = math.cos(th), math.sin(th)
    t = 1.0 - c
    return [[c + t * nx * nx, t * nx * ny - s * nz, t * nx * nz + s * ny],
            [t * ny * nx + s * nz, c + t * ny * ny, t * ny * nz - s * nx],
            [t * nz * nx - s * ny, t * nz * ny + s * nx, c + t * nz * nz]]


def donustur(P, tf):
    """RegionTransform::apply ile bit aynı (numpy öğe bazında; FMA yok)."""
    tip = (tf or {}).get("type", "identity")
    if tip == "identity":
        return P
    if tip == "translation":
        v = tf["vector"]
        return np.stack([P[:, 0] + float(v[0]), P[:, 1] + float(v[1]), P[:, 2] + float(v[2])], axis=1)
    if tip == "rotation":
        R = dondur_matris(tf["axis"], tf["angle_deg"])
        o = [float(x) for x in tf.get("origin", [0, 0, 0])]
        dx, dy, dz = P[:, 0] - o[0], P[:, 1] - o[1], P[:, 2] - o[2]
        return np.stack([o[i] + ((R[i][0] * dx + R[i][1] * dy) + R[i][2] * dz) for i in range(3)], axis=1)
    raise ValueError("dönüşüm tipi: %s" % tip)


def ters_ilk_korunur(pts):
    return np.concatenate([pts[:1], pts[:0:-1]])


def yaz_ag(points, faces, owner, neighbour, patches, ncells, dizin):
    """faces: nokta dizileri listesi; patches: [(ad, tip, n)] (iç yüzlerden sonra sırayla)."""
    k = np.array([len(f) for f in faces], np.int64)
    off = np.zeros(len(faces) + 1, np.int64)
    np.cumsum(k, out=off[1:])
    conn = np.concatenate(faces).astype(np.int64) if faces else np.zeros(0, np.int64)
    st = len(neighbour)
    pl = []
    for (ad, tip, n) in patches:
        pl.append((ad, tip, st, n))
        st += n
    ag = A.Ag(np.ascontiguousarray(points, dtype=float), off, conn, np.asarray(owner, np.int64),
              np.asarray(neighbour, np.int64), pl, ncells)
    A.yaz(ag, dizin, "binary")
    return ag


# ------------------------------------------------------------------ bol
def bol(args):
    ag = A.oku(args["--ag"])
    K = int(args["--bolge"])
    kesim = args.get("--kesim", "duzlem")
    eks = "xyz".index(args.get("--eksen", "x"))
    C = merkezler(ag)
    if kesim == "duzlem":
        v = C[:, eks]
    elif kesim == "teta":
        m = args.get("--merkez")
        mer = np.array([float(x) for x in m.split(",")]) if m else 0.5 * (ag.points.min(0) + ag.points.max(0))
        a1, a2 = [(1, 2), (2, 0), (0, 1)][eks]
        v = np.arctan2(C[:, a2] - mer[a2], C[:, a1] - mer[a1])
    else:
        raise ValueError("--kesim duzlem|teta")
    q = np.quantile(v, np.linspace(0, 1, K + 1)[1:-1]) if K > 1 else np.zeros(0)
    reg = np.searchsorted(q, v, side="right").astype(np.int64)
    if len(np.unique(reg)) != K:
        raise ValueError("boş bölge oluştu")
    cikti = args["--cikti"]
    nI = len(ag.neighbour)
    ro, rn = reg[ag.owner], reg[ag.neighbour]
    rob = ro[:nI]
    sira = [int(x) for x in args["--sira"].split(",")] if "--sira" in args else list(range(K))
    if sorted(sira) != list(range(K)):
        raise ValueError("--sira 0..K-1 permütasyonu olmalı")
    tfs = {}
    for r in range(K):
        tf = {"type": "identity"}
        if "--oteleme" in args and r % 2 == 1:
            tf = {"type": "translation", "vector": [0.37 * r, -0.11, 0.05 * r]}
        if "--donme" in args and r % 3 == 2:
            tf = {"type": "rotation", "axis": [0.3, 1.0, 0.2], "origin": [0.1, 0.0, -0.2], "angle_deg": 17.5 + r}
        tfs[r] = tf
    pairs = sorted({(min(a, b), max(a, b)) for a, b in zip(rob.tolist(), rn.tolist()) if a != b})
    faces_of = lambda f: ag.conn[ag.off[f]:ag.off[f + 1]]
    for r in range(K):
        cells = np.nonzero(reg == r)[0]
        cmap = np.full(ag.ncells, -1, np.int64)
        cmap[cells] = np.arange(len(cells))
        fl, own, nbr, pats = [], [], [], []
        ii = np.nonzero((rob == r) & (rn == r))[0]
        for f in ii.tolist():
            fl.append(faces_of(f))
        own.extend(cmap[ag.owner[ii]].tolist())
        nbr = cmap[ag.neighbour[ii]].tolist()
        for (ad, tip, st, n) in ag.patches:
            ff = np.arange(st, st + n)
            ff = ff[reg[ag.owner[ff]] == r]
            for f in ff.tolist():
                fl.append(faces_of(f))
            own.extend(cmap[ag.owner[ff]].tolist())
            pats.append((ad, tip, len(ff)))
        for (a, b) in pairs:
            if r not in (a, b):
                continue
            s = b if r == a else a
            ff = np.nonzero(((rob == r) & (rn == s)) | ((rob == s) & (rn == r)))[0]
            for f in ff.tolist():
                p = faces_of(f)
                if ro[f] == r:
                    fl.append(p)
                    own.append(int(cmap[ag.owner[f]]))
                else:
                    fl.append(ters_ilk_korunur(p))
                    own.append(int(cmap[ag.neighbour[f]]))
            pats.append(("arayuz_%d_%d" % (a, b), "patch", len(ff)))
        used = np.unique(np.concatenate(fl))
        pmap = np.full(len(ag.points), -1, np.int64)
        pmap[used] = np.arange(len(used))
        fl = [pmap[f] for f in fl]
        P = ag.points[used]
        tf = tfs[r]
        if tf["type"] == "translation":
            v = tf["vector"]
            P = np.stack([P[:, 0] - v[0], P[:, 1] - v[1], P[:, 2] - v[2]], axis=1)
        elif tf["type"] == "rotation":
            P = donustur(P, dict(tf, angle_deg=-tf["angle_deg"]))
        yaz_ag(P, fl, own, nbr, pats, len(cells), os.path.join(cikti, "bolgeler", "b%d" % r, "constant", "polyMesh"))
    man = {"schema": "oscar-private-regions/1",
           "note": "bolge_uret.py bol: %s, %d bölge, %s" % (args["--ag"], K, kesim),
           "instances": [{"name": "b%d" % r, "path": "bolgeler/b%d/constant/polyMesh" % r, "transform": tfs[r]}
                         for r in sira],
           "interfaces": [{"id": "%d_%d" % (a, b), "a": {"instance": "b%d" % a, "patch": "arayuz_%d_%d" % (a, b)},
                           "b": {"instance": "b%d" % b, "patch": "arayuz_%d_%d" % (a, b)}} for (a, b) in pairs]}
    os.makedirs(cikti, exist_ok=True)
    with open(os.path.join(cikti, "bolgeler.json"), "w", encoding="utf-8") as f:
        json.dump(man, f, indent=1, ensure_ascii=False)
    print("bol: %d bölge (%s), hücreler %s, %d arayüz -> %s/bolgeler.json" %
          (K, kesim, np.bincount(reg).tolist(), len(pairs), cikti))


# ------------------------------------------------------------------ sektor
def yapisal_hex(P, yan_yama, yama_sira):
    """P: (ni+1, nj+1, nk+1, 3). yan_yama: {('i',0): ad, ('i',1): ad, ...}. Yüzler yönlendirilir (iç: sahip->komşu,
    sınır: dışa), iç yüzler üst üçgen, sınır yüzleri yama_sira sırasıyla, her yamada (i/j/k döngü) sırası."""
    ni, nj, nk = P.shape[0] - 1, P.shape[1] - 1, P.shape[2] - 1
    cid = lambda i, j, k: i + ni * (j + nj * k)
    pid = lambda i, j, k: i + (ni + 1) * (j + (nj + 1) * k)
    pts = P.transpose(2, 1, 0, 3).reshape(-1, 3)
    cc = 0.125 * sum(P[a:a + ni, b:b + nj, c:c + nk] for a in (0, 1) for b in (0, 1) for c in (0, 1))
    ccell = lambda i, j, k: cc[i, j, k]
    ic, bnd = [], {ad: [] for ad in yama_sira}

    def ekle(quad, o, n, yon_ref, ad):
        q = np.array(quad)
        X = pts[q]
        nrm = np.cross(X[1] - X[0], X[2] - X[0]) + np.cross(X[2] - X[0], X[3] - X[0])
        if np.dot(nrm, yon_ref) < 0:
            q = ters_ilk_korunur(q)
        if n >= 0:
            ic.append((o, n, q))
        else:
            bnd[ad].append((o, q))

    for k in range(nk):
        for j in range(nj):
            for i in range(ni + 1):
                q = [pid(i, j, k), pid(i, j + 1, k), pid(i, j + 1, k + 1), pid(i, j, k + 1)]
                fc = pts[q].mean(0)
                if 0 < i < ni:
                    ekle(q, cid(i - 1, j, k), cid(i, j, k), ccell(i, j, k) - ccell(i - 1, j, k), None)
                else:
                    c = (0 if i == 0 else ni - 1)
                    ekle(q, cid(c, j, k), -1, fc - ccell(c, j, k), yan_yama[("i", 0 if i == 0 else 1)])
    for k in range(nk):
        for j in range(nj + 1):
            for i in range(ni):
                q = [pid(i, j, k), pid(i + 1, j, k), pid(i + 1, j, k + 1), pid(i, j, k + 1)]
                fc = pts[q].mean(0)
                if 0 < j < nj:
                    ekle(q, cid(i, j - 1, k), cid(i, j, k), ccell(i, j, k) - ccell(i, j - 1, k), None)
                else:
                    c = (0 if j == 0 else nj - 1)
                    ekle(q, cid(i, c, k), -1, fc - ccell(i, c, k), yan_yama[("j", 0 if j == 0 else 1)])
    for k in range(nk + 1):
        for j in range(nj):
            for i in range(ni):
                q = [pid(i, j, k), pid(i + 1, j, k), pid(i + 1, j + 1, k), pid(i, j + 1, k)]
                fc = pts[q].mean(0)
                if 0 < k < nk:
                    ekle(q, cid(i, j, k - 1), cid(i, j, k), ccell(i, j, k) - ccell(i, j, k - 1), None)
                else:
                    c = (0 if k == 0 else nk - 1)
                    ekle(q, cid(i, j, c), -1, fc - ccell(i, j, c), yan_yama[("k", 0 if k == 0 else 1)])
    ic.sort(key=lambda t: (t[0], t[1]))
    faces = [t[2] for t in ic]
    owner = [t[0] for t in ic]
    nbr = [t[1] for t in ic]
    pats = []
    for ad in yama_sira:
        for (o, q) in bnd[ad]:
            faces.append(q)
            owner.append(o)
        pats.append((ad, "wall" if "duvar" in ad else "patch", len(bnd[ad])))
    return pts, faces, owner, nbr, pats, ni * nj * nk


def sektor(args):
    N = int(args["--kopya"])
    aci = float(args.get("--aci", 360.0 / N))
    nr, nt, nz = (int(x) for x in args.get("--n", "6,8,10").split(","))
    r0, r1 = float(args.get("--r0", 0.5)), float(args.get("--r1", 1.0))
    L = float(args.get("--uzunluk", 1.0))
    cikti = args["--cikti"]
    r = np.linspace(r0, r1, nr + 1)
    th = np.array([aci * (3.14159265358979323846 / 180.0) * j / nt for j in range(nt + 1)])
    zz = np.linspace(0, L, nz + 1)
    P = np.zeros((nr + 1, nt + 1, nz + 1, 3))
    for j in range(nt + 1):
        c, s = (1.0, 0.0) if j == 0 else (math.cos(th[j]), math.sin(th[j]))
        P[:, j, :, 0] = r[:, None] * c
        P[:, j, :, 1] = r[:, None] * s
        P[:, j, :, 2] = zz[None, :]
    yan = {("i", 0): "ic_duvar", ("i", 1): "dis_duvar", ("j", 0): "arayuz_sol", ("j", 1): "arayuz_sag",
           ("k", 0): "giris", ("k", 1): "cikis"}
    sira = ["giris", "cikis", "ic_duvar", "dis_duvar", "arayuz_sol", "arayuz_sag"]
    pts, faces, owner, nbr, pats, nc = yapisal_hex(P, yan, sira)
    yaz_ag(pts, faces, owner, nbr, pats, nc, os.path.join(cikti, "sektor", "constant", "polyMesh"))
    kapali = abs(N * aci - 360.0) < 1e-9
    inst = []
    for k in range(N):
        tf = {"type": "identity"} if k == 0 else {"type": "rotation", "axis": [0, 0, 1], "origin": [0, 0, 0],
                                                  "angle_deg": k * aci}
        inst.append({"name": "s%d" % k, "path": "sektor/constant/polyMesh", "transform": tf})
    ifs = [{"id": "%d" % k, "a": {"instance": "s%d" % k, "patch": "arayuz_sag"},
            "b": {"instance": "s%d" % ((k + 1) % N), "patch": "arayuz_sol"}}
           for k in range(N if kapali else N - 1)]
    man = {"schema": "oscar-private-regions/1",
           "note": "bolge_uret.py sektor: %d x %.6g derece (%s)" % (N, aci, "kapalı halka" if kapali else "açık"),
           "instances": inst, "interfaces": ifs}
    with open(os.path.join(cikti, "bolgeler.json"), "w", encoding="utf-8") as f:
        json.dump(man, f, indent=1, ensure_ascii=False)
    print("sektor: %d hücre x %d kopya (%.6g°, %s) -> %s/bolgeler.json" %
          (nc, N, aci, "kapalı" if kapali else "açık", cikti))


# ------------------------------------------------------------------ birlestir (bağımsız referans)
def birlestir(args):
    mf = os.path.abspath(args["--manifest"])
    md = os.path.dirname(mf)
    man = json.load(open(mf, encoding="utf-8"))
    scale = float(man.get("scale", 1.0))
    ins = man["instances"]
    adlar = [o.get("name", "i%d" % i) for i, o in enumerate(ins)]
    ref = lambda v: v if isinstance(v, int) else adlar.index(v)
    G = []
    for o in ins:
        p = o["path"]
        p = p if os.path.isabs(p) else os.path.join(md, p)
        g = A.oku(p)
        P = g.points * scale if scale != 1.0 else g.points
        g.points = donustur(P, o.get("transform"))
        G.append(g)
    nInst = len(G)
    pidx = lambda i, ad: [t[0] for t in G[i].patches].index(ad)
    sides = []          # (q, taraf) -> (örnek, yama indisi)
    kullanilan = set()
    for q, it in enumerate(man.get("interfaces", [])):
        s = []
        for t in ("a", "b"):
            i = ref(it[t]["instance"])
            s.append((i, pidx(i, it[t]["patch"])))
            kullanilan.add((i, s[-1][1]))
        sides.append(s)
    # birleşim-bul (temsilci = en küçük (örnek, nokta))
    par = {}

    def bul(x):
        while par.setdefault(x, x) != x:
            par[x] = par[par[x]]
            x = par[x]
        return x
    yuz = lambda g, f: g.conn[g.off[f]:g.off[f + 1]]
    kayma = []
    for q, ((ia, pa), (ib, pb)) in enumerate(sides):
        ga, gb = G[ia], G[ib]
        sa, sb = ga.patches[pa][2], gb.patches[pb][2]
        ks = []
        for k in range(ga.patches[pa][3]):
            Aa, Bb = yuz(ga, sa + k), yuz(gb, sb + k)
            n = len(Aa)
            s = int(np.argmin(np.linalg.norm(ga.points[Aa] - gb.points[Bb[0]], axis=1)))
            ks.append(s)
            for m in range(n):
                x, y = bul((ia, int(Aa[(s - m) % n]))), bul((ib, int(Bb[m])))
                if x != y:
                    lo, hi = min(x, y), max(x, y)
                    par[hi] = lo
        kayma.append(ks)
    atilan = [dict() for _ in range(nInst)]
    for x in list(par):
        r = bul(x)
        if r != x:
            atilan[x[0]][x[1]] = r
    poff = [0]
    gp = []
    for i, g in enumerate(G):
        mask = np.ones(len(g.points), bool)
        if atilan[i]:
            mask[np.fromiter(atilan[i].keys(), np.int64)] = False
        arr = np.full(len(g.points), -1, np.int64)
        arr[mask] = poff[-1] + np.arange(int(mask.sum()))
        gp.append(arr)
        poff.append(poff[-1] + int(mask.sum()))
    for i in range(nInst):
        for p, (ri, rp) in atilan[i].items():
            gp[i][p] = gp[ri][rp]
    pts = np.concatenate([G[i].points[np.array([p not in atilan[i] for p in range(len(G[i].points))], bool)]
                          for i in range(nInst)]) if any(atilan) else np.concatenate([g.points for g in G])
    coff = np.cumsum([0] + [g.ncells for g in G])
    # iç yüzler: örnek blokları
    kGo, kGn, kTip, kQ, kK, kBlok = [], [], [], [], [], []
    sahip_ic = []
    for i, g in enumerate(G):
        nI = len(g.neighbour)
        o_ = coff[i] + g.owner[:nI]
        n_ = coff[i] + g.neighbour
        kGo.append(o_), kGn.append(n_), kTip.append(np.zeros(nI, np.int64))
        kQ.append(np.zeros(nI, np.int64)), kK.append(np.arange(nI)), kBlok.append(np.full(nI, i))
        cg = gp[i][g.conn[:g.off[nI]]]
        sz = np.diff(g.off[:nI + 1])
        sahip_ic.append((cg, sz))
    ifyuz = []
    for q, ((ia, pa), (ib, pb)) in enumerate(sides):
        ga, gb = G[ia], G[ib]
        sa, sb = ga.patches[pa][2], gb.patches[pb][2]
        for k in range(ga.patches[pa][3]):
            ca, cb = coff[ia] + ga.owner[sa + k], coff[ib] + gb.owner[sb + k]
            if ca < cb:
                pl, oi = gp[ia][yuz(ga, sa + k)], ia
            else:
                pl, oi = gp[ib][yuz(gb, sb + k)], ib
            ifyuz.append((oi, min(ca, cb), max(ca, cb), q, k, pl))
    # tüm aday iç yüzler + sıralama (blok, sahip, komşu, tip, q, k)
    allGo = np.concatenate(kGo + [np.array([t[1] for t in ifyuz], np.int64)])
    allGn = np.concatenate(kGn + [np.array([t[2] for t in ifyuz], np.int64)])
    allT = np.concatenate(kTip + [np.ones(len(ifyuz), np.int64)])
    allQ = np.concatenate(kQ + [np.array([t[3] for t in ifyuz], np.int64)])
    allK = np.concatenate(kK + [np.array([t[4] for t in ifyuz], np.int64)])
    allB = np.concatenate(kBlok + [np.array([t[0] for t in ifyuz], np.int64)])
    conns = [c for (c, _) in sahip_ic] + [t[5] for t in ifyuz]
    pool = np.concatenate(conns).astype(np.int64)
    sizes = np.concatenate([s for (_, s) in sahip_ic] + [np.array([len(t[5]) for t in ifyuz], np.int64)])
    starts = np.zeros(len(sizes), np.int64)
    np.cumsum(sizes[:-1], out=starts[1:])
    order = np.lexsort((allK, allQ, allT, allGn, allGo, allB))
    sz = sizes[order]
    newoff = np.zeros(len(sz) + 1, np.int64)
    np.cumsum(sz, out=newoff[1:])
    idx = np.arange(newoff[-1]) - np.repeat(newoff[:-1], sz) + np.repeat(starts[order], sz)
    ic_conn = pool[idx]
    owner = list(allGo[order])
    nbr = allGn[order]
    # sınır yamaları (ada göre birleşim, ilk görülme sırası)
    gpat = []
    for i, g in enumerate(G):
        for j, (ad, tip, st, n) in enumerate(g.patches):
            if (i, j) in kullanilan:
                continue
            for e in gpat:
                if e[0] == ad:
                    if e[1] != tip:
                        raise ValueError("yama tipi farklı: %s" % ad)
                    e[2].append((i, j))
                    break
            else:
                gpat.append([ad, tip, [(i, j)]])
    b_conn, b_sz, b_own, pats = [], [], [], []
    for ad, tip, lst in gpat:
        n = 0
        for (i, j) in lst:
            g = G[i]
            _, _, st, m = g.patches[j]
            b_conn.append(gp[i][g.conn[g.off[st]:g.off[st + m]]])
            b_sz.append(np.diff(g.off[st:st + m + 1]))
            b_own.append(coff[i] + g.owner[st:st + m])
            n += m
        pats.append((ad, tip, None, n))
    conn = np.concatenate([ic_conn] + b_conn)
    allsz = np.concatenate([sz] + b_sz)
    off = np.zeros(len(allsz) + 1, np.int64)
    np.cumsum(allsz, out=off[1:])
    own = np.concatenate([np.asarray(owner, np.int64)] + b_own)
    st = len(nbr)
    pl = []
    for (ad, tip, _, n) in pats:
        pl.append((ad, tip, st, n))
        st += n
    ag = A.Ag(np.ascontiguousarray(pts), off, conn, own, nbr.astype(np.int64), pl, int(coff[-1]))
    A.yaz(ag, args["--cikti"], "binary")
    print("birlestir: %s" % ag.ozet())


def kutu(args):
    if "--hex" in args:
        nx, ny, nz = (int(x) for x in args["--hex"].split(","))
        ag = A.hex_ag(nx, ny, nz)
    else:
        bx, by, bz = (int(x) for x in args["--poli"].split(","))
        ag = A.poli_ag(bx, by, bz)
    A.yaz(ag, args["--cikti"], "binary")
    print("kutu: %s" % ag.ozet())


def main(argv):
    if len(argv) < 2 or argv[1] not in ("bol", "sektor", "birlestir", "kutu"):
        print(__doc__)
        return 2
    args, i = {}, 2
    bayraklar = {"--oteleme", "--donme"}
    while i < len(argv):
        if argv[i] in bayraklar:
            args[argv[i]] = "1"
            i += 1
        elif argv[i] in ("--n", "--hex", "--poli", "--merkez") and i + 3 < len(argv) + 1 and "," not in argv[i + 1] \
                and i + 3 < len(argv) and not argv[i + 2].startswith("--"):
            args[argv[i]] = ",".join(argv[i + 1:i + 4])
            i += 4
        else:
            args[argv[i]] = argv[i + 1]
            i += 2
    {"bol": bol, "sektor": sektor, "birlestir": birlestir, "kutu": kutu}[argv[1]](args)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv))
    except (ValueError, KeyError, OSError) as e:
        print("HATA: %s" % e)
        sys.exit(1)
