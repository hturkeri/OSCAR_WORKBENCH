import math

import pytest

from rrs import isterler, kurallar
from rrs.kaynak import Defter, KaynakHatasi, denetle


def test_kaynaksiz_deger_reddedilir():
    d = Defter()
    with pytest.raises(KaynakHatasi):
        d.ekle("x", 1.0, "mm", "tahmin")
    with pytest.raises(KaynakHatasi):
        d.ekle("x", 1.0, "mm", "hesap:")
    d.ekle("x", 1.0, "mm", "hesap:test")


def test_defter_gidis_donus(tmp_path):
    d = Defter("b")
    d.ekle("a", 2.5, "mm", "ister:a", "acik", ["g"])
    d.kaydet(tmp_path / "defter.json")
    e = Defter.yukle(tmp_path / "defter.json")
    assert e["a"].deger == 2.5 and e["a"].kaynak == "ister:a" and e.baslik == "b"


def test_denetle_kaynaksiz_sayilari_bulur():
    d = Defter()
    d.ekle("dp", 4.0039587, "%", "hesap:x")
    d.ekle("S", 1.2892, "", "hesap:x")
    d.ekle("oran", 0.3995, "", "hesap:x")
    metin = ("Basınç düşümü %4.00, swirl sayısı 1.289, primer pay %39.95. "
             "Tahmini verim 0.97 olur. Dosya `F12.b0` ve 2026 yılı, 3 adım.")
    k = denetle(metin, [d])
    assert [x["sayi"] for x in k] == ["0.97"]


def test_isterler_eksik_ve_secenek():
    d = isterler.dogrula({"P3_kPa": 101.325, "donus": "XX"}, "on_tasarim")
    eksik = {e["anahtar"] for e in d["eksik"]}
    assert {"T3_K", "mdot_gs", "imalat"} <= eksik
    assert any("donus" in h for h in d["hatalar"])
    assert not d["gecerli"]


def test_ornek_isterler_gecerli(ist):
    assert isterler.dogrula(ist, "reaktif")["gecerli"]


def test_kurallar_veritabani_kaynakli():
    ids = set()
    for k in kurallar.kurallar():
        assert k["id"] not in ids
        ids.add(k["id"])
        assert k.get("kaynak") and k.get("aciklama")
        assert ("deger" in k) if k["seviye"] == "ayar" else ("sinir" in k and k["tur"] in ("min", "max", "aralik"))


def test_ayar_deftere_kaynakla_yazilir():
    d = Defter()
    assert kurallar.ayar("cd_baslangic", d) == 0.75
    assert d["ayar.cd_baslangic"].kaynak == "kural:OT-01"


def test_imalat_kurali_yonteme_gore():
    p = {"prim_type": "flat", "sec_type": "flat", "cfd_chamber_shape": "round"}
    v = {"wall_min": 0.6, "gap_min": 1.2}
    ek = {s["id"]: s for s in kurallar.denetle(p, v, "eklemeli", kategoriler=("imalat",))}
    tl = {s["id"]: s for s in kurallar.denetle(p, v, "talasli", kategoriler=("imalat",))}
    assert ek["IM-EK-01"]["ok"] is True and "IM-TL-01" not in ek
    assert tl["IM-TL-01"]["ok"] is False and math.isclose(tl["IM-TL-01"]["pay"], -0.2)
