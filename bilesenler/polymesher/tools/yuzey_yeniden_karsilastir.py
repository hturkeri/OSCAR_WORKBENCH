#!/usr/bin/env python3
"""Yuzey agi yeniden kullanimi (surfaceSave / surfaceLoad) icin bayt-ozdesligi ve sure karsilastirmasi.

Her durum (cfg) icin:
  A  = tam hacim kosusu (surfaceLoad yok)                      -> referans
  S  = yuzey kosusu: cfg + surfaceOnly + surfaceSave <dosya>  (GUI'nin yuzey adimi gibi)
  B  = hacim kosusu: cfg + surfaceLoad <dosya>
A ile B'nin yazdigi butun dosyalar (polyMesh points/faces/owner/neighbour/boundary, Fluent .msh, bl_kayit.json,
kap_arayuz.csv, duzlem_parcalar.json, ...) bayt bayt, gunlugun sonuc satirlari (sureler ve yeniden kullanim satirlari
disinda) satir satir karsilastirilir; B'nin gunlugunde '[SURFACE] yeniden_kullanim=' degeri --bekle ile denetlenir.
polyMesher_kayit.json cfg metni / sha256 ve yeniden-kullanim alanlari cikarilarak karsilastirilir.

Ornekler (deponun kokunden):
  python3 tools/yuzey_yeniden_karsilastir.py --durum run/kutu.cfg --durum run/new3ar.cfg
  python3 tools/yuzey_yeniden_karsilastir.py --durum run/kutu.cfg --ayar "faceSizing local; surfaceGrowth 1.2"
  python3 tools/yuzey_yeniden_karsilastir.py --durum run/kutu.cfg --yuzey-ayar "minSize 0.05" --bekle hayir
  python3 tools/yuzey_yeniden_karsilastir.py --durum run/kutu.cfg --hacim-ayar "layers n 2 growth 1.2 transition 0.272 patches walls"
  python3 tools/yuzey_yeniden_karsilastir.py --durum run/kutu.cfg --bozma kes --bekle hayir
  python3 tools/yuzey_yeniden_karsilastir.py --durum run/sahip/mesh.cfg --gui-yuzey --tekrar 3 --md /tmp/x.md

--ayar        A, S ve B'nin hepsine eklenen satirlar ("a b; c d"; ayni anahtarin onceki satirlari silinir, "-anahtar": sil)
--yuzey-ayar  yalniz S'ye eklenir (kayitli yuzey farkli ayarla uretilmis olur: B yeniden uretmeli, B == A)
--hacim-ayar  A ve B'ye eklenir, S'ye eklenmez (yalniz hacim ayari degisti: B yeniden kullanmali, B == A)
--geometri-degistir  S'den sonra geometri dosyasinin bir kopyasi (bir yorum satiri eklenmis) kullanilir: B yeniden uretmeli
--bozma kes|boz|sil|bos   S'nin dosyasi kesilir / bir bayti degistirilir / silinir / bosaltilir: B yeniden uretmeli
--gui-yuzey   S'nin cfg'si GUI'nin surface.cfg'si gibi kurulur (yalniz ortak / yuzey anahtarlari; tetAlgorithm, layers ... yok)
--is-parcacigi / --yuzey-is-parcacigi   A,B / S icin PM_THREADS (OMP_NUM_THREADS)
--yuzey-ikili DOSYA   S baska bir ikiliyle kosulur (or. bir bayt eklenmis kopya: B 'program farkli' ile yeniden uretmeli)
--kayit-etkisi        ayrica: surfaceSave'li tam hacim kosusu (A + surfaceSave) == A (kaydetmek sonucu degistirmez)
Cikis kodu: bir fark veya beklenmeyen yeniden kullanim karari varsa 1.
"""
import argparse
import os
import re
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import perf_karsilastir as pk  # noqa: E402

# GUI surface.cfg (polymesher_gui._cfg_lines, surface_only=True): the common lines + surface options
GUI_YUZEY = {"geometry", "scale", "minSize", "maxSize", "growthRate", "curvatureAngle", "faceSizing", "faceSizeRatio",
             "featureAngle", "maxNonOrtho", "maxSkewness", "defaultPatch", "threads", "maxCellSize", "patch", "periodic",
             "faceSize", "bodySize", "boi", "boiBody", "surfaceCurvature", "surfaceGrowth", "gapCells", "gapAngle",
             "narrowFaceCells", "surfaceImprove", "surfaceImproveSweeps", "surfaceImproveGain", "featureEdges"}

KAYIT_ALAN = re.compile(r'\s*"yuzey_yeniden_kullanim": \{.*\},\n')


def gunluk_normal(metin):
    """perf_karsilastir.gunluk_normal + yeniden kullanim satirlari / notu cikarilir."""
    out = []
    for ln in pk.gunluk_normal(metin):
        if ln.startswith("[SURFACE] yeniden_kullanim=") or ln.startswith("[SURFACE] kayit "):
            continue
        if ln.startswith("[STAGE] SURFACE end"):
            ln = re.sub(r" yeniden_kullanim=\S+", "", ln)
        out.append(ln)
    return out


def kayit_normal(metin):
    metin = pk.kayit_normal(metin)
    metin = re.sub(r'"cfg": \{.*?\},\n', '"cfg": <cfg>,\n', metin, flags=re.S)
    metin = KAYIT_ALAN.sub("\n", metin)
    metin = re.sub(r'"not": "yeniden_kullanim=(evet|hayir)"', '"not": ""', metin)
    return metin


def karsilastir(dA, dB, gA, gB):
    fark = []
    fa, fb = pk.dosyalar(dA), pk.dosyalar(dB)
    fa = [f for f in fa if not f.endswith((".pmsurf",))]
    fb = [f for f in fb if not f.endswith((".pmsurf",))]
    if fa != fb:
        fark.append("dosya listesi farkli: yalniz A %s, yalniz B %s" % (sorted(set(fa) - set(fb)), sorted(set(fb) - set(fa))))
    n = 0
    import filecmp
    for f in sorted(set(fa) & set(fb)):
        a, b = os.path.join(dA, f), os.path.join(dB, f)
        n += 1
        if os.path.basename(f) in pk.ZAMANLI_DOSYA:
            if kayit_normal(open(a, errors="replace").read()) != kayit_normal(open(b, errors="replace").read()):
                fark.append("%s (sureler, cfg ve yeniden-kullanim alani disinda) farkli" % f)
        elif not filecmp.cmp(a, b, shallow=False):
            fark.append("%s farkli" % f)
    la, lb = gunluk_normal(gA), gunluk_normal(gB)
    if la != lb:
        for i, (x, y) in enumerate(zip(la, lb)):
            if x != y:
                fark.append("gunluk satir %d: A '%s' | B '%s'" % (i + 1, x[:160], y[:160]))
                break
        else:
            fark.append("gunluk uzunlugu farkli: %d / %d satir" % (len(la), len(lb)))
    return fark, n


def bol(s):
    return [x.strip() for x in (s or "").split(";") if x.strip()]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--yeni", default="./polyMesher")
    ap.add_argument("--yuzey-ikili", default="")
    ap.add_argument("--kayit-etkisi", action="store_true")
    ap.add_argument("--durum", action="append", required=True)
    ap.add_argument("--ayar", default="")
    ap.add_argument("--yuzey-ayar", default="")
    ap.add_argument("--hacim-ayar", default="")
    ap.add_argument("--geometri-degistir", action="store_true")
    ap.add_argument("--bozma", choices=["", "kes", "boz", "sil", "bos"], default="")
    ap.add_argument("--gui-yuzey", action="store_true")
    ap.add_argument("--bekle", choices=["evet", "hayir"], default="evet")
    ap.add_argument("--is-parcacigi", type=int, default=0)
    ap.add_argument("--yuzey-is-parcacigi", type=int, default=0)
    ap.add_argument("--tekrar", type=int, default=1, help="A ve B kac kez kosulsun (sureler: en kucuk)")
    ap.add_argument("--is-dizini", default="/tmp/yuzey_yeniden")
    ap.add_argument("--sakla", action="store_true")
    ap.add_argument("--md", default="")
    ap.add_argument("--etiket", default="")
    a = ap.parse_args()

    hata = 0
    satirlar = []
    for cfg in a.durum:
        ad = os.path.splitext(os.path.basename(cfg))[0]
        kok = os.path.join(a.is_dizini, ad)
        os.makedirs(kok, exist_ok=True)
        kayit = os.path.join(kok, "kayit", "surface.pmsurf")
        shutil.rmtree(os.path.dirname(kayit), ignore_errors=True)
        os.makedirs(os.path.dirname(kayit))
        ortak = bol(a.ayar)
        # S: surface run (as the GUI's surface step)
        s_ek = ortak + bol(a.yuzey_ayar) + ["surfaceOnly surface.vtk", "surfaceSave " + kayit]
        s_cfg = cfg
        if a.gui_yuzey:
            satir = [l for l in open(cfg).read().splitlines() if l.split() and (l.split()[0] in GUI_YUZEY or l.startswith("#"))]
            s_cfg = os.path.join(os.path.dirname(os.path.abspath(cfg)), "_gui_yuzey_" + os.path.basename(cfg))
            with open(s_cfg, "w") as f:
                f.write("\n".join(satir) + "\n")
        try:
            rS = pk.kos(a.yuzey_ikili or a.yeni, s_cfg, s_ek, os.path.join(kok, "S"), a.yuzey_is_parcacigi, {})
        finally:
            if a.gui_yuzey:
                os.remove(s_cfg)
        if rS["kod"] != 0 or not os.path.isfile(kayit):
            print("  HATA %s: yuzey kosusu basarisiz (kod %d) veya kayit yok" % (ad, rS["kod"]))
            print("\n".join(rS["gunluk"].splitlines()[-8:]))
            hata = 1
            continue
        if a.bozma == "sil":
            os.remove(kayit)
        elif a.bozma == "kes":
            with open(kayit, "r+b") as f:
                f.truncate(os.path.getsize(kayit) // 2)
        elif a.bozma == "bos":
            open(kayit, "wb").close()
        elif a.bozma == "boz":
            with open(kayit, "r+b") as f:
                f.seek(os.path.getsize(kayit) - 1000)
                b = f.read(1)
                f.seek(-1, 1)
                f.write(bytes([b[0] ^ 0x55]))
        v_ek = ortak + bol(a.hacim_ayar)
        b_ek = list(v_ek)
        geo_kopya = None
        if a.geometri_degistir:  # B (and its reference A) use a geometry file whose content differs (one extra comment line)
            geo_satir = [l for l in open(cfg).read().splitlines() if l.split() and l.split()[0] == "geometry"][0]
            geo = os.path.join(os.path.dirname(os.path.abspath(cfg)), geo_satir.split(None, 1)[1].strip())
            geo_kopya = os.path.join(kok, "degisik_" + os.path.basename(geo))
            data = open(geo, "rb").read()
            with open(geo_kopya, "wb") as f:
                f.write(data.replace(b"ISO-10303-21;", b"ISO-10303-21;\n/* degistirildi */", 1))
            v_ek = v_ek + ["geometry " + geo_kopya]
            b_ek = list(v_ek)
        b_ek.append("surfaceLoad " + kayit)
        rA, rB = [], []
        for _ in range(a.tekrar):
            rA.append(pk.kos(a.yeni, cfg, v_ek, os.path.join(kok, "A"), a.is_parcacigi, {}))
            rB.append(pk.kos(a.yeni, cfg, b_ek, os.path.join(kok, "B"), a.is_parcacigi, {}))
        fark, n = karsilastir(os.path.join(kok, "A"), os.path.join(kok, "B"), rA[-1]["gunluk"], rB[-1]["gunluk"])
        if rA[-1]["kod"] != rB[-1]["kod"]:
            fark.append("cikis kodu %d / %d" % (rA[-1]["kod"], rB[-1]["kod"]))
        if a.kayit_etkisi:  # a full run that also saves the surface writes the same mesh as a run that does not
            rK = pk.kos(a.yeni, cfg, v_ek + ["surfaceSave " + os.path.join(kok, "kayit", "tam.pmsurf")], os.path.join(kok, "K"),
                        a.is_parcacigi, {})
            fk, _ = karsilastir(os.path.join(kok, "A"), os.path.join(kok, "K"), rA[-1]["gunluk"], rK["gunluk"])
            if rK["kod"] != rA[-1]["kod"] or not os.path.isfile(os.path.join(kok, "kayit", "tam.pmsurf")):
                fk.append("surfaceSave'li tam kosu: kod %d / kayit yok" % rK["kod"])
            fark += ["(A + surfaceSave) " + x for x in fk]
            print("  surfaceSave'li tam kosu == A: %s" % ("evet" if not fk else "HAYIR"))
        m = re.search(r"^\[SURFACE\] yeniden_kullanim=(\S+).*neden=\"([^\"]*)\"", rB[-1]["gunluk"], re.M)
        karar, neden = (m.group(1), m.group(2)) if m else ("(satir yok)", "")
        if karar != a.bekle:
            fark.append("yeniden kullanim karari %s (beklenen %s): %s" % (karar, a.bekle, neden))
        durum = ("OZDES (%d dosya + gunluk)" % n) if not fark else "FARKLI"
        if fark:
            hata = 1
            for f in fark[:12]:
                print("  FARK %s: %s" % (ad, f))
        en = lambda rs, k: min(r[k] for r in rs)  # noqa: E731
        asamaA = min(r["asama"].get("SURFACE", 0) for r in rA)
        asamaB = min(r["asama"].get("SURFACE", 0) for r in rB)
        satir = {"durum": ad, "ayar": "; ".join(bol(a.ayar) + ["Y:" + x for x in bol(a.yuzey_ayar)] + ["H:" + x for x in bol(a.hacim_ayar)]
                                                + (["geometri degisti"] if a.geometri_degistir else []) + (["bozma " + a.bozma] if a.bozma else [])
                                                + (["PM_THREADS %d" % a.is_parcacigi] if a.is_parcacigi else [])
                                                + (["S PM_THREADS %d" % a.yuzey_is_parcacigi] if a.yuzey_is_parcacigi else [])
                                                + (["S: GUI surface.cfg"] if a.gui_yuzey else [])
                                                + (["S: baska ikili"] if a.yuzey_ikili else [])
                                                + (["+ A surfaceSave'li == A"] if a.kayit_etkisi else [])),
                 "karar": karar, "neden": neden, "sonuc": durum, "nA": len(rA),
                 "surfA": asamaA, "surfB": asamaB, "duvarA": en(rA, "duvar"), "duvarB": en(rB, "duvar"),
                 "cpuA": en(rA, "cpu"), "cpuB": en(rB, "cpu"), "rssA": en(rA, "rss_mb"), "rssB": en(rB, "rss_mb"),
                 "duvarS": rS["duvar"], "surfS": rS["asama"].get("SURFACE", 0)}
        satirlar.append(satir)
        print("%-10s %-40s karar=%-5s SURFACE A %6.2f B %6.2f | duvar A %7.2f B %7.2f | CPU A %7.2f B %7.2f | RSS A %5.0f B %5.0f MB | %s%s" % (
            ad, satir["ayar"][:40], karar, asamaA, asamaB, satir["duvarA"], satir["duvarB"], satir["cpuA"], satir["cpuB"],
            satir["rssA"], satir["rssB"], durum, ("  neden: " + neden) if karar != "evet" else ""))
        sys.stdout.flush()
        if not a.sakla:
            shutil.rmtree(kok, ignore_errors=True)
    if a.md:
        with open(a.md, "a") as f:
            for s in satirlar:
                f.write("| %s | %s | %s | %s | %.2f | %.2f | %.2f | %.2f | %.2f | %.2f | %.0f | %.0f | %d | %s |\n" % (
                    s["durum"], s["ayar"] or "-", s["karar"], s["neden"], s["surfA"], s["surfB"], s["duvarA"], s["duvarB"],
                    s["cpuA"], s["cpuB"], s["rssA"], s["rssB"], s["nA"], s["sonuc"]))
    print("SONUC: %s" % ("FARK VAR" if hata else "fark yok"))
    return hata


if __name__ == "__main__":
    sys.exit(main())
