#!/usr/bin/env python3
"""Asama basina paralel oran ve Amdahl tahmini (PM_PROF=1 gunlugunden; TAHMINDIR, olcum degildir).

Girdi: PM_PROF=1 ile (tercihen PM_THREADS=1) kosulmus bir gunluk.  Her asama icin
  W   duvar suresi ([STAGE] ... end <s>s)
  P   paralel bolgelerde gecen sure ([PROF] <AD> paralel_bolge_s=...; ParScope: N cekirdekte ~P/N)
  O   sirali (runOrdered) gecislerin suresi: iyilestirici taramalari ("optimiser: sweeps (point visits)"), 1 is
      parcacigiyla seri yolda kosar; N is parcacigiyla en fazla min(N, ziyaret / kritik_yol) kat hizlanir
      ([PROF] <AD> sirali_tarama ... paralellik_ust_siniri=B)
  S   geri kalan seri kod = W - P - O
Tahmin:  T(N) = S + O / min(N, B) + P / N   (bellek bant genisligi, yuk dengesizligi ve OpenMP ek yuku yok sayilir:
iyimser bir alt sinir).  --olcek K: hucre sayisi K kat buyuk bir ag icin sureler K ile carpilir (dogrusal varsayim).

Ornek:  PM_PROF=1 PM_THREADS=1 ./polyMesher buyuk.cfg > prof1.txt
        python3 tools/amdahl.py prof1.txt --n 24 --olcek 29.3
"""
import argparse
import re

ASAMALAR = ("POLY", "BLJOIN", "POLYQUALITY", "PLANAR", "CHECK", "WRITE")


def oku(yol):
    W, P, O, B = {}, {}, {}, {}
    asama = None
    for ln in open(yol, errors="replace"):
        m = re.match(r"\[STAGE\] (\S+) end ([0-9.]+)s", ln)
        if m:
            W[m.group(1)] = float(m.group(2))
        m = re.match(r"\[PROF\] (\S+) paralel_bolge_s=([0-9.]+)", ln)
        if m:
            P[m.group(1)] = float(m.group(2))
        m = re.match(r"\[PROF\] (\S+) sirali_tarama .*paralellik_ust_siniri=([0-9.]+)", ln)
        if m:
            B[m.group(1)] = float(m.group(2))
        m = re.match(r"\[PROF\] (\S+)\s+optimiser: sweeps \(point visits\)\s+([0-9.]+)s", ln)
        if m:
            O[m.group(1)] = float(m.group(2))
    return W, P, O, B


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("gunluk")
    ap.add_argument("--n", type=int, default=24)
    ap.add_argument("--olcek", type=float, default=1.0)
    ap.add_argument("--md", action="store_true")
    a = ap.parse_args()
    W, P, O, B = oku(a.gunluk)
    k = a.olcek
    print("| asama | W s | P s (paralel) | O s (sirali gecis) | B | S s (seri) | paralel oran (P+O)/W | T(1) tahmini s | T(%d) tahmini s | hizlanma |" % a.n)
    print("|---|---|---|---|---|---|---|---|---|---|")
    top1 = topN = 0.0
    for s in ASAMALAR:
        if s not in W:
            continue
        w, p, o, b = W[s], P.get(s, 0.0), O.get(s, 0.0), B.get(s, 1.0)
        sr = max(0.0, w - p - o)
        t1 = k * w
        tn = k * (sr + o / max(1.0, min(a.n, b)) + p / a.n)
        top1 += t1
        topN += tn
        print("| %s | %.2f | %.2f | %.2f | %.1f | %.2f | %.2f | %.1f | %.1f | %.1fx |" % (s, w, p, o, b, sr, (p + o) / w if w else 0, t1, tn, t1 / tn if tn else 0))
    print("| toplam (POLY..WRITE) | | | | | | | %.1f | %.1f | %.1fx |" % (top1, topN, top1 / topN if topN else 0))


if __name__ == "__main__":
    main()
