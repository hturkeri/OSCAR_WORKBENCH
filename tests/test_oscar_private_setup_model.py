"""OSCAR Private Kurulum düzenleyicisi MODEL katmanı (İP-6) için BAĞIMSIZ testler (D-2).

Qt'siz: `workbench.engines.oscar_private_setup_model` (SetupModel, parse_*, Issue, dosya G/Ç) ve motorun `edit` /
`collect_edit` / `edit_settings_changed` sözleşmesi. Her doğrulama kuralı (hata ve uyarı) en az bir testle sınanır.
Hiçbir test depo klasörüne yazmaz; ağ olarak çatal örneğinin yalnız `boundary` dosyası kopyalanır.
"""
from __future__ import annotations

import copy
import json
import math
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_engines_common import CellType, make_cell, make_ctx, settings  # noqa: E402

from workbench.engines import oscar_private_common as opc  # noqa: E402
from workbench.engines import oscar_private_setup_model as M  # noqa: E402
from workbench.engines import setup_oscar_private as sop  # noqa: E402
from workbench.engines.base import EngineError  # noqa: E402
from workbench.engines.foamtools import read_boundary, write_minimal_polymesh  # noqa: E402
from workbench.engines.setup_oscar_private import OscarPrivateSetupEngine  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
CATAL_BOUNDARY = REPO / "ornekler" / "catal" / "catal_files" / "dp0" / "FFF" / "mesh" / "foamCase" / "constant" / "polyMesh" / "boundary"
C = CellType


# =============================================================================================== yardımcılar
def std_patches():
    return [M.Patch("inlet", "", "patch", 4), M.Patch("outlet", "", "patch", 4), M.Patch("walls", "", "wall", 8),
            M.Patch("frontBack", "", "empty", 8)]


def std_model(**inlet) -> M.SetupModel:
    """inlet/outlet/walls/frontBack; hız verilmezse tanımsız."""
    case = {"boundaries": {"inlet": dict(inlet)}} if inlet else {}
    return M.SetupModel(std_patches(), case)


def levels(m: M.SetupModel, level: str, scope=None, key=None) -> list[M.Issue]:
    return [i for i in m.validate() if i.level == level and (scope is None or i.scope == scope)
            and (key is None or i.key == key)]


def has(m, level, sub="", scope=None, key=None) -> bool:
    return any(sub in i.message for i in levels(m, level, scope, key))


def full_model() -> M.SetupModel:
    """Hatasız, tüm kümeleri gezen model (enerji açık, k-ω SST, sabit T duvar)."""
    m = std_model(velocity_magnitude=1.5, temperature=310)
    m.set("physics.energy", True)
    m.set("physics.turbulence", "k-omega-sst")
    m.set_bc("walls", "thermal", "temperature")
    m.set_bc("walls", "wall_temperature", 400.0)
    m.set_bc("outlet", "pressure", 25.0)
    return m


# =============================================================================================== 1) ayrıştırma
@pytest.mark.parametrize("text,expect", [("1,5", (1.5, True)), ("  2.25 ", (2.25, True)), ("1e-3", (0.001, True)),
                                         ("", (None, True)), ("   ", (None, True)), (None, (None, True)),
                                         (3, (3, True)), (0.0, (0.0, True)), ("abc", ("abc", False)),
                                         ("1,2,3", ("1,2,3", False)), ("--1", ("--1", False))])
def test_parse_number(text, expect):
    assert M.parse_number(text) == expect


@pytest.mark.parametrize("text,expect", [("3", (3, True)), ("1e0", (1, True)), ("4,0", (4, True)), ("", (None, True)),
                                         ("3.5", ("3.5", False)), ("x", ("x", False)), ("nan", ("nan", False)),
                                         ("inf", ("inf", False))])
def test_parse_int(text, expect):
    assert M.parse_int(text) == expect


@pytest.mark.parametrize("text,expect", [("1 2 3", ([1.0, 2.0, 3.0], True)), ("1;2;3", ([1.0, 2.0, 3.0], True)),
                                         ("[1, 2, 3]", ([1.0, 2.0, 3.0], True)), ("(1,2,3)", ([1.0, 2.0, 3.0], True)),
                                         ("1,5;2,5;3", ([1.5, 2.5, 3.0], True)), ("", (None, True)),
                                         ("1 2", ("1 2", False)), ("1 2 3 4", ("1 2 3 4", False)),
                                         ("a b c", ("a b c", False)), ([1, 2, 3], ([1, 2, 3], True))])
def test_parse_vec3(text, expect):
    assert M.parse_vec3(text) == expect


def test_format_value():
    assert M.format_value(None) == "" and M.format_value(True) == "evet" and M.format_value(False) == "hayır"
    assert M.format_value([1.0, 2, 3.5]) == "1 2 3.5" and M.format_value(0.1 + 0.2) == "0.3"
    assert M.format_value(1.7894e-5) == "1.7894e-05"


# =============================================================================================== 2) yama / tip tahmini
def test_load_patches_accepts_all_shapes():
    ps = M.load_patches({"patches": [{"name": "a", "type": "inlet", "foam_type": "patch", "nFaces": 3},
                                     {"name": "b", "hint": "outlet", "n_faces": "5"}, "c", M.Patch("d"), {"x": 1}, {"name": ""}]})
    assert [p.name for p in ps] == ["a", "b", "c", "d"]
    assert (ps[0].hint, ps[0].n_faces) == ("inlet", 3) and (ps[1].hint, ps[1].n_faces) == ("outlet", 5)
    assert ps[2].foam_type == "patch" and M.load_patches(None) == [] and M.load_patches([]) == []


@pytest.mark.parametrize("name,foam,hint,expect", [
    ("inlet", "patch", "", "velocity-inlet"), ("outlet", "patch", "", "pressure-outlet"), ("duvar", "patch", "", "wall"),
    ("walls", "wall", "", "wall"), ("x", "wall", "", "wall"), ("x", "empty", "inlet", "empty"),
    ("x", "symmetryPlane", "", "symmetry"), ("sym1", "patch", "", "symmetry"), ("xyz", "patch", "", None),
    ("x", "patch", "outlet", "pressure-outlet"), ("giris", "patch", "", "velocity-inlet"), ("cikis", "patch", "", "pressure-outlet"),
    ("a", "cyclic", "", None), ("inlet", "cyclicAMI", "", None), ("w", "wedge", "", None), ("inlet", "processor", "", None)])
def test_guess_patch_type(name, foam, hint, expect):
    assert M.guess_patch_type(M.Patch(name, hint, foam)) == expect


def test_catal_boundary_patches_are_typed():
    if not CATAL_BOUNDARY.is_file():
        pytest.skip("çatal örneği yok")
    foam = CATAL_BOUNDARY.parents[2]
    rb = read_boundary(foam)
    assert [p["name"] for p in rb] == ["inlet", "outlet_ana", "outlet_kat2", "duvar", "walls"]
    m = M.SetupModel([M.Patch(p["name"], "", p["foam_type"], p["nFaces"]) for p in rb])
    assert m.bc_type("inlet") == "velocity-inlet"
    assert m.bc_type("outlet_ana") == "pressure-outlet" and m.bc_type("outlet_kat2") == "pressure-outlet"
    assert m.bc_type("duvar") == "wall" and m.bc_type("walls") == "wall"
    assert m.patch("duvar").n_faces == 15697
    # hız girilmediği için tek hata: giriş hızı (başka hata/uyarı yok)
    errs = m.errors()
    assert [(e.scope, e.key) for e in errs] == [("inlet", "velocity_magnitude")], [e.text for e in errs]
    m.set_bc_text("inlet", "velocity_magnitude", "12,5")
    assert m.errors() == [] and not [i for i in m.validate() if i.level == "warning"]
    assert m.summary("inlet") == "V = 12.5 m/s" and m.summary("outlet_ana") == "p = 0 Pa" and m.summary("duvar") == "Duvar"


def test_catal_roundtrips_through_ui_loader_equivalent(tmp_path):
    """--foam-case yolu: yamalar boundary dosyasından, vaka dosyasından model; kayıpsız."""
    if not CATAL_BOUNDARY.is_file():
        pytest.skip("çatal örneği yok")
    pm = tmp_path / "constant" / "polyMesh"
    pm.mkdir(parents=True)
    (pm / "boundary").write_text(CATAL_BOUNDARY.read_text(encoding="utf-8", errors="replace"), encoding="utf-8")
    ps = [M.Patch(p["name"], "", p["foam_type"], p["nFaces"]) for p in read_boundary(tmp_path)]
    m = M.SetupModel(ps, {"boundaries": {"inlet": {"velocity_magnitude": 3}}})
    m2 = M.SetupModel(ps, m.to_case())
    assert m2.to_case() == m.to_case() and m2.errors() == []


# =============================================================================================== 3) alanlar / metin girişi
def test_defaults_and_get_set_reset():
    m = std_model()
    assert m.get("fluid.rho") == 1.225 and m.get("physics.flow") is True and m.get("control.iterations") == 500
    m.set("fluid.rho", 2.0)
    assert m.get("fluid.rho") == 2.0 and m.to_case()["fluid"]["rho"] == 2.0
    m.set("fluid.rho", None)                               # boş = varsayılan
    assert m.get("fluid.rho") == 1.225
    assert m.get("initial.k") is None and m.get("nope.x") is None


@pytest.mark.parametrize("path,text,expect", [("fluid.rho", "1,2", 1.2), ("control.iterations", "120", 120),
                                              ("initial.velocity", "1 0 0", [1.0, 0.0, 0.0]),
                                              ("numerics.relax.U", " 0.5 ", 0.5), ("initial.k", "", None)])
def test_set_text_parses_by_field_kind(path, text, expect):
    m = std_model()
    m.set_text(path, text)
    assert m.get(path) == expect


def test_set_text_garbage_is_kept_raw_and_reported():
    m = std_model(velocity_magnitude=1.0)
    m.set_text("fluid.mu", "abc")
    assert m.get("fluid.mu") == "abc"
    assert has(m, "error", "sayı değil", scope="global", key="fluid.mu")
    m.set_text("control.iterations", "2,5")                # tamsayı alanı: ondalık
    assert has(m, "error", "tamsayı", key="control.iterations") or has(m, "error", "sayı değil", key="control.iterations")


def test_fluid_presets_roundtrip():
    m = std_model()
    assert m.fluid_preset() == "air15"                     # çözücü varsayılanı
    m.apply_fluid_preset("air20")
    assert m.fluid_preset() == "air20" and m.get("fluid.rho") == 1.204 and m.get("fluid.k") == 0.0257
    m.set("fluid.rho", 1.0)
    assert m.fluid_preset() is None
    with pytest.raises(KeyError):
        m.apply_fluid_preset("yok")


# =============================================================================================== 4) sınır tipi / hız kipi / özet
def test_set_bc_type_stashes_and_restores_values():
    m = std_model(velocity_magnitude=2.0, temperature=350)
    m.set_bc_type("inlet", "wall")
    assert m.bc("inlet") == {"type": "wall"}               # anlamsız anahtarlar yedeğe alındı
    m.set_bc_type("inlet", "velocity-inlet")
    assert m.bc("inlet")["velocity_magnitude"] == 2.0 and m.bc("inlet")["temperature"] == 350


def test_set_bc_type_empty_patch_is_locked_and_none_clears():
    m = std_model()
    m.set_bc_type("frontBack", "wall")
    assert m.bc_type("frontBack") == "empty"
    m.set_bc_type("walls", None)
    assert m.bc_type("walls") is None and "walls" not in m.to_case()["boundaries"]


def test_set_bc_type_same_type_is_noop():
    m = std_model(velocity_magnitude=1.0)
    before = m.to_case()
    m.set_bc_type("inlet", "velocity-inlet")
    assert m.to_case() == before and not m.dirty


def test_set_bc_text_by_kind():
    m = std_model()
    m.set_bc_text("inlet", "velocity_magnitude", "0,75")
    m.set_bc_text("walls", "wall_velocity", "1 0 0")
    assert m.bc("inlet")["velocity_magnitude"] == 0.75 and m.bc("walls")["wall_velocity"] == [1.0, 0.0, 0.0]
    m.set_bc_text("inlet", "velocity_magnitude", "")       # boş = kaldır
    assert "velocity_magnitude" not in m.bc("inlet")


def test_velocity_mode_switch_keeps_both_values():
    m = std_model(velocity_magnitude=2.0)
    assert m.vel_mode("inlet") == "magnitude"
    m.set_velocity_mode("inlet", "vector")
    assert m.vel_mode("inlet") == "vector" and "velocity_magnitude" not in m.bc("inlet")
    assert has(m, "error", "tanımlı değil", scope="inlet", key="velocity")       # vektör kipi, değer yok
    m.set_bc_text("inlet", "velocity", "1 0.5 0")
    assert m.errors() == [] and m.summary("inlet") == "V = 1 0.5 0 m/s"
    m.set_velocity_mode("inlet", "magnitude")              # büyüklük geri döner, vektör yedeğe
    assert m.bc("inlet")["velocity_magnitude"] == 2.0 and "velocity" not in m.bc("inlet")
    m.set_velocity_mode("inlet", "vector")
    assert m.bc("inlet")["velocity"] == [1.0, 0.5, 0.0]


def test_velocity_vector_only_file_is_vector_mode():
    m = M.SetupModel(std_patches(), {"boundaries": {"inlet": {"velocity": [1, 0, 0]}}})
    assert m.vel_mode("inlet") == "vector" and m.errors() == []
    m2 = M.SetupModel(std_patches(), {"boundaries": {"inlet": {"velocity": [1, 0, 0], "velocity_magnitude": 2.0}}})
    assert m2.vel_mode("inlet") == "magnitude" and [i.level for i in m2.validate() if i.scope == "inlet"] == ["info"]


@pytest.mark.parametrize("setup,expect", [
    (lambda m: m.set_bc("inlet", "velocity_magnitude", 2.5), "V = 2.5 m/s"),
    (lambda m: None, "V = ? m/s"),
    (lambda m: m.set_bc_type("inlet", "mass-flow-inlet"), "ṁ = ? kg/s"),
    (lambda m: (m.set_bc_type("inlet", "mass-flow-inlet"), m.set_bc("inlet", "mass_flow", 0.0)), "ṁ = 0 kg/s"),
    (lambda m: m.set_bc_type("inlet", None), "— tanımsız —"),
    (lambda m: m.set_bc_type("inlet", "symmetry"), "Simetri"),
    (lambda m: m.set_bc_type("inlet", "pressure-outlet"), "p = 0 Pa"),
])
def test_summary_text(setup, expect):
    m = std_model()
    setup(m)
    assert m.summary("inlet") == expect


def test_summary_wall_thermal_only_when_energy_on():
    m = std_model(velocity_magnitude=1.0)
    m.set_bc("walls", "thermal", "heat-flux")
    assert m.summary("walls") == "Duvar"
    m.set("physics.energy", True)
    assert m.summary("walls") == "Duvar, Isı akısı" and m.summary("frontBack") == "Boş (2B)"


# =============================================================================================== 5) doğrulama: HATALAR
def test_ok_baseline_has_no_issues():
    m = std_model(velocity_magnitude=1.0)
    assert m.validate() == [] and m.errors() == [] and m.issues_by_patch() == {}


def test_error_flow_and_energy_both_off():
    m = std_model(velocity_magnitude=1.0)
    m.set("physics.flow", False)
    assert has(m, "error", "birlikte kapalı", scope="global", key="physics.flow")
    m.set("physics.energy", True)                          # biri açık -> hata yok
    assert not has(m, "error", "birlikte kapalı")


def test_error_unresolved_patch_type():
    m = M.SetupModel([M.Patch("xyz", "", "patch", 3), M.Patch("inlet", "", "patch", 2), M.Patch("outlet", "", "patch", 2)],
                     {"boundaries": {"inlet": {"velocity_magnitude": 1}}})
    assert m.bc_type("xyz") is None
    assert has(m, "error", "belirlenemedi", scope="xyz", key="type")
    assert m.issues_by_patch()["xyz"] == "error"
    assert "xyz" not in m.to_case()["boundaries"]
    m.set_bc_type("xyz", "wall")
    assert not has(m, "error", "belirlenemedi")


@pytest.mark.parametrize("ft", ["cyclic", "cyclicAMI", "wedge", "processor"])
def test_error_unsupported_foam_type(ft):
    m = M.SetupModel([M.Patch("a", "", ft, 2), M.Patch("inlet", "", "patch", 2), M.Patch("out", "", "patch", 2)],
                     {"boundaries": {"inlet": {"velocity_magnitude": 1}}})
    assert has(m, "error", "desteklenmiyor", scope="a", key="type") and ft in levels(m, "error", "a")[0].message


def test_error_unknown_bc_type():
    m = M.SetupModel(std_patches(), {"boundaries": {"walls": {"type": "porous-jump"}}})
    assert has(m, "error", "bilinmeyen sınır tipi", scope="walls")


@pytest.mark.parametrize("val,frag", [(None, "tanımlı değil"), ("", "tanımlı değil"), (float("nan"), "NaN"),
                                      (float("inf"), "NaN/sonsuz"), (-float("inf"), "NaN/sonsuz"), (-0.5, "negatif olamaz"),
                                      ("abc", "sayı değil")])
def test_error_inlet_velocity_bad_values_have_distinct_messages(val, frag):
    m = M.SetupModel(std_patches(), {"boundaries": {"inlet": {"type": "velocity-inlet"}}})
    if val is not None:
        m.set_bc("inlet", "velocity_magnitude", val)
    errs = levels(m, "error", "inlet", "velocity_magnitude")
    assert len(errs) == 1 and frag in errs[0].message, [e.text for e in m.validate()]
    assert "giriş '" not in errs[0].message and "(velocity_magnitude)" not in errs[0].message      # _strip önek/sonek


def test_inlet_velocity_zero_is_valid():
    m = std_model(velocity_magnitude=0)
    assert m.errors() == [] and m.bc("inlet")["velocity_magnitude"] == 0
    assert m.summary("inlet") == "V = 0 m/s"
    assert has(m, "info", "hız sıfır", scope="global")
    assert not has(m, "error", "tanımlı değil")
    m.set_text("control.iterations", "10")
    m.set_bc_text("inlet", "velocity_magnitude", "0")      # metinle girilen sıfır da geçerli
    assert m.bc("inlet")["velocity_magnitude"] == 0.0 and m.errors() == []


def test_error_mass_flow_inlet_values():
    m = std_model()
    m.set_bc_type("inlet", "mass-flow-inlet")
    assert has(m, "error", "tanımlı değil", scope="inlet", key="mass_flow")
    m.set_bc("inlet", "mass_flow", -1.0)
    assert has(m, "error", "negatif olamaz", scope="inlet", key="mass_flow")
    m.set_bc("inlet", "mass_flow", float("nan"))
    assert has(m, "error", "NaN", scope="inlet", key="mass_flow")
    m.set_bc("inlet", "mass_flow", 0.0)                    # sıfır debi geçerli
    assert m.errors() == []
    m.set_bc("inlet", "mass_flow", 0.02)
    assert m.errors() == [] and m.summary("inlet") == "ṁ = 0.02 kg/s"


def test_no_velocity_requirement_when_flow_is_off():
    m = M.SetupModel([M.Patch("wall1", "", "wall", 4), M.Patch("inlet", "", "patch", 4)],
                     {"physics": {"flow": False, "energy": True}, "boundaries": {"wall1": {"thermal": "temperature",
                                                                                        "wall_temperature": 300}}})
    assert not has(m, "error", "hız")
    assert not has(m, "error", "çıkış")                    # akış kapalı: giriş/çıkış kuralı yok


def test_error_inlet_without_outlet():
    m = M.SetupModel([M.Patch("inlet", "", "patch", 2), M.Patch("walls", "", "wall", 2)],
                     {"boundaries": {"inlet": {"velocity_magnitude": 1}}})
    assert has(m, "error", "hiç çıkış", scope="global", key="boundaries")


def test_error_wall_fixed_temperature_missing():
    m = std_model(velocity_magnitude=1.0)
    m.set("physics.energy", True)
    m.set_bc("walls", "thermal", "temperature")
    assert has(m, "error", "duvar sıcaklığı tanımlı değil", scope="walls", key="wall_temperature")
    m.set_bc("walls", "thermal", "fixed-temperature")      # takma ad aynı kural
    assert has(m, "error", "duvar sıcaklığı tanımlı değil", scope="walls")
    m.set_bc("walls", "wall_temperature", 350.0)
    assert not has(m, "error", "duvar sıcaklığı")


def test_error_wall_heat_flux_missing():
    m = std_model(velocity_magnitude=1.0)
    m.set("physics.energy", True)
    m.set_bc("walls", "thermal", "heat-flux")
    assert has(m, "error", "ısı akısı tanımlı değil", scope="walls", key="heat_flux")
    m.set_bc("walls", "heat_flux", 0.0)                    # sıfır akı geçerli (adyabatik eşdeğeri)
    assert not has(m, "error", "ısı akısı")
    m.set_bc("walls", "heat_flux", float("nan"))
    assert has(m, "error", "NaN", scope="walls", key="heat_flux")


def test_error_unknown_thermal_and_convection_values():
    m = std_model(velocity_magnitude=1.0)
    m.set("physics.energy", True)
    m.set_bc("walls", "thermal", "radiation")
    assert has(m, "error", "bilinmeyen ısıl koşul", scope="walls")
    m.set_bc("walls", "thermal", "convection")
    m.set_bc("walls", "htc", 0.0)
    assert has(m, "error", "sıfırdan büyük", scope="walls", key="htc")
    m.set_bc("walls", "htc", 15.0)
    m.set_bc("walls", "free_stream_temperature", -3.0)
    assert has(m, "error", "sıfırdan büyük", scope="walls", key="free_stream_temperature")


@pytest.mark.parametrize("key,val", [("fluid.rho", 0.0), ("fluid.rho", -1.0), ("fluid.mu", 0.0), ("fluid.cp", -5.0),
                                     ("fluid.k", 0.0)])
def test_error_fluid_properties_must_be_positive(key, val):
    m = std_model(velocity_magnitude=1.0)
    m.set(key, val)
    errs = levels(m, "error", "global", key)
    assert len(errs) == 1 and "sıfırdan büyük" in errs[0].message


@pytest.mark.parametrize("key", ["numerics.relax.U", "numerics.relax.p", "numerics.relax.T", "numerics.relax.turbulence"])
@pytest.mark.parametrize("val,bad", [(0.0, True), (-0.1, True), (1.0, False), (0.5, False), (1.0001, True), (1.5, True)])
def test_error_relaxation_must_be_in_0_1(key, val, bad):
    m = std_model(velocity_magnitude=1.0)
    m.set(key, val)
    assert bool(levels(m, "error", "global", key)) is bad


@pytest.mark.parametrize("key", ["control.tolerance.U", "control.tolerance.p", "control.tolerance.T",
                                 "control.tolerance.continuity", "control.tolerance.turbulence"])
@pytest.mark.parametrize("val,bad", [(0.0, True), (-1e-5, True), (1e-9, False)])
def test_error_tolerance_must_be_positive(key, val, bad):
    m = std_model(velocity_magnitude=1.0)
    m.set(key, val)
    assert bool(levels(m, "error", "global", key)) is bad


@pytest.mark.parametrize("val,bad", [(0, True), (-3, True), (1, False), (500, False), (2.5, True), ("x", True)])
def test_error_iterations(val, bad):
    m = std_model(velocity_magnitude=1.0)
    m.set("control.iterations", val)
    assert bool(levels(m, "error", "global", "control.iterations")) is bad


def test_error_log_interval_and_nonorth_integers():
    m = std_model(velocity_magnitude=1.0)
    m.set("control.log_interval", 0)
    m.set("numerics.non_orth_correctors", 1.5)
    assert has(m, "error", key="control.log_interval") and has(m, "error", "tamsayı", key="numerics.non_orth_correctors")
    m.set("numerics.non_orth_correctors", -1)
    assert has(m, "error", "negatif", key="numerics.non_orth_correctors")


def test_error_temperatures_must_be_positive():
    m = std_model(velocity_magnitude=1.0, temperature=-5.0)
    assert has(m, "error", "sıfırdan büyük", scope="inlet", key="temperature")
    m.set_bc("inlet", "temperature", 0.0)                  # mutlak sıfır da geçersiz
    assert has(m, "error", "sıfırdan büyük", scope="inlet", key="temperature")
    m.set_bc("inlet", "temperature", 300.0)
    m.set("initial.temperature", 0.0)
    assert has(m, "error", "sıfırdan büyük", scope="global", key="initial.temperature")
    m.set("initial.temperature", 300.0)
    m.set("physics.energy", True)
    m.set_bc("walls", "thermal", "temperature")
    m.set_bc("walls", "wall_temperature", 0.0)
    assert has(m, "error", "sıfırdan büyük", scope="walls", key="wall_temperature")
    m.set_bc("outlet", "temperature", -1.0)
    assert has(m, "error", "sıfırdan büyük", scope="outlet", key="temperature")


def test_error_turbulence_intensity_above_one_and_nonpositive():
    m = std_model(velocity_magnitude=1.0)
    m.set("physics.turbulence", "k-omega-sst")
    m.set("turbulence.intensity", 1.5)
    assert has(m, "error", "arasında olmalı", scope="global", key="turbulence.intensity")
    m.set("turbulence.intensity", 0.0)
    assert has(m, "error", "sıfırdan büyük", key="turbulence.intensity")
    m.set("turbulence.intensity", 0.05)
    m.set_bc("inlet", "turbulent_intensity", 2.0)
    assert has(m, "error", "arasında olmalı", scope="inlet", key="turbulent_intensity")
    m.set_bc("inlet", "length_scale", 0.0)
    m.set_bc("inlet", "hydraulic_diameter", -1.0)
    assert has(m, "error", scope="inlet", key="length_scale") and has(m, "error", scope="inlet", key="hydraulic_diameter")


def test_turbulence_checks_skipped_when_laminar():
    m = std_model(velocity_magnitude=1.0)
    m.set("turbulence.intensity", 1.5)                     # laminer: anlamsız, hata değil
    assert m.errors() == []


def test_error_unknown_turbulence_model_and_alias():
    m = std_model(velocity_magnitude=1.0)
    m.set("physics.turbulence", "xyz")
    assert has(m, "error", "tanınmadı", key="physics.turbulence")
    for alias in ("kOmegaSST", "sst", "k-omega"):          # sözleşmedeki takma adlar kabul
        m.set("physics.turbulence", alias)
        assert not has(m, "error", "tanınmadı")


def test_error_initial_velocity_and_wall_velocity_shape():
    m = std_model(velocity_magnitude=1.0)
    m.set("initial.velocity", [1, 2])
    assert has(m, "error", "3 sayı", key="initial.velocity")
    m.set("initial.velocity", [0, 0, 0])
    m.set_bc("walls", "wall_velocity", [1, float("nan"), 0])
    assert has(m, "error", "duvar hızı 3 sayı", scope="walls", key="wall_velocity")


def test_error_convection_scheme_and_pressure_solver():
    m = std_model(velocity_magnitude=1.0)
    m.set("numerics.convection", "central")
    m.set("numerics.pressure_solver", " ")
    assert has(m, "error", key="numerics.convection") and has(m, "error", key="numerics.pressure_solver")


def test_error_mesh_scale_positive():
    m = std_model(velocity_magnitude=1.0)
    m.set("mesh.scale", 0.0)
    assert has(m, "error", key="mesh.scale")
    m.set("mesh.scale", 0.001)
    assert m.errors() == []


# =============================================================================================== 6) doğrulama: UYARILAR
def test_warning_no_inlet_and_no_outlet():
    m = M.SetupModel([M.Patch("walls", "", "wall", 4)])
    assert has(m, "warning", "Hiç giriş ve hiç basınç sınırı yok", scope="global") and m.errors() == []


def test_warning_outlet_without_inlet():
    m = M.SetupModel([M.Patch("out", "", "patch", 2), M.Patch("walls", "", "wall", 4)])
    assert has(m, "warning", "Çıkış var ama hiç giriş yok", scope="global") and m.errors() == []


def test_warning_thermal_condition_while_energy_off():
    m = std_model(velocity_magnitude=1.0)
    m.set_bc("walls", "thermal", "temperature")
    m.set_bc("walls", "wall_temperature", 400.0)
    assert has(m, "warning", "enerji denklemi kapalı", scope="walls", key="thermal")
    m.set("physics.energy", True)
    assert not has(m, "warning", "enerji denklemi kapalı", scope="walls")
    m.set("physics.energy", False)
    m.set_bc("walls", "thermal", "adiabatic")
    assert not has(m, "warning", "enerji denklemi kapalı", scope="walls")


def test_warning_heat_source_while_energy_off():
    m = std_model(velocity_magnitude=1.0)
    m.set("physics.heat_source", 1000.0)
    assert has(m, "warning", "enerji denklemi kapalı", scope="global", key="physics.heat_source")


def test_warning_conflicting_symmetry_and_empty_types():
    m = M.SetupModel([M.Patch("sym", "", "symmetryPlane", 2), M.Patch("inlet", "", "patch", 2), M.Patch("out", "", "patch", 2),
                      M.Patch("fb", "", "empty", 2)],
                     {"boundaries": {"sym": {"type": "wall"}, "inlet": {"velocity_magnitude": 1}}})
    assert m.bc_type("sym") == "wall"                      # açık tip kazanır ama uyarılır
    assert has(m, "warning", "simetri ile çelişiyor", scope="sym", key="type")
    m.set_bc("fb", "type", "wall")                         # kullanıcı 'empty' ağda başka tip yazarsa
    assert has(m, "warning", "'empty' yama", scope="fb", key="type")
    assert m.issues_by_patch()["sym"] == "warning" and m.issues_by_patch()["fb"] == "warning"


def test_warning_energy_on_without_fixed_temperature_anchor():
    m = M.SetupModel([M.Patch("out", "", "patch", 2), M.Patch("walls", "", "wall", 4)], {"physics": {"energy": True}})
    assert has(m, "warning", "sıcaklığı sabitleyen sınır yok", scope="global", key="physics.energy")
    m.set_bc("walls", "thermal", "convection")             # taşınımlı duvar sabitleyici sayılır
    assert not has(m, "warning", "sıcaklığı sabitleyen")
    m.set_bc("walls", "thermal", "temperature")
    m.set_bc("walls", "wall_temperature", 300.0)
    assert not has(m, "warning", "sıcaklığı sabitleyen")
    m2 = std_model(velocity_magnitude=1.0)                 # giriş de sabitleyicidir
    m2.set("physics.energy", True)
    assert not has(m2, "warning", "sıcaklığı sabitleyen")


@pytest.mark.parametrize("val,warn", [(0.3, False), (0.31, True), (0.5, True), (1.0, True), (0.05, False)])
def test_warning_turbulence_intensity_above_0_3(val, warn):
    m = std_model(velocity_magnitude=1.0)
    m.set("physics.turbulence", "k-omega-sst")
    m.set("turbulence.intensity", val)
    assert bool(levels(m, "warning", "global", "turbulence.intensity")) is warn and m.errors() == []
    m.set("turbulence.intensity", 0.05)
    m.set_bc("inlet", "turbulent_intensity", val)
    assert bool(levels(m, "warning", "inlet", "turbulent_intensity")) is warn and m.errors() == []


def test_warning_turbulence_with_flow_off():
    m = std_model(velocity_magnitude=1.0)
    m.set("physics.flow", False)
    m.set("physics.energy", True)
    m.set("physics.turbulence", "k-omega-sst")
    assert has(m, "warning", "Akış kapalıyken", key="physics.turbulence")


def test_info_orphans_and_issue_text_and_ordering():
    m = M.SetupModel(std_patches(), {"boundaries": {"inlet": {"velocity_magnitude": 1}, "ghost": {"type": "wall"},
                                                    "default": {"type": "wall"}}})
    inf = levels(m, "info", "global", "boundaries")
    assert len(inf) == 1 and "'ghost'" in inf[0].message                 # 'default' bildirilmez
    assert inf[0].text == inf[0].message
    e = M.Issue("error", "walls", "type", "x")
    assert e.text == "[walls] x"
    m.set("fluid.rho", 0)
    assert m.issues_by_patch() == {} and {i.scope for i in m.errors()} == {"global"}


# =============================================================================================== 7) kayıpsızlık / kirli / artıklar
def _roundtrip(m: M.SetupModel) -> None:
    c = m.to_case()
    again = M.SetupModel(m.patches, c)
    assert again.to_case() == c
    assert M.SetupModel(m.patches, json.loads(json.dumps(c))).to_case() == c        # JSON dosyası üzerinden
    assert not again.dirty


def test_lossless_default_empty_and_full_models():
    _roundtrip(std_model())
    _roundtrip(std_model(velocity_magnitude=0))
    _roundtrip(full_model())
    m = full_model()
    m.apply_fluid_preset("air20")
    m.set_bc_type("outlet", "wall")
    m.set_bc_type("outlet", "pressure-outlet")
    m.set_velocity_mode("inlet", "vector")
    m.set_bc_text("inlet", "velocity", "1 2 3")
    m.set_text("initial.velocity", "0,5 0 0")
    _roundtrip(m)


def test_lossless_with_orphans_unknown_keys_and_aliases():
    case = {"physics": {"energy": True, "turbulence": "k-omega-sst"}, "custom_section": {"a": [1, 2], "b": {"c": 3}},
            "mesh": {"type": "polyMesh", "path": "x", "scale": 0.001}, "output": {"vtu": False},
            "boundaries": {"inlet": {"vel_mag": 3.0, "turb_intensity": 5.0, "t_inf": 280.0, "extra_key": "keep"},
                           "outlet": {"gauge_pressure": 12.0}, "ghost": {"type": "wall", "q": 1}, "default": {"type": "wall"}}}
    m = M.SetupModel(std_patches(), case)
    c = m.to_case()
    assert c["boundaries"]["inlet"]["velocity_magnitude"] == 3.0 and "vel_mag" not in c["boundaries"]["inlet"]
    assert c["boundaries"]["inlet"]["turbulent_intensity"] == pytest.approx(0.05) and "turb_intensity" not in c["boundaries"]["inlet"]
    assert c["boundaries"]["inlet"]["free_stream_temperature"] == 280.0
    assert c["boundaries"]["inlet"]["extra_key"] == "keep"                         # bilinmeyen sınır anahtarı korunur
    assert c["boundaries"]["outlet"]["pressure"] == 12.0
    assert c["boundaries"]["ghost"] == {"type": "wall", "q": 1} and c["boundaries"]["default"] == {"type": "wall"}
    assert c["custom_section"] == {"a": [1, 2], "b": {"c": 3}}                     # bilinmeyen üst düzey bölüm korunur
    assert c["mesh"] == {"scale": 0.001} and c["output"] == {"vtu": False}
    assert set(m.orphans) == {"ghost", "default"}
    _roundtrip(m)


def test_to_case_does_not_alias_internal_state():
    m = std_model(velocity_magnitude=1.0)
    c = m.to_case()
    c["boundaries"]["inlet"]["velocity_magnitude"] = 99
    c["fluid"]["rho"] = 0
    assert m.bc("inlet")["velocity_magnitude"] == 1.0 and m.get("fluid.rho") == 1.225
    case_in = {"boundaries": {"inlet": {"velocity_magnitude": 1.0}}}
    m2 = M.SetupModel(std_patches(), case_in)
    m2.set_bc("inlet", "velocity_magnitude", 5.0)
    assert case_in["boundaries"]["inlet"]["velocity_magnitude"] == 1.0              # girdi sözlüğü değişmez


def test_wrapper_case_is_unwrapped():
    inner = std_model(velocity_magnitude=2.0).to_case()
    m = M.SetupModel(std_patches(), {"format": M.SAVE_FORMAT, "case": inner})
    assert m.to_case() == inner and m.bc("inlet")["velocity_magnitude"] == 2.0


def test_dirty_and_mark_saved():
    m = std_model(velocity_magnitude=1.0)
    assert not m.dirty
    m.set("fluid.rho", 2.0)
    assert m.dirty
    m.set("fluid.rho", 1.225)                              # eski değere dönüş = temiz
    assert not m.dirty
    m.set_bc("inlet", "velocity_magnitude", 3.0)
    assert m.dirty
    m.mark_saved()
    assert not m.dirty
    m.set_bc_type("walls", "symmetry")
    assert m.dirty


def test_orphans_survive_edits_and_are_not_patch_types():
    m = M.SetupModel(std_patches(), {"boundaries": {"ghost": {"type": "wall"}}})
    m.set_bc_type("walls", "symmetry")
    m.set("fluid.rho", 3.0)
    assert m.to_case()["boundaries"]["ghost"] == {"type": "wall"}
    assert m.bc_type("ghost") is None and "ghost" not in [p.name for p in m.patches]


def test_kayipsizlik_ayni_ag_adi_orphan_olmaz():
    """Ağda olan yama orphan sayılmaz; ağdan çıkan yama orphan olur ve yeniden eklenince geri bağlanır."""
    full = M.SetupModel(std_patches(), {"boundaries": {"walls": {"type": "wall", "thermal": "adiabatic"}}})
    assert "walls" not in full.orphans
    less = M.SetupModel([p for p in std_patches() if p.name != "walls"], full.to_case())
    assert "walls" in less.orphans
    again = M.SetupModel(std_patches(), less.to_case())
    assert again.bc("walls") == {"type": "wall", "thermal": "adiabatic"} and "walls" not in again.orphans


# =============================================================================================== 8) dosya G/Ç
def test_case_from_file_variants(tmp_path):
    plain = {"physics": {"flow": True}, "boundaries": {}}
    p = tmp_path / "a.json"
    p.write_text(json.dumps(plain), encoding="utf-8")
    assert M.case_from_file(p) == plain
    p.write_text(json.dumps({"format": M.SAVE_FORMAT, "case": plain, "saved": "x"}), encoding="utf-8")
    assert M.case_from_file(p) == plain
    p.write_bytes(b"\xef\xbb\xbf" + json.dumps(plain).encode())                    # BOM'lu
    assert M.case_from_file(p) == plain
    p.write_text("{bozuk", encoding="utf-8")
    assert M.case_from_file(p) == {} and M.case_from_file(tmp_path / "yok.json") == {} and M.case_from_file(None) == {}
    p.write_text("[1,2]", encoding="utf-8")
    assert M.case_from_file(p) == {}


def test_write_save_file_is_atomic_and_wellformed(tmp_path):
    m = full_model()
    target = tmp_path / "deep" / "dir" / "edit_save.json"
    M.write_save_file(target, m.to_case())
    d = json.loads(target.read_text(encoding="utf-8"))
    assert d["format"] == M.SAVE_FORMAT == "oscar-private-setup/1" and d["case"] == m.to_case() and d["saved"]
    assert sorted(x.name for x in target.parent.iterdir()) == ["edit_save.json"]    # .tmp artığı yok
    M.write_save_file(target, {"physics": {"flow": False}})                          # üzerine yazma
    assert json.loads(target.read_text())["case"] == {"physics": {"flow": False}}
    assert M.case_from_file(target) == {"physics": {"flow": False}}


# =============================================================================================== 9) motor: edit / collect_edit
def mesh_cell_for(tmp: Path, patches=None, hints=None):
    patches = patches or [("inlet", "patch", 4), ("outlet", "patch", 4), ("walls", "wall", 8), ("frontBack", "empty", 8)]
    foam = tmp / "mesh"
    write_minimal_polymesh(foam, patches, 4)
    ps = [{"name": n, "type": (hints or {}).get(n, "")} for n, _t, _f in patches]
    return make_cell("A2", C.MESH, "polymesher", outputs={"foam_case": str(foam), "patches": ps, "cells": 4})


def setup_ctx(tmp: Path, mesh, case=None, params=None, log=None, wd="stp"):
    cell = make_cell("A3", C.SETUP, "oscar_private_setup", settings={"case": case} if case is not None else {})
    return make_ctx(cell, tmp / wd, inputs=[mesh], params=params, tool_settings=settings(extra={}), log=log)


def test_edit_launches_editor_with_patches_and_case_files(tmp_path, monkeypatch):
    mesh = mesh_cell_for(tmp_path, hints={"inlet": "inlet", "outlet": "outlet"})
    case = {"fluid": {"rho": 2.0}, "boundaries": {"inlet": {"velocity_magnitude": 0.5}, "ghost": {"type": "wall"}}}
    seen = {}

    def fake_launch(cmd, env=None, cwd=None, log_path=None):
        seen.update(cmd=list(cmd), env=env, cwd=cwd, log_path=log_path)
        return "PROC"
    monkeypatch.setattr(sop, "launch_gui", fake_launch)
    ctx = setup_ctx(tmp_path, mesh, case, params={"boundaries.inlet.velocity": 9.0})
    eng = OscarPrivateSetupEngine()
    stale = eng.save_path(ctx)
    stale.parent.mkdir(parents=True, exist_ok=True)
    stale.write_text("{\"case\": {}}")                                              # eski kayıt silinmeli
    assert eng.edit(ctx) == "PROC"
    assert not stale.exists()
    cmd = seen["cmd"]
    assert cmd[cmd.index("-m") + 1] == "workbench.ui.oscar_private_setup"
    pf, cf, st = (cmd[cmd.index(a) + 1] for a in ("--patches", "--case", "--save-to"))
    assert Path(st) == eng.save_path(ctx) == ctx.workdir / sop.EDIT_SAVE
    pl = json.loads(Path(pf).read_text(encoding="utf-8"))
    assert [(p["name"], p["type"], p["foam_type"], p["nFaces"]) for p in pl] == [
        ("inlet", "inlet", "patch", 4), ("outlet", "outlet", "patch", 4), ("walls", "", "wall", 8), ("frontBack", "", "empty", 8)]
    cdict = json.loads(Path(cf).read_text(encoding="utf-8"))
    assert cdict["fluid"]["rho"] == 2.0 and cdict["boundaries"]["inlet"]["velocity_magnitude"] == 0.5
    assert cdict["boundaries"]["inlet"]["type"] == "velocity-inlet"
    assert cdict["boundaries"]["inlet"]["velocity_magnitude"] != 9.0                  # parametre düzenleyiciye EKLENMEZ
    assert any("parametre kümesindeki" in l and "boundaries.inlet.velocity" in l for l in ctx.lines)
    assert str(REPO) in seen["env"]["PYTHONPATH"].split(os.pathsep) and Path(seen["cwd"]) == REPO
    assert Path(seen["log_path"]) == ctx.workdir / "edit_gui.log"
    # düzenleyicinin okuyacağı iki dosya SetupModel'e verilebilir ve geçerli bir pencere modeli oluşturur
    m = M.SetupModel(M.load_patches(pl), M.case_from_file(cf))
    assert m.bc_type("inlet") == "velocity-inlet" and m.bc_type("outlet") == "pressure-outlet"


@pytest.mark.xfail(strict=True, reason="BULGU F2 (İP-6): edit() düzenleyiciye vakayı build_case'ten geçirerek verir; build_case ağda olmayan "
                                       "sınırları siler -> düzenleyicide 'orphans korunur' hiç devreye girmez, kaydedince hücre ayarından "
                                       "ağda olmayan sınır girdileri sessizce kaybolur.")
def test_edit_preserves_boundaries_of_patches_missing_from_mesh(tmp_path, monkeypatch):
    mesh = mesh_cell_for(tmp_path)
    case = {"boundaries": {"inlet": {"velocity_magnitude": 0.5}, "ghost": {"type": "wall", "thermal": "temperature",
                                                                           "wall_temperature": 350.0}}}
    seen = {}
    monkeypatch.setattr(sop, "launch_gui", lambda cmd, **k: seen.setdefault("cmd", list(cmd)))
    ctx = setup_ctx(tmp_path, mesh, case)
    OscarPrivateSetupEngine().edit(ctx)
    cf = seen["cmd"][seen["cmd"].index("--case") + 1]
    assert "ghost" in json.loads(Path(cf).read_text(encoding="utf-8"))["boundaries"]


@pytest.mark.xfail(strict=True, reason="BULGU F1 (İP-6): set(yol, None)/set_text(yol, '') varsayılanı olan küresel alanı to_case()'ten "
                                       "SİLİYOR (to_case 'varsayılanlar açık' sözleşmesi bozulur): dirty=True ve "
                                       "SetupModel(p, m.to_case()).to_case() != m.to_case().")
def test_clearing_defaulted_global_field_stays_lossless_and_clean():
    m = std_model(velocity_magnitude=1.0)
    m.set_text("fluid.rho", "")
    assert m.get("fluid.rho") == 1.225
    assert not m.dirty
    assert M.SetupModel(m.patches, m.to_case()).to_case() == m.to_case()


def test_edit_without_mesh_raises(tmp_path, monkeypatch):
    monkeypatch.setattr(sop, "launch_gui", lambda *a, **k: pytest.fail("başlatılmamalı"))
    cell = make_cell("A3", C.SETUP, "oscar_private_setup")
    ctx = make_ctx(cell, tmp_path / "stp", inputs=[], tool_settings=settings(extra={}))
    with pytest.raises(EngineError, match="ağ yok"):
        OscarPrivateSetupEngine().edit(ctx)


def test_collect_edit_contract(tmp_path):
    mesh = mesh_cell_for(tmp_path)
    ctx = setup_ctx(tmp_path, mesh)
    eng = OscarPrivateSetupEngine()
    ctx.workdir.mkdir(parents=True, exist_ok=True)
    assert eng.collect_edit(ctx) is None                                            # kayıt yok
    sp = eng.save_path(ctx)
    case = full_model().to_case()
    M.write_save_file(sp, case)
    assert eng.collect_edit(ctx) == {"case": case}
    sp.write_text(json.dumps({"case": {"physics": {}}}))                            # 'format' yoksa kabul
    assert eng.collect_edit(ctx) == {"case": {"physics": {}}}
    sp.write_text(json.dumps({"format": "baska/1", "case": {}}))
    assert eng.collect_edit(ctx) is None
    sp.write_text(json.dumps({"format": M.SAVE_FORMAT, "case": [1]}))
    assert eng.collect_edit(ctx) is None
    sp.write_text("{yarım")
    assert eng.collect_edit(ctx) is None
    sp.write_text("[]")
    assert eng.collect_edit(ctx) is None
    assert "saved" in eng.edit_volatile_keys


def test_edit_settings_changed_is_semantic(tmp_path):
    mesh = mesh_cell_for(tmp_path, hints={"inlet": "inlet", "outlet": "outlet"})
    case = {"fluid": {"rho": 2.0}, "boundaries": {"inlet": {"velocity_magnitude": 0.5}}}
    ctx = setup_ctx(tmp_path, mesh, case)
    eng = OscarPrivateSetupEngine()
    patches, given = eng._editor_inputs(ctx)
    same = M.SetupModel(M.load_patches(patches), given).to_case()
    assert eng.edit_settings_changed(ctx, {"case": same}) is False                   # değişmedi
    assert eng.edit_settings_changed(ctx, {"case": given}) is False                  # ham verilen vaka da aynı
    cosmetic = copy.deepcopy(same)
    cosmetic["boundaries"]["inlet"]["vel_mag"] = cosmetic["boundaries"]["inlet"].pop("velocity_magnitude")
    assert eng.edit_settings_changed(ctx, {"case": cosmetic}) is False               # takma ad = aynı anlam
    changed = copy.deepcopy(same)
    changed["boundaries"]["inlet"]["velocity_magnitude"] = 0.6
    assert eng.edit_settings_changed(ctx, {"case": changed}) is True
    changed2 = copy.deepcopy(same)
    changed2["physics"]["energy"] = True
    assert eng.edit_settings_changed(ctx, {"case": changed2}) is True
    assert isinstance(eng.edit_settings_changed(ctx, None), bool)                    # bozuk girdide çökmemeli
    ctx_nomesh = make_ctx(make_cell("A3", C.SETUP, "oscar_private_setup"), tmp_path / "x", inputs=[], tool_settings=settings(extra={}))
    assert eng.edit_settings_changed(ctx_nomesh, {"case": same}) is True             # hesaplanamıyorsa değişti say


def test_editor_roundtrip_feeds_update_with_zero_velocity(tmp_path):
    """Düzenleyici akışı: model -> save dosyası -> collect_edit -> hücre ayarı -> update (sahte çözücü); sıfır hız geçerli."""
    from test_engines_oscar_private import stub_exe, tsettings
    exe = stub_exe(tmp_path)
    mesh = mesh_cell_for(tmp_path, hints={"inlet": "inlet", "outlet": "outlet"})
    eng = OscarPrivateSetupEngine()
    ctx0 = setup_ctx(tmp_path, mesh)
    patches, base = eng._editor_inputs(ctx0)
    m = M.SetupModel(M.load_patches(patches), base)
    assert any(i.key == "velocity_magnitude" for i in m.errors())                    # henüz hız yok
    m.set_bc_text("inlet", "velocity_magnitude", "0")
    m.set_text("control.iterations", "7")
    ctx0.workdir.mkdir(parents=True, exist_ok=True)
    M.write_save_file(eng.save_path(ctx0), m.to_case())
    got = eng.collect_edit(ctx0)
    cell = make_cell("A3", C.SETUP, "oscar_private_setup", settings=got)
    ctx = make_ctx(cell, tmp_path / "stp2", inputs=[mesh], tool_settings=tsettings(exe))
    assert eng.validate(ctx) == []
    res = eng.update(ctx)
    assert res.ok, res.message
    written = json.loads(Path(res.outputs["case_file"]).read_text(encoding="utf-8"))
    assert written["boundaries"]["inlet"]["velocity_magnitude"] == 0.0 and written["control"]["iterations"] == 7
    assert eng.edit_settings_changed(ctx, got) is False
