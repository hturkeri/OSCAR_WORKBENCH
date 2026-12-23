"""pmyerel: bölgeden bağımsız boyut alanı (boyut.py, sizeRecordWrite / sizeRecordRead, interfaceSizing).

Birim testleri polyMesher gerektirmez; uçtan uca testler PM_BIN (sizeRecord* anahtarlarını bilen polyMesher) ve gmsh Python
modülü (yalnız test geometrisi) ister, yoksa atlanır."""
import os
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from pmyerel import boyut as B, denetim as D, onbellek as O, polymesh as P  # noqa: E402
from pmyerel.calistir import calistir  # noqa: E402

PM = os.environ.get("PM_BIN")
try:
    import gmsh  # noqa: F401
    GMSH = True
except Exception:  # pragma: no cover
    GMSH = False
e2e = pytest.mark.skipif(not PM or not os.path.isfile(PM or "") or not GMSH, reason="PM_BIN (polyMesher) ve gmsh modülü gerekir")


def test_kayit_gidis_donus(tmp_path):
    k = B.Kayit({3: "0.77700000000000002", 1: "1.5"}, [("1", "2", "3", "0.40000000000000002"), ("-1e-07", "0", "5", "1.2")])
    B.yaz(tmp_path / "a.pmb", k)
    metin = (tmp_path / "a.pmb").read_text()
    assert metin.splitlines() == ["PMBOYUT 1", "F 1 1.5", "F 3 0.77700000000000002", "S 1 2 3 0.40000000000000002", "S -1e-07 0 5 1.2", "end"]
    g = B.oku(tmp_path / "a.pmb")
    assert g.yuz == k.yuz and g.kaynak == k.kaynak
    B.yaz(tmp_path / "b.pmb", g)
    assert (tmp_path / "b.pmb").read_bytes() == (tmp_path / "a.pmb").read_bytes()      # sayılar metin olarak aynen taşınır
    (tmp_path / "c.pmb").write_text("PMBOYUT 1\nF 1 1.5\n")
    with pytest.raises(B.BoyutHatasi):
        B.oku(tmp_path / "c.pmb")


def test_tasi_ve_bolge_kaydi():
    eski = B.Kayit({1: "1.0", 2: "0.5", 3: "0.8", 4: "0.9"}, [("5", "0", "0", "0.5"), ("25", "0", "0", "0.5"), ("45", "0", "0", "1.4")])
    fark = {"ayni": [[1, 1], [2, 3]], "degisen": [{"eski": 3, "yeni": 2}, {"eski": 4, "yeni": 5}], "eklenen": [6], "silinen": []}
    y = B.tasi(eski, fark, kesilen={2})
    # aynı yüzler yeni numaralarıyla; değişen yüz yalnız kesiliyorsa (birden çok bölgede) eski boyunu korur
    assert y.yuz == {1: "1.0", 3: "0.5", 2: "0.8"} and y.kaynak == eski.kaynak
    b = B.bolge_kaydi(y, {10: 1, 11: 2, 12: 0, 13: 6}, 0, (10.0, 30.0), h_ust=1.5, egim=0.2)
    assert b.yuz == {10: "1.0", 11: "0.8"}                       # arayüz yüzü (köken 0) ve kayıtsız yüz yok
    # x = 5: dışarıda, 0.5 + 0.2 x 5 = 1.5 -> etkisiz (h_ust'a ulaşmış); x = 25: içeride (bölgenin kendi kaynağı); x = 45: 1.4 + 3 > 1.5
    assert b.kaynak == []
    b = B.bolge_kaydi(y, {}, 0, (10.0, 30.0), h_ust=1.6, egim=0.2)
    assert b.kaynak == [("5", "0", "0", "0.5")]


def test_parmak_izi_boyut(tmp_path):
    exe = tmp_path / "exe"
    exe.write_bytes(b"x")
    (tmp_path / "k.pmb").write_text("PMBOYUT 1\nend\n")
    imza = {"bbox": [0, 0, 0, 1, 1, 1], "faces": []}
    a = O.parmak_izi(exe, "mimesh", "minSize 1\n", imza)
    b = O.parmak_izi(exe, "mimesh", "minSize 1\n", imza, boyut=tmp_path / "k.pmb")
    assert "boyut_sha256" not in a and O.iz_farki(a, a) is None          # kayıtsız parmak izi eskisiyle aynı
    assert O.iz_farki(a, b) == "bölgenin boyut kaydı değişti" and O.iz_farki(b, b) is None


def _bolge_gunlugu(d, ad):
    return (d / "durum" / "bolgeler" / ad / "gunluk.txt").read_text(errors="replace")


def _arayuz_orani(vaka, r):
    M = P.oku(vaka)
    V, _ = D.hucre_geometrisi(M)
    bid = np.zeros(M.n_hucre, int)
    for b in r["bolgeler"]:
        bid[b["ofset"]:b["ofset"] + b["hucre"]] = int(b["ad"][1:])
    o, n = M.sahip[:M.n_ic], M.komsu
    m = bid[o] != bid[n]
    return np.maximum(V[o[m]], V[n[m]]) / np.minimum(V[o[m]], V[n[m]])


def _swirler(d, aci, xm):
    """45 derece periyodik halka sektörü (göbek r 15, kasa r 25, x 0..60) ve tek düz kanat: göbek ve kasa silindirleri üç
    bölgeye yayılır, ince ağ yalnız kanadın çevresindedir (yüz başına tek boyun bölgeye bağlı çıktığı vaka)."""
    import math
    import gmsh
    gmsh.initialize()
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        o = gmsh.model.occ
        a = o.addCylinder(0, 0, 0, 60, 0, 0, 25, angle=math.radians(45))
        h = o.addCylinder(-1, 0, 0, 62, 0, 0, 15)
        b = o.addBox(-5, -0.65, 13, 10, 1.3, 14)
        o.rotate([(3, b)], 0, 0, 0, 0, 0, 1, math.radians(aci))
        o.translate([(3, b)], xm, 0, 0)
        o.rotate([(3, b)], 0, 0, 0, 1, 0, 0, math.radians(22.5))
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
            elif abs(bb[0]) < 1e-6 and abs(bb[3] - 60) < 1e-6:
                per.append((math.atan2(c[2], c[1]), t))
            else:
                yama["wall"].append(t)
        per.sort()
        yama["per1"], yama["per2"] = [per[0][1]], [per[1][1]]
        gmsh.write(str(d / "g.step"))
    finally:
        gmsh.finalize()
    tip = {"in": "inlet", "out": "outlet", "per1": "patch", "per2": "patch", "wall": "wall"}
    s = "geometry g.step\nscale 0.001\nmesher mimesh\nminSize 0.5\nmaxSize 2\n"
    for k, f in yama.items():
        s += "patch %s type %s faces %s\n" % (k, tip[k], " ".join(map(str, f)))
    s += "periodic per1 per2 rotational 0 0 0 1 0 0 45\nlayers n 3 growth 1.2 transition 0.272 patches wall\noutput openfoam vakaCase\n"
    (d / "vaka.cfg").write_text(s, encoding="utf-8")


@e2e
def test_swirler_boyut_bolgeden_bagimsiz(tmp_path, monkeypatch):
    sonuc = {}
    for ad, kapali in (("acik", False), ("kapali", True)):
        d = tmp_path / ad
        d.mkdir()
        if kapali:
            monkeypatch.setenv("PMYEREL_BOYUT", "0")
        _swirler(d, 35.0, 30.0)
        r0 = calistir(PM, d / "vaka.cfg", d / "durum")
        assert (r0["durum"], r0["kip"]) == ("tamam", "tam"), r0["ozet"]
        _swirler(d, 38.0, 30.5)
        r1 = calistir(PM, d / "vaka.cfg", d / "durum", arayuz_boyut="on" if kapali else None)
        assert (r1["durum"], r1["kip"]) == ("tamam", "bolgeli_ilk"), r1["ozet"]
        assert not [u for u in r1["uyarilar"] if "boyut" in u], r1["uyarilar"]
        cfg_b1 = (d / "durum" / "bolgeler" / "b1" / "bolge.cfg").read_text()
        assert ("sizeRecordRead boyut.pmb" in cfg_b1) == (not kapali)
        assert (d / "durum" / "boyut.pmb").is_file() == (not kapali)
        assert ("sizeRecordRead:" in _bolge_gunlugu(d, "b1")) == (not kapali)
        # isteğe bağlı arayüz kaynakları (interfaceSizing on) yalnız istenince ve yalnız okuyan bölgede
        assert ("interfaceSizing on:" in _bolge_gunlugu(d, "b2")) == kapali and "interfaceSizing" not in _bolge_gunlugu(d, "b1")
        oran1 = _arayuz_orani(d / "vakaCase", r1)
        _swirler(d, 42.0, 31.0)
        r2 = calistir(PM, d / "vaka.cfg", d / "durum", arayuz_boyut="on" if kapali else None)
        assert (r2["durum"], r2["kip"], r2["yerel"]) == ("tamam", "yerel", "evet"), r2["ozet"]
        assert [b["yeniden_kullanildi"] for b in r2["bolgeler"]] == [True, False, True]       # korunan bölgelerin kaydı değişmedi
        ed = D.eslesme_dogrula(d / "vakaCase", d / "vakaCase" / "constant" / "polyMesh.onceki")
        assert ed["gecerli"] and ed["merkez_sapmasi"] < 1e-12, ed
        dn = D.denetle(P.oku(d / "vakaCase"), max_non_ortho=70.0, max_carpiklik=4.0)
        assert dn["gecerli"], dn["hatalar"]
        sonuc[ad] = (r1["hucre"]["toplam"], r2["hucre"]["toplam"], float(np.median(oran1)), float(np.median(_arayuz_orani(d / "vakaCase", r2))),
                     [b["hucre"] for b in r2["bolgeler"]])
    # tek parça ağ (yerel koşunun geometrisi)
    d = tmp_path / "tek"
    d.mkdir()
    _swirler(d, 42.0, 31.0)
    rt = calistir(PM, d / "vaka.cfg", d / "durum")
    n_tek = len(P.etiket_listesi_oku(d / "vakaCase" / "constant" / "polyMesh" / "hucreEslesme"))
    assert rt["kip"] == "tam" and n_tek > 0
    a, k = sonuc["acik"], sonuc["kapali"]
    # kayıtla: bölünmüş ağın hücre sayısı tek parça ağa yakın; kayıtsız (eski davranış) sabit bölgeler belirgin kaba
    assert abs(a[1] / n_tek - 1.0) < 0.12, (a, n_tek)
    assert k[1] / n_tek < 0.85, (k, n_tek)
    # arayüzün iki yanındaki komşu hücre hacim oranının ortancası kayıtla küçülür
    assert a[2] < k[2] - 0.1 and a[3] < k[3] - 0.1, (a, k)
