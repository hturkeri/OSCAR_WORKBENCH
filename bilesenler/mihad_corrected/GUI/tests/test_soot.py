"""Soot (Moss-Brookes, fgmSoot): model, controlDict entry, check, dialog, solver log."""
import json
import os
import re
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from foamstudio.core import radiation, soot
from foamstudio.core.casewriter import CaseWriter
from foamstudio.core.logparse import SolverLogParser
from foamstudio.core.model import BoundaryCondition, CaseModel, CellZone, SootModel
from foamstudio.core.postfields import available_quantities


@pytest.fixture
def case(tmp_path):
    m = CaseModel()
    m.models.species, m.models.energy, m.models.soot.enabled = "fgm", True, True
    m.general.fgm_solver = "simpleSprayFGMFOAM"
    m.boundaries = [BoundaryCondition("inlet", "velocity-inlet", "patch"),
                    BoundaryCondition("outlet", "pressure-outlet", "patch")]
    w = CaseWriter(m, tmp_path)
    w._table_loaded = True
    w._table = Mock(species=["C2H2", "OH", "O2", "CO2", "H2O", "N2"], names=[])
    return m, w


def errors(w):
    return [t for level, t in soot.check(w) if level == "error"]


def test_model_round_trip_and_old_projects(case):
    m, _ = case
    m.models.soot.growth_rate = 9000.0
    again = CaseModel.from_dict(json.loads(m.to_json()))
    assert again.models.soot.enabled and again.models.soot.growth_rate == 9000.0
    old = json.loads(CaseModel().to_json())
    del old["models"]["soot"]
    assert not CaseModel.from_dict(old).models.soot.enabled


def test_function_object(case):
    m, w = case
    fo = w.control_dict()["functions"]["soot"]
    assert (fo["type"], fo["pdf"], float(fo["relaxation"])) == ("fgmSoot", "beta", 0.9)
    assert {entry for _, entry in soot.CONSTANTS} <= set(fo)
    source = (Path(__file__).resolve().parents[2]
              / "fgm/openfoam/src/fgmSoot/sootRates.H").read_text()
    assert all(f'"{entry}"' in source for _, entry in soot.CONSTANTS)      # names the solver reads
    m.models.fgm.pdf_model = "three-delta"
    assert soot.function_object(w)["pdf"] == "threeDelta"
    m.general.time = "transient"
    m.general.fgm_solver = "sprayFGMFoam"
    assert float(soot.function_object(w)["relaxation"]) == 1.0
    m.models.soot.enabled = False
    assert "soot" not in w.control_dict()["functions"]


def test_soot_radiates_only_when_both_models_are_on(case):
    m, _ = case
    assert radiation.properties(m)["wsggP1Coeffs"]["soot"] == "yes"
    m.models.soot.radiation = False
    assert "soot" not in radiation.properties(m)["wsggP1Coeffs"]
    m.models.soot.radiation, m.models.soot.enabled = True, False
    assert "soot" not in radiation.properties(m)["wsggP1Coeffs"]


def test_switching_soot_does_not_block_a_restart(case):
    m, w = case
    before = w.restart_field_signature()
    m.models.soot.enabled = False
    assert w.restart_field_signature() == before


def test_check_case(case):
    m, w = case
    assert errors(w) == []
    w.soot_lib = False
    assert "libfgmSoot.dll" in errors(w)[0]
    w.soot_lib = True
    m.models.soot.relaxation = 1.5
    assert "under-relaxation" in errors(w)[0]
    m.models.soot.relaxation = 0.9
    w._table.species = ["OH", "O2"]
    assert "C2H2" in errors(w)[0]


def test_unsupported_cases_are_written_without_soot(case):
    m, w = case
    m.cell_zones = [CellZone("gas", region="gas"), CellZone("metal", region="metal", kind="solid")]
    assert "CHT" in soot.blockers(w)[0] and not w.soot_on
    m.cell_zones = [CellZone()]
    m.models.species = "off"
    assert "FGM" in soot.blockers(w)[0] and not w.soot_on


def test_solver_log_does_not_open_an_extra_iteration():
    # The function object solves after "ExecutionTime" of the iteration.
    parser = SolverLogParser()
    line = "smoothSolver:  Solving for {}, Initial residual = 0.1, Final residual = 1e-3, No Iterations 1"
    for i in (1, 2):
        for text in (f"Time = {i}", line.format("Ux"), "ExecutionTime = 1 s  ClockTime = 1 s",
                     line.format("nSoot"), line.format("Ysoot")):
            parser.feed(text)
    assert parser.iteration == 2


def test_post_processing():
    keys = {q[1] for q in available_quantities({"sootFv", "Ysoot", "sootDiameter"})}
    assert keys == {"soot-volume-fraction", "soot", "soot-diameter"}


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_dialog(app, case):
    from foamstudio.ui.dialogs.soot_dialog import SootDialog
    m, w = case
    m.models.soot = SootModel()
    d = SootDialog(w)
    assert not d.constants.isEnabled() and d.problem() == "" and d.result() == SootModel()
    d.on.setChecked(True)
    d.edits["growth_rate"].setValue(9000.6)
    d.radiation.setChecked(False)
    assert d.problem() == ""
    assert d.result() == SootModel(enabled=True, growth_rate=9000.6, radiation=False)
    d.relaxation.setValue(0.0)
    assert "under-relaxation" in d.problem()
    m.models.species = "off"
    assert "FGM" in d.problem()


def test_main_window_command(app, case, monkeypatch):
    pytest.importorskip("pyvista")
    pytest.importorskip("pyqtgraph")
    from foamstudio.ui.dialogs.soot_dialog import SootDialog
    from foamstudio.ui.mainwindow import MainWindow
    from foamstudio.ui.outline import OutlineView
    m, w = case
    m.models.soot = SootModel()
    w.soot_lib = False
    monkeypatch.setattr(SootDialog, "__init__", lambda self, writer, parent: None)
    monkeypatch.setattr(SootDialog, "exec", lambda self: 1)
    monkeypatch.setattr(SootDialog, "result", lambda self: SootModel(enabled=True))
    win = Mock(model=m, writer=lambda: w)
    MainWindow.edit_soot(win)
    assert m.models.soot.enabled
    assert "libfgmSoot" in win.console.error.call_args[0][0]
    outline = OutlineView()
    outline.refresh(m)
    assert "Moss-Brookes" in outline.items["soot"].text(0)


def test_defaults_match_the_library():
    source = (Path(__file__).resolve().parents[2]
              / "fgm/openfoam/src/fgmSoot/sootRates.H").read_text()
    for attribute, entry in soot.CONSTANTS:
        library = float(re.search(rf'get\("{entry}", ([\d.eE+-]+)\)', source).group(1))
        assert getattr(SootModel(), attribute) == library


def test_pressure_warning(case):
    m, w = case
    warnings = lambda: [t for level, t in soot.check(w) if level == "warning"]
    m.general.operating_pressure = 101325.0
    assert not warnings()
    m.general.operating_pressure = 370000.0
    assert "30.7" in warnings()[0]
    m.models.soot.growth_exponent = 0.4
    assert not warnings()
