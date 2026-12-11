#!/usr/bin/env python3
"""OSCAR Private — İP-8bT0 test ağı üreteci (kutu kanal: altıyüzlü ve polihedral) + polyMesh okuyucu/denetleyici.

Kullanım:
    python3 -B tests/ag_uret.py hex  --cikti D [--n NX NY NZ | --hucre N] [--boyut LX LY LZ] [--bicim binary|ascii]
                                     [--yontem python|cozucu] [--cozucu B] [--dogrula]
    python3 -B tests/ag_uret.py poli --cikti D [--n BX BY BZ | --hucre N] [--boyut LX LY LZ] [--bicim binary|ascii]
                                     [--cozucu B] [--dogrula]
    python3 -B tests/ag_uret.py dogrula D [--cozucu B]       (var olan polyMesh'i denetle)

  hex   Kartezyen kutu kanal (nx*ny*nz altıyüzlü). --yontem cozucu: çözücünün kendi kutu ağı
        `oscar_private kutu.json --check-mesh --write-mesh D` ile yazılır (ASCII, %.15g); --yontem python (varsayılan):
        bu betiğin yazıcısı (ikili, LSB;label=32;scalar=64, faceCompactList).
  poli  "Satranç tahtası 2:1 iyileştirme" polihedral ağı (aşağıda). --n blok sayısıdır (BX BY BZ), hücre ~ 4.5*BX*BY*BZ.
  --hucre N   hedef hücre sayısı; boyutlar kanal en-boy oranından (LX:LY:LZ) seçilir (1-5 M hücreye kadar sınandı).
  --dogrula   Python geometrik/topolojik denetim + (--cozucu verilirse) `oscar_private --check-mesh` (sıfır/negatif hacim
              yok, çıkış 0, hücre/yüz sayıları eşleşir).
  Yamalar: xmin 'inlet' (patch), xmax 'outlet' (patch), y/z yüzleri 'walls' (wall) — tests/cases/par_kanal3b.json ile aynı.

POLİHEDRAL YÖNTEM (öneri; basit ama geçerli, OpenFOAM snappyHexMesh'in 2:1 iyileştirme polihedrleriyle aynı tür):
  Alan BX*BY*BZ bloka bölünür; ince örgü (2BX, 2BY, 2BZ) hücredir. (I+J+K) tek olan bloklar 2x2x2 iyileştirilir
  (8 ince altıyüzlü), çift olanlar TEK kaba hücre kalır. Satranç düzeninde her kaba bloğun 6 yüz komşusu ince olduğu
  için kaba hücrenin her iç yüzü 4 ince dörtgene bölünür; tüm kenarlarının orta noktası komşu yüzlerde kullanıldığından
  sınırdaki kaba yüzler 8 noktalı (kenar ortası noktalı) çokgendir. Sonuç: iç kaba hücreler 24 yüzlü, 26 noktalı
  polihedrdir (asılı düğümlü altıyüzlü değil, gerçek çokyüzlü topoloji); ince/kaba boyut sıçraması 2 olduğundan
  kaba-ince yüzlerde çarpıklık (yüz merkezi P-N doğrusu dışında) ve hacim sıçraması vardır -> çözücünün polihedral
  ve çarpıklık yollarını sınar. Tüm yüzler düzlemsel, hücreler kapalı (her kenar hücre içinde iki kez, zıt yönde),
  hacimler pozitif. İnşa: ince örgünün her yüzü, iki yanındaki hücre kimliği farklıysa iç yüzdür (kaba-kaba iç yüz
  oluşmaz); sınırda kaba blok kenarı tek 8-gene birleştirilir. Kullanılmayan noktalar (kaba blok merkezi, kaba sınır
  yüz merkezi) atılır. Yönlendirme: yüz normali sahipten komşuya (sınırda dışa); iç yüzler (sahip, komşu) sıralı
  (üst üçgen), sınır yüzleri yamaya göre gruplu.

Denetimler (dogrula): sahip/komşu aralıkları, komşu>sahip, üst üçgen sıra, yamaların sınırı ardışık kapsaması,
  kullanılmayan nokta yok, hücre kapalılığı |Σ S_f,dış| / Σ|S_f| <= 1e-10, hacim > 0 (ıraksama teoremi, düzlemsel
  yüzde kesin), toplam hacim = kutu hacmi (1e-9 bağıl), yüz düzlemselliği; <= 600 000 hücrede ayrıca kenar
  manifoldluğu (her yönlü kenar hücre içinde tam bir kez zıt yönüyle eşleşir).
Bellek (Python, numpy, üretim): tepe ~490 B/hücre (hex), ~650 B/hücre (poli); 5 M hücre 11-16 s, 2.4-3.3 GB.
Yalnız standart kütüphane + numpy. Çıkış kodu: 0 tamam, 1 denetim başarısız, 2 kullanım hatası.
"""
import json
import os
import re
import subprocess
import sys

sys.dont_write_bytecode = True
import numpy as np

YAMALAR = [("inlet", "patch"), ("outlet", "patch"), ("walls", "wall")]
YAN = {"xmin": 0, "xmax": 1, "ymin": 2, "ymax": 2, "zmin": 2, "zmax": 2}   # yan -> yama indisi
VARSAYILAN_BOYUT = (0.6, 0.1, 0.1)


class Ag:
    """Yüz tabanlı ağ (OpenFOAM polyMesh sözleşmesi)."""

    def __init__(self, points, off, conn, owner, neighbour, patches, ncells, ad=""):
        self.points = points          # (nP,3) float64
        self.off = off                # (nF+1,) int64
        self.conn = conn              # int64
        self.owner = owner            # (nF,) int64
        self.neighbour = neighbour    # (nI,) int64
        self.patches = patches        # [(ad, tip, start, size)]
        self.ncells = int(ncells)
        self.ad = ad

    @property
    def nfaces(self):
        return len(self.owner)

    def ozet(self):
        return "%s%d nokta, %d yüz (%d iç), %d hücre, %d yama" % (
            (self.ad + ": ") if self.ad else "", len(self.points), self.nfaces, len(self.neighbour), self.ncells,
            len(self.patches))


# ------------------------------------------------------------------ ortak kurucu
def _newell(P):
    """(n,k,3) çokgen noktaları -> alan vektörleri (n,3) (Newell)."""
    Q = np.roll(P, -1, axis=1)
    return 0.5 * np.cross(P, Q).sum(axis=1)


def _yonlendir(points, conn, yon, parca=1 << 20):
    """conn satırlarını, Newell normali yon(s,e) ile aynı yönde olacak şekilde yerinde çevirir (parçalı: bellek)."""
    for s in range(0, len(conn), parca):
        e = min(len(conn), s + parca)
        S = _newell(points[conn[s:e]])
        ters = np.nonzero(np.einsum("ij,ij->i", S, yon(s, e)) < 0)[0] + s
        conn[ters] = conn[ters, ::-1]


def _kur(points, ic, sinir, C, npatch, ncells, ad):
    """ic: [(conn (n,k), a, b)], sinir: [(conn (n,k), a, yama)], C: hücre merkezleri.
    Yönlendirir, sıralar, kullanılmayan noktaları atar ve Ag döndürür. Girdi listeleri tüketilir (bellek)."""
    nC = int(ncells)
    gruplar = []   # (conn, own, nei(-1: sınır), anahtar)
    BUYUK = nC * nC
    while ic:
        conn, a, b = ic.pop(0)
        own, nei = np.minimum(a, b), np.maximum(a, b)
        del a, b
        _yonlendir(points, conn, lambda s, e: C[nei[s:e]] - C[own[s:e]])
        gruplar.append((conn, own, nei, own * nC + nei))
    while sinir:
        conn, a, y = sinir.pop(0)
        a = np.asarray(a, np.int64)
        _yonlendir(points, conn, lambda s, e: points[conn[s:e]].mean(axis=1) - C[a[s:e]])
        gruplar.append((conn, a, None, BUYUK + np.asarray(y, np.int64) * nC + a))
    anahtar = np.concatenate([g[3] for g in gruplar])
    sira = np.argsort(anahtar, kind="stable")
    anahtar = anahtar[sira]
    nF = len(anahtar)
    nI = int(np.searchsorted(anahtar, BUYUK))
    konum = np.empty(nF, np.int64)
    konum[sira] = np.arange(nF)
    k = np.concatenate([np.full(len(g[1]), g[0].shape[1], np.int64) for g in gruplar])[sira]
    off = np.zeros(nF + 1, np.int64)
    np.cumsum(k, out=off[1:])
    del k
    conn_t = np.empty(off[-1], np.int64)
    own_t = np.empty(nF, np.int64)
    nei_t = np.empty(nI, np.int64)
    bas = 0
    for gi in range(len(gruplar)):
        g_conn, g_own, g_nei, _ = gruplar[gi]
        gruplar[gi] = None
        n, kk = g_conn.shape
        kon = konum[bas:bas + n]
        hedef = off[kon]
        for c in range(kk):
            conn_t[hedef + c] = g_conn[:, c]
        own_t[kon] = g_own
        if g_nei is not None:
            nei_t[kon] = g_nei
        bas += n
        del g_conn, g_own, g_nei, hedef, kon
    del konum, sira
    yam_t = (anahtar[nI:] - BUYUK) // max(nC, 1)
    patches = []
    for p in range(npatch):
        st = int(np.searchsorted(yam_t, p))
        en = int(np.searchsorted(yam_t, p, side="right"))
        patches.append((YAMALAR[p][0], YAMALAR[p][1], nI + st, en - st))
    del anahtar, yam_t
    # kullanılmayan noktaları at
    kul = np.zeros(len(points), bool)
    kul[conn_t] = True
    yeni = np.cumsum(kul) - 1
    pts = points[kul]
    conn_t = yeni[conn_t]
    return Ag(pts, off, conn_t, own_t, nei_t, patches, nC, ad)


def _kafes_noktalari(FX, FY, FZ, L):
    x = np.linspace(0.0, L[0], FX + 1)
    y = np.linspace(0.0, L[1], FY + 1)
    z = np.linspace(0.0, L[2], FZ + 1)
    Z, Y, X = np.meshgrid(z, y, x, indexing="ij")     # nokta id = i + (FX+1)*(j + (FY+1)*k)
    return np.stack([X.ravel(), Y.ravel(), Z.ravel()], axis=1)


def _kafes_ag(FX, FY, FZ, L, hucre_of, ncells, kaba_blok, ad):
    """İnce kafes (FX,FY,FZ) üzerinde hücre kimliği hucre_of[k,j,i] ile ağ kurar.
    kaba_blok[K,J,I] (ya da None): kaba bloklar; sınırda 8-gen yüzleri bunlardan."""
    NX, NY = FX + 1, FY + 1

    def pid(i, j, k):
        return i + NX * (j + NY * k)

    pts = _kafes_noktalari(FX, FY, FZ, L)
    # hücre merkezleri: ince hücre merkezlerinin ortalaması
    xc = (np.arange(FX) + 0.5) * L[0] / FX
    yc = (np.arange(FY) + 0.5) * L[1] / FY
    zc = (np.arange(FZ) + 0.5) * L[2] / FZ
    hf = hucre_of.ravel()
    say = np.bincount(hf, minlength=ncells).astype(float)
    Kk, Jj, Ii = np.meshgrid(np.arange(FZ), np.arange(FY), np.arange(FX), indexing="ij")
    C = np.stack([np.bincount(hf, xc[Ii.ravel()], ncells), np.bincount(hf, yc[Jj.ravel()], ncells),
                  np.bincount(hf, zc[Kk.ravel()], ncells)], axis=1) / say[:, None]
    del Kk, Jj, Ii
    ic, sinir = [], []
    # --- x-normal yüzler (i düzlemi), y-normal (j), z-normal (k)
    for eks in range(3):
        if eks == 0:
            k, j, i = np.meshgrid(np.arange(FZ), np.arange(FY), np.arange(1, FX), indexing="ij")
            a, b = hucre_of[k, j, i - 1], hucre_of[k, j, i]
            q = np.stack([pid(i, j, k), pid(i, j + 1, k), pid(i, j + 1, k + 1), pid(i, j, k + 1)], -1)
        elif eks == 1:
            k, j, i = np.meshgrid(np.arange(FZ), np.arange(1, FY), np.arange(FX), indexing="ij")
            a, b = hucre_of[k, j - 1, i], hucre_of[k, j, i]
            q = np.stack([pid(i, j, k), pid(i, j, k + 1), pid(i + 1, j, k + 1), pid(i + 1, j, k)], -1)
        else:
            k, j, i = np.meshgrid(np.arange(1, FZ), np.arange(FY), np.arange(FX), indexing="ij")
            a, b = hucre_of[k - 1, j, i], hucre_of[k, j, i]
            q = np.stack([pid(i, j, k), pid(i + 1, j, k), pid(i + 1, j + 1, k), pid(i, j + 1, k)], -1)
        del k, j, i
        m = (a != b).ravel()
        ic.append((q.reshape(-1, 4)[m], a.ravel()[m].astype(np.int64), b.ravel()[m].astype(np.int64)))
        del a, b, q, m
    # --- sınır yüzleri: 6 yan
    kaba = None if kaba_blok is None else kaba_blok
    for yan in ("xmin", "xmax", "ymin", "ymax", "zmin", "zmax"):
        eks = "xyz".index(yan[0])
        ust = yan.endswith("max")
        if eks == 0:
            i0 = FX if ust else 0
            ic_i = FX - 1 if ust else 0
            k, j = np.meshgrid(np.arange(FZ), np.arange(FY), indexing="ij")
            hc = hucre_of[k, j, ic_i]
            q = np.stack([pid(i0, j, k), pid(i0, j + 1, k), pid(i0, j + 1, k + 1), pid(i0, j, k + 1)], -1)
            bl = None if kaba is None else kaba[k // 2, j // 2, ic_i // 2]
            capa = (j % 2 == 0) & (k % 2 == 0)
            # 8-gen: (j0,k0) (j1,k0) (j2,k0) (j2,k1) (j2,k2) (j1,k2) (j0,k2) (j0,k1)
            sek = lambda: np.stack([pid(i0, j, k), pid(i0, j + 1, k), pid(i0, j + 2, k), pid(i0, j + 2, k + 1),
                                    pid(i0, j + 2, k + 2), pid(i0, j + 1, k + 2), pid(i0, j, k + 2),
                                    pid(i0, j, k + 1)], -1)
        elif eks == 1:
            j0 = FY if ust else 0
            jc = FY - 1 if ust else 0
            k, i = np.meshgrid(np.arange(FZ), np.arange(FX), indexing="ij")
            hc = hucre_of[k, jc, i]
            q = np.stack([pid(i, j0, k), pid(i, j0, k + 1), pid(i + 1, j0, k + 1), pid(i + 1, j0, k)], -1)
            bl = None if kaba is None else kaba[k // 2, jc // 2, i // 2]
            capa = (i % 2 == 0) & (k % 2 == 0)
            sek = lambda: np.stack([pid(i, j0, k), pid(i + 1, j0, k), pid(i + 2, j0, k), pid(i + 2, j0, k + 1),
                                    pid(i + 2, j0, k + 2), pid(i + 1, j0, k + 2), pid(i, j0, k + 2),
                                    pid(i, j0, k + 1)], -1)
        else:
            k0 = FZ if ust else 0
            kc = FZ - 1 if ust else 0
            j, i = np.meshgrid(np.arange(FY), np.arange(FX), indexing="ij")
            hc = hucre_of[kc, j, i]
            q = np.stack([pid(i, j, k0), pid(i + 1, j, k0), pid(i + 1, j + 1, k0), pid(i, j + 1, k0)], -1)
            bl = None if kaba is None else kaba[kc // 2, j // 2, i // 2]
            capa = (i % 2 == 0) & (j % 2 == 0)
            sek = lambda: np.stack([pid(i, j, k0), pid(i + 1, j, k0), pid(i + 2, j, k0), pid(i + 2, j + 1, k0),
                                    pid(i + 2, j + 2, k0), pid(i + 1, j + 2, k0), pid(i, j + 2, k0),
                                    pid(i, j + 1, k0)], -1)
        y = YAN[yan]
        if bl is None:
            sinir.append((q.reshape(-1, 4), hc.ravel().astype(np.int64), np.full(hc.size, y)))
        else:
            ince = ~bl
            sinir.append((q[ince], hc[ince].astype(np.int64), np.full(int(ince.sum()), y)))
            m8 = bl & capa
            s8 = sek()
            sinir.append((s8[m8], hc[m8].astype(np.int64), np.full(int(m8.sum()), y)))
    return _kur(pts, ic, sinir, C, len(YAMALAR), ncells, ad)


def hex_ag(nx, ny, nz, L=VARSAYILAN_BOYUT):
    hucre_of = np.arange(nx * ny * nz, dtype=np.int64).reshape(nz, ny, nx)
    return _kafes_ag(nx, ny, nz, L, hucre_of, nx * ny * nz, None, "hex %dx%dx%d" % (nx, ny, nz))


def poli_ag(bx, by, bz, L=VARSAYILAN_BOYUT):
    """Satranç tahtası 2:1 iyileştirme polihedral ağı (belge başı)."""
    K, J, I = np.meshgrid(np.arange(bz), np.arange(by), np.arange(bx), indexing="ij")
    ince = ((I + J + K) % 2) == 1
    kaba = ~ince
    del K, J, I
    adet = np.where(ince, 8, 1).ravel()
    bas = np.zeros(adet.size, np.int64)
    np.cumsum(adet[:-1], out=bas[1:])
    ncells = int(adet.sum())
    FX, FY, FZ = 2 * bx, 2 * by, 2 * bz
    k, j, i = np.meshgrid(np.arange(FZ), np.arange(FY), np.arange(FX), indexing="ij")
    b = (i // 2) + bx * ((j // 2) + by * (k // 2))
    yerel = (i % 2) + 2 * (j % 2) + 4 * (k % 2)
    hucre_of = bas[b] + np.where(ince.ravel()[b], yerel, 0)
    del k, j, i, b, yerel
    return _kafes_ag(FX, FY, FZ, L, hucre_of, ncells, kaba, "poli %dx%dx%d blok" % (bx, by, bz))


def boyut_sec(hedef, tip, L=VARSAYILAN_BOYUT):
    """Hedef hücre sayısı için (n1,n2,n3): hex -> hücre, poli -> blok (hücre ~4.5 blok). Kübik hücreye yakın."""
    birim = 4.5 if tip == "poli" else 1.0
    nb = max(1.0, hedef / birim)
    h = (L[0] * L[1] * L[2] / nb) ** (1.0 / 3.0)
    n = [max(2, int(round(l / h))) for l in L]
    return tuple(n)


# ------------------------------------------------------------------ yazıcı
def _baslik(bicim, cls, obj, not_=""):
    s = 'FoamFile\n{\n    version     2.0;\n    format      %s;\n' % bicim
    if bicim == "binary":
        s += '    arch        "LSB;label=%d;scalar=64";\n'
    s += '    class       %s;\n    location    "constant/polyMesh";\n    object      %s;\n' % (cls, obj)
    if not_:
        s += '    note        "%s";\n' % not_
    return s + "}\n\n"


def yaz(ag, dizin, bicim="binary"):
    """polyMesh yazar (dizin = .../constant/polyMesh). binary: faceCompactList, label 32 (gerekirse 64)."""
    os.makedirs(dizin, exist_ok=True)
    lb = 32 if max(len(ag.conn), len(ag.points), ag.nfaces) < 2 ** 31 - 1 else 64
    ldt = "<i4" if lb == 32 else "<i8"
    meta = "nPoints:%d nCells:%d nFaces:%d nInternalFaces:%d" % (len(ag.points), ag.ncells, ag.nfaces,
                                                                 len(ag.neighbour))

    def bas(obj, cls, not_=""):
        h = _baslik(bicim, cls, obj, not_)
        return (h % lb) if bicim == "binary" else h

    def liste_b(f, a, dt):
        a = np.ascontiguousarray(a, dtype=dt)
        n = len(a) if a.ndim == 1 else a.shape[0]
        f.write(b"%d\n(" % n)
        f.write(a.tobytes())
        f.write(b")\n")

    def ascii_label(f, a):
        f.write(b"%d\n(\n" % len(a))
        if len(a):
            f.write(("\n".join(map(str, a.tolist())) + "\n").encode())
        f.write(b")\n")

    tmp = lambda ad: os.path.join(dizin, ad)
    with open(tmp("points"), "wb") as f:
        f.write(bas("points", "vectorField").encode())
        if bicim == "binary":
            liste_b(f, ag.points, "<f8")
        else:
            f.write(b"%d\n(\n" % len(ag.points))
            f.write("".join("(%.17g %.17g %.17g)\n" % tuple(p) for p in ag.points.tolist()).encode())
            f.write(b")\n")
    with open(tmp("faces"), "wb") as f:
        if bicim == "binary":
            f.write(bas("faces", "faceCompactList").encode())
            liste_b(f, ag.off, ldt)
            liste_b(f, ag.conn, ldt)
        else:
            f.write(bas("faces", "faceList").encode())
            f.write(b"%d\n(\n" % ag.nfaces)
            c, o = ag.conn.tolist(), ag.off.tolist()
            f.write("".join("%d(%s)\n" % (o[i + 1] - o[i], " ".join(map(str, c[o[i]:o[i + 1]])))
                            for i in range(ag.nfaces)).encode())
            f.write(b")\n")
    for ad, a in (("owner", ag.owner), ("neighbour", ag.neighbour)):
        with open(tmp(ad), "wb") as f:
            f.write(bas(ad, "labelList", meta).encode())
            if bicim == "binary":
                liste_b(f, a, ldt)
            else:
                ascii_label(f, a)
    with open(tmp("boundary"), "w", encoding="utf-8") as f:
        f.write(_baslik("ascii", "polyBoundaryMesh", "boundary"))
        f.write("%d\n(\n" % len(ag.patches))
        for (ad, tip, st, n) in ag.patches:
            f.write("    %s\n    {\n        type            %s;\n        nFaces          %d;\n"
                    "        startFace       %d;\n    }\n" % (ad, tip, n, st))
        f.write(")\n")
    return dizin


# ------------------------------------------------------------------ okuyucu (ascii/binary; tek yer)
class FoamDosya:
    """FoamFile okuyucu: labelList / vectorField / faceCompactList / faceList, ascii ya da binary (LSB)."""

    def __init__(self, yol):
        self.yol = yol
        self.d = open(yol, "rb").read()
        i = self.d.find(b"FoamFile")
        if i < 0:
            raise ValueError("%s: FoamFile başlığı yok" % yol)
        a = self.d.index(b"{", i)
        e = self.d.index(b"}", a)
        bas = self.d[a + 1:e].decode("utf-8", "replace")

        def al(k):
            m = re.search(r"(?:^|\s)%s\s+\"?([^;\"]*)\"?\s*;" % k, bas)
            return m.group(1).strip() if m else ""
        self.bicim = al("format") or "ascii"
        self.cls = al("class")
        arch = al("arch")
        self.lb = 8 if "label=64" in arch else 4
        self.sb = 4 if "scalar=32" in arch else 8
        self.pos = e + 1
        # yorumları atla (yalnız başlık sonrası ilk sayıya kadar)

    def _bosluk(self):
        d = self.d
        while True:
            while self.pos < len(d) and d[self.pos:self.pos + 1].isspace():
                self.pos += 1
            if d.startswith(b"//", self.pos):
                self.pos = d.index(b"\n", self.pos) + 1
                continue
            if d.startswith(b"/*", self.pos):
                self.pos = d.index(b"*/", self.pos) + 2
                continue
            return

    def _int(self):
        self._bosluk()
        m = re.compile(rb"[-+]?\d+").match(self.d, self.pos)
        if not m:
            raise ValueError("%s: tamsayı bekleniyordu (konum %d)" % (self.yol, self.pos))
        self.pos = m.end()
        return int(m.group(0))

    def _beklenen(self, c):
        self._bosluk()
        if self.d[self.pos:self.pos + 1] != c:
            raise ValueError("%s: '%s' bekleniyordu (konum %d)" % (self.yol, c.decode(), self.pos))
        self.pos += 1

    def _ham(self, nbayt):
        self._beklenen(b"(")
        if self.pos + nbayt > len(self.d):
            raise ValueError("%s: ikili liste kısa" % self.yol)
        b = self.d[self.pos:self.pos + nbayt]
        self.pos += nbayt
        self._beklenen(b")")
        return b

    def label_listesi(self):
        n = self._int()
        self._bosluk()
        if self.d[self.pos:self.pos + 1] == b"{":
            self.pos += 1
            v = self._int()
            self._beklenen(b"}")
            return np.full(n, v, np.int64)
        if n == 0:
            if self.d[self.pos:self.pos + 1] == b"(":
                self._beklenen(b"(")
                self._beklenen(b")")
            return np.zeros(0, np.int64)
        if self.bicim == "binary":
            return np.frombuffer(self._ham(n * self.lb), "<i4" if self.lb == 4 else "<i8").astype(np.int64)
        self._beklenen(b"(")
        e = self.d.index(b")", self.pos)
        a = np.array(self.d[self.pos:e].split(), dtype=np.int64)
        self.pos = e + 1
        if len(a) != n:
            raise ValueError("%s: %d eleman beklenirken %d okundu" % (self.yol, n, len(a)))
        return a

    def vektor_listesi(self):
        n = self._int()
        if n == 0:
            return np.zeros((0, 3))
        if self.bicim == "binary":
            return np.frombuffer(self._ham(n * 3 * self.sb), "<f8" if self.sb == 8 else "<f4").astype(float).reshape(n, 3)
        self._beklenen(b"(")
        # son ')' : n tane (x y z) sonrası
        govde = self.d[self.pos:]
        a = np.array(govde.replace(b"(", b" ").replace(b")", b" ").split()[:3 * n], dtype=float)
        if len(a) != 3 * n:
            raise ValueError("%s: nokta listesi kısa" % self.yol)
        return a.reshape(n, 3)

    def yuzler(self):
        if self.cls == "faceCompactList":
            off = self.label_listesi()
            conn = self.label_listesi()
            return off, conn
        if self.bicim == "binary":
            raise ValueError("%s: ikili faceList desteklenmiyor" % self.yol)
        n = self._int()
        self._beklenen(b"(")
        govde = self.d[self.pos:]
        toks = re.findall(rb"(\d+)\s*\(([^)]*)\)", govde)[:n]
        if len(toks) != n:
            raise ValueError("%s: yüz listesi kısa" % self.yol)
        k = np.array([int(t[0]) for t in toks], np.int64)
        conn = np.array(b" ".join(t[1] for t in toks).split(), np.int64)
        off = np.zeros(n + 1, np.int64)
        np.cumsum(k, out=off[1:])
        return off, conn


def label_oku(yol):
    return FoamDosya(yol).label_listesi()


def sinir_oku(yol):
    t = open(yol, encoding="utf-8", errors="replace").read()
    t = t[t.index("}", t.index("FoamFile")) + 1:]
    out = []
    for m in re.finditer(r"(\w+)\s*\{([^}]*)\}", t):
        g = m.group(2)

        def al(k):
            mm = re.search(r"%s\s+([^;]+);" % k, g)
            return mm.group(1).strip() if mm else None
        out.append((m.group(1), al("type"), int(al("startFace") or 0), int(al("nFaces") or 0)))
    return out


def oku(dizin):
    """polyMesh dizini (… /constant/polyMesh, … /constant ya da vaka dizini) -> Ag."""
    for c in (dizin, os.path.join(dizin, "polyMesh"), os.path.join(dizin, "constant", "polyMesh")):
        if os.path.isfile(os.path.join(c, "faces")):
            dizin = c
            break
    else:
        raise ValueError("%s: polyMesh bulunamadı" % dizin)
    pts = FoamDosya(os.path.join(dizin, "points")).vektor_listesi()
    off, conn = FoamDosya(os.path.join(dizin, "faces")).yuzler()
    own = label_oku(os.path.join(dizin, "owner"))
    nei = label_oku(os.path.join(dizin, "neighbour"))
    pat = sinir_oku(os.path.join(dizin, "boundary"))
    nc = int(max(own.max(initial=-1), nei.max(initial=-1)) + 1)
    return Ag(pts, off, conn, own, nei, pat, nc, os.path.basename(os.path.dirname(os.path.dirname(dizin))))


# ------------------------------------------------------------------ doğrulama
def dogrula(ag, kutu=None, manifold_sinir=600000):
    """Döner: [(ad, geçti, değer metni)]."""
    s = []
    nF, nI, nC = ag.nfaces, len(ag.neighbour), ag.ncells
    own, nei = ag.owner, ag.neighbour
    s.append(("sahip aralığı", bool(own.min() >= 0 and own.max() < nC), "[%d,%d]" % (own.min(), own.max())))
    s.append(("komşu > sahip (iç yüz)", bool(np.all(nei > own[:nI])), "%d iç yüz" % nI))
    us = bool(np.all(np.diff(own[:nI]) >= 0)) and bool(np.all((np.diff(own[:nI]) > 0) | (np.diff(nei) > 0)))
    s.append(("üst üçgen sıra (sahip, komşu artan)", us, ""))
    cov = nI
    ok = True
    for (_, _, st, n) in ag.patches:
        ok = ok and st == cov
        cov += n
    s.append(("yamalar sınırı ardışık kapsar", ok and cov == nF, "%d/%d" % (cov, nF)))
    kul = np.zeros(len(ag.points), bool)
    kul[ag.conn] = True
    s.append(("kullanılmayan nokta yok", bool(kul.all()), "%d kullanılmayan" % int((~kul).sum())))
    k = np.diff(ag.off)
    s.append(("yüz nokta sayısı >= 3", bool(k.min() >= 3), "min %d maks %d" % (k.min(), k.max())))
    # alan vektörleri ve yüz merkezleri (boyuta göre gruplu Newell)
    S = np.zeros((nF, 3))
    Fc = np.zeros((nF, 3))
    duz = 0.0
    for kk in np.unique(k):
        ids = np.nonzero(k == kk)[0]
        P = ag.points[ag.conn[ag.off[ids][:, None] + np.arange(kk)[None, :]]]
        Sk = _newell(P)
        S[ids] = Sk
        Fc[ids] = P.mean(axis=1)
        nrm = Sk / np.linalg.norm(Sk, axis=1)[:, None]
        sap = np.abs(np.einsum("ijk,ik->ij", P - Fc[ids][:, None, :], nrm)).max(axis=1)
        h = np.sqrt(np.linalg.norm(Sk, axis=1))
        duz = max(duz, float((sap / h).max()))
    s.append(("yüzler düzlemsel (maks sapma/√A)", duz <= 1e-9, "%.2e" % duz))
    # kapalılık
    top = np.zeros((nC, 3))
    mag = np.zeros(nC)
    a = np.linalg.norm(S, axis=1)
    for d in range(3):
        top[:, d] = np.bincount(own, S[:, d], nC) - np.bincount(nei, S[:nI, d], nC)
    mag = np.bincount(own, a, nC) + np.bincount(nei, a[:nI], nC)
    kap = float((np.linalg.norm(top, axis=1) / mag).max())
    s.append(("hücreler kapalı |ΣS|/Σ|S|", kap <= 1e-10, "%.2e" % kap))
    # hacim: V = 1/3 Σ S·(x_f - x_ref), x_ref = hücre yüz merkezleri ortalaması
    say = np.bincount(own, minlength=nC) + np.bincount(nei, minlength=nC)
    ref = np.stack([(np.bincount(own, Fc[:, d], nC) + np.bincount(nei, Fc[:nI, d], nC)) / say for d in range(3)], 1)
    t_own = np.einsum("ij,ij->i", S, Fc - ref[own])
    t_nei = -np.einsum("ij,ij->i", S[:nI], Fc[:nI] - ref[nei])
    V = (np.bincount(own, t_own, nC) + np.bincount(nei, t_nei, nC)) / 3.0
    s.append(("hacimler pozitif", bool(V.min() > 0), "min %.3e maks %.3e" % (V.min(), V.max())))
    if kutu is not None:
        hv = kutu[0] * kutu[1] * kutu[2]
        r = abs(V.sum() - hv) / hv
        s.append(("toplam hacim = kutu hacmi", r <= 1e-9, "bağıl %.1e" % r))
    yuz_hucre = (np.bincount(own, minlength=nC) + np.bincount(nei, minlength=nC))
    s.append(("hücre başına yüz", bool(yuz_hucre.min() >= 4), "min %d maks %d" % (yuz_hucre.min(), yuz_hucre.max())))
    if nC <= manifold_sinir:
        # her hücrede yönlü kenarlar: sahip tarafı yüz sırası, komşu tarafı ters; (a,b) ile (b,a) tam bir kez eşleşmeli
        fidx = np.repeat(np.arange(nF), k)
        pos = np.arange(len(ag.conn)) - ag.off[fidx]
        nxt = ag.conn[ag.off[fidx] + (pos + 1) % k[fidx]]
        p0 = ag.conn
        c_o = own[fidx]
        ic_m = fidx < nI
        cell = np.concatenate([c_o, nei[fidx[ic_m]]])
        e_a = np.concatenate([p0, nxt[ic_m]])
        e_b = np.concatenate([nxt, p0[ic_m]])
        lo, hi = np.minimum(e_a, e_b), np.maximum(e_a, e_b)
        yon = (e_a < e_b).astype(np.int8)
        o = np.lexsort((yon, hi, lo, cell))
        cell, lo, hi, yon = cell[o], lo[o], hi[o], yon[o]
        ayni = (cell[1:] == cell[:-1]) & (lo[1:] == lo[:-1]) & (hi[1:] == hi[:-1])
        # gruplar tam 2 elemanlı ve yönler zıt olmalı
        n_e = len(cell)
        ok2 = n_e % 2 == 0 and bool(np.all(ayni[0::2])) and (n_e < 3 or not bool(np.any(ayni[1::2])))
        ok2 = ok2 and bool(np.all(yon[0::2] != yon[1::2]))
        s.append(("kenar manifoldluğu (hücre başına)", ok2, "%d yarım kenar" % n_e))
    else:
        s.append(("kenar manifoldluğu", True, "atlandı (> %d hücre)" % manifold_sinir))
    return s


def vaka_sozlugu(mesh, cikti="out_par_kanal3b", iter_=None):
    """par_kanal3b.json'u okuyup mesh bloğunu değiştirir."""
    c = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "cases", "par_kanal3b.json"),
                       encoding="utf-8"))
    c["mesh"] = mesh
    c["output"]["dir"] = cikti
    if iter_ is not None:
        c["control"]["iterations"] = iter_
    return c


def cozucu_dogrula(cozucu, pm_dizin, calisma=None):
    """oscar_private --check-mesh ile polyMesh'i denetler. Döner: (geçti, bilgi sözlüğü, çıktı)."""
    calisma = calisma or os.path.dirname(os.path.abspath(pm_dizin))
    vj = os.path.join(calisma, "ag_denetim.json")
    with open(vj, "w", encoding="utf-8") as f:
        json.dump(vaka_sozlugu({"type": "polyMesh", "path": os.path.abspath(pm_dizin)}, "out_ag_denetim"), f, indent=1)
    r = subprocess.run([cozucu, vj, "--check-mesh"], capture_output=True, text=True, errors="replace")
    o = r.stdout + r.stderr
    bilgi = {"rc": r.returncode}
    m = re.search(r"Ağ: (\d+) nokta, (\d+) yüz \((\d+) iç\), (\d+) hücre", o)
    if m:
        bilgi.update(points=int(m.group(1)), faces=int(m.group(2)), internal=int(m.group(3)), cells=int(m.group(4)))
    m = re.search(r"Non-ortogonallik: en büyük ([\d.]+)", o)
    if m:
        bilgi["maks_nonorth"] = float(m.group(1))
    m = re.search(r"En büyük çarpıklık: ([\d.]+)", o)
    if m:
        bilgi["maks_carpiklik"] = float(m.group(1))
    m = re.search(r"Toplam hacim: (\S+)", o)
    if m:
        bilgi["hacim"] = float(m.group(1))
    gec = r.returncode == 0 and "negatif" not in o and "cells" in bilgi
    return gec, bilgi, o


def cozucu_kutu_ag(cozucu, n, L, pm_dizin, calisma):
    """Çözücünün kutu ağını --check-mesh --write-mesh ile polyMesh olarak yazar (ASCII)."""
    os.makedirs(pm_dizin, exist_ok=True)
    c = vaka_sozlugu({"type": "box", "n": list(n), "min": [0, 0, 0], "max": list(L),
                      "faces": {"xmin": "inlet", "xmax": "outlet", "ymin": "walls", "ymax": "walls",
                                "zmin": "walls", "zmax": "walls"}, "types": {"walls": "wall"}}, "out_kutu_yaz")
    vj = os.path.join(calisma, "kutu_yaz.json")
    with open(vj, "w", encoding="utf-8") as f:
        json.dump(c, f, indent=1)
    r = subprocess.run([cozucu, vj, "--check-mesh", "--write-mesh", pm_dizin], capture_output=True, text=True,
                       errors="replace")
    if r.returncode != 0 or not os.path.isfile(os.path.join(pm_dizin, "faces")):
        raise RuntimeError("çözücü kutu ağını yazamadı: " + (r.stdout + r.stderr)[-400:])
    return pm_dizin


def uret(tip, n=None, hucre=None, L=VARSAYILAN_BOYUT):
    if n is None:
        n = boyut_sec(hucre or 100000, tip, L)
    return hex_ag(*n, L=L) if tip == "hex" else poli_ag(*n, L=L)


def main(argv):
    import argparse
    import time
    ap = argparse.ArgumentParser(description="OSCAR Private test ağı üreteci", add_help=True)
    ap.add_argument("tip", choices=["hex", "poli", "dogrula"])
    ap.add_argument("dizin", nargs="?", help="dogrula için polyMesh dizini")
    ap.add_argument("--cikti")
    ap.add_argument("--n", nargs=3, type=int)
    ap.add_argument("--hucre", type=float)
    ap.add_argument("--boyut", nargs=3, type=float, default=list(VARSAYILAN_BOYUT))
    ap.add_argument("--bicim", choices=["binary", "ascii"], default="binary")
    ap.add_argument("--yontem", choices=["python", "cozucu"], default="python")
    ap.add_argument("--cozucu")
    ap.add_argument("--dogrula", action="store_true")
    try:
        a = ap.parse_args(argv)
    except SystemExit as e:
        return 0 if e.code == 0 else 2
    L = tuple(a.boyut)
    t0 = time.time()
    if a.tip == "dogrula":
        if not a.dizin:
            print("HATA: dogrula bir polyMesh dizini ister")
            return 2
        ag = oku(a.dizin)
        pm = a.dizin
        kutu = None
    else:
        if not a.cikti:
            print("HATA: --cikti gerekli")
            return 2
        pm = os.path.join(a.cikti, "constant", "polyMesh")
        if a.tip == "hex" and a.yontem == "cozucu":
            if not a.cozucu:
                print("HATA: --yontem cozucu için --cozucu gerekli")
                return 2
            n = a.n or boyut_sec(a.hucre or 1e5, "hex", L)
            cozucu_kutu_ag(os.path.abspath(a.cozucu), n, L, pm, os.path.abspath(a.cikti))
            ag = oku(pm) if a.dogrula else None
        else:
            ag = uret(a.tip, a.n, a.hucre, L)
            yaz(ag, pm, a.bicim)
        kutu = L
        print("Yazıldı: %s (%.1f s)" % (pm, time.time() - t0))
    if ag is not None:
        print(ag.ozet())
    rc = 0
    if a.dogrula or a.tip == "dogrula":
        for (ad, g, d) in dogrula(ag, kutu):
            print("  [%s] %-40s %s" % ("OK" if g else "HATA", ad, d))
            rc |= 0 if g else 1
        if a.cozucu:
            g, bilgi, o = cozucu_dogrula(os.path.abspath(a.cozucu), pm)
            esle = bilgi.get("cells") == ag.ncells and bilgi.get("faces") == ag.nfaces
            print("  [%s] oscar_private --check-mesh: %s" % ("OK" if g and esle else "HATA", bilgi))
            rc |= 0 if (g and esle) else 1
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
