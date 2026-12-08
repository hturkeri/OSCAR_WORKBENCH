#!/usr/bin/env python3
"""Performans / bayt-ozdesligi karsilastirmasi: referans ikili ile yeni ikili.

Her durum (cfg) icin iki ikiliyi ayri gecici dizinlerde calistirir, yazilan butun dosyalari
(OpenFOAM polyMesh: points, faces, owner, neighbour, boundary, ...; Fluent .msh; bl_kayit.json;
kap_arayuz.csv; duzlem_parcalar.json; ...) bayt bayt karsilastirir, gunlugun sonuc satirlarini
(sure rakamlari disinda) karsilastirir ve asama surelerini / CPU / tepe RSS degerlerini tablolar.

Ornekler (deponun kokunden):
  python3 tools/perf_karsilastir.py --ref ./polyMesher_ref --yeni ./polyMesher \\
      --durum run/kutu.cfg --durum run/new3ar.cfg --is-parcacigi 1,2,4 --tekrar 3
  python3 tools/perf_karsilastir.py --ref A --yeni B --durum run/kutu.cfg --ayar "planarStrict on" --ayar "capSeed off"

--ayar "anahtar deger": cfg'nin sonuna eklenen satir (ayni anahtarin onceki satirlari silinir; "-anahtar": yalniz
sil, or. "-layers" katmansiz kosu); birden cok --ayar
ayri ayri (her biri kendi kosusu) denenir; "a b; c d" ile bir kosuda birden cok satir verilir.
--yalniz-yeni: referans kosulmaz (yalniz olcum).  --md DOSYA: tabloyu Markdown olarak da yazar.
Cikis kodu: bir fark varsa 1.
"""
import argparse
import filecmp
import os
import re
import shutil
import subprocess
import sys
import time

SURE = re.compile(r"\d+(?:\.\d+)?(?:e[-+]?\d+)?\s?s\b")
ASAMA = re.compile(r"^\[STAGE\] (\S+) end ([0-9.]+)s")
# zamanlama / tanilama satirlari: karsilastirmaya girmez
ATLA = ("  time ", "[PROF]", "Info    : Done", "Info    : [", "RESULT:")
ZAMANLI_DOSYA = ("polyMesher_kayit.json",)  # asama surelerini icerir: sureler silinerek karsilastirilir


# [STAGE] ... end satirinin CPU / is parcacigi anahtarlari (yeni ikililer yazar, eskiler yazmaz): karsilastirmaya girmez
ASAMA_CPU = re.compile(r" cpu_s=\S+| is_parcacigi=\S+")


def gunluk_normal(metin):
    out = []
    for ln in metin.splitlines():
        if ln.startswith(ATLA) and not ln.startswith("RESULT:"):
            continue
        if ln.startswith("[STAGE] "):
            ln = ASAMA_CPU.sub("", ln)
        out.append(SURE.sub("<s>", ln))
    return out


YENI_ANAHTAR = ("planarColoring", "optimizeColoring", "cleanupPartial", "surfaceCleanup", "cadFeatures")  # referansta olmayan cfg anahtarlari: kayitta ve cfg metninde yok sayilir


def kayit_normal(metin):
    # polyMesher_kayit.json: sayisal sure alanlari ("sure_s": 1.23, "sec": ...) ve duvar saati
    metin = re.sub(r'("(?:sure|sure_s|sec|saniye|toplam_s|zaman|tarih|wall|cpu)[^"]*":\s*)("[^"]*"|[-0-9.e+]+)', r"\1<t>", metin)
    for k in YENI_ANAHTAR:
        metin = re.sub(r',?\s*"%s":\s*(true|false)' % k, "", metin)
        metin = re.sub(r"%s (on|off|first|onFail)\\n" % k, "", metin)
    # cfg dosyasinin ozeti (sha256) ek satirla degisir: ozetler yok sayilir
    metin = re.sub(r'("cfg":\s*\{"yol":\s*"[^"]*",\s*"sha256":\s*)"[0-9a-f]*"', r"\1<sha>", metin)
    return metin


def kos(ikili, cfg_yolu, ek_satirlar, is_dizini, is_parcacigi, ortam_ek):
    """Bir kosu: cfg'nin dizinindeki dosyalar baglanir, cikti is_dizini'ne yazilir."""
    if os.path.isdir(is_dizini):
        shutil.rmtree(is_dizini)
    os.makedirs(is_dizini)
    kaynak = os.path.dirname(os.path.abspath(cfg_yolu))
    for ad in os.listdir(kaynak):
        tam = os.path.join(kaynak, ad)
        if os.path.isfile(tam) and not ad.endswith(".cfg") and not ad.endswith(".msh"):
            os.symlink(tam, os.path.join(is_dizini, ad))
    satirlar = open(cfg_yolu).read().splitlines()
    for ek in ek_satirlar:
        if ek.startswith("-"):  # "-anahtar": bu anahtarin satirlarini sil (or. "-layers": katmansiz)
            satirlar = [s for s in satirlar if not (s.split() and s.split()[0] == ek[1:].strip())]
            continue
        anahtar = ek.split()[0]
        if anahtar not in ("patch", "periodic", "output", "boi", "faceSize"):
            satirlar = [s for s in satirlar if not (s.split() and s.split()[0] == anahtar)]
        satirlar.append(ek)
    cfg_ad = os.path.basename(cfg_yolu)
    with open(os.path.join(is_dizini, cfg_ad), "w") as f:
        f.write("\n".join(satirlar) + "\n")
    ortam = dict(os.environ)
    ortam.pop("PM_DIAG", None)
    if is_parcacigi:
        ortam["PM_THREADS"] = str(is_parcacigi)
        ortam["OMP_NUM_THREADS"] = str(is_parcacigi)
    ortam.update(ortam_ek)
    t0 = time.time()
    with open(os.path.join(is_dizini, "_gunluk.txt"), "w") as lg:
        p = subprocess.Popen([os.path.abspath(ikili), cfg_ad], cwd=is_dizini, stdout=lg, stderr=subprocess.STDOUT, env=ortam)
        _, durum, ru = os.wait4(p.pid, 0)
    duvar = time.time() - t0
    gunluk = open(os.path.join(is_dizini, "_gunluk.txt"), errors="replace").read()
    asama = {}
    for ln in gunluk.splitlines():
        m = ASAMA.match(ln)
        if m:
            asama[m.group(1)] = float(m.group(2))
    return {
        "kod": os.WEXITSTATUS(durum) if os.WIFEXITED(durum) else -1,
        "duvar": duvar,
        "cpu": ru.ru_utime + ru.ru_stime,
        "rss_mb": ru.ru_maxrss / 1024.0,
        "asama": asama,
        "gunluk": gunluk,
    }


def dosyalar(kok):
    out = []
    for d, _, fs in os.walk(kok):
        for f in fs:
            tam = os.path.join(d, f)
            if os.path.islink(tam) or f == "_gunluk.txt" or f.endswith(".cfg"):
                continue
            out.append(os.path.relpath(tam, kok))
    return sorted(out)


def karsilastir(dA, dB, gA, gB):
    """Fark listesi (bos = ozdes) ve karsilastirilan dosya sayisi."""
    fark = []
    fa, fb = dosyalar(dA), dosyalar(dB)
    if fa != fb:
        fark.append("dosya listesi farkli: yalniz ref %s, yalniz yeni %s" % (sorted(set(fa) - set(fb)), sorted(set(fb) - set(fa))))
    n = 0
    for f in sorted(set(fa) & set(fb)):
        a, b = os.path.join(dA, f), os.path.join(dB, f)
        n += 1
        if os.path.basename(f) in ZAMANLI_DOSYA:
            if kayit_normal(open(a, errors="replace").read()) != kayit_normal(open(b, errors="replace").read()):
                fark.append("%s (sureler disinda) farkli" % f)
        elif not filecmp.cmp(a, b, shallow=False):
            fark.append("%s farkli" % f)
    la, lb = gunluk_normal(gA), gunluk_normal(gB)
    if la != lb:
        for i, (x, y) in enumerate(zip(la, lb)):
            if x != y:
                fark.append("gunluk satir %d: ref '%s' | yeni '%s'" % (i + 1, x[:160], y[:160]))
                break
        else:
            fark.append("gunluk uzunlugu farkli: %d / %d satir" % (len(la), len(lb)))
    return fark, n


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ref", default="./polyMesher_ref")
    ap.add_argument("--yeni", default="./polyMesher")
    ap.add_argument("--durum", action="append", required=True, help="cfg dosyasi (birden cok verilebilir)")
    ap.add_argument("--ayar", action="append", default=[], help='ek cfg satir(lar)i, or. "planarStrict on" (her --ayar ayri kosu)')
    ap.add_argument("--is-parcacigi", default="", help="PM_THREADS degerleri, or. 1,2,4 (bos: ortam / cfg)")
    ap.add_argument("--tekrar", type=int, default=1, help="her olcumun tekrar sayisi (en kucuk ve yayilim raporlanir)")
    ap.add_argument("--is-dizini", default="/tmp/perf_karsilastir")
    ap.add_argument("--yalniz-yeni", action="store_true")
    ap.add_argument("--ref-tekrar", type=int, default=None, help="referansin tekrar sayisi (varsayilan: --tekrar)")
    ap.add_argument("--md", default="")
    ap.add_argument("--sakla", action="store_true", help="kosu dizinlerini silme")
    ap.add_argument("--etiket", default="", help="tablodaki ikili etiketi (or. seri / omp)")
    ap.add_argument("--yeni-ayar", default="", help='yalniz yeni ikiliye verilen ek cfg satirlari ("a b; c d"), or. "planarColoring off" '
                    '(referansin tanimadigi bir anahtarin eski davranisi; bu satirlar ve kayittaki karsiligi karsilastirmaya girmez)')
    a = ap.parse_args()

    isler = [int(x) for x in a.is_parcacigi.split(",") if x.strip()] or [0]
    ayarlar = a.ayar or [""]
    satirlar, hata = [], 0
    for cfg in a.durum:
        ad = os.path.splitext(os.path.basename(cfg))[0]
        for ayar in ayarlar:
            ek = [s.strip() for s in ayar.split(";") if s.strip()]
            for nt in isler:
                olcum = {}
                dizin = {}
                for kim, ikili, tekrar in (("ref", a.ref, a.ref_tekrar or a.tekrar), ("yeni", a.yeni, a.tekrar)):
                    if kim == "ref" and a.yalniz_yeni:
                        continue
                    dizin[kim] = os.path.join(a.is_dizini, "%s_%s" % (ad, kim))
                    rs = []
                    ekk = ek + ([x.strip() for x in a.yeni_ayar.split(";") if x.strip()] if kim == "yeni" else [])
                    for _ in range(tekrar):
                        rs.append(kos(ikili, cfg, ekk, dizin[kim], nt, {}))
                    olcum[kim] = rs
                durum = "-"
                if "ref" in olcum:
                    fark, n = karsilastir(dizin["ref"], dizin["yeni"], olcum["ref"][-1]["gunluk"], olcum["yeni"][-1]["gunluk"])
                    kodlar = (olcum["ref"][-1]["kod"], olcum["yeni"][-1]["kod"])
                    if kodlar[0] != kodlar[1]:
                        fark.append("cikis kodu %d / %d" % kodlar)
                    durum = "OZDES (%d dosya + gunluk)" % n if not fark else "FARKLI"
                    if fark:
                        hata = 1
                        for f in fark[:12]:
                            print("  FARK %s [%s] nt=%s: %s" % (ad, ayar, nt, f))
                for kim in olcum:
                    rs = olcum[kim]
                    en = min(rs, key=lambda r: r["cpu"])
                    asamalar = {}
                    for r in rs:
                        for k, v in r["asama"].items():
                            asamalar[k] = min(asamalar.get(k, 1e300), v)
                    satirlar.append({
                        "durum": ad, "ayar": ayar, "nt": nt, "kim": kim, "kod": en["kod"],
                        "duvar": min(r["duvar"] for r in rs), "duvar_max": max(r["duvar"] for r in rs),
                        "cpu": min(r["cpu"] for r in rs), "cpu_max": max(r["cpu"] for r in rs),
                        "rss": min(r["rss_mb"] for r in rs), "rss_max": max(r["rss_mb"] for r in rs),
                        "asama": asamalar, "sonuc": durum if kim == "yeni" else "",
                    })
                    s = satirlar[-1]
                    print("%-10s %-22s nt=%-2s %-4s kod=%d duvar %6.2f (..%6.2f) cpu %6.2f (..%6.2f) tepeRSS %6.0f MB | PQ %5.2f PL %5.2f | %s" % (
                        ad, ayar[:22], nt or "-", kim, s["kod"], s["duvar"], s["duvar_max"], s["cpu"], s["cpu_max"], s["rss"],
                        asamalar.get("POLYQUALITY", 0), asamalar.get("PLANAR", 0), s["sonuc"]))
                    sys.stdout.flush()
                if not a.sakla:
                    for d in dizin.values():
                        shutil.rmtree(d, ignore_errors=True)
    if a.md:
        adlar = ["SURFACE", "BL", "TET", "TETREFINE", "POLY", "BLJOIN", "POLYQUALITY", "PLANAR", "CHECK", "WRITE"]
        with open(a.md, "w") as f:
            f.write("| durum | ayar | is parcacigi | ikili | duvar s (en kucuk..en buyuk) | CPU s (en kucuk..en buyuk) | tepe RSS MB | "
                    + " | ".join(adlar) + " | dosyalar |\n")
            f.write("|" + "---|" * (8 + len(adlar)) + "\n")
            for s in satirlar:
                f.write("| %s | %s | %s | %s%s | %.2f..%.2f | %.2f..%.2f | %.0f | %s | %s |\n" % (
                    s["durum"], s["ayar"] or "-", s["nt"] or "-", s["kim"], (" " + a.etiket) if a.etiket else "", s["duvar"], s["duvar_max"],
                    s["cpu"], s["cpu_max"], s["rss"], " | ".join("%.2f" % s["asama"].get(k, 0) for k in adlar), s["sonuc"]))
    print("SONUC: %s" % ("FARK VAR" if hata else "fark yok"))
    return hata


if __name__ == "__main__":
    sys.exit(main())
