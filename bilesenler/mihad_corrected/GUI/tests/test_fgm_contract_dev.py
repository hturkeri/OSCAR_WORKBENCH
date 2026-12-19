"""Solver input and temperature inversion checks without an OpenFOAM process."""
from pathlib import Path
import tempfile
import unittest

import numpy as np

from foamstudio.core import fgmlink
from foamstudio.core.fgmtable import FGMTable, TableError
from foamstudio.core.model import FGMModel


class FgmContractTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "table.npz"

    def table(self, g=(0, 1), temperatures=(300, 500, 700), h=(0, 2e5, 4e5)):
        values = np.empty((2, len(g), 2, 3, 2))
        values[..., 0] = temperatures
        values[..., 1] = h
        np.savez(self.path, Zmean=[0, 1], Zseg=g, c=[0, 1], eta=[-1, 0, 1],
                 columns=["T_K", "h_J_kg"], values=values)
        return FGMTable(self.path)

    def test_generation_and_import_require_the_same_solver_grid(self):
        for g in ([], [0], [0, .5], [.1, 1], [0, 0, 1], [0, .7, .6, 1],
                  [0, np.nan, 1], [0, np.inf, 1], [0, 1.1]):
            with self.subTest(g=g):
                model = FGMModel(segregations=",".join(map(str, g)))
                self.assertIn("Zseg", " ".join(fgmlink.validate(model, 101325)))
                with self.assertRaisesRegex(TableError, "Zseg"):
                    self.table(g)
        for g in ([0, 1], [0, .3, .8, 1]):
            model = FGMModel(segregations=", ".join(map(str, g)))
            self.assertEqual(fgmlink.validate(model, 101325), [])
            np.testing.assert_array_equal(self.table(g).axes[1], g)

    def test_reject_fold_even_if_first_interval_covers_target(self):
        table = self.table(temperatures=(300, 500, 400))
        with self.assertRaisesRegex(TableError, "nonmonotone"):
            table.enthalpy(450, .5)

    def test_plateau_and_first_matching_interval(self):
        table = self.table(temperatures=(300, 300, 700), h=(0, 0, 4e5))
        self.assertEqual(table.enthalpy(300, 0), 0)
        self.assertEqual(table.enthalpy(300 + 5e-7, 0), 0)
        self.assertAlmostEqual(table.enthalpy(500, .5, .125, .5), 2e5)
        self.assertEqual(table.enthalpy(700, 1), 4e5)
        with self.assertRaises(TableError):
            table.enthalpy(299, 0)

    def test_enthalpy_inversion_rejects_nonfinite_values(self):
        with self.assertRaises(TableError):
            self.table().enthalpy(np.nan, 0)
        with self.assertRaises(TableError):
            self.table(temperatures=(300, 500, np.nan)).enthalpy(450, 0)


if __name__ == "__main__":
    unittest.main()
