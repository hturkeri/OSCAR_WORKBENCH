#!/usr/bin/env python3
"""Eski / yeni backend / referans karşılaştırma tablosu (Markdown), kabul_testi.py JSON çıktılarından.

Kullanım:
    python3 tools/karsilastirma_tablosu.py ETIKET=sonuc.json [ETIKET=sonuc2.json ...] [--referans] [--md f]

Her JSON'daki her test ve her BL duvarı için bir satır: tanınan/toplam, d1/d2/d3 medyanı, büyüme medyanları,
toplam (katman medyanları toplamı), min izdüşüm, hücre sayısı, OQ min ve < 0.1 sayısı.
--referans: Fluent referans mesh'ini bl_olcum ile ölçüp 'referans' satırları ekler (h5py gerekir).
"""
from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

REF = "/home/claude/pm/ref/fluent_poly_bl3_20261118/swirler_poly_bl3.msh.h5"


def _f(x, nd=4):
    return "-" if x is None else (f"{x:.{nd}f}" if isinstance(x, float) else str(x))


def satirlar(etiket, test, r):
    out = []
    bl = r.get("bl") or {}
    for y, s in (bl.get("yamalar") or {}).items():
        if not s.get("yuz_sayisi"):
            continue
        t = s.get("toplam_medyan_mm") or {}
        out.append([etiket, test, y, f"{s['taninan_yuz']}/{s['yuz_sayisi']}",
                    "/".join(_f(v) for v in s["d_medyan_mm"]), "/".join(_f(v, 3) for v in s["oran_medyan"]),
                    _f(t.get("katman_medyan_toplami")), _f(s["izdusum"]["min_mm"]),
                    str(s["izdusum"]["pozitif_olmayan_hareket"]), str(r.get("hucre", "-")), _f(r.get("oq_min")),
                    str(r.get("oq_alt_0_1", "-"))])
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("girdiler", nargs="*")
    ap.add_argument("--referans", action="store_true")
    ap.add_argument("--md")
    a = ap.parse_args(argv)
    rows = []
    if a.referans and os.path.isfile(REF):
        import bl_olcum
        m, ident = bl_olcum.mesh_oku(REF)
        out, _, _ = bl_olcum.olc(m, ["plenum_wall", "chamber_wall", "swirler_wall"], 3, 1.2, kimlik=ident)
        rows += satirlar("referans (Fluent)", "swirler_poly_bl3", {"bl": out, "hucre": m.n_cells, "oq_min": 0.2011593,
                                                                    "oq_alt_0_1": 0})
    for g in a.girdiler:
        et, path = g.split("=", 1) if "=" in g else (os.path.basename(g), g)
        J = json.load(open(path, encoding="utf-8"))
        for test, r in J["sonuclar"].items():
            rows += satirlar(et, test, r)
    hdr = ["kaynak", "test", "duvar", "tanınan/toplam (ilk N)", "d1/d2/d3.. medyan mm", "d(i+1)/d(i) medyan",
           "toplam mm", "min izdüşüm mm", "izdüşüm<=0", "hücre", "OQ min", "OQ<0.1"]
    txt = "| " + " | ".join(hdr) + " |\n|" + "---|" * len(hdr) + "\n" + \
          "".join("| " + " | ".join(r) + " |\n" for r in rows)
    if a.md:
        open(a.md, "w", encoding="utf-8").write(txt)
    print(txt)
    return 0


if __name__ == "__main__":
    sys.exit(main())
