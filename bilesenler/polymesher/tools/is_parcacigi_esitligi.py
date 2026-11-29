#!/usr/bin/env python3
"""Is parcacigi sayisindan bagimsizlik denetimi: ayni ikili, ayni cfg, farkli PM_THREADS.

Her is parcacigi sayisi icin ikiliyi ayri bir gecici dizinde kosturur ve yazilan butun dosyalari (OpenFOAM polyMesh,
Fluent .msh, bl_kayit.json, kap_arayuz.csv, duzlem_parcalar.json, ...) ilk kosunun dosyalariyla bayt bayt, gunlugu
sure rakamlari ve [STAGE] cpu_s= / is_parcacigi= anahtarlari silinerek karsilastirir.  Ek olarak --ikinci ile verilen
bir ikili (or. seri derleme) de ayni karsilastirmaya girer.

Ornek (deponun kokunden):
  python3 tools/is_parcacigi_esitligi.py --ikili ./polyMesher --durum run/kutu.cfg --is-parcacigi 1,2,4,8,24 \\
      --ayar "planarColoring on"
Cikis kodu: bir fark varsa 1.
"""
import argparse
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import perf_karsilastir as pk  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ikili", default="./polyMesher")
    ap.add_argument("--ikinci", default="", help="ayni karsilastirmaya girecek baska bir ikili (or. seri derleme), 1 is parcacigi")
    ap.add_argument("--durum", action="append", required=True)
    ap.add_argument("--ayar", action="append", default=[], help='ek cfg satirlari ("a b; c d": bir kosuda birden cok)')
    ap.add_argument("--is-parcacigi", default="1,2,4,8,24")
    ap.add_argument("--is-dizini", default="/tmp/is_parcacigi_esitligi")
    ap.add_argument("--ortam", action="append", default=[], help="ek ortam degiskeni AD=DEGER")
    a = ap.parse_args()
    isler = [int(x) for x in a.is_parcacigi.split(",") if x.strip()]
    ortam = dict(o.split("=", 1) for o in a.ortam)
    ek = [s.strip() for s in ";".join(a.ayar).split(";") if s.strip()]
    hata = 0
    for durum in a.durum:
        kosular = [(a.ikili, n) for n in isler] + ([(a.ikinci, 1)] if a.ikinci else [])
        ilk = None
        for i, (ikili, n) in enumerate(kosular):
            d = os.path.join(a.is_dizini, "k%d" % i)
            r = pk.kos(ikili, durum, ek, d, n, ortam)
            etiket = "%s nt=%d" % (os.path.basename(ikili), n)
            sure = " ".join("%s %.2f" % ({"POLYQUALITY": "PQ", "PLANAR": "PL"}.get(k, k), v) for k, v in r["asama"].items() if k in ("POLY", "POLYQUALITY", "PLANAR", "CHECK", "WRITE"))
            if ilk is None:
                ilk = (d, r)
                print("%-28s %-22s kod=%d duvar %6.2f cpu %6.2f | %s | referans" % (os.path.basename(durum), etiket, r["kod"], r["duvar"], r["cpu"], sure))
                continue
            fark, nd = pk.karsilastir(ilk[0], d, ilk[1]["gunluk"], r["gunluk"])
            if r["kod"] != ilk[1]["kod"]:
                fark.append("cikis kodu %d / %d" % (ilk[1]["kod"], r["kod"]))
            print("%-28s %-22s kod=%d duvar %6.2f cpu %6.2f | %s | %s" % (os.path.basename(durum), etiket, r["kod"], r["duvar"], r["cpu"], sure,
                                                                      "OZDES (%d dosya + gunluk)" % nd if not fark else "FARK: " + "; ".join(fark[:3])))
            hata += bool(fark)
            shutil.rmtree(d, ignore_errors=True)
        shutil.rmtree(ilk[0], ignore_errors=True)
    print("SONUC: %s" % ("fark yok" if not hata else "%d kosuda fark" % hata))
    return 1 if hata else 0


if __name__ == "__main__":
    sys.exit(main())
