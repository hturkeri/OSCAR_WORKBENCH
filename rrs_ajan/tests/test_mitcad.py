import math

import numpy as np
import pytest

from rrs import mitcad, on_tasarim


@pytest.fixture(scope="module")
def p(on):
    return on_tasarim.tasarim_yukle(on["dosyalar"]["tasarim"])


def test_kroki_bolge_anahtari():
    k = mitcad.Kroki("xy")
    k.cizgi((0, 0), (10, 0))
    k.cizgi((10, 0), (10, 5))
    k.cizgi((10, 5), (0, 5))
    k.cizgi((0, 5), (0, 0))
    # MitCad örneği r{c1[c4,c2],...} ile aynı yapı; noktalar kimlik uzayını paylaştığından c3, c5, c7, c8
    assert k.bolge() == "r{c3[c8,c5],c5[c3,c7],c7[c5,c8],c8[c7,c3]}"
    assert len([e for e in k.entities if e["type"] == "point"]) == 4


def test_yay_saat_yonu_tersine_cevrilir():
    k = mitcad.Kroki()
    k.yay((1, 0), (0, -1), (0, 0))          # kısa yol saat yönünde → uçlar yer değiştirir
    arc = [e for e in k.entities if e["type"] == "arc"][0]
    at = {e["id"]: e["at"] for e in k.entities if e["type"] == "point"}
    assert at[arc["start"]] == [0.0, -1.0] and at[arc["end"]] == [1.0, 0.0]


def test_cizim_betigi_yapisi(p, tmp_path):
    c = mitcad.cizim_betigi(p, tmp_path)
    kom = c["betik"]
    uid = [k["uid"] for k in kom if k["cmd"] == "add_feature"]
    assert uid == [f"F{i}" for i in range(1, len(uid) + 1)]
    turler = [k["def"]["type"] for k in kom if k["cmd"] == "add_feature"]
    assert turler.count("circular_pattern") == 2
    assert "intersect" in [k["def"].get("operation") for k in kom if k["cmd"] == "add_feature"]
    # her revolve/extrude profili kendinden önceki krokiye ve onun bölge anahtarına bakar
    tanim = {k["uid"]: k["def"] for k in kom if k["cmd"] == "add_feature"}
    for d in tanim.values():
        for pr in d.get("profiles", []):
            assert tanim[pr["sketch"]]["type"] == "sketch" and pr["region"].startswith("r{")
    assert c["sorgu"] == {"query": "faces", "body": c["govdeler"]["cfd"], "geometry": True}
    assert kom[-1]["cmd"] == "export"


def test_sektor_acisi_ve_baslangic(p):
    assert mitcad.sektor_acisi(p) == 360 / math.gcd(p["prim_n"], p["sec_n"])
    s = mitcad.sektor_baslangici(p)
    assert 0 <= s["phi0_derece"] < s["sektor_derece"]
    assert s["en_yakin_kanat_kenari_derece"] > 1.0


def test_jetli_ya_da_kare_oda_reddedilir(p, tmp_path):
    with pytest.raises(ValueError):
        mitcad.cizim_betigi({**p, "cfd_chamber_shape": "square"}, tmp_path)


def test_yuz_betigi():
    k = mitcad.yuz_betigi("F2.b0", {"inlet": ["F2:a"], "outlet": ["F9:b"]}, "x.step")
    assert k[0] == {"cmd": "add_selection_set", "name": "inlet", "members": [{"body": "F2.b0", "face": "F2:a"}]}
    assert k[-1] == {"cmd": "export", "path": "x.step", "bodies": ["F2.b0"]}


# ------------------------------------------------------------------ OCC ile MitCad `faces` sorgusu öykünmesi
def _occ_yuzler(p, sek):
    """Swirler Designer OCC modeli ∩ sektör kaması; yüzler MitCad `faces` (geometry) biçiminde."""
    pytest.importorskip("OCP")
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.BRepGProp import BRepGProp
    from OCP.GeomAbs import GeomAbs_Cylinder, GeomAbs_Plane
    from OCP.GProp import GProp_GProps
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeRevol
    from OCP.gp import gp_Ax1, gp_Dir, gp_Pnt
    from rrs.yollar import swirler_ice_aktar
    swirler_ice_aktar()
    from swirler import design, geometry
    from swirler.params import coerce

    pp = coerce(p)
    m = geometry.build_model(pp)
    st = design.stations(pp)
    R = max(pp.cfd_plenum_r, pp.cfd_chamber_size / 2) + 5
    yuz = geometry.face_from_segments([design.Seg("line", a, b) for a, b in
                                       (((st.x_in - 1, 0), (st.x_out + 1, 0)), ((st.x_out + 1, 0), (st.x_out + 1, R)),
                                        ((st.x_out + 1, R), (st.x_in - 1, R)), ((st.x_in - 1, R), (st.x_in - 1, 0)))])
    kama = BRepPrimAPI_MakeRevol(yuz, gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(1, 0, 0)),
                                 math.radians(sek["sektor_derece"])).Shape()
    kama = geometry.rotated(kama, math.radians(sek["phi0_derece"]))
    sektor = geometry.common(m.fluid_cfd, [kama])
    out = []
    for i, f in enumerate(geometry.faces(sektor)):
        bb = geometry.bbox(f, precise=True)
        ad = BRepAdaptor_Surface(f)
        g = GProp_GProps()
        BRepGProp.SurfaceProperties_s(f, g)
        d = {"names": [f"F{i}"], "area": g.Mass(), "bbox": {"min": list(bb[:3]), "max": list(bb[3:])}}
        if ad.GetType() == GeomAbs_Plane:
            pl = ad.Plane()
            n = pl.Axis().Direction()
            loc = pl.Location()
            nv = np.array([n.X(), n.Y(), n.Z()])
            d.update(surface="plane", normal=list(nv),
                     origin=list(np.dot([loc.X(), loc.Y(), loc.Z()], nv) * nv))
        elif ad.GetType() == GeomAbs_Cylinder:
            cy = ad.Cylinder()
            a = cy.Axis().Direction()
            d.update(surface="cylinder", axis=[a.X(), a.Y(), a.Z()], radius=cy.Radius())
        else:
            d["surface"] = "other"
        out.append(d)
    return out


def test_yuz_siniflandirma_occ_oykunmesi(p, tmp_path):
    c = mitcad.cizim_betigi(p, tmp_path)
    sek, ist = c["sektor"], c["istasyonlar"]
    yuzler = _occ_yuzler(p, sek)
    alan = {f["names"][0]: f["area"] for f in yuzler}
    y = mitcad.yuzleri_siniflandir(yuzler, ist, sek)
    assert set(y) >= {"inlet", "outlet", "periodic_1", "periodic_2", "wall_swirler", "wall_plenum", "wall_chamber",
                      "wall_nozzle"}
    oran = sek["sektor_derece"] / 360.0
    A_in = sum(alan[a] for a in y["inlet"])
    A_out = sum(alan[a] for a in y["outlet"])
    assert A_in == pytest.approx(oran * math.pi * ist["plenum_r"] ** 2, rel=1e-3)
    assert A_out == pytest.approx(oran * math.pi * ist["oda_r"] ** 2, rel=1e-3)
    A1 = sum(alan[a] for a in y["periodic_1"])
    A2 = sum(alan[a] for a in y["periodic_2"])
    assert A1 == pytest.approx(A2, rel=1e-6)
