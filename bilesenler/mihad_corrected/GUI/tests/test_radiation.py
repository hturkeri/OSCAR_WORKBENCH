"""Radiation (WSGG, P1): model, case files, start field on restart, dialogs, solver log."""
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from foamstudio.core import radiation
from foamstudio.core.casewriter import CaseWriter
from foamstudio.core.logparse import SolverLogParser
from foamstudio.core.model import BoundaryCondition, CaseModel, CellZone
from foamstudio.core.postfields import available_quantities

PATCHES = (("inlet", "velocity-inlet", "patch"), ("liner", "wall", "wall"),
           ("outlet", "pressure-outlet", "patch"), ("side1", "cyclic", "cyclic"),
           ("mid", "symmetry", "symmetry"))


def make_writer(m, path):
    w = CaseWriter(m, path)
    w._table_loaded = True
    w._table = Mock()
    w._table.species = ["CO2", "H2O", "N2"]
    w._table.names = []
    w._table.summary.return_value = SimpleNamespace(pressure=370000.0)
    w._table.state.side_effect = lambda T, z, zvar, c, label="": {
        "Zmean": z, "Zvar": zvar, "C": c, "ha": 1000.0 * T, "T": T}
    return w


@pytest.fixture
def case(tmp_path):
    m = CaseModel()
    m.models.species, m.models.energy, m.models.radiation = "fgm", True, "wsgg-p1"
    m.general.fgm_solver = "simpleSprayFGMFOAM"
    m.boundaries = [BoundaryCondition(n, z, t) for n, z, t in PATCHES]
    m.boundary("inlet").temperature = 470.0
    m.boundary("outlet").radiation_temperature = 600.0
    liner = m.boundary("liner")
    liner.thermal_condition, liner.wall_temperature = "temperature", 900.0
    liner.internal_emissivity = 0.7
    return m, make_writer(m, tmp_path)


def radiation_messages(w, level):
    return [t for lv, t in radiation.check(w) if lv == level]


def test_model_round_trip_and_old_projects(case):
    m, _ = case
    m.models.wsgg.min_absorption = 0.01
    again = CaseModel.from_dict(json.loads(m.to_json()))
    assert again.models.radiation_on and again.models.wsgg.min_absorption == 0.01
    assert again.boundary("liner").internal_emissivity == 0.7
    old = json.loads(CaseModel().to_json())
    del old["models"]["wsgg"]
    assert not CaseModel.from_dict(old).models.radiation_on


def test_constant_and_system_files(case):
    m, w = case
    p = radiation.properties(m)
    assert (p["radiationModel"], p["absorptionEmissionModel"]) == ("wsggP1", "none")
    b = radiation.boundary_properties(w)
    assert set(b) == {"inlet", "liner", "outlet"}          # not the periodic / symmetry patches
    assert float(b["liner"]["emissivity"]) == float(b["liner"]["absorptivity"]) == 0.7
    c = w.control_dict()
    assert str(c["libs"]).count("libfgmRadiation.dll") == 1
    assert w.fv_solution()["solvers"]["G"]["relTol"] == 0.1
    w.write_constant()
    text = (w.case / "constant" / "radiationProperties").read_text()
    assert "wsggP1" in text and "minAbsorption" in text
    m.models.radiation = "off"
    w.write_constant()
    assert "wsggP1" not in (w.case / "constant" / "radiationProperties").read_text()
    assert "fgmRadiation" not in str(w.control_dict().get("libs"))
    assert "G" not in w.fv_solution()["solvers"] and "G" not in w.field_names()


@pytest.mark.parametrize("solver", radiation.SOLVERS)
def test_supported_solvers(case, solver):
    m, w = case
    m.general.fgm_solver = solver
    if solver == "sprayFGMFoam":
        m.general.time = "transient"
    assert radiation.blockers(w) == [] and w.radiation_on and "G" in w.field_names()


def test_start_field(case):
    m, w = case
    entry = lambda name: radiation.boundary_entry(w, m.boundary(name))  # noqa: E731
    assert entry("inlet")["Trad"] == "uniform 470"          # 0 = flow temperature
    assert entry("outlet")["Trad"] == "uniform 600"
    assert entry("liner")["type"] == "MarshakRadiation"
    assert float(entry("liner")["value"].split()[1]) == pytest.approx(4 * 5.670374e-8 * 900**4)
    m.boundary("liner").internal_emissivity = 0.0           # the solver divides by e otherwise
    assert entry("liner") == {"type": "zeroGradient"}
    text = w.field_text("G")
    assert "[1 0 -3 0 0 0 0]" in text and "cyclic;" in text and "symmetry;" in text


def test_switching_on_during_a_run_creates_the_field(case):
    m, w = case
    t = w.case / "500"
    t.mkdir()
    for name in ("U", "p", "g"):
        (t / name).write_text("x\nboundaryField\n{\n}\n")
    assert radiation.ensure_field(w, "500")
    assert {p.name for p in t.iterdir()} == {"U", "p", "G"}     # g and G clash on Windows
    (t / "G").write_text("solution")
    assert not radiation.ensure_field(w, "500")
    assert (t / "G").read_text() == "solution"
    # decomposed run without radiation: the case has to be reconstructed first
    w.restart_time = "500"
    for i in range(2):
        (w.case / f"processor{i}" / "500").mkdir(parents=True)
    assert radiation.missing_in_processors(w)
    for i in range(2):
        (w.case / f"processor{i}" / "500" / "G").write_text("x")
    assert not radiation.missing_in_processors(w)


def test_options_without_a_field_do_not_block_a_restart(case):
    m, w = case
    before = w.restart_field_signature()
    m.models.wsgg.report = False
    assert w.restart_field_signature() == before
    m.boundary("liner").internal_emissivity = 0.5
    assert w.restart_field_signature() != before


def test_check_case(case):
    m, w = case
    assert radiation_messages(w, "error") == [] and radiation_messages(w, "warning") == []
    w.radiation_lib = False
    assert "libfgmRadiation.dll" in radiation_messages(w, "error")[0]
    w.radiation_lib = True
    m.boundary("liner").thermal_condition = "heat-flux"
    assert "liner" in radiation_messages(w, "warning")[0]
    m.boundary("liner").internal_emissivity = 0.0
    assert radiation_messages(w, "warning") == []
    m.boundary("liner").internal_emissivity = 1.5
    m.models.wsgg.min_absorption = 0.0
    assert len(radiation_messages(w, "error")) == 2


def test_unsupported_cases_are_refused_and_written_without_radiation(case):
    m, w = case
    w._table.species = ["H2O"]
    assert "CO2" in radiation.blockers(w)[0]
    m.general.fgm_solver = "reactingFGMFoam"                # has no radiation term
    assert "reactingFGMFoam" in radiation.blockers(w)[0] and not w.radiation_on
    m.general.fgm_solver = "auto"
    m.cell_zones = [CellZone("gas", region="gas"), CellZone("metal", region="metal", kind="solid")]
    assert "CHT" in radiation.blockers(w)[0] and not w.radiation_on
    m.cell_zones = [CellZone()]
    m.models.species = "off"
    assert "FGM" in radiation.blockers(w)[0] and not w.radiation_on


def test_solver_log_and_post_processing():
    parser = SolverLogParser()
    lines = ["Time = 1"] + [f"GAMG:  Solving for wsggG{i}, Initial residual = {r}, "
                            "Final residual = 1e-9, No Iterations 3"
                            for i, r in enumerate((1e-6, 3e-4, 2e-4, 1e-5))]
    events = [e for line in lines + ["ExecutionTime = 1 s  ClockTime = 1 s"]
              for e in parser.feed(line)]
    assert events[0][1].residuals == {"p1": 3e-4}
    keys = {q[1] for q in available_quantities({"G", "qr", "a", "Zseg"})}
    assert keys == {"incident-radiation", "radiation-heat-flux", "absorption-coef", "fseg-rad"}


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_radiation_dialog(app, case):
    from foamstudio.ui.dialogs.radiation_dialog import RadiationDialog
    m, w = case
    m.models.radiation = "off"
    d = RadiationDialog(w)
    assert not d.options.isEnabled() and d.result()[0] == "off"
    d.on.setChecked(True)
    d.min_absorption.setValue(0.005)
    d.report.setChecked(False)
    assert d.problem() == ""
    kind, options = d.result()
    assert (kind, options.min_absorption, options.report) == ("wsgg-p1", 0.005, False)
    m.models.species = "off"
    assert "FGM" in d.problem()


def test_boundary_dialog_radiation_tab(app, case):
    from foamstudio.ui.dialogs.setup_dialogs import BoundaryDialog
    m, _ = case
    d = BoundaryDialog(m.boundary("liner"), True, m.models.viscous, fgm=True, radiation=True)
    d.remis.setValue(0.4)
    assert d.result().internal_emissivity == 0.4 and not hasattr(d, "rtemp")
    d = BoundaryDialog(m.boundary("outlet"), True, m.models.viscous, fgm=True, radiation=True)
    d.rtemp.setValue(350.0)
    assert d.result().radiation_temperature == 350.0
    BoundaryDialog(m.boundary("mid"), True, m.models.viscous, fgm=True, radiation=True).result()
    d = BoundaryDialog(m.boundary("liner"), True, m.models.viscous, fgm=True)
    assert not hasattr(d, "remis") and d.result().internal_emissivity == 0.7


def test_main_window_radiation_command(app, case, monkeypatch):
    pytest.importorskip("pyvista")
    pytest.importorskip("pyqtgraph")
    from foamstudio.ui.dialogs.radiation_dialog import RadiationDialog
    from foamstudio.ui.mainwindow import MainWindow
    from foamstudio.ui.outline import OutlineView
    m, w = case
    wsgg = m.models.wsgg
    m.models.radiation = "off"
    monkeypatch.setattr(RadiationDialog, "exec", lambda self: 1)
    monkeypatch.setattr(RadiationDialog, "result", lambda self: ("wsgg-p1", wsgg))
    w.radiation_lib = False
    win = Mock(model=m, writer=lambda: w, case_dir=None)
    monkeypatch.setattr(RadiationDialog, "__init__", lambda self, writer, parent: None)
    MainWindow.edit_radiation(win)
    assert m.models.radiation_on
    assert "libfgmRadiation" in win.console.error.call_args[0][0]
    win.set_dirty.assert_called_once()
    files = []
    MainWindow._preview_files(win, w, files)
    assert {"constant/radiationProperties", "constant/boundaryRadiationProperties"} <= \
        {name for name, _ in files}
    outline = OutlineView()
    outline.refresh(m)
    assert "WSGG" in outline.items["radiation"].text(0)
