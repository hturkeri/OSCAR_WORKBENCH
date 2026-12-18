#!/usr/bin/env python3
"""Yerel yeniden ağ (pmyerel) uçtan uca ölçümü: tam ağ -> tek seferlik bölgeli kuruluş -> yerel yeniden ağ.

  python3 bench/e2e_yerel.py --pm <polyMesher> --is <iş dizini> [--L 120] [--maxsize 1.0] [--r 4] [--tekrar 1]

Geometri: L x 20 x 20 kutu, z boyunca silindirik delik (gmsh Python modülüyle üretilir; yalnız bu betikte gerekir).
  iterasyon 0: delik (L/2, r)            -> tek parça ağ
  iterasyon 1: delik 1.0 kaydı           -> tek seferlik bölgeli kuruluş (bütün bölgeler)
  iterasyon 2: delik 0.5 kaydı, r - 0.5  -> yalnız tasarım bölgesi
  karşılaştırma: iterasyon 2 geometrisinin tek parça tam ağı (ayrı durum dizini)
Denetimler (biri tutmazsa çıkış kodu 1): pmyerel.denetim (kapalı hücre, kenar-yüz topolojisi, sıra, yama, kalite sınırı),
pmgui.meshio_poly.validate_mesh (bağımsız doğrulayıcı), hucreEslesme (korunan hücre merkez / hacimleri önceki ağla aynı),
korunan hücre sayısı = sabit bölgelerin hücre sayısı. Kesim düzlemi çevresindeki kalite tools/a0_kalite.py ile raporlanır.
Çıktı: stdout'a JSON (özet tablo stderr'e).
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, KOK)

CFG = """geometry g.step
scale 0.001
mesher mimesh
maxSize {maxsize}
patch inlet type inlet faces 1
patch outlet type outlet faces 6
patch walls type wall faces 2 3 4 5 7
layers n 3 growth 1.2 transition 0.272 patches walls
output openfoam vakaCase
"""


def uret(yol, cx, r, L):
    """Ayrı süreçte (gmsh / OCCT'nin STEP yazım istatistikleri bu betiğin stdout'una karışmasın)."""
    kod = ("import gmsh,sys\ngmsh.initialize()\ngmsh.option.setNumber('General.Terminal',0)\ngmsh.model.add('m')\n"
           "b=gmsh.model.occ.addBox(0,0,0,%r,20,20)\nc=gmsh.model.occ.addCylinder(%r,10,-1,0,0,22,%r)\n"
           "gmsh.model.occ.cut([(3,b)],[(3,c)])\ngmsh.model.occ.synchronize()\ngmsh.write(%r)\ngmsh.finalize()\n" % (L, cx, r, yol))
    subprocess.run([sys.executable, "-c", kod], check=True, stdout=subprocess.DEVNULL)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pm", required=True)
    ap.add_argument("--is", dest="is_", required=True)
    ap.add_argument("--L", type=float, default=120.0)
    ap.add_argument("--maxsize", type=float, default=1.0)
    ap.add_argument("--r", type=float, default=4.0)
    ap.add_argument("--k", type=float, default=2.0)
    a = ap.parse_args()
    from pmyerel import denetim, polymesh
    from pmyerel.calistir import calistir
    from pmgui.meshio_poly import read_openfoam_polymesh, validate_mesh
    d = os.path.abspath(a.is_)
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(os.path.join(d, "ref"))
    cx = a.L / 2
    geo = [(cx, a.r), (cx + 1.0, a.r), (cx + 1.5, a.r - 0.5)]
    for kok in (d, os.path.join(d, "ref")):
        with open(os.path.join(kok, "vaka.cfg"), "w", encoding="utf-8") as f:
            f.write(CFG.format(maxsize=a.maxsize))
    hata, rapor = [], {"L": a.L, "maxSize": a.maxsize, "iterasyonlar": []}
    vaka = os.path.join(d, "vakaCase")

    def denetle(v, etiket):
        dn = denetim.denetle(polymesh.oku(v), max_non_ortho=70.0, max_carpiklik=4.0)
        vr = validate_mesh(read_openfoam_polymesh(v), topology=True, openfoam_order=True)
        if not dn["gecerli"]:
            hata.append(f"{etiket}: pmyerel denetimi: {dn['hatalar']}")
        if dn["uyarilar"]:
            hata.append(f"{etiket}: kalite sınırı: {dn['uyarilar']}")
        if not vr.ok:
            hata.append(f"{etiket}: validate_mesh: {vr.text()}")
        s = dn["sayilar"]
        return {"gecerli": dn["gecerli"] and vr.ok, "non_ortho_max": round(s["non_ortho_max"], 2), "carpiklik_max": round(s["carpiklik_max"], 3),
                "kapalilik_max": s["kapalilik_max"], "iki_yuzde_olmayan_kenar": s["iki_yuzde_olmayan_kenar"]}

    for i, (x, r) in enumerate(geo):
        uret(os.path.join(d, "g.step"), x, r, a.L)
        t = time.monotonic()
        s = calistir(a.pm, os.path.join(d, "vaka.cfg"), os.path.join(d, "durum"), k=a.k)
        sure = time.monotonic() - t
        it = {"iterasyon": i, "delik": [x, r], "kip": s["kip"], "durum": s["durum"], "neden": s["neden"], "sure_s": round(sure, 2),
              "hucre": s.get("hucre"), "sureler": s.get("sureler"), "uyarilar": s.get("uyarilar"),
              "bolgeler": [{k: b[k] for k in ("ad", "yeniden_kullanildi", "hucre", "sure_s", "aralik")} for b in s.get("bolgeler", [])]}
        if s["durum"] != "tamam":
            hata.append(f"iterasyon {i}: {s['ozet']}")
            rapor["iterasyonlar"].append(it)
            break
        it["denetim"] = denetle(vaka, f"iterasyon {i}")
        if i == 2:
            ed = denetim.eslesme_dogrula(vaka, os.path.join(vaka, "constant", "polyMesh.onceki"))
            it["eslesme"] = ed
            if not ed["gecerli"]:
                hata.append(f"hucreEslesme: {ed['hatalar']}")
            sabit = sum(b["hucre"] for b in s["bolgeler"] if b["yeniden_kullanildi"])
            if s["kip"] != "yerel" or s["hucre"]["korunan"] != sabit or sabit == 0:
                hata.append(f"iterasyon 2 yerel değil ya da korunan hücre sayısı tutmuyor: {s['ozet']}")
            it["korunan_oran"] = round(s["hucre"]["korunan"] / s["hucre"]["toplam"], 4)
            it["kesim_kalitesi"] = []
            for p in s.get("kesim_duzlemleri", []):
                olc = 1e-3   # cfg scale
                arg = [sys.executable, os.path.join(KOK, "tools", "a0_kalite.py"), vaka, "--duzlem"] + [str(v * olc) for v in p[:3]] + \
                      [str(v) for v in p[3:]] + ["--bant", str(3 * a.maxsize * olc)]
                q = subprocess.run(arg, capture_output=True, text=True)
                if q.returncode == 0:
                    j = json.loads(q.stdout)
                    it["kesim_kalitesi"].append({k_: j.get(k_) for k_ in ("duzlem_yuz", "duzlem_nonortho_max", "duzlem_skew_max", "bant_nonortho_max",
                                                                         "bant_nonortho_ort", "bant_skew_max")})
        rapor["iterasyonlar"].append(it)
    # karşılaştırma: son geometrinin tek parça tam ağı
    if not hata:
        shutil.copyfile(os.path.join(d, "g.step"), os.path.join(d, "ref", "g.step"))
        t = time.monotonic()
        s = calistir(a.pm, os.path.join(d, "ref", "vaka.cfg"), os.path.join(d, "ref", "durum"), zorla_tam=True)
        rapor["tam_referans"] = {"sure_s": round(time.monotonic() - t, 2), "hucre": (s.get("hucre") or {}).get("toplam"), "sureler": s.get("sureler"),
                                 "denetim": denetle(os.path.join(d, "ref", "vakaCase"), "tam referans")}
        y, tam = rapor["iterasyonlar"][2], rapor["tam_referans"]
        rapor["ozet"] = {"yerel_sure_s": y["sure_s"], "tam_sure_s": tam["sure_s"], "hizlanma": round(tam["sure_s"] / y["sure_s"], 2),
                         "yerel_ag_suresi_s": y["sureler"].get("ag"), "tam_ag_suresi_s": tam["sureler"].get("ag"),
                         "korunan_oran": y["korunan_oran"], "bolgeli_ilk_sure_s": rapor["iterasyonlar"][1]["sure_s"]}
    rapor["hatalar"] = hata
    for it in rapor["iterasyonlar"]:
        print("iterasyon %d  kip=%-11s süre=%7.2f s  hücre=%s  %s" % (it["iterasyon"], it["kip"], it["sure_s"], (it.get("hucre") or {}).get("toplam"),
              " ".join("%s:%s%d" % (b["ad"], "=" if b["yeniden_kullanildi"] else "*", b["hucre"]) for b in it["bolgeler"])), file=sys.stderr)
    if "ozet" in rapor:
        print("tam referans süre=%.2f s hücre=%s | yerel/tam hızlanma x%.2f, korunan hücre oranı %.1f %%" % (
            rapor["tam_referans"]["sure_s"], rapor["tam_referans"]["hucre"], rapor["ozet"]["hizlanma"], 100 * rapor["ozet"]["korunan_oran"]), file=sys.stderr)
    for h in hata:
        print("HATA:", h, file=sys.stderr)
    print(json.dumps(rapor, ensure_ascii=False, indent=1))
    return 1 if hata else 0


if __name__ == "__main__":
    sys.exit(main())
