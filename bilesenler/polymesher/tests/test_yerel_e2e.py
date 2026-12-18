"""pmyerel uçtan uca: tam -> tek seferlik bölgeli kuruluş -> yerel yeniden ağ (gerçek polyMesher ile).

Gerekenler: PM_BIN ortam değişkeni (--faces-json / --split kipleri olan OCCT'li polyMesher) ve test geometrisini üretmek
için gmsh Python modülü (yalnız testte; pmyerel'in çalışma zamanı bağımlılığı değildir). Yoksa testler atlanır.
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

PM = os.environ.get("PM_BIN")
try:
    import gmsh  # noqa: F401
    GMSH = True
except Exception:  # pragma: no cover
    GMSH = False
pytestmark = pytest.mark.skipif(not PM or not os.path.isfile(PM or "") or not GMSH, reason="PM_BIN (polyMesher) ve gmsh modülü gerekir")

from pmyerel import denetim as D, polymesh as P, surec  # noqa: E402
from pmyerel.calistir import calistir  # noqa: E402

CFG = """geometry g.step
scale 0.001
mesher mimesh
minSize 0.3
maxSize 2
patch inlet type inlet faces 1
patch outlet type outlet faces 6
patch walls type wall faces {duvar}
layers n 3 growth 1.2 transition 0.272 patches walls
output openfoam vakaCase
"""


def uret(yol, delikler, L=60.0):
    """L x 20 x 20 kutu, z boyunca silindirik delikler [(cx, r), ...]."""
    import gmsh
    gmsh.initialize()
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        gmsh.model.add("m")
        b = gmsh.model.occ.addBox(0, 0, 0, L, 20, 20)
        c = [(3, gmsh.model.occ.addCylinder(x, 10, -1, 0, 0, 22, r)) for x, r in delikler]
        gmsh.model.occ.cut([(3, b)], c)
        gmsh.model.occ.synchronize()
        gmsh.write(str(yol))
    finally:
        gmsh.finalize()


def kos(d, delikler, L=60.0, duvar="2 3 4 5 7", ek="", **kw):
    uret(d / "g.step", delikler, L)
    (d / "vaka.cfg").write_text(CFG.format(duvar=duvar) + ek, encoding="utf-8")
    return calistir(PM, d / "vaka.cfg", d / "durum", **kw)


def bagimsiz_denetim(vaka):
    """Paketten bağımsız doğrulayıcı (pmgui.meshio_poly) + pmyerel denetimi."""
    from pmgui.meshio_poly import read_openfoam_polymesh, validate_mesh
    r = validate_mesh(read_openfoam_polymesh(str(vaka)), topology=True, openfoam_order=True)
    assert r.ok, r.text()
    dn = D.denetle(P.oku(vaka), max_non_ortho=70.0, max_carpiklik=4.0)
    assert dn["gecerli"], dn["hatalar"]
    assert not dn["uyarilar"], dn["uyarilar"]
    return dn


def bolge(r, ad):
    return [b for b in r["bolgeler"] if b["ad"] == ad][0]


def test_exe_kipleri(tmp_path):
    uret(tmp_path / "g.step", [(25, 4)])
    a = surec.yuzler_json(PM, tmp_path / "g.step", cekirdek="mimesh")
    shutil.copyfile(tmp_path / "g.step", tmp_path / "h.step")
    b = surec.yuzler_json(PM, tmp_path / "h.step", cekirdek="gmsh")
    assert a["kernel"] == "mimesh" and b["kernel"] == "gmsh"
    assert [f["id"] for f in a["faces"]] == [f["id"] for f in b["faces"]] == list(range(1, 8))
    for x, y in zip(a["faces"], b["faces"]):          # iki çekirdek aynı numaralama ve imzayı verir
        assert x["type"] == y["type"] and abs(x["area"] - y["area"]) < 1e-9 * x["area"] and x["n_curves"] == y["n_curves"]
        assert np.allclose(x["bbox"], y["bbox"], atol=1e-6) and np.allclose(x["centre"], y["centre"], atol=1e-9)
    assert len(a["curves"]) == 15 and a["volumes"][0]["faces"] == list(range(1, 8))
    d = surec.bol(PM, tmp_path / "g.step", "p", [[20, 0, 0, 1, 0, 0], [40, 0, 0, 1, 0, 0]])
    assert [r["signs"] for r in d["regions"]] == [[0, 0], [1, 0], [1, 1]] and all(r["n_solids"] == 1 for r in d["regions"])
    assert sum(r["volume"] for r in d["regions"]) == pytest.approx(a["volumes"][0]["volume"], rel=1e-9)
    orta = surec.yuzler_json(PM, tmp_path / "p_2.step")
    assert sorted(f["name"] for f in orta["faces"] if f["name"]) == ["arayuz_1", "arayuz_2"]     # adlar bölge STEP'inde
    assert sorted(f["origin"] for f in d["regions"][1]["faces"]) == [0, 0, 2, 3, 4, 5, 7]
    with pytest.raises(surec.SurecHatasi, match="bolmuyor"):
        surec.bol(PM, tmp_path / "g.step", "q", [[100, 0, 0, 1, 0, 0]])


def test_tam_bolgeli_yerel_zinciri(tmp_path):
    d = tmp_path
    # 0: ilk ağ, tek parça
    r0 = kos(d, [(25, 4)])
    assert (r0["durum"], r0["kip"], r0["yerel"]) == ("tamam", "tam", "hayir") and "ilk ağ" in r0["ozet"]
    vaka = d / "vakaCase"
    pm = vaka / "constant" / "polyMesh"
    assert np.all(P.etiket_listesi_oku(pm / "hucreEslesme") == -1)
    # 1: delik taşındı -> tek seferlik bölgeli kuruluş (3 bölge)
    r1 = kos(d, [(26, 4)])
    assert (r1["durum"], r1["kip"], r1["yerel"]) == ("tamam", "bolgeli_ilk", "hayir"), r1["ozet"]
    assert r1["plan"]["eksen_adi"] == "x" and len(r1["plan"]["konumlar"]) == 2 and r1["plan"]["tasarim"] == 1
    assert [b["yeniden_kullanildi"] for b in r1["bolgeler"]] == [False] * 3
    assert r1["hucre"]["korunan"] == 0 and r1["hucre"]["toplam"] == sum(b["hucre"] for b in r1["bolgeler"])
    assert r1["fark"]["degisen_kutu"][0] == pytest.approx(21.0, abs=1e-3) and r1["fark"]["degisen_kutu"][3] == pytest.approx(30.0, abs=1e-3)
    dn1 = bagimsiz_denetim(vaka)
    assert (pm.parent / "polyMesh.onceki" / "points").is_file()
    assert not (vaka / "polyMesher_kayit.json").exists()          # tek parça koşunun kaydı birleşik ağda bırakılmaz
    # 2: delik yine taşındı ve küçüldü (tasarım bölgesinin içinde) -> yalnız b2
    r2 = kos(d, [(26.5, 3.5)])
    assert (r2["durum"], r2["kip"], r2["yerel"]) == ("tamam", "yerel", "evet"), r2["ozet"]
    assert [b["yeniden_kullanildi"] for b in r2["bolgeler"]] == [True, False, True]
    assert bolge(r2, "b1")["hucre"] == bolge(r1, "b1")["hucre"] and bolge(r2, "b3")["hucre"] == bolge(r1, "b3")["hucre"]
    kor = bolge(r2, "b1")["hucre"] + bolge(r2, "b3")["hucre"]
    assert r2["hucre"] == {"toplam": kor + bolge(r2, "b2")["hucre"], "korunan": kor, "yeni": bolge(r2, "b2")["hucre"]}
    es = P.etiket_listesi_oku(pm / "hucreEslesme")
    assert len(es) == r2["hucre"]["toplam"] and np.all(es[kor:] == -1)
    # önceki birleşik ağda sıra [b1, b2, b3] idi; yenisinde [b1, b3, b2]
    n1, n2 = bolge(r1, "b1")["hucre"], bolge(r1, "b2")["hucre"]
    assert np.array_equal(es[:n1], np.arange(n1)) and np.array_equal(es[n1:kor], n1 + n2 + np.arange(kor - n1))
    ed = D.eslesme_dogrula(vaka, pm.parent / "polyMesh.onceki")
    assert ed["gecerli"], ed["hatalar"]
    assert ed["korunan"] == kor and ed["merkez_sapmasi"] < 1e-12
    zon = (pm / "cellZones").read_text()
    assert "yenidenAglanan" in zon and f"\n{r2['hucre']['yeni']}\n(\n{kor}\n" in zon
    kayit = json.loads((vaka / "yerel_yeniden_ag.json").read_text(encoding="utf-8"))
    assert kayit["kip"] == "yerel" and kayit["hucre"] == r2["hucre"] and kayit["hucre_eslesme"] == "constant/polyMesh/hucreEslesme"
    assert len(kayit["kesim_duzlemleri"]) == 2 and kayit["onceki_ag"].endswith("polyMesh.onceki")
    dn2 = bagimsiz_denetim(vaka)
    assert dn2["sayilar"]["hacim_toplam"] > dn1["sayilar"]["hacim_toplam"]       # delik küçüldü
    # 2 (yinelenirse): hiçbir şey değişmedi -> çıktıya dokunulmaz
    iz = (pm / "points").stat().st_mtime_ns
    r2b = kos(d, [(26.5, 3.5)])
    assert (r2b["durum"], r2b["kip"]) == ("tamam", "ayni") and (pm / "points").stat().st_mtime_ns == iz
    # 3: tasarım bölgesinin DIŞINDA (b3'te) yeni delik -> yalnız b3; b3 kendi yazdığı arayüz kaydını (ayna) okur
    r3 = kos(d, [(26.5, 3.5), (50, 2)], duvar="2 3 4 5 7 8")
    assert (r3["durum"], r3["kip"], r3["yerel"]) == ("tamam", "yerel", "evet"), r3["ozet"]
    assert [b["yeniden_kullanildi"] for b in r3["bolgeler"]] == [True, True, False]
    assert (d / "durum" / "bolgeler" / "arayuz_2.ayna.pmif").is_file()
    assert D.eslesme_dogrula(vaka, pm.parent / "polyMesh.onceki")["gecerli"]
    bagimsiz_denetim(vaka)
    # 4: tasarım bölgesi yine değişti; b2, b3'ün (ayna ile okuyup) koruduğu arayüzü okur
    r4 = kos(d, [(27, 3.5), (50, 2)], duvar="2 3 4 5 7 8")
    assert (r4["kip"], [b["yeniden_kullanildi"] for b in r4["bolgeler"]]) == ("yerel", [True, False, True]), r4["ozet"]
    assert D.eslesme_dogrula(vaka, pm.parent / "polyMesh.onceki")["gecerli"]
    bagimsiz_denetim(vaka)
    # 5: ağ ayarı değişti -> bütün bölgeler (parmak izleri)
    r5 = kos(d, [(27, 3.5), (50, 2)], duvar="2 3 4 5 7 8", ek="maxNonOrtho 69\n")
    assert r5["kip"] == "bolgeli_ilk" and "ayarları" in r5["ozet"] and r5["hucre"]["korunan"] == 0
    # 6: kutu uzadı (uzun kenarlar aynı doğru üzerinde uzar): yalnız çıkış ucundaki bölge yeniden ağlanır
    r6 = kos(d, [(27, 3.5), (50, 2)], L=62.0, duvar="2 3 4 5 7 8", ek="maxNonOrtho 69\n")
    assert r6["durum"] == "tamam" and r6["kip"] in ("yerel", "bolgeli_ilk"), r6["ozet"]
    bagimsiz_denetim(vaka)
    # 7: değişiklik alanın çoğuna yayıldı: yerelleştirilemez -> nedeniyle tam ağ
    r7 = kos(d, [(8, 3.5), (52, 2)], L=62.0, duvar="2 3 4 5 7 8", ek="maxNonOrtho 69\n")
    assert (r7["durum"], r7["kip"], r7["yerel"]) == ("tamam", "tam", "hayir") and r7["neden"], r7["ozet"]
    assert not (d / "durum" / "bolgeler").exists()
    assert json.loads((d / "durum" / "durum.json").read_text(encoding="utf-8"))["kip"] == "tam"
    assert np.all(P.etiket_listesi_oku(pm / "hucreEslesme") == -1)


def test_sabit_bolge_ve_bozuk_onbellek(tmp_path):
    d = tmp_path
    sabit = {"eksen": "x", "konumlar": [15.0, 36.0], "tasarim": 1}
    r0 = kos(d, [(25, 4)], sabit_duzlemler=sabit)
    assert (r0["durum"], r0["kip"]) == ("tamam", "bolgeli_ilk") and r0["plan"]["sabitlenmis"], r0["ozet"]
    assert [b["roller"] for b in r0["bolgeler"]] == [[["arayuz_1", "yaz"]], [["arayuz_1", "oku"], ["arayuz_2", "oku"]], [["arayuz_2", "yaz"]]]
    r1 = kos(d, [(25.5, 4)], sabit_duzlemler=sabit)
    assert (r1["kip"], [b["yeniden_kullanildi"] for b in r1["bolgeler"]]) == ("yerel", [True, False, True]), r1["ozet"]
    # önbellekten bir bölge ağı silinirse o bölge de yeniden ağlanır (sessizce eksik ağ kullanılmaz)
    (d / "durum" / "bolgeler" / "b1" / "vaka" / "constant" / "polyMesh" / "points").unlink()
    r2 = kos(d, [(26, 4)], sabit_duzlemler=sabit)
    assert r2["durum"] == "tamam" and r2["kip"] in ("yerel", "bolgeli_ilk"), r2["ozet"]
    assert [b["yeniden_kullanildi"] for b in r2["bolgeler"]] == [False, False, True]
    assert "eksik" in bolge(r2, "b1")["neden"]
    bagimsiz_denetim(d / "vakaCase")
    # değişiklik sabitlenmiş düzlemi keserse: nedeniyle tam ağ
    r3 = kos(d, [(33, 4)], sabit_duzlemler=sabit)
    assert (r3["durum"], r3["kip"]) == ("tamam", "tam") and "kesiyor" in r3["ozet"], r3["ozet"]


def test_periyodik_kesim(tmp_path):
    """Arayüz periyodik yamayı kesiyor: çekirdek henüz desteklemiyorsa nedeniyle tam ağ; destekliyorsa cyclic çiftler korunmalı."""
    veri = Path(ROOT) / "tests" / "data" / "periyodik"
    shutil.copyfile(veri / "cift_periyodik.step", tmp_path / "cift_periyodik.step")
    (tmp_path / "v.cfg").write_text((veri / "cift_periyodik.cfg").read_text() + "mesher mimesh\noutput openfoam vakaCase\n")
    r = calistir(PM, tmp_path / "v.cfg", tmp_path / "durum", sabit_duzlemler={"eksen": "x", "konumlar": [5.0]})
    assert (r["durum"], r["kip"]) == ("tamam", "tam") and "periyodik" in r["ozet"]          # x: öteleme yönü, bağdaşmaz
    r = calistir(PM, tmp_path / "v.cfg", tmp_path / "durum2", sabit_duzlemler={"eksen": "y", "konumlar": [5.0]})
    assert r["durum"] == "tamam" and r["kip"] in ("tam", "bolgeli_ilk"), r["ozet"]
    M = P.oku(tmp_path / "vakaCase")
    dn = D.denetle(M)
    assert dn["gecerli"], dn["hatalar"]
    assert {y.ad for y in M.yamalar if y.tip == "cyclic"} == {"x0", "x1", "z0", "z1"}
    if r["kip"] == "tam":
        assert "periodic" in r["ozet"] or "periyodik" in r["ozet"]
    else:
        assert all(b["hucre"] > 0 for b in r["bolgeler"])


def test_komut_satiri(tmp_path):
    uret(tmp_path / "g.step", [(25, 4)])
    (tmp_path / "vaka.cfg").write_text(CFG.format(duvar="2 3 4 5 7"), encoding="utf-8")
    ortam = dict(os.environ, PYTHONPATH=ROOT)
    p = subprocess.run([sys.executable, "-m", "pmyerel", "calistir", "--exe", PM, "--cfg", str(tmp_path / "vaka.cfg"), "--durum",
                        str(tmp_path / "durum dizini"), "--sessiz"], capture_output=True, text=True, env=ortam, cwd=ROOT)
    assert p.returncode == 0, p.stderr
    r = json.loads(p.stdout)
    assert r["durum"] == "tamam" and r["kip"] == "tam"
    p = subprocess.run([sys.executable, "-m", "pmyerel", "denetle", str(tmp_path / "vakaCase")], capture_output=True, text=True, env=ortam, cwd=ROOT)
    assert p.returncode == 0 and json.loads(p.stdout)["gecerli"]
    p = subprocess.run([sys.executable, "-m", "pmyerel", "calistir", "--exe", PM, "--cfg", str(tmp_path / "yok.cfg"), "--durum", str(tmp_path / "d")],
                       capture_output=True, text=True, env=ortam, cwd=ROOT)
    assert p.returncode == 2 and json.loads(p.stdout)["durum"] == "hata"


def test_periyodik_gercek_ag_birlestirme(tmp_path):
    """Çift periyodik gerçek poly ağ (BL'li) hücre merkezine göre iki bölgeye ayrılıp yeniden birleştirilir: arayüz periyodik
    yamaları keser; cyclic girdileri, i. yüz eşleşmesi ve ağ topolojisi korunmalı (çekirdek desteğinden bağımsız birleştirme testi)."""
    sys.path.insert(0, os.path.join(ROOT, "tests"))
    from yerel_yardimci import ag_bol
    from pmyerel import birlestir as B
    veri = Path(ROOT) / "tests" / "data" / "periyodik"
    shutil.copyfile(veri / "cift_periyodik.step", tmp_path / "cift_periyodik.step")
    (tmp_path / "v.cfg").write_text((veri / "cift_periyodik.cfg").read_text() + "mesher mimesh\noutput openfoam vakaCase\n")
    rc, _ = surec.calistir(PM, ["v.cfg"], tmp_path, gunluk=tmp_path / "g.txt")
    assert rc == 0, surec.gunluk_hatasi(tmp_path / "g.txt")
    M = P.oku(tmp_path / "vakaCase")
    assert D.denetle(M)["gecerli"]
    _, C = D.hucre_geometrisi(M)
    orta = 0.5 * (M.noktalar[:, 1].min() + M.noktalar[:, 1].max())
    bolgeler = ag_bol(M, (C[:, 1] > orta).astype(np.int64))
    assert all(b.n_hucre > 100 for b in bolgeler)
    for b in bolgeler:        # her bölgede dört cyclic yamanın parçası var
        assert {y.ad for y in b.yamalar if y.tip == "cyclic"} == {"x0", "x1", "z0", "z1"}
    N, bilgi = B.birlestir(bolgeler, [B.Arayuz("arayuz_1", 0, 1)])
    P.yaz(tmp_path / "bir", N)
    N = P.oku(tmp_path / "bir")
    dn = D.denetle(N)
    assert dn["gecerli"], dn["hatalar"]
    assert (N.n_hucre, N.n_yuz, N.n_ic, N.n_nokta) == (M.n_hucre, M.n_yuz, M.n_ic, M.n_nokta)
    for a, b in (("x0", "x1"), ("z0", "z1")):
        assert N.yama(a).ek == M.yama(a).ek and N.yama(a).n == M.yama(a).n == N.yama(b).n
        assert dn["sayilar"][f"cyclic_{a}_{b}_sapma"] < 1e-9
    assert dn["sayilar"]["hacim_toplam"] == pytest.approx(D.denetle(M)["sayilar"]["hacim_toplam"], rel=1e-12)
    from pmgui.meshio_poly import read_openfoam_polymesh, validate_mesh
    assert validate_mesh(read_openfoam_polymesh(str(tmp_path / "bir")), topology=True, openfoam_order=True).ok


def sektor_uret(d, rg, x0):
    """30 derecelik periyodik halka sektörü (x 0..80, r 10..20), göbekte x0..x0+10 arasında rg yarıçaplı basamak."""
    import math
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
    s = "geometry g.step\nscale 0.001\nmesher mimesh\nminSize 0.4\nmaxSize 1.5\n"
    for k, f in yama.items():
        s += "patch %s type %s faces %s\n" % (k, tip[k], " ".join(map(str, f)))
    s += "periodic per1 per2 rotational 0 0 0 1 0 0 30\nlayers n 3 growth 1.2 transition 0.272 patches wall\noutput openfoam vakaCase\n"
    (d / "vaka.cfg").write_text(s, encoding="utf-8")


def test_periyodik_sektor_yerel(tmp_path):
    """Kesim düzlemleri periyodik çifti keser (arayüz x periyodik yama, mesher mimesh): yalnız tasarım bölgesi yeniden ağlanır."""
    d = tmp_path

    def kos_s(rg, x0):
        sektor_uret(d, rg, x0)
        return calistir(PM, d / "vaka.cfg", d / "durum", denetim="tam")

    r0 = kos_s(12.0, 35.0)
    assert (r0["durum"], r0["kip"]) == ("tamam", "tam"), r0["ozet"]
    r1 = kos_s(12.8, 35.0)
    assert (r1["durum"], r1["kip"]) == ("tamam", "bolgeli_ilk"), r1["ozet"]
    assert len(r1["kesim_duzlemleri"]) == 2
    r2 = kos_s(13.5, 36.0)   # yarıçap + eksenel konum: göbek yüzlerinin uzun kenarları bir uçtan kısalır / uzar
    assert (r2["durum"], r2["kip"], r2["yerel"]) == ("tamam", "yerel", "evet"), r2["ozet"]
    assert [b["yeniden_kullanildi"] for b in r2["bolgeler"]] == [True, False, True]
    assert r2["hucre"]["korunan"] > r2["hucre"]["yeni"]
    vaka = d / "vakaCase"
    dn = D.denetle(P.oku(vaka), max_non_ortho=70.0, max_carpiklik=4.0)
    assert dn["gecerli"], dn["hatalar"]
    assert dn["sayilar"]["cyclic_per1_per2_sapma"] < 1e-9
    ed = D.eslesme_dogrula(vaka, vaka / "constant" / "polyMesh.onceki")
    assert ed["gecerli"], ed["hatalar"]
