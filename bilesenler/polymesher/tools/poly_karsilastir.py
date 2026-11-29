#!/usr/bin/env python3
"""İki polyMesh vakasını (önce / sonra) karşılaştırır; Türkçe Markdown tablo üretir.

Kullanım:
    python3 tools/poly_karsilastir.py <önce> <sonra> [--md out.md] [--json out.json] [--bl-n N] [--oq-yok]
                                      [--esik ad=değer ...]

İçerik:
  * sayılar (hücre, yüz, iç yüz, nokta), sert denetimler yan yana;
  * tools/poly_denetim.py'nin bütün ölçü dağılımları yan yana (grup başına: P50, P99, en kötü, eşik sayıları);
  * sınır korunumu (yama başına, ada göre eşlenir): yüz sayısı, toplam alan, "sonra" yamasının düğümlerinin
    "önce" vakasının AYNI yamasının sınır üçgenlemesine (yüz merkezi c_f etrafında yelpaze) en büyük uzaklığı;
    ayrıca bütün "önce" sınırına en büyük uzaklık;
  * duvar yamalarında katman varsa BL kalınlığı (tools/bl_olcum.py ile; tanınan oran, d1..dN medyanı, toplam).
Bağımlılık: numpy (+ pmgui.meshio_poly, tools/poly_denetim.py, tools/bl_olcum.py).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import poly_denetim as pd  # noqa: E402

SURUM = "poly_karsilastir/1"


# ================================================================================================ nokta-üçgen uzaklığı
def nokta_ucgen(P, A, B, C):
    """Her satır için P'nin ABC üçgenine en yakın noktasına uzaklığı (Ericson, 'Real-Time Collision Detection'
    5.1.5; vektörel)."""
    ab, ac, ap = B - A, C - A, P - A
    d1, d2 = pd._dot(ab, ap), pd._dot(ac, ap)
    bp = P - B
    d3, d4 = pd._dot(ab, bp), pd._dot(ac, bp)
    cp = P - C
    d5, d6 = pd._dot(ab, cp), pd._dot(ac, cp)
    va = d3 * d6 - d5 * d4
    vb = d5 * d2 - d1 * d6
    vc = d1 * d4 - d3 * d2
    Q = np.empty_like(P)
    done = np.zeros(len(P), bool)

    def put(mask, val):
        nonlocal done
        m = mask & ~done
        Q[m] = val[m]
        done |= m
    with np.errstate(invalid="ignore", divide="ignore"):
        put((d1 <= 0) & (d2 <= 0), A)
        put((d3 >= 0) & (d4 <= d3), B)
        v = d1 / (d1 - d3)
        put((vc <= 0) & (d1 >= 0) & (d3 <= 0), A + v[:, None] * ab)
        put((d6 >= 0) & (d5 <= d6), C)
        w = d2 / (d2 - d6)
        put((vb <= 0) & (d2 >= 0) & (d6 <= 0), A + w[:, None] * ac)
        w2 = (d4 - d3) / ((d4 - d3) + (d5 - d6))
        put((va <= 0) & ((d4 - d3) >= 0) & ((d5 - d6) >= 0), B + w2[:, None] * (C - B))
        den = 1.0 / (va + vb + vc)
        v3, w3 = vb * den, vc * den
        put(np.ones(len(P), bool), A + v3[:, None] * ab + w3[:, None] * ac)
    return np.linalg.norm(P - Q, axis=1)


class UcgenAgi:
    """Üçgen kümesi için düzgün ızgara hızlandırmalı en yakın uzaklık.  Izgara hücresi h; her üçgen, h kadar
    genişletilmiş sınır kutusunun örttüğü hücrelere yazılır.  Sorgu noktası kendi hücresindeki üçgenlere
    bakar; bulunan en yakın uzaklık <= h ise kesindir, aksi halde (veya aday yoksa) bütün üçgenlere kaba
    kuvvetle bakılır (parça parça)."""

    def __init__(self, A, B, C, h=None):
        self.A, self.B, self.C = A, B, C
        lo = np.minimum(np.minimum(A, B), C)
        hi = np.maximum(np.maximum(A, B), C)
        ext = (hi - lo).max(1)
        if h is None:
            h = max(float(np.median(ext)) * 2.0 if len(ext) else 1.0, 1e-300)
        self.h = h
        self.o = lo.min(0) - 2 * h if len(lo) else np.zeros(3)
        i0 = np.floor((lo - h - self.o) / h).astype(np.int64)
        i1 = np.floor((hi + h - self.o) / h).astype(np.int64)
        self.N = np.int64(max(int(i1.max()) + 2, 1)) if len(i1) else np.int64(1)
        n = (i1 - i0 + 1)
        cnt = n.prod(1)
        tri = np.repeat(np.arange(len(A)), cnt)
        loc = np.arange(int(cnt.sum())) - np.repeat(np.cumsum(cnt) - cnt, cnt)
        nr = np.repeat(n, cnt, axis=0)
        ix = np.repeat(i0, cnt, axis=0) + np.stack([loc % nr[:, 0], (loc // nr[:, 0]) % nr[:, 1],
                                                    loc // (nr[:, 0] * nr[:, 1])], 1)
        key = (ix[:, 0] * self.N + ix[:, 1]) * self.N + ix[:, 2]
        o = np.argsort(key, kind="stable")
        self.key, self.tri = key[o], tri[o]

    def uzaklik(self, P, parca=200000):
        out = np.full(len(P), np.inf)
        ix = np.floor((P - self.o) / self.h).astype(np.int64)
        key = (ix[:, 0] * self.N + ix[:, 1]) * self.N + ix[:, 2]
        a = np.searchsorted(self.key, key, "left")
        b = np.searchsorted(self.key, key, "right")
        cnt = b - a
        cs = np.cumsum(cnt)
        s = 0
        while s < len(P):
            e = int(np.searchsorted(cs, (cs[s - 1] if s else 0) + parca, "right"))
            e = min(max(e, s + 1), len(P))
            c = cnt[s:e]
            pid = np.repeat(np.arange(s, e), c)
            pos = np.repeat(a[s:e] - (np.cumsum(c) - c), c) + np.arange(int(c.sum()))
            t = self.tri[pos]
            d = nokta_ucgen(P[pid], self.A[t], self.B[t], self.C[t])
            np.minimum.at(out, pid, d)
            s = e
        kaba = np.flatnonzero(~(out <= self.h))
        for p in kaba:
            d = nokta_ucgen(np.repeat(P[p:p + 1], len(self.A), 0), self.A, self.B, self.C)
            out[p] = d.min() if len(d) else np.inf
        return out


def sinir_ucgenleri(mesh, yg, faces):
    """Yüzlerin c_f etrafında yelpaze üçgenleri (A=c_f, B=p_i, C=p_i+1)."""
    pos, rid, cnt = pd._ragged(mesh.face_offsets, faces)
    start = np.cumsum(cnt) - cnt
    j = np.arange(len(pos)) - np.repeat(start, cnt)
    nxt = np.repeat(start, cnt) + (j + 1) % np.repeat(cnt, cnt)
    P = mesh.points[mesh.face_nodes[pos]]
    return yg.cf[faces][rid], P, P[nxt]


def sinir_korunumu(m0, m1):
    yg0, yg1 = pd.YuzGeometrisi(m0), pd.YuzGeometrisi(m1)
    diag = float(np.linalg.norm(m0.points.max(0) - m0.points.min(0))) if m0.n_points else 1.0
    out = {"bbox_kosegeni_once": diag, "yamalar": {}}
    nb0 = np.arange(m0.n_internal, m0.n_faces)
    tum = UcgenAgi(*sinir_ucgenleri(m0, yg0, nb0)) if len(nb0) else None
    n0 = {p.name: p for p in m0.patches}
    n1 = {p.name: p for p in m1.patches}
    for ad in list(n0) + [x for x in n1 if x not in n0]:
        p0, p1 = n0.get(ad), n1.get(ad)
        r = {"yuz_once": p0.size if p0 else None, "yuz_sonra": p1.size if p1 else None,
             "tur_once": p0.type if p0 else None, "tur_sonra": p1.type if p1 else None}
        if p0:
            r["alan_once"] = float(yg0.alan[p0.start:p0.stop].sum())
        if p1:
            r["alan_sonra"] = float(yg1.alan[p1.start:p1.stop].sum())
        if p0 and p1 and p0.size and p1.size:
            r["alan_bagil_fark"] = r["alan_sonra"] / r["alan_once"] - 1.0
            pts = np.unique(m1.face_nodes[m1.face_offsets[p1.start]:m1.face_offsets[p1.stop]])
            X = m1.points[pts]
            ag = UcgenAgi(*sinir_ucgenleri(m0, yg0, np.arange(p0.start, p0.stop)))
            d = ag.uzaklik(X)
            dt = tum.uzaklik(X)
            r.update({"nokta_sonra": int(len(pts)), "max_uzaklik_ayni_yama": float(d.max()),
                      "max_uzaklik_tum_sinir": float(dt.max()),
                      "max_uzaklik_bagil_bbox": float(d.max() / diag),
                      "p99_uzaklik_ayni_yama": float(np.percentile(d, 99)),
                      "en_uzak_nokta": int(pts[int(np.argmax(d))])})
        out["yamalar"][ad] = r
    return out


# ================================================================================================ BL
def bl_kalinlik(mesh, n):
    import bl_olcum
    walls = [p.name for p in mesh.patches if "wall" in p.type.lower() and p.size]
    if not walls:
        return None
    out, _, _ = bl_olcum.olc(mesh, walls, n=n)
    r = {}
    for y, d in out["yamalar"].items():
        if "taninan_oran" not in d:
            continue
        r[y] = {"taninan_oran": d["taninan_oran"], "d_medyan_mm": d.get("d_medyan_mm"),
                "toplam_mm": (d.get("toplam_medyan_mm") or {}).get("katman_medyan_toplami"),
                "uctan_uca_mm": (d.get("toplam_medyan_mm") or {}).get("uctan_uca"),
                "ilk_yukseklik_p5_p95_mm": [d["ilk_yukseklik_dagilimi_mm"].get(k) for k in ("p5", "p95")]
                if d.get("ilk_yukseklik_dagilimi_mm") else None}
    return {"N": n, "yamalar": r, "birim": "mm (bl_olcum: polyMesh metre kabul edilir)"}


def _katman_sayisi(case):
    for c in (case, os.path.dirname(os.path.abspath(case))):
        k = os.path.join(c, "polyMesher_kayit.json")
        if os.path.exists(k):
            try:
                with open(k) as f:
                    return int(json.load(f)["ayarlar"]["layers_n"])
            except Exception:
                pass
    return None


# ================================================================================================ ana
def karsilastir(case0, case1, bl_n=None, oq=True, esikler=None, bolge=None, halka=3):
    t0 = time.time()
    m0, k0 = pd.vaka_oku(case0)
    m1, k1 = pd.vaka_oku(case1)
    r0 = pd.denetle(m0, esikler, oq=oq, kimlik=k0, bolge=bolge, halka_sayisi=halka)
    r1 = pd.denetle(m1, esikler, oq=oq, kimlik=k1, bolge=bolge, halka_sayisi=halka)
    sk = sinir_korunumu(m0, m1)
    n = bl_n or _katman_sayisi(case0) or _katman_sayisi(case1) or 3
    bl = (bl_kalinlik(m0, n), bl_kalinlik(m1, n))
    return {"surum": SURUM, "once": r0, "sonra": r1, "sinir": sk, "bl": bl, "bolge": bolge,
            "sure_s": time.time() - t0}


def _ab(a, b, nd=4):
    fa, fb = pd._f(a, nd), pd._f(b, nd)
    if a is None or b is None or fa == fb:
        return f"{fa} → {fb}" if fa != fb else fa
    return f"{fa} → **{fb}**"


def markdown(k):
    r0, r1 = k["once"], k["sonra"]
    L = [f"# Mesh karşılaştırması: {r0['vaka'].get('ad')} → {r1['vaka'].get('ad')}\n",
         f"Önce: `{r0['vaka'].get('polyMesh')}` (parmak izi `{r0['vaka'].get('parmak_izi', '')[:12]}…`)  ",
         f"Sonra: `{r1['vaka'].get('polyMesh')}` (parmak izi `{r1['vaka'].get('parmak_izi', '')[:12]}…`)\n",
         "Gösterim: `önce → sonra`; değişen değer kalın.  Eşik sütunlarında eşiği aşan sayısı verilir "
         "(büyük kötü: değer > eşik; küçük kötü: değer < eşik; eşitlik tetiklemez).\n",
         "## Sayılar\n\n| büyüklük | önce | sonra |\n|---|---|---|"]
    for a, b in (("hücre", "hucre"), ("yüz", "yuz"), ("iç yüz", "ic_yuz"), ("sınır yüz", "sinir_yuz"),
                 ("nokta", "nokta")):
        L.append(f"| {a} | {r0['sayilar'][b]} | {r1['sayilar'][b]} |")
    c0, c1 = r0["bilgi"]["coklu_yuz"], r1["bilgi"]["coklu_yuz"]
    L.append(f"| aynı hücre çifti arasında çoklu yüz (çift / yüz) | {c0['hucre_cifti']} / {c0['yuz']} | "
             f"{c1['hucre_cifti']} / {c1['yuz']} |")
    for a, key in (("toplam hacim (diverjans)", "toplam_diverjans"), ("en küçük hücre hacmi", "min")):
        L.append(f"| {a} | {pd._f(r0['hacim'][key], 8)} | {pd._f(r1['hacim'][key], 8)} |")
    L.append("\n## Sert denetimler\n\n| denetim | önce | sonra |\n|---|---|---|")
    for d in list(dict.fromkeys(list(r0["sert"]) + list(r1["sert"]))):
        a = r0["sert"].get(d, {}).get("gecti")
        b = r1["sert"].get(d, {}).get("gecti")
        g = lambda x: "-" if x is None else ("geçti" if x else "**BAŞARISIZ**")  # noqa: E731
        L.append(f"| {d} | {g(a)} | {g(b)} |")
    L.append(f"| **sonuç** | {'GEÇTİ' if r0['sonuc']['gecti'] else 'BAŞARISIZ'} | "
             f"{'GEÇTİ' if r1['sonuc']['gecti'] else 'BAŞARISIZ'} |")
    L.append("\n## Ölçü dağılımları\n")
    for ad, e0 in r0["olculer"].items():
        e1 = r1["olculer"].get(ad)
        if not e1:
            continue
        thr = [t for t in e0["esikler"] if t in e1["esikler"]]
        L.append(f"\n### {ad} (`{e0['yon']}`)\n\n{e0['tanim']}\n")
        hdr = "| grup | n | P1 | P50 | P99 | en kötü |" + "".join(
            f" {'>' if e0['yon'] == pd.B else '<'}{t:g} |" for t in thr)
        L += [hdr, "|" + "---|" * (6 + len(thr))]
        kotu = "max" if e0["yon"] in (pd.B, "-") else "min"
        for g in list(dict.fromkeys(list(e0["gruplar"]) + list(e1["gruplar"]))):
            a, b = e0["gruplar"].get(g, {}), e1["gruplar"].get(g, {})
            row = (f"| {g} | {_ab(a.get('n'), b.get('n'))} | {_ab(a.get('p1'), b.get('p1'))} | "
                   f"{_ab(a.get('p50'), b.get('p50'))} | {_ab(a.get('p99'), b.get('p99'))} | "
                   f"{_ab(a.get(kotu), b.get(kotu))} |")
            for t in thr:
                kk = pd._k(t)
                row += f" {_ab(a.get('esik_ustu', {}).get(kk), b.get('esik_ustu', {}).get(kk))} |"
            L.append(row)
    L.append("\n## Yüz sayımları (tümü)\n\n| sayım | önce | sonra |\n|---|---|---|")
    for kk in r0["yuz_sayimlari"]["tum"]:
        L.append(f"| {kk} | {r0['yuz_sayimlari']['tum'][kk]} | {r1['yuz_sayimlari']['tum'][kk]} |")
    L.append("\n## Eş-düzlemli parçalar\n\n| küme | grup (önce → sonra) | eş-düzlemli | eş-düzlemli değil |"
             "\n|---|---|---|---|")
    for kk in ("ayni_hucre_cifti", "sinir_ayni_hucre_yama"):
        a, b = r0["esduzlem"][kk], r1["esduzlem"][kk]
        L.append(f"| {kk} | {_ab(a['grup'], b['grup'])} | {_ab(a['esduzlemli_grup'], b['esduzlemli_grup'])} | "
                 f"{_ab(a['esduzlemli_olmayan_grup'], b['esduzlemli_olmayan_grup'])} |")
    if "hacim_gecisi" in r0 and "hacim_gecisi" in r1:
        g0, g1 = r0["hacim_gecisi"], r1["hacim_gecisi"]
        L.append(f"\n## Hacim geçişi (komşu hacim oranı)\n\nSC_i = max_j R_ij, R_ij = max(V_i/V_j, V_j/V_i), yüz "
                 f"paylaşan komşular; 'komşu yok' hücreler dağılıma girmez.  SC^(1/3) eşdeğer hacim tabanlı uzunluk "
                 f"oranıdır (gerçek kenar oranı değil); h_eq = (6 sqrt2 V)^(1/3) eşdeğer düzgün tet kenarıdır.\n")
        L.append(f"- komşu yok: {_ab(g0['komsu_yok'], g1['komsu_yok'])}; V <= 0 nedeniyle tanımsız iç yüz: "
                 f"{_ab(g0['tanimsiz_yuz_V_pozitif_degil'], g1['tanimsiz_yuz_V_pozitif_degil'])}; eps "
                 f"{g0['eps']:.3g} / {g1['eps']:.3g}.")
        t0, t1 = r0["hacim"].get("tanim_farki", {}), r1["hacim"].get("tanim_farki", {})
        L.append(f"- İki yüz merkezi tanımıyla en büyük bağıl hacim farkı: {_ab(t0.get('max_tum'), t1.get('max_tum'))}.")
        L.append("\n| hücre grubu | V_min | V_max | SC P50 | P90 | P99 | P99.9 | max SC | h_eq min |\n|" + "---|" * 9)
        for g in g0["hacim"]:
            a, b = g0["SC"].get(g, {}), g1["SC"].get(g, {})
            L.append(f"| {g} | {_ab(g0['hacim'][g]['min'], g1['hacim'].get(g, {}).get('min'))} | "
                     f"{_ab(g0['hacim'][g]['max'], g1['hacim'].get(g, {}).get('max'))} | "
                     + " | ".join(_ab(a.get(x), b.get(x)) for x in ("p50", "p90", "p99", "p99_9", "max")) + " | "
                     f"{_ab(g0['h_esdeger'][g].get('min'), g1['h_esdeger'].get(g, {}).get('min'))} |")
        thr = [x for x in next(iter(g0["R"].values()))["esik_ustu"] if x in next(iter(g1["R"].values()))["esik_ustu"]]
        L.append("\n| yüz çifti | yüz | R P99 | P99.9 | max R |" + "".join(f" >{float(x):g} |" for x in thr)
                 + "\n|" + "---|" * (5 + len(thr)))
        for g in g0["R"]:
            a, b = g0["R"][g], g1["R"].get(g, {})
            L.append(f"| {g} | {_ab(a.get('n'), b.get('n'))} | {_ab(a.get('p99'), b.get('p99'))} | "
                     f"{_ab(a.get('p99_9'), b.get('p99_9'))} | {_ab(a.get('max'), b.get('max'))} |"
                     + "".join(f" {_ab(a['esik_ustu'].get(x), b.get('esik_ustu', {}).get(x))} |" for x in thr))
    if "bl_arayuz" in r0 and "bl_arayuz" in r1:
        L.append(arayuz_md(r0["bl_arayuz"], r1["bl_arayuz"]))
    s = k["sinir"]
    L.append(f"\n## Sınır korunumu\n\nUzaklık: 'sonra' yamasının bütün düğümlerinin 'önce' vakasının aynı yamasının "
             f"sınır üçgenlemesine (c_f etrafında yelpaze) en büyük uzaklığı; mesh biriminde.  'önce' sınır "
             f"kutusu köşegeni {pd._f(s['bbox_kosegeni_once'])}.\n")
    L.append("| yama | tür | yüz | toplam alan | alan bağıl fark | max uzaklık (aynı yama) | max uzaklık / köşegen | "
             "max uzaklık (tüm sınır) |\n|---|---|---|---|---|---|---|---|")
    for ad, r in s["yamalar"].items():
        L.append(f"| {ad} | {r['tur_once']} → {r['tur_sonra']} | {_ab(r['yuz_once'], r['yuz_sonra'])} | "
                 f"{_ab(r.get('alan_once'), r.get('alan_sonra'), 8)} | {pd._f(r.get('alan_bagil_fark'))} | "
                 f"{pd._f(r.get('max_uzaklik_ayni_yama'))} | {pd._f(r.get('max_uzaklik_bagil_bbox'))} | "
                 f"{pd._f(r.get('max_uzaklik_tum_sinir'))} |")
    b0, b1 = k["bl"]
    if b0 or b1:
        N = (b0 or b1)["N"]
        L.append(f"\n## BL kalınlığı (tools/bl_olcum.py, N = {N}, mm)\n\n| yama | tanınan oran | d1..dN medyan | "
                 "toplam medyan | uçtan uca medyan |\n|---|---|---|---|---|")
        for y in list(dict.fromkeys(list((b0 or {}).get("yamalar", {})) + list((b1 or {}).get("yamalar", {})))):
            a = (b0 or {}).get("yamalar", {}).get(y, {})
            b = (b1 or {}).get("yamalar", {}).get(y, {})
            dd = lambda v: "/".join(pd._f(x) for x in v) if v else "-"  # noqa: E731
            L.append(f"| {y} | {_ab(a.get('taninan_oran'), b.get('taninan_oran'))} | "
                     f"{dd(a.get('d_medyan_mm'))} → {dd(b.get('d_medyan_mm'))} | "
                     f"{_ab(a.get('toplam_mm'), b.get('toplam_mm'))} | {_ab(a.get('uctan_uca_mm'), b.get('uctan_uca_mm'))} |")
    L.append(f"\nSüre: {k['sure_s']:.1f} s.")
    return "\n".join(L) + "\n"


def arayuz_md(a0, a1):
    L = ["\n## BL → çekirdek arayüzü (önce → sonra)\n",
         "Tanımlar docs/poly_denetim.md bölüm 14; iyi aralıklar proje seçimidir, burada yalnız raporlanır.\n"]
    s0, s1 = a0["sayilar"], a1["sayilar"]
    L.append("| sayı | önce | sonra |\n|---|---|---|")
    for k in ("bl_hucre", "son_katman_prizma", "arayuz_yuz", "yan_temas_yuz"):
        L.append(f"| {k} | {s0[k]} | {s1[k]} |")
    for k in s0["halka_hucre"]:
        L.append(f"| hücre: {k} | {s0['halka_hucre'][k]} | {s1['halka_hucre'].get(k)} |")
    if a0.get("bolge"):
        L.append(f"\nBölge: `{a0['bolge'].get('metin')}`")
    for kad in a0["arayuz"]:
        g0, g1 = a0["arayuz"][kad], a1["arayuz"].get(kad, {})
        L.append(f"\n### Arayüz yüzleri — {'bütün mesh' if kad == 'tum' else 'bölge içi'}\n")
        L.append("| yama | büyüklük | yüz | P50 | P90 | P99 | max |\n|---|---|---|---|---|---|---|")
        for g in g0:
            if not g0[g]["yuz"] and not g1.get(g, {}).get("yuz"):
                continue
            for q in ("R", "dn_tN", "dt_hcap_sqrtA", "dt_hcap_kenar", "prizma_en_boy_sqrtA", "cekirdek_heq_hcap_sqrtA"):
                a, b = g0[g][q], g1.get(g, {}).get(q, {})
                L.append(f"| {g} | {q} | {_ab(g0[g]['yuz'], g1.get(g, {}).get('yuz'))} | {_ab(a.get('p50'), b.get('p50'))} | "
                         f"{_ab(a.get('p90'), b.get('p90'))} | {_ab(a.get('p99'), b.get('p99'))} | {_ab(a.get('max'), b.get('max'))} |")
    for kad in a0["halkalar"]:
        h0, h1 = a0["halkalar"][kad], a1["halkalar"].get(kad, {"SC": {}, "R": {}})
        L.append(f"\n### Halkalar — {'bütün mesh' if kad == 'tum' else 'bölge içi'}\n")
        L.append("| etiket | SC P50 | SC P99 | SC max |\n|---|---|---|---|")
        for k in h0["SC"]:
            a, b = h0["SC"][k], h1["SC"].get(k, {})
            L.append(f"| {k} | {_ab(a.get('p50'), b.get('p50'))} | {_ab(a.get('p99'), b.get('p99'))} | "
                     f"{_ab(a.get('max'), b.get('max'))} |")
        L.append("\n| yüz çifti | yüz | R P50 | R P99 | R max | R > 2 |\n|---|---|---|---|---|---|")
        for k in list(dict.fromkeys(list(h0["R"]) + list(h1["R"]))):
            a, b = h0["R"].get(k, {}), h1["R"].get(k, {})
            L.append(f"| {k} | {_ab(a.get('n'), b.get('n'))} | {_ab(a.get('p50'), b.get('p50'))} | "
                     f"{_ab(a.get('p99'), b.get('p99'))} | {_ab(a.get('max'), b.get('max'))} | "
                     f"{_ab(a.get('esik_ustu', {}).get('2.0'), b.get('esik_ustu', {}).get('2.0'))} |")
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description="İki polyMesh vakasını karşılaştırır (Türkçe Markdown)")
    ap.add_argument("once")
    ap.add_argument("sonra")
    ap.add_argument("--md")
    ap.add_argument("--json")
    ap.add_argument("--bl-n", type=int)
    ap.add_argument("--oq-yok", action="store_true")
    ap.add_argument("--esik", nargs="*", default=[])
    ap.add_argument("--bolge", help="iki vakada da aynı bölge (mesh biriminde); JSON'a yazılır")
    ap.add_argument("--halka", type=int, default=3)
    a = ap.parse_args(argv)
    k = karsilastir(a.once, a.sonra, a.bl_n, not a.oq_yok, pd._esik_parse(a.esik), a.bolge, a.halka)
    md = markdown(k)
    if a.md:
        with open(a.md, "w") as f:
            f.write(md)
    else:
        print(md)
    if a.json:
        with open(a.json, "w") as f:
            json.dump(pd._jsonable(k), f, indent=1, ensure_ascii=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
