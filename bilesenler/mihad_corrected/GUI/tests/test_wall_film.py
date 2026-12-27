"""Wall film of the spray (core/wallfilm.py): solver input and Check Case."""
import os
import tempfile
import unittest
from pathlib import Path

from foamstudio.core import wallfilm
from foamstudio.core.casewriter import CaseWriter
from foamstudio.core.model import BoundaryCondition, CaseModel


def model():
    m = CaseModel()
    m.boundaries = [BoundaryCondition("liner", mesh_type="wall"),
                    BoundaryCondition("tip.1", mesh_type="wall", thermal_condition="temperature",
                                      wall_temperature=450.0),
                    BoundaryCondition("dome", mesh_type="wall"),
                    BoundaryCondition("outlet", zone_type="pressure-outlet")]
    m.models.dpm.wall_interactions = {"liner": {"type": "wall-film"}, "tip.1": {"type": "wall-film"}}
    return m


class WallFilmTests(unittest.TestCase):
    def sub(self, m):
        with tempfile.TemporaryDirectory() as folder:
            return CaseWriter(m, Path(folder)).spray_cloud_properties()["subModels"]

    def test_solver_input(self):
        sub = self.sub(model())
        self.assertEqual(sub["surfaceFilmModel"], "fgmWallFilm")
        patches = str(sub["fgmWallFilmCoeffs"]["patches"])
        self.assertIn('"liner" { wallTemperature adiabatic; }', patches)
        self.assertIn('"tip\\.1" { wallTemperature 450; }', patches)
        self.assertNotIn("dome", patches)
        local = str(sub["localInteractionCoeffs"]["patches"])
        self.assertIn('"liner" { type stick; }', local)
        self.assertIn('"dome" { type rebound;', local)

    def test_without_film_nothing_changes(self):
        m = model()
        m.models.dpm.wall_interactions = {}
        sub = self.sub(m)
        self.assertEqual(sub["surfaceFilmModel"], "none")
        self.assertNotIn("fgmWallFilmCoeffs", sub)

    def test_opening_is_refused(self):
        m = model()
        m.models.dpm.wall_interactions["outlet"] = {"type": "wall-film"}
        with self.assertRaises(ValueError):
            self.sub(m)

    def test_check_case(self):
        m = model()

        class Writer:
            spray, steady, unsteady_particles = True, True, False
        w = Writer()
        w.m = m
        self.assertTrue(any(k == "error" and "Unsteady" in t for k, t in wallfilm.check(w)))
        w.unsteady_particles = True
        self.assertEqual(wallfilm.check(w), [])
        m.models.dpm.film_time_scale = 0.5
        self.assertEqual([k for k, _ in wallfilm.check(w)], ["error"])

    def test_saved_settings(self):
        m = model()
        m.models.dpm.film_max_splash = 0.6
        with tempfile.TemporaryDirectory() as folder:
            m.save(Path(folder))
            dpm = CaseModel.load(Path(folder)).models.dpm
        self.assertEqual(dpm.film_max_splash, 0.6)
        self.assertEqual(dpm.wall_interactions["liner"]["type"], "wall-film")

    def test_zone_dialog(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        try:
            from PySide6.QtWidgets import QApplication
        except ImportError:
            self.skipTest("PySide6 not installed")
        self.app = QApplication.instance() or QApplication([])
        from foamstudio.ui.dialogs.setup_dialogs import BoundaryDialog
        from foamstudio.ui.dialogs.fgm_dialogs import DiscretePhaseDialog
        m = model()
        for zone, enabled in ((m.boundaries[0], True), (m.boundaries[3], False)):
            dlg = self.dialog(BoundaryDialog, zone, m)
            i = dlg.dpm_type.findData("wall-film")
            self.assertEqual(dlg.dpm_type.model().item(i).isEnabled(), enabled)
            if enabled:
                self.assertEqual(dlg.dpm_result()["type"], "wall-film")
        m.models.dpm.unsteady_tracking = True

        class Window:
            def writer(self):
                return CaseWriter(m, Path("."))
        dlg = DiscretePhaseDialog(m.models.dpm, Window())
        dlg.film_splash.setChecked(False)
        dlg.film_scale.setText("20")
        new = dlg.result()
        self.assertEqual((new.film_splash, new.film_time_scale), (False, 20.0))

    @staticmethod
    def dialog(cls, zone, m):
        return cls(zone, True, m.models.viscous, fgm=True, dpm=m.models.dpm)


if __name__ == "__main__":
    unittest.main()
