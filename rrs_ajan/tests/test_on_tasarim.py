import json

from rrs import on_tasarim
from rrs.kaynak import KAYNAK_TURLERI, Defter


def test_hedefler_saglanir(on, ist):
    assert on["durum"] == "tamam", on.get("hatalar")
    s = on["sonuc"]
    assert abs(s["m_t"] - ist["mdot_gs"]) <= ist["mdot_gs"] * ist["mdot_tol_yuzde"] / 100
    assert ist["primer_pay_min_yuzde"] <= s["split_p"] <= ist["primer_pay_max_yuzde"]
    assert ist["S_min"] <= s["S_mw"] <= ist["S_max"]
    assert s["dp_req"] <= ist["dP_P3_max_yuzde"]
    assert on["isterler_saglaniyor"]
    assert on["kural_ozeti"]["hata"] == 0


def test_her_parametrenin_kaynagi_var(on):
    d = Defter.yukle(on["dosyalar"]["defter"])
    params = [k for k in d.kayitlar.values() if k.ad.startswith("param.")]
    assert len(params) > 100
    for k in params:
        assert k.kaynak.split(":")[0] in KAYNAK_TURLERI, k
    assert d["param.op_p3"].kaynak == "ister:P3_kPa"
    assert d["param.prim_cd"].kaynak == "kural:OT-01"
    assert d["param.sec_angle"].kaynak.startswith("cozucu:")
    assert d["param.req_min_wall"].kaynak == "kural:IM-EK-01"


def test_tasarim_dosyasi_swirler_designer_bicimi(on):
    veri = json.loads(open(on["dosyalar"]["tasarim"], encoding="utf-8").read())
    assert veri["format"] == "radial-radial-swirler/1"
    p = on_tasarim.tasarim_yukle(on["dosyalar"]["tasarim"])
    assert p["cfd_chamber_shape"] == "round" and p["cfd_chamber_size"] == 80.0


def test_eksik_isterle_tasarim_yapilmaz(ist):
    eksik = dict(ist)
    eksik.pop("mdot_gs")
    o = on_tasarim.on_tasarim(eksik)
    assert o["durum"] == "eksik_ister" and any(e["anahtar"] == "mdot_gs" for e in o["eksik"])
