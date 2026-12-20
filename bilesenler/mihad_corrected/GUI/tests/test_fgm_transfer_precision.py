"""FGM transfer precision must be scoped to the field-copying processes."""
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from foamstudio.core import decomposition as D, dictio, detjob
from foamstudio.core.casewriter import CaseWriter
from foamstudio.core.model import CaseModel, BoundaryCondition
from foamstudio.core.runner import FoamRunner
from foamstudio.ui.mainwindow import MainWindow, _transfer_job


class TransferPrecision(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.m = CaseModel()
        self.m.models.species = "fgm"
        self.m.boundaries = [BoundaryCondition("wall")]
        self.m.run.cores = 2
        self.m.run.renumber_method = "RCM"
        self.w = CaseWriter(self.m, Path(tmp.name))
        self.inst = SimpleNamespace(mpi_bin=Path("mpi/bin"), exe=lambda app: Path(app + ".exe"),
            environment=lambda: {"WM_PROJECT_VERSION": "v2106"}, has_app=lambda _: True,
            command=lambda app, args: (app + ".exe", args))
        self.window = SimpleNamespace(case_dir=self.w.case, inst=self.inst, console=Mock(),
            _solver_done=Mock(), writer=lambda: self.w, runner=Mock(),
            require_case=lambda: True, require_foam=lambda: True)

    def test_generated_dictionary_and_parse(self):
        for fmt in ("ascii", "binary"):
            self.m.run.write_format = fmt
            ctrl = self.w.control_dict()
            data = dictio.parse_foam_dict(dictio.foam_file("controlDict", body=ctrl))
            self.assertEqual(data["writePrecision"], "${OSCAR_DECOMPOSE_PRECISION:-8}")
            self.assertEqual(data["writeFormat"], fmt)
            self.assertEqual(data["timePrecision"], "8")
            self.assertEqual(data["runTimeModifiable"], "true")
        self.assertEqual(D.transfer_write_precision(12), "${OSCAR_DECOMPOSE_PRECISION:-12}")
        self.m.models.species = "off"
        self.assertEqual(self.w.control_dict()["writePrecision"], 8)

    def test_parallel_queue_and_detached_steps(self):
        jobs = MainWindow._parallel_solver_jobs(self.window, self.w, 2)
        self.assertEqual([job.app for job in jobs], ["decomposePar", "renumberMesh", self.w.solver])
        runner = SimpleNamespace(inst=self.inst, case=self.w.case, STOP_FILE="stop", STOP_GRACE_S=10)
        for i, job in enumerate(jobs):
            step, _ = FoamRunner._job_step(runner, job, detjob, "main" if i == 2 else "prepare",
                                           self.w.solver)
            if i < 2:
                self.assertEqual(job.env[D.TRANSFER_PRECISION], "17")
                self.assertEqual(job.args[-2:], ["-lib", "libcompressibleTurbulenceModels.dll"])
                self.assertEqual(step.env_set.get(D.TRANSFER_PRECISION, os.getenv(D.TRANSFER_PRECISION)), "17")
            else:
                self.assertNotIn(D.TRANSFER_PRECISION, job.env)
                self.assertNotIn(D.TRANSFER_PRECISION, step.env_set)
                self.assertNotIn("-lib", job.args)
        self.w.restart_time = "0.002"
        restart, = MainWindow._parallel_solver_jobs(self.window, self.w, 2)
        self.assertEqual(restart.app, self.w.solver)
        self.assertNotIn(D.TRANSFER_PRECISION, restart.env)

    def test_menu_time_zero_and_library_scope(self):
        MainWindow.run_utility(self.window, "decomposePar", [])
        menu = self.window.runner.submit.call_args.args[0]
        self.assertEqual(menu.env[D.TRANSFER_PRECISION], "17")
        self.assertIn("libcompressibleTurbulenceModels.dll", menu.args)
        self.m.models.viscous.model = "laminar"
        zero = _transfer_job(self.w, "decomposePar", ["-force", "-time", "0"])
        self.assertEqual(zero.args, ["-force", "-time", "0"])
        self.assertEqual(zero.env[D.TRANSFER_PRECISION], "17")
        self.m.models.viscous.model = "k-epsilon"
        self.m.models.viscous.near_wall = "enhanced"
        self.assertEqual(self.w.transfer_libraries(), [])
        self.m.models.viscous.near_wall = "standard"
        self.m.boundaries.clear()
        self.assertEqual(self.w.transfer_libraries(), [])
        self.m.models.species = "off"
        self.assertIsNone(_transfer_job(self.w, "decomposePar", []).env)

    def test_script_environment_copy(self):
        env = {"FOAM_API": "2106"}
        self.assertEqual(D.transfer_environment(env), {"FOAM_API": "2106", D.TRANSFER_PRECISION: "17"})
        self.assertEqual(env, {"FOAM_API": "2106"})
