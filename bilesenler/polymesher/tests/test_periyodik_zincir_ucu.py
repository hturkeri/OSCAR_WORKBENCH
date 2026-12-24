"""Periodic patches through the POLY / dual step (v33.9): reflex edge chains ending on a periodic patch, point contacts.

tests/data/periyodik/basamakli_sektor (uret.py): 30 deg stepped pipe sector (r 10 -> 20 at x = 20).  The arc x = 20, r = 10
is a 270 deg reflex edge running from one periodic plane to the other; its two chain ends lie on the periodic patches.
Before v33.9 the dual promoted one wall edge at each chain end to a feature edge (choice from the core tets, which are
not periodic): the two sides could promote different edges and pairPeriodicPoints stopped with "periodic patches ...
do not match under the given transformation ... already taken by another point".  v33.9 leaves these chain ends alone
([PERIODIC] zincir_ucu_atlanan=N); PM_TEST_HOOKS=1 PM_PERIODIC_CHAIN_END=1 brings the old promotion back.

Recorded once with the v33.8 binary (unchanged main, OCCT build), 2026-12-16:
  basamakli_sektor.cfg (no layers, minSize 0.5 maxSize 1.2): valid with mesher gmsh and mimesh; also valid at minSize
      0.3 / 0.5 / 0.7 / 1.0 with maxSize 0.5 .. 2 (mimesh minSize 0.3 / 0.5 with maxSize 0.8: MESH INVALID from 6
      degenerate core tets, the same with v33.9 - not a periodic defect).  The tet mesh happened to be symmetric enough.
  basamakli_sektor_bl.cfg (layers, minSize 0.5 maxSize 1.2): mesher mimesh "do not match ... already taken" (v33.9:
      valid); mesher gmsh valid.  With maxSize 1.0 mesher gmsh fails the same way (v33.9: valid).
  The v33.9 binary with the test hook (PM_PERIODIC_CHAIN_END=1) fails basamakli_sektor_bl.cfg with mesher mimesh again.

tests/data/nokta_temasi/iki_kutu (uret.py): two boxes touching in one corner (two coincident surface nodes, not joined by
an edge).  REGIONS names the point ([SURF] cakisik_dugum ... tur=nokta_temasi); with layers 'layerPinchPoint end'
(default) ends the two columns there (reason point-contact), 'layerPinchPoint error' stops with the message.

Needs ./polyMesher (or PM_BACKEND); the mimesh variants need an OCCT build (skipped when 'mesher mimesh' is refused)."""
import os
import re
import shutil
import subprocess
import tempfile
import unittest

REPO = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
BACKEND = os.environ.get("PM_BACKEND", os.path.join(REPO, "polyMesher"))
PER = os.path.join(REPO, "tests", "data", "periyodik")
PIN = os.path.join(REPO, "tests", "data", "nokta_temasi")


def run_case(data_dir, cfg, extra_lines=(), env_extra=None, threads="2"):
    """Runs the case in a temporary directory: (return code, stdout + stderr, {polyMesh file: bytes})."""
    d = tempfile.mkdtemp(prefix="pm_perzincir_")
    try:
        text = open(os.path.join(data_dir, cfg)).read()
        step = re.search(r"^geometry\s+(\S+)", text, re.M).group(1)
        shutil.copy(os.path.join(data_dir, step), d)
        with open(os.path.join(d, "c.cfg"), "w") as f:
            f.write(text.rstrip("\n") + "\n" + "".join(ln + "\n" for ln in extra_lines) + "output openfoam case\n")
        env = dict(os.environ, PM_THREADS=threads, OMP_NUM_THREADS=threads, **(env_extra or {}))
        p = subprocess.run([BACKEND, "c.cfg"], cwd=d, capture_output=True, text=True, timeout=900, env=env)
        files = {}
        pdir = os.path.join(d, "case", "constant", "polyMesh")
        if os.path.isdir(pdir):
            for fn in sorted(f for f in os.listdir(pdir) if os.path.isfile(os.path.join(pdir, f))):
                files[fn] = open(os.path.join(pdir, fn), "rb").read()
        return p.returncode, p.stdout + p.stderr, files
    finally:
        shutil.rmtree(d, ignore_errors=True)


def skipped(log):
    return re.search(r"unknown (mesher|key)|mesher mimesh.*(not|yok)", log) is not None


@unittest.skipUnless(os.path.isfile(BACKEND), "needs ./polyMesher (or PM_BACKEND)")
class PeriodicChainEnd(unittest.TestCase):
    def check_valid(self, rc, log, n_skip_min=2):
        m = re.search(r"\[PERIODIC\] zincir_ucu_atlanan=(\d+)", log)
        self.assertIsNotNone(m, log[-3000:])
        self.assertGreaterEqual(int(m.group(1)), n_skip_min)
        self.assertEqual(rc, 0, log[-3000:])
        self.assertRegex(log, r"(?m)^  periodic per1/per2: .* conformal$")
        self.assertRegex(log, r"(?m)^RESULT: mesh valid")

    def test_no_layers(self):
        for mesher in ("gmsh", "mimesh"):
            with self.subTest(mesher=mesher):
                rc, log, _ = run_case(PER, "basamakli_sektor.cfg", ["mesher " + mesher])
                if mesher == "mimesh" and skipped(log):
                    self.skipTest("no mimesh kernel in this build")
                self.check_valid(rc, log)

    def test_layers(self):
        for mesher in ("gmsh", "mimesh"):
            with self.subTest(mesher=mesher):
                rc, log, _ = run_case(PER, "basamakli_sektor_bl.cfg", ["mesher " + mesher])
                if mesher == "mimesh" and skipped(log):
                    self.skipTest("no mimesh kernel in this build")
                self.check_valid(rc, log)

    def test_threads_identical(self):
        rc1, log1, f1 = run_case(PER, "basamakli_sektor_bl.cfg", threads="1")
        rc4, log4, f4 = run_case(PER, "basamakli_sektor_bl.cfg", threads="4")
        self.assertEqual(rc1, 0, log1[-2000:])
        self.assertEqual(rc4, 0, log4[-2000:])
        self.assertTrue(f1)
        self.assertEqual(f1, f4)

    def test_hook_restores_promotion(self):
        # the old chain-end promotion: no chain end is skipped (the run may then fail; not asserted)
        _, log, _ = run_case(PER, "basamakli_sektor_bl.cfg", env_extra={"PM_TEST_HOOKS": "1", "PM_PERIODIC_CHAIN_END": "1"})
        self.assertRegex(log, r"\[PERIODIC\] zincir_ucu_atlanan=0 ")


@unittest.skipUnless(os.path.isfile(BACKEND), "needs ./polyMesher (or PM_BACKEND)")
class PointContact(unittest.TestCase):
    def test_layers_end_at_contact(self):
        rc, log, _ = run_case(PIN, "iki_kutu_bl.cfg")
        self.assertRegex(log, r"\[SURF\] cakisik_dugum \(10, 10, 10\) tur=nokta_temasi yuzler=")
        self.assertIn("WARNING: [BL] 1 nokta temasi", log)
        self.assertRegex(log, r"reasons \(columns\):.*point-contact 2")
        self.assertEqual(rc, 0, log[-3000:])
        self.assertRegex(log, r"(?m)^RESULT: mesh valid")

    def test_error_mode(self):
        rc, log, files = run_case(PIN, "iki_kutu_bl.cfg", ["layerPinchPoint error"])
        self.assertNotEqual(rc, 0)
        self.assertFalse(files)
        self.assertRegex(log, r"error: .*\(10, 10, 10\) tur=nokta_temasi.*CAD sikisma noktasi")


if __name__ == "__main__":
    unittest.main()
