#!/usr/bin/env python3
"""Araç doğrulaması: sahibin referans ölçümleri (BL_SARTNAME bölüm 12 ve 15) ile bl_olcum / lb_olcum
sonuçlarının yan yana karşılaştırması.  Beklenen sayılar yalnız tests/beklenen_referans.json içinde durur.

Kullanım: python3 tools/referans_karsilastir.py [--json f] [--md f]
Çıkış kodu: 0 hepsi eşleşti (9 ondalık), 1 fark var, 2 referans dosyası yok.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)

import numpy as np  # noqa: E402

import bl_olcum  # noqa: E402
import lb_olcum  # noqa: E402

BEKLENEN = os.path.join(ROOT, "tests", "beklenen_referans.json")


def basamak(a, b):
    """Eşleşen anlamlı basamak sayısı (|a-b|/|b|); tam eşit -> 'tam'."""
    if a is None or b is None:
        return "-"
    if a == b:
        return "tam"
    if b == 0:
        return f"{abs(a):.1e}"
    rel = abs(a - b) / abs(b)
    return f"{-math.log10(rel):.1f}" if rel > 0 else "tam"


def satir(ad, beklenen, olculen, nd=9):
    if isinstance(beklenen, int):
        ok = olculen == beklenen
        return [ad, str(beklenen), str(olculen), "tam" if ok else "FARK", ok]
    ok = olculen is not None and round(olculen, nd) == round(beklenen, nd)
    return [ad, f"{beklenen:.{nd}f}", "-" if olculen is None else f"{olculen:.{nd}f}", basamak(olculen, beklenen), ok]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--json")
    ap.add_argument("--md")
    a = ap.parse_args(argv)
    E = json.load(open(BEKLENEN, encoding="utf-8"))
    rows = []
    zaman = {}
    B = E["bl_mesh"]
    if not os.path.isfile(B["dosya"]):
        print("referans mesh yok:", B["dosya"])
        return 2
    t0 = time.time()
    mesh, ident = bl_olcum.mesh_oku(B["dosya"])
    t1 = time.time()
    out, yur, o = bl_olcum.olc(mesh, list(B["yamalar"]), B["N"], B["r"], kimlik=ident)
    zaman["bl_okuma_s"] = t1 - t0
    zaman["bl_yuruyus_s"] = out["sure_s"]["yuruyus"]
    zaman["bl_olcum_s"] = out["sure_s"]["olcum"]
    if ident.get("sha256") != B["sha256"]:
        rows.append(["sha256", B["sha256"][:16], ident.get("sha256", "")[:16], "FARK", False])
    for y, e in B["yamalar"].items():
        s = out["yamalar"][y]
        rows.append([f"{y}: tanınan yüz", *satir("", e["taninan"], s["taninan_yuz"])[1:]])
        rows.append([f"{y}: toplam yüz", *satir("", e["toplam"], s["yuz_sayisi"])[1:]])
        for i in range(3):
            rows.append([f"{y}: d{i + 1} medyan mm", *satir("", e["d"][i], s["d_medyan_mm"][i])[1:]])
        for i in range(2):
            rows.append([f"{y}: d{i + 2}/d{i + 1} medyan", *satir("", e["oran"][i], s["oran_medyan"][i])[1:]])
        rows.append([f"{y}: toplam medyan mm", *satir("", e["toplam_mm"], s["toplam_medyan_mm"]["katman_medyan_toplami"])[1:]])
        rows.append([f"{y}: min izdüşüm mm", *satir("", e["min_izdusum"], s["izdusum"]["min_mm"])[1:]])
        rows.append([f"{y}: üçüncü hücre tanınmayan", *satir("", e["ucuncu_taninmayan"], s["tanınmayan_gecis"]["adet"])[1:]])
        rows.append([f"{y}: konum sapması (dx3 vs 1.2dx2) medyan", *satir("", e["konum3"], s["konum_sapmasi_medyan"][1])[1:]])
        rows.append([f"{y}: izdüşümler hepsi pozitif", "evet", "evet" if s["izdusum"]["hepsi_pozitif"] else "HAYIR",
                     "tam" if s["izdusum"]["hepsi_pozitif"] else "FARK", s["izdusum"]["hepsi_pozitif"]])
    L = E["lb"]
    if os.path.isfile(L["dosya"]):
        t0 = time.time()
        yz = lb_olcum.oku_fluent_yuzey(L["dosya"])
        Lb, m, ntri, hata = lb_olcum.lb_hesapla(yz)
        ids, _ = lb_olcum.sec(yz, "plenum_wall", -12, 3, 30.0, None, True, 5)
        zaman["lb_s"] = time.time() - t0
        rows.append(["L_b: düğüm sayısı", *satir("", L["dugum_sayisi"], int(len(ids)))[1:]])
        dL = lb_olcum.dagilim(Lb[ids])
        dh = lb_olcum.dagilim(Lb[ids] / L["A1"])
        for k in ("min", "p5", "medyan", "p95", "maks"):
            rows.append([f"L_b {k} mm", *satir("", L["L_b"][k], dL[k])[1:]])
        for k in ("min", "p5", "medyan", "p95", "maks"):
            rows.append([f"h_istenen {k} mm", *satir("", L["h_istenen"][k], dh[k])[1:]])
    w = max(len(r[0]) for r in rows)
    print(f"{'büyüklük':{w}s}  {'sahip (bölüm 12/15)':>20s}  {'araç':>20s}  {'basamak':>8s}")
    for r in rows:
        print(f"{r[0]:{w}s}  {r[1]:>20s}  {r[2]:>20s}  {r[3]:>8s}{'' if r[4] else '  <-- FARK'}")
    nok = sum(1 for r in rows if not r[4])
    print(f"\n{len(rows)} karşılaştırma, {len(rows) - nok} eşleşti (9 ondalık / tam sayı), {nok} fark.  Süreler: "
          + ", ".join(f"{k} {v:.2f}" for k, v in zaman.items()))
    if a.json:
        json.dump({"satirlar": rows, "sure_s": zaman}, open(a.json, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    if a.md:
        with open(a.md, "w", encoding="utf-8") as f:
            f.write("| büyüklük | sahip | araç | eşleşen basamak |\n|---|---:|---:|---:|\n")
            for r in rows:
                f.write(f"| {r[0]} | {r[1]} | {r[2]} | {r[3]} |\n")
    return 0 if nok == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
