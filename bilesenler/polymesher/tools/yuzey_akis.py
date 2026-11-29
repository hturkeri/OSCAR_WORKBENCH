#!/usr/bin/env python3
"""Yüzey değişikliğinin AŞAĞI AKIŞ etkisi: tam koşu loglarından (docs/yuzey_sonuc/<ad>/log_tam.txt) BL üretilebilirliği,
PLANAR, ortogonal kalite, hacim geçişi (SC), süre.  Yalnız logda yazan sayılar aktarılır; yoksa '-'.

  python3 tools/yuzey_akis.py taban a2 a4 ... [--dizin docs/yuzey_sonuc] [--yama swirler_wall] [--md cikti.md]"""
import argparse
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def al(pat, txt, grp=1, tip=float):
    m = re.search(pat, txt)
    if not m:
        return None
    try:
        return tip(m.group(grp))
    except ValueError:
        return m.group(grp)


def f(x):
    if x is None:
        return "-"
    if isinstance(x, str):
        return x
    if isinstance(x, int) or float(x).is_integer() and abs(x) >= 100:
        return str(int(x))
    return f"{x:.4g}"


def satir(ad, dizin, yama):
    p = os.path.join(dizin, ad, "log_tam.txt")
    t = open(p, errors="ignore").read()
    k = json.load(open(os.path.join(dizin, ad, "kayit.json")))
    y = re.escape(yama)
    r = {"durum": ad, "hucre": k["tam_kosu"]["hucre"], "sure_s": k["tam_kosu"]["sure_s"], "sonuc": k["tam_kosu"]["sonuc"],
         "bl_sikistirilan": al(rf"\[BL\] patch={y} .*?sikistirilan=(\d+)", t), "bl_sonlandirilan": al(rf"\[BL\] patch={y} .*?sonlandirilan=(\d+)", t),
         "bl_yuz": al(rf"\[BL\] final patch={y} .*?yuz=(\d+)", t), "bl_tam": al(rf"\[BL\] final patch={y} .*?tam=(\d+)", t),
         "bl_katmansiz": al(rf"\[BL\] final patch={y} .*?katmansiz=(\d+)", t),
         "bl_T": al(rf"\[BL\] final patch={y} .*? T=([\d.eE+-]+)", t), "bl_d1": al(rf"\[BL\] final patch={y} .*? d1=([\d.eE+-]+)", t),
         "bl_min_izdusum": al(rf"\[BL\] final patch={y} .*?min_izdusum=([\d.eE+-]+)", t),
         "bl_poz_olmayan": al(rf"\[BL\] final patch={y} .*?pozitif_olmayan_izdusum=(\d+)", t),
         "planar_ustu_sonra": al(r"\[PLANAR\] yuz=.*?ustu_sonra=(\d+)", t), "planar_yuz": al(r"\[PLANAR\] yuz=(\d+)", t),
         "planar_en_kotu": al(r"\[PLANAR\] yuz=.*?en_kotu=([\d.eE+-]+)", t),
         "nonortho_max": None, "oq_min": None, "oq_alti_0_1": None,
         "sc_p50": al(r"olcu=SC_hucre kapsam=tum .*?p50=([\d.eE+-]+)", t), "sc_p95": al(r"olcu=SC_hucre kapsam=tum .*?p95=([\d.eE+-]+)", t),
         "sc_p99": al(r"olcu=SC_hucre kapsam=tum .*?p99=([\d.eE+-]+)", t), "sc_max": al(r"olcu=SC_hucre kapsam=tum .*? max=([\d.eE+-]+)", t),
         "blcore_p50": al(r"olcu=R_yuz kapsam=BL-core .*?p50=([\d.eE+-]+)", t), "blcore_p95": al(r"olcu=R_yuz kapsam=BL-core .*?p95=([\d.eE+-]+)", t),
         "blcore_max": al(r"olcu=R_yuz kapsam=BL-core .*? max=([\d.eE+-]+)", t),
         "tetq_min": al(r"\[TETQ\] .*?min=([\d.eE+-]+)", t)}
    m = re.findall(r"non-orthogonality max ([\d.]+)", t)
    if m:
        r["nonortho_max"] = float(m[-1])
    m = re.findall(r"orthogonal quality \(polyhedral, larger is better\): min (-?[\d.]+);.*?cells below 0\.10: (\d+)", t)
    if m:
        r["oq_min"], r["oq_alti_0_1"] = float(m[-1][0]), int(m[-1][1])
    return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("adlar", nargs="+")
    ap.add_argument("--dizin", default=os.path.join(ROOT, "docs", "yuzey_sonuc"))
    ap.add_argument("--yama", default="swirler_wall")
    ap.add_argument("--md", default=None)
    a = ap.parse_args()
    R = [satir(ad, a.dizin, a.yama) for ad in a.adlar]
    cols = [("durum", "durum"), ("hucre", "hücre"), ("sure_s", "süre [s] (tek koşu)"), ("sonuc", "sonuç"),
            ("bl_yuz", f"BL duvar yüzü ({a.yama})"), ("bl_tam", "tam katman"), ("bl_katmansiz", "katmansız"), ("bl_sikistirilan", "sıkıştırılan kolon"),
            ("bl_sonlandirilan", "sonlandırılan"), ("bl_d1", "d1 [mm]"), ("bl_T", "T [mm]"), ("bl_min_izdusum", "min duvar-normal izdüşümü"),
            ("bl_poz_olmayan", "pozitif olmayan izdüşüm"), ("tetq_min", "tet gamma min"), ("planar_yuz", "yüz (toplam)"),
            ("planar_ustu_sonra", "PLANAR tolerans üstü kalan"), ("planar_en_kotu", "PLANAR en kötü W"), ("nonortho_max", "non-ortho maks [°]"),
            ("oq_min", "ortogonal kalite min"), ("oq_alti_0_1", "OQ < 0.1 hücre"), ("sc_p50", "SC p50"), ("sc_p95", "SC p95"), ("sc_p99", "SC p99"),
            ("sc_max", "SC maks"), ("blcore_p50", "BL-core R p50"), ("blcore_p95", "BL-core R p95"), ("blcore_max", "BL-core R maks")]
    lines = ["| ölçü | " + " | ".join(r["durum"] for r in R) + " |", "|---|" + "---|" * len(R)]
    for k, ad in cols[1:]:
        lines.append(f"| {ad} | " + " | ".join(f(r.get(k)) for r in R) + " |")
    out = "\n".join(lines)
    print(out)
    if a.md:
        open(a.md, "w").write("# Aşağı akış etkisi (tools/yuzey_akis.py; kaynak: log_tam.txt, kayit.json)\n\n" + out + "\n")


if __name__ == "__main__":
    main()
