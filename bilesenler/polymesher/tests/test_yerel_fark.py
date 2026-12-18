"""pmyerel: yüz farkı, tasarım bölgesi seçimi, roller, cfg, parmak izi, ayna .pmif (sentetik veriler; polyMesher gerekmez)."""
import copy
import hashlib
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pmyerel import bolge as BG, cfg as C, fark as F, kes as K, onbellek as O, pmif as PF  # noqa: E402
from yerel_yardimci import KUTU_CFG, kutu_yz  # noqa: E402


# ------------------------------------------------------------------------------------------------ fark
def test_ayni_geometri_fark_yok():
    a = kutu_yz()
    b = copy.deepcopy(a)
    for f in b["faces"]:                      # STEP yeniden yazımı düzeyinde gürültü
        f["area"] *= 1 + 1e-13
        f["centre"][0] += 1e-10
    b["faces"] = b["faces"][::-1]             # numaralama / sıra değişse de
    f = F.yuz_farki(a, b)
    assert not f["geometri_degisti"] and f["degisen_kutu"] is None
    assert len(f["ayni"]) == 7 and not f["degisen"] and not f["eklenen"] and not f["silinen"]


def test_delik_tasindi_yerel_kutu():
    f = F.yuz_farki(kutu_yz(cx=10), kutu_yz(cx=11))
    assert f["geometri_degisti"]
    assert sorted(len(x) for x in (f["eklenen"], f["silinen"])) == [1, 1]            # silindir yüzü
    assert sorted((d["eski"], d["yeni"]) for d in f["degisen"]) == [(3, 3), (5, 5)]  # delikli iki düzlem
    assert all(d["yerel"] and d["eslesme"] == "egri" for d in f["degisen"])
    k = f["degisen_kutu"]                     # kutu yalnız delik çevresi: duvarların bütün kutusu DEĞİL
    assert k[0] == pytest.approx(6.0) and k[3] == pytest.approx(15.0)
    assert k[1] == pytest.approx(6.0) and k[4] == pytest.approx(14.0)


def test_delik_capi_degisti():
    f = F.yuz_farki(kutu_yz(r=4), kutu_yz(r=3))
    k = f["degisen_kutu"]
    assert k[0] == pytest.approx(6.0) and k[3] == pytest.approx(14.0)
    assert len(f["ayni"]) == 4


def test_yuz_eklendi():
    f = F.yuz_farki(kutu_yz(), kutu_yz(delik2=(30.0, 2.0)))
    assert f["eklenen"] == [8] and not f["silinen"]
    assert f["degisen_kutu"][0] == pytest.approx(28.0) and f["degisen_kutu"][3] == pytest.approx(32.0)


def test_kutu_uzadi_yalniz_uc_degisir():
    f = F.yuz_farki(kutu_yz(L=40), kutu_yz(L=42))
    k = f["degisen_kutu"]
    # uzun kenarlar aynı doğru üzerinde uzadı: yalnız fark aralığı (x = 40..42) değişmiş sayılır
    assert k[0] == pytest.approx(40.0, abs=1e-3) and k[3] == pytest.approx(42.0, abs=1e-3)


def test_kutu_genisledi_butun_alan_degisir():
    f = F.yuz_farki(kutu_yz(W=20), kutu_yz(W=21))
    k = f["degisen_kutu"]
    assert k[0] <= 1e-3 and k[3] >= 40 - 1e-3   # x boyunca her şey değişti: yerelleştirilemez


def test_ada_gore_esleme_ve_yama_degisimi():
    a, b = kutu_yz(r=4), kutu_yz(r=3)
    a["faces"][6]["name"] = b["faces"][6]["name"] = "delik"
    f = F.yuz_farki(a, b)
    assert {"eski": 7, "yeni": 7}.items() <= [d for d in f["degisen"] if d["eslesme"] == "ad"][0].items()
    assert not f["eklenen"] and not f["silinen"]
    c = kutu_yz()
    f = F.yuz_farki(c, c, eski_yama={i: "walls" for i in range(1, 8)}, yeni_yama={**{i: "walls" for i in range(1, 8)}, 6: "outlet"})
    assert f["yama_degisti"] and not f["geometri_degisti"]


def test_imza_karsilastirma():
    a = kutu_yz()
    ia = F.yuz_imzasi(a, {i: "walls" for i in range(1, 8)})
    assert F.imzalar_ayni(ia, copy.deepcopy(ia))
    ib = F.yuz_imzasi(a, {**{i: "walls" for i in range(1, 8)}, 1: "inlet"})
    assert not F.imzalar_ayni(ia, ib)                                   # yama ataması imzanın parçası
    assert not F.imzalar_ayni(ia, F.yuz_imzasi(kutu_yz(cx=10.001), {i: "walls" for i in range(1, 8)}))


# ------------------------------------------------------------------------------------------------ cfg
def test_cfg_okuma():
    c = C.ayristir(KUTU_CFG)
    assert c.geometri == "g.step" and c.cikis_openfoam == "vakaCase" and c.mesher == "mimesh"
    assert [(y.ad, y.tip, y.yuzler) for y in c.yamalar] == [("inlet", "inlet", [1]), ("outlet", "outlet", [6]), ("walls", "wall", [2, 3, 4, 5, 7])]
    b = c.boyutlar([0, 0, 0, 40, 20, 20])
    assert b["max"] == pytest.approx(1.0) and b["min"] == pytest.approx(40 / 1024) and b["max_varsayilan"]
    k = c.katman()
    assert (k["n"], k["buyume"], k["kip"], k["deger"], k["yamalar"]) == (3, 1.2, "transition", 0.272, ["walls"])
    # son katman 0.272 h, oran 1.2, 3 katman: 0.272 (1 + 1/1.2 + 1/1.44) h
    assert c.katman_kalinligi(1.0) == pytest.approx(0.272 * (1 + 1 / 1.2 + 1 / 1.44))
    c2 = C.ayristir("layers n 4 growth 1.5 firstHeight 0.01 patches a b\nmaxSize 2\nmaxCellSize 3\n")
    assert c2.katman_kalinligi(5.0) == pytest.approx(0.01 * (1 + 1.5 + 2.25 + 3.375))
    assert c2.boyutlar([0, 0, 0, 1, 1, 1])["hucre"] == 3.0
    assert C.ayristir("layers n 3 growth 1.2\n").katman_kalinligi(1.0) == 0.0     # yama yok: katman uygulanmaz


def test_cfg_label_yamasi_isaretlenir():
    c = C.ayristir("patch a type wall label govde\npatch b faces 1 2\n")
    assert c.yamalar[0].diger and not c.yamalar[1].diger and c.yamalar[1].tip is None
    assert any("label" in n for n in K.on_kosullar(C.ayristir(KUTU_CFG + "patch z label q\n"), kutu_yz()))


def test_on_kosullar():
    yz = kutu_yz()
    assert K.on_kosullar(C.ayristir(KUTU_CFG), yz) == []
    assert any("legacy" in n for n in K.on_kosullar(C.ayristir(KUTU_CFG + "layerMethod legacy\n"), yz))
    assert any("fluent" in n for n in K.on_kosullar(C.ayristir(KUTU_CFG + "output fluent a.msh\n"), yz))
    assert any("boiBody" in n for n in K.on_kosullar(C.ayristir(KUTU_CFG + "boiBody volume 2 0.5\n"), yz))
    yz2 = copy.deepcopy(yz)
    yz2["volumes"].append(dict(yz2["volumes"][0], id=2))
    assert any("katı" in n for n in K.on_kosullar(C.ayristir(KUTU_CFG), yz2))


# ------------------------------------------------------------------------------------------------ bölge seçimi
ALAN = [0, 0, 0, 40, 20, 20]


def test_bolge_secimi_dilim():
    c = C.ayristir(KUTU_CFG)
    f = F.yuz_farki(kutu_yz(cx=18), kutu_yz(cx=19))
    p = BG.bolge_sec(f["degisen_kutu"], ALAN, c, eksenler=["x"])
    pay = 2 * 1.0 + c.katman_kalinligi(1.0)
    assert p.eksen == 0 and p.tasarim == 1 and p.n_bolge == 3
    assert p.konumlar == pytest.approx([14 - pay, 23 + pay]) and p.pay == pytest.approx(pay)
    assert p.duzlemler()[0] == pytest.approx([14 - pay, 0, 0, 1, 0, 0])
    assert BG.BolgePlani.sozlukten(p.sozluk()).konumlar == p.konumlar


def test_bolge_secimi_uc_ve_eksen():
    c = C.ayristir(KUTU_CFG)
    f = F.yuz_farki(kutu_yz(cx=5, r=3), kutu_yz(cx=5.5, r=3))     # değişiklik x- ucunda: 2 bölge
    p = BG.bolge_sec(f["degisen_kutu"], ALAN, c, eksenler=["x"])
    assert p.n_bolge == 2 and p.tasarim == 0
    p = BG.bolge_sec(f["degisen_kutu"], ALAN, c, eksenler=["x"], k=1.0)   # küçük pay: x- yanında da sabit bölge kalmaz (en az kalınlık)
    assert p.n_bolge == 2
    # delik z boyunca: z ekseni seçilemez, y ekseninde pay büyük; otomatik seçim en küçük payı (x) alır
    assert BG.bolge_sec(f["degisen_kutu"], ALAN, c).eksen == 0


def test_bolge_reddi():
    c = C.ayristir(KUTU_CFG)
    with pytest.raises(BG.BolgeReddi, match="değişen yüz yok"):
        BG.bolge_sec(None, ALAN, c)
    f = F.yuz_farki(kutu_yz(W=20), kutu_yz(W=21))
    with pytest.raises(BG.BolgeReddi):
        BG.bolge_sec(f["degisen_kutu"], ALAN, c)
    f = F.yuz_farki(kutu_yz(cx=18), kutu_yz(cx=19))
    with pytest.raises(BG.BolgeReddi, match="%"):
        BG.bolge_sec(f["degisen_kutu"], ALAN, c, eksenler=["x"], en_cok_oran=0.2)
    with pytest.raises(BG.BolgeReddi):
        BG.bolge_sec(f["degisen_kutu"], ALAN, c, eksenler=["z"])     # delik z boyunca bütün alanı kaplar


def test_periyodiklik_ekseni_kisitlar():
    c = C.ayristir(KUTU_CFG + "periodic a b rotational 0 0 0 1 0 0 30\n")
    assert BG.izinli_eksenler(c)[0] == [0]
    c = C.ayristir(KUTU_CFG + "periodic a b translational 0 20 0\n")
    assert BG.izinli_eksenler(c)[0] == [0, 2]
    c = C.ayristir(KUTU_CFG + "periodic a b rotational 0 0 0 1 1 0 30\n")
    with pytest.raises(BG.BolgeReddi, match="periyodik"):
        BG.bolge_sec([10, 5, 5, 12, 8, 8], ALAN, c)


def test_sabit_plan():
    p = BG.sabit_plan("x", [30, 10], degisen_kutu=[12, 0, 0, 20, 1, 1])
    assert p.konumlar == [10.0, 30.0] and p.tasarim == 1 and p.sabitlenmis
    assert BG.sabit_plan("x", [25]).tasarim == 1
    assert BG.sabit_plan("y", [5, 10, 15]).tasarim == 1
    with pytest.raises(BG.BolgeReddi, match="kesiyor"):
        BG.sabit_plan("x", [15], degisen_kutu=[12, 0, 0, 20, 1, 1])
    assert BG.duzlem_mesafesi(p, [12, 0, 0, 20, 1, 1]) == pytest.approx(2.0)
    assert BG.duzlem_mesafesi(p, [8, 0, 0, 20, 1, 1]) < 0


def test_roller_ve_ag_sirasi():
    ilk = BG.roller(3, 1)
    assert ilk == [[("arayuz_1", "yaz")], [("arayuz_1", "oku"), ("arayuz_2", "oku")], [("arayuz_2", "yaz")]]
    assert BG.ag_sirasi(ilk, [0, 1, 2]) == [0, 2, 1]
    assert BG.roller(2, 0) == [[("arayuz_1", "oku")], [("arayuz_1", "yaz")]]
    # dört bölge, tasarım 2: uzak olan yazar; zincir b1 -> b2 -> b3 <- b4
    r4 = BG.roller(4, 2)
    assert r4[1] == [("arayuz_1", "oku"), ("arayuz_2", "yaz")] and BG.ag_sirasi(r4, range(4)) == [0, 1, 3, 2]
    # yerel: yalnız b2 değişti -> rolleri aynı
    assert BG.roller(3, 1, {1}, ilk) == ilk and BG.ag_sirasi(ilk, [1]) == [1]
    # yalnız b3 (eski yazan) değişti: kendi kaydını okur, b2'nin rolü aynı kalır
    y = BG.roller(3, 1, {2}, ilk)
    assert y[2] == [("arayuz_2", "oku")] and y[1] == ilk[1] and y[0] == ilk[0]
    assert BG.ag_sirasi(y, [2]) == [2]
    # sonra b2 ve b3 birlikte değişirse aralarındaki arayüz ilk kurala döner
    z = BG.roller(3, 1, {1, 2}, y)
    assert z[2] == [("arayuz_2", "yaz")] and z[1] == ilk[1] and BG.ag_sirasi(z, [1, 2]) == [2, 1]


# ------------------------------------------------------------------------------------------------ bölge cfg'si
def _bolge(yama, arayuzler, ad="b2"):
    return K.Bolge(1, ad, __import__("pathlib").Path("bolge_2.step"), {"faces": [], "bbox": [0] * 6}, yama, {}, arayuzler)


def test_bolge_cfg_metni():
    c = C.ayristir(KUTU_CFG + "faceSize inlet 0.5\nfaceSize walls 0.7\nsurfaceImprove on\nsurfaceLoad a b.msh\nmaxNonOrtho 65\n"
                              "gapCells 3 patches walls inlet\nperiodic inlet outlet translational 40 0 0\n")
    b = _bolge({1: "walls", 2: "walls", 3: "arayuz_1", 4: "arayuz_2", 5: "walls"}, ["arayuz_1", "arayuz_2"])
    metin, uyari = K.bolge_cfg_metni(c, b, [("arayuz_1", "oku"), ("arayuz_2", "oku", "arayuz_2.ayna.pmif")], c.boyutlar([0, 0, 0, 40, 20, 20]))
    s = metin.splitlines()
    assert "geometry bolge.step" in s and "output openfoam vaka" in s and "regionName b2" in s
    assert "patch walls type wall faces 1 2 5" in s and "patch arayuz_1 type patch faces 3" in s
    assert not any(x.startswith("patch inlet") or x.startswith("patch outlet") for x in s)
    assert "interfaceRead arayuz_1 ../arayuz_1.pmif" in s and "interfaceRead arayuz_2 ../arayuz_2.ayna.pmif" in s
    assert "maxSize 1.0" in s and any(x.startswith("minSize 0.0390625") for x in s)        # TAM modelin kutusundan
    assert "layers n 3 growth 1.2 transition 0.272 patches walls" in s
    assert "faceSize walls 0.7" in s and not any("faceSize inlet" in x for x in s)
    assert "gapCells 3 patches walls" in s and "maxNonOrtho 65" in s
    assert not any(x.startswith(("surfaceImprove", "surfaceLoad", "periodic")) for x in s)   # çift bu bölgede yok
    assert len(uyari) == 2
    # parmak izi yüz numaralarından bağımsız
    b2 = _bolge({11: "walls", 7: "walls", 3: "arayuz_1", 4: "arayuz_2", 9: "walls"}, ["arayuz_1", "arayuz_2"])
    m2, _ = K.bolge_cfg_metni(c, b2, [("arayuz_1", "oku"), ("arayuz_2", "oku", "arayuz_2.ayna.pmif")], c.boyutlar([0, 0, 0, 40, 20, 20]))
    assert m2 != metin and O.cfg_etkin_satirlari(m2) == O.cfg_etkin_satirlari(metin)


def test_bolge_cfg_periyodik_ve_katmansiz():
    c = C.ayristir(KUTU_CFG + "patch p1 type patch faces 8\npatch p2 type patch faces 9\nperiodic p1 p2 rotational 0 0 0 1 0 0 30\n")
    b = _bolge({1: "p1", 2: "p2", 3: "arayuz_1", 4: "inlet"}, ["arayuz_1"], "b1")
    metin, _ = K.bolge_cfg_metni(c, b, [("arayuz_1", "yaz")], c.boyutlar([0, 0, 0, 40, 20, 20]))
    s = metin.splitlines()
    assert "periodic p1 p2 rotational 0 0 0 1 0 0 30" in s and "interfaceWrite arayuz_1 ../arayuz_1.pmif" in s
    assert "layers n 3 growth 1.2 transition 0.272 patches" in s          # bölgede katmanlı yama yok: boş liste = katman yok
    yarim = _bolge({1: "p1", 3: "arayuz_1"}, ["arayuz_1"], "b1")
    with pytest.raises(K.KesimHatasi, match="yarım"):
        K.bolge_cfg_metni(c, yarim, [("arayuz_1", "yaz")], c.boyutlar([0, 0, 0, 40, 20, 20]))


# ------------------------------------------------------------------------------------------------ parmak izi
def test_parmak_izi(tmp_path):
    exe = tmp_path / "pm"
    exe.write_bytes(b"program-1")
    yz = kutu_yz()
    imza = F.yuz_imzasi(yz, {i: "walls" for i in range(1, 8)})
    pm = tmp_path / "a.pmif"
    pm.write_text("PMIF 1\n")
    a = O.parmak_izi(exe, "mimesh", "geometry x.step\nmaxSize 1\npatch w faces 1 2\n", imza, {"arayuz_1": pm})
    assert O.iz_farki(a, O.parmak_izi(exe, "mimesh", "# yorum\ngeometry y.step\nmaxSize   1\npatch w faces 5 6\n", imza, {"arayuz_1": pm})) is None
    assert "ayarları" in O.iz_farki(a, O.parmak_izi(exe, "mimesh", "maxSize 2\n", imza, {"arayuz_1": pm}))
    assert "çekirdeği" in O.iz_farki(a, O.parmak_izi(exe, "gmsh", "maxSize 1\n", imza, {"arayuz_1": pm}))
    assert "geometrisi" in O.iz_farki(a, O.parmak_izi(exe, "mimesh", "maxSize 1\n", F.yuz_imzasi(kutu_yz(cx=10.5), {i: "walls" for i in range(1, 8)}), {"arayuz_1": pm}))
    pm.write_text("PMIF 1\nx\n")
    assert ".pmif" in O.iz_farki(a, O.parmak_izi(exe, "mimesh", "maxSize 1\n", imza, {"arayuz_1": pm}))
    pm.write_text("PMIF 1\n")
    exe.write_bytes(b"program-2 (yeni)")
    assert "programı" in O.iz_farki(a, O.parmak_izi(exe, "mimesh", "maxSize 1\n", imza, {"arayuz_1": pm}))
    assert O.iz_farki(None, a) is not None
    O.durum_yaz(tmp_path, {"kip": "tam", "parmakizi": a})
    assert O.durum_oku(tmp_path)["kip"] == "tam" and O.durum_oku(tmp_path / "yok") is None


# ------------------------------------------------------------------------------------------------ ayna .pmif
def _pmif_metni():
    poly = "section poly 5 2\nP 0x0p+0 0x0p+0 0x0p+0 1\nP 0x1p+0 0x0p+0 0x0p+0 1\nP 0x1p+0 0x1p+0 0x0p+0 1\nP 0x0p+0 0x1p+0 0x0p+0 1\n" \
           "P 0x1p+1 0x1p+0 0x0p+0 0\nF 4 0 1 2 3\nF 3 1 4 2\n"
    surf = "section surface 0\n"
    return ("PMIF 1\nprogram deneme\ninterface 1\npatch arayuz_1\nregion b1\ngeometry_sha256 -\ncfg_sha256 -\nscale 0x1p+0\ntransform identity\n"
            + surf + poly + "sha256 surface " + hashlib.sha256(surf.encode()).hexdigest() + "\nsha256 poly "
            + hashlib.sha256(poly.encode()).hexdigest() + "\nend\n"), poly


def test_pmif_ayna(tmp_path):
    metin, poly = _pmif_metni()
    k, h = tmp_path / "a.pmif", tmp_path / "a.ayna.pmif"
    k.write_text(metin, newline="\n")
    assert PF.baslik_oku(k)["region"] == "b1" and PF.baslik_oku(k)["patch"] == "arayuz_1"
    PF.ayna_yaz(k, h)
    y = h.read_text().split("\n")
    assert "F 4 0 3 2 1" in y and "F 3 1 2 4" in y                    # ilk nokta ortak, döngü ters
    yeni_poly = poly.replace("F 4 0 1 2 3", "F 4 0 3 2 1").replace("F 3 1 4 2", "F 3 1 2 4")
    assert "sha256 poly " + hashlib.sha256(yeni_poly.encode()).hexdigest() in y
    assert [s for s in y if s.startswith(("P ", "sha256 surface", "region"))] == [s for s in metin.split("\n") if s.startswith(("P ", "sha256 surface", "region"))]
    PF.ayna_yaz(h, tmp_path / "b.pmif")                                  # iki kez ayna = asıl
    assert (tmp_path / "b.pmif").read_text() == metin
    (tmp_path / "bozuk.pmif").write_text("merhaba\n")
    with pytest.raises(PF.PmifHatasi):
        PF.baslik_oku(tmp_path / "bozuk.pmif")
