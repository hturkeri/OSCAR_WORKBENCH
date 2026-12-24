"""Decomposition / renumbering settings: model defaults, dictionaries, old project files, job queue."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from foamstudio.core import decomposition as D
from foamstudio.core.casewriter import CaseWriter
from foamstudio.core.model import CaseModel


class DecompositionTests(unittest.TestCase):
    def test_factor3(self):
        self.assertEqual(D.factor3(8), (2, 2, 2))
        self.assertEqual(D.factor3(16), (4, 2, 2))
        self.assertEqual(D.factor3(2), (2, 1, 1))
        self.assertEqual(D.factor3(7), (7, 1, 1))

    def test_dict_bodies(self):
        self.assertEqual(D.decompose_par_dict("scotch", 8), {"numberOfSubdomains": 8, "method": "scotch"})
        self.assertEqual(D.decompose_par_dict("bogus", 1)["method"], "scotch")      # unknown -> default; n >= 2
        self.assertEqual(D.decompose_par_dict("bogus", 1)["numberOfSubdomains"], 2)
        h = D.decompose_par_dict("hierarchical", 8, "cellWeights")
        self.assertEqual(str(h["hierarchicalCoeffs"]["n"]), "(2 2 2)")
        self.assertEqual(h["weightField"], "cellWeights")
        self.assertEqual(str(D.decompose_par_dict("simple", 4)["simpleCoeffs"]["n"]), "(4 1 1)")
        self.assertIsNone(D.renumber_mesh_dict("none"))
        self.assertIsNone(D.renumber_mesh_dict(None))
        self.assertTrue(D.renumber_mesh_dict("RCM")["CuthillMcKeeCoeffs"]["reverse"] == "true")

    def test_old_project_file_opens_with_defaults(self):
        d = json.loads(CaseModel().to_json())
        for key in ("decomposition_method", "decomposition_weight_field", "renumber_method"):
            d["run"].pop(key)
        m = CaseModel.from_dict(d)
        self.assertEqual((m.run.decomposition_method, m.run.renumber_method, m.run.decomposition_weight_field),
                         ("scotch", "none", ""))

    def test_write_system(self):
        m = CaseModel()
        m.run.cores = 8
        m.run.decomposition_method = "metis"
        m.run.renumber_method = "RCM"
        with tempfile.TemporaryDirectory() as t:
            CaseWriter(m, Path(t)).write_system()
            txt = (Path(t) / "system" / "decomposeParDict").read_text()
            self.assertIn("method          metis;", txt)
            self.assertNotIn("simple", txt)
            self.assertIn("CuthillMcKee", (Path(t) / "system" / "renumberMeshDict").read_text())
            m.run.renumber_method = "none"
            m.run.cores = 1
            (Path(t) / "system" / "renumberMeshDict").unlink()
            CaseWriter(m, Path(t)).write_system()
            self.assertFalse((Path(t) / "system" / "renumberMeshDict").exists())

    def test_renumber_job_only_for_fresh_decomposition(self):
        from foamstudio.ui.mainwindow import MainWindow
        window = SimpleNamespace(
            inst=SimpleNamespace(exe=lambda n: Path(n + '.exe'), mpi_bin=Path('mpi/bin'), environment=lambda: {},
                                 has_app=lambda n: True),
            case_dir=Path('.'), console=SimpleNamespace(write=Mock()), _solver_done=Mock())
        run = SimpleNamespace(decomposition_method="scotch", renumber_method="RCM")
        w = SimpleNamespace(solver='simpleFoam', restart_time=None, region_args=lambda: [], m=SimpleNamespace(run=run),
                            renumber_after_decompose=lambda: True)
        jobs = MainWindow._parallel_solver_jobs(window, w, 4)
        self.assertEqual([j.app for j in jobs], ['decomposePar', 'renumberMesh', 'simpleFoam'])
        self.assertIn('-parallel', jobs[1].args)
        w.renumber_after_decompose = lambda: False
        self.assertEqual([j.app for j in MainWindow._parallel_solver_jobs(window, w, 4)], ['decomposePar', 'simpleFoam'])


if __name__ == '__main__':
    unittest.main()
