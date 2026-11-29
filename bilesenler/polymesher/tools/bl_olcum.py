#!/usr/bin/env python3
"""Nihai poly mesh üzerinde sınır tabakası (BL) ölçümü -- BL_SARTNAME bölüm 12 / 11.3 / 14 tanımları.

Kullanım (CLI, Türkçe çıktı):
    python3 tools/bl_olcum.py <mesh> [--yama AD ...] [--n 3] [--r 1.2] [--json f] [--csv f] [--yuz-csv f]
                                     [--birim-carpani K] [--derinlik D] [--kayit bl_kayit.json] [--kayit-json f]

<mesh>: OpenFOAM vaka dizini / constant/polyMesh dizini, ya da Fluent ``.msh.h5`` (h5py yalnız bu durumda,
tembel olarak yüklenir).  Modül olarak: ``import bl_olcum; r = bl_olcum.olc(mesh, ['wall'], n=3, r=1.2)``.

Yöntem (bölüm 12'deki "sıkı prizmatik topoloji ölçütü"):
  Her duvar yüzünden (giriş kapağı) başlanır, sahip hücreye girilir.  Hücre şu koşulların HEPSİNİ sağlarsa
  bir katman olarak tanınır:  (1) hücrenin yüz sayısı k+2 (k = giriş kapağının düğüm sayısı);  (2) giriş
  kapağıyla ortak düğümü olmayan tam bir yüz var (karşı kapak) ve (3) onun da k düğümü var;  (4) kalan k yan
  yüzün her biri dörtgen, 2 düğümü giriş kapağında, 2 düğümü karşı kapakta;  (5) yan yüz kenarlarından okunan
  kapaklar arası düğüm eşlemesi birebir (her alt düğümün tek bir üst eşi, üst eşler farklı) ve yan yüzlerde
  her iki kapağın da tam k kenarı görülüyor.  Tanınan hücrenin karşı kapağı bir sonraki hücrenin giriş
  kapağıdır.  Yürüyüş ilk başarısız hücrede (veya sınıra / derinlik sınırına ulaşınca) durur; duruş nedeni
  kaydedilir.  Tanınmayan hücre "BL yok" demek DEĞİLDİR: "tanınmadı / geçiş" olarak raporlanır (bölüm 6, 12).

  Düğüm yolu: duvar yüzünün her düğümü, eşleme zinciriyle katman katman izlenir: x_0 (duvar), x_1, x_2, ...
  d_i = |x_i - x_(i-1)|  (ilerleme uzunluğu),  t_i = (x_i - x_(i-1)) . n_duvar  (içeri duvar normaline
  izdüşüm; n_duvar = duvar yüzünün birim normali, akışkana doğru), uçtan uca = |x_N - x_0|.

İstatistik tanımları (bölüm 12):
  * yüz değeri = yüzün eşlenmiş düğüm yolları üzerinden MEDYAN; yama istatistiği = yüz değerlerinin MEDYANI
    (yüzler eşit ağırlıklı; alan ağırlığı yok).  Çift sayıda değerde medyan = iki orta değerin ortalaması
    (numpy.median).
  * d1/d2/d3 tablosu: ilk N ardışık hücresi tanınan yüzler (N=3 için "tanınan yüz / toplam").
  * oranlar d_(i+1)/d_i AYNI düğüm yolunda hesaplanır, yüzde medyan, yüzler arasında medyan (tablo
    medyanlarının oranı DEĞİL).
  * toplam (bölüm 12: "yüz başına katman medyanlarının toplamı"): yüz başına sum_i medyan_yuz(d_i), yüzler
    arasında medyan.  Ayrıca düğüm başına yol uzunluğu toplamı, duvar-normali izdüşüm toplamı ve uçtan uca
    uzaklık ayrı adlarla verilir (bölüm 11.3).
  * izdüşüm denetimi: tanınan yüzlerin bütün düğümlerinde ilk N hareketin t_i değerleri; en küçük değer ve
    pozitif olmayanların sayısı.
  * ideal adım konum denetimi: her yüz için düğümler üzerinden max |dx_(i+1) - r dx_i| / |dx_i|, yüzler
    arasında medyan (bölüm 12'de i=2: dx3 vs 1.2 dx2).  Bu yön değişimini de içerir; yükseklik yüzdesi değildir.

Sınırlamalar: sıkı prizma topolojisi BL kökenini kanıtlamaz (çekirdekte tesadüfi prizma hücreleri, N+1
derinlik); köşe geçiş hücreleri ölçütün dışında kalabilir.  Ayrıntı: docs/bl_olcum_yontemi.md.
Bağımlılık: yalnız numpy (+ pmgui.meshio_poly); h5py yalnız .msh.h5 okurken.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from pmgui.meshio_poly import (PolyMesh, file_sha256, mesh_fingerprint, read_fluent_h5,  # noqa: E402
                               read_openfoam_polymesh, resolve_polymesh_dir)

SURUM = "bl_olcum/1"

# duruş nedenleri
DEVAM, SINIR, YUZ_SAYISI, KAPAK_YOK, KAPAK_DUGUM, YAN_YUZ, ESLESME, DONGU, DERINLIK, GECERSIZ = range(10)
NEDEN_AD = {
    DEVAM: "devam",
    SINIR: "sinir",                 # karşı kapak bir sınır yüzü: sütun başka bir sınıra ulaştı (katman sayıldı)
    YUZ_SAYISI: "yuz_sayisi",       # hücrenin yüz sayısı k+2 değil (prizmatik değil)
    KAPAK_YOK: "karsi_kapak_yok",   # giriş kapağıyla ortak düğümsüz tek bir yüz yok
    KAPAK_DUGUM: "kapak_dugum_sayisi",  # karşı kapağın düğüm sayısı k değil
    YAN_YUZ: "yan_yuz_dortgen_degil",   # yan yüz dörtgen değil / 2+2 düğüm koşulu sağlanmıyor
    ESLESME: "dugum_eslemesi",      # kapaklar arası düğüm eşlemesi birebir değil / kapak kenarları kapalı değil
    DONGU: "dongu",                 # hücre ikinci kez ziyaret edildi
    DERINLIK: "derinlik_siniri",    # istenen azami derinliğe ulaşıldı (başarısızlık değil)
    GECERSIZ: "gecersiz_baslangic",  # duvar yüzünün hücresi yok
}
NEDEN_TR = {
    "sinir": "karşı kapak sınır yüzü (sütun başka bir sınıra ulaştı)",
    "yuz_sayisi": "hücre yüz sayısı k+2 değil (prizmatik değil)",
    "karsi_kapak_yok": "tek bir karşı kapak yok (ortak düğümsüz yüz sayısı != 1)",
    "kapak_dugum_sayisi": "karşı kapağın düğüm sayısı giriş kapağından farklı",
    "yan_yuz_dortgen_degil": "yan yüz dörtgen değil veya 2+2 düğüm koşulu sağlanmıyor",
    "dugum_eslemesi": "kapaklar arası düğüm eşlemesi birebir değil",
    "dongu": "hücre tekrar ziyaret edildi",
    "derinlik_siniri": "azami yürüyüş derinliğine ulaşıldı",
    "gecersiz_baslangic": "duvar yüzünün hücresi yok",
}


# ============================================================================================ yardımcılar
def _ragged(offs, rows):
    """Ragged (CSR) satırların düz konumları ve satır numaraları."""
    rows = np.asarray(rows, np.int64)
    starts = offs[rows]
    cnt = offs[rows + 1] - starts
    tot = int(cnt.sum())
    rid = np.repeat(np.arange(len(rows), dtype=np.int64), cnt)
    first = np.cumsum(cnt) - cnt
    pos = np.repeat(starts - first, cnt) + np.arange(tot, dtype=np.int64)
    return pos, rid, cnt


def _in_sorted(sorted_keys, keys):
    if len(sorted_keys) == 0:
        return np.zeros(len(keys), bool)
    i = np.searchsorted(sorted_keys, keys)
    i[i == len(sorted_keys)] = 0
    return sorted_keys[i] == keys


def _count_unique_rows(w, *cols, W, NP=None):
    """Her w için benzersiz (w, cols...) satır sayısı.  cols değerleri < NP ise tek int64 anahtarla (hızlı)."""
    if len(w) == 0:
        return np.zeros(W, np.int64)
    if NP is not None and float(W) * float(NP) ** len(cols) < 2.0 ** 62:
        key = w.astype(np.int64)
        for c in cols:
            key = key * np.int64(NP) + c
        u = np.unique(key)
        return np.bincount(u // np.int64(NP) ** len(cols), minlength=W)
    arr = np.stack((w,) + cols, axis=1)
    u = np.unique(arr, axis=0)
    return np.bincount(u[:, 0], minlength=W)


def grouped_median(values, group, n_groups, lower=False):
    """Gruplara göre medyan (numpy.median kuralı: çift sayıda değerde iki orta değerin ortalaması).

    lower=True: alt medyan.  Değeri olmayan grup: NaN."""
    out = np.full(n_groups, np.nan)
    if len(values) == 0:
        return out
    order = np.lexsort((values, group))
    g = group[order]
    v = values[order]
    cnt = np.bincount(g, minlength=n_groups)
    start = np.cumsum(cnt) - cnt
    has = cnt > 0
    c = cnt[has]
    s = start[has]
    lo = s + (c - 1) // 2
    hi = s + c // 2
    out[has] = v[lo] if lower else 0.5 * (v[lo] + v[hi])
    return out


def grouped_reduce(values, group, n_groups, fn):
    out = np.full(n_groups, np.nan)
    if len(values) == 0:
        return out
    if fn == "max":
        out2 = np.full(n_groups, -np.inf)
        np.maximum.at(out2, group, values)
    else:
        out2 = np.full(n_groups, np.inf)
        np.minimum.at(out2, group, values)
    has = np.bincount(group, minlength=n_groups) > 0
    out[has] = out2[has]
    return out


def dagilim(v):
    """min / P5 / medyan / P95 / maks (numpy 'linear' yüzdelik) + adet + ortalama."""
    v = np.asarray(v, float)
    v = v[np.isfinite(v)]
    if len(v) == 0:
        return {"adet": 0, "min": None, "p5": None, "medyan": None, "p95": None, "maks": None, "ortalama": None}
    p = np.percentile(v, [5, 50, 95])
    return {"adet": int(len(v)), "min": float(v.min()), "p5": float(p[0]), "medyan": float(p[1]),
            "p95": float(p[2]), "maks": float(v.max()), "ortalama": float(v.mean())}


# ============================================================================================ okuma
def mesh_oku(path):
    """(mesh, kimlik dict).  .msh.h5 -> Fluent CFF okuyucu; aksi halde OpenFOAM polyMesh."""
    if str(path).lower().endswith(".h5"):
        m = read_fluent_h5(path)
        ident = {"tur": "fluent_h5", "yol": os.path.abspath(path), "sha256": file_sha256(path),
                 "birim": m.length_unit}
    else:
        d = resolve_polymesh_dir(path)
        m = read_openfoam_polymesh(d)
        ident = {"tur": "openfoam_polymesh", "yol": d, "parmak_izi": mesh_fingerprint(d),
                 "parmak_izi_tanimi": "sha256(points+faces+owner+neighbour+boundary baytları)",
                 "birim": m.length_unit}
    ident.update(hucre=int(m.n_cells), yuz=int(m.n_faces), dugum=int(m.n_points))
    return m, ident


# ============================================================================== düzlem parçaları (PLANAR aşaması)
PARCA_DOSYASI = "duzlem_parcalar.json"


def parca_dosyasi_bul(mesh):
    """polyMesher'ın PLANAR aşamasının yazdığı parça listesi (vaka dizininde duzlem_parcalar.json) ya da None."""
    d = getattr(mesh, "polymesh_dir", None)
    if not d:
        return None
    p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(d))), PARCA_DOSYASI)
    return p if os.path.isfile(p) else None


def parcalari_birlestir(mesh, gruplar=None):
    """(mesh', bilgi).  polyMesher yüz düzleştirme aşaması eğri bir yüzü, AYNI iki hücre arasında (sınırda aynı
    hücre + aynı yama) kalan parçalara köşegenlerle böler.  Sıkı prizma ölçütü yüz topolojisine baktığı için bu
    parçalar burada yeniden TEK yüz sayılır: bir grubun parçalarının ortak köşegenleri atılır, kalan kenarlar
    özgün çokgeni verir.  Düğümler, hücreler ve yamalar değişmez; BL ölçütleri (prizma tanıma koşulları,
    istatistik tanımları) AYNEN uygulanır - gevşetilmez.  gruplar: [[ilk yüz, parça sayısı], ...] ya da None
    (vaka dizinindeki duzlem_parcalar.json okunur; yoksa mesh olduğu gibi döner).
    Her grup doğrulanır: parçalar ardışık, sahip/komşu (ve yama) aynı, birleşim tek kapalı çevrim."""
    bilgi = {"dosya": None, "grup": 0, "parca": 0, "birlestirildi": False}
    if gruplar is None:
        p = parca_dosyasi_bul(mesh)
        if p is None:
            return mesh, bilgi
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
        if int(d.get("yuz", -1)) != mesh.n_faces:
            raise ValueError(f"{p}: yüz sayısı {d.get('yuz')} != mesh {mesh.n_faces} (dosya bu mesh'e ait değil)")
        gruplar = d["gruplar"]
        bilgi["dosya"] = p
    if not len(gruplar):
        return mesh, bilgi
    fo, fn = mesh.face_offsets, mesh.face_nodes
    nI = mesh.n_internal
    fpatch = mesh.face_patch
    first = np.asarray([g[0] for g in gruplar], np.int64)
    cnt = np.asarray([g[1] for g in gruplar], np.int64)
    if np.any(cnt < 2) or np.any(first[1:] < first[:-1] + cnt[:-1]) or first[-1] + cnt[-1] > mesh.n_faces:
        raise ValueError("düzlem parça grupları geçersiz (sıra / aralık)")
    keep = np.ones(mesh.n_faces, bool)
    new_faces = {}
    for f0, c in zip(first.tolist(), cnt.tolist()):
        ids = range(f0, f0 + c)
        if len({int(mesh.owner[f]) for f in ids}) != 1 or len({int(fpatch[f]) for f in ids}) != 1 or \
                (f0 < nI and (f0 + c > nI or len({int(mesh.neighbour[f]) for f in ids}) != 1)):
            raise ValueError(f"düzlem parça grubu {f0}+{c}: parçalar aynı hücre çiftine / yamaya ait değil")
        nxt = {}
        for f in ids:
            v = fn[fo[f]:fo[f + 1]].tolist()
            for a, b in zip(v, v[1:] + v[:1]):
                if (b, a) in nxt:
                    del nxt[(b, a)]          # ortak köşegen: iki parçada ters yönde
                else:
                    nxt[(a, b)] = True
        succ = {}
        for a, b in nxt:
            if a in succ:
                raise ValueError(f"düzlem parça grubu {f0}+{c}: birleşim tek çevrim değil")
            succ[a] = b
        start = int(fn[fo[f0]])
        loop, v = [start], succ[start]
        while v != start and len(loop) <= len(succ):
            loop.append(v)
            v = succ[v]
        if len(loop) != len(succ):
            raise ValueError(f"düzlem parça grubu {f0}+{c}: birleşim tek kapalı çevrim değil")
        new_faces[f0] = loop
        keep[f0 + 1:f0 + c] = False
    sizes = np.diff(fo).copy()
    for f0, loop in new_faces.items():
        sizes[f0] = len(loop)
    sizes = sizes[keep]
    offs = np.concatenate([[0], np.cumsum(sizes)]).astype(np.int64)
    nodes = np.empty(int(offs[-1]), np.int64)
    kept = np.flatnonzero(keep)
    for i, f in enumerate(kept.tolist()):
        nodes[offs[i]:offs[i + 1]] = new_faces[f] if f in new_faces else fn[fo[f]:fo[f + 1]]
    newidx = np.cumsum(keep) - 1
    patches = []
    for p in mesh.patches:
        n = int(keep[p.start:p.stop].sum())
        patches.append(type(p)(p.name, p.type, int(newidx[p.start]) if p.size else int(keep[:p.start].sum()), n, dict(p.extra)))
    m2 = PolyMesh(mesh.points, offs, nodes, mesh.owner[keep], mesh.neighbour[keep[:nI]], patches, n_cells=mesh.n_cells,
                  source=mesh.source, length_unit=mesh.length_unit, polymesh_dir=None)
    bilgi.update(grup=len(gruplar), parca=int(cnt.sum()), birlestirildi=True, yuz_once=int(mesh.n_faces), yuz_sonra=int(m2.n_faces))
    return m2, bilgi


def mm_carpani(mesh, verilen=None):
    """Mesh uzunluk birimi -> mm çarpanı.  OpenFOAM polyMesh metre kabul edilir (polyMesher 'scale' ile yazar)."""
    if verilen:
        return float(verilen)
    u = (mesh.length_unit or "m").strip().lower()
    return {"mm": 1.0, "m": 1000.0, "cm": 10.0, "in": 25.4, "um": 1e-3}.get(u, 1.0)


# ============================================================================================ sütun yürüyüşü
class SutunYuruyusu:
    """Duvar yüzlerinden başlayan sıkı prizma sütun yürüyüşünün sonucu.

    faces        (F,)   başlangıç duvar yüzleri (mesh yüz indisi)
    node_off     (F+1,) yüz düğümleri için CSR (düz düğüm listesi = duvar yüzlerinin düğümleri, yüz sırasıyla)
    levels       (D+1, nN) seviye l'deki düğüm kimliği (l=0 duvar); ulaşılmadıysa -1
    depth        (F,)   tanınan ardışık hücre sayısı
    stop         (F,)   duruş nedeni kodu (NEDEN_AD)
    cells        (D, F) tanınan hücreler (-1)
    """

    def __init__(self, faces, node_off, levels, depth, stop, cells, max_depth):
        self.faces, self.node_off, self.levels = faces, node_off, levels
        self.depth, self.stop, self.cells, self.max_depth = depth, stop, cells, max_depth

    @property
    def face_of_node(self):
        return np.repeat(np.arange(len(self.faces), dtype=np.int64), np.diff(self.node_off))


def sutun_yuru(mesh: PolyMesh, faces, max_depth=4):
    """Verilen sınır yüzlerinden sıkı prizma sütunlarını yürü (vektörel, tüm yüzler birlikte)."""
    faces = np.asarray(faces, np.int64)
    F = len(faces)
    NP = np.int64(mesh.n_points)
    fo, fn, fsz = mesh.face_offsets, mesh.face_nodes, mesh.face_sizes
    cf_off, cf = mesh.cell_faces
    ncf = mesh.cell_n_faces
    ni = mesh.n_internal
    owner, neigh = mesh.owner, mesh.neighbour

    pos, _, cnt = _ragged(fo, faces)
    node_off = np.zeros(F + 1, np.int64)
    np.cumsum(cnt, out=node_off[1:])
    nN = int(node_off[-1])
    levels = np.full((max_depth + 1, nN), -1, np.int64)
    levels[0] = fn[pos]
    depth = np.zeros(F, np.int64)
    stop = np.zeros(F, np.int8)
    cells = np.full((max_depth, F), -1, np.int64)

    # etkin yürüyüşçüler
    act = np.arange(F, dtype=np.int64)
    cell = owner[faces].copy()
    bad0 = (faces < ni) | (cell < 0)
    stop[bad0] = GECERSIZ
    act, cell = act[~bad0], cell[~bad0]
    entry = faces[act]
    ring_nodes = levels[0]  # düz düğüm listesi (seviye l): yürüyüşçü a'nın halkası levels[l][node_off[a]:node_off[a+1]]
    for lev in range(max_depth):
        W = len(act)
        if W == 0:
            break
        rpos, rw, k = _ragged(node_off, act)           # halka düğümlerinin düz konumları
        ring = levels[lev][rpos]
        fail = np.zeros(W, np.int8)
        nfc = ncf[cell]
        fail[nfc != k + 2] = YUZ_SAYISI
        # hücrelerin yüzleri (giriş kapağı hariç)
        p2, fw, _ = _ragged(cf_off, cell)
        Fc = cf[p2]
        keep = Fc != entry[fw]
        Fc, fw = Fc[keep], fw[keep]
        npos, fe, fs = _ragged(fo, Fc)
        Nn = fn[npos]
        nw = fw[fe]
        key = nw * NP + Nn
        rk = np.sort(rw * NP + ring)
        inr = _in_sorted(rk, key)
        cnt_r = np.bincount(fe, inr, len(Fc)).astype(np.int64)
        is_top = cnt_r == 0
        ntop = np.bincount(fw[is_top], minlength=W)
        f_ok = fail == 0
        fail[f_ok & (ntop != 1)] = KAPAK_YOK
        tf = np.full(W, -1, np.int64)
        one = ntop == 1
        sel = is_top & one[fw]
        tf[fw[sel]] = Fc[sel]
        f_ok = fail == 0
        fail[f_ok & (fsz[np.maximum(tf, 0)] != k)] = KAPAK_DUGUM
        # karşı kapak düğüm kümesi
        good_t = (tf >= 0)
        tpos, tw, _ = _ragged(fo, tf[good_t])
        tk = np.sort(np.flatnonzero(good_t)[tw] * NP + fn[tpos])
        intop = _in_sorted(tk, key)
        cnt_t = np.bincount(fe, intop, len(Fc)).astype(np.int64)
        side = ~is_top
        side_bad = side & ((fs != 4) | (cnt_r != 2) | (cnt_t != 2))
        nb = np.bincount(fw[side_bad], minlength=W)
        f_ok = fail == 0
        fail[f_ok & (nb > 0)] = YAN_YUZ
        # yan yüz kenarları: kapaklar arası eşleme ve kapak kenarları
        fstart = np.cumsum(fs) - fs
        j = np.arange(len(Nn), dtype=np.int64) - np.repeat(fstart, fs)
        nxt = np.repeat(fstart, fs) + (j + 1) % np.repeat(fs, fs)
        a, b = Nn, Nn[nxt]
        ra, rb, ta, tb = inr, inr[nxt], intop, intop[nxt]
        sd = side[fe]
        c1 = sd & ra & tb
        c2 = sd & rb & ta
        cw = np.concatenate([nw[c1], nw[c2]])
        cr = np.concatenate([a[c1], b[c2]])
        ct = np.concatenate([b[c1], a[c2]])
        n_rt = _count_unique_rows(cw, cr, ct, W=W, NP=NP)
        n_r = _count_unique_rows(cw, cr, W=W, NP=NP)
        n_t = _count_unique_rows(cw, ct, W=W, NP=NP)
        re_ = sd & ra & rb
        te_ = sd & ta & tb
        n_re = _count_unique_rows(nw[re_], np.minimum(a[re_], b[re_]), np.maximum(a[re_], b[re_]), W=W, NP=NP)
        n_te = _count_unique_rows(nw[te_], np.minimum(a[te_], b[te_]), np.maximum(a[te_], b[te_]), W=W, NP=NP)
        f_ok = fail == 0
        fail[f_ok & ((n_rt != k) | (n_r != k) | (n_t != k) | (n_re != k) | (n_te != k))] = ESLESME
        ok = fail == 0
        # sonraki seviye düğümleri: halka düğümünün üst eşi
        ck = cw * NP + cr
        o = np.argsort(ck, kind="stable")
        cks, cts = ck[o], ct[o]
        okn = ok[rw]
        q = rw[okn] * NP + ring[okn]
        ii = np.searchsorted(cks, q)
        levels[lev + 1][rpos[okn]] = cts[ii]
        # kayıt
        aw = act[ok]
        depth[aw] = lev + 1
        cells[lev, aw] = cell[ok]
        stop[act[~ok]] = fail[~ok]
        # sonraki hücre
        tfo = tf[ok]
        ccur = cell[ok]
        internal = tfo < ni
        nxt_cell = np.full(len(tfo), -1, np.int64)
        oi = owner[tfo[internal]]
        nxt_cell[internal] = np.where(oi == ccur[internal], neigh[tfo[internal]], oi)
        stop[aw[~internal]] = SINIR
        cont = internal.copy()
        # döngü denetimi
        if lev > 0:
            prev = cells[:lev + 1, aw]
            loop = np.any(prev == nxt_cell[None, :], axis=0) & cont
            stop[aw[loop]] = DONGU
            cont &= ~loop
        act = aw[cont]
        cell = nxt_cell[cont]
        entry = tfo[cont]
    stop[act] = DERINLIK if len(act) else stop[act]
    return SutunYuruyusu(faces, node_off, levels, depth, stop, cells, max_depth)


# ============================================================================================ ölçüm
def _face_normals_in(mesh, faces, scale):
    """Duvar yüzlerinin akışkana doğru birim normali (Newell; OpenFOAM kuralında sınır normali dışarı bakar)."""
    pos, rid, cnt = _ragged(mesh.face_offsets, faces)
    p = mesh.points[mesh.face_nodes[pos]] * scale
    start = np.cumsum(cnt) - cnt
    j = np.arange(len(pos)) - np.repeat(start, cnt)
    q = p[np.repeat(start, cnt) + (j + 1) % np.repeat(cnt, cnt)]
    cr = np.cross(p, q)
    s = np.stack([np.bincount(rid, cr[:, i], len(faces)) for i in range(3)], 1) * 0.5
    area = np.linalg.norm(s, axis=1)
    n = -s / np.maximum(area, 1e-300)[:, None]
    return n, area


class YuzOlcumu:
    """Yüz ve düğüm-yolu bazında ham ölçümler (mm)."""

    def __init__(self, mesh, yur: SutunYuruyusu, scale, r=1.2):
        self.yur = yur
        self.scale = scale
        F = len(yur.faces)
        D = yur.max_depth
        fon = yur.face_of_node
        dep_n = yur.depth[fon]
        self.n_in, self.alan = _face_normals_in(mesh, yur.faces, scale)
        X = np.full((D + 1, len(fon), 3), np.nan)
        for l in range(D + 1):
            m = yur.levels[l] >= 0
            X[l, m] = mesh.points[yur.levels[l][m]] * scale
        self.X = X
        dx = X[1:] - X[:-1]                                  # (D, nN, 3)
        self.dx = dx
        self.d = np.linalg.norm(dx, axis=2)                  # (D, nN)
        self.t = np.einsum("lnk,nk->ln", dx, self.n_in[fon])  # duvar normali izdüşümü
        self.fon, self.dep_n, self.F, self.D, self.r = fon, dep_n, F, D, r
        # yüz medyanları
        self.d_yuz = np.full((D, F), np.nan)
        for l in range(D):
            m = dep_n >= l + 1
            self.d_yuz[l] = grouped_median(self.d[l][m], fon[m], F)
        # aynı düğüm yolunda oranlar ve konum sapması
        self.oran_yuz = np.full((max(D - 1, 0), F), np.nan)
        self.konum_yuz = np.full((max(D - 1, 0), F), np.nan)
        for l in range(D - 1):
            m = dep_n >= l + 2
            rr = self.d[l + 1][m] / self.d[l][m]
            self.oran_yuz[l] = grouped_median(rr, fon[m], F)
            dev = np.linalg.norm(dx[l + 1][m] - r * dx[l][m], axis=1) / self.d[l][m]
            self.konum_yuz[l] = grouped_reduce(dev, fon[m], F, "max")

    def toplamlar(self, N):
        """N katman için yüz başına toplamlar (ilk N hücresi tanınan yüzlerde; diğerleri NaN)."""
        F, fon = self.F, self.fon
        m = self.dep_n >= N
        out = {}
        out["katman_medyan_toplami"] = np.where(self.yur.depth >= N, np.nansum(self.d_yuz[:N], axis=0), np.nan) \
            if N <= self.D else np.full(F, np.nan)
        yol = self.d[:N].sum(axis=0)
        izd = self.t[:N].sum(axis=0)
        uc = np.linalg.norm(self.X[N] - self.X[0], axis=1) if N <= self.D else np.full(len(fon), np.nan)
        out["yol_uzunlugu"] = grouped_median(yol[m], fon[m], F)
        out["normal_izdusum"] = grouped_median(izd[m], fon[m], F)
        out["uctan_uca"] = grouped_median(uc[m], fon[m], F)
        return out


# ============================================================================================ yama istatistiği
def yama_istatistigi(mesh, olc: YuzOlcumu, sel, N, r, lower_median=False):
    """Bir yamanın (sel: yüz alt kümesi maskesi, olc.F boyunda) istatistikleri."""
    yur = olc.yur
    dep = yur.depth[sel]
    stop = yur.stop[sel]
    nF = int(sel.sum())
    D = yur.max_depth
    med = (lambda v: float(np.median(v)) if len(v) else None) if not lower_median else \
        (lambda v: float(np.sort(v)[(len(v) - 1) // 2]) if len(v) else None)
    res = {"yuz_sayisi": nF, "istenen_N": N, "hedef_r": r}
    hist = np.bincount(np.minimum(dep, D), minlength=D + 1)
    res["derinlik_histogrami"] = {str(i) + ("+" if i == D else ""): int(hist[i]) for i in range(D + 1)}
    res["gerceklesen_N_histogrami"] = {str(i): int(np.count_nonzero(np.minimum(dep, N) == i)) for i in range(N + 1)}
    res["N_ustu_prizma_yuz"] = int(np.count_nonzero(dep > N))
    full = dep >= N
    res["taninan_yuz"] = int(full.sum())
    res["taninan_oran"] = float(full.sum() / nF) if nF else None
    # durma nedenleri (N'den önce duranlar)
    early = dep < N
    res["tanınmayan_gecis"] = {
        "adet": int(early.sum()),
        "nedenler": {NEDEN_AD[int(c)]: int(np.count_nonzero(stop[early] == c)) for c in np.unique(stop[early])},
        "derinlige_gore": {str(i): int(np.count_nonzero(dep == i)) for i in range(N)},
    }
    # katman medyanları (ilk N hücresi tanınan yüzler)
    fsel = np.flatnonzero(sel)
    fsel_full = fsel[full]
    res["d_medyan_mm"] = [med(olc.d_yuz[l][fsel_full]) for l in range(min(N, D))]
    res["oran_medyan"] = [med(olc.oran_yuz[l][fsel_full]) for l in range(min(N, D) - 1)]
    res["konum_sapmasi_medyan"] = [med(olc.konum_yuz[l][fsel_full]) for l in range(min(N, D) - 1)]
    # toplamlar: (a) ilk N tanınan, (b) TAM N tanınan
    tops = olc.toplamlar(N) if N <= D else None
    if tops:
        exact = fsel[dep == N]
        res["toplam_medyan_mm"] = {
            "katman_medyan_toplami": med(tops["katman_medyan_toplami"][fsel_full]),
            "katman_medyan_toplami_yalniz_derinlik_N": med(tops["katman_medyan_toplami"][exact]),
            "yol_uzunlugu": med(tops["yol_uzunlugu"][fsel_full]),
            "normal_izdusum": med(tops["normal_izdusum"][fsel_full]),
            "uctan_uca": med(tops["uctan_uca"][fsel_full]),
        }
        res["toplam_dagilimi_mm"] = {k: dagilim(v[fsel_full]) for k, v in tops.items()}
    # izdüşüm denetimi (ilk N hareket, tanınan yüzlerin tüm düğümleri)
    nsel = np.isin(olc.fon, fsel_full)
    tt = olc.t[:min(N, D)][:, nsel]
    res["izdusum"] = {"min_mm": float(np.nanmin(tt)) if tt.size else None,
                      "pozitif_olmayan_hareket": int(np.count_nonzero(~(tt > 0))) if tt.size else 0,
                      "hareket_sayisi": int(tt.size),
                      "hepsi_pozitif": bool(tt.size and np.all(tt > 0))}
    # dağılımlar: ilk yükseklik (en az 1 katman tanınan yüzler), büyüme (aynı yol)
    f1 = fsel[dep >= 1]
    res["ilk_yukseklik_dagilimi_mm"] = dagilim(olc.d_yuz[0][f1]) if D >= 1 else None
    res["buyume_dagilimi"] = [dagilim(olc.oran_yuz[l][fsel[dep >= l + 2]]) for l in range(min(N, D) - 1)]
    res["katman_dagilimi_mm"] = [dagilim(olc.d_yuz[l][fsel[dep >= l + 1]]) for l in range(min(N, D))]
    return res


def olc(mesh, yamalar=None, n=3, r=1.2, scale=None, max_depth=None, lower_median=False, kimlik=None):
    """Ana giriş: ölçüm sonucu (dict, JSON'a hazır) ve ham nesneler."""
    t0 = time.time()
    scale = mm_carpani(mesh, scale)
    if not yamalar:
        yamalar = [p.name for p in mesh.patches if p.type == "wall"]
    pidx = []
    for y in yamalar:
        k = mesh.patch_index(y)
        pidx.append(k)
    D = max_depth or max(n + 1, 4)
    faces = np.concatenate([np.arange(mesh.patches[k].start, mesh.patches[k].stop) for k in pidx]) \
        if pidx else np.zeros(0, np.int64)
    yur = sutun_yuru(mesh, faces, D)
    t1 = time.time()
    o = YuzOlcumu(mesh, yur, scale, r)
    t2 = time.time()
    fp = mesh.face_patch[yur.faces]
    out = {"surum": SURUM, "mesh": kimlik or {}, "birim": "mm",
           "mm_carpani": scale, "istenen": {"N": n, "r": r}, "yuruyus_derinligi": D,
           "tanimlar": TANIMLAR, "yamalar": {}}
    for y, k in zip(yamalar, pidx):
        sel = fp == k
        if not sel.any():
            out["yamalar"][y] = {"yuz_sayisi": 0, "hata": "yamada yüz yok"}
            continue
        out["yamalar"][y] = yama_istatistigi(mesh, o, sel, n, r, lower_median)
    out["sure_s"] = {"yuruyus": t1 - t0, "olcum": t2 - t1, "toplam": time.time() - t0}
    return out, yur, o


TANIMLAR = {
    "taninma": "sıkı prizma: hücre yüz sayısı k+2; giriş kapağıyla ortak düğümsüz tek karşı kapak, k düğümlü; k yan "
               "yüz dörtgen ve 2+2 düğüm; kapaklar arası birebir düğüm eşlemesi, kapak kenarları kapalı",
    "d_i": "düğüm yolu ilerleme uzunluğu |x_i - x_(i-1)| (mm)",
    "yuz_degeri": "yüzün eşlenmiş düğüm yolları üzerinden medyan",
    "yama_degeri": "yüz değerlerinin medyanı; yüzler eşit ağırlıklı (alan ağırlığı yok); ilk N hücresi tanınan yüzler",
    "medyan": "çift sayıda değerde iki orta değerin ortalaması (numpy.median)",
    "oran": "d_(i+1)/d_i aynı düğüm yolunda; yüzde medyan; yüzler arasında medyan",
    "toplam": "katman_medyan_toplami = yüz başına sum_i medyan(d_i), ilk N hücresi tanınan yüzler arasında medyan "
              "(BL_SARTNAME 12; referans sayıları bu tanımla birebir üretilir); "
              "yol_uzunlugu = düğüm başına sum d_i; normal_izdusum = düğüm başına sum (dx_i . n_duvar); "
              "uctan_uca = |x_N - x_0|; üçü de yüzde medyan, yüzler arasında medyan",
    "izdusum": "t_i = dx_i . n_duvar, n_duvar duvar yüzünün akışkana doğru birim normali; tanınan yüzlerin bütün "
               "düğümlerinde ilk N hareket",
    "konum_sapmasi": "yüz başına düğümler üzerinden max |dx_(i+1) - r dx_i| / |dx_i|; yüzler arasında medyan",
    "dagilim": "min / P5 / medyan / P95 / maks, numpy 'linear' yüzdelik",
    "derinlik_histogrami": "tanınan ardışık hücre sayısı; son kutu = yürüyüş derinliği veya fazlası",
    "uyari": "tanınmayan hücre 'BL yok' anlamına gelmez (geçiş/belirsiz); sıkı prizma BL kökenini kanıtlamaz",
}


# ============================================================================================ kayıt (BL öncesi) karşılaştırması
def kayit_oku(path):
    """docs/bl_kayit_semasi.md şemasındaki JSON veya CSV kaydı -> dict (numpy dizileri)."""
    if path.lower().endswith(".csv"):
        with open(path, encoding="utf-8") as f:
            head = f.readline()
            meta = dict(kv.split("=", 1) for kv in head.lstrip("#").split() if "=" in kv)
            rows = list(csv.DictReader(f))
        keyed = {}
        for rw in rows:
            keyed.setdefault((rw["yama"], int(rw["dugum"])), []).append(rw)
        N = int(meta.get("n", max(int(r["seviye"]) for r in rows)))
        yam = sorted({k[0] for k in keyed})
        M = len(keyed)
        xyz = np.full((M, N + 1, 3), np.nan)
        rec = {"yama_ad": [], "dugum": np.zeros(M, np.int64), "n": np.zeros(M, np.int64), "n_duvar": np.full((M, 3), np.nan),
               "h_istenen": np.full(M, np.nan), "durum": [], "son_yuz": np.full(M, -1, np.int64)}
        for m, ((y, dn), lst) in enumerate(sorted(keyed.items())):
            rec["yama_ad"].append(y)
            rec["dugum"][m] = dn
            lv = -1
            for rw in lst:
                s = int(rw["seviye"])
                xyz[m, s] = [float(rw["x"]), float(rw["y"]), float(rw["z"])]
                lv = max(lv, s)
                if s == 0:
                    if rw.get("nx"):
                        rec["n_duvar"][m] = [float(rw["nx"]), float(rw["ny"]), float(rw["nz"])]
                    if rw.get("h_istenen"):
                        rec["h_istenen"][m] = float(rw["h_istenen"])
                    rec["durum"].append(rw.get("durum") or "")
                    if rw.get("son_yuz"):
                        rec["son_yuz"][m] = int(rw["son_yuz"])
            rec["n"][m] = lv
        rec.update(xyz=xyz, olcek=float(meta.get("olcek", 1.0)), N=N, yamalar=yam,
                   istek={k: meta[k] for k in meta})
        return rec
    with open(path, encoding="utf-8") as f:
        J = json.load(f)
    S = J["sutunlar"]
    M = len(S["dugum"])
    N = int(J["istek"]["n"])
    xyz = np.full((M, N + 1, 3), np.nan)
    for m, col in enumerate(S["xyz"]):
        for i, p in enumerate(col[:N + 1]):
            if p is not None:
                xyz[m, i] = p
    yam = J["yamalar"]
    son = S.get("son_yuz") or [None] * M
    return {"yama_ad": [yam[i] for i in S["yama"]], "dugum": np.asarray(S["dugum"], np.int64),
            "n": np.asarray(S["n"], np.int64), "xyz": xyz,
            "n_duvar": np.asarray(S.get("n_duvar") or np.full((M, 3), np.nan), float),
            "h_istenen": np.asarray([np.nan if v is None else v for v in (S.get("h_istenen") or [None] * M)], float),
            "durum": S.get("durum") or [""] * M, "son_yuz": np.asarray([-1 if v is None else v for v in son], np.int64),
            "olcek": float(J.get("olcek", 1.0)), "N": N, "yamalar": yam, "istek": J["istek"]}


def kayit_karsilastir(mesh, yur: SutunYuruyusu, olc_: YuzOlcumu, rec, cad_to_mm=1.0, tol_rel=1e-6):
    """BL öncesi kayıt ile nihai mesh sütunlarının karşılaştırması (bölüm 14 / 19).

    cad_to_mm: kayıt koordinatlarını (CAD birimi) mm'ye çeviren çarpan (CAD mm ise 1).  Nihai mesh ölçümleri
    olc_ (mm).  Eşleme: (1) son_yuz kimliği; (2) duvar noktası nihai bir duvar düğümüyle çakışıyorsa o düğümün
    yolu; (3) aksi halde noktaya en yakın duvar yüzü merkezinin kapak-merkezi yolu.  (2)/(3) geometriktir:
    yüzde fark üretilmez."""
    M = len(rec["dugum"])
    N = rec["N"]
    Xr = rec["xyz"] * cad_to_mm
    Xf = olc_.X  # (D+1, nN, 3) mm
    fon = olc_.fon
    D = yur.max_depth
    bb = np.nanmax(Xr[:, 0], 0) - np.nanmin(Xr[:, 0], 0)
    tol = tol_rel * max(float(np.linalg.norm(bb)), 1e-12) * 10
    # (2) düğüm çakışması
    wall_nodes = Xf[0]
    key_pts = np.round(wall_nodes / tol).astype(np.int64)
    kd = {}
    for i, kp in enumerate(map(tuple, key_pts)):
        kd.setdefault(kp, i)
    match_mode = np.zeros(M, np.int8)  # 1 kimlik, 2 düğüm, 3 yüz
    path = np.full((M, D + 1, 3), np.nan)
    depth_f = np.zeros(M, np.int64)
    face_ix = {int(f): i for i, f in enumerate(yur.faces)}
    # yüz kapak merkezleri (seviye başına düğüm ortalaması)
    F = len(yur.faces)
    cap = np.full((D + 1, F, 3), np.nan)
    cnt = np.bincount(fon, minlength=F)
    for l in range(D + 1):
        for k in range(3):
            cap[l, :, k] = np.bincount(fon, np.nan_to_num(Xf[l, :, k]), F) / np.maximum(cnt, 1)
        cap[l, yur.depth < l] = np.nan
    fc0 = cap[0]
    order = None
    for m in range(M):
        x0 = Xr[m, 0]
        if not np.all(np.isfinite(x0)):
            continue
        sf = int(rec["son_yuz"][m])
        if sf >= 0 and sf in face_ix:
            i = face_ix[sf]
            match_mode[m] = 1
            path[m] = cap[:, i]
            depth_f[m] = yur.depth[i]
            continue
        j = kd.get(tuple(np.round(x0 / tol).astype(np.int64)))
        if j is not None:
            match_mode[m] = 2
            path[m] = Xf[:, j]
            depth_f[m] = yur.depth[fon[j]]
            continue
        if order is None:
            order = True
        i = int(np.argmin(np.einsum("ij,ij->i", fc0 - x0, fc0 - x0)))
        match_mode[m] = 3
        path[m] = cap[:, i]
        depth_f[m] = yur.depth[i]
    res = {"sutun_sayisi": M, "eslesme": {"kimlik": int((match_mode == 1).sum()), "dugum_cakismasi": int((match_mode == 2).sum()),
                                           "en_yakin_yuz": int((match_mode == 3).sum()), "eslesmedi": int((match_mode == 0).sum())},
           "uyari": "geometrik eşleme (düğüm çakışması / en yakın yüz) kimlik eşlemesi değildir; yüzde fark yalnız "
                    "kimlik eşlemesinde verilir", "yamalar": {}}
    nl = min(N, D)
    d_r = np.linalg.norm(np.diff(Xr[:, :nl + 1], axis=1), axis=2)       # (M, nl)
    d_f = np.linalg.norm(np.diff(path[:, :nl + 1], axis=1), axis=2)
    dir_r = Xr[:, 1] - Xr[:, 0]
    dir_f = path[:, 1] - path[:, 0]
    cosang = np.einsum("ij,ij->i", dir_r, dir_f) / np.maximum(np.linalg.norm(dir_r, axis=1) * np.linalg.norm(dir_f, axis=1), 1e-300)
    ang = np.degrees(np.arccos(np.clip(cosang, -1, 1)))
    yam = np.array(rec["yama_ad"])
    for y in sorted(set(rec["yama_ad"])):
        s = (yam == y) & (match_mode > 0)
        both = s & (rec["n"] >= nl) & (depth_f >= nl)
        r = {"sutun": int((yam == y).sum()), "eslesen": int(s.sum()), "iki_tarafta_N_katman": int(both.sum()),
             "kayit_n_histogrami": {str(i): int(np.count_nonzero(rec["n"][yam == y] == i)) for i in range(N + 1)},
             "son_n_histogrami": {str(i): int(np.count_nonzero(np.minimum(depth_f[s], N) == i)) for i in range(N + 1)}}
        for i in range(nl):
            r[f"d{i + 1}_baslangic_mm"] = dagilim(d_r[both, i])
            r[f"d{i + 1}_son_mm"] = dagilim(d_f[both, i])
            r[f"d{i + 1}_fark_mm"] = dagilim(d_f[both, i] - d_r[both, i])
        Tr = d_r[both].sum(1)
        Tf = d_f[both].sum(1)
        r["toplam_yol_baslangic_mm"] = dagilim(Tr)
        r["toplam_yol_son_mm"] = dagilim(Tf)
        r["toplam_yol_fark_mm"] = dagilim(Tf - Tr)
        r["ilk_adim_yon_degisimi_derece"] = dagilim(ang[both])
        idm = both & (match_mode == 1)
        if idm.any():
            r["kimlik_eslemeli_toplam_bagil_fark"] = dagilim((d_f[idm].sum(1) - d_r[idm].sum(1)) / d_r[idm].sum(1))
        res["yamalar"][y] = r
    return res


# ============================================================================================ çıktılar
def _f(x, nd=9):
    return "-" if x is None or (isinstance(x, float) and not math.isfinite(x)) else f"{x:.{nd}f}"


def metin_ozeti(out):
    L = []
    m = out.get("mesh", {})
    L.append(f"BL ölçümü ({SURUM}) - {m.get('yol', '')}")
    if m:
        L.append(f"  mesh: {m.get('hucre')} hücre, {m.get('yuz')} yüz; birim {m.get('birim')} -> mm çarpanı "
                 f"{out['mm_carpani']:g}; " + (f"sha256 {m['sha256'][:16]}..." if "sha256" in m else
                                              f"parmak izi {m.get('parmak_izi', '')[:16]}..."))
    N, r = out["istenen"]["N"], out["istenen"]["r"]
    L.append(f"  istenen N={N}, hedef r={r:g}; yürüyüş derinliği {out['yuruyus_derinligi']} ('{out['yuruyus_derinligi']}+' = o kadar veya fazla)")
    L.append("")
    hdr = f"  {'Duvar':16s} {'Tanınan/toplam':>16s} " + " ".join(f"{'d%d med mm' % (i + 1):>13s}" for i in range(N))
    L.append(hdr)
    for y, s in out["yamalar"].items():
        if not s.get("yuz_sayisi"):
            L.append(f"  {y:16s} {'yüz yok':>16s}")
            continue
        L.append(f"  {y:16s} {str(s['taninan_yuz']) + ' / ' + str(s['yuz_sayisi']):>16s} " +
                 " ".join(f"{_f(v):>13s}" for v in s["d_medyan_mm"]))
    L.append("")
    L.append(f"  {'Duvar':16s} " + " ".join(f"{'d%d/d%d med' % (i + 2, i + 1):>13s}" for i in range(N - 1)) +
             f" {'toplam med':>12s} {'min izdüşüm':>12s} {'tanınmayan':>10s} " +
             " ".join(f"{'konum%d med' % (i + 2):>12s}" for i in range(N - 1)))
    for y, s in out["yamalar"].items():
        if not s.get("yuz_sayisi"):
            continue
        t = s.get("toplam_medyan_mm", {})
        L.append(f"  {y:16s} " + " ".join(f"{_f(v):>13s}" for v in s["oran_medyan"]) +
                 f" {_f(t.get('katman_medyan_toplami')):>12s} {_f(s['izdusum']['min_mm']):>12s} "
                 f"{s['tanınmayan_gecis']['adet']:>10d} " + " ".join(f"{_f(v):>12s}" for v in s["konum_sapmasi_medyan"]))
    L.append("")
    for y, s in out["yamalar"].items():
        if not s.get("yuz_sayisi"):
            continue
        L.append(f"  {y}: derinlik histogramı {s['derinlik_histogrami']}; tanınmayan/geçiş nedenleri "
                 f"{s['tanınmayan_gecis']['nedenler']}; izdüşümler hepsi pozitif: "
                 f"{'evet' if s['izdusum']['hepsi_pozitif'] else 'HAYIR'} ({s['izdusum']['pozitif_olmayan_hareket']} pozitif olmayan)")
        t = s.get("toplam_medyan_mm", {})
        L.append(f"     toplam (medyan, mm): katman medyanları toplamı {_f(t.get('katman_medyan_toplami'))} "
                 f"(yalnız derinlik tam N olan yüzler: {_f(t.get('katman_medyan_toplami_yalniz_derinlik_N'))}); yol {_f(t.get('yol_uzunlugu'))}; "
                 f"duvar-normali izdüşümü {_f(t.get('normal_izdusum'))}; uçtan uca {_f(t.get('uctan_uca'))}")
        di = s["ilk_yukseklik_dagilimi_mm"]
        if di and di["adet"]:
            L.append(f"     ilk yükseklik d1 (>=1 katman, {di['adet']} yüz): min {_f(di['min'], 5)} P5 {_f(di['p5'], 5)} "
                     f"med {_f(di['medyan'], 5)} P95 {_f(di['p95'], 5)} maks {_f(di['maks'], 5)}")
    L.append("")
    L.append("  Not: tanınmayan hücreler 'BL yok' anlamına gelmez (geçiş/belirsiz); sıkı prizma topolojisi BL kökenini "
             "kanıtlamaz.")
    L.append(f"  süre: yürüyüş {out['sure_s']['yuruyus']:.2f} s, ölçüm {out['sure_s']['olcum']:.2f} s")
    return "\n".join(L)


def csv_yaz(out, path):
    """Yama başına tek satır özet CSV."""
    N = out["istenen"]["N"]
    cols = ["yama", "yuz_sayisi", "taninan_yuz"] + [f"d{i + 1}_medyan_mm" for i in range(N)] + \
           [f"d{i + 2}_d{i + 1}_medyan" for i in range(N - 1)] + \
           ["toplam_katman_medyan_toplami", "toplam_katman_medyan_toplami_yalniz_derinlik_N", "toplam_yol_uzunlugu",
            "toplam_normal_izdusum", "toplam_uctan_uca", "min_izdusum_mm", "pozitif_olmayan_hareket", "tanimayan_gecis"] + \
           [f"konum{i + 2}_medyan" for i in range(N - 1)] + [f"gerceklesen_N_{i}" for i in range(N + 1)] + ["N_ustu"]
    with open(path, "w", newline="", encoding="utf-8") as f:
        f.write(f"# {SURUM}; birim mm; mesh {json.dumps(out.get('mesh', {}), ensure_ascii=False)}\n")
        w = csv.writer(f)
        w.writerow(cols)
        for y, s in out["yamalar"].items():
            if not s.get("yuz_sayisi"):
                w.writerow([y, 0])
                continue
            t = s.get("toplam_medyan_mm", {})
            w.writerow([y, s["yuz_sayisi"], s["taninan_yuz"]] + s["d_medyan_mm"] + s["oran_medyan"] +
                       [t.get("katman_medyan_toplami"), t.get("katman_medyan_toplami_yalniz_derinlik_N"), t.get("yol_uzunlugu"),
                        t.get("normal_izdusum"), t.get("uctan_uca"), s["izdusum"]["min_mm"],
                        s["izdusum"]["pozitif_olmayan_hareket"], s["tanınmayan_gecis"]["adet"]] +
                       s["konum_sapmasi_medyan"] + list(s["gerceklesen_N_histogrami"].values()) + [s["N_ustu_prizma_yuz"]])


def yuz_csv_yaz(mesh, yur, o, N, path):
    D = yur.max_depth
    tops = o.toplamlar(min(N, D))
    fp = mesh.face_patch[yur.faces]
    nat = mesh.native_face_ids
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["yuz", "dogal_yuz_id", "yama", "dugum_sayisi", "taninan_katman", "durus_nedeni"] +
                   [f"d{i + 1}_mm" for i in range(D)] + [f"oran{i + 2}{i + 1}" for i in range(D - 1)] +
                   [f"konum{i + 2}" for i in range(D - 1)] +
                   ["toplam_katman_medyan", "yol_uzunlugu", "normal_izdusum", "uctan_uca", "alan_mm2"])
        nn = np.diff(yur.node_off)
        for i, fc in enumerate(yur.faces):
            w.writerow([int(fc), int(nat[fc]) if nat is not None else "", mesh.patches[fp[i]].name, int(nn[i]),
                        int(yur.depth[i]), NEDEN_AD[int(yur.stop[i])]] +
                       [_g(o.d_yuz[l, i]) for l in range(D)] + [_g(o.oran_yuz[l, i]) for l in range(D - 1)] +
                       [_g(o.konum_yuz[l, i]) for l in range(D - 1)] +
                       [_g(tops[k][i]) for k in ("katman_medyan_toplami", "yol_uzunlugu", "normal_izdusum", "uctan_uca")] +
                       [_g(o.alan[i])])


def _g(x):
    return "" if not np.isfinite(x) else f"{x:.10g}"


def _jsonable(o):
    if isinstance(o, dict):
        return {str(k): _jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_jsonable(v) for v in o]
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating, float)):
        return float(o) if math.isfinite(o) else None
    if isinstance(o, np.ndarray):
        return _jsonable(o.tolist())
    return o


# ============================================================================================ CLI
def main(argv=None):
    ap = argparse.ArgumentParser(description="Nihai poly mesh BL ölçümü (BL_SARTNAME bölüm 12 tanımları)")
    ap.add_argument("mesh", help="OpenFOAM vaka / polyMesh dizini veya Fluent .msh.h5")
    ap.add_argument("--yama", nargs="*", help="ölçülecek duvar yamaları (varsayılan: bütün 'wall' yamaları)")
    ap.add_argument("--n", type=int, default=3, help="istenen katman sayısı N (varsayılan 3)")
    ap.add_argument("--r", type=float, default=1.2, help="hedef büyüme oranı (konum denetimi için, varsayılan 1.2)")
    ap.add_argument("--derinlik", type=int, help="azami yürüyüş derinliği (varsayılan max(N+1, 4))")
    ap.add_argument("--birim-carpani", type=float, help="mesh birimi -> mm çarpanı (varsayılan: h5 'units'; polyMesh m -> 1000)")
    ap.add_argument("--alt-medyan", action="store_true", help="çift sayıda değerde alt medyan (karşılaştırma için)")
    ap.add_argument("--json", help="JSON çıktı dosyası")
    ap.add_argument("--csv", help="yama özeti CSV")
    ap.add_argument("--yuz-csv", help="yüz başına CSV")
    ap.add_argument("--kayit", help="BL öncesi kayıt (docs/bl_kayit_semasi.md) ile sütun karşılaştırması")
    ap.add_argument("--kayit-cad-mm", type=float, help="kayıt koordinatları -> mm çarpanı (varsayılan: CAD mm kabul, 1)")
    ap.add_argument("--kayit-json", help="karşılaştırma sonucunu JSON yaz")
    ap.add_argument("--sessiz", action="store_true")
    ap.add_argument("--parcalar", default="oto", help="düzlem parçaları: oto (vaka dizininde duzlem_parcalar.json varsa parçalar "
                                                    "tek yüz sayılır) | yok (mesh olduğu gibi) | <dosya>")
    a = ap.parse_args(argv)
    t0 = time.time()
    mesh, ident = mesh_oku(a.mesh)
    pb = {"birlestirildi": False}
    if a.parcalar != "yok":
        gr = None
        if a.parcalar != "oto":
            with open(a.parcalar, encoding="utf-8") as fh:
                gr = json.load(fh)["gruplar"]
        mesh, pb = parcalari_birlestir(mesh, gr)
    ident["duzlem_parcalari"] = pb
    t_read = time.time() - t0
    out, yur, o = olc(mesh, a.yama, a.n, a.r, a.birim_carpani, a.derinlik, a.alt_medyan, ident)
    out["sure_s"]["okuma"] = t_read
    if a.kayit:
        rec = kayit_oku(a.kayit)
        cmp_ = kayit_karsilastir(mesh, yur, o, rec, a.kayit_cad_mm or 1.0)
        out["kayit_karsilastirmasi"] = cmp_
        if a.kayit_json:
            with open(a.kayit_json, "w", encoding="utf-8") as f:
                json.dump(_jsonable(cmp_), f, indent=1, ensure_ascii=False)
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(_jsonable(out), f, indent=1, ensure_ascii=False)
    if a.csv:
        csv_yaz(out, a.csv)
    if a.yuz_csv:
        yuz_csv_yaz(mesh, yur, o, a.n, a.yuz_csv)
    if not a.sessiz:
        if pb.get("birlestirildi"):
            print(f"  düzlem parçaları tek yüz sayıldı: {pb['grup']} kesilmiş yüzün {pb['parca']} parçası birleştirildi "
                  f"(yüz {pb['yuz_once']} -> {pb['yuz_sonra']}); BL ölçütleri değişmedi")
        print(metin_ozeti(out))
        print(f"  okuma {t_read:.2f} s")
        if a.kayit:
            c = out["kayit_karsilastirmasi"]
            print(f"  kayıt karşılaştırması: {c['sutun_sayisi']} sütun, eşleme {c['eslesme']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
