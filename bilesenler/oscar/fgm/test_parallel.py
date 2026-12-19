import os
from pathlib import Path
import tempfile
import unittest
import numpy as np
from fgm import Config, _flame_job, stream_enthalpies, defect_grid
import time
from parallel_utils import completed_map, ordered_map, worker_count


def fail_job(value):
    raise RuntimeError('worker failure')


def sleep_job(seconds):
    time.sleep(seconds)
    return seconds


class ParallelTests(unittest.TestCase):
    def test_limits_and_failure(self):
        for value in (0, -1, True, 1.5):
            with self.assertRaises(ValueError):
                worker_count(value, 2)
        self.assertEqual(worker_count(10000, 2), min(2, os.cpu_count() or 1))
        before = os.environ.get('OMP_NUM_THREADS')
        with self.assertRaisesRegex(RuntimeError, 'worker failure'):
            list(ordered_map(fail_job, [1, 2], 2))
        self.assertEqual(before, os.environ.get('OMP_NUM_THREADS'))

    def test_completed_map_does_not_wait_behind_slow_job(self):
        jobs = [1.5, 0., 0., 0.]
        self.assertEqual(list(ordered_map(sleep_job, jobs, 2)), jobs)
        done = list(completed_map(sleep_job, jobs, 2))
        self.assertEqual(sorted(done), sorted(jobs))
        self.assertEqual(done[-1], 1.5)
        before = os.environ.get('OMP_NUM_THREADS')
        with self.assertRaisesRegex(RuntimeError, 'worker failure'):
            list(completed_map(fail_job, [1, 2], 2))
        self.assertEqual(before, os.environ.get('OMP_NUM_THREADS'))

    def test_cantera_process_isolation(self):
        import cantera as ct
        cfg = Config(flame_type='counterflow-premixed', c_count=3, defect_number=3)
        gas = ct.Solution(cfg.mechanism)
        hf, ho = stream_enthalpies(gas, cfg)
        weights = {gas.species_index('CO2'): 1., gas.species_index('H2O'): 1.}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            serial, parallel = root/'serial', root/'parallel'
            serial.mkdir(); parallel.mkdir()
            def jobs(out):
                return [(cfg, i, z, weights, hf, ho, np.linspace(0,1,3),
                         defect_grid(3), out) for i,z in enumerate((0.,1.))]
            reference = [_flame_job(j) for j in jobs(serial)]
            actual = list(ordered_map(_flame_job, jobs(parallel), 2))
            for a,b in zip(reference, actual):
                self.assertIsNotNone(a[1], a[3])
                self.assertIsNotNone(b[1], b[3])
                np.testing.assert_allclose(a[1], b[1], rtol=1e-12, atol=1e-10)
                self.assertTrue((parallel/f'flame_z{b[0]:03d}_adiabatic.yaml').exists())


if __name__ == '__main__':
    unittest.main()
