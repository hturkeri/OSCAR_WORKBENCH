"""NO and CO emission: model, function object, checks, dialog, report, kinetics (needs a compiler)."""
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from foamstudio.core import emissions
from foamstudio.core.casewriter import CaseWriter
from foamstudio.core.model import CaseModel, EmissionsModel
from foamstudio.core.postfields import available_quantities

SPECIES = ["CO2", "H2O", "N2", "O2", "O", "H", "OH", "CO", "CH2", "HCCO"]
REPORT = """# time patch flow[kg/s] fuel[kg/s] EINOx[g/kg] EICO[g/kg] NO[ppm] CO[ppm] O2dry[%]
900 outlet 0.1 0.002 9 9 9 9 9
1000 outlet 0.0867 0.00175 4.5 12.25 70 300 11.5
1000 leak 0.001 1e-05 1 2 3 4 5
1100 outlet 0.08
"""


def make_writer(m, path):
    w = CaseWriter(m, path)
    w._table_loaded = True
    w._table = Mock()
    w._table.species = list(SPECIES)
    w._table.names = []
    w._table.summary.return_value = SimpleNamespace(pressure=370000.0)
    return w


@pytest.fixture
def case(tmp_path):
    m = CaseModel()
    m.models.species, m.models.energy = "fgm", True
    m.models.emissions = EmissionsModel(no=True, co=True)
    m.general.fgm_solver = "simpleSprayFGMFOAM"
    return m, make_writer(m, tmp_path)


def messages(w, level):
    return [t for lv, t in emissions.check(w) if lv == level]


def test_model_round_trip_and_old_projects(case):
    m, _ = case
    m.models.emissions.prompt_rate = "GRI30"
    assert CaseModel.from_dict(json.loads(m.to_json())).models.emissions == \
        EmissionsModel(True, True, "GRI30")
    old = json.loads(m.to_json())
    del old["models"]["emissions"]
    assert not CaseModel.from_dict(old).models.emissions.enabled


def test_function_object(case):
    m, w = case
    m.general.time = "steady"
    fo = w.function_objects()["fgmEmissions"]
    assert (fo["type"], fo["NO"], fo["CO"]) == ("fgmEmissions", "yes", "yes")
    assert "libfgmEmissions" in fo["libs"] and (fo["executeControl"], fo["writeControl"]) == ("onEnd", "writeTime")
    assert list(w.function_objects()).index("fgmEmissions") < list(w.function_objects()).index("writeFinal")
    assert fo["routes"] == {"promptRate": "GRI211"}
    m.models.emissions = EmissionsModel(co=True)
    fo = w.function_objects()["fgmEmissions"]
    assert fo["NO"] == "no" and "routes" not in fo
    m.models.emissions = EmissionsModel()
    assert "fgmEmissions" not in w.function_objects()


def test_transient_solver_solves_every_step(case):
    m, w = case
    m.general.time, m.general.fgm_solver = "transient", "sprayFGMFoam"
    fo = w.function_objects()["fgmEmissions"]
    assert (fo["executeControl"], fo["writeControl"]) == ("timeStep", "writeTime")


def test_setting_does_not_block_a_restart(case):
    m, w = case
    before = w.restart_field_signature()
    m.models.emissions = EmissionsModel()
    assert w.restart_field_signature() == before


def test_checks(case):
    m, w = case
    assert not messages(w, "error") and not messages(w, "warning")
    w.emissions_lib = False
    assert "libfgmEmissions" in messages(w, "error")[0]
    w.emissions_lib = None
    w._table.species = [s for s in SPECIES if s not in ("CH2", "OH")]
    assert "OH" in messages(w, "error")[0] and "prompt" in messages(w, "warning")[0]
    assert "fgmEmissions" not in w.function_objects()
    w._table.species = list(SPECIES)
    m.models.species = "off"
    assert "FGM" in messages(w, "error")[0]


def test_report_reads_the_newest_complete_time(tmp_path):
    folder = tmp_path / "postProcessing" / "fgmEmissions" / "0"
    folder.mkdir(parents=True)
    assert emissions.read_report(tmp_path) == []
    (folder / "fgmEmissions.dat").write_text(REPORT)
    rows = emissions.read_report(tmp_path)
    assert [r["patch"] for r in rows] == ["outlet", "leak"]
    assert (rows[0]["time"], rows[0]["einox"], rows[0]["eico"]) == ("1000", 4.5, 12.25)


def test_fields_in_the_quantity_list():
    names = str(available_quantities({"YNO_emis": 1, "YCO_emis": 1, "p": 1}))
    assert "emis-no" in names and "emis-co" in names and "emis-hcn" not in names


@pytest.fixture(scope="module")
def app():
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_dialog(app, case, tmp_path):
    from foamstudio.ui.dialogs.emissions_dialog import EmissionsDialog
    m, w = case
    m.models.emissions = EmissionsModel()
    d = EmissionsDialog(w, None, tmp_path)
    assert not d.result().enabled and not d.rate.isEnabled() and not hasattr(d, "table")
    d.no.setChecked(True)
    d.rate.setCurrentIndex(1)
    assert d.problem() == "" and d.result() == EmissionsModel(True, False, "GRI30")
    m.models.species = "off"
    assert "FGM" in d.problem() and not m.models.emissions.enabled
    folder = tmp_path / "postProcessing" / "fgmEmissions" / "0"
    folder.mkdir(parents=True)
    (folder / "fgmEmissions.dat").write_text(REPORT)
    d = EmissionsDialog(w, None, tmp_path)
    assert d.table.rowCount() == 2 and d.table.item(0, 1).text() == "4.5"


def test_main_window_command(app, case, monkeypatch):
    pytest.importorskip("pyvista")
    pytest.importorskip("pyqtgraph")
    from foamstudio.ui.dialogs.emissions_dialog import EmissionsDialog
    from foamstudio.ui.mainwindow import MainWindow
    from foamstudio.ui.outline import OutlineView
    m, w = case
    m.models.emissions = EmissionsModel()
    w.emissions_lib = False
    monkeypatch.setattr(EmissionsDialog, "exec", lambda self: 1)
    monkeypatch.setattr(EmissionsDialog, "__init__", lambda self, *a: None)
    monkeypatch.setattr(EmissionsDialog, "result", lambda self: EmissionsModel(no=True))
    win = Mock(model=m, writer=lambda: w, case_dir=None)
    MainWindow.edit_emissions(win)
    assert m.models.emissions.no
    assert "libfgmEmissions" in win.console.error.call_args[0][0]
    win.set_dirty.assert_called_once()
    outline = OutlineView()
    outline.refresh(m)
    assert outline.items["emissions"].text(0) == "Emissions (NOx)"
