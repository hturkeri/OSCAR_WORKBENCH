#!/usr/bin/env python3
"""Yüzey ağı ölçüm aracı (polyMesher yüzey iyileştirme şartnamesi, faz 1: denetim + taban çizgisi).

Üç yüzey AYRI ölçülür:
  (i)   son yüzey üçgen ağı (Gmsh 2. geçiş)    -> cfg'ye 'surfaceOnly <dosya.vtk>' eklenmiş ayrı bir çalıştırma
                                                (aynı kod yolu, aynı üçgenler; üçgen sayısı tam koşunun
                                                "surface: N triangles" satırıyla karşılaştırılır)
  (ii)  BL kapak yüzeyi (çekirdeğin sınırı)     -> 'keepStages tet' ile yazılan stage_core_tets.vtk'nin sınır
                                                üçgenleri; CAD yüz kimliği bl_kayit.json (seviye N -> seviye 0)
                                                ve (i) üzerinden geri kazanılır
  (iii) yazılmış ağın duvar çokgenleri          -> OpenFOAM polyMesh dizini ya da Fluent .msh.h5
Bütün uzunluklar CAD birimindedir (polyMesher 'scale' uygulanmadan önceki birim; swirler: mm).  OpenFOAM
çıktısı metre ile yazılır: noktalar 1/scale ile CAD birimine çevrilir (--olcek).

Komutlar
  olc     : bir ya da birkaç yüzeyi bölgeler üzerinde ölçer, JSON (+ isteğe bağlı Markdown / VTK) yazar
  gecis1  : backend'in 1. geçişini ve yüz başına boyut kuralını (auto: P25) Python Gmsh ile yeniden kurar ve
            yüz başına örnek dağılımını, hedef boyut alanını ve ince katı duvar üzerinden boyut taşınmasını ölçer
  vtk     : bir bölgenin gerçek yüzey çokgenlerini (görüntü üçgenleri değil) VTK polydata olarak yazar

Bölge tanımı (komut satırında, çıktıya aynen yazılır):
  ad:tip:anahtar=değer:...   tip = kutu | silindir | halka | tum
    kutu     lo=x,y,z hi=x,y,z
    silindir o=x,y,z a=ax,ay,az t=t0,t1 r=R          (eksen boyunca t0..t1, yarıçap <= R)
    halka    o=... a=... t=t0,t1 r=r0,r1             (r0 <= yarıçap <= r1)
    tum      (geometrik sınır yok)
  ek süzgeçler: yama=ad1,ad2  yuz=12,13 (CAD yüz kimliği; bilinmeyen yüzlerde süzgeç uygulanamaz -> uyarı)
  Seçim yüzün alan ağırlık merkezine göre yapılır.

Formüller (her biri JSON'da 'tanimlar' altında da yazılıdır) -- bkz. TANIMLAR sözlüğü.
Bağımlılık: yalnız numpy (+ CAD sorguları için isteğe bağlı gmsh Python modülü; Fluent .h5 için h5py).
"""
import argparse
import hashlib
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

TANIMLAR = {
    "dagilim": "min, p1, p5, p10, medyan, p90, p95, p99, maks (numpy 'linear' yüzdelik), adet, ortalama",
    "kenar_uzunlugu": "benzersiz yüzey kenarları |x_b - x_a| (her kenar bir kez)",
    "alan": "A = |S|, S = 0.5 * sum_i (p_i - c) x (p_(i+1) - c), c = köşe ortalaması (yelpaze alan vektörü)",
    "yerel_boyut_h": "üçgen: kenar uzunluklarının ortalaması; çokgen: komşu çokgen (ortak kenar) alan merkezlerine "
                     "ortalama uzaklık (dual aralığı = duvara komşu hacim hücresi merkez aralığı)",
    "ucgen_kalite_q": "q = 4 sqrt(3) A / (l1^2 + l2^2 + l3^2)  (eşkenar = 1, dejenere -> 0)",
    "ucgen_min_aci": "en küçük iç açı [derece] (kosinüs teoremi)",
    "kenar_orani": "l_max / l_min (yüz içinde)",
    "valans": "iç düğümün kenar sayısı; iç düğüm = komşu bütün üçgenleri aynı CAD yüzünde (CAD kimliği yoksa: "
              "aynı yamada) olan düğüm. 6'ya yakın valans altıgene yakın dual çokgen verir (rapor, zorunluluk değil)",
    "cokgen_kenar_sayisi": "çokgenin köşe/kenar sayısı",
    "uzama": "sqrt(l2 / l1): l2 >= l1 alan ikinci moment tensörünün düzlem içi özdeğerleri (alan merkezine göre, "
             "yelpaze üçgenleriyle tam integral: J = sum A_t/12 (sum v v^T + s s^T), s = v1+v2+v3); düzgün çokgen = 1",
    "kisa_kenar_orani": "l_min / l_max (çokgen içinde); ayrıca l_min / sqrt(A)",
    "icbukeylik": "ters (reflex) köşe sayısı: ((p_i - p_(i-1)) x (p_(i+1) - p_i)) . n < -1e-9 |..|;  "
                  "alan açığı = 1 - A / A_dışbükey_zarf (yalnız ters köşeli çokgenlerde hesaplanır)",
    "boyut_gecisi": "ortak kenarlı iki yüz için uzunluk oranı r_L = max(s_a, s_b) / min(s_a, s_b), s = sqrt(A); "
                    "alan oranı r_A = r_L^2 ayrı adla verilir. Hacim oranı yüzey ölçüsü değildir (burada yok). "
                    "yuz_ici = iki yüz aynı CAD yüzünde",
    "normal_degisimi": "ortak kenarlı iki yüzün birim normalleri arasındaki açı [derece]; yuz_ici süzgeci aynı",
    "duzluk": "flatness = |S| / sum |S_t| (S_t yelpaze üçgen alan vektörleri; düzlemsel = 1, OpenFOAM tanımına benzer)",
    "carpiklik_uzaklik": "max_i |(p_i - g) . n| / sqrt(A)  (g alan merkezi, n alan normali)",
    "carpiklik_aci": "max_t aci(S_t, S) [derece]: yelpaze üçgen normallerinin yüz normalinden en büyük sapması",
    "cad_sapmasi": "köşe: d = min_F |p - CP_F(p)|, F = kendi CAD yüzü ve ona kenar komşu CAD yüzleri; merkez: "
                   "alan merkezinin kendi CAD yüzüne uzaklığı; ikisi de mutlak ve /h ile",
    "daire": "silindirik CAD yüzü, uç yaylar üzerindeki düğümler açıya göre sıralanır: theta_i = ardışık açı farkı; "
             "eleman/daire = 360 / ortalama theta; kiriş modeli h = 2 R sin(theta/2), sehim = R (1 - cos(theta/2)) "
             "(theta radyan) -- daire bağıntıları, genel boyut formülü değil; istenen N = max(4, round(360/acı)); "
             "h_min sınırı theta_hmin = 2 asin(h_min / 2R)",
    "aralik": "kaynak = bölgedeki yüzün alan merkezi; ışın akışkana doğru iç normal yönünde; ilk çarpılan sınır "
              "yüzü. karsi_duvar: n_kaynak . n_hedef <= -cos(45 derece) (iç normaller birbirine bakıyor) ve ışın "
              "hedef yüze akışkan tarafından giriyor; egik_kose: açı ölçütü sağlanmıyor; acik_sinir: hedef "
              "inlet/outlet; isabet_yok: d_maks içinde yok; gecersiz: ışın hedefe katı tarafından giriyor "
              "(yönlendirme hatası). D = ışın boyu; D/h = aralık boyunca yerel boyut sayısı; poly ağda ayrıca "
              "hücre yürüyüşü ile aralık boyunca geçilen hücre sayısı. katı_kalınlığı: aynı ışın dış normal "
              "yönünde (katının içinden) karşı yüze kadar -- ince katı duvarın karşı yüzü aralık sayılmaz",
    "ozellik_kenari": "çokgen ağda backend kuralı: iki komşu yüzün yaması farklı ya da normal açısı > featureAngle",
    "cad_egri_sinifi": "iki CAD yüzü arasındaki eğri, örneklerde dış normaller arası en büyük açı phi: "
                       "puruzsuz phi < 10, orta 10 <= phi < featureAngle, keskin phi >= featureAngle",
    "egri_korunma": "eğri örneğinin en yakın çokgen özellik kenarına uzaklığı <= 0.1 x o kenarın boyu ise korunmuş; "
                    "'kenar_izi' aynı ölçüt herhangi bir çokgen kenarıyla",
    "egri_gecen_cokgen": "köşelerinden biri kendi CAD yüzüne 0.05 h'den uzak, başka bir CAD yüzüne bundan yakın olan çokgen",
    "gecerlilik": "manifold: her kenar tam 2 yüzde; yön tutarlılığı: ortak kenar iki yüzde ters yönde; boş yüz: "
                  "A < 1e-12 h^2; kapalı hacim işareti (yönü bilinen ağda > 0); ters yüz AYRI ölçülmez (yönlendirme "
                  "komşuluktan türetildiği için tek tek ters yüz bu araçla tespit edilemez); öz-kesişim: örneklenen "
                  "yelpaze üçgenlerinin ortak köşesi olmayan yakın üçgenlerle kenar-üçgen kesişim testi",
}


# ============================================================================================ küçük yardımcılar
def dagilim(v):
    v = np.asarray(v, float).ravel()
    v = v[np.isfinite(v)]
    if len(v) == 0:
        return {"adet": 0}
    p = np.percentile(v, [1, 5, 10, 50, 90, 95, 99])
    return {"adet": int(len(v)), "min": float(v.min()), "p1": float(p[0]), "p5": float(p[1]), "p10": float(p[2]),
            "medyan": float(p[3]), "p90": float(p[4]), "p95": float(p[5]), "p99": float(p[6]),
            "maks": float(v.max()), "ortalama": float(v.mean())}


def _norm(v):
    return np.sqrt(np.einsum("ij,ij->i", v, v))


def _unit(v):
    n = _norm(v)
    return v / np.where(n > 0, n, 1.0)[:, None]


def poly_index(off):
    size = np.diff(off)
    n = len(size)
    fi = np.repeat(np.arange(n), size)
    pos = np.arange(int(off[-1]))
    last = off[1:] - 1
    nxt = pos + 1
    nxt[last] = off[:-1]
    prv = pos - 1
    prv[off[:-1]] = last
    return size, fi, nxt, prv


def _reduce(arr, off, fn=np.add):
    """reduceat over polygon segments (all polygons non-empty)."""
    return fn.reduceat(arr, off[:-1], axis=0)


def sha256_dosya(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


# ============================================================================================ geometri çekirdeği
def ucgen_en_yakin(p, a, b, c):
    """Ericson 5.1.5, vektörel: p, a, b, c (m,3) -> en yakın nokta (m,3)."""
    ab, ac, ap = b - a, c - a, p - a
    d1, d2 = np.einsum("ij,ij->i", ab, ap), np.einsum("ij,ij->i", ac, ap)
    bp = p - b
    d3, d4 = np.einsum("ij,ij->i", ab, bp), np.einsum("ij,ij->i", ac, bp)
    cp = p - c
    d5, d6 = np.einsum("ij,ij->i", ab, cp), np.einsum("ij,ij->i", ac, cp)
    vc = d1 * d4 - d3 * d2
    vb = d5 * d2 - d1 * d6
    va = d3 * d6 - d5 * d4
    den = va + vb + vc
    den = np.where(np.abs(den) > 0, den, 1.0)
    v = vb / den
    w = vc / den
    out = a + v[:, None] * ab + w[:, None] * ac
    done = np.zeros(len(p), bool)

    def put(mask, val):
        nonlocal done
        m = mask & ~done
        out[m] = val[m]
        done |= m

    put((d1 <= 0) & (d2 <= 0), a)
    put((d3 >= 0) & (d4 <= d3), b)
    t = d1 / np.where(d1 - d3 != 0, d1 - d3, 1.0)
    put((vc <= 0) & (d1 >= 0) & (d3 <= 0), a + t[:, None] * ab)
    put((d6 >= 0) & (d5 <= d6), c)
    t = d2 / np.where(d2 - d6 != 0, d2 - d6, 1.0)
    put((vb <= 0) & (d2 >= 0) & (d6 <= 0), a + t[:, None] * ac)
    e1, e2 = d4 - d3, d5 - d6
    t = e1 / np.where(e1 + e2 != 0, e1 + e2, 1.0)
    put((va <= 0) & (e1 >= 0) & (e2 >= 0), b + t[:, None] * (c - b))
    return out


def isin_ucgen(o, d, a, b, c, eps=1e-12):
    """Möller-Trumbore; o, d (R,3); a, b, c (T,3) -> t (R,T) (isabet yoksa inf), u, v."""
    e1, e2 = b - a, c - a
    pv = np.cross(d[:, None, :], e2[None, :, :])
    det = np.einsum("rtk,tk->rt", pv, e1)
    ok = np.abs(det) > eps * (np.linalg.norm(e1, axis=1) * np.linalg.norm(e2, axis=1))[None, :]
    inv = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
    tv = o[:, None, :] - a[None, :, :]
    u = np.einsum("rtk,rtk->rt", tv, pv) * inv
    qv = np.cross(tv, e1[None, :, :])
    v = np.einsum("rk,rtk->rt", d, qv) * inv
    t = np.einsum("tk,rtk->rt", e2, qv) * inv
    tol = 1e-9
    hit = ok & (u >= -tol) & (v >= -tol) & (u + v <= 1 + tol)
    return np.where(hit, t, np.inf), u, v


class UcgenIzgara:
    """Üçgenleri sınır kutularının kapladığı ızgara hücrelerine kova olarak yerleştirir (aday arama)."""

    def __init__(self, A, B, C, hucre, genis=0.0):
        self.A, self.B, self.C = A, B, C
        lo = np.minimum(np.minimum(A, B), C) - genis
        hi = np.maximum(np.maximum(A, B), C) + genis
        self.h = float(hucre)
        self.o = lo.min(0) - 1e-9
        i0 = np.floor((lo - self.o) / self.h).astype(np.int64)
        i1 = np.floor((hi - self.o) / self.h).astype(np.int64)
        self.dim = i1.max(0) + 2
        n = i1 - i0 + 1
        cnt = n.prod(1)
        tri = np.repeat(np.arange(len(A)), cnt)
        k = np.arange(cnt.sum()) - np.repeat(np.cumsum(cnt) - cnt, cnt)
        nx, ny = n[tri, 0], n[tri, 1]
        ix = i0[tri, 0] + k % nx
        iy = i0[tri, 1] + (k // nx) % ny
        iz = i0[tri, 2] + k // (nx * ny)
        key = self._key(ix, iy, iz)
        order = np.argsort(key, kind="stable")
        self.key_s = key[order]
        self.tri_s = tri[order]
        self.uk, self.st, self.ct = np.unique(self.key_s, return_index=True, return_counts=True)

    def _key(self, ix, iy, iz):
        return (iz * self.dim[1] + iy) * self.dim[0] + ix

    def hucre_anahtari(self, x):
        i = np.floor((x - self.o) / self.h).astype(np.int64)
        bad = (i < 0).any(1) | (i >= self.dim[None, :]).any(1)
        i = np.clip(i, 0, self.dim - 1)
        return self._key(i[:, 0], i[:, 1], i[:, 2]), bad

    def adaylar(self, keys):
        """keys (m,) -> (sorgu indisi, üçgen indisi) çiftleri."""
        pos = np.searchsorted(self.uk, keys)
        pos = np.clip(pos, 0, len(self.uk) - 1)
        found = self.uk[pos] == keys
        cnt = np.where(found, self.ct[pos], 0)
        q = np.repeat(np.arange(len(keys)), cnt)
        k = np.arange(cnt.sum()) - np.repeat(np.cumsum(cnt) - cnt, cnt)
        t = self.tri_s[np.repeat(self.st[pos], cnt) + k]
        return q, t

    def en_yakin(self, X, parca=200000):
        """X (m,3) -> (üçgen indisi, uzaklık, en yakın nokta); hücresi boş noktalar için kaba kuvvet."""
        m = len(X)
        best = np.full(m, np.inf)
        bt = np.full(m, -1, np.int64)
        bp = np.zeros((m, 3))
        keys, bad = self.hucre_anahtari(X)
        q, t = self.adaylar(keys)
        for s in range(0, len(q), parca):
            qq, tt = q[s:s + parca], t[s:s + parca]
            cp = ucgen_en_yakin(X[qq], self.A[tt], self.B[tt], self.C[tt])
            d = _norm(cp - X[qq])
            order = np.lexsort((d, qq))
            qq, tt, d, cp = qq[order], tt[order], d[order], cp[order]
            first = np.r_[True, qq[1:] != qq[:-1]]
            qf = qq[first]
            better = d[first] < best[qf]
            best[qf[better]] = d[first][better]
            bt[qf[better]] = tt[first][better]
            bp[qf[better]] = cp[first][better]
        miss = np.where((bt < 0) | (best > 0.5 * self.h))[0]
        for s in range(0, len(miss), 64):  # kaba kuvvet yedek (hücre dışı / uzak noktalar)
            ii = miss[s:s + 64]
            for i in ii:
                cp = ucgen_en_yakin(np.repeat(X[i:i + 1], len(self.A), 0), self.A, self.B, self.C)
                d = _norm(cp - X[i])
                j = int(np.argmin(d))
                if d[j] < best[i]:
                    best[i], bt[i], bp[i] = d[j], j, cp[j]
        return bt, best, bp


# ============================================================================================ yüzey
class Yuzey:
    """Çokgen yüzey: P (n,3), off/nod (CSR), yüz başına yama indisi ve CAD yüz kimliği (-1 = bilinmiyor).
    yon_disa = True: alan normalleri akışkanın dışına bakar (kapalı yüzey için doğrulanmış/ayarlanmış)."""

    def __init__(self, P, off, nod, yama=None, yama_adlari=None, yama_turleri=None, cad=None, tur="cokgen", ad="",
                 yon_disa=False):
        self.P = np.ascontiguousarray(P, float).reshape(-1, 3)
        self.off = np.asarray(off, np.int64)
        self.nod = np.asarray(nod, np.int64)
        self.n = len(self.off) - 1
        self.yama = np.zeros(self.n, np.int64) if yama is None else np.asarray(yama, np.int64)
        self.yama_adlari = list(yama_adlari or ["sinir"])
        self.yama_turleri = list(yama_turleri or ["wall"] * len(self.yama_adlari))
        self.cad = np.full(self.n, -1, np.int64) if cad is None else np.asarray(cad, np.int64)
        self.tur = tur
        self.ad = ad
        self.yon_disa = yon_disa
        self._g = None
        self._e = None

    # ------------------------------------------------------------------ geometri
    def geo(self):
        if self._g is not None:
            return self._g
        P, off, nod = self.P, self.off, self.nod
        size, fi, nxt, prv = poly_index(off)
        c0 = _reduce(P[nod], off) / size[:, None]
        a = P[nod] - c0[fi]
        b = P[nod[nxt]] - c0[fi]
        fan = 0.5 * np.cross(a, b)
        S = _reduce(fan, off)
        A = _norm(S)
        fa = _norm(fan)
        Asum = _reduce(fa, off)
        fc = (c0[fi] + P[nod] + P[nod[nxt]]) / 3.0
        w = np.maximum(fa, 1e-300)
        g = _reduce(fc * w[:, None], off) / _reduce(w, off)[:, None]
        n = _unit(S)
        el = _norm(P[nod[nxt]] - P[nod])
        self._g = dict(size=size, fi=fi, nxt=nxt, prv=prv, c0=c0, fan=fan, S=S, A=A, Asum=Asum, g=g, n=n, el=el,
                       fa=fa)
        return self._g

    def kenarlar(self):
        """benzersiz kenarlar: a, b (a<b), yüzler (nE,2; -1 yok), kullanım sayısı, yön tutarlılığı."""
        if self._e is not None:
            return self._e
        G = self.geo()
        ea, eb = self.nod, self.nod[G["nxt"]]
        lo, hi = np.minimum(ea, eb), np.maximum(ea, eb)
        NP = max(len(self.P), 1)
        key = lo * NP + hi
        order = np.argsort(key, kind="stable")
        ks = key[order]
        uk, st, ct = np.unique(ks, return_index=True, return_counts=True)
        eid = np.empty(len(key), np.int64)
        eid[order] = np.repeat(np.arange(len(uk)), ct)
        ef = np.full((len(uk), 2), -1, np.int64)
        ef[:, 0] = G["fi"][order[st]]
        two = ct >= 2
        ef[two, 1] = G["fi"][order[st[two] + 1]]
        tutarli = np.ones(len(uk), bool)
        o1, o2 = order[st[two]], order[st[two] + 1]
        tutarli[two] = ea[o1] == eb[o2]
        self._e = dict(a=uk // NP, b=uk % NP, ef=ef, ct=ct, tutarli=tutarli, eid=eid)
        return self._e

    def yerel_boyut(self):
        G = self.geo()
        if self.tur == "ucgen":
            return _reduce(G["el"], self.off) / G["size"]
        E = self.kenarlar()
        m = E["ct"] == 2
        fa, fb = E["ef"][m, 0], E["ef"][m, 1]
        d = _norm(G["g"][fa] - G["g"][fb])
        s = np.bincount(fa, d, self.n) + np.bincount(fb, d, self.n)
        c = np.bincount(fa, None, self.n) + np.bincount(fb, None, self.n)
        h = np.where(c > 0, s / np.maximum(c, 1), np.sqrt(G["A"]))
        return h

    def alt(self, mask, ad=None):
        """yüz alt kümesi (noktalar paylaşılır)."""
        idx = np.where(mask)[0]
        G = self.geo()
        size = G["size"][idx]
        off = np.zeros(len(idx) + 1, np.int64)
        np.cumsum(size, out=off[1:])
        sel = np.concatenate([np.arange(self.off[i], self.off[i + 1]) for i in idx]) if len(idx) else np.zeros(0, int)
        Y = Yuzey(self.P, off, self.nod[sel], self.yama[idx], self.yama_adlari, self.yama_turleri, self.cad[idx], self.tur,
                  ad or self.ad, self.yon_disa)
        return Y

    def yelpaze_ucgenleri(self):
        """(A, B, C, yüz) yelpaze üçgenleri (merkez = köşe ortalaması); üçgen yüzler aynen."""
        G = self.geo()
        if self.tur == "ucgen" and (G["size"] == 3).all():
            T = self.nod.reshape(-1, 3)
            return self.P[T[:, 0]], self.P[T[:, 1]], self.P[T[:, 2]], np.arange(self.n)
        return G["c0"][G["fi"]], self.P[self.nod], self.P[self.nod[G["nxt"]]], G["fi"]

    # ------------------------------------------------------------------ yön
    def yonlendir(self):
        """Kapalı manifold üçgen/çokgen yüzeyi tutarlı yönlendirir; her bağlı bileşen dış normalli; iç içe
        bileşenler (akışkan içindeki katı adası) içe çevrilir.  Dönüş: bileşen sayısı."""
        E = self.kenarlar()
        m = E["ct"] == 2
        fa, fb, ok = E["ef"][m, 0], E["ef"][m, 1], E["tutarli"][m]
        n = self.n
        # komşuluk CSR
        src = np.r_[fa, fb]
        dst = np.r_[fb, fa]
        flip_need = np.r_[~ok, ~ok]
        order = np.argsort(src, kind="stable")
        src, dst, flip_need = src[order], dst[order], flip_need[order]
        st = np.searchsorted(src, np.arange(n + 1))
        flip = np.zeros(n, bool)
        comp = np.full(n, -1, np.int64)
        nc = 0
        for s0 in range(n):
            if comp[s0] >= 0:
                continue
            comp[s0] = nc
            stack = [s0]
            while stack:
                u = stack.pop()
                for k in range(st[u], st[u + 1]):
                    v = dst[k]
                    want = flip[u] ^ flip_need[k]
                    if comp[v] < 0:
                        comp[v] = nc
                        flip[v] = want
                        stack.append(v)
            nc += 1
        self._ters_cevir(flip)
        G = self.geo()
        vol = np.bincount(comp, np.einsum("ij,ij->i", G["g"], G["S"]) / 3.0, nc)
        flip2 = vol[comp] < 0
        self._ters_cevir(flip2)
        if nc > 1:  # iç içe bileşenler: bir bileşenin bir noktası başka bileşenin içindeyse ters çevrilir
            G = self.geo()
            inside_count = np.zeros(nc, int)
            A, B, C, f = self.yelpaze_ucgenleri()
            fc = comp[f]
            for k in range(nc):
                i0 = int(np.where(comp == k)[0][0])
                p = G["g"][i0:i0 + 1]
                d = np.array([[0.5773, 0.5779, 0.5767]])
                d = d / np.linalg.norm(d)
                for j in range(nc):
                    if j == k:
                        continue
                    mm = fc == j
                    t, _, _ = isin_ucgen(p, d, A[mm], B[mm], C[mm])
                    if (np.isfinite(t) & (t > 0)).sum() % 2 == 1:
                        inside_count[k] += 1
            flip3 = (inside_count % 2 == 1)[comp]
            self._ters_cevir(flip3)
        self.yon_disa = True
        return nc

    def _ters_cevir(self, mask):
        if not mask.any():
            return
        nod = self.nod.copy()
        for i in np.where(mask)[0]:
            a, b = self.off[i], self.off[i + 1]
            nod[a:b] = np.r_[nod[a], nod[a + 1:b][::-1]]
        self.nod = nod
        self._g = None
        self._e = None


# ============================================================================================ okuyucular
def vtk_polydata_oku(path):
    """polyMesher writeSurfaceVtk çıktısı (ASCII legacy): POINTS, POLYGONS, CELL_DATA face / patch."""
    with open(path) as f:
        tok = f.read().split()
    i = tok.index("POINTS")
    n = int(tok[i + 1])
    P = np.array(tok[i + 3:i + 3 + 3 * n], float).reshape(-1, 3)
    j = tok.index("POLYGONS", i)
    m, tot = int(tok[j + 1]), int(tok[j + 2])
    arr = np.array(tok[j + 3:j + 3 + tot], np.int64)
    sizes, nod, off, k = [], [], [0], 0
    for _ in range(m):
        s = int(arr[k])
        nod.append(arr[k + 1:k + 1 + s])
        off.append(off[-1] + s)
        k += s + 1
    nod = np.concatenate(nod) if nod else np.zeros(0, np.int64)
    data = {}
    k = j + 3 + tot
    while k < len(tok):
        if tok[k] == "SCALARS":
            name = tok[k + 1]
            k += 4 if tok[k + 3] != "LOOKUP_TABLE" else 3
            if tok[k] == "LOOKUP_TABLE":
                k += 2
            try:
                data[name] = np.array(tok[k:k + m], np.int64)
            except ValueError:  # aracın kendi yazdığı double alanlar (vtk_yaz)
                data[name] = np.array(tok[k:k + m], float)
            k += m
        else:
            k += 1
    return P, np.array(off, np.int64), nod, data


def vtk_tet_oku(path):
    with open(path) as f:
        tok = f.read().split()
    i = tok.index("POINTS")
    n = int(tok[i + 1])
    P = np.array(tok[i + 3:i + 3 + 3 * n], float).reshape(-1, 3)
    j = tok.index("CELLS", i)
    m, tot = int(tok[j + 1]), int(tok[j + 2])
    arr = np.array(tok[j + 3:j + 3 + tot], np.int64).reshape(m, -1)
    if arr.shape[1] != 5 or not (arr[:, 0] == 4).all():
        raise ValueError(f"{path}: yalnız tetrahedron beklenir")
    return P, arr[:, 1:]


def cfg_oku(path):
    """polyMesher cfg: ölçüm için gereken anahtarlar (yama sırası backend'in getPatch sırasıdır)."""
    c = dict(scale=1.0, minSize=-1.0, maxSize=-1.0, growthRate=1.2, curvatureAngle=18.0, featureAngle=40.0,
             faceSizing="auto", faceSizeRatio=1.5, faceSizes=[], patches=[], defaultPatch="walls", geometry=None,
             layers=None, satirlar=[])
    with open(path) as f:
        for line in f:
            line = line.split("#")[0].strip()
            if not line:
                continue
            c["satirlar"].append(line)
            w = line.split()
            k = w[0]
            if k in ("scale", "minSize", "maxSize", "growthRate", "curvatureAngle", "featureAngle", "faceSizeRatio"):
                c[k] = float(w[1])
            elif k == "geometry":
                c["geometry"] = w[1]
            elif k == "faceSizing":
                c["faceSizing"] = w[1]
            elif k == "faceSize":
                c["faceSizes"].append((w[1], float(w[2])))
            elif k == "defaultPatch":
                c["defaultPatch"] = w[1]
            elif k == "patch":
                p = dict(name=w[1], type="wall", faces=[])
                mode = None
                for t in w[2:]:
                    if t == "type":
                        mode = "type"
                    elif t in ("faces", "label"):
                        mode = t
                    elif mode == "type":
                        p["type"] = t
                        mode = None
                    elif mode == "faces":
                        p["faces"].append(int(t))
                c["patches"].append(p)
            elif k == "layers":
                c["layers"] = line
    c["faceSizeRatio"] = max(1.0, c["faceSizeRatio"])
    return c


def cfg_yama_adlari(cfg, n_cad_faces=None):
    names = [p["name"] for p in cfg["patches"]]
    types = [p["type"] for p in cfg["patches"]]
    names.append(cfg["defaultPatch"])  # yalnız kullanılırsa var olur; indis yine de sonda
    types.append("wall")
    return names, types


def ucgen_yuzey_oku(vtk_path, cfg=None):
    P, off, nod, data = vtk_polydata_oku(vtk_path)
    names, types = cfg_yama_adlari(cfg) if cfg else (None, None)
    Y = Yuzey(P, off, nod, data.get("patch"), names, types, data.get("face"), "ucgen", os.path.basename(vtk_path))
    Y.yonlendir()
    return Y


def tet_sinir_yuzeyi(path):
    """stage_core_tets.vtk -> sınır üçgenleri, tetten dışa (akışkanın dışına) yönlü."""
    P, T = vtk_tet_oku(path)
    fv = np.array([[1, 2, 3], [0, 3, 2], [0, 1, 3], [0, 2, 1]])
    F = T[:, fv].reshape(-1, 3)
    opp = T.reshape(-1)  # yüz k, tet köşesi k'nin karşısındaki yüzdür
    s = np.sort(F, 1)
    NP = len(P)
    key = (s[:, 0] * NP + s[:, 1]) * NP + s[:, 2]
    uk, inv, ct = np.unique(key, return_inverse=True, return_counts=True)
    once = ct[inv] == 1
    F, opp = F[once], opp[once]
    n = np.cross(P[F[:, 1]] - P[F[:, 0]], P[F[:, 2]] - P[F[:, 0]])
    flip = np.einsum("ij,ij->i", n, P[opp] - P[F[:, 0]]) > 0
    F[flip] = F[flip][:, [0, 2, 1]]
    off = np.arange(len(F) + 1) * 3
    return P, F, off


def kapak_yuzeyi_oku(tet_vtk, Ys, kayit=None):
    """(ii) BL kapak yüzeyi; CAD yüz/yama kimliği (i)'den: kapak düğümü (i) düğümüyle çakışıyorsa o düğüm;
    değilse bl_kayit.json'da seviye-n noktası bu düğüm olan sütunun seviye-0 noktası -> (i) düğümü."""
    P, F, off = tet_sinir_yuzeyi(tet_vtk)
    diag = float(np.linalg.norm(Ys.P.max(0) - Ys.P.min(0)))
    tol = 1e-6 * diag
    src = P.copy()
    if kayit is not None:
        s = kayit["sutunlar"]
        top, w0 = [], []
        for xyz, n in zip(s["xyz"], s["n"]):
            if n and n > 0:
                top.append(xyz[n])
                w0.append(xyz[0])
        if top:
            top, w0 = np.array(top, float), np.array(w0, float)
            jt, dt = en_yakin_nokta(P, top)
            ok = dt < tol
            src[jt[ok]] = w0[ok]  # kapak noktası -> duvar noktası
    idx, d = en_yakin_nokta(Ys.P, src)
    eslesmeyen = int((d > tol).sum())
    T0 = Ys.nod.reshape(-1, 3)
    NP = len(Ys.P)
    s0 = np.sort(T0, 1)
    k0 = (s0[:, 0] * NP + s0[:, 1]) * NP + s0[:, 2]
    Fm = idx[F]
    s1 = np.sort(Fm, 1)
    k1 = (s1[:, 0] * NP + s1[:, 1]) * NP + s1[:, 2]
    order = np.argsort(k0)
    pos = np.clip(np.searchsorted(k0[order], k1), 0, len(k0) - 1)
    found = k0[order][pos] == k1
    j = order[pos]
    cad = np.where(found, Ys.cad[j], -1)
    yama = np.where(found, Ys.yama[j], -1)
    Y = Yuzey(P, off, F.ravel(), yama, Ys.yama_adlari, Ys.yama_turleri, cad, "ucgen", os.path.basename(tet_vtk), True)
    Y.ys_tri = np.where(found, j, -1)          # kapak üçgeni -> (i) üçgeni (aynı bağlantı, duvar seviyesi)
    Y.ys_dugum = idx                           # kapak düğümü -> (i) düğümü
    Y.ref_ys = Ys
    Y.eslesme = {"kapak_dugumu_eslesmeyen": eslesmeyen, "ucgen_eslesmeyen": int((~found).sum()), "ucgen": len(F)}
    return Y


def en_yakin_nokta(X, Q, hucre_kat=0.5):
    """Q'nun her noktası için X'teki en yakın nokta (ızgara + kaba kuvvet yedek). Dönüş (indis, uzaklık)."""
    X = np.asarray(X, float)
    Q = np.asarray(Q, float)
    span = float(np.linalg.norm(X.max(0) - X.min(0))) if len(X) else 1.0
    h = max(span / max(len(X), 1) ** (1 / 3.0), 1e-12)
    o = X.min(0) - 1e-9
    ix = np.floor((X - o) / h).astype(np.int64)
    dim = ix.max(0) + 3
    key = (ix[:, 2] * dim[1] + ix[:, 1]) * dim[0] + ix[:, 0]
    order = np.argsort(key, kind="stable")
    ks = key[order]
    uk, st, ct = np.unique(ks, return_index=True, return_counts=True)
    best = np.full(len(Q), np.inf)
    bi = np.full(len(Q), -1, np.int64)
    iq = np.floor((Q - o) / h).astype(np.int64)
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            for dz in (-1, 0, 1):
                j = iq + np.array([dx, dy, dz])
                valid = (j >= 0).all(1) & (j < dim).all(1)
                kq = (j[:, 2] * dim[1] + j[:, 1]) * dim[0] + j[:, 0]
                pos = np.clip(np.searchsorted(uk, kq), 0, len(uk) - 1)
                f = valid & (uk[pos] == kq)
                cnt = np.where(f, ct[pos], 0)
                q = np.repeat(np.arange(len(Q)), cnt)
                k = np.arange(cnt.sum()) - np.repeat(np.cumsum(cnt) - cnt, cnt)
                xi = order[np.repeat(st[pos], cnt) + k]
                d = _norm(X[xi] - Q[q])
                o2 = np.lexsort((d, q))
                q, xi, d = q[o2], xi[o2], d[o2]
                first = np.r_[True, q[1:] != q[:-1]] if len(q) else np.zeros(0, bool)
                qf = q[first]
                b = d[first] < best[qf]
                best[qf[b]] = d[first][b]
                bi[qf[b]] = xi[first][b]
    miss = np.where(best > h)[0]
    for s in range(0, len(miss), 256):
        ii = miss[s:s + 256]
        D = np.linalg.norm(Q[ii][:, None, :] - X[None, :, :], axis=2) if len(X) < 200000 else None
        if D is None:
            for i in ii:
                d = _norm(X - Q[i])
                bi[i] = int(np.argmin(d))
                best[i] = d[bi[i]]
        else:
            bi[ii] = D.argmin(1)
            best[ii] = D[np.arange(len(ii)), bi[ii]]
    return bi, best


def poly_duvar_oku(path, olcek=1.0, birim_carpani=None):
    """Yazılmış ağ (OpenFOAM dizini / Fluent .msh.h5) -> (PolyMesh, bütün sınır yüzleri Yuzey'i CAD biriminde).
    OpenFOAM: noktalar / olcek (polyMesher 'scale'); Fluent: dosya birimi 'mm' ise 1 (CAD mm varsayımı)."""
    from pmgui.meshio_poly import read_fluent_h5, read_openfoam_polymesh, resolve_polymesh_dir
    if str(path).lower().endswith(".h5"):
        m = read_fluent_h5(path)
        k = birim_carpani if birim_carpani else {"mm": 1.0, "m": 1000.0}.get((m.length_unit or "mm").lower(), 1.0)
        kimlik = {"tur": "fluent_h5", "yol": os.path.abspath(path), "sha256": sha256_dosya(path)}
    else:
        d = resolve_polymesh_dir(path)
        m = read_openfoam_polymesh(d)
        k = birim_carpani if birim_carpani else 1.0 / olcek
        kimlik = {"tur": "openfoam_polymesh", "yol": d}
        h = hashlib.sha256()
        for fn in ("points", "faces", "owner", "neighbour", "boundary"):
            p = os.path.join(d, fn)
            if os.path.exists(p):
                h.update(open(p, "rb").read())
        kimlik["parmak_izi_sha256"] = h.hexdigest()
    kimlik.update(hucre=int(m.n_cells), yuz=int(m.n_faces), dugum=int(m.n_points), cad_birimi_carpani=k)
    ni = m.n_internal
    nb = m.n_faces - ni
    off = m.face_offsets[ni:] - m.face_offsets[ni]
    nod = m.face_nodes[m.face_offsets[ni]:m.face_offsets[-1]]
    fp = m.face_patch[ni:]
    Y = Yuzey(m.points * k, off, nod, fp, [p.name for p in m.patches], [p.type for p in m.patches], None, "cokgen",
              os.path.basename(str(path).rstrip("/")), True)
    Y.mesh = m
    Y.mesh_carpan = k
    Y.ilk_yuz = ni
    return Y, kimlik


# ============================================================================================ bölgeler
class Bolge:
    def __init__(self, metin):
        self.metin = metin
        parts = metin.split(":")
        self.ad, self.tip = parts[0], parts[1]
        self.kv = {}
        for p in parts[2:]:
            k, v = p.split("=", 1)
            self.kv[k] = v
        f = lambda k, d=None: [float(x) for x in self.kv[k].split(",")] if k in self.kv else d
        self.lo, self.hi = f("lo"), f("hi")
        self.o = np.array(f("o", [0, 0, 0]))
        a = np.array(f("a", [1, 0, 0]))
        self.a = a / np.linalg.norm(a)
        self.t = f("t", [-np.inf, np.inf])
        r = f("r", [0, np.inf])
        self.r = [0.0, r[0]] if self.tip == "silindir" and len(r) == 1 else r
        self.yama = self.kv["yama"].split(",") if "yama" in self.kv else None
        self.yuz = [int(x) for x in self.kv["yuz"].split(",")] if "yuz" in self.kv else None
        if self.tip not in ("kutu", "silindir", "halka", "tum"):
            raise ValueError(f"bölge tipi: kutu | silindir | halka | tum ({metin})")

    def geometrik(self, X):
        if self.tip == "tum":
            return np.ones(len(X), bool)
        if self.tip == "kutu":
            return ((X >= np.array(self.lo)) & (X <= np.array(self.hi))).all(1)
        d = X - self.o
        t = d @ self.a
        r = _norm(d - t[:, None] * self.a[None, :])
        return (t >= self.t[0]) & (t <= self.t[1]) & (r >= self.r[0]) & (r <= self.r[1])

    def maske(self, Y: Yuzey, X=None):
        X = Y.geo()["g"] if X is None else X
        m = self.geometrik(X)
        uyari = []
        if self.yama:
            names = np.array(Y.yama_adlari + ["?"])
            yp = np.where((Y.yama >= 0) & (Y.yama < len(Y.yama_adlari)), Y.yama, len(Y.yama_adlari))
            m &= np.isin(names[yp], self.yama)
        if self.yuz:
            if (Y.cad < 0).all():
                uyari.append("CAD yüz kimliği yok: yuz= süzgeci uygulanamadı")
            else:
                m &= np.isin(Y.cad, self.yuz)
        return m, uyari

    def json(self):
        return {"metin": self.metin, "ad": self.ad, "tip": self.tip, "parametreler": self.kv}


# ============================================================================================ CAD sorgusu (gmsh)
class Cad:
    def __init__(self, step):
        import gmsh
        self.gmsh = gmsh
        if not gmsh.isInitialized():
            gmsh.initialize()
        gmsh.option.setNumber("General.Terminal", 0)
        gmsh.option.setNumber("General.Verbosity", 0)
        gmsh.model.add("yuzey_olcum_cad")
        gmsh.model.occ.importShapes(step)
        gmsh.model.occ.synchronize()
        self.step = step
        self.yuzler = [t for _, t in gmsh.model.getEntities(2)]
        self.tip = {t: gmsh.model.getType(2, t) for t in self.yuzler}
        self.egriler = [t for _, t in gmsh.model.getEntities(1)]
        self.egri_yuz = {}
        for c in self.egriler:
            up, _ = gmsh.model.getAdjacencies(1, c)
            self.egri_yuz[c] = [int(x) for x in up]
        self.komsu = {t: set() for t in self.yuzler}
        for c, fl in self.egri_yuz.items():
            for a in fl:
                for b in fl:
                    if a != b:
                        self.komsu[a].add(b)
        self.kose = np.array([gmsh.model.getValue(0, t, []) for _, t in gmsh.model.getEntities(0)]).reshape(-1, 3)

    def yakin(self, dim, tag, X, parca=20000):
        out = np.empty_like(X)
        for s in range(0, len(X), parca):
            cp, _ = self.gmsh.model.getClosestPoint(dim, int(tag), X[s:s + parca].ravel().tolist())
            out[s:s + parca] = np.array(cp).reshape(-1, 3)
        return out

    def uzaklik(self, X, tags):
        """her nokta için verilen CAD yüzüne uzaklık (tags (m,))."""
        d = np.full(len(X), np.inf)
        for t in np.unique(tags):
            if t < 0:
                continue
            m = tags == t
            d[m] = _norm(self.yakin(2, t, X[m]) - X[m])
        return d

    def egrilik_boyutu(self, X, tags, N):
        """h_egr = 2 pi / (N kappa_max) (dairede 2 pi R / N); düzlemde inf."""
        g = self.gmsh
        h = np.full(len(X), np.inf)
        for t in np.unique(tags):
            if t < 0 or self.tip.get(int(t)) == "Plane":
                continue
            m = np.where(tags == t)[0]
            uv = np.array(g.model.getParametrization(2, int(t), X[m].ravel().tolist()))
            k1, k2, _, _ = g.model.getPrincipalCurvatures(int(t), uv.tolist())
            k = np.maximum(np.abs(np.array(k1)), np.abs(np.array(k2)))
            h[m] = np.where(k > 1e-12, 2 * np.pi / (N * np.maximum(k, 1e-300)), np.inf)
        return h


# ============================================================================================ ölçüler
def ucgen_olculeri(Y: Yuzey, mask):
    G = Y.geo()
    tri = mask & (G["size"] == 3)
    out = {"ucgen_sayisi": int(tri.sum())}
    if not tri.any():
        return out
    idx = np.where(tri)[0]
    st = Y.off[idx]
    p0, p1, p2 = Y.P[Y.nod[st]], Y.P[Y.nod[st + 1]], Y.P[Y.nod[st + 2]]
    l0, l1, l2 = _norm(p1 - p2), _norm(p2 - p0), _norm(p0 - p1)
    A = 0.5 * _norm(np.cross(p1 - p0, p2 - p0))
    q = 4 * np.sqrt(3) * A / np.maximum(l0 ** 2 + l1 ** 2 + l2 ** 2, 1e-300)

    def ang(a, b, c):
        return np.degrees(np.arccos(np.clip((b * b + c * c - a * a) / np.maximum(2 * b * c, 1e-300), -1, 1)))

    amin = np.minimum(np.minimum(ang(l0, l1, l2), ang(l1, l2, l0)), ang(l2, l0, l1))
    L = np.stack([l0, l1, l2], 1)
    out.update(kalite_q=dagilim(q), min_aci=dagilim(amin), kenar_orani=dagilim(L.max(1) / np.maximum(L.min(1), 1e-300)))
    out["q_alti_0_3"] = int((q < 0.3).sum())
    out["min_aci_alti_20"] = int((amin < 20).sum())
    # valans: iç düğümler
    E = Y.kenarlar()
    allm = np.ones(Y.n, bool)
    lab = Y.cad if (Y.cad >= 0).any() else Y.yama
    fi = G["fi"]
    nodes = Y.nod
    labn_min = np.full(len(Y.P), np.iinfo(np.int64).max)
    labn_max = np.full(len(Y.P), np.iinfo(np.int64).min)
    np.minimum.at(labn_min, nodes, lab[fi])
    np.maximum.at(labn_max, nodes, lab[fi])
    sel_node = np.zeros(len(Y.P), bool)
    sel_node[Y.nod[np.repeat(tri, G["size"])]] = True
    deg = np.bincount(E["a"], None, len(Y.P)) + np.bincount(E["b"], None, len(Y.P))
    bnd = np.zeros(len(Y.P), bool)
    open_e = E["ct"] != 2
    bnd[E["a"][open_e]] = True
    bnd[E["b"][open_e]] = True
    inner = sel_node & (labn_min == labn_max) & ~bnd
    v = deg[inner]
    out["ic_dugum_valansi"] = {"adet": int(inner.sum()), "dagilim": {str(k): int((v == k).sum()) for k in range(3, 11)},
                               "ortalama": float(v.mean()) if len(v) else None,
                               "6_orani": float((v == 6).mean()) if len(v) else None,
                               "5_7_orani": float(((v >= 5) & (v <= 7)).mean()) if len(v) else None}
    del allm
    return out


def cokgen_olculeri(Y: Yuzey, mask):
    G = Y.geo()
    idx = np.where(mask)[0]
    out = {}
    if not len(idx):
        return out
    size = G["size"]
    out["kenar_sayisi"] = {"dagilim": {str(k): int((size[idx] == k).sum()) for k in range(3, 13)},
                           "13_ve_ustu": int((size[idx] >= 13).sum()), "ortalama": float(size[idx].mean())}
    # uzama: alan ikinci moment tensörü
    fi = G["fi"]
    g = G["g"]
    v1 = G["c0"][fi] - g[fi]
    v2 = Y.P[Y.nod] - g[fi]
    v3 = Y.P[Y.nod[G["nxt"]]] - g[fi]
    s = v1 + v2 + v3
    At = G["fa"]
    J = (At / 12.0)[:, None, None] * (np.einsum("ti,tj->tij", v1, v1) + np.einsum("ti,tj->tij", v2, v2) +
                                       np.einsum("ti,tj->tij", v3, v3) + np.einsum("ti,tj->tij", s, s))
    Jf = _reduce(J, Y.off)
    ev = np.linalg.eigvalsh(Jf[idx])
    uz = np.sqrt(np.maximum(ev[:, 2], 0) / np.maximum(ev[:, 1], 1e-300))
    el = G["el"]
    lmin = _reduce(el, Y.off, np.minimum)[idx]
    lmax = _reduce(el, Y.off, np.maximum)[idx]
    A = G["A"][idx]
    out["uzama"] = dagilim(uz)
    ofs = getattr(Y, "ilk_yuz", 0)
    srt = np.argsort(-uz)[:10]
    out["en_uzun_10"] = [{"yuz_indisi": int(idx[i] + ofs), "cad_yuz": int(Y.cad[idx[i]]), "uzama": float(uz[i]),
                          "kenar_sayisi": int(size[idx[i]]), "kisa_kenar_orani": float(lmin[i] / max(lmax[i], 1e-300)),
                          "merkez": [round(float(x), 4) for x in g[idx[i]]]} for i in srt]
    out["kisa_kenar_orani"] = dagilim(lmin / np.maximum(lmax, 1e-300))
    out["kisa_kenar_bolu_kokA"] = dagilim(lmin / np.sqrt(np.maximum(A, 1e-300)))
    # içbükeylik
    P = Y.P
    pi, pp, pn = P[Y.nod], P[Y.nod[G["prv"]]], P[Y.nod[G["nxt"]]]
    cr = np.cross(pi - pp, pn - pi)
    t = np.einsum("ij,ij->i", cr, G["n"][fi])
    reflex = t < -1e-9 * _norm(cr).clip(1e-300) - 1e-12 * 0
    reflex &= _norm(cr) > 1e-12 * (G["A"][fi] + 1e-300)
    nref = np.bincount(fi, reflex, Y.n)[idx].astype(int)
    out["ters_kose_sayisi"] = {"0": int((nref == 0).sum()), "1": int((nref == 1).sum()), "2+": int((nref >= 2).sum())}
    acik = []
    for i in idx[nref > 0][:20000]:
        acik.append(1.0 - G["A"][i] / max(_zarf_alani(Y, i), 1e-300))
    out["icbukey_alan_acigi"] = dagilim(acik)
    # düzlemsellik
    flat = G["A"] / np.maximum(G["Asum"], 1e-300)
    dist = np.abs(np.einsum("ij,ij->i", P[Y.nod] - g[fi], G["n"][fi]))
    wd = _reduce(dist, Y.off, np.maximum) / np.sqrt(np.maximum(G["A"], 1e-300))
    cosang = np.einsum("ij,ij->i", _unit(G["fan"]), G["n"][fi])
    wa = np.degrees(np.arccos(np.clip(_reduce(np.where(G["fa"] > 1e-14 * (G["A"][fi] + 1e-300), cosang, 1.0), Y.off,
                                              np.minimum), -1, 1)))
    out["duzluk"] = dagilim(flat[idx])
    out["carpiklik_uzaklik"] = dagilim(wd[idx])
    out["carpiklik_aci"] = dagilim(wa[idx])
    return out


def _zarf_alani(Y, i):
    G = Y.geo()
    pts = Y.P[Y.nod[Y.off[i]:Y.off[i + 1]]]
    n = G["n"][i]
    u = np.cross(n, [1, 0, 0]) if abs(n[0]) < 0.9 else np.cross(n, [0, 1, 0])
    u /= np.linalg.norm(u)
    w = np.cross(n, u)
    q = np.stack([pts @ u, pts @ w], 1)
    q = q[np.lexsort((q[:, 1], q[:, 0]))]

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lo, up = [], []
    for p in q:
        while len(lo) >= 2 and cross(lo[-2], lo[-1], p) <= 0:
            lo.pop()
        lo.append(p)
    for p in q[::-1]:
        while len(up) >= 2 and cross(up[-2], up[-1], p) <= 0:
            up.pop()
        up.append(p)
    h = np.array(lo[:-1] + up[:-1])
    x, y = h[:, 0], h[:, 1]
    return 0.5 * abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))


def komsu_olculeri(Y: Yuzey, mask):
    G = Y.geo()
    E = Y.kenarlar()
    m = (E["ct"] == 2)
    fa, fb = E["ef"][:, 0], E["ef"][:, 1]
    m &= mask[fa] & mask[np.maximum(fb, 0)]
    fa, fb = fa[m], fb[m]
    s = np.sqrt(np.maximum(G["A"], 1e-300))
    rL = np.maximum(s[fa], s[fb]) / np.minimum(s[fa], s[fb])
    ang = np.degrees(np.arccos(np.clip(np.einsum("ij,ij->i", G["n"][fa], G["n"][fb]), -1, 1)))
    out = {"kenar_ciftleri": int(m.sum()), "uzunluk_orani": dagilim(rL), "alan_orani": dagilim(rL ** 2),
           "normal_acisi": dagilim(ang)}
    if (Y.cad >= 0).any():
        same = Y.cad[fa] == Y.cad[fb]
        out["yuz_ici"] = {"kenar_ciftleri": int(same.sum()), "uzunluk_orani": dagilim(rL[same]),
                          "normal_acisi": dagilim(ang[same])}
        out["yuzler_arasi"] = {"kenar_ciftleri": int((~same).sum()), "uzunluk_orani": dagilim(rL[~same]),
                               "normal_acisi": dagilim(ang[~same])}
    # yüz başına en büyük komşu oranı
    mx = np.zeros(Y.n)
    np.maximum.at(mx, fa, rL)
    np.maximum.at(mx, fb, rL)
    out["yuz_basina_en_buyuk_uzunluk_orani"] = dagilim(mx[mask])
    return out


def gecerlilik(Y: Yuzey, ornek=3000, tohum=1):
    G = Y.geo()
    E = Y.kenarlar()
    h = Y.yerel_boyut()
    out = {"manifold_olmayan_kenar": int((E["ct"] != 2).sum()), "acik_kenar": int((E["ct"] == 1).sum()),
           "ikiden_fazla_yuzlu_kenar": int((E["ct"] > 2).sum()),
           "yon_tutarsiz_kenar": int(((E["ct"] == 2) & ~E["tutarli"]).sum()),
           "bos_yuz": int((G["A"] < 1e-12 * h ** 2).sum())}
    if Y.yon_disa:
        vol = float(np.sum(np.einsum("ij,ij->i", G["g"], G["S"])) / 3.0)
        out["kapali_hacim"] = vol
    # örneklenmiş öz-kesişim
    A, B, C, f = Y.yelpaze_ucgenleri()
    nT = len(A)
    rng = np.random.default_rng(tohum)
    smp = np.sort(rng.choice(nT, size=min(ornek, nT), replace=False))
    hcell = float(np.median(_norm(B - A))) * 2
    grid = UcgenIzgara(A, B, C, hcell)
    # her örnek üçgen için kapladığı hücrelerdeki adaylar (kendi bbox köşeleri + merkez hücreleri)
    nodesets = _yelpaze_dugumleri(Y)
    kes = 0
    cift = 0
    for s0 in range(0, len(smp), 200):
        ss = smp[s0:s0 + 200]
        lo = np.minimum(np.minimum(A[ss], B[ss]), C[ss])
        hi = np.maximum(np.maximum(A[ss], B[ss]), C[ss])
        qs, ts = [], []
        for corner in range(8):
            X = np.where([(corner >> k) & 1 for k in range(3)], hi, lo)
            keys, _ = grid.hucre_anahtari(X)
            q, t = grid.adaylar(keys)
            qs.append(q)
            ts.append(t)
        keys, _ = grid.hucre_anahtari(0.5 * (lo + hi))
        q, t = grid.adaylar(keys)
        qs.append(q)
        ts.append(t)
        q = np.concatenate(qs)
        t = np.concatenate(ts)
        pair = np.unique(np.stack([q, t], 1), axis=0)
        q, t = pair[:, 0], pair[:, 1]
        i = ss[q]
        keep = i != t
        na, nb = nodesets[i], nodesets[t]
        share = (na[:, :, None] == nb[:, None, :]).any((1, 2))
        keep &= ~share
        i, t = i[keep], t[keep]
        cift += len(i)
        if not len(i):
            continue
        hit = np.zeros(len(i), bool)
        for (P0, P1) in ((A, B), (B, C), (C, A)):
            for (u, w) in ((i, t), (t, i)):
                o = P0[u]
                d = P1[u] - P0[u]
                tt = _seg_tri(o, d, A[w], B[w], C[w])
                hit |= (tt > 1e-9) & (tt < 1 - 1e-9)
        kes += int(hit.sum())
    out["oz_kesisim_ornek"] = {"orneklenen_ucgen": int(len(smp)), "toplam_yelpaze_ucgeni": int(nT),
                               "denetlenen_cift": int(cift), "kesisen_cift": kes}
    return out


def _yelpaze_dugumleri(Y):
    G = Y.geo()
    if Y.tur == "ucgen" and (G["size"] == 3).all():
        return Y.nod.reshape(-1, 3)
    c = -1 - G["fi"]  # merkez noktası: yüze özgü negatif kimlik
    return np.stack([c, Y.nod, Y.nod[G["nxt"]]], 1)


def _seg_tri(o, d, a, b, c):
    """eşleştirilmiş (m) segment-üçgen: t (inf = yok)."""
    e1, e2 = b - a, c - a
    pv = np.cross(d, e2)
    det = np.einsum("ij,ij->i", pv, e1)
    ok = np.abs(det) > 1e-14 * _norm(e1) * _norm(e2) * np.maximum(_norm(d), 1e-300)
    inv = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0)
    tv = o - a
    u = np.einsum("ij,ij->i", tv, pv) * inv
    qv = np.cross(tv, e1)
    v = np.einsum("ij,ij->i", d, qv) * inv
    t = np.einsum("ij,ij->i", e2, qv) * inv
    hit = ok & (u >= 0) & (v >= 0) & (u + v <= 1)
    return np.where(hit, t, np.inf)


# ------------------------------------------------------------------------------ aralık (karşı duvar)
def isin_at(Y: Yuzey, O, D, dmaks, haric_yuz=None, parca_isin=32, bbox_ek=0.0):
    """Işınlar (O, D birim) -> ilk isabet: (t, yüz). Yüzeyin yelpaze üçgenleri; aday üçgenler ışın parçasının
    segment sınır kutusuyla süzülür.  haric_yuz: ışın başına hariç tutulan yüz (kaynak yüz)."""
    A, B, C, f = Y.yelpaze_ucgenleri()
    lo_t = np.minimum(np.minimum(A, B), C)
    hi_t = np.maximum(np.maximum(A, B), C)
    tb = np.full(len(O), np.inf)
    fb = np.full(len(O), -1, np.int64)
    # uzamsal sıralama: tutarlı parçalar
    key = np.lexsort((O[:, 2], O[:, 1], O[:, 0]))
    for s in range(0, len(O), parca_isin):
        ii = key[s:s + parca_isin]
        E = O[ii] + dmaks * D[ii]
        lo = np.minimum(O[ii], E).min(0) - bbox_ek
        hi = np.maximum(O[ii], E).max(0) + bbox_ek
        cand = np.where(((hi_t >= lo) & (lo_t <= hi)).all(1))[0]
        if not len(cand):
            continue
        for c0 in range(0, len(cand), 20000):
            cc = cand[c0:c0 + 20000]
            t, _, _ = isin_ucgen(O[ii], D[ii], A[cc], B[cc], C[cc])
            if haric_yuz is not None:
                t[f[cc][None, :] == haric_yuz[ii][:, None]] = np.inf
            t[(t <= 1e-9 * dmaks) | (t > dmaks)] = np.inf
            j = np.argmin(t, 1)
            tm = t[np.arange(len(ii)), j]
            better = tm < tb[ii]
            tb[ii[better]] = tm[better]
            fb[ii[better]] = f[cc][j[better]]
    return tb, fb


def aralik_olc(Y: Yuzey, kaynak, dmaks, h=None, maks_kaynak=4000, kesisim_acisi=45.0):
    """kaynak: yüz indisleri. Y kapalı ve dışa yönlü olmalı."""
    G = Y.geo()
    if h is None:
        h = Y.yerel_boyut()
    if len(kaynak) > maks_kaynak:
        kaynak = kaynak[np.linspace(0, len(kaynak) - 1, maks_kaynak).astype(int)]
    O = G["g"][kaynak]
    nin = -G["n"][kaynak]
    t1, f1 = isin_at(Y, O, nin, dmaks, kaynak)
    t2, f2 = isin_at(Y, O, -nin, dmaks, kaynak)  # katı kalınlığı
    sinif = np.full(len(kaynak), "isabet_yok", dtype=object)
    hit = f1 >= 0
    nh_in = np.zeros_like(O)
    nh_in[hit] = -G["n"][f1[hit]]
    cos_face = np.einsum("ij,ij->i", nin, nh_in)
    enters_fluid_side = np.einsum("ij,ij->i", nin, nh_in) < 0  # ışın hedefin iç normaline karşı ilerliyor
    turler = np.array(Y.yama_turleri + ["?"])
    yp = np.where((Y.yama >= 0) & (Y.yama < len(Y.yama_turleri)), Y.yama, len(Y.yama_turleri))
    acik = np.zeros(len(kaynak), bool)
    acik[hit] = np.isin(turler[yp[f1[hit]]], ["inlet", "outlet", "patch"])
    sinif[hit & ~enters_fluid_side] = "gecersiz"
    sinif[hit & enters_fluid_side & (cos_face <= -math.cos(math.radians(kesisim_acisi)))] = "karsi_duvar"
    sinif[hit & enters_fluid_side & (cos_face > -math.cos(math.radians(kesisim_acisi)))] = "egik_kose"
    sinif[hit & acik] = "acik_sinir"
    # katı tarafı: ışın katının içinde; hedefin dış normaline karşı ilerlemeli (hedefe katı tarafından girer)
    solid_ok = np.zeros(len(kaynak), bool)
    h2 = f2 >= 0
    solid_ok[h2] = np.einsum("ij,ij->i", -nin[h2], G["n"][f2[h2]]) < 0
    kd = np.where(solid_ok, t2, np.inf)
    kar = sinif == "karsi_duvar"
    D = np.where(kar, t1, np.nan)
    out = {"kaynak_yuz": int(len(kaynak)), "d_maks": float(dmaks),
           "sinif": {k: int((sinif == k).sum()) for k in ("karsi_duvar", "egik_kose", "acik_sinir", "isabet_yok", "gecersiz")},
           "D": dagilim(D[kar]), "D_bolu_h": dagilim((D / h[kaynak])[kar]),
           "D_bolu_h_karsi_yuz_h": dagilim((D / h[np.maximum(f1, 0)])[kar]),
           "kati_kalinligi": dagilim(kd[np.isfinite(kd)]),
           "kati_kalinligi_kucuk_D_den": int((np.isfinite(kd) & kar & (kd < D)).sum())}
    detay = dict(kaynak=kaynak, D=D, sinif=sinif, hedef=f1, kati=kd, O=O, nin=nin)
    return out, detay


def hucre_yuruyusu(Y: Yuzey, kaynak, nin, D, maks_adim=400):
    """Yazılmış poly ağda: duvar yüzünün sahip hücresinden iç normal yönünde, sınıra çıkana kadar geçilen hücre
    sayısı.  Dönüş: (hücre sayısı, çıkış uzaklığı, çıkış yüzü global indisi); başarısız: -1."""
    m = Y.mesh
    k = Y.mesh_carpan
    P = m.points * k
    offs, cf = m.cell_faces
    fo, fn = m.face_offsets, m.face_nodes
    ni = m.n_internal
    G = Y.geo()
    res_n = np.full(len(kaynak), -1, np.int64)
    res_t = np.full(len(kaynak), np.nan)
    res_f = np.full(len(kaynak), -1, np.int64)
    for r, (f, d) in enumerate(zip(kaynak, nin)):
        if not np.isfinite(D[r]):
            continue
        gf = Y.ilk_yuz + f
        o = G["g"][f]
        cell = int(m.owner[gf])
        tcur = 0.0
        prev = gf
        n = 0
        for _ in range(maks_adim):
            n += 1
            faces = cf[offs[cell]:offs[cell + 1]]
            faces = faces[faces != prev]
            best_t, best_f = np.inf, -1
            As, Bs, Cs, Fs = [], [], [], []
            for ff in faces:
                vv = fn[fo[ff]:fo[ff + 1]]
                pts = P[vv]
                c = pts.mean(0)
                As.append(np.repeat(c[None], len(vv), 0))
                Bs.append(pts)
                Cs.append(np.roll(pts, -1, 0))
                Fs.append(np.full(len(vv), ff))
            A_, B_, C_, F_ = map(np.concatenate, (As, Bs, Cs, Fs))
            t, _, _ = isin_ucgen(o[None], d[None], A_, B_, C_, eps=1e-14)
            t = t[0]
            t[t <= tcur + 1e-9 * (1 + abs(tcur))] = np.inf
            j = int(np.argmin(t))
            if not np.isfinite(t[j]):
                n = -1
                break
            best_t, best_f = t[j], int(F_[j])
            tcur = best_t
            if best_f >= ni:
                res_t[r] = best_t
                res_f[r] = best_f
                break
            cell = int(m.neighbour[best_f]) if int(m.owner[best_f]) == cell else int(m.owner[best_f])
            prev = best_f
        else:
            n = -1
        res_n[r] = n
    return res_n, res_t, res_f


# ------------------------------------------------------------------------------ CAD ile ilgili ölçüler
def cad_yuz_ata(Y: Yuzey, Ys: Yuzey):
    """Y'nin her yüzüne (i) yüzeyindeki en yakın üçgenin CAD yüzü (alan merkezine göre)."""
    A = Ys.P[Ys.nod[0::3]]
    B = Ys.P[Ys.nod[1::3]]
    C = Ys.P[Ys.nod[2::3]]
    grid = UcgenIzgara(A, B, C, float(np.median(_norm(B - A))) * 2)
    t, d, _ = grid.en_yakin(Y.geo()["g"])
    Y.cad = Ys.cad[t]
    if (Y.yama < 0).any():
        Y.yama = np.where(Y.yama < 0, Ys.yama[t], Y.yama)
    return d


def cad_sapmasi(Y: Yuzey, mask, cad: Cad):
    G = Y.geo()
    idx = np.where(mask & (Y.cad >= 0))[0]
    if not len(idx):
        return {}, None
    h = Y.yerel_boyut()
    # merkezler
    dc = cad.uzaklik(G["g"][idx], Y.cad[idx])
    # köşeler: kendi yüzü ve komşuları içinde en küçük; ayrıca kendi yüzüne uzaklık
    vi = np.concatenate([np.arange(Y.off[i], Y.off[i + 1]) for i in idx])
    vf = G["fi"][vi]
    X = Y.P[Y.nod[vi]]
    own = cad.uzaklik(X, Y.cad[vf])
    best = own.copy()
    for t in np.unique(Y.cad[vf]):
        m = np.where(Y.cad[vf] == t)[0]
        for nb in cad.komsu.get(int(t), ()):
            d = cad.uzaklik(X[m], np.full(len(m), nb))
            best[m] = np.minimum(best[m], d)
    hv = h[vf]
    pos = np.searchsorted(idx, vf)
    vmax_own = np.zeros(len(idx))
    np.maximum.at(vmax_own, pos, own / hv)
    cross_v = (own / hv > 0.05) & (best < 0.5 * own)
    gecen = np.bincount(pos, cross_v, len(idx)) > 0
    out = {"kose_uzaklik": dagilim(best), "kose_uzaklik_bolu_h": dagilim(best / hv),
           "kose_kendi_yuzune_uzaklik_bolu_h": dagilim(own / hv),
           "merkez_uzaklik": dagilim(dc), "merkez_uzaklik_bolu_h": dagilim(dc / h[idx]),
           "egri_gecen_cokgen": int(gecen.sum())}
    detay = dict(idx=idx, gecen=gecen, vmax_own=vmax_own, dc=dc)
    return out, detay


def daire_olcumu(Y: Yuzey, cad: Cad, aci, h_min, yuzler=None):
    """silindirik CAD yüzlerinin uç yayları boyunca eleman açısı."""
    g = cad.gmsh
    N = max(4, int(round(360.0 / aci)))
    res = []
    E = Y.kenarlar()
    for t in (yuzler or [f for f in cad.yuzler if cad.tip[f] == "Cylinder"]):
        mface = Y.cad == t
        if not mface.any():
            continue
        # geometri: örnek noktalardan eksen (en küçük eğrilik yönü) + yarıçap
        bnd = g.model.getParametrizationBounds(2, t)
        uu = np.linspace(bnd[0][0], bnd[1][0], 7)
        vv = np.linspace(bnd[0][1], bnd[1][1], 7)
        UV = np.array([[a, b] for a in uu for b in vv]).ravel().tolist()
        X = np.array(g.model.getValue(2, t, UV)).reshape(-1, 3)
        k1, k2, d1, d2 = g.model.getPrincipalCurvatures(t, UV)
        k1, k2 = np.abs(np.array(k1)), np.abs(np.array(k2))
        d1, d2 = np.array(d1).reshape(-1, 3), np.array(d2).reshape(-1, 3)
        kmax = np.maximum(k1, k2)
        R = float(1.0 / np.median(kmax))
        ax = np.where((k1 < k2)[:, None], d1, d2)
        ax = ax[0] / np.linalg.norm(ax[0])
        # merkez: kasa daire uydurma (eksene dik düzlemde)
        u = np.cross(ax, [1, 0, 0]) if abs(ax[0]) < 0.9 else np.cross(ax, [0, 1, 0])
        u /= np.linalg.norm(u)
        w = np.cross(ax, u)
        x2, y2 = X @ u, X @ w
        Am = np.stack([x2, y2, np.ones_like(x2)], 1)
        sol = np.linalg.lstsq(Am, x2 ** 2 + y2 ** 2, rcond=None)[0]
        cx, cy = sol[0] / 2, sol[1] / 2
        Rf = float(np.sqrt(sol[2] + cx * cx + cy * cy))
        # yüz düğümleri
        vi = np.concatenate([np.arange(Y.off[i], Y.off[i + 1]) for i in np.where(mface)[0]])
        nodes = np.unique(Y.nod[vi])
        Pn = Y.P[nodes]
        ta = Pn @ ax
        phi = np.arctan2(Pn @ w - cy, Pn @ u - cx)
        rr = np.hypot(Pn @ u - cx, Pn @ w - cy)
        span_t = ta.max() - ta.min()
        tol = max(1e-6 * (1 + abs(ta).max()), 1e-3 * span_t)
        cphi = math.atan2(np.sin(phi).mean(), np.cos(phi).mean())
        phi = (phi - cphi + np.pi) % (2 * np.pi) - np.pi  # yay ortası 0: sarma yok (kapsam < 360)
        arcs, chords, sags = [], [], []
        kapali = []
        for end in (ta.min(), ta.max()):
            on = np.where((np.abs(ta - end) <= tol) & (np.abs(rr - Rf) <= 1e-3 * Rf + 1e-9))[0]
            if len(on) < 2:
                continue
            o = on[np.argsort(phi[on])]
            ph = phi[o]
            gaps = np.diff(ph)
            # tam daire: eksik yay (sarma bosluğu) tipik bir aralıktan büyük değilse kapalı say ve sarma segmentini ekle
            kalan = 2 * np.pi - (ph[-1] - ph[0])
            is_closed = kalan < 1.5 * gaps.max()
            kapali.append(bool(is_closed))
            if is_closed:
                gaps = np.r_[gaps, kalan]
                o2 = np.r_[o, o[0]]
            else:
                o2 = o
            arcs.append(np.degrees(gaps))
            a, b = Pn[o2[:-1]], Pn[o2[1:]]
            chords.append(_norm(b - a))
            mid = 0.5 * (a + b)
            sags.append(Rf - np.hypot(mid @ u - cx, mid @ w - cy))
        if not arcs:
            continue
        th = np.concatenate(arcs)
        ok = th > 1e-9
        th = th[ok]
        chm = np.concatenate(chords)[ok]
        sgm = np.concatenate(sags)[ok]
        thm = float(th.mean())
        span = float(np.degrees(np.ptp(phi))) if not all(kapali) else 360.0
        chord = 2 * Rf * np.sin(np.radians(th) / 2)
        sag = Rf * (1 - np.cos(np.radians(th) / 2))
        res.append({"yuz": int(t), "R": Rf, "R_egrilik": R, "acisal_kapsam_derece": span,
                    "kapali_daire": bool(all(kapali)),
                    "yay_segmenti": int(len(th)), "theta_ortalama": thm, "theta_maks": float(th.max()),
                    "theta_min": float(th.min()), "eleman_per_daire": 360.0 / thm, "istenen_N": N,
                    "istenen_theta": 360.0 / N,
                    "h_min_theta_siniri": float(np.degrees(2 * np.arcsin(min(1.0, h_min / (2 * Rf))))) if h_min > 0 else 0.0,
                    "kiris_model_ortalama": float(chord.mean()), "sehim_model_ortalama": float(sag.mean()),
                    "kiris_olculen_ortalama": float(chm.mean()), "kiris_olculen_maks": float(chm.max()),
                    "sehim_olculen_ortalama": float(sgm.mean()), "sehim_olculen_maks": float(sgm.max()),
                    "sehim_bolu_R_maks": float(sag.max() / Rf),
                    "dugum_yaricap_sapmasi_maks": float(np.abs(rr - Rf).max())})
    return res


def cad_egri_siniflari(cad: Cad, Ys: Yuzey, feature_angle, ornek=12):
    """CAD eğrilerini dihedral açıya göre sınıflar; normal işareti (i) yönlü ağından alınır."""
    g = cad.gmsh
    A = Ys.P[Ys.nod[0::3]]
    B = Ys.P[Ys.nod[1::3]]
    C = Ys.P[Ys.nod[2::3]]
    nT = _unit(np.cross(B - A, C - A))
    out = {}
    for c, fl in cad.egri_yuz.items():
        if len(fl) != 2:
            continue
        b0, b1 = g.model.getParametrizationBounds(1, c)
        ts = np.linspace(b0[0], b1[0], ornek + 2)[1:-1]
        X = np.array(g.model.getValue(1, c, ts.tolist())).reshape(-1, 3)
        ns = []
        for f in fl:
            uv = g.model.getParametrization(2, f, X.ravel().tolist())
            n = np.array(g.model.getNormal(f, uv)).reshape(-1, 3)
            # işaret: bu yüzün örneğe en yakın üçgeninin (yönlü) normali
            sel = np.where(Ys.cad == f)[0]
            if len(sel):
                cent = (A[sel] + B[sel] + C[sel]) / 3
                j = sel[np.argmin(np.linalg.norm(cent[None, :, :] - X[:, None, :], axis=2), 1)]
                sgn = np.sign(np.einsum("ij,ij->i", n, nT[j]))
                sgn[sgn == 0] = 1
                n = n * sgn[:, None]
            ns.append(n)
        phi = np.degrees(np.arccos(np.clip(np.einsum("ij,ij->i", ns[0], ns[1]), -1, 1)))
        pm = float(phi.max())
        sinif = "puruzsuz" if pm < 10 else ("orta" if pm < feature_angle else "keskin")
        out[c] = {"yuzler": fl, "phi_maks": pm, "sinif": sinif, "X": X}
    return out


def ozellik_kenar_olcumu(Y: Yuzey, mask, egriler, feature_angle, cad: Cad, h):
    """çokgen ağda backend kuralıyla özellik kenarları; CAD eğrilerinin korunması; pürüzsüz dikişlerde kırışma."""
    G = Y.geo()
    E = Y.kenarlar()
    two = E["ct"] == 2
    fa, fb = E["ef"][:, 0], np.maximum(E["ef"][:, 1], 0)
    ang = np.degrees(np.arccos(np.clip(np.einsum("ij,ij->i", G["n"][fa], G["n"][fb]), -1, 1)))
    feat = two & ((Y.yama[fa] != Y.yama[fb]) | (ang > feature_angle))
    inreg = mask[fa] | mask[fb]
    Pa, Pb = Y.P[E["a"]], Y.P[E["b"]]
    L = _norm(Pb - Pa)
    out = {"ozellik_kenari": int((feat & inreg).sum())}
    # süreklilik: özellik kenarı grafiğinde derece 1 düğümler (CAD köşesine yakın olmayan)
    deg = np.bincount(E["a"][feat], None, len(Y.P)) + np.bincount(E["b"][feat], None, len(Y.P))
    ends = np.where(deg == 1)[0]
    inreg_n = np.zeros(len(Y.P), bool)
    inreg_n[Y.nod[np.repeat(mask, G["size"])]] = True
    ends = ends[inreg_n[ends]]
    if len(cad.kose) and len(ends):
        _, dk = en_yakin_nokta(cad.kose, Y.P[ends])
        hn = np.full(len(Y.P), np.inf)
        np.minimum.at(hn, Y.nod, h[G["fi"]])
        kopuk = int((dk > hn[ends]).sum())
    else:
        kopuk = int(len(ends))
    out["ozellik_zinciri_uc_dugumu"] = int(len(ends))
    out["ozellik_zinciri_kopuklugu"] = kopuk
    # CAD eğrileri
    sinif_ozet = {}
    kotu = []
    kirisma = []
    feat_idx = np.where(feat)[0]
    for c, e in egriler.items():
        X = e["X"]
        if not mask_yakin(Y, mask, X):
            continue
        lo, hi = X.min(0), X.max(0)
        hm = float(np.median(L)) * 4
        near = np.where(((np.minimum(Pa, Pb) <= hi + hm) & (np.maximum(Pa, Pb) >= lo - hm)).all(1))[0]
        if not len(near):
            continue
        d_all, j_all = _nokta_segment(X, Pa[near], Pb[near])
        cov_any = d_all <= 0.1 * L[near][j_all]
        nf = near[feat[near]]
        if len(nf):
            d_f, j_f = _nokta_segment(X, Pa[nf], Pb[nf])
            cov_f = d_f <= 0.1 * L[nf][j_f]
        else:
            cov_f = np.zeros(len(X), bool)
        s = sinif_ozet.setdefault(e["sinif"], {"egri": 0, "ornek": 0, "ozellik_kenari_ile_korunan": 0, "kenar_izi": 0})
        s["egri"] += 1
        s["ornek"] += len(X)
        s["ozellik_kenari_ile_korunan"] += int(cov_f.sum())
        s["kenar_izi"] += int(cov_any.sum())
        if e["sinif"] == "keskin" and cov_f.mean() < 1:
            kotu.append({"egri": int(c), "yuzler": e["yuzler"], "phi_maks": e["phi_maks"],
                         "korunan_oran": float(cov_f.mean()), "kenar_izi_orani": float(cov_any.mean())})
        if e["sinif"] == "puruzsuz":
            jj = near[j_all][cov_any]
            if len(jj):
                kirisma.append(ang[jj])
    for s in sinif_ozet.values():
        s["korunan_oran"] = s["ozellik_kenari_ile_korunan"] / max(s["ornek"], 1)
        s["kenar_izi_orani"] = s["kenar_izi"] / max(s["ornek"], 1)
    out["cad_egri_siniflari"] = sinif_ozet
    out["eksik_korunan_keskin_egriler"] = sorted(kotu, key=lambda r: r["korunan_oran"])[:15]
    out["puruzsuz_dikiste_cokgen_normal_acisi"] = dagilim(np.concatenate(kirisma)) if kirisma else {"adet": 0}
    # köşe yakınındaki çokgenler
    if len(cad.kose):
        idx = np.where(mask)[0]
        _, dk = en_yakin_nokta(cad.kose, G["g"][idx])
        near = idx[dk <= 1.5 * h[idx]]
        if len(near):
            co = cokgen_olculeri(Y, np.isin(np.arange(Y.n), near))
            el = G["el"]
            lmin = _reduce(el, Y.off, np.minimum)
            lmax = _reduce(el, Y.off, np.maximum)
            r = lmin[near] / lmax[near]
            worst = near[np.argsort(r)[:10]]
            out["kose_yakini"] = {"cokgen": int(len(near)), "uzama": co.get("uzama"),
                                  "kisa_kenar_orani": co.get("kisa_kenar_orani"),
                                  "en_kotu_10": [{"yuz_indisi": int(i), "cad_yuz": int(Y.cad[i]),
                                                  "kisa_kenar_orani": float(lmin[i] / lmax[i]),
                                                  "merkez": [round(float(x), 4) for x in G["g"][i]]} for i in worst]}
    return out


def ozellik_kapak_duvar(Yk, mask, feature_angle):
    """buildDual kuralı (yama farkı veya komşu üçgen normal açısı > featureAngle) hem kapak üçgenlerinde hem de aynı
    üçgenlerin duvar seviyesi konumunda uygulanır; kenarlar düğüm eşlemesiyle eşlenir.  Sayılar bölgedeki kenarlar içindir."""
    Ys = Yk.ref_ys
    out = {}
    def feat_kenarlar(Y):
        G = Y.geo()
        E = Y.kenarlar()
        two = E["ct"] == 2
        fa, fb = E["ef"][:, 0], np.maximum(E["ef"][:, 1], 0)
        ang = np.degrees(np.arccos(np.clip(np.einsum("ij,ij->i", G["n"][fa], G["n"][fb]), -1, 1)))
        return E, two, fa, fb, ang, two & ((Y.yama[fa] != Y.yama[fb]) | (ang > feature_angle))
    Ek, twok, fak, fbk, angk, featk = feat_kenarlar(Yk)
    Ew, twow, faw, fbw, angw, featw = feat_kenarlar(Ys)
    NP = len(Ys.P)
    kw = Ew["a"] * NP + Ew["b"]
    a, b = Yk.ys_dugum[Ek["a"]], Yk.ys_dugum[Ek["b"]]
    kk = np.minimum(a, b) * NP + np.maximum(a, b)
    order = np.argsort(kw)
    pos = np.clip(np.searchsorted(kw[order], kk), 0, len(kw) - 1)
    ok = kw[order][pos] == kk
    jw = order[pos]
    sel = twok & ok & (mask[fak] | mask[fbk])
    fc, fw = featk[sel], featw[jw[sel]]
    ac, aw = angk[sel], angw[jw[sel]]
    out = {"kenar": int(sel.sum()), "ikisinde_de_ozellik": int((fc & fw).sum()), "yalniz_duvarda": int((~fc & fw).sum()),
           "yalniz_kapakta": int((fc & ~fw).sum()), "ikisinde_de_degil": int((~fc & ~fw).sum()),
           "normal_acisi_kapak_eksi_duvar": dagilim(ac - aw)}
    # özellik kenarı sayısı: yama farkı ile açı ayrı
    pf = Yk.yama[fak] != Yk.yama[fbk]
    out["yama_farki_kenari"] = int((pf[sel]).sum())
    out["yalniz_aci_ile_ozellik_kapak"] = int(((ac > feature_angle) & ~pf[sel]).sum())
    out["yalniz_aci_ile_ozellik_duvar"] = int(((aw > feature_angle) & ~pf[sel]).sum())
    return out


def mask_yakin(Y, mask, X):
    G = Y.geo()
    g = G["g"][mask]
    if not len(g):
        return False
    lo, hi = g.min(0), g.max(0)
    return bool(((X >= lo - 1e-6) & (X <= hi + 1e-6)).all(1).any())


def _nokta_segment(X, A, B, parca=2000):
    d = np.full(len(X), np.inf)
    j = np.zeros(len(X), np.int64)
    AB = B - A
    ll = np.maximum(np.einsum("ij,ij->i", AB, AB), 1e-300)
    for s in range(0, len(A), parca):
        a, ab, l2 = A[s:s + parca], AB[s:s + parca], ll[s:s + parca]
        t = np.clip(np.einsum("xtk,tk->xt", X[:, None, :] - a[None], ab) / l2[None], 0, 1)
        q = a[None] + t[..., None] * ab[None]
        dd = np.linalg.norm(q - X[:, None, :], axis=2)
        k = dd.argmin(1)
        v = dd[np.arange(len(X)), k]
        b = v < d
        d[b] = v[b]
        j[b] = s + k[b]
    return d, j


# ------------------------------------------------------------------------------ BL kaydı
def bl_kayit_olcumu(kayit, bolge: Bolge):
    s = kayit["sutunlar"]
    X0 = np.array([x[0] for x in s["xyz"]], float)
    m = bolge.geometrik(X0)
    if bolge.yama:
        names = np.array(kayit["yamalar"])
        m &= np.isin(names[np.array(s["yama"])], bolge.yama)
    idx = np.where(m)[0]
    if not len(idx):
        return {"sutun": 0}
    n = np.array(s["n"])[idx]
    N = kayit["istek"]["n"]
    r = kayit["istek"]["r"]
    h1 = np.array(s["h_istenen"], float)[idx]
    Treq = h1 * (r ** N - 1) / (r - 1) if r != 1 else h1 * N
    yol = kayit["ek"]["yol"]
    Tach = np.array([yol[i]["yol_toplami"] if yol[i] else 0.0 for i in idx], float)
    durum = np.array(s["durum"], dtype=object)[idx]
    neden = np.array([str(x) for x in s["neden"]], dtype=object)[idx]
    ar = kayit["ek"]["aralik"]
    Dbl = np.array([ar[i]["D"] for i in idx], float)
    out = {"sutun": int(len(idx)), "katman": {str(k): int((n == k).sum()) for k in range(0, N + 1)},
           "durum": {k: int((durum == k).sum()) for k in sorted(set(durum))},
           "neden": {k: int((neden == k).sum()) for k in sorted(set(neden))},
           "toplam_gerceklesen_bolu_istenen": dagilim(Tach / np.maximum(Treq, 1e-300)),
           "bl_karsi_yuz_D": dagilim(Dbl[Dbl > 0]), "bl_karsi_yuz_secilen": int((Dbl > 0).sum())}
    return out


# ============================================================================================ ana ölçüm
def olc_yuzey(Y: Yuzey, bolgeler, cad=None, cfg=None, dmaks=40.0, aralik=True, yuruyus=False, kayit=None,
              hedef=None, maks_kaynak=3000):
    G = Y.geo()
    h = Y.yerel_boyut()
    wall = np.isin(np.array(Y.yama_turleri + ["?"])[np.where((Y.yama >= 0) & (Y.yama < len(Y.yama_turleri)), Y.yama,
                                                               len(Y.yama_turleri))], ["wall"])
    sonuc = {"yuzey": Y.ad, "tur": Y.tur, "yuz": int(Y.n), "duvar_yuzu": int(wall.sum()), "nokta": int(len(Y.P)),
             "gecerlilik": gecerlilik(Y), "bolgeler": {}}
    fa = cfg["featureAngle"] if cfg else 40.0
    egriler = None
    if cad is not None and getattr(Y, "ref_ucgen", None) is not None:
        R = Y.ref_ucgen
        if getattr(R, "_egriler", None) is None:
            R._egriler = cad_egri_siniflari(cad, R, fa)
        egriler = R._egriler
    kapak = getattr(Y, "ys_tri", None) is not None
    for B in bolgeler:
        if kapak:  # kapak: bölge DUVAR seviyesi (i) merkezlerine göre seçilir (kapak BL yüksekliği kadar kaldırılmıştır)
            Gs = Y.ref_ys.geo()["g"]
            Xw = np.where((Y.ys_tri >= 0)[:, None], Gs[np.maximum(Y.ys_tri, 0)], G["g"])
            mask, uyari = B.maske(Y, Xw)
            uyari = list(uyari) + ["kapak: bölge (i) duvar merkezlerine göre seçildi"]
        else:
            mask, uyari = B.maske(Y)
        mask &= wall
        r = {"tanim": B.json(), "uyari": uyari, "yuz": int(mask.sum())}
        if not mask.any():
            sonuc["bolgeler"][B.ad] = r
            continue
        E = Y.kenarlar()
        em = mask[E["ef"][:, 0]] | mask[np.maximum(E["ef"][:, 1], 0)]
        L = _norm(Y.P[E["b"][em]] - Y.P[E["a"][em]])
        r["kenar"] = int(em.sum())
        r["kenar_uzunlugu"] = dagilim(L)
        r["alan"] = dagilim(G["A"][mask])
        r["yerel_boyut_h"] = dagilim(h[mask])
        r["toplam_alan"] = float(G["A"][mask].sum())
        if Y.tur == "ucgen":
            r["ucgen"] = ucgen_olculeri(Y, mask)
        r["cokgen"] = cokgen_olculeri(Y, mask)
        r["komsu"] = komsu_olculeri(Y, mask)
        if hedef is not None and Y.tur == "ucgen":
            r["hedef_uyumu"] = hedef_uyumu(Y, mask, hedef)
        if cad is not None and (Y.cad >= 0).any() and kapak:
            r["cad_notu"] = ("kapak BL yüksekliği kadar kaldırılmış yüzeydir: CAD sapması / CAD eğri korunumu / daire "
                             "ölçümü anlamsız, hesaplanmadı. Özellik kenarı kararı için ozellik_kapak_duvar'a bakın.")
            r["ozellik_kapak_duvar"] = ozellik_kapak_duvar(Y, mask, fa)
        elif cad is not None and (Y.cad >= 0).any():
            r["cad_sapmasi"], _ = cad_sapmasi(Y, mask, cad)
            if egriler is not None:
                r["ozellik"] = ozellik_kenar_olcumu(Y, mask, egriler, fa, cad, h)
            N = max(4, int(round(360.0 / (cfg["curvatureAngle"] if cfg else 18))))
            kap = np.unique(Y.cad[mask])
            hc = cad.egrilik_boyutu(G["g"][mask], Y.cad[mask], N)
            fin = np.isfinite(hc)
            if fin.any():
                hmin = cfg["minSize"] if cfg else 0
                hmax = cfg["maxSize"] if cfg else np.inf
                hcc = np.clip(hc[fin], hmin, hmax)
                r["egrilik_ihtiyaci"] = {"N": N, "yuz": int(fin.sum()), "h_egr_kirpilmis": dagilim(hcc),
                                         "h_bolu_h_egr": dagilim(h[mask][fin] / hcc),
                                         "h_gt_1_25_h_egr_orani": float((h[mask][fin] > 1.25 * hcc).mean()),
                                         "h_lt_0_8_h_egr_orani": float((h[mask][fin] < 0.8 * hcc).mean()),
                                         "h_min_sinirli_orani": float((hc[fin] < hmin).mean()) if hmin > 0 else 0.0}
            silindir = [int(f) for f in kap if cad.tip.get(int(f)) == "Cylinder"]
            if silindir:
                r["daire"] = daire_olcumu(Y, cad, cfg["curvatureAngle"] if cfg else 18, cfg["minSize"] if cfg else 0,
                                          silindir)
        if aralik and Y.yon_disa:
            kaynak = np.where(mask)[0]
            a, det = aralik_olc(Y, kaynak, dmaks, h, maks_kaynak)
            r["aralik"] = a
            if yuruyus and hasattr(Y, "mesh"):
                kar = det["sinif"] == "karsi_duvar"
                sel = np.where(kar)[0]
                if len(sel) > 600:
                    sel = sel[np.linspace(0, len(sel) - 1, 600).astype(int)]
                nh, th, _ = hucre_yuruyusu(Y, det["kaynak"][sel], det["nin"][sel], det["D"][sel])
                ok = nh > 0
                r["aralik"]["hucre_yuruyusu"] = {
                    "isin": int(len(sel)), "basarili": int(ok.sum()),
                    "hucre_sayisi": dagilim(nh[ok]),
                    "cikis_uzakligi_farki_bolu_D": dagilim(np.abs(th[ok] - det["D"][sel][ok]) / det["D"][sel][ok]),
                    "hucre_sayisi_dagilimi": {str(k): int((nh[ok] == k).sum()) for k in range(1, 16)}}
        if kayit is not None:
            r["bl"] = bl_kayit_olcumu(kayit, B)
        sonuc["bolgeler"][B.ad] = r
    return sonuc


def hedef_uyumu(Y: Yuzey, mask, hedef):
    """hedef: dict(P (n,3) düğüm, h (n,)) -- (i) düğümleriyle aynı konumda ise doğrudan."""
    G = Y.geo()
    E = Y.kenarlar()
    L = _norm(Y.P[E["b"]] - Y.P[E["a"]])
    s = np.bincount(E["a"], L, len(Y.P)) + np.bincount(E["b"], L, len(Y.P))
    c = np.bincount(E["a"], None, len(Y.P)) + np.bincount(E["b"], None, len(Y.P))
    hn = s / np.maximum(c, 1)
    nodes = np.unique(Y.nod[np.repeat(mask, G["size"])])
    idx, d = en_yakin_nokta(hedef["P"], Y.P[nodes])
    ok = d < 1e-6 * (1 + np.abs(Y.P).max())
    ratio = hn[nodes][ok] / hedef["h"][idx[ok]]
    out = {"dugum": int(ok.sum()), "oran_h_gercek_bolu_hedef": dagilim(ratio),
           "oran_gt_1_3": float((ratio > 1.3).mean()) if len(ratio) else None,
           "oran_lt_0_7": float((ratio < 0.7).mean()) if len(ratio) else None}
    if "h_gecis1" in hedef:
        r2 = hn[nodes][ok] / hedef["h_gecis1"][idx[ok]]
        out["oran_h_gercek_bolu_gecis1"] = dagilim(r2)
    return out


# ============================================================================================ 1. geçiş yeniden kurulumu
def gecis1(cfg_path, calisma=None, sinir_ici_denetim=True):
    """Backend'in SURFACE aşamasını (geçiş 1 + yüz başına boyut kuralı) Python Gmsh ile yeniden kurar.
    Desteklenen: faceSizing auto|uniform|graded, faceSize (Distance+Threshold alanı), faceSizeRatio; BOI/bodySize/
    periyodik YOK (uyarı).  Dönüş: dict (JSON'a uygun) + diziler."""
    import gmsh
    cfg_path = os.path.abspath(cfg_path)
    cfg = cfg_oku(cfg_path)
    cwd = os.getcwd()
    if calisma:
        os.chdir(calisma)
    try:
        if not gmsh.isInitialized():
            gmsh.initialize()
        gmsh.option.setNumber("General.Terminal", 0)
        gmsh.model.add("gecis1")
        gmsh.model.occ.importShapes(cfg["geometry"])
        gmsh.model.occ.synchronize()
        faces = [t for _, t in gmsh.model.getEntities(2)]
        bb = gmsh.model.getBoundingBox(-1, -1)
        diag = math.dist(bb[:3], bb[3:])
        bbmax = max(bb[3] - bb[0], bb[4] - bb[1], bb[5] - bb[2])
        hmax = cfg["maxSize"] if cfg["maxSize"] > 0 else bbmax / 40
        hmin = cfg["minSize"] if cfg["minSize"] > 0 else bbmax / 1024
        slope = max(cfg["growthRate"] - 1.0, 0.01)
        N = max(4.0, round(360.0 / cfg["curvatureAngle"]))
        gmsh.option.setNumber("Mesh.MeshSizeMin", hmin)
        gmsh.option.setNumber("Mesh.MeshSizeMax", hmax)
        gmsh.option.setNumber("Mesh.MeshSizeFromCurvature", N)
        gmsh.option.setNumber("Mesh.MeshSizeExtendFromBoundary", 1)
        gmsh.option.setNumber("Mesh.Algorithm", 6)
        gmsh.option.setNumber("Mesh.Optimize", 1)
        gmsh.option.setNumber("Mesh.MaxNumThreads1D", 1)
        gmsh.option.setNumber("Mesh.MaxNumThreads2D", 1)
        patch_of = {}
        for k, p in enumerate(cfg["patches"]):
            for f in p["faces"]:
                patch_of[f] = p["name"]
        fids = []
        uniform = cfg["faceSizing"] == "uniform"
        auto = cfg["faceSizing"] == "auto"
        for name, size in cfg["faceSizes"]:
            if uniform:
                break
            tags = [f for f in faces if patch_of.get(f, cfg["defaultPatch"]) == name]
            d = gmsh.model.mesh.field.add("Distance")
            gmsh.model.mesh.field.setNumbers(d, "SurfacesList", tags)
            gmsh.model.mesh.field.setNumber(d, "Sampling", 60)
            t = gmsh.model.mesh.field.add("Threshold")
            gmsh.model.mesh.field.setNumber(t, "InField", d)
            gmsh.model.mesh.field.setNumber(t, "SizeMin", size)
            gmsh.model.mesh.field.setNumber(t, "SizeMax", hmax)
            gmsh.model.mesh.field.setNumber(t, "DistMin", 0)
            gmsh.model.mesh.field.setNumber(t, "DistMax", max(hmax - size, 1e-12) / slope)
            fids.append(t)
        if fids:
            m = gmsh.model.mesh.field.add("Min")
            gmsh.model.mesh.field.setNumbers(m, "FieldsList", fids)
            gmsh.model.mesh.field.setAsBackgroundMesh(m)
        gmsh.model.mesh.generate(2)
        tags, coord, _ = gmsh.model.mesh.getNodes(-1, -1, False, False)
        P = np.array(coord).reshape(-1, 3)
        idmap = {int(t): i for i, t in enumerate(tags)}
        tri_all, tri_face = [], []
        for f in faces:
            _, en = gmsh.model.mesh.getElementsByType(2, f)
            T = np.array([idmap[int(x)] for x in en]).reshape(-1, 3)
            tri_all.append(T)
            tri_face.append(np.full(len(T), f))
        T = np.concatenate(tri_all)
        TF = np.concatenate(tri_face)
        e = np.sort(np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]]), 1)
        e = np.unique(e, axis=0)
        L = _norm(P[e[:, 0]] - P[e[:, 1]])
        sH = (np.bincount(e[:, 0], L, len(P)) + np.bincount(e[:, 1], L, len(P))) / np.maximum(
            np.bincount(e[:, 0], None, len(P)) + np.bincount(e[:, 1], None, len(P)), 1)
        # düzlemsel yüzler (backend: Plane ya da bütün üçgenleri 1 derece içinde eş düzlemli)
        planar = set()
        for f in faces:
            if not auto:
                break
            if gmsh.model.getType(2, f) == "Plane":
                planar.add(f)
                continue
            Tf = T[TF == f]
            if not len(Tf):
                continue
            S = np.cross(P[Tf[:, 1]] - P[Tf[:, 0]], P[Tf[:, 2]] - P[Tf[:, 0]])
            Nn = S.sum(0)
            if np.linalg.norm(Nn) == 0:
                continue
            u = Nn / np.linalg.norm(Nn)
            ok = (np.einsum("ij,j->i", _unit(S[_norm(S) > 0]), u) >= 0.99985).all()
            ok &= (np.abs((P[Tf.ravel()] - P[Tf[0, 0]]) @ u) <= 1e-6 * diag).all()
            if ok:
                planar.add(f)
        # yüz başına örnekler: iç düğümler (sınır dahil değil; <3 ise sınır dahil)
        faceH, ornek = {}, {}
        for f in faces:
            nt, _, _ = gmsh.model.mesh.getNodes(2, f, False, False)
            if len(nt) < 3:
                nt, _, _ = gmsh.model.mesh.getNodes(2, f, True, False)
            hs = np.sort(np.array([sH[idmap[int(t)]] for t in nt if int(t) in idmap]))
            ornek[f] = hs
            h = hs[int(0.25 * (len(hs) - 1))] if len(hs) else hmax
            faceH[f] = max(hmin, min(hmax, h))
        for name, size in cfg["faceSizes"]:
            for f in faces:
                if patch_of.get(f, cfg["defaultPatch"]) == name:
                    faceH[f] = max(hmin, min(faceH[f], size))
        curveFaces = {}
        for f in faces:
            _, down = gmsh.model.getAdjacencies(2, f)
            for c in down:
                curveFaces.setdefault(abs(int(c)), []).append(f)
        curveP = {}
        for c, fl in curveFaces.items():
            npl = sum(1 for t in fl if t in planar)
            if not npl or npl == len(fl):
                continue
            nt, _, _ = gmsh.model.mesh.getNodes(1, c, True, False)
            hs = np.sort(np.array([sH[idmap[int(t)]] for t in nt if int(t) in idmap]))
            if len(hs):
                curveP[c] = max(hmin, hs[int(0.25 * (len(hs) - 1))])
        faceH_p25 = dict(faceH)
        if uniform or auto:
            changed = True
            while changed:
                changed = False
                for c, fl in curveFaces.items():
                    m = min(faceH[t] for t in fl)
                    for t in fl:
                        if faceH[t] > cfg["faceSizeRatio"] * m * (1 + 1e-9):
                            faceH[t] = cfg["faceSizeRatio"] * m
                            changed = True
        curveH = {}
        for c, fl in curveFaces.items():
            m = curveP.get(c, 1e300)
            for t in fl:
                if t not in planar:
                    m = min(m, faceH[t])
            if m < 1e300:
                curveH[c] = m
        # kaynaklar (auto)
        src = np.full(len(P), 1e300)

        def mark(dim, tag, hv):
            nt, _, _ = gmsh.model.mesh.getNodes(dim, tag, True, False)
            ii = np.array([idmap[int(t)] for t in nt if int(t) in idmap], int)
            if len(ii):
                src[ii] = np.minimum(src[ii], sH[ii] if hv is None else hv)

        if auto:
            for f in faces:
                if f not in planar:
                    mark(2, f, faceH[f])
            for c in curveFaces:
                mark(1, c, curveH.get(c))
        sm = src < 1e300
        kaynak_P = P[sm]
        kaynak_h = np.clip(src[sm], hmin, hmax)
        yuz_tablosu = []
        for f in faces:
            hs = ornek[f]
            yuz_tablosu.append({
                "yuz": int(f), "tip": gmsh.model.getType(2, f), "duzlemsel": f in planar,
                "yama": patch_of.get(f, cfg["defaultPatch"]), "ornek": int(len(hs)),
                "min": float(hs.min()) if len(hs) else None,
                "p10": float(np.percentile(hs, 10)) if len(hs) else None,
                "p25_backend": float(hs[int(0.25 * (len(hs) - 1))]) if len(hs) else None,
                "medyan": float(np.median(hs)) if len(hs) else None,
                "p90": float(np.percentile(hs, 90)) if len(hs) else None,
                "maks": float(hs.max()) if len(hs) else None,
                "faceH_p25_kirpilmis": float(faceH_p25[f]), "faceH_son": float(faceH[f]),
                "oran_faceH_son_bolu_min": float(faceH[f] / hs.min()) if len(hs) else None,
                "oran_maks_bolu_faceH_son": float(hs.max() / faceH[f]) if len(hs) else None})
        sonuc = {"cfg": os.path.abspath(cfg_path), "gmsh": gmsh.__version__, "hmin": hmin, "hmax": hmax,
                 "N_egrilik": N, "egim": slope, "faceSizing": cfg["faceSizing"],
                 "gecis1_ucgen": int(len(T)), "gecis1_dugum": int(len(P)),
                 "egri_yuz_sayisi": int(len(faces) - len(planar)) if auto else None,
                 "duzlemsel_yuz_sayisi": int(len(planar)) if auto else None,
                 "egri_yuz_faceH_aralik": [float(min(faceH[f] for f in faces if f not in planar)),
                                           float(max(faceH[f] for f in faces if f not in planar))] if auto else None,
                 "yuzler": yuz_tablosu, "kaynak_sayisi": int(sm.sum()),
                 "desteklenmeyen": "BOI, bodySize, periyodik eşleme bu yeniden kurulumda yok"}
        diziler = dict(P=P, T=T, TF=TF, sH=sH, faceH=faceH, planar=planar, curveH=curveH, kaynak_P=kaynak_P,
                       kaynak_h=kaynak_h, hmin=hmin, hmax=hmax, slope=slope, auto=auto, uniform=uniform)
        gmsh.model.remove()
        return sonuc, diziler
    finally:
        os.chdir(cwd)


def kademeli(XP, Xh, Q, slope, cap, parca=400):
    """h(q) = min(cap, min_i(h_i + slope |q - p_i|)) ve en küçüğü veren kaynak indisi (tam, kaba kuvvet)."""
    out = np.full(len(Q), cap, float)
    arg = np.full(len(Q), -1, np.int64)
    for s in range(0, len(Q), parca):
        d = np.linalg.norm(Q[s:s + parca, None, :] - XP[None], axis=2)
        v = Xh[None] + slope * d
        j = v.argmin(1)
        m = v[np.arange(len(j)), j]
        b = m < out[s:s + parca]
        out[s:s + parca][b] = m[b]
        arg[s:s + parca][b] = j[b]
    return out, arg


def hedef_alani(Ys: Yuzey, D):
    """(i) düğümlerinde backend kuralının hedef boyutu (yeniden kurulum): eğri yüz iç düğümü: faceH; düzlemsel
    yüz: kademeli; birden çok yüze ait düğüm (CAD eğrisi üzerinde): ait olduğu yüz kurallarının en küçüğü
    (eğri kimliği VTK'da yok: yaklaşık).  Ayrıca 1. geçiş boyutu (en yakın 1. geçiş düğümü)."""
    G = Ys.geo()
    nP = len(Ys.P)
    fi = G["fi"]
    tag = Ys.cad[fi]
    h = np.full(nP, np.inf)
    if D["auto"]:
        gk, arg = kademeli(D["kaynak_P"], D["kaynak_h"], Ys.P, D["slope"], D["hmax"])
    else:
        gk, arg = np.full(nP, D["hmax"]), np.full(nP, -1)
    for t in np.unique(tag):
        m = tag == t
        nodes = Ys.nod[m]
        if (D["auto"] or D["uniform"]) and t not in D["planar"]:
            np.minimum.at(h, nodes, D["faceH"][int(t)])
        else:
            np.minimum.at(h, nodes, gk[nodes])
    h = np.clip(h, D["hmin"], D["hmax"])
    i1, _ = en_yakin_nokta(D["P"], Ys.P)
    return {"P": Ys.P, "h": h, "h_gecis1": D["sH"][i1], "kademeli_arg": arg, "kademeli": gk}


def akiskan_icinde(Y: Yuzey, M, parca=32):
    """Noktalar akışkan hacminin içinde mi?  Y, akışkanı çevreleyen kapalı yüzeydir (dış kabuk + katı adaların kabukları):
    akışkan içindeki bir noktadan bir ışının yüzeyi kesme sayısı TEK, katı içinde (ya da hepsinin dışında) ÇİFTtir.
    Üç ayrı (eksenlerle hizalı olmayan) yönde oylama; üçü aynı fikirdeyse kesin, değilse belirsiz.  Dönüş: 1 akışkan, 0 katı, -1 belirsiz."""
    A, B, C, f = Y.yelpaze_ucgenleri()
    dirs = np.array([[0.5311, 0.3127, 0.7863], [-0.2713, 0.6471, -0.7134], [0.1937, -0.8412, -0.5046]])
    votes = np.zeros(len(M), int)
    key = np.lexsort((M[:, 2], M[:, 1], M[:, 0]))
    lo_t = np.minimum(np.minimum(A, B), C)
    hi_t = np.maximum(np.maximum(A, B), C)
    for dd in dirs:
        dd = dd / np.linalg.norm(dd)
        for s in range(0, len(M), parca):
            ii = key[s:s + parca]
            # ışının sınır kutusu (bütün yüzeyin kutusuna kadar): yalnız adayları süz
            far = float(np.linalg.norm(Y.P.max(0) - Y.P.min(0))) * 2
            E = M[ii] + far * dd
            lo = np.minimum(M[ii], E).min(0)
            hi = np.maximum(M[ii], E).max(0)
            cand = np.where(((hi_t >= lo) & (lo_t <= hi)).all(1))[0]
            t, _, _ = isin_ucgen(M[ii], np.repeat(dd[None], len(ii), 0), A[cand], B[cand], C[cand])
            votes[ii] += (np.isfinite(t) & (t > 0)).sum(1) % 2
    out = np.full(len(M), -1, int)
    out[votes == len(dirs)] = 1
    out[votes == 0] = 0
    return out


def kati_ici_tasima(Ys: Yuzey, D, H, maks_dugum=3000, ornek_nokta=5):
    """Düzlemsel yüz düğümlerinde, kademeli boyutu belirleyen kaynağa giden DOĞRU PARÇASI akışkanın dışına (katıya)
    çıkıyor mu?  Parçanın iç noktalarında (t = 1/6 ... 5/6, ornek_nokta adet) akışkan-içinde testi (akiskan_icinde);
    herhangi biri kesin 'katı' ise parça katıdan geçer.  Yönlü kapalı (i) yüzeyi gerekir."""
    G = Ys.geo()
    fi = G["fi"]
    planar_nodes = np.unique(Ys.nod[np.isin(Ys.cad[fi], list(D["planar"]))])
    arg = H["kademeli_arg"][planar_nodes]
    ok = arg >= 0
    nodes = planar_nodes[ok]
    S = D["kaynak_P"][arg[ok]]
    X = Ys.P[nodes]
    L = _norm(S - X)
    far = L > 1e-9
    nodes, S, X, L = nodes[far], S[far], X[far], L[far]
    if len(nodes) > maks_dugum:
        sel = np.linspace(0, len(nodes) - 1, maks_dugum).astype(int)
        nodes, S, X, L = nodes[sel], S[sel], X[sel], L[sel]
    ts = (np.arange(ornek_nokta) + 1.0) / (ornek_nokta + 1.0)
    pts = (X[:, None, :] * (1 - ts)[None, :, None] + S[:, None, :] * ts[None, :, None]).reshape(-1, 3)
    st = akiskan_icinde(Ys, pts).reshape(len(nodes), ornek_nokta)
    kati = (st == 0).any(1)
    belirsiz = ((st == -1).any(1)) & ~kati
    out = {"duzlemsel_dugum": int(len(planar_nodes)), "denetlenen": int(len(nodes)),
           "kaynagi_kati_icinden": int(kati.sum()), "belirsiz": int(belirsiz.sum()),
           "yontem": f"parçanın {ornek_nokta} iç noktasında üç yönlü ışın-parite testi (akışkan = tek kesişim)"}
    if kati.any():
        tags = Ys.cad[np.array([fi[np.where(Ys.nod == n)[0][0]] for n in nodes[kati]])]
        u, c = np.unique(tags, return_counts=True)
        out["yuz_basina"] = {str(int(a)): int(b) for a, b in zip(u, c)}
        out["bu_dugumlerde_h_kademeli"] = dagilim(H["kademeli"][nodes[kati]])
        out["parca_uzunlugu"] = dagilim(L[kati])
    return out


# ============================================================================================ VTK yazımı / CLI
def vtk_yaz(Y: Yuzey, mask, path, alanlar=None):
    G = Y.geo()
    idx = np.where(mask)[0]
    used = np.unique(np.concatenate([Y.nod[Y.off[i]:Y.off[i + 1]] for i in idx])) if len(idx) else np.zeros(0, int)
    remap = -np.ones(len(Y.P), np.int64)
    remap[used] = np.arange(len(used))
    with open(path, "w") as f:
        f.write("# vtk DataFile Version 3.0\nyuzey_olcum\nASCII\nDATASET POLYDATA\n")
        f.write(f"POINTS {len(used)} double\n")
        np.savetxt(f, Y.P[used], fmt="%.10g")
        tot = int(G["size"][idx].sum() + len(idx))
        f.write(f"POLYGONS {len(idx)} {tot}\n")
        for i in idx:
            v = remap[Y.nod[Y.off[i]:Y.off[i + 1]]]
            f.write(str(len(v)) + " " + " ".join(map(str, v)) + "\n")
        f.write(f"CELL_DATA {len(idx)}\n")
        flds = {"yuz_indisi": idx + getattr(Y, "ilk_yuz", 0), "cad_yuz": Y.cad[idx], "kenar_sayisi": G["size"][idx]}
        lmn = _reduce(G["el"], Y.off, np.minimum)[idx]
        lmx = _reduce(G["el"], Y.off, np.maximum)[idx]
        flds["kisa_kenar_orani"] = lmn / np.maximum(lmx, 1e-300)
        for k, v in (alanlar or {}).items():
            flds[k] = v[idx]
        for k, v in flds.items():
            f.write(f"SCALARS {k} double 1\nLOOKUP_TABLE default\n")
            np.savetxt(f, np.asarray(v, float), fmt="%.6g")


def _jsonable(o):
    if isinstance(o, dict):
        return {str(k): _jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_jsonable(v) for v in o]
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return float(o) if np.isfinite(o) else None
    if isinstance(o, float):
        return o if math.isfinite(o) else None
    if isinstance(o, np.ndarray):
        return _jsonable(o.tolist())
    return o


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="komut", required=True)
    o = sub.add_parser("olc")
    o.add_argument("--cfg", required=True, help="polyMesher cfg (scale, min/maxSize, açılar, yamalar)")
    o.add_argument("--calisma", default=None, help="cfg'nin çalıştırıldığı dizin (geometry göreli yolu için)")
    o.add_argument("--ucgen", help="(i) surfaceOnly VTK")
    o.add_argument("--kapak", help="(ii) stage_core_tets.vtk")
    o.add_argument("--kayit", help="bl_kayit.json")
    o.add_argument("--poly", help="(iii) OpenFOAM vaka dizini ya da .msh.h5")
    o.add_argument("--poly-birim", type=float, default=None, help="(iii) noktaları CAD birimine çeviren çarpan")
    o.add_argument("--bolge", action="append", default=[])
    o.add_argument("--bolge-dosyasi", help="JSON: {'bolgeler': ['ad:tip:...', ...]}")
    o.add_argument("--cadsiz", action="store_true", help="gmsh CAD sorgularını atla")
    o.add_argument("--gecis1", action="store_true", help="1. geçiş yeniden kurulumu + hedef uyumu (i)")
    o.add_argument("--d-maks", type=float, default=40.0)
    o.add_argument("--maks-kaynak", type=int, default=3000)
    o.add_argument("--etiket", default="")
    o.add_argument("--json", required=True)
    o.add_argument("--vtk-dizini", help="her bölge ve yüzey için çokgen VTK")
    g1 = sub.add_parser("gecis1")
    g1.add_argument("--cfg", required=True)
    g1.add_argument("--calisma", default=None)
    g1.add_argument("--json", required=True)
    a = ap.parse_args(argv)
    if a.komut == "gecis1":
        s, _ = gecis1(a.cfg, a.calisma)
        json.dump(_jsonable(s), open(a.json, "w"), indent=1, ensure_ascii=False)
        return 0
    cfg = cfg_oku(a.cfg)
    calisma = a.calisma or os.path.dirname(os.path.abspath(a.cfg))
    step = os.path.join(calisma, cfg["geometry"]) if cfg["geometry"] else None
    bol = list(a.bolge)
    if a.bolge_dosyasi:
        bol += json.load(open(a.bolge_dosyasi))["bolgeler"]
    if not bol:
        bol = ["tum:tum"]
    bolgeler = [Bolge(b) for b in bol]
    kayit = json.load(open(a.kayit)) if a.kayit else None
    cad = None if a.cadsiz or not step else Cad(step)
    out = {"etiket": a.etiket, "arac_sha256": sha256_dosya(os.path.abspath(__file__)), "tanimlar": TANIMLAR, "cfg": {"yol": os.path.abspath(a.cfg), "satirlar": cfg["satirlar"]},
           "geometri": {"yol": step, "sha256": sha256_dosya(step) if step and os.path.exists(step) else None},
           "bolgeler": [b.json() for b in bolgeler], "yuzeyler": {}}
    Ys = None
    hedef = None
    if a.ucgen:
        Ys = ucgen_yuzey_oku(a.ucgen, cfg)
        Ys.ref_ucgen = Ys
        out["girdi_ucgen"] = {"yol": os.path.abspath(a.ucgen), "sha256": sha256_dosya(a.ucgen)}
        if a.gecis1:
            s1, D = gecis1(a.cfg, calisma)
            if cad is not None:  # gecis1 kendi modelini kaldırdı; CAD modelini yeniden etkin yap
                cad.gmsh.model.setCurrent("yuzey_olcum_cad")
            hedef = hedef_alani(Ys, D)
            out["gecis1"] = s1
            out["gecis1"]["kati_icinden_boyut_tasima"] = kati_ici_tasima(Ys, D, hedef)
        out["yuzeyler"]["i_ucgen"] = olc_yuzey(Ys, bolgeler, cad, cfg, a.d_maks, kayit=None, hedef=hedef,
                                               maks_kaynak=a.maks_kaynak)
        if a.vtk_dizini:
            os.makedirs(a.vtk_dizini, exist_ok=True)
            for B in bolgeler:
                m, _ = B.maske(Ys)
                vtk_yaz(Ys, m, os.path.join(a.vtk_dizini, f"i_{B.ad}.vtk"))
    if a.kapak:
        if Ys is None:
            raise SystemExit("--kapak için --ucgen gerekli (CAD yüz kimliği)")
        Yk = kapak_yuzeyi_oku(a.kapak, Ys, kayit)
        Yk.ref_ucgen = Ys
        out["girdi_kapak"] = {"yol": os.path.abspath(a.kapak), "eslesme": Yk.eslesme}
        out["yuzeyler"]["ii_kapak"] = olc_yuzey(Yk, bolgeler, cad, cfg, a.d_maks, kayit=kayit, maks_kaynak=a.maks_kaynak)
        if a.vtk_dizini:
            for B in bolgeler:
                m, _ = B.maske(Yk)
                vtk_yaz(Yk, m, os.path.join(a.vtk_dizini, f"ii_{B.ad}.vtk"))
    if a.poly:
        Yp, kim = poly_duvar_oku(a.poly, cfg["scale"], a.poly_birim)
        out["girdi_poly"] = kim
        if Ys is not None:
            d = cad_yuz_ata(Yp, Ys)
            Yp.ref_ucgen = Ys
            out["girdi_poly"]["cad_atama_uzakligi"] = dagilim(d)
        out["yuzeyler"]["iii_poly"] = olc_yuzey(Yp, bolgeler, cad, cfg, a.d_maks, yuruyus=True, kayit=kayit,
                                                maks_kaynak=a.maks_kaynak)
        if a.vtk_dizini:
            os.makedirs(a.vtk_dizini, exist_ok=True)
            for B in bolgeler:
                m, _ = B.maske(Yp)
                wall = np.isin(np.array(Yp.yama_turleri)[Yp.yama], ["wall"])
                vtk_yaz(Yp, m & wall, os.path.join(a.vtk_dizini, f"iii_{B.ad}.vtk"))
    json.dump(_jsonable(out), open(a.json, "w"), indent=1, ensure_ascii=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
