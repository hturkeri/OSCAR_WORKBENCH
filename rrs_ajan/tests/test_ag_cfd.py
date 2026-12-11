import json
import math

import numpy as np
import pytest

from rrs import ag, cfd, degerlendir, on_tasarim
from rrs.kaynak import Defter

YAMALAR = {"inlet": ["a"], "outlet": ["b"], "periodic_1": ["c"], "periodic_2": ["d"], "wall_swirler": ["e"],
           "wall_nozzle": ["f"], "wall_plenum": ["g"], "wall_chamber": ["h"]}
SEK = {"phi0_derece": 10.0, "sektor_derece": 90.0}


@pytest.fixture(scope="module")
def p(on):
    return on_tasarim.tasarim_yukle(on["dosyalar"]["tasarim"])


def test_polymesher_cfg(p):
    d = Defter()
    s = ag.cfg_olustur(p, "/x/cfd_akis.step", YAMALAR, SEK, d)
    assert s[0] == "geometry /x/cfd_akis.step" and "scale 0.001" in s
    assert "patch inlet type inlet label inlet" in s
    assert "patch periodic_1 type patch label periodic_1" in s
    assert "periodic periodic_1 periodic_2 rotational 0 0 0 1 0 0 90" in s
    lay = [l for l in s if l.startswith("layers")][0]
    assert "patches wall_swirler wall_nozzle wall_plenum wall_chamber" in lay
    assert d["ag.minSize"].kaynak.startswith("hesap:") and d["ayar.gecit_hucre_sayisi"].kaynak == "kural:AG-01"
    assert 0 < d["ag.ilk_katman"].deger < d["ag.minSize"].deger


def test_ilk_katman_bagintisi():
    r = ag.ilk_katman_yuksekligi(U=50.0, L=0.01, rho=1.2, mu=1.8e-5, yplus=30)
    Re = 1.2 * 50 * 0.01 / 1.8e-5
    cf = 0.026 * Re ** (-1 / 7)
    assert r["y1_m"] == pytest.approx(30 * 1.8e-5 / 1.2 / (50 * math.sqrt(cf / 2)))


def test_stokiyometri_metan():
    s = cfd.stokiyometri("CH4:1")
    assert s["f_st"] == pytest.approx(0.0583, rel=5e-3)           # metan/hava ≈ 1/17.2
    assert cfd.karisim_orani(1.0, s["f_st"]) == pytest.approx(0.0551, rel=5e-3)
    with pytest.raises(ValueError):
        cfd.stokiyometri("CH4:1", "N2:1")                             # O2 yok


@pytest.mark.parametrize("mod", ["soguk", "reaktif"])
def test_vaka_modeli_ve_yazim(p, ist, mod, tmp_path):
    fm, cw = cfd.foamstudio_ice_aktar()
    d = Defter()
    m = cfd.vaka_modeli(p, ist, YAMALAR, 90.0, mod, d, {"periodic_1": "cyclic", "periodic_2": "cyclic"})
    b = {x.name: x for x in m.boundaries}
    assert b["inlet"].zone_type == "mass-flow-inlet"
    assert b["inlet"].mass_flow == pytest.approx(ist["mdot_gs"] * 1e-3 / 4)
    assert b["periodic_1"].zone_type == "cyclic" and b["wall_nozzle"].zone_type == "wall"
    assert m.general.operating_pressure == pytest.approx(ist["P3_kPa"] * 1e3)
    if mod == "reaktif":
        assert m.models.species == "fgm" and m.models.energy
        assert b["inlet"].mixture_fraction == pytest.approx(d["cfd.Z_giris"].deger)
    if mod == "soguk":
        w = cw.CaseWriter(m, tmp_path / "vaka", windows=False)
        w.write_all(write_fields=True)
        assert w.solver == "simpleFoam"
        U = (tmp_path / "vaka" / "0" / "U").read_text()
        assert "flowRateInletVelocity" in U
    s = cfd.ornekleme_sozlugu(p, SEK, d)
    assert "cuttingPlane" in s and "rrsEksen" in s


def _vtk_disk(yol, R0, U0, Om, theta):
    """Sektör diski (x = 0): u_x = U0, u_θ = Ω r. Legacy ASCII VTK, CELL_DATA U."""
    nr, nt = 40, 60
    r = np.linspace(0, R0, nr + 1)
    t = np.linspace(0, theta, nt + 1)
    pts, polys, U = [], [], []
    idx = {}
    for i, rr in enumerate(r):
        for j, tt in enumerate(t):
            idx[i, j] = len(pts)
            pts.append((0.0, rr * math.cos(tt), rr * math.sin(tt)))
    for i in range(nr):
        for j in range(nt):
            polys.append([idx[i, j], idx[i + 1, j], idx[i + 1, j + 1], idx[i, j + 1]])
            rc, tc = 0.5 * (r[i] + r[i + 1]), 0.5 * (t[j] + t[j + 1])
            U.append((U0, -Om * rc * math.sin(tc), Om * rc * math.cos(tc)))
    satir = ["# vtk DataFile Version 2.0", "test", "ASCII", "DATASET POLYDATA", f"POINTS {len(pts)} float"]
    satir += [" ".join(f"{c:.9g}" for c in q) for q in pts]
    satir.append(f"POLYGONS {len(polys)} {5 * len(polys)}")
    satir += ["4 " + " ".join(map(str, q)) for q in polys]
    satir += [f"CELL_DATA {len(polys)}", "FIELD attributes 1", f"U 3 {len(polys)} float"]
    satir += [" ".join(f"{c:.9g}" for c in u) for u in U]
    yol.write_text("\n".join(satir))


def test_swirl_sayisi_kati_cisim_donmesi(tmp_path):
    R0, U0, Om = 0.02, 10.0, 500.0
    _vtk_disk(tmp_path / "k.vtk", R0, U0, Om, math.pi / 2)
    s = degerlendir.swirl_sayisi(degerlendir.vtk_oku(tmp_path / "k.vtk"), R=R0)
    assert s["S"] == pytest.approx(Om * R0 / (2 * U0), rel=2e-3)


def test_degerlendir_sentetik_vaka(p, ist, tmp_path):
    vaka = tmp_path / "vaka"
    pp = vaka / "postProcessing"
    rho = on_tasarim.hesapla(p)["degerler"]["rho"]
    mdot_s = ist["mdot_gs"] * 1e-3 / 4
    dp = ist["dP_P3_tasarim_yuzde"] / 100 * ist["P3_kPa"] * 1e3
    for ad, deger in (("rrs_mdot__inlet", -mdot_s / rho), ("rrs_mdot__outlet", mdot_s / rho),
                      ("rrs_p__inlet", dp / rho), ("rrs_p__outlet", 0.0)):
        f = pp / ad / "0" / "surfaceFieldValue.dat"
        f.parent.mkdir(parents=True)
        f.write_text("# Time  x\n" + "\n".join(f"{i} {deger}" for i in range(1, 50)))
    k = pp / "rrsKesit" / "1000"
    k.mkdir(parents=True)
    _vtk_disk(k / "U_kesit0.vtk", 0.02, 10.0, 500.0, math.pi / 2)
    e = pp / "rrsEksen" / "1000"
    e.mkdir(parents=True)
    st = on_tasarim._sw()[0].stations(on_tasarim._sw()[1].coerce(p))
    xs = np.linspace(st.x_front, st.x_out, 200) * 1e-3
    ux = np.where((xs > st.x_fe * 1e-3 + 0.01) & (xs < st.x_fe * 1e-3 + 0.05), -1.0, 5.0)
    (e / "eksen_U.xy").write_text("\n".join(f"{x} {u} 0 0" for x, u in zip(xs, ux)))
    (vaka / "rrs_vaka.json").write_text(json.dumps({"mod": "soguk", "sektor": SEK, "cozucu": "simpleFoam",
                                                    "sikistirilamaz": True}))
    s = degerlendir.degerlendir(vaka, p, ist)
    m = s["metrikler"]
    assert m["cfd_mdot_gs"] == pytest.approx(ist["mdot_gs"], rel=1e-9)
    assert m["cfd_dP_P3_yuzde"] == pytest.approx(ist["dP_P3_tasarim_yuzde"], rel=1e-9)
    assert m["cfd_kutle_dengesizligi"] == pytest.approx(0.0, abs=1e-9)
    assert m["cfd_crz_var"] == 1 and m["cfd_crz_uzunluk_mm"] == pytest.approx(40, abs=1.0)
    assert 0 < m["cfd_Cd_etkin"] < 1.5
    d = Defter.yukle(s["dosyalar"]["defter"])
    assert d["cfd_dP_P3_yuzde"].kaynak.startswith("cfd:vaka/postProcessing/rrs_p__inlet")
    q, kayit = degerlendir.kalibre(p, s, "vaka")
    assert q["prim_cd"] == q["sec_cd"] == round(m["cfd_Cd_etkin"], 4) and kayit["kaynak"] == "kalibrasyon:vaka"
