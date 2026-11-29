"""polyMesher günlüklerinden BL kap -> çekirdek geçişi özet tablosu (docs/kap_gecisi.md tabloları bu araçla üretildi).

Kullanım: python3 tools/kap_ozet.py ad=log.txt [ad=log.txt ...] [--md] [--kapsam kap kap_duz ...]
Yalnız günlükte yazan sayıları okur; hiçbir değeri yeniden hesaplamaz.
"""
from __future__ import annotations

import re
import sys


def oku(yol):
    d = {"kap": {}, "halka": {}, "sc": {}}
    for l in open(yol, errors="replace"):
        m = re.match(r"\[CAPTRANS\] olcu=(q|R) kapsam=(\S+) (.*)", l)
        if m:
            d["kap"].setdefault(m.group(2), {})[m.group(1)] = dict(
                (k, float(v)) for k, v in re.findall(r"(\S+)=([-\d.e+]+)", m.group(3)))
            continue
        m = re.match(r"\[CAPTRANS\] olcu=hizalanma kapsam=(\S+) (.*)", l)
        if m:
            t = m.group(2)
            h = {}
            for ad, pat in (("l_poly", r"l_poly p50=([-\d.e+]+)"), ("t_eq", r"t_BL_eq p50=([-\d.e+]+)"),
                            ("dn_tN", r"d_n/t_N p50=([-\d.e+]+)"), ("dn_tN_p90", r"d_n/t_N p50=\S+ p90=([-\d.e+]+)"),
                            ("dt_h", r"d_t/h_kap p50=([-\d.e+]+)"), ("no_p50", r"dik_olmama_derece p50=([-\d.e+]+)"),
                            ("no_p99", r"dik_olmama_derece p50=\S+ p90=\S+ p99=([-\d.e+]+)"),
                            ("warp_p99", r"carpiklik p50=\S+ p99=([-\d.e+]+)"), ("kucuk", r"kucuk_yuzlu=(\d+)")):
                mm = re.search(pat, t)
                if mm:
                    h[ad] = float(mm.group(1))
            d["kap"].setdefault(m.group(1), {})["hiz"] = h
            continue
        m = re.match(r"\[CAPTRANS\] halka=(\d) cekirdek_hucre=(\d+) .*sonraki_halkaya n=(\d+) R p50=([\d.]+) p90=([\d.]+) p99=([\d.]+)", l)
        if m:
            d["halka"][int(m.group(1))] = {"hucre": int(m.group(2)), "p50": float(m.group(4)), "p90": float(m.group(5)),
                                           "p99": float(m.group(6))}
            continue
        m = re.match(r"\[CAPTRANS\] SC_hucre halka=(\d) n=(\d+) p50=([\d.]+) p90=([\d.]+) p99=([\d.]+)", l)
        if m:
            d["sc"][int(m.group(1))] = {"p50": float(m.group(3)), "p90": float(m.group(4)), "p99": float(m.group(5))}
            continue
        m = re.match(r"\[CAPTRANS\] sayim sutun=(\d+) kap=(\d+) yan_temas=(\d+) kapsiz_sutun=(\d+) etiket_uyusmazligi=(\d+) pozitif_olmayan_hacim=(\d+)", l)
        if m:
            d["sayim"] = [int(x) for x in m.groups()]
        m = re.match(r"\s+points (\d+)\s+faces (\d+) \(internal (\d+)\)\s+cells (\d+)", l)
        if m:
            d["hucre"], d["yuz"] = int(m.group(4)), int(m.group(2))
        m = re.search(r"BL / core join: (\d+) core cells \+ (\d+) layer cells", l)
        if m:
            d["cekirdek"], d["bl"] = int(m.group(1)), int(m.group(2))
        m = re.match(r"\s+orthogonal quality \(polyhedral.*min ([\d.]+);.*below 0.10: (\d+), below 0.20: (\d+), below 0.25: (\d+)", l)
        if m:
            d["oq_min"], d["oq_010"], d["oq_025"] = float(m.group(1)), int(m.group(2)), int(m.group(4))
        m = re.match(r"\s+non-orthogonality max ([\d.]+)", l)
        if m:
            d["no_max"] = float(m.group(1))
        m = re.match(r"\s+skewness max ([\d.]+)", l)
        if m:
            d["skew_max"] = float(m.group(1))
        m = re.match(r"\s+tet quality min ([\d.]+), below 0.1: (\d+), below 0.05: (\d+)", l)
        if m:
            d["tet_min"], d["tet_01"] = float(m.group(1)), int(m.group(2))
        m = re.match(r"RESULT: (.*?)\s+\(([\d.]+)s\)", l)
        if m:
            d["sonuc"], d["sure"] = m.group(1), float(m.group(2))
        m = re.search(r"\[STAGE\] PLANAR end .*ustu_once=(\d+) ustu_sonra=(\d+)", l)
        if m:
            d["planar"] = (int(m.group(1)), int(m.group(2)))
        m = re.match(r"\[CAPTRANS\] tohum sonuc uygulanan=(\d+)", l)
        if m:
            d["tohum"] = int(m.group(1))
    return d


def main(argv):
    md = "--md" in argv
    kapsam = ["kap"]
    if "--kapsam" in argv:
        i = argv.index("--kapsam")
        kapsam = [a for a in argv[i + 1:] if not a.startswith("--")]
        argv = argv[:i]
    runs = [a.split("=", 1) for a in argv if "=" in a]
    bas = ["kosu", "hucre", "cekirdek", "sure_s", "tohum"]
    for k in kapsam:
        bas += [f"q[{k}] p50", "p90", "p95", "p99", "max", ">3", ">5", "n"]
    bas += ["h1>2 R p50", "p90", "h2>3 R p50", "SC h1 p50", "SC h2 p50", "d_n/t_N p50", "d_t/h p50", "dik_olm p99", "OQ min", "<0.10", "<0.25",
            "no_max", "skew", "tet_min", "planar ust", "sonuc"]
    rows = []
    for ad, yol in runs:
        d = oku(yol)
        r = [ad, d.get("hucre"), d.get("cekirdek"), d.get("sure"), d.get("tohum", 0)]
        for k in kapsam:
            q = d["kap"].get(k, {}).get("q", {})
            r += [q.get("p50"), q.get("p90"), q.get("p95"), q.get("p99"), q.get("max"), q.get("ust_3"), q.get("ust_5"), q.get("n")]
        h = d["kap"].get("kap", {}).get("hiz", {})
        r += [d["halka"].get(1, {}).get("p50"), d["halka"].get(1, {}).get("p90"), d["halka"].get(2, {}).get("p50"),
              d["sc"].get(1, {}).get("p50"), d["sc"].get(2, {}).get("p50"), h.get("dn_tN"), h.get("dt_h"), h.get("no_p99"),
              d.get("oq_min"), d.get("oq_010"), d.get("oq_025"), d.get("no_max"), d.get("skew_max"), d.get("tet_min"),
              "%s>%s" % d["planar"] if "planar" in d else "-", "OK" if "valid, all" in d.get("sonuc", "") else d.get("sonuc", "?")]
        rows.append(r)

    def f(x):
        if x is None:
            return "-"
        if isinstance(x, float):
            return f"{x:.4g}" if x != int(x) or abs(x) < 1000 else str(int(x))
        return str(x)
    if md:  # satır = ölçü, sütun = koşu
        print("| ölçü | " + " | ".join(str(r[0]) for r in rows) + " |")
        print("|---|" + "---|" * len(rows))
        for i, b in enumerate(bas[1:], 1):
            print(f"| {b} | " + " | ".join(f(r[i]) for r in rows) + " |")
    else:
        for i, b in enumerate(bas):
            print(f"{b:14s} " + " ".join(f"{f(r[i]):>12s}" for r in rows))


if __name__ == "__main__":
    main(sys.argv[1:])
