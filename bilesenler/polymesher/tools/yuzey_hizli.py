#!/usr/bin/env python3
"""Hızlı (i) yüzey üçgeni özeti: tools/yuzey_olcum.py'nin AYNI bölge ve AYNI formülleriyle (ucgen_olculeri, komsu_olculeri)
yalnız üçgen ölçüleri; isteğe bağlı CAD yüzü kırılımı.  Tam ölçümün (yuzey_temel.py, ~2.5 dk) yerine geçmez; adım adım
geliştirmede hızlı karşılaştırma içindir.

  python3 tools/yuzey_hizli.py s.vtk [--yuz-kirilimi kanal] [--alan-alti 2.0] [--poly <case> --olcek 0.001]

--poly: yazılmış ağın duvar çokgenleri (iii) için de (cokgen_olculeri, komsu_olculeri; CAD yüzü = en yakın (i) üçgeninin yüzü)
aynı bölgelerde uzama / kısa kenar / kenar sayısı / komşu uzunluk oranı; --alan-alti ile ince şerit yüzleri ayrı satırda.

--alan-alti A: bölge içinde CAD yüzü toplam alanı A'dan küçük olan yüzleri (ince şeritler) AYRI satırda da raporlar."""
import argparse
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import yuzey_olcum as yo  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def ozet(Y, m):
    o = yo.ucgen_olculeri(Y, m)
    if o.get("ucgen_sayisi", 0) == 0:
        return None
    G = Y.geo()
    idx = np.where(m)[0]
    st = Y.off[idx]
    p0, p1, p2 = Y.P[Y.nod[st]], Y.P[Y.nod[st + 1]], Y.P[Y.nod[st + 2]]
    h = (np.linalg.norm(p1 - p2, axis=1) + np.linalg.norm(p2 - p0, axis=1) + np.linalg.norm(p0 - p1, axis=1)) / 3
    k = yo.komsu_olculeri(Y, m)
    r = {"n": o["ucgen_sayisi"], "h_med": float(np.median(h)), "q_p5": o["kalite_q"]["p5"], "q_med": o["kalite_q"]["medyan"],
         "q_min": o["kalite_q"]["min"], "aci_p5": o["min_aci"]["p5"], "aci_min": o["min_aci"]["min"],
         "v57": o["ic_dugum_valansi"]["5_7_orani"], "v6": o["ic_dugum_valansi"]["6_orani"]}
    try:
        r["rL_p95"] = k["yuz_ici"]["uzunluk_orani"]["p95"]
        r["rL_max"] = k["yuz_ici"]["uzunluk_orani"]["maks"]
    except Exception:
        pass
    return r


def ozet_poly(Y, m):
    if not m.any():
        return None
    o = yo.cokgen_olculeri(Y, m)
    k = yo.komsu_olculeri(Y, m)
    ks = o["kenar_sayisi"]["dagilim"]
    n = int(m.sum())
    r = {"n": n, "uzama_med": o["uzama"]["medyan"], "uzama_p95": o["uzama"]["p95"], "uzama_maks": o["uzama"]["maks"],
         "kisa_p5": o["kisa_kenar_orani"]["p5"], "kisa_min": o["kisa_kenar_orani"]["min"],
         "k567": (ks.get("5", 0) + ks.get("6", 0) + ks.get("7", 0)) / max(n, 1), "ters_kose": n - o["ters_kose_sayisi"]["0"]}
    try:
        r["rL_p95"] = k["uzunluk_orani"]["p95"]
        r["rL_max"] = k["uzunluk_orani"]["maks"]
        r["rL_yuzici_p95"] = k["yuz_ici"]["uzunluk_orani"]["p95"]
    except Exception:
        pass
    return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("vtk")
    ap.add_argument("--bolge-dosyasi", default=os.path.join(ROOT, "docs", "yuzey_temel", "bolgeler.json"))
    ap.add_argument("--yuz-kirilimi", default=None)
    ap.add_argument("--alan-alti", type=float, default=None)
    ap.add_argument("--json", default=None)
    ap.add_argument("--poly", default=None)
    ap.add_argument("--olcek", type=float, default=0.001)
    a = ap.parse_args()
    Y = yo.ucgen_yuzey_oku(a.vtk)
    out = {"ucgen": int(Y.n)}
    print("ucgen", Y.n)
    G = Y.geo()
    for bm in json.load(open(a.bolge_dosyasi))["bolgeler"]:
        B = yo.Bolge(bm)
        m, _ = B.maske(Y)
        r = ozet(Y, m)
        out[B.ad] = r
        print(B.ad, json.dumps({k: (round(v, 3) if isinstance(v, float) else v) for k, v in (r or {}).items()}))
        if a.alan_alti is not None and B.ad == (a.yuz_kirilimi or B.ad):
            A = G["A"] if "A" in G else None
            if A is None:
                continue
            faces = np.unique(Y.cad[m])
            ince = [f for f in faces if A[m & (Y.cad == f)].sum() < a.alan_alti]
            mi = m & np.isin(Y.cad, ince)
            for ad, mm in (("  ince_serit", mi), ("  serit_haric", m & ~mi)):
                r2 = ozet(Y, mm)
                out[B.ad + ad.strip().join(["_", ""])] = r2
                print(ad, len(ince) if "ince" in ad else "", json.dumps({k: (round(v, 3) if isinstance(v, float) else v) for k, v in (r2 or {}).items()}))
        if a.yuz_kirilimi == B.ad and a.alan_alti is None:
            for f in np.unique(Y.cad[m]):
                r2 = ozet(Y, m & (Y.cad == f))
                print("  yuz", f, json.dumps({k: (round(v, 3) if isinstance(v, float) else v) for k, v in (r2 or {}).items()}))
    if a.poly:
        Yp, _ = yo.poly_duvar_oku(a.poly, a.olcek)
        yo.cad_yuz_ata(Yp, Y)
        Gp = Yp.geo()
        Atri = G["A"]
        print("cokgen (iii)", Yp.n)
        for bm in json.load(open(a.bolge_dosyasi))["bolgeler"]:
            B = yo.Bolge(bm)
            m, _ = B.maske(Yp)
            r = ozet_poly(Yp, m)
            out["poly_" + B.ad] = r
            print(B.ad, json.dumps({k: (round(v, 3) if isinstance(v, float) else v) for k, v in (r or {}).items()}))
            if a.alan_alti is not None and B.ad == (a.yuz_kirilimi or B.ad):
                mt, _ = B.maske(Y)
                ince = [f for f in np.unique(Y.cad[mt]) if Atri[mt & (Y.cad == f)].sum() < a.alan_alti]
                mi = m & np.isin(Yp.cad, ince)
                for ad, mm in (("ince_serit", mi), ("serit_haric", m & ~mi)):
                    r2 = ozet_poly(Yp, mm)
                    out["poly_" + B.ad + "_" + ad] = r2
                    print("  " + ad, json.dumps({k: (round(v, 3) if isinstance(v, float) else v) for k, v in (r2 or {}).items()}))
    if a.json:
        json.dump(out, open(a.json, "w"), indent=1)


if __name__ == "__main__":
    main()
