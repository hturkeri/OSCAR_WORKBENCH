"""v2106 pressure policy, GUI persistence and actual p file values."""
import json, os, re, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QWidget, QTabWidget
from foamstudio.ui.dialogs.fgm_dialogs import SpeciesModelDialog
from foamstudio.core.casewriter import CaseWriter
from foamstudio.core.model import CaseModel, BoundaryCondition


class PressureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.case = Path(tmp.name)
        self.m = m = CaseModel()
        m.models.species = "fgm"
        m.models.energy = True
        m.general.time = "transient"
        m.general.fgm_solver = "reactingFGMFoam"
        m.general.operating_pressure = 101325
        self.out = BoundaryCondition("outside", "pressure-outlet")
        m.boundaries = [self.out]
        self.w = w = CaseWriter(m, self.case)
        # Pressure patch writing also prepares unrelated turbulence data.
        w.nu_ref = Mock(return_value=1.5e-5)
        w._table_loaded = True
        w._table = Mock()
        w._table.summary.return_value = SimpleNamespace(pressure=101325.)

    def test_dialog_and_case_round_trip(self):
        model = self.m.models.fgm
        self.assertFalse(model.enforce_pressure_tolerance)
        container = QWidget()
        tabs = QTabWidget(container)
        ui = SimpleNamespace(f=model, tabs=tabs)
        SpeciesModelDialog._build_premix(ui)
        self.assertFalse(ui.enforce_ptol.isChecked())
        ui.enforce_ptol.setChecked(True)
        model.enforce_pressure_tolerance = ui.enforce_ptol.isChecked()
        self.m.save(self.case)
        self.assertTrue(CaseModel.load(self.case).models.fgm.enforce_pressure_tolerance)
        data = json.loads(self.m.to_json())
        del data["models"]["fgm"]["enforce_pressure_tolerance"]
        self.assertFalse(CaseModel.from_dict(data).models.fgm.enforce_pressure_tolerance)
        container.close()

    def test_written_pressures_and_warnings(self):
        for strict in (False, True):
            self.m.models.fgm.enforce_pressure_tolerance = strict
            props = self.w.fgm_thermophysical_properties()
            self.assertEqual(props["enforcePressureTolerance"], "yes" if strict else "no")
            for part in ("out", "cell"):
                for delta in (0, 5000, 5066.24, 5066.25, 5066.250001, 5066.26, 6000):
                    for sign in (-1, 1):
                        self.m.init.gauge_pressure = sign*delta if part == "cell" else 0
                        self.out.gauge_pressure = sign*delta if part == "out" else 0
                        p = self.case/"p"
                        p.write_text(self.w.field_text("p"))
                        raw = p.read_text()
                        a = float(re.search(r"internalField\s+uniform\s+([^;]+);",raw)[1])
                        b = float(re.search(r"outside\s*\{[^}]*value\s+uniform\s+([^;]+);",raw)[1])
                        actual, other = (a,b) if part == "cell" else (b,a)
                        self.assertEqual(other,101325)
                        self.assertEqual(actual,float(format(101325+sign*delta,".10g")))
                        notes = self.w.fgm_pressure_warnings()
                        self.assertEqual(len(notes),int(not 96258.75<=actual<=106391.25))
                        if notes:
                            self.assertIn("will stop" if strict else "stopping is off",notes[0])

    def test_fractional_reference(self):
        self.m.general.operating_pressure = 100615.725
        self.w.table.summary.return_value.pressure = 100615.725
        for sign in (1,-1):
            self.out.gauge_pressure = sign*5030.78
            self.assertFalse(self.w.fgm_pressure_warnings())
            self.out.gauge_pressure = sign*5030.80
            self.assertTrue(self.w.fgm_pressure_warnings())
