"""Volume of Fluid (Multiphase): model, interFoam dictionaries, dialogs, post-processing."""
import json
import os
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from foamstudio.core import polymesh, postfields, vof
from foamstudio.core.casewriter import CaseWriter
from foamstudio.core.model import BoundaryCondition, CaseModel, Material, ReportDefinition

PATCHES = (("inlet", "mass-flow-inlet", "patch"), ("wall", "wall", "wall"),
           ("outlet", "pressure-outlet", "patch"), ("axis", "symmetry", "symmetry"))


def injector() -> CaseModel:
    """The validated simplex injector (120 deg sector) as the user enters it."""
    m = CaseModel()
    m.materials.append(Material("fuel", density=848.0, mu=8.5e-4))
    m.materials.append(Material("gas", density=1.2, mu=1.8e-5))
    m.models.vof.liquid, m.models.vof.gas = "fuel", "gas"
    m.models.vof.surface_tension = 0.028
    vof.enable(m)
    m.models.viscous.model, m.models.viscous.ke_variant = "k-epsilon", "realizable"
    m.general.gravity, m.general.g = True, [0.0, 0.0, 9.81]
    m.boundaries = [BoundaryCondition(n, z, t) for n, z, t in PATCHES]
    inlet = m.boundary("inlet")
    inlet.mass_flow = 848 * 1.035115e-05
    inlet.turb_spec, inlet.k_value, inlet.eps_value = "values", 2.534e-05, 6.11e-05
    return m


@pytest.fixture
def case(tmp_path):
    m = injector()
    return m, CaseWriter(m, tmp_path, None, "v2106")


def errors(w):
    return [t for lv, t in w.check() if lv == "error" and "mesh" not in t.lower()]


def test_solver_fields_and_round_trip(case):
    m, w = case
    assert (w.solver, w.steady, w.incompressible, w.pressure_field) == \
        ("interFoam", False, False, "p_rgh")
    assert w.field_names() == ["U", "p", "p_rgh", "alpha.liquid", "k", "epsilon", "nut"]
    assert errors(w) == []
    m.boundary("wall").contact_angle = 20.0
    again = CaseModel.from_dict(json.loads(m.to_json()))
    assert again.models.vof == m.models.vof and again.models.vof_on
    assert again.boundary("wall").contact_angle == 20.0
    # a project saved before the model existed
    old = json.loads(CaseModel().to_json())
    del old["models"]["vof"]
    assert not CaseModel.from_dict(old).models.vof_on


def test_dictionaries_match_the_validated_case(case):
    m, w = case
    t = vof.transport_properties(m)
    assert t["phases"].strip("()").split() == ["liquid", "gas"]
    assert (float(t["liquid"]["rho"]), float(t["gas"]["rho"])) == (848.0, 1.2)
    assert float(t["liquid"]["nu"]) == pytest.approx(1.00236e-06, rel=1e-5)
    assert float(t["sigma"]) == 0.028
    turb = w.turbulence_properties()
    assert turb["density"] == "variable" and turb["RAS"]["RASModel"] == "realizableKE"

    c = w.control_dict()
    assert (c["application"], c["adjustTimeStep"]) == ("interFoam", "yes")
    assert [float(c[k]) for k in ("maxCo", "maxAlphaCo", "maxDeltaT")] == [1, 1, 1e-4]

    s = w.fv_schemes()
    div = s["divSchemes"]
    assert div["div(rhoPhi,U)"] == "Gauss linearUpwind grad(U)"
    assert div["div(phi,alpha)"] == "Gauss vanLeer" and div["div(phirb,alpha)"] == "Gauss linear"
    assert div["div(rhoPhi,k)"] == div["div(phi,epsilon)"] == "Gauss limitedLinear 1"
    assert s["ddtSchemes"]["default"] == "Euler"
    assert s["laplacianSchemes"]["default"] == "Gauss linear limited corrected 0.5"

    f = w.fv_solution()
    alpha = f["solvers"]['"alpha.liquid.*"']
    assert (alpha["nAlphaCorr"], alpha["nAlphaSubCycles"], alpha["cAlpha"]) == (2, 2, "1")
    assert f["PIMPLE"]["nCorrectors"] == 3 and f["PIMPLE"]["nOuterCorrectors"] == 1
    assert {"p_rgh", "p_rghFinal", '"pcorr.*"'} <= set(f["solvers"])


def test_boundary_fields(case):
    m, w = case
    entry = lambda f, name: w.patch_entry(                        # noqa: E731
        f, m.boundary(name), polymesh.Patch(name, m.boundary(name).mesh_type))
    assert entry("alpha.liquid", "inlet") == {"type": "fixedValue", "value": "uniform 1"}
    assert entry("alpha.liquid", "outlet")["inletValue"] == "uniform 0"
    assert entry("alpha.liquid", "wall") == {"type": "zeroGradient"}
    flow = entry("U", "inlet")["volumetricFlowRate"].split()
    assert float(flow[1]) == pytest.approx(1.035115e-05, rel=1e-6)
    assert entry("U", "outlet")["type"] == "pressureInletOutletVelocity"
    assert entry("p_rgh", "outlet")["p0"] == "uniform 0"                  # gauge, not 101325
    assert entry("p_rgh", "wall")["type"] == "fixedFluxPressure"
    assert entry("epsilon", "inlet")["value"] == "uniform 6.11e-05"

    assert "twoPhaseProperties" not in str(w.control_dict()["libs"])
    m.models.vof.wall_adhesion, m.boundary("wall").contact_angle = True, 30.0
    wall = entry("alpha.liquid", "wall")
    assert (wall["type"], wall["theta0"]) == ("constantAlphaContactAngle", "30")
    assert "twoPhaseProperties" in str(w.control_dict()["libs"])
    m.boundary("inlet").volume_fraction = 0.0                             # an air inlet
    air = float(entry("U", "inlet")["volumetricFlowRate"].split()[1])
    assert air == pytest.approx(848 * 1.035115e-05 / 1.2)


def test_check_case_reports_wrong_combinations(case):
    m, w = case
    v = m.models.vof
    for change, undo, text in (
            (lambda: setattr(m.general, "time", "steady"),
             lambda: setattr(m.general, "time", "transient"), "transient"),
            (lambda: setattr(m.models, "energy", True),
             lambda: setattr(m.models, "energy", False), "Energy"),
            (lambda: setattr(v, "gas", "fuel"), lambda: setattr(v, "gas", "gas"), "same material"),
            (lambda: setattr(v, "gas", "nothing"), lambda: setattr(v, "gas", "gas"), "nothing"),
            (lambda: setattr(m.boundary("inlet"), "volume_fraction", 2.0),
             lambda: setattr(m.boundary("inlet"), "volume_fraction", 1.0), "between 0 and 1")):
        change()
        assert any(text in e for e in errors(w)), text
        undo()
        assert errors(w) == []
    m.run.max_courant, m.models.viscous.model = 3.0, "k-omega"
    warnings = " ".join(t for lv, t in w.check() if lv == "warning")
    assert "Courant" in warnings and "air core" in warnings
    m.models.species = "fgm"
    assert any("FGM" in e for e in errors(w))


def test_switching_off_restores_the_single_phase_case(tmp_path):
    m = CaseModel()
    m.general.time = "transient"
    w = CaseWriter(m, tmp_path, None, "v2106")
    before = (w.solver, w.fv_schemes()["divSchemes"], w.field_names(), m.run.max_courant)
    vof.enable(m)
    m.run.time_step = 3e-6                          # a value of the user stays
    vof.disable(m)
    m.methods.p_v_coupling = "SIMPLE"
    assert (w.solver, w.fv_schemes()["divSchemes"], w.field_names(), m.run.max_courant) == before
    assert m.run.time_step == 3e-6


def test_mass_flow_report_uses_the_mixture_flux(case):
    m, w = case
    m.reports.append(ReportDefinition("m-out", "surface", "mass-flow-rate", "phi",
                                      surfaces=["outlet"]))
    assert "rhoPhi" in str(w.control_dict()["functions"])


def test_post_processing_uses_the_mixture(case):
    m, _ = case
    ctx = postfields.PostContext(incompressible=False, phases=vof.phase_values(m))
    data = {"alpha.liquid": np.array([0.0, 0.5, 1.0]), "p": np.array([0.0, 10.0, 20.0]),
            "U": np.ones((3, 3)), "nut": np.full(3, 1e-5)}
    value = lambda key: postfields.quantity(key)[4](data.get, ctx)        # noqa: E731
    assert value("static-pressure").tolist() == [0.0, 10.0, 20.0]
    assert value("absolute-pressure")[2] == pytest.approx(101345.0)
    assert value("density-vof").tolist() == [1.2, 424.6, 848.0]
    assert value("visc-ratio")[2] == pytest.approx(848 * 1e-5 / 8.5e-4)
    keys = [q[1] for q in postfields.available_quantities(set(data))]
    assert "vof-liquid" in keys and "density" not in keys


# ---------------------------------------------------------------------- #
@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_multiphase_dialog(app):
    from foamstudio.ui.dialogs.multiphase_dialog import MultiphaseDialog
    m = CaseModel()
    d = MultiphaseDialog(m)
    assert not d.vof_on and not d.phases.isEnabled() and d.problem() == ""
    d.on.setChecked(True)
    assert d.phases.isEnabled()
    d.sigma.setValue(0.028)
    d.gas.setCurrentText("nitrogen")
    v = d.result()
    assert (v.liquid, v.gas, v.surface_tension) == ("water-liquid", "nitrogen", 0.028)
    d.gas.setCurrentText("water-liquid")
    assert "different" in d.problem()
    m.models.energy = True
    assert "Energy" in d.problem()


def test_boundary_dialog_multiphase_tab(app):
    from foamstudio.ui.dialogs.setup_dialogs import BoundaryDialog
    m = injector()
    v = m.models.vof
    d = BoundaryDialog(m.boundary("inlet"), False, m.models.viscous, vof=v)
    d.vfrac.setValue(0.25)
    assert d.result().volume_fraction == 0.25
    d = BoundaryDialog(m.boundary("outlet"), False, m.models.viscous, vof=v)
    d.vfrac.setValue(1.0)
    assert d.result().backflow_volume_fraction == 1.0
    v.wall_adhesion = True
    d = BoundaryDialog(m.boundary("wall"), False, m.models.viscous, vof=v)
    d.angle.setValue(35.0)
    assert d.result().contact_angle == 35.0
    assert not hasattr(BoundaryDialog(m.boundary("inlet"), False, m.models.viscous), "vfrac")
