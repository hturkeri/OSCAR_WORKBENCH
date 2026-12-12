"""FoamStudio modeli -> OSCAR Private vaka çevirisi (İP-F3) testleri.

`workbench.engines.oscar_private_foamstudio.translate` / `residuals_to_foamstudio`. Mimar eşleme tablosundaki her satır
(destekli / UYARI / HATA) en az bir testle sınanır. FoamStudio modeli OSCAR Private'ın kopyasından
(`bilesenler/oscar_private/GUI/foamstudio/core/model.py`, Qt'siz) okunur. Çözücü testleri (`--check`) ikili
yoksa atlanır: MTAGWB_OSCAR_PRIVATE_EXE ya da bilesenler/oscar_private/bin/oscar_private(.exe).
Hiçbir test depo klasörüne yazmaz (tmp_path).
"""
from __future__ import annotations

import copy
import dataclasses
import json
import math
import os
import subprocess
import sys
from pathlib import Path

import pytest

from workbench.engines import oscar_private_foamstudio as F

REPO = Path(__file__).resolve().parents[1]
FS_GUI = REPO / "bilesenler" / "oscar_private" / "GUI"
CATAL_CASE = REPO / "ornekler" / "catal" / "catal_files" / "dp0" / "FFF" / "solution" / "case"


def _fs_model():
    if not (FS_GUI / "foamstudio" / "core" / "model.py").is_file():
        pytest.skip("MiHAD CFD kopyası yok (bilesenler/oscar_private/GUI)")
    if str(FS_GUI) not in sys.path:
        sys.path.insert(0, str(FS_GUI))
    from foamstudio.core import model  # noqa: PLC0415
    return model


def default_model() -> dict:
    """Varsayılan CaseModel + giriş/çıkış/duvar (FoamStudio dataclass'larıyla)."""
    m = _fs_model()
    cm = m.CaseModel()
    cm.boundaries = [m.BoundaryCondition("inlet", "velocity-inlet"), m.BoundaryCondition("outlet", "pressure-outlet"),
                     m.BoundaryCondition("walls", "wall", "wall")]
    return json.loads(cm.to_json())


PATCHES = [{"name": "inlet", "foam_type": "patch"}, {"name": "outlet", "foam_type": "patch"},
           {"name": "walls", "foam_type": "wall"}]


def bc(d: dict, name: str) -> dict:
    return next(b for b in d["boundaries"] if b["name"] == name)


def run(d, patches=PATCHES, settings=None):
    return F.translate(d, patches, settings)


def levels(issues, level):
    return [(p, m) for lv, p, m in issues if lv == level]


def has(issues, level, path_part):
    return any(lv == level and path_part in p for lv, p, _m in issues)


def errors(issues):
    return levels(issues, "error")


# =============================================================================================== temel
def test_defaults_match_foamstudio_model():
    """Gömülü varsayılanlar FoamStudio dataclass varsayılanlarıyla aynı (eşzamanlılık bekçisi)."""
    m = _fs_model()
    d = json.loads(m.CaseModel().to_json())
    for sec in ("general", "methods", "controls", "residuals", "init", "run"):
        for k, v in F.DEFAULTS[sec].items():
            assert d[sec][k] == v, (sec, k)
    for k, v in F.DEFAULTS["models"]["viscous"].items():
        assert d["models"]["viscous"][k] == v
    for k in ("energy", "radiation", "multiphase", "species"):
        assert d["models"][k] == F.DEFAULTS["models"][k]
    bcd = dataclasses.asdict(m.BoundaryCondition("x"))
    for k, v in F._BC_DEFAULTS.items():
        assert bcd[k] == v, k
    assert dataclasses.asdict(m.Material()) == {**F._MATERIAL_DEFAULTS}
    assert dataclasses.asdict(m.CellZone()) == F._ZONE_DEFAULTS
    rd = dataclasses.asdict(m.ReportDefinition("r"))
    for k, v in F._REPORT_DEFAULTS.items():
        assert rd[k] == v, k


def test_default_case_translates_without_errors():
    case, iss = run(default_model())
    assert errors(iss) == []
    assert case["schema"] == "oscar-private-case/1"
    assert case["mesh"] == {"type": "polyMesh", "path": "constant/polyMesh", "scale": 1.0}
    assert case["physics"] == {"flow": True, "energy": False, "turbulence": "k-omega-sst"}
    assert case["fluid"] == {"rho": 1.225, "mu": 1.7894e-05, "cp": 1006.43, "k": 0.0242}
    b = case["boundaries"]
    assert b["inlet"] == {"type": "velocity-inlet", "velocity_magnitude": 1.0, "turb_intensity": 5.0,
                          "viscosity_ratio": 10.0}
    assert b["outlet"] == {"type": "pressure-outlet", "pressure": 0.0, "turb_intensity": 5.0, "viscosity_ratio": 10.0}
    assert b["walls"] == {"type": "wall", "thermal": "adiabatic"}
    assert case["turbulence"] == {"prt": 0.85, "wall_function": "standard", "omega_wall": "wall-function",
                                  "intensity": 0.05}
    assert case["numerics"] == {"convection": "linearUpwind", "limit_gradients": False,
                                "relax": {"p": 0.3, "U": 0.7, "turbulence": 0.8, "T": 0.9},
                                "non_orth_correctors": 0, "pressure_solver": "GAMG", "p_rel_tol": 0.05}
    assert case["control"] == {"iterations": 200, "log_interval": 1,
                               "tolerance": {"p": 1e-3, "U": 1e-3, "T": 1e-6, "turbulence": 1e-3, "continuity": 1e3}}
    assert case["initial"] == {"velocity": [0.0, 0.0, 0.0], "pressure": 0.0, "k": 1.0, "omega": 1.0}
    assert case["output"] == {"dir": "results", "vtu": True,
                              "foam": {"enabled": True, "pressure": "kinematic", "format": "ascii"}}
    json.dumps(case)


def test_minimal_dict_uses_foamstudio_defaults():
    case, iss = run({"boundaries": [{"name": "inlet", "zone_type": "velocity-inlet"}]}, ["inlet"])
    assert errors(iss) == []
    assert case["physics"]["turbulence"] == "k-omega-sst"
    assert case["boundaries"]["inlet"]["velocity_magnitude"] == 1.0


def test_patch_formats():
    d = default_model()
    for p in ({"inlet": "patch", "outlet": "patch", "walls": "wall"},
              [("inlet", "patch"), ("outlet", "patch"), ("walls", "wall")], ["inlet", "outlet", "walls"]):
        case, iss = run(d, p)
        assert set(case["boundaries"]) == {"inlet", "outlet", "walls"} and errors(iss) == []


# =============================================================================================== destekli satırlar
def test_laminar():
    d = default_model()
    d["models"]["viscous"]["model"] = "laminar"
    case, iss = run(d)
    assert case["physics"]["turbulence"] == "laminar" and "turbulence" not in case
    assert "k" not in case["initial"] and "turb_intensity" not in case["boundaries"]["inlet"]
    assert errors(iss) == []


@pytest.mark.parametrize("nw,exp", [("standard", {"wall_function": "standard", "omega_wall": "wall-function"}),
                                    ("spalding", {"wall_function": "spalding", "omega_wall": "wall-function"}),
                                    ("low-re", {"omega_wall": "menter"})])
def test_near_wall(nw, exp):
    d = default_model()
    d["models"]["viscous"]["near_wall"] = nw
    case, iss = run(d)
    for k, v in exp.items():
        assert case["turbulence"][k] == v
    if nw == "low-re":
        assert "wall_function" not in case["turbulence"]
    assert errors(iss) == []


@pytest.mark.parametrize("variant,nw,model,exp", [
    ("standard", "standard", "k-epsilon", {"wall_treatment": "standard-wall-functions", "wall_function": "standard"}),
    ("realizable", "spalding", "realizable-k-epsilon",
     {"wall_treatment": "standard-wall-functions", "wall_function": "spalding"}),
    ("realizable", "enhanced", "realizable-k-epsilon", {"wall_treatment": "enhanced-wall-treatment"}),
    ("standard", "enhanced", "k-epsilon", {"wall_treatment": "enhanced-wall-treatment"})])
def test_k_epsilon(variant, nw, model, exp):
    d = default_model()
    d["models"]["viscous"].update(model="k-epsilon", ke_variant=variant, near_wall=nw)
    case, iss = run(d)
    assert case["physics"]["turbulence"] == model
    for k, v in exp.items():
        assert case["turbulence"][k] == v
    assert "omega_wall" not in case["turbulence"]
    assert errors(iss) == []


def test_prt():
    d = default_model()
    d["models"]["viscous"]["prt"] = 0.9
    assert run(d)[0]["turbulence"]["prt"] == 0.9


def test_energy_material_and_pressure_absolute():
    d = default_model()
    d["models"]["energy"] = True
    d["materials"][0].update(density=998.2, mu=1e-3, cp=4182.0, k=0.6)
    bc(d, "inlet")["temperature"] = 350.0
    bc(d, "outlet")["temperature"] = 320.0
    d["init"]["temperature"] = 310.0
    case, iss = run(d)
    assert errors(iss) == []
    assert case["physics"]["energy"] is True
    assert case["fluid"] == {"rho": 998.2, "mu": 1e-3, "cp": 4182.0, "k": 0.6}
    assert case["boundaries"]["inlet"]["temperature"] == 350.0
    assert case["boundaries"]["outlet"]["temperature"] == 320.0
    assert case["initial"]["temperature"] == 310.0
    assert case["output"]["foam"]["pressure"] == "absolute"


def test_heat_source_single_zone():
    d = default_model()
    d["models"]["energy"] = True
    d["cell_zones"][0].update(source_enabled=True, energy_source=5e4)
    case, iss = run(d)
    assert case["physics"]["heat_source"] == 5e4 and errors(iss) == []


def test_heat_source_disabled_or_energy_off():
    d = default_model()
    d["cell_zones"][0].update(source_enabled=True, energy_source=5e4)
    case, iss = run(d)
    assert "heat_source" not in case["physics"] and has(iss, "info", "cell_zones")
    d["models"]["energy"] = True
    d["cell_zones"][0]["source_enabled"] = False
    assert "heat_source" not in run(d)[0]["physics"]


def test_heat_source_multi_zone_error():
    d = default_model()
    d["models"]["energy"] = True
    d["cell_zones"] = [{"name": "a", "material": "air", "source_enabled": True, "energy_source": 1.0},
                       {"name": "b", "material": "air"}]
    assert has(run(d)[1], "error", "cell_zones")
    d["cell_zones"][1].update(source_enabled=True, energy_source=2.0)
    assert has(run(d)[1], "error", "cell_zones")


def test_wall_moving_and_no_slip():
    d = default_model()
    bc(d, "walls").update(wall_motion="moving", wall_velocity=[1.0, 2.0, 3.0])
    case, iss = run(d)
    assert case["boundaries"]["walls"]["wall_velocity"] == [1.0, 2.0, 3.0] and errors(iss) == []


@pytest.mark.parametrize("cond,extra,exp", [
    ("heat-flux", {"heat_flux": 1500.0}, {"thermal": "heat-flux", "heat_flux": 1500.0}),
    ("heat-flux", {"heat_flux": 0.0}, {"thermal": "adiabatic"}),
    ("temperature", {"wall_temperature": 400.0}, {"thermal": "temperature", "wall_temperature": 400.0}),
    ("convection", {"htc": 25.0, "free_stream_temperature": 280.0},
     {"thermal": "convection", "htc": 25.0, "free_stream_temperature": 280.0})])
def test_wall_thermal(cond, extra, exp):
    d = default_model()
    d["models"]["energy"] = True
    bc(d, "walls").update(thermal_condition=cond, **extra)
    case, iss = run(d)
    assert case["boundaries"]["walls"] == {"type": "wall", **exp} and errors(iss) == []


def test_wall_thickness_warning():
    d = default_model()
    d["models"]["energy"] = True
    bc(d, "walls").update(thermal_condition="convection", wall_thickness=0.002)
    case, iss = run(d)
    assert has(iss, "warning", "wall_thickness") and errors(iss) == []
    bc(d, "walls")["thermal_condition"] = "temperature"
    assert not has(run(d)[1], "warning", "wall_thickness")


def test_velocity_inlet_components_and_ramp():
    d = default_model()
    bc(d, "inlet").update(vel_spec="components", vel_vec=[3.0, 0.5, 0.0])
    case, iss = run(d)
    assert case["boundaries"]["inlet"]["velocity"] == [3.0, 0.5, 0.0]
    assert "velocity_magnitude" not in case["boundaries"]["inlet"] and errors(iss) == []
    assert not has(iss, "warning", "velocity_ramp_time")
    bc(d, "inlet")["velocity_ramp_time"] = 0.5
    case, iss = run(d)
    assert has(iss, "warning", "velocity_ramp_time") and errors(iss) == []


def test_velocity_inlet_negative_magnitude_is_inward():
    d = default_model()
    bc(d, "inlet")["vel_mag"] = -4.0   # FoamStudio: refValue -|vel_mag| (içeri)
    assert run(d)[0]["boundaries"]["inlet"]["velocity_magnitude"] == 4.0


def test_mass_flow_inlet():
    d = default_model()
    bc(d, "inlet").update(zone_type="mass-flow-inlet", mass_flow=0.25)
    case, iss = run(d)
    assert case["boundaries"]["inlet"]["type"] == "mass-flow-inlet"
    assert case["boundaries"]["inlet"]["mass_flow"] == 0.25 and errors(iss) == []


def test_pressure_outlet_gauge_and_backflow_t():
    d = default_model()
    d["models"]["energy"] = True
    bc(d, "outlet").update(gauge_pressure=-120.0, temperature=290.0)
    o = run(d)[0]["boundaries"]["outlet"]
    assert o["pressure"] == -120.0 and o["temperature"] == 290.0


def test_symmetry_and_empty():
    d = default_model()
    d["boundaries"] += [{"name": "sym", "zone_type": "symmetry", "mesh_type": "symmetry"},
                        {"name": "fb", "zone_type": "empty", "mesh_type": "empty"}]
    p = PATCHES + [{"name": "sym", "foam_type": "symmetryPlane"}, {"name": "fb", "foam_type": "empty"}]
    case, iss = run(d, p)
    assert case["boundaries"]["sym"] == {"type": "symmetry"} and case["boundaries"]["fb"] == {"type": "empty"}
    assert errors(iss) == []


def test_mesh_constraint_type_wins_and_missing_bc_is_wall():
    d = default_model()
    p = PATCHES + [{"name": "walls2", "foam_type": "wall"}, {"name": "fb", "foam_type": "empty"}]
    bc(d, "walls")  # 'walls2' ve 'fb' modelde yok
    case, iss = run(d, p)
    assert case["boundaries"]["walls2"] == {"type": "wall", "thermal": "adiabatic"}
    assert case["boundaries"]["fb"] == {"type": "empty"}
    assert has(iss, "info", "walls2")


def test_boundary_not_in_mesh_warning():
    d = default_model()
    case, iss = run(d, PATCHES[:2])
    assert "walls" not in case["boundaries"] and has(iss, "warning", "boundaries[2]")


@pytest.mark.parametrize("spec,exp", [
    ("intensity-length-scale", {"turb_intensity": 8.0, "length_scale": 0.02}),
    ("intensity-hydraulic-diameter", {"turb_intensity": 8.0, "hydraulic_diameter": 0.3}),
    ("intensity-viscosity-ratio", {"turb_intensity": 8.0, "viscosity_ratio": 12.0}),
    ("values", {"k_value": 0.4, "omega_value": 90.0})])
def test_turb_spec(spec, exp):
    d = default_model()
    for n in ("inlet", "outlet"):
        bc(d, n).update(turb_spec=spec, turb_intensity=8.0, turb_length_scale=0.02, hydraulic_diameter=0.3,
                        turb_viscosity_ratio=12.0, k_value=0.4, omega_value=90.0)
    case, iss = run(d)
    for n in ("inlet", "outlet"):
        e = case["boundaries"][n]
        assert {k: v for k, v in e.items() if k not in ("type", "velocity_magnitude", "pressure")} == exp
    assert errors(iss) == []


def test_reference_turbulence_from_first_velocity_inlet():
    d = default_model()
    bc(d, "inlet").update(turb_spec="intensity-hydraulic-diameter", turb_intensity=4.0, hydraulic_diameter=0.2)
    t = run(d)[0]["turbulence"]
    assert t["intensity"] == pytest.approx(0.04) and t["length_scale"] == pytest.approx(0.014)


@pytest.mark.parametrize("scheme,conv,warn", [("first-order-upwind", "upwind", False),
                                              ("second-order-upwind", "linearUpwind", False),
                                              ("quick", "linearUpwind", True), ("central", "linearUpwind", True),
                                              ("bounded-central", "linearUpwind", True)])
def test_momentum_scheme(scheme, conv, warn):
    d = default_model()
    d["methods"]["momentum"] = scheme
    case, iss = run(d)
    assert case["numerics"]["convection"] == conv
    assert has(iss, "warning", "methods.momentum") == warn


def test_turbulence_and_energy_scheme_warnings():
    d = default_model()
    d["methods"]["turbulence"] = "second-order-upwind"
    assert has(run(d)[1], "warning", "methods.turbulence")
    d["models"]["viscous"]["model"] = "laminar"
    assert not has(run(d)[1], "warning", "methods.turbulence")
    d = default_model()
    d["models"]["energy"] = True
    assert not has(run(d)[1], "warning", "methods.energy")
    d["methods"]["energy"] = "first-order-upwind"
    assert has(run(d)[1], "warning", "methods.energy")


@pytest.mark.parametrize("lim,val,warn", [("none", False, False), ("cell-limited", True, False),
                                          ("cell-md-limited", True, True)])
def test_gradient_limiter(lim, val, warn):
    d = default_model()
    d["methods"]["gradient_limiter"] = lim
    case, iss = run(d)
    assert case["numerics"]["limit_gradients"] is val
    assert has(iss, "warning", "gradient_limiter") == warn


def test_solver_controls():
    d = default_model()
    d["methods"]["n_non_orth_correctors"] = 2
    d["controls"].update(urf_pressure=0.2, urf_momentum=0.6, urf_turbulence=0.5, urf_energy=0.8, urf_density=0.3,
                         p_solver="PCG", p_rel_tol=0.01)
    n = run(d)[0]["numerics"]
    assert n["non_orth_correctors"] == 2 and n["pressure_solver"] == "PCG" and n["p_rel_tol"] == 0.01
    assert n["relax"] == {"p": 0.2, "U": 0.6, "turbulence": 0.5, "T": 0.8}


def test_residual_criteria():
    d = default_model()
    d["residuals"]["criteria"].update({"continuity": 1e-4, "x-velocity": 1e-3, "y-velocity": 1e-5, "z-velocity": 1e-4,
                                       "energy": 1e-7, "k": 1e-4, "omega": 1e-5})
    case, iss = run(d)
    # FoamStudio residual_control ile aynı: U = bileşenlerin en büyüğü; turbulence = k/omega'nın en büyüğü
    assert case["control"]["tolerance"] == {"p": 1e-4, "U": 1e-3, "T": 1e-7, "turbulence": 1e-4, "continuity": 1e3}
    assert len(levels(iss, "info")) >= 2 and has(iss, "info", "residuals.criteria")


def test_residual_criteria_equal_components_no_info():
    assert not has(run(default_model())[1], "info", "residuals.criteria")


@pytest.mark.parametrize("cond,extra,expect", [("temperature", {}, True), ("convection", {}, True),
                                               ("heat-flux", {"heat_flux": 100.0}, True),
                                               ("heat-flux", {"heat_flux": 0.0}, False)])
def test_thermal_wall_function_info(cond, extra, expect):
    d = default_model()
    d["models"]["energy"] = True
    bc(d, "walls").update(thermal_condition=cond, **extra)
    iss = run(d)[1]
    hit = [m for lv, p, m in iss if lv == "info" and p == "boundaries" and "Jayatilleke" in m]
    assert bool(hit) == expect and errors(iss) == []


def test_thermal_wall_function_info_not_for_laminar_or_low_re():
    for mut in (lambda d: d["models"]["viscous"].update(model="laminar"),
                lambda d: d["models"]["viscous"].update(near_wall="low-re")):
        d = default_model()
        d["models"]["energy"] = True
        bc(d, "walls").update(thermal_condition="temperature")
        mut(d)
        assert not any("Jayatilleke" in m for _lv, _p, m in run(d)[1])


def test_check_convergence_off_and_continuity_setting():
    d = default_model()
    d["residuals"]["check_convergence"] = False
    tol = run(d, settings={"continuity_tolerance": 1e-5})[0]["control"]["tolerance"]
    assert tol == {"p": 0.0, "U": 0.0, "T": 0.0, "turbulence": 0.0, "continuity": 1e-5}


def test_run_settings():
    d = default_model()
    d["run"].update(iterations=750, reporting_interval=10, write_format="binary")
    case, _ = run(d)
    assert case["control"]["iterations"] == 750 and case["control"]["log_interval"] == 10
    assert case["output"]["foam"]["format"] == "binary"


def test_operating_pressure():
    d = default_model()
    d["general"]["operating_pressure"] = 2e5
    assert "operating_pressure" not in run(d)[0]["output"]["foam"]      # kinematik kipte yazılmaz
    d["models"]["energy"] = True
    foam = run(d)[0]["output"]["foam"]
    assert foam["pressure"] == "absolute" and foam["operating_pressure"] == 2e5


def test_init_standard():
    d = default_model()
    d["init"].update(velocity=[1.0, 2.0, 0.0], gauge_pressure=50.0, k=0.3, omega=0.0)
    i = run(d)[0]["initial"]
    assert i == {"velocity": [1.0, 2.0, 0.0], "pressure": 50.0, "k": 0.3, "omega": 1e-12}


def test_reports():
    d = default_model()
    d["reports"] = [
        {"name": "p in", "kind": "surface", "operation": "area-weighted-average", "quantity": "p", "surfaces": ["inlet"]},
        {"name": "mdot", "kind": "surface", "operation": "mass-flow-rate", "quantity": "p",
         "surfaces": ["inlet", "outlet"]},
        {"name": "vavg", "kind": "volume", "operation": "volume-average", "quantity": "U"},
        {"name": "drag", "kind": "force", "operation": "force", "surfaces": ["walls"]},
        {"name": "bad", "kind": "surface", "operation": "zz", "quantity": "p", "surfaces": ["inlet"]},
        {"name": "tt", "kind": "surface", "operation": "max", "quantity": "T", "surfaces": ["inlet"]},
        {"name": "eps", "kind": "volume", "operation": "max", "quantity": "epsilon"},
        {"name": "nosurf", "kind": "surface", "operation": "max", "quantity": "p", "surfaces": []},
    ]
    case, iss = run(d)
    r = case["output"]["reports"]
    assert r == [
        {"name": "p_in", "kind": "surface", "operation": "area-weighted-average", "field": "p", "patch": "inlet"},
        {"name": "mdot__inlet", "kind": "surface", "operation": "mass-flow-rate", "field": "phi", "patch": "inlet"},
        {"name": "mdot__outlet", "kind": "surface", "operation": "mass-flow-rate", "field": "phi", "patch": "outlet"},
        {"name": "vavg", "kind": "volume", "operation": "volume-average", "field": "U"},
        {"name": "drag", "kind": "force", "operation": "force", "patches": ["walls"]},
    ]
    names = [x["name"] for x in r]
    for rep in d["reports"][:4]:   # fo_names kuralıyla aynı adlar
        for fo, _s in F.fo_names(rep):
            assert fo in names
    assert has(iss, "warning", "reports[4].operation")
    assert has(iss, "warning", "reports[5].quantity")       # enerji kapalı
    assert has(iss, "warning", "reports[6].quantity")       # epsilon yok
    assert has(iss, "info", "reports[7]") and errors(iss) == []


def test_fo_names_matches_results_oscar_rule():
    rep = {"name": "a b", "kind": "surface", "surfaces": ["x", "y"]}
    assert F.fo_names(rep) == [("a_b__x", "x"), ("a_b__y", "y")]
    assert F.fo_names({"name": "f", "kind": "force", "surfaces": ["w1", "w2"]}) == [("f", None)]


# =============================================================================================== UYARI satırları
@pytest.mark.parametrize("mutate,path", [
    (lambda d: d["models"].update(radiation="p1"), "models.radiation"),
    (lambda d: d["models"].update(multiphase="vof"), "models.multiphase"),
    (lambda d: d["methods"].update(p_v_coupling="PISO"), "methods.p_v_coupling"),
    (lambda d: d["controls"].update(momentum_predictor=False), "controls.momentum_predictor"),
    (lambda d: d["residuals"].update(average_iterations=50), "residuals.average_iterations"),
    (lambda d: d["init"].update(method="hybrid"), "init.method"),
    (lambda d: d["run"].update(cores=4), "run.cores"),
])
def test_warning_rows(mutate, path):
    d = default_model()
    mutate(d)
    case, iss = run(d)
    assert has(iss, "warning", path) and errors(iss) == []


def test_simplec_maps_to_algorithm():
    d = default_model()
    d["methods"]["p_v_coupling"] = "SIMPLEC"
    for k in ("urf_pressure", "urf_momentum", "urf_turbulence"):
        d["controls"].pop(k, None)
    case, iss = run(d)
    nu = case["numerics"]
    assert nu["algorithm"] == "SIMPLEC" and errors(iss) == []
    assert not has(iss, "warning", "methods.p_v_coupling")


def test_warning_init_from_previous():
    case, iss = run(default_model(), settings={"init_from_previous": True})
    assert has(iss, "warning", "settings.init_from_previous") and errors(iss) == []


# =============================================================================================== HATA satırları
@pytest.mark.parametrize("mutate,path", [
    (lambda d: d["general"].update(solver_type="density-based"), "general.solver_type"),
    (lambda d: d["general"].update(time="transient"), "general.time"),
    (lambda d: (d["general"].update(gravity=True), d["models"].update(energy=True)), "general.gravity"),
    (lambda d: d["models"]["viscous"].update(model="k-epsilon", ke_variant="rng"), "models.viscous.ke_variant"),
    (lambda d: d["models"]["viscous"].update(model="k-epsilon", ke_variant="standard", near_wall="low-re"),
     "models.viscous.near_wall"),
    (lambda d: d["models"]["viscous"].update(kw_variant="standard"), "models.viscous.kw_variant"),
    (lambda d: d["models"]["viscous"].update(model="spalart-allmaras"), "models.viscous.model"),
    (lambda d: d["models"]["viscous"].update(model="les"), "models.viscous.model"),
    (lambda d: d["models"]["viscous"].update(near_wall="enhanced"), "models.viscous.near_wall"),
    (lambda d: d["models"].update(species="fgm"), "models.species"),
    (lambda d: d["models"]["dpm"].update(enabled=True), "models.dpm"),
    (lambda d: d["models"]["ignition"].update(enabled=True), "models.ignition"),
    (lambda d: d["materials"][0].update(density_method="ideal-gas"), "density_method"),
    (lambda d: d["materials"][0].update(density_method="incompressible-ideal-gas"), "density_method"),
    (lambda d: d["materials"][0].update(density_method="boussinesq"), "density_method"),
    (lambda d: (d["materials"][0].update(viscosity_method="sutherland"), d["models"].update(energy=True)),
     "viscosity_method"),
    (lambda d: (d["materials"].append({"name": "water-liquid"}),
                d["cell_zones"].append({"name": "z2", "material": "water-liquid"})), "cell_zones"),
    (lambda d: bc(d, "walls").update(shear="zero-shear"), "shear"),
    (lambda d: bc(d, "inlet").update(zone_type="pressure-inlet"), "zone_type"),
    (lambda d: bc(d, "walls").update(zone_type="cyclic"), "zone_type"),
    (lambda d: bc(d, "walls").update(zone_type="wedge"), "zone_type"),
    (lambda d: bc(d, "walls").update(zone_type="constraint"), "zone_type"),
    (lambda d: d["init"].update(patches=[{"name": "r1"}]), "init.patches"),
])
def test_error_rows(mutate, path):
    d = default_model()
    mutate(d)
    _case, iss = run(d)
    assert has(iss, "error", path), iss


def test_gravity_without_energy_is_info():
    d = default_model()
    d["general"]["gravity"] = True
    iss = run(d)[1]
    assert has(iss, "info", "general.gravity") and errors(iss) == []


def test_sutherland_without_energy_is_info():
    d = default_model()
    d["materials"][0]["viscosity_method"] = "sutherland"
    iss = run(d)[1]
    assert has(iss, "info", "viscosity_method") and errors(iss) == []


@pytest.mark.parametrize("ftype", ["cyclic", "cyclicAMI", "wedge", "processor"])
def test_error_mesh_constraint_patch(ftype):
    d = default_model()
    iss = run(d, PATCHES + [{"name": "per", "foam_type": ftype}])[1]
    assert has(iss, "error", "per")


@pytest.mark.parametrize("key", ["freestream", "force_coeffs"])
def test_error_workbench_settings(key):
    iss = run(default_model(), settings={key: {"speed": 10.0}})[1]
    assert has(iss, "error", f"settings.{key}")


def test_issue_tuple_shape():
    d = default_model()
    d["general"]["time"] = "transient"
    for lv, path, msg in run(d)[1]:
        assert lv in ("error", "warning", "info") and isinstance(path, str) and isinstance(msg, str) and msg


# =============================================================================================== kalıntı geçmişi
def test_residuals_to_foamstudio(tmp_path):
    csv_p = tmp_path / "residuals.csv"
    csv_p.write_text("iteration,Ux,Uy,Uz,p,cont,pIt,k,omega,T\n"
                     "1,1.0000e+00,5.0000e-01,2.0000e-01,9.0000e-01,1.000e-02,12,8.0000e-01,7.0000e-01,6.0000e-01\n"
                     "2,1.0000e-01,5.0000e-02,nan,9.0000e-02,1.000e-03,10,8.0000e-02,7.0000e-02,6.0000e-02\n",
                     encoding="utf-8")
    out = tmp_path / "case" / F.RES_FILE
    assert F.residuals_to_foamstudio(csv_p, out) == 2
    recs = json.loads(out.read_text(encoding="utf-8"))
    assert recs[0] == {"i": 1, "t": 1.0, "r": {"x-velocity": 1.0, "y-velocity": 0.5, "z-velocity": 0.2,
                                                "continuity": 0.9, "k": 0.8, "omega": 0.7, "energy": 0.6}}
    assert "z-velocity" not in recs[1]["r"] and recs[1]["i"] == 2
    for rec in recs:   # FoamStudio _load_residual_history okuma biçimi
        for lab, val in rec["r"].items():
            assert isinstance(lab, str) and isinstance(rec["i"], int) and math.isfinite(val)


def test_residuals_2d_laminar(tmp_path):
    csv_p = tmp_path / "residuals.csv"
    csv_p.write_text("iteration,Ux,Uy,p,cont,pIt\n1,1e-2,2e-2,3e-2,1e-3,5\n", encoding="utf-8")
    out = tmp_path / F.RES_FILE
    F.residuals_to_foamstudio(csv_p, out)
    assert json.loads(out.read_text()) == [{"i": 1, "t": 1.0, "r": {"x-velocity": 0.01, "y-velocity": 0.02,
                                                                    "continuity": 0.03}}]


def test_residual_labels_match_logparse():
    _fs_model()
    from foamstudio.core import logparse  # noqa: PLC0415
    for col, lab in F.RESIDUAL_LABELS.items():
        assert logparse.RESIDUAL_LABELS[col] == lab


# =============================================================================================== gerçek model / çözücü
def _catal():
    f = CATAL_CASE / "foamstudio.json"
    if not f.is_file():
        pytest.skip("çatal örneği yok")
    return json.loads(f.read_text(encoding="utf-8"))


CATAL_PATCHES = [("inlet", "patch"), ("outlet_ana", "patch"), ("outlet_kat2", "patch"), ("duvar", "wall"),
                 ("walls", "wall")]


def test_catal_real_model():
    case, iss = F.translate(_catal(), CATAL_PATCHES)
    assert errors(iss) == []
    assert has(iss, "warning", "run.cores")
    b = case["boundaries"]
    assert b["inlet"] == {"type": "velocity-inlet", "velocity_magnitude": 5.0, "turb_intensity": 5,
                          "hydraulic_diameter": 0.1}
    assert b["outlet_kat2"]["hydraulic_diameter"] == 0.05
    assert case["turbulence"]["length_scale"] == pytest.approx(0.007)
    assert case["control"]["iterations"] == 1000
    assert case["initial"]["k"] == 0.09375
    assert [r["name"] for r in case["output"]["reports"]] == ["mdot_inlet", "mdot_ana", "mdot_kat2", "p_inlet"]


def _solver():
    cand = os.environ.get("MTAGWB_OSCAR_PRIVATE_EXE")
    if not cand:
        b = REPO / "bilesenler" / "oscar_private" / "bin"
        cand = str(b / ("oscar_private.exe" if os.name == "nt" else "oscar_private"))
    if not os.path.isfile(cand):
        pytest.skip("OSCAR Private çözücüsü yok")
    try:
        subprocess.run([cand, "--version"], capture_output=True, timeout=30, check=True)
    except (OSError, subprocess.SubprocessError):
        pytest.skip("OSCAR Private çözücüsü bu platformda çalışmıyor")
    return cand


def _check(exe, case, tmp_path):
    f = tmp_path / "case.json"
    f.write_text(json.dumps(case, indent=1), encoding="utf-8")
    p = subprocess.run([exe, str(f), "--check"], capture_output=True, text=True, timeout=170, cwd=tmp_path)
    return p.returncode, p.stdout + p.stderr


@pytest.mark.parametrize("variant", ["default", "energy", "laminar"])
def test_solver_check_box(variant, tmp_path):
    exe = _solver()
    d = default_model()
    if variant == "energy":
        d["models"]["energy"] = True
        bc(d, "walls").update(thermal_condition="temperature", wall_temperature=350.0)
        d["reports"] = [{"name": "t", "kind": "surface", "operation": "area-weighted-average", "quantity": "T",
                         "surfaces": ["outlet"]}]
    if variant == "laminar":
        d["models"]["viscous"]["model"] = "laminar"
    case, iss = run(d, PATCHES + [{"name": "fb", "foam_type": "empty"}])
    assert errors(iss) == []
    case["mesh"] = {"type": "box", "n": [6, 3, 1], "min": [0, 0, 0], "max": [1, 0.2, 0.1],
                    "faces": {"xmin": "inlet", "xmax": "outlet", "ymin": "walls", "ymax": "walls", "zmin": "fb",
                              "zmax": "fb"},
                    "types": {"walls": "wall", "fb": "empty"}}
    rc, out = _check(exe, case, tmp_path)
    assert rc == 0 and "KONTROL TAMAM" in out, out


def test_solver_check_catal(tmp_path):
    exe = _solver()
    if not (CATAL_CASE / "constant" / "polyMesh" / "owner").is_file():
        pytest.skip("çatal ağı yok")
    case, iss = F.translate(_catal(), CATAL_PATCHES)
    case["mesh"]["path"] = str(CATAL_CASE / "constant" / "polyMesh")
    rc, out = _check(exe, case, tmp_path)
    assert rc == 0 and "KONTROL TAMAM" in out, out
