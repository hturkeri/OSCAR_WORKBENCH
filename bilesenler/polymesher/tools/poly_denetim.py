#!/usr/bin/env python3
"""Bağımsız polyMesh denetçisi (yalnız numpy): yazılmış bir OpenFOAM polyMesh vakasını points / faces / owner /
neighbour / boundary dosyalarından okur ve her ölçüyü AYRI raporlar (tek bir puanda birleştirmez).

Kullanım:
    python3 tools/poly_denetim.py <vaka> [--json out.json] [--md out.md] [--esik ad=değer ...]
                                         [--zorunlu ad=değer ...] [--cad-hacim V] [--kayit polyMesher_kayit.json]
                                         [--bl-derinlik D] [--en-kotu N]

Çıkış kodu: 0 = bütün sert denetimler geçti (ve varsa --zorunlu eşikler sağlandı), 1 = en az biri başarısız,
2 = mesh okunamadı.

Sert denetimler (topoloji, kapalılık, pozitif hacim; ayrıca tekrarlı düğüm, sıfır alan, yinelenen yüz ve periyodik
eşleşme): docs/poly_denetim.md.  Yumuşak ölçüler (düzlemsellik a/b/c/d, kenar ve alan oranları, ortogonal kalite,
ortogonal olmama, ...) yalnız raporlanır; --esik ile eşik eklenir (sayılır), --zorunlu ile eşik sert yapılır.

Eşik kuralı: "büyük kötü" ölçülerde değer > eşik, "küçük kötü" ölçülerde değer < eşik tetikler; değer eşiğe TAM
eşitse tetiklemez.

Bağımsızlık: backend'in kendi kalite sayıları kullanılmaz; her şey points/faces/owner/neighbour/boundary'den
hesaplanır.  Ortogonal kalite, pmgui/quality_fluent.py'deki yayımlanmış tanımla (aynı dosyalardan) hesaplanır.
Bütün toleranslar boyutsuzdur (yerel uzunluk / alan ölçeğine göre); mm ve m'deki aynı mesh aynı kararı verir.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from pmgui.meshio_poly import PolyMesh, read_openfoam_polymesh, resolve_polymesh_dir, MeshFormatError  # noqa: E402

SURUM = "poly_denetim/1"

# ------------------------------------------------------------------------------------------------- toleranslar
# Hepsi boyutsuz; açıklama docs/poly_denetim.md.
TOL = {
    "kapalilik": 1e-6,         # |sum A_dis| / sum |A|  (OpenFOAM cell openness ile aynı eşik)
    "sifir_alan": 1e-12,       # |A| / (çevre/n)^2 altı: sıfır alanlı (dejenere) yüz
    "kucuk_alan": 1e-6,        # |A| / hücrenin toplam yüz alanı altı: "çok küçük" yüz (yalnız bilgi)
    "hacim": 1e-12,            # V / S^(3/2) <= bu: pozitif hacim sayılmaz (S = hücre toplam yüz alanı)
    "icbukey_sin": 1e-9,       # köşe dönüş sinüsü < -bu: içbükey (refleks) köşe
    "dogrusal_sin": 1e-9,      # |sin| < bu ve cos>0: doğrusal köşe (180 derece)
    "yelpaze_dejenere": 1e-9,  # yelpaze üçgen alanı / yüzün yelpaze alanı toplamı altı: (c) açısında atlanır
    "esduzlem_aci": 0.5,       # derece: eş-düzlemli parça grubu için normal açısı sınırı
    "esduzlem_mesafe": 1e-4,   # düğümlerin grup düzlemine uzaklığı / sqrt(grup alanı)
    "periyodik": 1e-4,         # düğüm uzaklığı / yüzün en kısa kenarı (boundary'de matchTolerance varsa o)
}

# ölçü tanımları: ad -> (alan türü, yön, varsayılan eşikler, birim, açıklama)
B, K = "buyuk_kotu", "kucuk_kotu"
OLCULER = {
    "alan": ("yuz", None, [], "uzunluk^2", "|A_vec| = |0.5 sum p_i x p_(i+1)|"),
    "alan_yelpaze": ("yuz", None, [], "uzunluk^2", "sum |t_i|, yüz merkezi c_f etrafında yelpaze üçgen alanları"),
    "duzlem_a": ("yuz", K, [0.999999, 0.999, 0.99, 0.8], "-",
                 "(a) |sum t_i| / sum |t_i|, c_f etrafında yelpaze (1 = düz)"),
    "duzlem_b": ("yuz", B, [1e-6, 1e-3, 1e-2, 0.05], "-",
                 "(b) max |(p_i - c_f).n| / sqrt(|A|), alan ağırlıklı ortalama düzleme en büyük düğüm uzaklığı"),
    "duzlem_c_derece": ("yuz", B, [0.01, 1.0, 5.0, 10.0, 20.0], "derece",
                        "(c) max_i atan2(|t_i x n|, |t_i . n|): yelpaze üçgen normalinin yüz normal doğrusuna "
                        "eğimi (0..90; ters dönmüş üçgen eğim olarak sayılmaz, ayrıca sayılır)"),
    "duzlem_d_derece": ("yuz", B, [0.01, 1.0, 5.0, 10.0, 20.0], "derece",
                        "(d) yalnız dörtgen: iki köşegen bölünmesinin üçgen normalleri arası açının KÜÇÜĞÜ"),
    "duzlem_d_max_derece": ("yuz", B, [1.0, 10.0, 90.0], "derece",
                            "(d') yalnız dörtgen: iki köşegen açısının BÜYÜĞÜ (içbükey dörtgende 180'e gider)"),
    "kenar_orani": ("yuz", K, [0.01, 0.05, 0.1, 0.2], "-", "yüzün en kısa kenarı / aynı yüzün en uzun kenarı"),
    "ic_aci_max_derece": ("yuz", B, [180.0, 190.0, 200.0], "derece",
                          "yüzün en büyük iç açısı (yüz normaline göre işaretli; >180 = içbükey köşe)"),
    "icbukey_aci_derece": ("yuz", B, [10.0], "derece",
                           "OpenFOAM faceConcavity tanımı: içbükey köşelerde asin(|e_prev x e_next|), 0..90"),
    "ortogonal_olmama_derece": ("yuz", B, [45.0, 65.0, 70.0, 80.0], "derece",
                                "acos(A.d/(|A||d|)), d = komşu hücre merkezi - sahip hücre merkezi (iç ve "
                                "periyodik yüzler)"),
    "hacim": ("hucre", K, [], "uzunluk^3", "diverjans teoremi: V = 1/3 sum_f s_f (c_f - X0).A_f, X0 küresel"),
    "hacim_yelpaze": ("hucre", K, [], "uzunluk^3",
                      "hücre merkezi C etrafında yelpaze piramitleri: sum s (c_f-C).t_i/3"),
    "kapalilik": ("hucre", B, [1e-12, 1e-9, 1e-6], "-", "|sum s_f A_f| / sum |A_f| (0 = kapalı)"),
    "yuz_alan_orani_hucre": ("hucre", K, [1e-4, 1e-3, 1e-2], "-",
                             "hücrenin en küçük yüz alanı / hücrenin toplam yüz alanı"),
    "yuz_alan_orani_enbuyuk": ("hucre", K, [1e-3, 1e-2, 0.05], "-",
                               "hücrenin en küçük yüz alanı / en büyük yüz alanı"),
    "alt_tet_orani": ("hucre", K, [0.0, 0.01], "-",
                      "en küçük alt-tet hacmi (C, c_f, p_i, p_i+1) / (V / alt-tet sayısı); < 0 ters alt-tet"),
    "hacim_c0": ("hucre", K, [], "uzunluk^3",
                 "V_c0 = 1/3 sum_f s_f A_f.(c0_f - r_c): yüz merkezi = köşe ortalaması c0 (köşe ortalaması "
                 "etrafında yelpaze), r_c = yüz merkezlerinin ortalaması; mutlak değer yok"),
    "hacim_tanim_farki": ("hucre", B, [1e-12, 1e-9, 1e-6, 1e-3], "-",
                          "|V_c0 - V_cf| / |V_cf|: iki yüz merkezi tanımı arasındaki bağıl hacim farkı "
                          "(düz yüzlerde 0; yalnız bükülmüş yüzlerden gelir)"),
    "hacim_orani_R": ("yuz", B, [1.2, 1.5, 2.0, 3.0, 5.0, 10.0], "-",
                      "R_ij = max(V_i/V_j, V_j/V_i) >= 1, yalnız iç yüzler (yüz paylaşan komşular; sınır ve "
                      "periyodik yüzler atlanır); V <= 0 içeren yüz tanımsız (fiziksel ölçü)"),
    "hacim_gecis_SC": ("hucre", B, [1.2, 1.5, 2.0, 3.0, 5.0, 10.0], "-",
                       "SC_i = max_j R_ij (fiziksel); karşılaştırılabilir komşusu olmayan hücre 'komşu yok' "
                       "olarak ayrı sayılır ve dağılıma girmez (uyumluluk değeri 0)"),
    "hacim_gecis_SC_korumali": ("hucre", B, [1.2, 1.5, 2.0, 3.0, 5.0, 10.0], "-",
                                "korumalı SC: V -> [eps, DBL_MAX], q = V_i*/V_j*; q < eps -> DBL_MAX, q < 1 -> "
                                "1/q; komşular üzerinde max (eps rapor edilir; birim bağımlı)"),
    "SC_kup_koku": ("hucre", B, [1.0627, 1.1447, 1.2599], "-",
                    "SC^(1/3): eşdeğer hacim tabanlı uzunluk oranı (gerçek kenar oranı DEĞİL)"),
    "h_esdeger": ("hucre", None, [], "uzunluk",
                  "h_eq = (6 sqrt2 V)^(1/3), V > 0: eşdeğer düzgün tet kenarı (genel çokyüzlünün gerçek kenar "
                  "uzunluğu DEĞİL)"),
    "ortogonal_kalite": ("hucre", K, [0.01, 0.05, 0.1, 0.2], "-",
                         "Fluent Orthogonal Quality (pmgui/quality_fluent.py), -1..1, büyük iyi"),
}


# ================================================================================================ yardımcılar
def _csr(offs):
    """CSR olay indisleri: (fid, yerel j, sonraki konum, önceki konum)."""
    sz = np.diff(offs)
    M = int(offs[-1] - offs[0])
    fid = np.repeat(np.arange(len(sz), dtype=np.int64), sz)
    start = np.repeat(offs[:-1] - offs[0], sz)
    j = np.arange(M, dtype=np.int64) - start
    szr = np.repeat(sz, sz)
    nxt = start + (j + 1) % np.maximum(szr, 1)
    prv = start + (j - 1) % np.maximum(szr, 1)
    return fid, j, nxt, prv


def _ragged(offs, rows):
    rows = np.asarray(rows, np.int64)
    starts = offs[rows]
    cnt = offs[rows + 1] - starts
    rid = np.repeat(np.arange(len(rows), dtype=np.int64), cnt)
    first = np.cumsum(cnt) - cnt
    pos = np.repeat(starts - first, cnt) + np.arange(int(cnt.sum()), dtype=np.int64)
    return pos, rid, cnt


def _bsum(idx, w, n):
    """bincount ile (k,) veya (k,3) toplamı."""
    if w.ndim == 1:
        return np.bincount(idx, w, n)
    return np.stack([np.bincount(idx, w[:, k], n) for k in range(w.shape[1])], 1)


def _dot(a, b):
    return np.einsum("ij,ij->i", a, b)


def _norm(a):
    return np.sqrt(_dot(a, a))


def _reduceat(fn, vals, offs, empty=np.nan):
    """Grup başına indirgeme (boş gruplar 'empty')."""
    n = len(offs) - 1
    out = np.full(n, empty, dtype=np.float64)
    cnt = np.diff(offs)
    ok = cnt > 0
    if ok.any() and len(vals):
        r = fn.reduceat(vals, np.minimum(offs[:-1], len(vals) - 1))
        out[ok] = r[ok]
    return out


def dagilim(v, ids=None, yon=None, en_kotu=10):
    """Dağılım özeti: n, min, P1, P5, P50, P95, P99, max, ortalama, NaN sayısı; en kötü kimlikler."""
    v = np.asarray(v, float)
    fin = np.isfinite(v)
    d = {"n": int(len(v)), "n_tanimsiz": int((~fin).sum())}
    w = v[fin]
    if len(w):
        q = np.percentile(w, [0, 1, 5, 50, 90, 95, 99, 99.9, 100])
        d.update({"min": float(q[0]), "p1": float(q[1]), "p5": float(q[2]), "p50": float(q[3]),
                  "p90": float(q[4]), "p95": float(q[5]), "p99": float(q[6]), "p99_9": float(q[7]),
                  "max": float(q[8])})
        with np.errstate(over="ignore"):
            d["ortalama"] = float(w.mean())
    if yon and len(w) and en_kotu:
        idx = np.flatnonzero(fin)
        o = np.argsort(w, kind="stable")
        o = o[::-1][:en_kotu] if yon == B else o[:en_kotu]
        ids = np.arange(len(v)) if ids is None else np.asarray(ids)
        d["en_kotu"] = [[int(ids[idx[i]]), float(w[i])] for i in o]
    return d


def _k(x):
    """Eşik anahtarı: repr (kesin; 0.015625 ile bir sonraki float farklı anahtar alır)."""
    return repr(float(x))


def esik_sayisi(v, yon, esik):
    """Eşiği aşan değer sayısı (eşitlik tetiklemez; NaN sayılmaz)."""
    v = np.asarray(v, float)
    with np.errstate(invalid="ignore"):
        return int(np.count_nonzero(v > esik) if yon == B else np.count_nonzero(v < esik))


# ================================================================================================ yüz geometrisi
class YuzGeometrisi:
    """Bütün yüzler için vektörel geometri (olay = yüz-düğüm çifti).

    c0     köşe ortalaması;  A  alan vektörü = sum t0_i, t0_i = 0.5 (p_i-c0) x (p_(i+1)-c0)  (= 0.5 sum p_i x p_(i+1))
    cf     yüz merkezi: işaretli ağırlıklı c_f = c0 + sum(alpha_i g_i)/sum(alpha_i), alpha_i = sign(t0_i . n)|t0_i|,
           g_i = (p_i + p_(i+1) - 2 c0)/3  (içbükey yüzde de kesin alan merkezi)
    t      c_f etrafında yelpaze üçgen alan vektörleri (olay başına)
    """

    def __init__(self, mesh: PolyMesh):
        m = mesh
        self.mesh = m
        offs, nodes = m.face_offsets, m.face_nodes
        sz = np.diff(offs)
        nf = len(sz)
        self.sz = sz
        fid, j, nxt, prv = _csr(offs)
        self.fid, self.nxt, self.prv = fid, nxt, prv
        P = m.points[nodes]
        c0 = _bsum(fid, P, nf) / np.maximum(sz, 1)[:, None]
        R = P - c0[fid]
        Rn = R[nxt]
        t0 = 0.5 * np.cross(R, Rn)
        A = _bsum(fid, t0, nf)
        amag = _norm(A)
        # kenarlar
        e = Rn - R
        el = _norm(e)
        self.kenar = el
        self.min_kenar = _reduceat(np.minimum, el, offs)
        self.max_kenar = _reduceat(np.maximum, el, offs)
        cevre = np.bincount(fid, el, nf)
        self.cevre = cevre
        # sıfır alan: |A| <= tol * (çevre / n)^2   (ölçek bağımsız)
        lref2 = (cevre / np.maximum(sz, 1)) ** 2
        self.sifir_alan = amag <= TOL["sifir_alan"] * lref2
        ok = ~self.sifir_alan
        n = np.zeros((nf, 3))
        n[ok] = A[ok] / amag[ok, None]
        self.n = n
        # işaretli ağırlıklı merkez: alpha_i = sign(t0_i . n) |t0_i|  (işaretli yelpaze alanı; düz yüzde = t0_i . n).
        # Not: izdüşüm ağırlığı t0_i . n bükülmüş yüzlerde farklı merkez verir (docs/poly_denetim.md).
        alpha = np.sign(_dot(t0, n[fid])) * _norm(t0)
        g = (R + Rn) / 3.0
        sa = np.bincount(fid, alpha, nf)
        sg = _bsum(fid, alpha[:, None] * g, nf)
        d = np.zeros((nf, 3))
        good = ok & (np.abs(sa) > 0)
        d[good] = sg[good] / sa[good, None]
        cf = c0 + d
        # c_f etrafında yelpaze
        S = R - d[fid]
        t = 0.5 * np.cross(S, S[nxt])
        self.t = t
        tmag = _norm(t)
        A2 = _bsum(fid, t, nf)  # = A (matematiksel olarak); yuvarlama tutarlılığı için yeniden toplanır
        self.A = A2
        self.alan = _norm(A2)
        self.alan_yelpaze = np.bincount(fid, tmag, nf)
        self.cf, self.c0 = cf, c0
        tri = sz == 3
        # (a) düzlük
        with np.errstate(invalid="ignore", divide="ignore"):
            a = np.where(self.alan_yelpaze > 0, self.alan / self.alan_yelpaze, np.nan)
        a[tri & ok] = 1.0
        a[~ok] = np.nan
        self.duzlem_a = a
        # çapraz denetim: OpenFOAM v1912 faceFlatness (merkez işaretsiz |t0_i| ağırlıklı); yalnız karşılaştırma için
        w = _norm(t0)
        sw = np.bincount(fid, w, nf)
        with np.errstate(invalid="ignore", divide="ignore"):
            cfo = c0 + _bsum(fid, w[:, None] * g, nf) / sw[:, None]
            So = P - cfo[fid]
            so = np.bincount(fid, _norm(np.cross(So, So[nxt])) * 0.5, nf)
            self.duzlem_a_openfoam = np.where(sz > 3, self.alan / so, 1.0)
        # (b) ortalama düzleme en büyük uzaklık / sqrt(alan)
        h = np.abs(_dot(S, n[fid]))
        hmax = _reduceat(np.maximum, h, offs, 0.0)
        with np.errstate(invalid="ignore", divide="ignore"):
            b = hmax / np.sqrt(self.alan)
        b[tri & ok] = 0.0
        b[~ok] = np.nan
        self.duzlem_b = b
        # (c) yelpaze üçgen normallerinin yüz normal doğrusuna eğimi
        tn = _dot(t, n[fid])
        tx = _norm(np.cross(t, n[fid]))
        tilt = np.degrees(np.arctan2(tx, np.abs(tn)))
        dej = tmag <= TOL["yelpaze_dejenere"] * self.alan_yelpaze[fid]
        tilt[dej] = 0.0
        c = _reduceat(np.maximum, tilt, offs, 0.0)
        c[tri & ok] = 0.0
        c[~ok] = np.nan
        self.duzlem_c = c
        ters = (tn < -TOL["yelpaze_dejenere"] * self.alan_yelpaze[fid]) & ~dej
        self.ters_yelpaze = (np.bincount(fid, ters, nf) > 0) & ok
        # (d) dörtgen köşegen açıları
        self.duzlem_d = np.full(nf, np.nan)
        self.duzlem_d_max = np.full(nf, np.nan)
        q = np.flatnonzero(sz == 4)
        if len(q):
            base = offs[q]
            p0, p1, p2, p3 = (m.points[nodes[base + k]] for k in range(4))

            def ang(u, v):
                return np.degrees(np.arctan2(_norm(np.cross(u, v)), _dot(u, v)))
            d02 = ang(np.cross(p1 - p0, p2 - p0), np.cross(p2 - p0, p3 - p0))
            d13 = ang(np.cross(p2 - p1, p3 - p1), np.cross(p3 - p1, p0 - p1))
            self.duzlem_d[q] = np.minimum(d02, d13)
            self.duzlem_d_max[q] = np.maximum(d02, d13)
            bad = self.sifir_alan[q]
            self.duzlem_d[q[bad]] = np.nan
            self.duzlem_d_max[q[bad]] = np.nan
        # köşe açıları (yüz normaline göre işaretli)
        ep = R - R[prv]
        en = Rn - R
        lp, ln = _norm(ep), _norm(en)
        okc = (lp > 0) & (ln > 0)
        with np.errstate(invalid="ignore", divide="ignore"):
            ep = ep / lp[:, None]
            en = en / ln[:, None]
        cr = np.cross(ep, en)
        s = _dot(cr, n[fid])
        co = _dot(ep, en)
        turn = np.degrees(np.arctan2(s, co))       # dış (dönüş) açısı, işaretli
        ic = 180.0 - turn                          # iç açı 0..360
        ic[~okc] = np.nan
        self.ic_aci_max = _reduceat(np.fmax, ic, offs)
        self.ic_aci_max[~ok] = np.nan
        refl = okc & (s < -TOL["icbukey_sin"])
        self.icbukey = (np.bincount(fid, refl, nf) > 0) & ok
        crm = _norm(cr)
        ofc = np.where(refl, np.degrees(np.arcsin(np.clip(crm, 0, 1))), 0.0)
        self.icbukey_aci = _reduceat(np.maximum, ofc, offs, 0.0)
        self.icbukey_aci[~ok] = np.nan
        dog = okc & (np.abs(s) < TOL["dogrusal_sin"]) & (co > 0) & ok[fid]
        self.dogrusal_kose = np.bincount(fid, dog, nf).astype(np.int64)
        # kenar oranı
        with np.errstate(invalid="ignore", divide="ignore"):
            self.kenar_orani = self.min_kenar / self.max_kenar
        # tekrarlı düğüm (aynı indis yüzde iki kez)
        o = np.lexsort((nodes, fid))
        fs, ns = fid[o], nodes[o]
        rep = (fs[1:] == fs[:-1]) & (ns[1:] == ns[:-1])
        self.tekrarli = np.zeros(nf, bool)
        self.tekrarli[fs[1:][rep]] = True
        self.sifir_kenar = np.bincount(fid, el == 0, nf) > 0


# ================================================================================================ topoloji
def topoloji(mesh: PolyMesh):
    """Aralık, sahip/komşu, yama düzeni, hücre yüz sayısı denetimleri.  (sert sonuçlar, bilgi)"""
    m = mesh
    r = {}
    nf, ni, nc, npn = m.n_faces, m.n_internal, m.n_cells, m.n_points
    sz = m.face_sizes
    nodes_ok = bool(len(m.face_nodes) == 0 or (m.face_nodes.min() >= 0 and m.face_nodes.max() < npn))
    r["aralik"] = {"gecti": bool(nodes_ok and len(m.owner) == nf and ni <= nf and
                                 (nc == 0 or (m.owner.min() >= 0 and (ni == 0 or m.neighbour.min() >= 0)))),
                   "aciklama": "düğüm indisleri points içinde; owner yüz sayısı kadar; neighbour <= yüz sayısı"}
    az = np.flatnonzero(sz < 3)
    r["yuz_dugum_sayisi"] = {"gecti": len(az) == 0, "sayi": int(len(az)), "ornek": az[:10].tolist(),
                             "aciklama": "her yüzde en az 3 düğüm"}
    o, nb = m.owner[:ni], m.neighbour
    ayni = np.flatnonzero(o == nb)
    ters = np.flatnonzero(o > nb)
    r["sahip_komsu"] = {"gecti": len(ayni) == 0 and len(ters) == 0, "ayni_hucre": int(len(ayni)),
                        "sahip_buyuk": int(len(ters)), "ornek": np.concatenate([ayni, ters])[:10].tolist(),
                        "aciklama": "her iç yüzde owner < neighbour ve iki farklı hücre"}
    # yama düzeni
    hata = []
    start = ni
    for p in m.patches:
        if p.start != start:
            hata.append(f"{p.name}: startFace {p.start}, beklenen {start}")
        start = p.start + p.size
    if start != nf:
        hata.append(f"yamalar {start}'da bitiyor, yüz sayısı {nf}")
    r["yama_duzeni"] = {"gecti": not hata, "hatalar": hata,
                        "yamalar": {p.name: {"tur": p.type, "nFaces": p.size, "startFace": p.start}
                                    for p in m.patches},
                        "aciklama": "sınır yüzleri yamalara bitişik gruplar halinde, boundary sayılarıyla tutarlı"}
    nfc = m.cell_n_faces
    az4 = np.flatnonzero(nfc < 4)
    r["hucre_yuz_sayisi"] = {"gecti": len(az4) == 0, "sayi": int(len(az4)), "ornek": az4[:10].tolist(),
                             "aciklama": "her hücrede en az 4 yüz (yüzü olmayan hücre dahil)"}
    # bilgi: kullanılmayan nokta, üst üçgen sıra
    used = np.zeros(npn, bool)
    if nodes_ok:
        used[m.face_nodes] = True
    r["kullanilmayan_nokta"] = {"sayi": int((~used).sum()), "bilgi": True}
    if ni > 1:
        key_ok = (o[1:] > o[:-1]) | ((o[1:] == o[:-1]) & (nb[1:] >= nb[:-1]))
        sira = int((~key_ok).sum())
    else:
        sira = 0
    r["ust_ucgen_sira"] = {"bozuk_ardisik": sira, "bilgi": True,
                           "aciklama": "iç yüzler (owner, neighbour) sırasında mı (OpenFOAM upper-triangular)"}
    # aynı iki hücre arasında birden çok yüz
    if ni:
        key = o * np.int64(max(nc, 1)) + nb
        u, inv, cnt = np.unique(key, return_inverse=True, return_counts=True)
        multi = cnt > 1
        r["coklu_yuz"] = {"bilgi": True, "hucre_cifti": int(multi.sum()),
                          "yuz": int(cnt[multi].sum()),
                          "yuz_sayisi_histogrami": {str(int(k)): int(v) for k, v in
                                                    zip(*np.unique(cnt[multi], return_counts=True))},
                          "aciklama": "aynı iki hücre arasındaki yüz sayısı > 1 (izinli; sayılır)"}
    else:
        r["coklu_yuz"] = {"bilgi": True, "hucre_cifti": 0, "yuz": 0, "yuz_sayisi_histogrami": {}}
    return r


def kenar_denetimi(mesh: PolyMesh):
    """Her hücrede, yüzler dışa yönlendirildiğinde her kenar tam 2 kez ve zıt yönlerde kullanılmalı.
    Döndürür: (açık/çok kullanılan kenarlı hücreler, yön hatalı hücreler) kimlik dizileri.
    (tools/mesh_denetim.yon_tutarliligi ile aynı ilke; burada iki hata türü ayrı sayılır.)"""
    m = mesh
    offs, cf = m.cell_faces
    fo, fn, sz = m.face_offsets, m.face_nodes, m.face_sizes
    NP = np.int64(max(m.n_points, 1))
    chunk = int(max(1, min(200000, (2 ** 62) // (int(NP) * int(NP)))))
    bad_cnt, bad_dir = [], []
    for c0 in range(0, m.n_cells, chunk):
        c1 = min(m.n_cells, c0 + chunk)
        faces = cf[offs[c0]:offs[c1]]
        cells = np.repeat(np.arange(c0, c1, dtype=np.int64), np.diff(offs[c0:c1 + 1]))
        flip = m.owner[faces] != cells
        fs = sz[faces]
        start = np.repeat(fo[faces], fs)
        j = np.arange(int(fs.sum())) - np.repeat(np.cumsum(fs) - fs, fs)
        jn = (j + 1) % np.maximum(np.repeat(fs, fs), 1)
        a, b = fn[start + j], fn[start + jn]
        fl = np.repeat(flip, fs)
        a, b = np.where(fl, b, a), np.where(fl, a, b)
        ec = np.repeat(cells, fs) - c0
        dege = a == b
        sign = np.where(a < b, 1, -1)
        key = (ec * NP + np.minimum(a, b)) * NP + np.maximum(a, b)
        u, inv, cnt = np.unique(key[~dege], return_inverse=True, return_counts=True)
        ssum = np.bincount(inv, sign[~dege], len(u))
        bc = u[cnt != 2] // (NP * NP)
        bd = u[(cnt == 2) & (ssum != 0)] // (NP * NP)
        if dege.any():
            bc = np.concatenate([bc, ec[dege]])
        if len(bc):
            bad_cnt.append(np.unique(bc) + c0)
        if len(bd):
            bad_dir.append(np.unique(bd) + c0)
    cat = lambda L: np.unique(np.concatenate(L)) if L else np.zeros(0, np.int64)  # noqa: E731
    return cat(bad_cnt), cat(bad_dir)


# ================================================================================================ hücre ölçüleri
class HucreOlculeri:
    def __init__(self, mesh: PolyMesh, yg: YuzGeometrisi):
        m = mesh
        nc, ni, nf = m.n_cells, m.n_internal, m.n_faces
        own, nei = m.owner, m.neighbour
        A, cf, amag = yg.A, yg.cf, yg.alan
        # dışa alan toplamı / kapalılık
        sA = _bsum(own, A, nc)
        if ni:
            sA -= _bsum(nei, A[:ni], nc)
        sabs = np.bincount(own, amag, nc) + (np.bincount(nei, amag[:ni], nc) if ni else 0.0)
        self.toplam_alan = sabs
        with np.errstate(invalid="ignore", divide="ignore"):
            self.kapalilik = _norm(sA) / sabs
        # en küçük / en büyük yüz
        coffs, cfl = m.cell_faces
        av = amag[cfl]
        self.min_yuz = _reduceat(np.minimum, av, coffs)
        self.max_yuz = _reduceat(np.maximum, av, coffs)
        with np.errstate(invalid="ignore", divide="ignore"):
            self.yuz_alan_orani_hucre = self.min_yuz / sabs
            self.yuz_alan_orani_enbuyuk = self.min_yuz / self.max_yuz
        # tahmini merkez: yüz merkezlerinin ortalaması
        nfc = np.maximum(m.cell_n_faces, 1)
        cest = (_bsum(own, cf, nc) + (_bsum(nei, cf[:ni], nc) if ni else 0.0)) / nfc[:, None]
        self.merkez_tahmini = cest
        # (1) diverjans teoremi, küresel referans X0
        X0 = 0.5 * (m.points.min(0) + m.points.max(0)) if m.n_points else np.zeros(3)
        dv = _dot(cf - X0, A) / 3.0
        self.hacim = np.bincount(own, dv, nc) - (np.bincount(nei, dv[:ni], nc) if ni else 0.0)
        # (2) merkez etrafında yelpaze piramitleri: alt-tet (C, c_f, p_i, p_i+1) hacmi = (c_f - C).t_i / 3
        fid = yg.fid
        t = yg.t
        own_i = own[fid]
        vo = _dot(cf[fid] - cest[own_i], t) / 3.0
        inner = fid < ni
        nei_i = nei[fid[inner]]
        vn = -_dot(cf[fid[inner]] - cest[nei_i], t[inner]) / 3.0
        self.hacim_yelpaze = np.bincount(own_i, vo, nc) + np.bincount(nei_i, vn, nc)
        # (3) aynı formül, yüz merkezi = köşe ortalaması c0 (köşe ortalaması etrafında yelpaze):
        #     V_c0 = 1/3 sum s A.(c0 - r_c), r_c = cest.  (hacim_yelpaze = aynı formül c_f ile.)
        c0 = yg.c0
        wo = _dot(c0 - cest[own], A) / 3.0
        wn = -_dot(c0[:ni] - cest[nei], A[:ni]) / 3.0 if ni else np.zeros(0)
        self.hacim_c0 = np.bincount(own, wo, nc) + (np.bincount(nei, wn, nc) if ni else 0.0)
        with np.errstate(invalid="ignore", divide="ignore"):
            self.hacim_tanim_farki = np.abs(self.hacim_c0 - self.hacim_yelpaze) / np.abs(self.hacim_yelpaze)
        ntet = np.bincount(own_i, minlength=nc) + np.bincount(nei_i, minlength=nc)
        mintet = np.full(nc, np.inf)
        np.minimum.at(mintet, own_i, vo)
        np.minimum.at(mintet, nei_i, vn)
        with np.errstate(invalid="ignore", divide="ignore"):
            self.alt_tet_orani = mintet / (self.hacim_yelpaze / np.maximum(ntet, 1))
        # yüz piramitleri (C, yüz)
        po = _dot(cf - cest[own], A) / 3.0
        pn = -_dot(cf[:ni] - cest[nei], A[:ni]) / 3.0 if ni else np.zeros(0)
        self.neg_piramit_yuz = int(np.count_nonzero(po <= 0) + np.count_nonzero(pn <= 0))
        self.neg_piramit_hucre = np.unique(np.concatenate([own[po <= 0], nei[pn <= 0]]))
        # hacim ağırlıklı merkez (OpenFOAM tarzı piramit merkezi)
        pc_o = 0.75 * cf + 0.25 * cest[own]
        cc = _bsum(own, po[:, None] * pc_o, nc)
        if ni:
            pc_n = 0.75 * cf[:ni] + 0.25 * cest[nei]
            cc += _bsum(nei, pn[:, None] * pc_n, nc)
        vp = np.bincount(own, po, nc) + (np.bincount(nei, pn, nc) if ni else 0.0)
        okv = np.abs(vp) > 0
        cc[okv] /= vp[okv, None]
        cc[~okv] = cest[~okv]
        self.merkez = cc


# ================================================================================================ hacim geçişi
DBL_MAX = np.finfo(np.float64).max


def hacim_orani(Vi, Vj, eps=None):
    """Komşu hacim oranı R = max(Vi/Vj, Vj/Vi) >= 1.
    eps None -> fiziksel ölçü: Vi > 0 ve Vj > 0 değilse NaN (tanımsız; V <= 0 ayrı sert hata).
    eps verilirse -> uyumluluk koruması: V* = clip(V, eps, DBL_MAX), q = Vi*/Vj*; q < eps -> DBL_MAX;
    q < 1 -> 1/q; aksi halde q."""
    Vi = np.asarray(Vi, float)
    Vj = np.asarray(Vj, float)
    with np.errstate(invalid="ignore", divide="ignore", over="ignore"):
        if eps is None:
            ok = (Vi > 0) & (Vj > 0)
            r = np.maximum(Vi / Vj, Vj / Vi)
            return np.where(ok, r, np.nan)
        a = np.clip(np.nan_to_num(Vi, nan=eps), eps, DBL_MAX)
        b = np.clip(np.nan_to_num(Vj, nan=eps), eps, DBL_MAX)
        q = a / b
        return np.where(q < eps, DBL_MAX, np.where(q < 1.0, 1.0 / q, q))


def hacim_gecisi(owner, neighbour, V, n_cells, eps):
    """Yüz paylaşan komşular arası hacim geçişi.  owner/neighbour: yalnız iç yüzler (sınır yüzleri atlanır).
    Döndürür dict: R (fiziksel, yüz başına), R_korumali, SC (fiziksel; komşu yoksa 0), SC_korumali (komşu yoksa
    0), komsu_yok (karşılaştırılabilir komşusu olmayan hücre maskesi), yalniz_sinir (hiç iç yüzü olmayan),
    gecersiz_komsu (iç yüzü var ama hepsi V <= 0 içeriyor)."""
    owner = np.asarray(owner, np.int64)
    neighbour = np.asarray(neighbour, np.int64)
    V = np.asarray(V, float)
    R = hacim_orani(V[owner], V[neighbour])
    Rg = hacim_orani(V[owner], V[neighbour], eps)
    SC = np.full(n_cells, -np.inf)
    SCg = np.full(n_cells, -np.inf)
    ok = np.isfinite(R)
    np.maximum.at(SC, owner[ok], R[ok])
    np.maximum.at(SC, neighbour[ok], R[ok])
    np.maximum.at(SCg, owner, Rg)
    np.maximum.at(SCg, neighbour, Rg)
    has = np.zeros(n_cells, bool)
    has[owner] = True
    has[neighbour] = True
    komsu_yok = ~np.isfinite(SC)
    SC[komsu_yok] = 0.0
    SCg[~has] = 0.0
    return {"R": R, "R_korumali": Rg, "SC": SC, "SC_korumali": SCg, "komsu_yok": komsu_yok,
            "yalniz_sinir": ~has, "gecersiz_komsu": komsu_yok & has}


def esdeger_tet_kenari(V):
    """h_eq = (6 sqrt2 V)^(1/3), V > 0 (aksi halde NaN): hacmi V olan düzgün tetin kenarı."""
    V = np.asarray(V, float)
    with np.errstate(invalid="ignore"):
        return np.where(V > 0, np.cbrt(6.0 * np.sqrt(2.0) * np.maximum(V, 0)), np.nan)


def _yuzdelik(v, ids=None, en_kotu=10):
    v = np.asarray(v, float)
    fin = np.isfinite(v)
    w = v[fin]
    d = {"n": int(fin.sum())}
    if len(w):
        q = np.percentile(w, [50, 90, 99, 99.9])
        d.update({"min": float(w.min()), "p50": float(q[0]), "p90": float(q[1]), "p99": float(q[2]),
                  "p99_9": float(q[3]), "max": float(w.max())})
        if en_kotu:
            idx = np.flatnonzero(fin)
            o = np.argsort(w, kind="stable")[::-1][:en_kotu]
            ids = np.arange(len(v)) if ids is None else np.asarray(ids)
            d["en_kotu"] = [[int(ids[idx[i]]), float(w[i])] for i in o]
    return d


# ================================================================================================ periyodik
def _vec(s):
    return np.array([float(x) for x in str(s).strip("() ").split()])


def _rot(ax, th):
    K_ = np.array([[0, -ax[2], ax[1]], [ax[2], 0, -ax[0]], [-ax[1], ax[0], 0]])
    return np.eye(3) + np.sin(th) * K_ + (1 - np.cos(th)) * K_ @ K_


def donusum_uydur(fa, fb, extra):
    """B tarafındaki konumları A tarafına götüren dönüşüm T (yüz merkezi çiftlerinden uydurulur).
    Döndürür (T, açıklama dict).  rotational: boundary'deki eksen/merkez, açı uydurulur (rotationAngle varsa
    karşılaştırılır); translational: kayma uydurulur.  Tür belirtilmemişse ikisinden artığı küçük olan."""
    tur = str(extra.get("transform", "")).strip()
    adaylar = []
    if tur in ("", "translational", "unknown", "noOrdering", "coincidentFullMatch") or "separationVector" in extra:
        tv = (fa - fb).mean(0) if len(fa) else np.zeros(3)
        T = (lambda x, tv=tv: x + tv)
        adaylar.append((float(np.max(_norm(T(fb) - fa))) if len(fa) else 0.0, T,
                        {"tur": "translational", "kayma": tv.tolist()}))
    if "rotationAxis" in extra:
        ax = _vec(extra["rotationAxis"])
        ax = ax / np.linalg.norm(ax)
        c = _vec(extra.get("rotationCentre", "(0 0 0)"))
        ra, rb = fa - c, fb - c
        ra = ra - np.outer(ra @ ax, ax)
        rb = rb - np.outer(rb @ ax, ax)
        s = np.cross(rb, ra) @ ax
        th = float(np.arctan2(s.sum(), _dot(rb, ra).sum())) if len(fa) else 0.0
        Rm = _rot(ax, th)
        T = (lambda x, Rm=Rm, c=c: (x - c) @ Rm.T + c)
        bilgi = {"tur": "rotational", "eksen": ax.tolist(), "merkez": c.tolist(), "aci_derece": math.degrees(th)}
        if "rotationAngle" in extra:
            bilgi["bildirilen_aci_derece"] = float(extra["rotationAngle"])
        adaylar.append((float(np.max(_norm(T(fb) - fa))) if len(fa) else 0.0, T, bilgi))
    adaylar.sort(key=lambda x: x[0])
    r, T, bilgi = adaylar[0]
    bilgi["merkez_artigi"] = r
    return T, bilgi


def periyodik(mesh: PolyMesh, yg: YuzGeometrisi, hm: HucreOlculeri):
    """Çevrimsel (cyclic) yama çiftleri: yüz i <-> yüz i, aynı düğüm sayısı, a_k ~ T(b_(-k mod n)) (OpenFOAM:
    komşu yüz ters sırada, 0. düğüm ortak).  Döndürür (rapor, periyodik ortogonal olmama değerleri listesi)."""
    m = mesh
    names = {p.name: p for p in m.patches}
    rapor, seen = {}, set()
    no_ids, no_vals = [], []
    for p in m.patches:
        if "cyclic" not in p.type or p.name in seen:
            continue
        qn = p.extra.get("neighbourPatch")
        q = names.get(qn)
        key = p.name + "<->" + str(qn)
        seen.update({p.name, qn})
        r = {"yama": p.name, "komsu": qn, "yuz_a": p.size, "yuz_b": q.size if q else None}
        if q is None:
            r.update(gecti=False, hata="neighbourPatch bulunamadı")
            rapor[key] = r
            continue
        if p.size != q.size:
            r.update(gecti=False, hata=f"yüz sayıları farklı ({p.size} / {q.size})")
            rapor[key] = r
            continue
        fa_ids = np.arange(p.start, p.stop)
        fb_ids = np.arange(q.start, q.stop)
        T, bilgi = donusum_uydur(yg.cf[fa_ids], yg.cf[fb_ids], p.extra)
        Tinv, _ = donusum_uydur(yg.cf[fb_ids], yg.cf[fa_ids], q.extra)
        r["donusum"] = bilgi
        tol = float(p.extra.get("matchTolerance", TOL["periyodik"]))
        r["tolerans"] = f"{tol:g} x yüzün en kısa kenarı"
        sa, sb = yg.sz[fa_ids], yg.sz[fb_ids]
        dn = np.flatnonzero(sa != sb)
        r["dugum_sayisi_farkli"] = int(len(dn))
        same = np.flatnonzero(sa == sb)
        uzak = np.full(p.size, np.nan)
        sira = np.zeros(p.size, bool)
        for n in np.unique(sa[same]):
            k = same[sa[same] == n]
            ia = m.face_offsets[fa_ids[k]][:, None] + np.arange(n)[None, :]
            ib = m.face_offsets[fb_ids[k]][:, None] + ((-np.arange(n)) % n)[None, :]
            Pa = m.points[m.face_nodes[ia]]
            Pb = T(m.points[m.face_nodes[ib]].reshape(-1, 3)).reshape(len(k), n, 3)
            dd = np.linalg.norm(Pa - Pb, axis=2).max(1)
            lmin = yg.min_kenar[fa_ids[k]]
            with np.errstate(invalid="ignore", divide="ignore"):
                uzak[k] = dd / lmin
            # sıra hatası mı? (başka bir dairesel kaydırma / yönde eşleşiyor mu)
            badk = k[~(uzak[k] <= tol)]
            for kk in badk[:2000]:
                a = m.points[m.face_nodes[m.face_offsets[fa_ids[kk]]:m.face_offsets[fa_ids[kk] + 1]]]
                b = T(m.points[m.face_nodes[m.face_offsets[fb_ids[kk]]:m.face_offsets[fb_ids[kk] + 1]]])
                lm = yg.min_kenar[fa_ids[kk]]
                for bb in (b, b[::-1]):
                    for s in range(n):
                        if np.linalg.norm(a - np.roll(bb, s, 0), axis=1).max() <= tol * lm:
                            sira[kk] = True
        geo = np.flatnonzero(~(uzak <= tol) & ~sira & (sa == sb))
        r["sira_hatasi"] = int(sira.sum())
        r["geometrik_uyumsuz"] = int(len(geo))
        r["en_buyuk_uzaklik_kenar_orani"] = float(np.nanmax(uzak)) if np.isfinite(uzak).any() else None
        r["ornek_uyumsuz_yuz_a"] = fa_ids[np.concatenate([dn, np.flatnonzero(sira), geo])][:10].tolist()
        r["gecti"] = bool(len(dn) == 0 and not sira.any() and len(geo) == 0)
        rapor[key] = r
        # periyodik yüzlerde ortogonal olmama: komşu hücre merkezi dönüşümle bu tarafa
        ca = hm.merkez[m.owner[fa_ids]]
        cb = hm.merkez[m.owner[fb_ids]]
        for ids, here, there, TT in ((fa_ids, ca, cb, T), (fb_ids, cb, ca, Tinv)):
            dvec = TT(there) - here
            A = yg.A[ids]
            with np.errstate(invalid="ignore", divide="ignore"):
                cs = _dot(A, dvec) / (_norm(A) * _norm(dvec))
            no_ids.append(ids)
            no_vals.append(np.degrees(np.arccos(np.clip(cs, -1, 1))))
    return rapor, no_ids, no_vals


# ================================================================================================ BL yan yüzleri
def bl_yuzleri(mesh: PolyMesh, max_depth=12):
    """tools/bl_olcum.py sütun yürüyüşüyle (sıkı prizma ölçütü) duvar yamalarından BL hücrelerini tanır.
    Döndürür (yan yüzler, kapak yüzleri (iç), tanınan hücreler, yürüyüş özeti).  Yan yüz: tanınan hücrenin,
    alt halkada 2 ve üst halkada 2 düğümü olan dörtgen yüzü.  Kapak: tümü bir halkada olan yüz."""
    import bl_olcum
    m = mesh
    walls = [k for k, p in enumerate(m.patches) if "wall" in p.type.lower()]
    if not walls:
        e = np.zeros(0, np.int64)
        return e, e, e, {"duvar_yamasi": []}, {"hucre": e, "alt_kapak": e, "ust_kapak": e, "yuruyen": e,
                                                "seviye": e, "yuruyen_yama": e}
    faces = np.concatenate([np.arange(m.patches[k].start, m.patches[k].stop) for k in walls])
    yur = bl_olcum.sutun_yuru(m, faces, max_depth)
    NP = np.int64(m.n_points)
    cf_off, cf = m.cell_faces
    fo, fn = m.face_offsets, m.face_nodes
    side, cap, cells = [], [], []
    S = {"hucre": [], "alt_kapak": [], "ust_kapak": [], "yuruyen": [], "seviye": []}
    for lev in range(max_depth):
        w = np.flatnonzero(yur.depth > lev)
        if not len(w):
            break
        cl = yur.cells[lev, w]
        cells.append(cl)
        rpos, rw, _ = _ragged(yur.node_off, w)
        lo = np.sort(w[rw] * NP + yur.levels[lev][rpos])
        hi = np.sort(w[rw] * NP + yur.levels[lev + 1][rpos])
        p2, cw, _ = _ragged(cf_off, cl)
        F = cf[p2]
        npos, fe, fs = _ragged(fo, F)
        key = w[cw[fe]] * NP + fn[npos]

        def isin(sorted_keys, k):
            i = np.searchsorted(sorted_keys, k)
            i = np.minimum(i, len(sorted_keys) - 1)
            return sorted_keys[i] == k
        nlo = np.bincount(fe, isin(lo, key), len(F))
        nhi = np.bincount(fe, isin(hi, key), len(F))
        s = (fs == 4) & (nlo == 2) & (nhi == 2)
        c = (nlo == fs) | (nhi == fs)
        side.append(F[s])
        cap.append(F[c])
        a_ = np.full(len(w), -1, np.int64)
        u_ = np.full(len(w), -1, np.int64)
        lo_c = nlo == fs
        hi_c = nhi == fs
        a_[cw[lo_c]] = F[lo_c]
        u_[cw[hi_c]] = F[hi_c]
        S["hucre"].append(cl)
        S["alt_kapak"].append(a_)
        S["ust_kapak"].append(u_)
        S["yuruyen"].append(w)
        S["seviye"].append(np.full(len(w), lev, np.int64))
    cat = lambda L: np.unique(np.concatenate(L)) if L else np.zeros(0, np.int64)  # noqa: E731
    sutun = {k: (np.concatenate(v) if v else np.zeros(0, np.int64)) for k, v in S.items()}
    sutun["yuruyen_yama"] = m.face_patch[yur.faces]
    side, cap, cells = cat(side), cat(cap), cat(cells)
    cap = cap[cap < m.n_internal]
    hist = np.bincount(np.minimum(yur.depth, max_depth), minlength=max_depth + 1)
    oz = {"duvar_yamasi": [m.patches[k].name for k in walls], "duvar_yuzu": int(len(faces)),
          "derinlik_histogrami": {str(i) + ("+" if i == max_depth else ""): int(hist[i])
                                  for i in range(max_depth + 1)},
          "bl_hucre": int(len(cells)), "bl_yan_yuz": int(len(side)), "bl_kapak_yuz_ic": int(len(cap)),
          "not": "sıkı prizma ölçütü (tools/bl_olcum.py); tanınan hücre BL kökenini kanıtlamaz"}
    return side, cap, cells, oz, sutun


# ================================================================================================ eş-düzlemli parçalar
def _grup_duzlemi(mesh, yg, gid, faces, ng):
    """Gruplar (gid: yüz başına grup no, faces) için: grup normaline en büyük açı ve düğümlerin grup düzlemine
    en büyük uzaklığı / sqrt(grup alanı)."""
    A = yg.A[faces]
    am = yg.alan[faces]
    SA = _bsum(gid, A, ng)
    sam = np.bincount(gid, am, ng)
    with np.errstate(invalid="ignore", divide="ignore"):
        nG = SA / _norm(SA)[:, None]
        cG = _bsum(gid, am[:, None] * yg.cf[faces], ng) / sam[:, None]
        cs = _dot(A, nG[gid]) / am
    ang = np.degrees(np.arccos(np.clip(cs, -1, 1)))
    amax = np.full(ng, -np.inf)
    np.maximum.at(amax, gid, np.nan_to_num(ang, nan=180.0))
    pos, rid, _ = _ragged(mesh.face_offsets, faces)
    g2 = gid[rid]
    h = np.abs(_dot(mesh.points[mesh.face_nodes[pos]] - cG[g2], nG[g2]))
    hmax = np.full(ng, -np.inf)
    np.maximum.at(hmax, g2, np.nan_to_num(h, nan=np.inf))
    with np.errstate(invalid="ignore", divide="ignore"):
        hrel = hmax / np.sqrt(sam)
    return amax, hrel


def esduzlem(mesh: PolyMesh, yg: YuzGeometrisi, en_kotu=10):
    """(1) aynı iki hücre arasındaki yüz grupları; (2) aynı sahip hücre + aynı yama + ortak kenar + ikili
    eş-düzlemlilik ile bağlı sınır yüz grupları (bağlı bileşenler).  Grup, normallerin grup normaline açısı < esduzlem_aci ve düğüm uzaklığı/sqrt(alan) <
    esduzlem_mesafe ise 'eş-düzlemli' (bölünmüş bir düzlem yüz olarak tanınabilir)."""
    m = mesh
    out = {"tolerans": {"aci_derece": TOL["esduzlem_aci"], "mesafe_orani": TOL["esduzlem_mesafe"]}}
    ni, nc = m.n_internal, max(m.n_cells, 1)

    def ozet(gid, faces, ng, ad):
        if ng == 0:
            out[ad] = {"grup": 0, "yuz": 0, "esduzlemli_grup": 0, "esduzlemli_olmayan_grup": 0}
            return
        amax, hrel = _grup_duzlemi(m, yg, gid, faces, ng)
        es = (amax < TOL["esduzlem_aci"]) & (hrel < TOL["esduzlem_mesafe"])
        first = np.full(ng, -1, np.int64)
        np.maximum.at(first, gid, faces)
        out[ad] = {"grup": int(ng), "yuz": int(len(faces)), "esduzlemli_grup": int(es.sum()),
                   "esduzlemli_olmayan_grup": int((~es).sum()),
                   "grup_yuz_sayisi_histogrami": {str(int(k)): int(v) for k, v in
                                                  zip(*np.unique(np.bincount(gid, minlength=ng),
                                                                 return_counts=True))},
                   "aci_derece": dagilim(amax), "mesafe_orani": dagilim(hrel),
                   "esduzlemli_olmayan_ornek_yuz": first[~es][:en_kotu].tolist()}

    # (1) iç yüzler
    if ni:
        key = m.owner[:ni] * np.int64(nc) + m.neighbour
        u, inv, cnt = np.unique(key, return_inverse=True, return_counts=True)
        sel = np.flatnonzero(cnt[inv] > 1)
        gmap = -np.ones(len(u), np.int64)
        multi = np.flatnonzero(cnt > 1)
        gmap[multi] = np.arange(len(multi))
        ozet(gmap[inv[sel]], sel, len(multi), "ayni_hucre_cifti")
    else:
        ozet(None, None, 0, "ayni_hucre_cifti")
    # (2) sınır: aynı sahip + yama, ortak kenar
    edges, (eoff, efac) = m.boundary_edges
    fp = m.face_patch
    cnt = np.diff(eoff)
    two = np.flatnonzero(cnt == 2)
    f1, f2 = efac[eoff[two]], efac[eoff[two] + 1]
    link = (m.owner[f1] == m.owner[f2]) & (fp[f1] == fp[f2]) & (f1 != f2)
    f1, f2 = f1[link], f2[link]
    # yalnız ikili eş-düzlemli komşular bağlanır (köşeyi saran aynı hücre yüzleri bölünmüş yüz değildir)
    with np.errstate(invalid="ignore", divide="ignore"):
        ang = np.degrees(np.arccos(np.clip(_dot(yg.n[f1], yg.n[f2]), -1, 1)))
        sq = np.sqrt(np.minimum(yg.alan[f1], yg.alan[f2]))
        d12 = np.maximum(np.abs(_dot(yg.cf[f1] - yg.cf[f2], yg.n[f2])), np.abs(_dot(yg.cf[f2] - yg.cf[f1], yg.n[f1])))
        cop = (ang < TOL["esduzlem_aci"]) & (d12 / sq < TOL["esduzlem_mesafe"])
    out["sinir_komsu_ayni_hucre_yama_kenar"] = int(len(f1))
    f1, f2 = f1[cop], f2[cop]
    if len(f1):
        nodes = np.unique(np.concatenate([f1, f2]))
        lab = np.arange(len(nodes))
        i1, i2 = np.searchsorted(nodes, f1), np.searchsorted(nodes, f2)
        for _ in range(64):  # etiket yayılımı (bileşenler küçük)
            mn = np.minimum(lab[i1], lab[i2])
            new = lab.copy()
            np.minimum.at(new, i1, mn)
            np.minimum.at(new, i2, mn)
            new = new[new]
            if np.array_equal(new, lab):
                break
            lab = new
        uu, gid = np.unique(lab, return_inverse=True)
        ozet(gid, nodes, len(uu), "sinir_ayni_hucre_yama")
    else:
        ozet(None, None, 0, "sinir_ayni_hucre_yama")
    return out


# ================================================================================================ CAD hacmi
def _cad_hacim_kayit(path):
    """polyMesher_kayit.json içinde CAD hacmi (anahtar adında cad ve hacim/volume geçen sayı) ve ölçek."""
    try:
        with open(path) as fh:
            d = json.load(fh)
    except Exception:
        return None, None
    found = []

    def walk(o, k=""):
        if isinstance(o, dict):
            for kk, v in o.items():
                walk(v, kk)
        elif isinstance(o, list):
            for v in o:
                walk(v, k)
        elif isinstance(o, (int, float)) and not isinstance(o, bool):
            kl = k.lower()
            if "cad" in kl and ("hacim" in kl or "volume" in kl):
                found.append(float(o))
    walk(d)
    olcek = None
    try:
        olcek = float(d["birim"]["olcek"])
    except Exception:
        pass
    return (found[0] if found else None), olcek


# ================================================================================================ ana denetim
def _esik_parse(items):
    out = {}
    for it in items or []:
        if "=" not in it:
            raise SystemExit(f"eşik 'ad=değer' biçiminde olmalı: {it}")
        k, v = it.split("=", 1)
        k = k.strip()
        if k not in OLCULER or OLCULER[k][1] is None:
            raise SystemExit(f"bilinmeyen ya da yönsüz ölçü: {k} (seçenekler: "
                             f"{', '.join(n for n, d in OLCULER.items() if d[1])})")
        out.setdefault(k, []).append(float(v))
    return out


def denetle(mesh: PolyMesh, esikler=None, zorunlu=None, cad_hacim=None, bl_derinlik=12, en_kotu=10,
            oq=True, kimlik=None, sc_eps=None, bolge=None, halka_sayisi=3):
    """Ana giriş: rapor dict'i (JSON'a hazır) döndürür.  esikler / zorunlu: {ölçü: [değer, ...]}.
    cad_hacim: mesh biriminde CAD hacmi (verilirse toplam hacim karşılaştırılır).
    bolge: bölge süzgeci (tools/bl_arayuz.bolge_coz metni veya dict); verilirse bütün ölçülerde 'bolge' grubu.
    halka_sayisi: BL arayüzünün arkasında etiketlenen çekirdek halkası sayısı.
    sc_eps: korumalı hacim oranı eşiği (mutlak, mesh biriminde hacim); None -> 1e-12 * (sınır kutusu köşegeni)^3."""
    T0 = time.time()
    sure = {}
    m = mesh
    esikler = esikler or {}
    zorunlu = zorunlu or {}
    rap = {"surum": SURUM, "vaka": kimlik or {"kaynak": m.source},
           "sayilar": {"nokta": m.n_points, "yuz": m.n_faces, "ic_yuz": m.n_internal, "hucre": m.n_cells,
                       "sinir_yuz": m.n_faces - m.n_internal,
                       "yuz_dugum_histogrami": {str(int(k)): int(v) for k, v in
                                                zip(*np.unique(m.face_sizes, return_counts=True))},
                       "hucre_yuz_histogrami": {str(int(k)): int(v) for k, v in
                                                zip(*np.unique(m.cell_n_faces, return_counts=True))}},
           "toleranslar": dict(TOL),
           "not": ["Sıfır sapma (ör. üçgen yüzlerde düzlemsellik 0) geçerliliği KANITLAMAZ: üçgen her zaman "
                   "düzlemdir; dejenere / ters üçgen yine de hatalı olabilir.",
                   "Düzlemsellik ölçüleri bu projenin kendi tanımlarıdır; herhangi bir ticari aracın iç "
                   "metriğiyle denklik iddia edilmez."]}
    sert = {}
    t = time.time()
    topo = topoloji(m)
    sure["topoloji"] = time.time() - t
    for k in ("aralik", "yuz_dugum_sayisi", "sahip_komsu", "yama_duzeni", "hucre_yuz_sayisi"):
        sert[k] = topo[k]
    rap["bilgi"] = {k: topo[k] for k in ("kullanilmayan_nokta", "ust_ucgen_sira", "coklu_yuz")}
    if not topo["aralik"]["gecti"]:
        rap["sert"] = sert
        rap["sonuc"] = {"gecti": False, "basarisiz": ["aralik"], "sure_s": time.time() - T0}
        return rap
    t = time.time()
    yg = YuzGeometrisi(m)
    sure["yuz_geometrisi"] = time.time() - t
    tek = np.flatnonzero(yg.tekrarli)
    sert["tekrarli_dugum"] = {"gecti": len(tek) == 0, "sayi": int(len(tek)), "ornek": tek[:10].tolist(),
                              "aciklama": "bir yüzde aynı düğüm indisi iki kez"}
    sz0 = np.flatnonzero(yg.sifir_alan)
    sert["sifir_alan"] = {"gecti": len(sz0) == 0, "sayi": int(len(sz0)), "ornek": sz0[:10].tolist(),
                          "aciklama": f"|A| <= {TOL['sifir_alan']:g} (çevre/n)^2"}
    t = time.time()
    import mesh_denetim
    dup = mesh_denetim.yinelenen_yuzler(m)
    sert["yinelenen_yuz"] = {"gecti": len(dup) == 0, "sayi": len(dup), "ornek": dup[:10],
                             "aciklama": "aynı düğüm kümesine sahip iki yüz"}
    bc, bd = kenar_denetimi(m)
    sert["kenar_kapali"] = {"gecti": len(bc) == 0, "sayi": int(len(bc)), "ornek": bc[:10].tolist(),
                            "aciklama": "hücrenin her kenarı tam iki kez kullanılır"}
    sert["kenar_yon"] = {"gecti": len(bd) == 0, "sayi": int(len(bd)), "ornek": bd[:10].tolist(),
                         "aciklama": "yüzler dışa yönlendirildiğinde her kenar iki zıt yönde (yüz yönü tutarlı)"}
    sure["kenar_denetimi"] = time.time() - t
    t = time.time()
    hm = HucreOlculeri(m, yg)
    sure["hucre_olculeri"] = time.time() - t
    acik = np.flatnonzero(~(hm.kapalilik <= TOL["kapalilik"]))
    sert["alan_kapali"] = {"gecti": len(acik) == 0, "sayi": int(len(acik)), "ornek": acik[:10].tolist(),
                           "en_buyuk": float(np.nanmax(hm.kapalilik)) if m.n_cells else 0.0,
                           "aciklama": f"|sum A_dis| / sum |A| <= {TOL['kapalilik']:g}"}
    S15 = hm.toplam_alan ** 1.5
    with np.errstate(invalid="ignore", divide="ignore"):
        negd = np.flatnonzero(~(hm.hacim / S15 > TOL["hacim"]))
        negf = np.flatnonzero(~(hm.hacim_yelpaze / S15 > TOL["hacim"]))
    sert["hacim_pozitif"] = {"gecti": len(negd) == 0 and len(negf) == 0,
                             "diverjans_pozitif_olmayan": int(len(negd)),
                             "yelpaze_pozitif_olmayan": int(len(negf)),
                             "ornek": np.unique(np.concatenate([negd, negf]))[:10].tolist(),
                             "aciklama": f"V / S^1.5 > {TOL['hacim']:g} (S = hücre toplam yüz alanı), "
                                         "iki yöntemle de"}
    # yön (geometrik) bilgisi
    rap["bilgi"]["negatif_yuz_piramidi"] = {
        "yuz_tarafi": hm.neg_piramit_yuz, "hucre": int(len(hm.neg_piramit_hucre)),
        "ornek_hucre": hm.neg_piramit_hucre[:10].tolist(),
        "aciklama": "(c_f - C).A_dis <= 0: yüz, tahmini hücre merkezinden bakıldığında dışa bakmıyor "
                    "(OpenFOAM face pyramids); topolojik yön tutarlılığı kenar_yon'dadır"}
    neg_tet = np.flatnonzero(hm.alt_tet_orani <= 0)
    rap["bilgi"]["ters_alt_tet_hucre"] = {"sayi": int(len(neg_tet)), "ornek": neg_tet[:10].tolist(),
                                          "aciklama": "en az bir alt-tet (C, c_f, p_i, p_i+1) hacmi <= 0"}
    # hacimler
    vol = {"toplam_diverjans": float(np.sum(hm.hacim)), "toplam_yelpaze": float(np.sum(hm.hacim_yelpaze)),
           "min": float(np.min(hm.hacim)) if m.n_cells else None,
           "max": float(np.max(hm.hacim)) if m.n_cells else None,
           "min_yelpaze": float(np.min(hm.hacim_yelpaze)) if m.n_cells else None,
           "yontem_farki_max_bagil": float(np.nanmax(np.abs(hm.hacim - hm.hacim_yelpaze) /
                                                     np.maximum(np.abs(hm.hacim), 1e-300))) if m.n_cells else 0}
    if cad_hacim:
        vol["cad_hacmi"] = float(cad_hacim)
        vol["mesh_cad_bagil_fark"] = float(vol["toplam_diverjans"] / cad_hacim - 1.0)
    rap["hacim"] = vol
    # periyodik
    t = time.time()
    per, no_ids, no_vals = periyodik(m, yg, hm)
    sure["periyodik"] = time.time() - t
    if per:
        sert["periyodik"] = {"gecti": all(v["gecti"] for v in per.values()), "ciftler": per,
                             "aciklama": "yüz i <-> yüz i, aynı düğüm sayısı, a_k ~ T(b_(-k mod n))"}
    # ortogonal olmama
    ni = m.n_internal
    d = hm.merkez[m.neighbour] - hm.merkez[m.owner[:ni]]
    A = yg.A[:ni]
    with np.errstate(invalid="ignore", divide="ignore"):
        cs = _dot(A, d) / (_norm(A) * _norm(d))
    nonorth = np.full(m.n_faces, np.nan)
    nonorth[:ni] = np.degrees(np.arccos(np.clip(cs, -1, 1)))
    for ids, v in zip(no_ids, no_vals):
        nonorth[ids] = v
    # BL
    t = time.time()
    side, cap, blc, bloz, sutun = bl_yuzleri(m, bl_derinlik)
    sure["bl_tanima"] = time.time() - t
    rap["bl"] = bloz
    # ortogonal kalite (pmgui/quality_fluent.py)
    oqv = None
    if oq:
        t = time.time()
        from pmgui.quality_geometry import QualityGeometry
        from pmgui.quality_fluent import OrthogonalQualityEvaluator
        g = QualityGeometry(m)
        oqv = OrthogonalQualityEvaluator(g.mesh, g).orthogonal_quality()
        sure["ortogonal_kalite"] = time.time() - t
        rap["ortogonal_kalite_tanimi"] = {
            "kaynak": "pmgui/quality_fluent.py OrthogonalQualityEvaluator (Fluent User's Guide 6.2.2 tanımı)",
            "yon": "büyük iyi; aralık -1..1; hücre başına",
            "kapsam": "her hücrenin bütün yüzleri; sınır yüzlerinde yalnız yüz vektörü terimi; periyodik yüzlerde "
                      "dönüştürülmüş komşu merkezi; tet/prizma/piramit için min(ortogonallik, 1 - çarpıklık)",
            "merkez": "hacim merkezi (piramit ayrışımı)"}
    # eş-düzlemli parçalar
    t = time.time()
    rap["esduzlem"] = esduzlem(m, yg, en_kotu)
    sure["esduzlem"] = time.time() - t
    # ---------------------------------------------------------------- hacim geçişi
    t = time.time()
    diag = float(np.linalg.norm(m.points.max(0) - m.points.min(0))) if m.n_points else 1.0
    eps = float(sc_eps) if sc_eps is not None else 1e-12 * diag ** 3
    Vc = hm.hacim_yelpaze
    hg = hacim_gecisi(m.owner[:ni], m.neighbour, Vc, m.n_cells, eps)
    bm = np.zeros(m.n_cells, bool)
    bm[blc] = True
    tip = bm[m.owner[:ni]].astype(int) + bm[m.neighbour].astype(int)
    cift = {"bl-bl": np.flatnonzero(tip == 2), "bl-cekirdek": np.flatnonzero(tip == 1),
            "cekirdek-cekirdek": np.flatnonzero(tip == 0)}
    heq = esdeger_tet_kenari(Vc)
    SCd = np.where(hg["komsu_yok"], np.nan, hg["SC"])
    SCgd = np.where(hg["yalniz_sinir"], np.nan, hg["SC_korumali"])
    hcell = {"tum": np.arange(m.n_cells), "bl": np.flatnonzero(bm), "cekirdek": np.flatnonzero(~bm)}
    import bl_arayuz
    bolge = bl_arayuz.bolge_coz(bolge)
    if bolge:
        c_in = bl_arayuz.bolge_icinde(bolge, hm.merkez)
        f_in = bl_arayuz.bolge_icinde(bolge, yg.cf)
        hcell["bolge"] = np.flatnonzero(c_in)
        hcell["bolge_bl"] = np.flatnonzero(c_in & bm)
        hcell["bolge_cekirdek"] = np.flatnonzero(c_in & ~bm)
        rap["bolge"] = {**bolge, "hucre": int(c_in.sum()), "yuz": int(f_in.sum()),
                        "kural": "hücre: hacim merkezi bölgede; yüz: yüz merkezi bölgede; mesh biriminde"}
    Rthr = sorted(set(OLCULER["hacim_orani_R"][2]) | set(esikler.get("hacim_orani_R", [])))
    gecis = {
        "hacim_tanimi": "V_c = 1/3 sum_f s_f A_f.(c_f - r_c), c_f işaretli ağırlıklı yüz merkezi, r_c = yüz "
                        "merkezlerinin ortalaması (= hacim_yelpaze)",
        "komsu_tanimi": "yüz paylaşan hücreler (iç yüzler); sınır ve periyodik yüzler atlanır; aynı çift arasındaki "
                        "birden çok yüz aynı R'yi tekrarlar",
        "eps": eps, "eps_kaynak": "argüman" if sc_eps is not None else "1e-12 * (sınır kutusu köşegeni)^3",
        "esik_kurali": "eşik sayımı R > eşik (eşitlik sayılmaz); R >= 1 tanım gereği",
        "komsu_yok": int(hg["komsu_yok"].sum()), "yalniz_sinir": int(hg["yalniz_sinir"].sum()),
        "gecersiz_komsu": int(hg["gecersiz_komsu"].sum()),
        "tanimsiz_yuz_V_pozitif_degil": int(np.count_nonzero(~np.isfinite(hg["R"]))),
        "hacim": {g: {"min": float(Vc[ids].min()) if len(ids) else None,
                      "max": float(Vc[ids].max()) if len(ids) else None, "n": int(len(ids))}
                  for g, ids in hcell.items()},
        "SC": {g: _yuzdelik(SCd[ids], ids, en_kotu) for g, ids in hcell.items()},
        "SC_korumali": {g: _yuzdelik(SCgd[ids], ids, en_kotu) for g, ids in hcell.items()},
        "SC_kup_koku": {g: _yuzdelik(np.cbrt(SCd[ids]), ids, 0) for g, ids in hcell.items()},
        "h_esdeger": {g: _yuzdelik(heq[ids], ids, 0) for g, ids in hcell.items()},
        "R": {}, "yuz_cifti_sayisi": {k: int(len(v)) for k, v in cift.items()},
        "not": ["SC^(1/3) eşdeğer hacim tabanlı uzunluk oranıdır, gerçek kenar oranı değildir.",
                "h_eq = (6 sqrt2 V)^(1/3) eşdeğer düzgün tet kenarıdır, genel çokyüzlünün gerçek kenarı değildir.",
                "Komşusu olmayan hücre uyumluluk için SC = 0 döndürür; mükemmel geçiş SAYILMAZ, ayrı sayılır.",
                "Korumalı ölçünün eps değeri birim bağımlıdır; evrensel sabit değildir."]}
    if bolge:
        cift.update({"bolge:" + k: v[f_in[v]] for k, v in list(cift.items())})
    for k, ids in list(cift.items()) + [("tum", np.arange(ni))] + ([("bolge", np.flatnonzero(f_in[:ni]))] if bolge else []):
        d = _yuzdelik(hg["R"][ids], ids, en_kotu)
        d["esik_ustu"] = {_k(x): esik_sayisi(hg["R"][ids], B, x) for x in Rthr}
        gecis["R"][k] = d
    rap["hacim_gecisi"] = gecis
    rap["bl_arayuz"] = bl_arayuz.analiz(m, yg, hm, Vc, sutun, bolge, halka_sayisi, en_kotu)
    hdif = hm.hacim_tanim_farki
    bukuk = np.zeros(m.n_cells, bool)
    wf = np.flatnonzero(yg.duzlem_b > 1e-9)
    bukuk[m.owner[wf]] = True
    bukuk[m.neighbour[wf[wf < ni]]] = True
    rap["hacim"]["tanim_farki"] = {
        "aciklama": "|V_c0 - V_cf| / |V_cf| (yüz merkezi: köşe ortalaması c0 / işaretli ağırlıklı c_f; aynı A_f)",
        "max_tum": float(np.nanmax(hdif)) if m.n_cells else 0.0,
        "max_bukuk_yuzlu_hucre": float(np.nanmax(hdif[bukuk])) if bukuk.any() else 0.0,
        "max_duz_yuzlu_hucre": float(np.nanmax(hdif[~bukuk])) if (~bukuk).any() else 0.0,
        "bukuk_yuzlu_hucre": int(bukuk.sum()), "bukuk_esigi": "duzlem_b > 1e-9",
        "en_kotu": dagilim(hdif, None, B, en_kotu).get("en_kotu", [])}
    sure["hacim_gecisi"] = time.time() - t
    # ---------------------------------------------------------------- ölçü dağılımları (gruplara ayrılmış)
    t = time.time()
    nf = m.n_faces
    gruplar = {"tum": np.arange(nf), "ic": np.arange(ni)}
    if len(side):
        gruplar["bl_yan"] = side
    if len(cap):
        gruplar["bl_kapak"] = cap
    blmask = np.zeros(nf, bool)
    blmask[side] = True
    blmask[cap] = True
    gruplar["ic_bl_disi"] = np.flatnonzero(~blmask[:ni])
    for p in m.patches:
        gruplar["sinir:" + p.name] = np.arange(p.start, p.stop)
    if bolge:
        gruplar["bolge"] = np.flatnonzero(f_in)
    yuzv = {"alan": yg.alan, "alan_yelpaze": yg.alan_yelpaze, "duzlem_a": yg.duzlem_a, "duzlem_b": yg.duzlem_b,
            "duzlem_c_derece": yg.duzlem_c, "duzlem_d_derece": yg.duzlem_d,
            "duzlem_d_max_derece": yg.duzlem_d_max, "kenar_orani": yg.kenar_orani,
            "ic_aci_max_derece": yg.ic_aci_max, "icbukey_aci_derece": yg.icbukey_aci,
            "ortogonal_olmama_derece": nonorth,
            "hacim_orani_R": np.concatenate([hg["R"], np.full(nf - ni, np.nan)])}
    hucv = {"hacim": hm.hacim, "hacim_yelpaze": hm.hacim_yelpaze, "kapalilik": hm.kapalilik,
            "yuz_alan_orani_hucre": hm.yuz_alan_orani_hucre, "yuz_alan_orani_enbuyuk": hm.yuz_alan_orani_enbuyuk,
            "alt_tet_orani": hm.alt_tet_orani, "hacim_c0": hm.hacim_c0, "hacim_tanim_farki": hm.hacim_tanim_farki,
            "hacim_gecis_SC": SCd, "hacim_gecis_SC_korumali": SCgd, "SC_kup_koku": np.cbrt(SCd), "h_esdeger": heq}
    if oqv is not None:
        hucv["ortogonal_kalite"] = oqv
    hgrup = {"tum": np.arange(m.n_cells)}
    if len(blc):
        bm = np.zeros(m.n_cells, bool)
        bm[blc] = True
        hgrup["bl"] = blc
        hgrup["bl_disi"] = np.flatnonzero(~bm)
    if bolge:
        hgrup["bolge"] = np.flatnonzero(c_in)
    olc = {}
    zor_sonuc = {}
    for ad, (tur, yon, varsay, birim, acik) in OLCULER.items():
        v = yuzv.get(ad) if tur == "yuz" else hucv.get(ad)
        if v is None:
            continue
        thr = sorted(set(varsay) | set(esikler.get(ad, [])) | set(zorunlu.get(ad, [])))
        gg = gruplar if tur == "yuz" else hgrup
        if ad == "hacim_orani_R":
            gg = {"ic": np.arange(ni), **{"cift:" + k: v for k, v in cift.items()}}
            if bolge:
                gg["bolge"] = np.flatnonzero(f_in[:ni])
        e = {"tur": tur, "yon": yon or "-", "birim": birim, "tanim": acik, "esikler": thr, "gruplar": {}}
        for gad, ids in gg.items():
            vv = v[ids]
            if not np.isfinite(vv).any() and gad != "tum":
                continue
            gd = dagilim(vv, ids, yon, en_kotu)
            if yon:
                gd["esik_ustu"] = {_k(x): esik_sayisi(vv, yon, x) for x in thr}
            e["gruplar"][gad] = gd
        olc[ad] = e
        for x in zorunlu.get(ad, []):
            n_ = esik_sayisi(v, yon, x)
            zor_sonuc[f"{ad}={_k(x)}"] = {"gecti": n_ == 0, "sayi": n_,
                                        "kural": ("değer > eşik" if yon == B else "değer < eşik") + " tetikler"}
    rap["olculer"] = olc
    # yüz sayımları (bilgi)
    fsum = {}
    for gad, ids in gruplar.items():
        fsum[gad] = {"yuz": int(len(ids)), "icbukey": int(yg.icbukey[ids].sum()),
                     "icbukey_10_derece_ustu": int(np.count_nonzero(yg.icbukey_aci[ids] > 10.0)),
                     "ters_yelpaze_ucgenli": int(yg.ters_yelpaze[ids].sum()),
                     "dogrusal_koseli": int(np.count_nonzero(yg.dogrusal_kose[ids])),
                     "sifir_kenarli": int(yg.sifir_kenar[ids].sum()),
                     "kucuk_alan_hucreye_gore": 0,
                     "ucgen": int(np.count_nonzero(yg.sz[ids] == 3)),
                     "dortgen": int(np.count_nonzero(yg.sz[ids] == 4)),
                     "cokgen": int(np.count_nonzero(yg.sz[ids] > 4))}
    # hücreye göre çok küçük yüzler
    with np.errstate(invalid="ignore", divide="ignore"):
        rel = yg.alan / np.minimum(hm.toplam_alan[m.owner], np.concatenate(
            [hm.toplam_alan[m.neighbour], np.full(nf - ni, np.inf)]))
    tiny = rel < TOL["kucuk_alan"]
    for gad, ids in gruplar.items():
        fsum[gad]["kucuk_alan_hucreye_gore"] = int(tiny[ids].sum())
    rap["yuz_sayimlari"] = fsum
    fo_ = yg.duzlem_a_openfoam
    rap["capraz_openfoam"] = {
        "aciklama": "OpenFOAM v1912 checkMesh karşılaştırması için: faceFlatness = |A| / sum |t_i| (merkez işaretsiz "
                    "|t0_i| ağırlıklı, üçgenler 1).  Kendi duzlem_a ölçümüz işaretli merkezi kullanır; fark yalnız "
                    "yelpaze üçgeni ters dönen (yıldız olmayan) bükülmüş yüzlerde.",
        "duzlem_a_min": float(np.nanmin(fo_)) if nf else None, "duzlem_a_ortalama": float(np.nanmean(fo_)) if nf else None,
        "duzlem_a_0_8_alti": int(np.count_nonzero(fo_ < 0.8)),
        "icbukey_10_derece_ustu": int(np.count_nonzero(yg.icbukey_aci > 10.0)),
        "icbukey_aci_max": float(np.nanmax(yg.icbukey_aci)) if nf else None,
        "ortogonal_olmama_max": float(np.nanmax(nonorth)) if np.isfinite(nonorth).any() else None,
        "ortogonal_olmama_ortalama": float(np.nanmean(nonorth)) if np.isfinite(nonorth).any() else None,
        "ortogonal_olmama_acos_ortalama_cos": float(np.degrees(np.arccos(np.nanmean(np.cos(np.radians(nonorth))))))
        if np.isfinite(nonorth).any() else None,
        "min_hacim": float(np.min(hm.hacim)) if m.n_cells else None,
        "toplam_hacim": float(np.sum(hm.hacim)), "coklu_yuz_hucre_cifti": rap["bilgi"]["coklu_yuz"]["hucre_cifti"]}
    sure["dagilimlar"] = time.time() - t
    rap["sert"] = sert
    if zor_sonuc:
        rap["zorunlu"] = zor_sonuc
    bas = [k for k, v in sert.items() if not v["gecti"]] + [k for k, v in zor_sonuc.items() if not v["gecti"]]
    sure["toplam"] = time.time() - T0
    rap["sure_s"] = sure
    rap["sonuc"] = {"gecti": not bas, "basarisiz": bas}
    return rap


# ================================================================================================ çıktı
def _f(x, nd=4):
    if x is None:
        return "-"
    if isinstance(x, (int, np.integer)):
        return str(int(x))
    if not np.isfinite(x):
        return str(x)
    if x == 0:
        return "0"
    a = abs(x)
    if a >= 1e5 or a < 1e-3:
        return f"{x:.{nd - 1}e}"
    return f"{x:.{nd}g}"


def markdown(rap, baslik=None):
    L = []
    v = rap.get("vaka", {})
    L.append(f"# Poly mesh denetimi: {baslik or v.get('ad') or v.get('kaynak', '')}\n")
    L.append(f"Sürüm `{rap['surum']}`; sonuç: **{'GEÇTİ' if rap['sonuc']['gecti'] else 'BAŞARISIZ'}**"
             + (f" (başarısız: {', '.join(rap['sonuc']['basarisiz'])})" if rap['sonuc']['basarisiz'] else ""))
    if "parmak_izi" in v:
        L.append(f"\nMesh parmak izi: `{v['parmak_izi'][:16]}…`")
    s = rap["sayilar"]
    L.append(f"\n| nokta | yüz | iç yüz | sınır yüz | hücre |\n|---|---|---|---|---|\n"
             f"| {s['nokta']} | {s['yuz']} | {s['ic_yuz']} | {s['sinir_yuz']} | {s['hucre']} |")
    L.append("\n## Sert denetimler\n\n| denetim | sonuç | sayı | açıklama |\n|---|---|---|---|")
    for k, d in rap.get("sert", {}).items():
        n = d.get("sayi", "")
        if k == "hacim_pozitif":
            n = f"div {d['diverjans_pozitif_olmayan']} / yelpaze {d['yelpaze_pozitif_olmayan']}"
        if k == "sahip_komsu":
            n = f"aynı {d['ayni_hucre']} / owner>nei {d['sahip_buyuk']}"
        if k == "periyodik":
            n = "; ".join(f"{kk}: {'tamam' if c['gecti'] else c.get('hata', 'uyumsuz')}"
                          for kk, c in d["ciftler"].items())
        L.append(f"| {k} | {'geçti' if d['gecti'] else '**BAŞARISIZ**'} | {n} | {d.get('aciklama', '')} |")
    for k, d in rap.get("zorunlu", {}).items():
        L.append(f"| zorunlu {k} | {'geçti' if d['gecti'] else '**BAŞARISIZ**'} | {d['sayi']} | {d['kural']} |")
    b = rap.get("bilgi", {})
    if b:
        L.append("\n## Bilgi\n")
        c = b.get("coklu_yuz", {})
        L.append(f"- Aynı iki hücre arasında birden çok yüz: {c.get('hucre_cifti', 0)} hücre çifti, "
                 f"{c.get('yuz', 0)} yüz (dağılım {c.get('yuz_sayisi_histogrami', {})}).")
        L.append(f"- Kullanılmayan nokta: {b['kullanilmayan_nokta']['sayi']}; upper-triangular sıra bozukluğu: "
                 f"{b['ust_ucgen_sira']['bozuk_ardisik']}.")
        if "negatif_yuz_piramidi" in b:
            L.append(f"- Negatif yüz piramidi: {b['negatif_yuz_piramidi']['yuz_tarafi']} yüz tarafı, "
                     f"{b['negatif_yuz_piramidi']['hucre']} hücre; ters alt-tet içeren hücre: "
                     f"{b['ters_alt_tet_hucre']['sayi']}.")
    if "hacim" in rap:
        h = rap["hacim"]
        L.append(f"\n## Hacim\n\n- Toplam (diverjans) {_f(h['toplam_diverjans'], 10)}, toplam (yelpaze) "
                 f"{_f(h['toplam_yelpaze'], 10)}; min {_f(h['min'])}, max {_f(h['max'])}; iki yöntemin en büyük "
                 f"bağıl farkı {_f(h['yontem_farki_max_bagil'])}.")
        if "cad_hacmi" in h:
            L.append(f"- CAD hacmi {_f(h['cad_hacmi'], 10)}; mesh/CAD - 1 = {_f(h['mesh_cad_bagil_fark'])}.")
    if rap.get("bl"):
        bl = rap["bl"]
        L.append(f"\n## BL tanıma\n\nDuvar yamaları: {', '.join(bl.get('duvar_yamasi', [])) or '-'}; BL hücre "
                 f"{bl.get('bl_hucre', 0)}, BL yan yüz {bl.get('bl_yan_yuz', 0)}, iç kapak yüz "
                 f"{bl.get('bl_kapak_yuz_ic', 0)}; derinlik histogramı {bl.get('derinlik_histogrami', {})}.")
    if "olculer" in rap:
        L.append("\n## Ölçüler\n\nYön: `buyuk_kotu` = büyük değer kötü (eşik: değer > eşik sayılır); "
                 "`kucuk_kotu` = küçük değer kötü (değer < eşik sayılır).  Eşitlik tetiklemez.")
        L.append("\n> " + rap["not"][0] + "\n>\n> " + rap["not"][1])
        for ad, e in rap["olculer"].items():
            L.append(f"\n### {ad}\n\n{e['tanim']} — yön `{e['yon']}`, birim {e['birim']}\n")
            thr = e.get("esikler", [])
            hdr = "| grup | n | tanımsız | min | P1 | P5 | P50 | P95 | P99 | max |" + "".join(
                f" {('>' if e['yon'] == B else '<')}{x:g} |" for x in thr)
            L.append(hdr)
            L.append("|" + "---|" * (10 + len(thr)))
            for g, d in e["gruplar"].items():
                row = f"| {g} | {d['n']} | {d['n_tanimsiz']} | " + " | ".join(
                    _f(d.get(k)) for k in ("min", "p1", "p5", "p50", "p95", "p99", "max")) + " |"
                row += "".join(f" {d['esik_ustu'][_k(x)]} |" for x in thr) if e["yon"] != "-" else ""
                L.append(row)
            ek = e["gruplar"].get("tum", {}).get("en_kotu")
            if ek:
                L.append(f"\nEn kötü (tümü, kimlik:değer): " + ", ".join(f"{i}:{_f(x)}" for i, x in ek[:5]))
    if "yuz_sayimlari" in rap:
        L.append("\n## Yüz sayımları\n\n| grup | yüz | üçgen | dörtgen | çokgen | içbükey | içbükey>10° | "
                 "ters yelpaze üçgenli | doğrusal köşeli | sıfır kenarlı | çok küçük alan |\n|" + "---|" * 11)
        for g, d in rap["yuz_sayimlari"].items():
            L.append(f"| {g} | {d['yuz']} | {d['ucgen']} | {d['dortgen']} | {d['cokgen']} | {d['icbukey']} | "
                     f"{d['icbukey_10_derece_ustu']} | {d['ters_yelpaze_ucgenli']} | {d['dogrusal_koseli']} | "
                     f"{d['sifir_kenarli']} | {d['kucuk_alan_hucreye_gore']} |")
    if "hacim_gecisi" in rap:
        L.append(hacim_gecisi_md(rap))
    if "bl_arayuz" in rap:
        import bl_arayuz
        L.append(bl_arayuz.markdown(rap["bl_arayuz"]))
    if "esduzlem" in rap:
        L.append("\n## Eş-düzlemli parçalar\n\n| küme | grup | yüz | eş-düzlemli | eş-düzlemli değil | "
                 "max açı (°) | max mesafe oranı |\n|---|---|---|---|---|---|---|")
        for k in ("ayni_hucre_cifti", "sinir_ayni_hucre_yama"):
            d = rap["esduzlem"][k]
            L.append(f"| {k} | {d['grup']} | {d['yuz']} | {d['esduzlemli_grup']} | {d['esduzlemli_olmayan_grup']} | "
                     f"{_f(d.get('aci_derece', {}).get('max'))} | {_f(d.get('mesafe_orani', {}).get('max'))} |")
        t = rap["esduzlem"]["tolerans"]
        L.append(f"\nTolerans: açı < {t['aci_derece']}°, mesafe/sqrt(alan) < {t['mesafe_orani']:g}.")
    if "periyodik" in rap.get("sert", {}):
        L.append("\n## Periyodik çiftler\n")
        for k, c in rap["sert"]["periyodik"]["ciftler"].items():
            L.append(f"- {k}: {c['yuz_a']}/{c['yuz_b']} yüz; " + (
                c.get("hata") or f"düğüm sayısı farklı {c['dugum_sayisi_farkli']}, sıra hatası {c['sira_hatasi']}, "
                f"geometrik uyumsuz {c['geometrik_uyumsuz']}, en büyük uzaklık/en kısa kenar "
                f"{_f(c['en_buyuk_uzaklik_kenar_orani'])}; dönüşüm {json.dumps(c['donusum'])}"))
    if "sure_s" in rap:
        L.append("\n## Süre (s)\n\n" + ", ".join(f"{k} {v:.2f}" for k, v in rap["sure_s"].items()))
    return "\n".join(L) + "\n"


def hacim_gecisi_md(rap):
    g = rap["hacim_gecisi"]
    L = ["\n## Hacim geçişi (komşu hacim oranı)\n",
         f"{g['hacim_tanimi']}.  Komşu: {g['komsu_tanimi']}.  {g['esik_kurali']}.  Korumalı ölçü eps = "
         f"{g['eps']:.6g} ({g['eps_kaynak']}).\n",
         f"- Karşılaştırılabilir komşusu olmayan hücre ('komşu yok'): {g['komsu_yok']} (yalnız sınır yüzlü "
         f"{g['yalniz_sinir']}, komşuları geçersiz {g['gecersiz_komsu']}); V <= 0 nedeniyle tanımsız iç yüz: "
         f"{g['tanimsiz_yuz_V_pozitif_degil']}.",
         "- " + " ".join(g["not"][:2])]
    td = rap.get("hacim", {}).get("tanim_farki")
    if td:
        L.append(f"- İki yüz merkezi tanımıyla hacim (|V_c0 - V_cf|/|V_cf|): en büyük {_f(td['max_tum'])}; "
                 f"bükülmüş yüzlü hücrelerde ({td['bukuk_yuzlu_hucre']}) {_f(td['max_bukuk_yuzlu_hucre'])}, düz "
                 f"yüzlü hücrelerde {_f(td['max_duz_yuzlu_hucre'])}.")
    L.append("\n| hücre grubu | n | V_min | V_max | SC P50 | P90 | P99 | P99.9 | max SC | max SC^(1/3) | "
             "h_eq min | h_eq max | en kötü hücreler (id:SC) |\n|" + "---|" * 13)
    for k, h in g["hacim"].items():
        s = g["SC"][k]
        c = g["SC_kup_koku"][k]
        he = g["h_esdeger"][k]
        L.append(f"| {k} | {h['n']} | {_f(h['min'])} | {_f(h['max'])} | {_f(s.get('p50'))} | {_f(s.get('p90'))} | "
                 f"{_f(s.get('p99'))} | {_f(s.get('p99_9'))} | {_f(s.get('max'))} | {_f(c.get('max'))} | "
                 f"{_f(he.get('min'))} | {_f(he.get('max'))} | "
                 + ", ".join(f"{i}:{_f(x)}" for i, x in s.get("en_kotu", [])[:5]) + " |")
    thr = list(next(iter(g["R"].values()))["esik_ustu"]) if g["R"] else []
    L.append("\n| yüz çifti | yüz | R P50 | P90 | P99 | P99.9 | max R |" + "".join(f" >{float(x):g} |" for x in thr)
             + " en kötü yüzler (id:R) |\n|" + "---|" * (8 + len(thr)))
    for k, d in g["R"].items():
        L.append(f"| {k} | {d['n']} | {_f(d.get('p50'))} | {_f(d.get('p90'))} | {_f(d.get('p99'))} | "
                 f"{_f(d.get('p99_9'))} | {_f(d.get('max'))} |" + "".join(f" {d['esik_ustu'][x]} |" for x in thr)
                 + " " + ", ".join(f"{i}:{_f(x)}" for i, x in d.get("en_kotu", [])[:5]) + " |")
    return "\n".join(L)


def _jsonable(o):
    if isinstance(o, dict):
        return {str(k): _jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_jsonable(v) for v in o]
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating, float)):
        x = float(o)
        return x if math.isfinite(x) else str(x)
    if isinstance(o, np.bool_):
        return bool(o)
    if isinstance(o, np.ndarray):
        return _jsonable(o.tolist())
    return o


def vaka_oku(path):
    if str(path).lower().endswith(".h5"):
        import referans_hacim_gecisi as rh
        from pmgui.meshio_poly import file_sha256
        m, info = rh.oku(path)
        return m, {"ad": os.path.basename(path), "dosya": os.path.abspath(path), "sha256": file_sha256(path),
                   "okuma": info}
    d = resolve_polymesh_dir(path)
    m = read_openfoam_polymesh(d)
    from pmgui.meshio_poly import mesh_fingerprint
    kim = {"ad": os.path.basename(os.path.dirname(os.path.dirname(d))) or d, "polyMesh": d,
           "parmak_izi": mesh_fingerprint(d)}
    return m, kim


def main(argv=None):
    ap = argparse.ArgumentParser(description="Bağımsız polyMesh denetçisi (numpy)")
    ap.add_argument("vaka")
    ap.add_argument("--json")
    ap.add_argument("--md")
    ap.add_argument("--esik", nargs="*", default=[], help="ad=değer (sayılır)")
    ap.add_argument("--zorunlu", nargs="*", default=[], help="ad=değer (aşılırsa çıkış kodu 1)")
    ap.add_argument("--cad-hacim", type=float, help="CAD hacmi, CAD biriminde (kayıttaki ölçekle mesh birimine "
                                                    "çevrilir; kayıt yoksa ölçek 1)")
    ap.add_argument("--kayit", help="polyMesher_kayit.json (varsayılan: <vaka>/polyMesher_kayit.json)")
    ap.add_argument("--bl-derinlik", type=int, default=12)
    ap.add_argument("--sc-eps", type=float, help="korumalı hacim oranının eps'i (mesh biriminde hacim; varsayılan "
                                                 "1e-12 * köşegen^3)")
    ap.add_argument("--en-kotu", type=int, default=10)
    ap.add_argument("--oq-yok", action="store_true", help="ortogonal kaliteyi hesaplama")
    ap.add_argument("--sessiz", action="store_true")
    ap.add_argument("--bolge", help="kutu:xmin,ymin,zmin,xmax,ymax,zmax | silindir:ax,ay,az,ox,oy,oz,r_ic,r_dis,"
                                    "s_min,s_max (mesh biriminde)")
    ap.add_argument("--halka", type=int, default=3, help="BL arayüzü arkasındaki çekirdek halkası sayısı")
    a = ap.parse_args(argv)
    try:
        m, kim = vaka_oku(a.vaka)
    except (MeshFormatError, OSError, ValueError) as e:
        print(f"mesh okunamadı: {e}", file=sys.stderr)
        return 2
    kayit = a.kayit or os.path.join(os.path.abspath(a.vaka), "polyMesher_kayit.json")
    cad_k, olcek = _cad_hacim_kayit(kayit) if os.path.exists(kayit) else (None, None)
    cad = a.cad_hacim if a.cad_hacim else cad_k
    if cad:
        cad = cad * (olcek if olcek else 1.0) ** 3
        kim["cad_hacmi_kaynak"] = "argüman" if a.cad_hacim else kayit
    rap = denetle(m, _esik_parse(a.esik), _esik_parse(a.zorunlu), cad, a.bl_derinlik, a.en_kotu,
                  oq=not a.oq_yok, kimlik=kim, sc_eps=a.sc_eps, bolge=a.bolge, halka_sayisi=a.halka)
    if a.json:
        with open(a.json, "w") as f:
            json.dump(_jsonable(rap), f, indent=1, ensure_ascii=False)
    md = markdown(rap)
    if a.md:
        with open(a.md, "w") as f:
            f.write(md)
    if not a.sessiz:
        s = rap["sonuc"]
        print(f"{kim['ad']}: {'GEÇTİ' if s['gecti'] else 'BAŞARISIZ'}"
              + (f" ({', '.join(s['basarisiz'])})" if s["basarisiz"] else "")
              + f"; {m.n_cells} hücre, {m.n_faces} yüz; süre {rap['sure_s']['toplam']:.1f} s")
    return 0 if rap["sonuc"]["gecti"] else 1


if __name__ == "__main__":
    sys.exit(main())
