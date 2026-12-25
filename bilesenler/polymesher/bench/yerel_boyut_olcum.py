#!/usr/bin/env python3
"""Yerel yeniden ağda boyut sürekliliği ölçümü (docs/yerel_yeniden_ag.md bölüm 2.7 / 4b).

  python3 bench/yerel_boyut_olcum.py <polyMesher> <iş dizini> <vaka: swirler | sektor | sektor_ince | kutu> [iş parçacığı] [ek cfg satırı ...]

Zincir: adım 0 tek parça ağ -> adım 1 tek seferlik bölgeli kuruluş -> adım 2 yerel yeniden ağ; adım 1 ve 2'nin geometrisi ayrıca
tek parça ağlanır (karşılaştırma). Her adım için: hücre sayısı (tek parça / bölünmüş, oran), korunan hücre, arayüzün iki
yanındaki komşu hücrelerin hacim oranı (büyük / küçük; ortanca, %95, en büyük) ve aynı düzlemin tek parça ağdaki değeri,
kalite (bölge günlükleri + birleşik ağ denetimi), süreler, polyMesh dosyalarının SHA-256 özeti (iş parçacığı karşılaştırması
için). Sonuç: <iş dizini>/sonuc.json ve stdout'a adım başına bir JSON satırı.
Ortam: PMYEREL_BOYUT=0 (boyut kaydı kapalı), OLCUM_ADIM (ilk N adım), OLCUM_TEMIZLE=0 (ağ dosyalarını silme).
Test geometrisi için gmsh Python modülü gerekir (yalnız bu betikte)."""
import hashlib
import json
import math
import os
import re
import shutil
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, KOK)
from pmyerel import denetim as D, polymesh as P  # noqa: E402
from pmyerel.calistir import calistir  # noqa: E402



def swirler(d, aci=35.0, xm=30.0, L=60.0, rh=15.0, rs=25.0, sek=45.0, kord=10.0, kal=1.3, ms=(0.4, 1.5), katman=3, ek=""):
    import gmsh
    gmsh.initialize()
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        o = gmsh.model.occ
        a = o.addCylinder(0, 0, 0, L, 0, 0, rs, angle=math.radians(sek))
        h = o.addCylinder(-1, 0, 0, L + 2, 0, 0, rh)
        # kanat: radyal yonde (sektor ortasi) uzanan kutu, radyal eksen etrafinda aci kadar donuk
        b = o.addBox(-kord / 2, -kal / 2, rh - 2, kord, kal, rs - rh + 4)
        o.rotate([(3, b)], 0, 0, 0, 0, 0, 1, math.radians(aci))       # z (radyal) etrafinda: x-y duzleminde stagger
        o.translate([(3, b)], xm, 0, 0)
        # radyal yon z idi; sektor ortasina (y-z duzleminde sek/2) cevir: x ekseni etrafinda
        o.rotate([(3, b)], 0, 0, 0, 1, 0, 0, math.radians(sek / 2))
        o.cut([(3, a)], [(3, h), (3, b)])
        o.synchronize()
        yama = {"in": [], "out": [], "per1": [], "per2": [], "wall": []}
        per = []
        for _, t in gmsh.model.getEntities(2):
            c = o.getCenterOfMass(2, t)
            bb = gmsh.model.getBoundingBox(2, t)
            if gmsh.model.getType(2, t) != "Plane":
                yama["wall"].append(t)
            elif bb[3] - bb[0] < 1e-6:
                yama["in" if abs(c[0]) < 1e-6 else "out"].append(t)
            elif abs(bb[0]) < 1e-6 and abs(bb[3] - L) < 1e-6:
                per.append((math.atan2(c[2], c[1]), t))
            else:
                yama["wall"].append(t)
        per.sort()
        assert len(per) == 2, per
        yama["per1"], yama["per2"] = [per[0][1]], [per[1][1]]
        gmsh.write(str(d / "g.step"))
    finally:
        gmsh.finalize()
    tip = {"in": "inlet", "out": "outlet", "per1": "patch", "per2": "patch", "wall": "wall"}
    s = "geometry g.step\nscale 0.001\nmesher mimesh\nminSize %g\nmaxSize %g\n" % ms
    for k, f in yama.items():
        s += "patch %s type %s faces %s\n" % (k, tip[k], " ".join(map(str, f)))
    s += "periodic per1 per2 rotational 0 0 0 1 0 0 %g\n" % sek
    if katman:
        s += "layers n %d growth 1.2 transition 0.272 patches wall\n" % katman
    s += ek + "output openfoam vakaCase\n"
    (d / "vaka.cfg").write_text(s, encoding="utf-8")


def sektor(d, rg=12.0, x0=35.0, ms=(0.4, 1.5), ek=""):
    import gmsh
    gmsh.initialize()
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        o = gmsh.model.occ
        a = o.addCylinder(0, 0, 0, 80, 0, 0, 20, angle=math.radians(30))
        h = o.addCylinder(-1, 0, 0, 82, 0, 0, 10)
        g = o.addCylinder(x0, 0, 0, 10, 0, 0, rg)
        o.cut([(3, a)], [(3, h), (3, g)])
        o.synchronize()
        yama = {"in": [], "out": [], "per1": [], "per2": [], "wall": []}
        per = []
        for _, t in gmsh.model.getEntities(2):
            c = o.getCenterOfMass(2, t)
            bb = gmsh.model.getBoundingBox(2, t)
            if gmsh.model.getType(2, t) != "Plane":
                yama["wall"].append(t)
            elif bb[3] - bb[0] < 1e-6:
                yama["in" if abs(c[0]) < 1e-6 else "out" if abs(c[0] - 80) < 1e-6 else "wall"].append(t)
            else:
                per.append((math.atan2(c[2], c[1]), t))
        per.sort()
        yama["per1"], yama["per2"] = [per[0][1]], [per[1][1]]
        gmsh.write(str(d / "g.step"))
    finally:
        gmsh.finalize()
    tip = {"in": "inlet", "out": "outlet", "per1": "patch", "per2": "patch", "wall": "wall"}
    s = "geometry g.step\nscale 0.001\nmesher mimesh\nminSize %g\nmaxSize %g\n" % ms
    for k, f in yama.items():
        s += "patch %s type %s faces %s\n" % (k, tip[k], " ".join(map(str, f)))
    s += "periodic per1 per2 rotational 0 0 0 1 0 0 30\nlayers n 3 growth 1.2 transition 0.272 patches wall\n" + ek + "output openfoam vakaCase\n"
    (d / "vaka.cfg").write_text(s, encoding="utf-8")


def kutu(d, delikler, L=60.0, ms=(0.3, 2.0), ek=""):
    import gmsh
    gmsh.initialize()
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        b = gmsh.model.occ.addBox(0, 0, 0, L, 20, 20)
        c = [(3, gmsh.model.occ.addCylinder(x, 10, -1, 0, 0, 22, r)) for x, r in delikler]
        gmsh.model.occ.cut([(3, b)], c)
        gmsh.model.occ.synchronize()
        gmsh.write(str(d / "g.step"))
    finally:
        gmsh.finalize()
    (d / "vaka.cfg").write_text("geometry g.step\nscale 0.001\nmesher mimesh\nminSize %g\nmaxSize %g\npatch inlet type inlet faces 1\n"
                                "patch outlet type outlet faces 6\npatch walls type wall faces 2 3 4 5 7\n"
                                "layers n 3 growth 1.2 transition 0.272 patches walls\n%soutput openfoam vakaCase\n" % (ms[0], ms[1], ek), encoding="utf-8")


geo = SimpleNamespace(swirler=swirler, sektor=sektor, kutu=kutu)

ADIMLAR = {
    "swirler": [lambda d, ek: geo.swirler(d, 35.0, 30.0, ek=ek), lambda d, ek: geo.swirler(d, 38.0, 30.5, ek=ek), lambda d, ek: geo.swirler(d, 42.0, 31.0, ek=ek)],
    "sektor": [lambda d, ek: geo.sektor(d, 12.0, 35.0, ek=ek), lambda d, ek: geo.sektor(d, 12.8, 35.0, ek=ek), lambda d, ek: geo.sektor(d, 13.5, 36.0, ek=ek)],
    "sektor_ince": [lambda d, ek: geo.sektor(d, 12.0, 35.0, ms=(0.25, 1.0), ek=ek), lambda d, ek: geo.sektor(d, 12.8, 35.0, ms=(0.25, 1.0), ek=ek), lambda d, ek: geo.sektor(d, 13.5, 36.0, ms=(0.25, 1.0), ek=ek)],
    "kutu": [lambda d, ek: geo.kutu(d, [(25, 4)], ek=ek), lambda d, ek: geo.kutu(d, [(26, 4)], ek=ek), lambda d, ek: geo.kutu(d, [(26.5, 3.5)], ek=ek)],
}


def gunluk_kalite(yol):
    s = Path(yol).read_text(errors="replace")
    oq = re.findall(r"orthogonal quality \(polyhedral[^\n]*?min ([0-9.eE+-]+)", s)
    alt = re.findall(r"cells below the limits: (\d+)", s)
    no = re.findall(r"non-orthogonality max ([0-9.]+)", s)
    return {"oq_min": float(oq[-1]) if oq else None, "sinir_disi": int(alt[-1]) if alt else None, "non_ortho": float(no[-1]) if no else None}


def oran_dagilimi(M, maske, V):
    """maske: ic yuzler uzerinde bool; komsu hucre hacim orani (buyuk / kucuk) dagilimi."""
    o, n = M.sahip[:M.n_ic][maske], M.komsu[maske]
    if len(o) == 0:
        return None
    r = np.maximum(V[o], V[n]) / np.minimum(V[o], V[n])
    return {"n": int(len(r)), "ortanca": round(float(np.median(r)), 3), "p95": round(float(np.percentile(r, 95)), 3), "max": round(float(r.max()), 3)}


def duzlem_orani(vaka, eksen, konumlar, olcek):
    M = P.oku(vaka)
    V, C = D.hucre_geometrisi(M)
    o, n = M.sahip[:M.n_ic], M.komsu
    out = []
    for x in konumlar:
        x *= olcek
        out.append(oran_dagilimi(M, (C[o, eksen] - x) * (C[n, eksen] - x) < 0, V))
    return M.n_hucre, out


def bolge_orani(vaka, r):
    M = P.oku(vaka)
    V, C = D.hucre_geometrisi(M)
    bid = np.zeros(M.n_hucre, int)
    for b in r["bolgeler"]:
        bid[b["ofset"]:b["ofset"] + b["hucre"]] = int(b["ad"][1:])
    o, n = M.sahip[:M.n_ic], M.komsu
    out = []
    for j in range(1, len(r["bolgeler"])):
        out.append(oran_dagilimi(M, ((bid[o] == j) & (bid[n] == j + 1)) | ((bid[o] == j + 1) & (bid[n] == j)), V))
    return out


def main():
    exe, kok, vaka = sys.argv[1], Path(sys.argv[2]).resolve(), sys.argv[3]
    ip = sys.argv[4] if len(sys.argv) > 4 else "4"
    ek = "".join(a + "\n" for a in sys.argv[5:])
    os.environ["PM_THREADS"] = os.environ["OMP_NUM_THREADS"] = ip
    shutil.rmtree(kok, ignore_errors=True)
    kok.mkdir(parents=True)
    ad = ADIMLAR[vaka]
    d = kok / "zincir"
    d.mkdir()
    sonuc = {"vaka": vaka, "ikili": exe, "is": ip, "ek": ek, "adim": []}
    plan = None
    for i, g in enumerate(ad[:int(os.environ.get("OLCUM_ADIM", "9"))]):
        g(d, ek)
        t = time.monotonic()
        r = calistir(exe, d / "vaka.cfg", d / "durum", denetim="tam")
        sure = time.monotonic() - t
        s = {"adim": i, "kip": r.get("kip"), "durum": r.get("durum"), "ozet": r.get("ozet"), "sure_s": round(sure, 2), "sureler": r.get("sureler"),
             "uyarilar": r.get("uyarilar")}
        if r.get("kip") in ("bolgeli_ilk", "yerel"):
            plan = r["plan"]
            s["hucre"] = r["hucre"]
            s["bolgeler"] = [{k: b[k] for k in ("ad", "hucre", "yeniden_kullanildi", "sure_s")} for b in r["bolgeler"]]
            s["arayuz_oran"] = bolge_orani(d / "vakaCase", r)
            s["kalite"] = [gunluk_kalite(d / "durum" / "bolgeler" / b["ad"] / "gunluk.txt") for b in r["bolgeler"]]
            dn = r.get("denetim") or {}
            s["denetim"] = {k: v for k, v in (dn.get("sayilar") or {}).items() if "ortho" in k or "carpik" in k}
            if r["kip"] == "yerel":
                s["eslesme"] = D.eslesme_dogrula(d / "vakaCase", d / "vakaCase" / "constant" / "polyMesh.onceki")
            # ayni geometri tek parca (karsilastirma)
            dt = kok / f"tek{i}"
            dt.mkdir()
            g(dt, ek)
            t = time.monotonic()
            rt = calistir(exe, dt / "vaka.cfg", dt / "durum", denetim="tam")
            s["tek_sure_s"] = round(time.monotonic() - t, 2)
            olcek = 0.001
            s["tek_hucre"], s["tek_duzlem_oran"] = duzlem_orani(dt / "vakaCase", plan["eksen"], plan["konumlar"], olcek)
            s["tek_kalite"] = gunluk_kalite(dt / "durum" / "yeni" / "gunluk.txt")
            s["oran_hucre"] = round(r["hucre"]["toplam"] / s["tek_hucre"], 4)
            s["konumlar"] = plan["konumlar"]
        else:
            s["kalite"] = [gunluk_kalite(d / "durum" / "yeni" / "gunluk.txt")]
        sonuc["adim"].append(s)
        # polyMesh ozeti (is parcacigi karsilastirmasi icin)
        h = hashlib.sha256()
        for f in ("points", "faces", "owner", "neighbour", "boundary"):
            h.update((d / "vakaCase" / "constant" / "polyMesh" / f).read_bytes())
        s["sha"] = h.hexdigest()[:16]
    (kok / "sonuc.json").write_text(json.dumps(sonuc, indent=1, ensure_ascii=False, default=str))
    if os.environ.get("OLCUM_TEMIZLE", "1") == "1":
        for x in kok.iterdir():
            if x.is_dir():
                shutil.rmtree(x, ignore_errors=True)
    for s in sonuc["adim"]:
        print(json.dumps({k: v for k, v in s.items() if k not in ("sureler", "ozet")}, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
