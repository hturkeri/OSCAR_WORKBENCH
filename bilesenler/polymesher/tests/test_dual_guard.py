"""Dual safety net (WP3, buildDual DualGuard): a reflex edge split whose piece is degenerate is refused.

run/accept/mikro_kose (WP5 case: a cut of the gen5 geometry whose surface mesh carries one cap triangle) without layers
and without surface cleanup builds a 2-face cell and a negative volume in v33 at the cap.  With the guard the splits at
the cap are refused: no negative volume, no cell with fewer than 4 faces, no duplicate face (cift_yuz).  The guard
switched off with the test hook (PM_TEST_HOOKS=1 PM_DUAL_GUARD=0) gives the old result back.  Needs ./polyMesher
(or PM_BACKEND) and run/accept/mikro_kose.step + mikro_kose_bl_yok.cfg; skipped otherwise."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

import numpy as np

REPO = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, REPO)
from pmgui import meshio_poly as mp  # noqa: E402

BACKEND = os.environ.get("PM_BACKEND", os.path.join(REPO, "polyMesher"))
ACC = os.path.join(REPO, "run", "accept")
STEP = os.path.join(ACC, "mikro_kose.step")
CFG = os.path.join(ACC, "mikro_kose_bl_yok.cfg")


def run_case(env_extra, threads="2"):
    d = tempfile.mkdtemp(prefix="pm_dualguard_")
    try:
        shutil.copy(STEP, d)
        # v33.1: surface cleanup (default first) would remove the cap before the dual sees it; the guard is the safety net
        # for what the cleanup misses, so the case runs with surfaceCleanup off
        with open(os.path.join(d, os.path.basename(CFG)), "w") as f:
            f.write(open(CFG).read().rstrip("\n") + "\nsurfaceCleanup off\n")
        env = dict(os.environ, PM_THREADS=threads, OMP_NUM_THREADS=threads, **env_extra)
        p = subprocess.run([BACKEND, os.path.basename(CFG)], cwd=d, capture_output=True, text=True, timeout=600, env=env)
        out = [ln.split()[-1] for ln in open(CFG) if ln.startswith("output ")][0]
        m = mp.read_openfoam_polymesh(os.path.join(d, out))
        files = {}
        pdir = os.path.join(d, out, "constant", "polyMesh")
        for f in sorted(os.listdir(pdir)):
            files[f] = open(os.path.join(pdir, f), "rb").read()
        return p.stdout, m, files
    finally:
        shutil.rmtree(d, ignore_errors=True)


def faces_per_cell(m):
    n = np.zeros(m.n_cells, int)
    np.add.at(n, np.asarray(m.owner), 1)
    np.add.at(n, np.asarray(m.neighbour), 1)
    return n


@unittest.skipUnless(os.path.isfile(BACKEND) and os.path.isfile(STEP) and os.path.isfile(CFG),
                     "needs ./polyMesher (or PM_BACKEND) and run/accept/mikro_kose.step / mikro_kose_bl_yok.cfg (WP5)")
class DualGuard(unittest.TestCase):
    def test_cap_split_refused(self):
        log, m, _ = run_case({})
        self.assertRegex(log, r"\[DUAL\] reflex splits refused \(degenerate piece\): [1-9]")
        self.assertIn("negative volumes 0", log)
        self.assertIn("[TOPOCHECK] cift_yuz=0", log)
        self.assertGreaterEqual(int(faces_per_cell(m).min()), 4)

    def test_guard_off_is_v33(self):
        log, m, _ = run_case({"PM_TEST_HOOKS": "1", "PM_DUAL_GUARD": "0"})
        self.assertNotIn("reflex splits refused", log)
        self.assertRegex(log, r"negative volumes [1-9]")
        self.assertRegex(log, r"\[TOPOCHECK\] cift_yuz=[1-9]")
        self.assertLess(int(faces_per_cell(m).min()), 4)

    def test_threads_identical(self):
        _, _, f1 = run_case({}, "1")
        _, _, f2 = run_case({}, "2")
        self.assertEqual(f1, f2)


if __name__ == "__main__":
    unittest.main()
