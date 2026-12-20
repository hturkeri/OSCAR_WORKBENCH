"""Preflight mirrors the single-pressure comparison at prescribed static values."""
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

import numpy as np

from foamstudio.core.casewriter import CaseWriter
from foamstudio.core.fgmtable import TableError
from foamstudio.core.model import BoundaryCondition, CaseModel


class PressurePreflightTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        m = self.m = CaseModel()
        m.models.species = "fgm"
        m.models.energy = True
        m.general.time = "transient"
        m.general.fgm_solver = "reactingFGMFoam"
        m.general.operating_pressure = 101325
        self.out = BoundaryCondition("exhaust", "pressure-outlet")
        m.boundaries = [self.out]
        self.w = CaseWriter(m, self.path)
        self.w._table_loaded = True
        self.w._table = Mock()
        self.w._table.names = []
        self.w._table.summary.return_value = SimpleNamespace(pressure=101325.)

    def test_absolute_static_pressure_and_sign(self):
        for gauge in (0, 5000, -5000):
            self.out.gauge_pressure = gauge
            self.assertEqual(self.w.fgm_pressure_warnings(), [])
        for gauge in (6000, -6000):
            self.out.gauge_pressure = gauge
            original = self.m.to_json()
            expected = self.w.fgm_pressure_warnings()
            self.assertEqual(len(expected), 1)
            self.assertIn("Outlet exhaust", expected[0])
            self.assertIn(str(101325 + gauge), expected[0])
            self.assertIn(("warning", expected[0]), self.w.check_fgm())
            self.assertEqual(self.m.to_json(), original)

    def test_restart_ignores_initial_and_total_pressure_is_not_static(self):
        self.out.zone_type = "pressure-inlet"
        self.out.gauge_pressure = 50000
        self.m.init.gauge_pressure = -6000
        initial = self.w.fgm_pressure_warnings()
        self.assertEqual(len(initial), 2)
        self.assertIn("Initialization", initial[0])
        self.assertIn("initial patch value only", initial[1])
        self.assertEqual(self.w.fgm_pressure_warnings(include_initial=False), [])

    def test_configured_tolerance_and_equality(self):
        self.m.models.fgm.pressure_tolerance = .125
        self.w._table.summary.return_value.pressure = 100000
        self.m.general.operating_pressure = 100000
        self.out.gauge_pressure = 12500
        self.assertEqual(self.w.fgm_pressure_warnings(), [])
        self.out.gauge_pressure += 1
        self.assertEqual(len(self.w.fgm_pressure_warnings()), 1)
        self.m.models.fgm.pressure_tolerance = 0
        self.out.gauge_pressure = 1
        self.assertEqual(len(self.w.fgm_pressure_warnings()), 1)

    def test_invalid_inputs_and_other_models(self):
        for g in (-101325, float("inf"), float("nan")):
            self.out.gauge_pressure = g
            self.assertIn("invalid absolute", self.w.fgm_pressure_warnings()[0])
        for t in (-.05, float("nan")):
            self.m.models.fgm.pressure_tolerance = t
            self.assertIn("relativePressureTolerance", self.w.fgm_pressure_warnings()[0])
        self.m.models.species = "off"
        self.assertEqual(self.w.fgm_pressure_warnings(), [])

    def test_invalid_selected_pdf_cannot_fall_back_to_an_older_table(self):
        old, selected = self.path/"constant", self.path/"selected"
        self.m.models.fgm.pdf_dir = "selected"
        for path, grid in ((old, [0, 1]), (selected, [0, .5])):
            path.mkdir()
            np.savez(path/"table.npz", Zmean=[0, 1], Zseg=grid, c=[0, 1], eta=[0, 1],
                     values=np.ones((2, 2, 2, 2, 1)), columns=["T_K"])
            (path/"metadata.json").write_text("{}")
        w = CaseWriter(self.m, self.path)
        with self.assertRaisesRegex(TableError, "Zseg"):
            w.require_table()
        self.assertTrue(any(lv == "error" and "Zseg" in text for lv, text in w.check_fgm()))
        (selected/"metadata.json").unlink()
        with self.assertRaisesRegex(TableError, "Incomplete PDF"):
            CaseWriter(self.m, self.path).require_table()

    def test_fixed_temperature_wall_checked_at_initial_composition(self):
        self.out.zone_type = "wall"
        self.out.thermal_condition = "temperature"
        self.out.wall_temperature = 900
        self.m.init.mixture_fraction = .25
        self.w.table.state.side_effect = TableError("outside wall temperature range")
        self.assertIn(("error", "outside wall temperature range"), self.w.check_fgm())
        self.w.table.state.assert_called_once_with(900, .25, self.m.init.mixture_variance,
                                                    self.m.init.progress, self.out.name)
