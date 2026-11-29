"""
Çekirdek testleri (GUI gerektirmez).  Çalıştırma:  python -m pytest -q   veya   python tests/test_core.py
"""
from __future__ import annotations

import math
import os
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from swirler.design import compute, fluid_profile, polyline, stage, stations  # noqa: E402
from swirler.geometry import (build_model, classify_patches, count_solids, face_from_segments, faces,  # noqa: E402
                              revolve, volume)
from swirler.occ_compat import quiet_occ  # noqa: E402
from swirler.params import default_params, load_json, save_json  # noqa: E402
from swirler.presets import get_preset, preset_names  # noqa: E402

quiet_occ()


def test_defaults_valid():
    rep = compute(default_params())
    assert not rep.has_errors, rep.issues


def test_swirl_formula_equivalence():
    """Düz kanat: S = A_e R_i sinα/(A_th R_e)  ≡  A_e tanα / (2π b R_e (1−ψ))  (Beér–Chigier blokajlı)."""
    p = default_params()
    sg = stage(p, "secondary")
    Ae, Re = 300.0, 12.0
    s1 = Ae * sg.offset / (sg.throat_area() * Re)
    s2 = Ae * math.tan(sg.alpha) / (2 * math.pi * sg.b * Re * (1 - sg.blockage()))
    assert abs(s1 - s2) < 1e-9 * s1


def test_profile_revolve_volume_matches_pappus():
    p = default_params()
    segs = fluid_profile(p)
    V_occ = volume(revolve(face_from_segments(segs)))
    pts = polyline(segs, n=4000)
    x, r = pts[:, 0], pts[:, 1]
    # Pappus–Guldin: V = 2π ∮ (r²/2) dx  (kapalı eğri, yön işaretine göre mutlak değer)
    V_num = abs(np.pi * np.sum((r[:-1] ** 2 + r[:-1] * r[1:] + r[1:] ** 2) / 3.0 * np.diff(x)))
    assert abs(V_occ - V_num) / V_occ < 1e-4, (V_occ, V_num)


def _check_model(p, tag):
    m = build_model(p, with_cfd=True)
    i = m.info
    assert i["valid_hardware"] and i["valid_fluid"] and i["valid_cfd"], (tag, i)
    assert i["solids_hardware"] == 1 and i["solids_fluid"] == 1 and i["solids_cfd"] == 1, (tag, i)
    dv = i["V_hardware"] + i["V_fluid"] - i["V_envelope"]
    assert abs(dv) < 1e-4 * i["V_envelope"], (tag, dv)
    if m.liner is not None:
        assert i["valid_liner"] and i["solids_liner"] == 1, (tag, i)
    return m


def test_all_vane_types_build():
    for vt in ("flat", "curved", "slot", "hole"):
        p = default_params()
        p.prim_type = p.sec_type = vt
        if vt == "hole":
            p.prim_d, p.sec_d = 2.8, 4.0
        _check_model(p, vt)


def test_presets_build():
    for name in preset_names():
        p = get_preset(name)
        rep = compute(p)
        assert not rep.has_errors, (name, rep.issues)
        _check_model(p, name)


def test_vane_removal_volume():
    """Kanatlı halkadaki akış hacmi = halka hacmi − N × kanat hacmi (düz kanat, analitik)."""
    from swirler.geometry import stage_fluid
    p = default_params()
    sg = stage(p, "primary")
    V_ring = math.pi * (sg.r_out ** 2 - sg.r_in ** 2) * sg.b
    V_f = volume(stage_fluid(sg))
    # düz kanat kesit alanı ≈ t × (R_i..R_o arasındaki hat uzunluğu); uç kesimleri küçük düzeltme
    V_vanes = sg.n * sg.t * sg.lam_out() * sg.b
    assert abs((V_ring - V_f) - V_vanes) / V_vanes < 0.03, (V_ring - V_f, V_vanes)


def test_patches_and_step_roundtrip():
    from OCP.STEPControl import STEPControl_Reader
    from swirler.export import export_bodies, write_openfoam_package
    m = build_model(default_params(), with_cfd=True)
    groups = classify_patches(m)
    assert {"inlet", "outlet", "wall_swirler"} <= set(groups)
    assert sum(len(v) for v in groups.values()) == len(faces(m.fluid_cfd))
    with tempfile.TemporaryDirectory() as d:
        files = export_bodies(d, m, "step", ["hardware", "nozzle", "fluid_cfd"])
        r = STEPControl_Reader()
        r.ReadFile(files[0])
        r.TransferRoots()
        assert count_solids(r.OneShape()) == 3
        counts = write_openfoam_package(os.path.join(d, "of"), m)
        assert counts["inlet"] > 0 and counts["outlet"] > 0
        assert os.path.getsize(os.path.join(d, "of", "swirler_fluid.stl")) > 1000


def test_internal_only_patches():
    # keskin köşeli, eşit olmayan girişler: her kanal ağzı ayrı yüz
    p = default_params()
    p.update(dict(cfd_plenum=False, cfd_chamber=False, inlet_equal=False, fil_A=0.0, fil_B=0.0, fil_C=0.0))
    g = classify_patches(build_model(p, with_cfd=True))
    assert len(g.get("inlet_primary", [])) == p.prim_n
    assert len(g.get("inlet_secondary", [])) == p.sec_n
    assert len(g.get("outlet", [])) == 1
    # varsayılan (yuvarlatmalı): giriş yüzleri yay dolgularıyla birleşir, yine de sınıflanır
    p = default_params()
    p.update(dict(cfd_plenum=False, cfd_chamber=False))
    m = build_model(p, with_cfd=True)
    g = classify_patches(m)
    assert g.get("inlet_primary") and g.get("inlet_secondary") and len(g.get("outlet", [])) == 1
    assert sum(len(v) for v in g.values()) == len(faces(m.fluid_internal))


def test_equal_inlets():
    from swirler.design import stage, stations
    base = default_params()
    base.update(dict(inlet_equal=False, rim=0.0))
    ext = default_params()
    vl = default_params()
    vl.inlet_equal_mode = "vaneless"
    st_e, st_v = stations(ext), stations(vl)
    R = max(base.prim_r_out, base.sec_r_out)
    assert st_e.r_fp == st_e.r_sp == st_e.r_ap == R          # plakalar ve girişler tek silindir
    assert stage(ext, "primary").r_out == R and stage(vl, "primary").r_out == base.prim_r_out
    assert stage(vl, "primary").r_inlet == R
    r0, r1, r2 = compute(base), compute(ext), compute(vl)
    for k in ("A_p", "A_s", "m_t", "Sp_e", "Ss", "S_mw"):  # çıkışta belirlenen değerler değişmez
        assert abs(r0.values[k] - r1.values[k]) < 1e-9 and abs(r0.values[k] - r2.values[k]) < 1e-9
    assert r2.values["gap_vl"] == R - base.prim_r_out
    for p in (ext, vl):
        _check_model(p, p.inlet_equal_mode)


def test_corner_fillets():
    from swirler.design import corner_fillets
    p = default_params()
    fl = corner_fillets(p)
    groups = {g: sum(1 for f in fl if f.group == g) for g in "ABCD"}
    # varsayılan: hava girişi (kanal ağızları + plaka dış kenarları) keskin
    assert groups["A"] == 0 and groups["B"] >= 3 and groups["C"] >= 1 and groups["D"] == 0
    st = stations(p)
    r_in = max(st.r_fp, st.r_sp, st.r_ap)
    assert not any(abs(f.V[1] - r_in) < 1e-6 for f in fl)  # giriş silindirinde yuvarlatma yok
    assert all(f.R > 0 and f.R <= f.R_req + 1e-12 for f in fl)
    pa = default_params()
    pa.fil_A = 0.6  # kullanıcı isterse: 4 kanal ağzı + 2 plaka dış kenarı
    fa = [f for f in corner_fillets(pa) if f.group == "A"]
    assert len(fa) == 6 and all(abs(f.V[1] - r_in) < 1e-6 for f in fa)
    assert sorted(f.key for f in fa) == [f"A{i}" for i in range(1, 7)]
    assert [f.key for f in sorted(fa, key=lambda f: f.V[0])] == [f"A{i}" for i in range(1, 7)]  # eksenel sıra
    _check_model(pa, "R_A = 0.6")
    p.fil_D = 0.2
    assert sum(1 for f in corner_fillets(p) if f.group == "D") >= 2
    p0 = default_params()
    p0.update(dict(fil_A=0.0, fil_B=0.0, fil_C=0.0, fil_D=0.0))
    assert corner_fillets(p0) == []
    m0, m1 = build_model(p0, with_cfd=False), build_model(default_params(), with_cfd=False)
    assert len(m1.fillets) == len(fl)
    # B grubunda malzeme kaldıran köşeler daha fazla: iç akış hacmi büyür
    assert m1.info["V_fluid"] != m0.info["V_fluid"]
    big = default_params()
    big.update(dict(fil_A=3.0, fil_B=3.0, fil_C=3.0, fil_D=0.3))  # sığmayanlar küçültülür
    rep = compute(big)
    assert not rep.has_errors and any("sığmadı" in msg for _, msg in rep.issues)
    _check_model(big, "büyük yarıçaplar")


def test_injector_modes():
    from swirler.design import envelope_points, injector, stations
    for mode, rf_exp, noz in (("open", 3.5, True), ("tight", 3.0, True), ("closed", 0.0, False)):
        p = default_params()
        p.inj_mode = mode
        rf, has_noz = injector(p)
        assert abs(rf - rf_exp) < 1e-12 and has_noz == noz
        pts = envelope_points(p, stations(p))
        assert (abs(pts[0][1] - rf_exp) < 1e-12) if rf_exp > 0 else pts[-1] == (stations(p).x_front, 0.0)
        m = _check_model(p, mode)
        assert (m.nozzle is not None) == noz
        g = classify_patches(m)
        assert ("wall_nozzle" in g) == noz


def test_error_detection():
    p = default_params()
    p.cup_r = 7.0  # venturi dış yarıçapından küçük
    assert compute(p).has_errors
    p = default_params()
    p.sec_t = 4.0  # kanatlar üst üste
    assert compute(p).has_errors


def test_flare_fillet():
    """Kap–flare yuvarlatması: flareli ve flaresiz; geçerli katı, Pappus hacmi, akış hacmi artışı, hata tespiti."""
    base = default_params()
    base.flare_fillet_r = 0.0
    V0 = volume(revolve(face_from_segments(fluid_profile(base))))
    for ov in (dict(flare_fillet_r=2.0), dict(flare_fillet_r=4.0, flare_angle=60.0),
               dict(flare_l=0.0, flare_fillet_r=1.0)):
        p = default_params()
        p.update(ov)
        assert not compute(p).has_errors, ov
        segs = fluid_profile(p)
        assert any(s.kind == "arc" for s in segs)
        V = volume(revolve(face_from_segments(segs)))
        pts = polyline(segs, n=4000)
        x, r = pts[:, 0], pts[:, 1]
        Vn = abs(np.pi * np.sum((r[:-1] ** 2 + r[:-1] * r[1:] + r[1:] ** 2) / 3.0 * np.diff(x)))
        assert abs(V - Vn) / V < 1e-4, (ov, V, Vn)
        if p.flare_l > 0 and p.flare_angle == 45.0:
            assert V > V0  # köşe malzemesi kaldırıldı → akış hacmi büyür
        _check_model(p, str(ov))
    p = default_params()
    p.flare_fillet_r = 12.0  # teğet uzunluğu kap uzunluğunu aşar
    assert compute(p).has_errors
    p = default_params()
    p.flare_l, p.flare_fillet_r = 0.0, p.cup_t  # flaresizde R_f ≥ kap duvarı
    assert compute(p).has_errors


def test_combustor_jets():
    """Yanma odası jet delikleri: kare (duvar ortaları), dairesel; borucuk ve annulus; yamalar ve hatalar."""
    cases = [
        dict(jet_enable=True),
        dict(jet_enable=True, jet2_on=True, jet2_angle=60.0),
        dict(jet_enable=True, jet1_n=8, jet2_on=True, jet2_n=12, jet2_d=4.0, jet_feed="annulus",
             cfd_plenum_r=62.0),
        dict(jet_enable=True, jet2_on=True, jet_feed="annulus", cfd_plenum_r=62.0),
        dict(jet_enable=True, jet2_on=True, cfd_chamber_shape="round", jet1_n=6, jet2_n=12),
        dict(jet_enable=True, jet2_on=True, jet_feed="annulus", cfd_chamber_shape="round",
             cfd_plenum_r=50.0, jet1_n=6, jet2_n=12, jet2_angle=70.0),
    ]
    for ov in cases:
        p = default_params()
        p.update(ov)
        rep = compute(p)
        assert not rep.has_errors, (ov, rep.issues)
        assert "jet1_J" in rep.values and rep.values["jet1_J"] > 0
        m = _check_model(p, str(ov))
        assert m.liner is not None
        g = classify_patches(m)
        assert sum(len(v) for v in g.values()) == len(faces(m.fluid_cfd))
        n_holes = sum(len(r.holes) for r in m.jet_rows)
        assert len(g.get("wall_jet", [])) >= n_holes, ov
        assert len(g.get("outlet", [])) == 1 and len(g.get("inlet", [])) == 1, ov
        if p.jet_feed == "stub":
            n_in = sum(len(v) for k, v in g.items() if k.startswith("inlet_jet"))
            assert n_in == n_holes, (ov, {k: len(v) for k, v in g.items()})
        else:
            assert not any(k.startswith("inlet_jet") for k in g)
            assert len(g.get("wall_liner", [])) >= 2, ov
    for ov in (dict(jet_enable=True, jet1_n=6),                       # kare: 4'ün katı değil
               dict(jet_enable=True, jet_feed="annulus"),             # gövde dar
               dict(jet_enable=True, jet1_n=16, jet1_d=12.0),         # köşeye çok yakın
               dict(jet_enable=True, jet1_x=1.0),                     # kubbeye çok yakın
               dict(jet_enable=True, jet2_on=True, jet2_x=41.0),      # sıralar çakışıyor
               dict(jet_enable=True, cfd_chamber=False)):             # oda yok
        p = default_params()
        p.update(ov)
        assert compute(p).has_errors, ov
    p = default_params()
    p.update(dict(jet_enable=True, jet1_n=12, jet1_d=5.0))  # kare: köşelerde delik olmamalı
    from swirler.design import stations
    from swirler.jets import jet_rows
    H = 0.5 * p.cfd_chamber_size
    for h in jet_rows(p, stations(p).x_fe)[0].holes:
        assert abs(abs(float(h.c @ h.n)) - H) < 1e-9            # delik merkezi duvar düzleminde
        assert H - abs(h.s) - 0.5 * h.d >= max(0.5 * h.d, 1.0)  # köşeden yeterince uzak
    p = default_params()
    assert build_model(p).liner is None  # jetler kapalıyken eski davranış


def test_patch_classification_after_tessellation():
    """Üçgenleme sınır kutusunu büyütse de yama ataması değişmemeli (plenum/dairesel oda silindirleri)."""
    from swirler.geometry import mesh_shape
    for p in (default_params(), get_preset(preset_names()[3]), get_preset(preset_names()[4])):
        m = build_model(p)
        before = {k: len(v) for k, v in classify_patches(m).items()}
        mesh_shape(m.fluid_cfd, 0.03, 12.0)
        after = {k: len(v) for k, v in classify_patches(m).items()}
        assert before == after, (before, after)
        assert after.get("wall_plenum", 0) >= 2  # silindir + arka duvar
        assert after.get("wall_chamber", 0) >= 2


def test_json_roundtrip():
    p = get_preset(preset_names()[1])
    with tempfile.TemporaryDirectory() as d:
        f = os.path.join(d, "p.json")
        save_json(f, p)
        q = load_json(f)
    assert q == p


if __name__ == "__main__":
    import time
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    t0 = time.time()
    for fn in fns:
        t = time.time()
        fn()
        print(f"OK  {fn.__name__:<40s} {time.time() - t:6.2f} s")
    print(f"{len(fns)} test geçti ({time.time() - t0:.1f} s)")
