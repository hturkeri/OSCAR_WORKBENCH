"""Parallel completion must never enqueue reconstruction."""
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from foamstudio.ui.mainwindow import MainWindow

class ParallelJobsTests(unittest.TestCase):
    def test_solver_is_final_job_and_finishes_on_success_stop_or_failure(self):
        done = Mock()
        window = SimpleNamespace(
            inst=SimpleNamespace(exe=lambda name: Path(name + '.exe'),
                                 mpi_bin=Path('mpi/bin'), environment=lambda: {}),
            case_dir=Path('.'), console=SimpleNamespace(write=Mock()),
            _solver_done=done)
        writer = SimpleNamespace(solver='simpleSprayFGMFOAM', restart_time=None,
                                 region_args=lambda: [])
        jobs = MainWindow._parallel_solver_jobs(window, writer, 4)
        self.assertEqual([j.app for j in jobs], ['decomposePar', writer.solver])
        jobs[0].on_done(0)
        done.assert_not_called()
        for code in (0, 1, -1):
            jobs[-1].on_done(code)
            done.assert_called_with(code, writer.solver)
        writer.restart_time = '0.01'
        resumed = MainWindow._parallel_solver_jobs(window, writer, 4)
        self.assertEqual([j.app for j in resumed], [writer.solver])
        jobs[0].on_done(2)
        done.assert_called_with(2, 'decomposePar')

if __name__ == '__main__':
    unittest.main()
