"""Regression: cap seeds (capSeed, default with tetAlgorithm hxt) must not enter the CAD curve map of the tet mesh.

The seeds are embedded into the volume as one auxiliary discrete curve (capSeedEmbed: cap node -> seed segments).
Up to v18 the tet extraction collected the 1-D elements of EVERY curve entity, so the seed segments were stored as
"CAD curve edges" (tm.edgeCurve) with a node that is not a surface-mesh node (tmNode -1); the POLY stage then read
res.colOf[-1] (out of bounds; harmless by chance on Linux, a crash of the Windows build on the owner's swirler).
The fix skips the seed curve; an edge of a curve with a non-surface node is skipped and reported by the line
"[TET] UYARI: ... egri kenari yuzey agi dugumu olmayan dugum iceriyor".  This test runs the box with layers and the
HXT mesher, checks that seeds were really placed and that the warning does not appear.

PM_ASAN_BACKEND=<binary built with -fsanitize=address,undefined>: the same case also runs under the sanitizer and
must report nothing (slow: about a minute)."""
import os
import re
import shutil
import subprocess
import tempfile
import unittest

REPO = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
BACKEND = os.path.join(REPO, "polyMesher")
STEP = os.path.join(REPO, "run", "kutu_silindir.step")
CFG = ["geometry g.step", "scale 0.001", "minSize 0.5", "maxSize 2", "layers n 3 growth 1.2 transition 0.272 patches walls",
       "tetAlgorithm hxt", "capSeed on", "output openfoam case"]


def run(binary, env_extra=None):
    d = tempfile.mkdtemp(prefix="pm_capseed_")
    try:
        shutil.copy(STEP, os.path.join(d, "g.step"))
        with open(os.path.join(d, "m.cfg"), "w") as f:
            f.write("\n".join(CFG) + "\n")
        env = dict(os.environ, OMP_NUM_THREADS="2", **(env_extra or {}))
        p = subprocess.run([binary, "m.cfg"], cwd=d, capture_output=True, text=True, timeout=1800, env=env)
        return p.returncode, p.stdout, p.stderr
    finally:
        shutil.rmtree(d, ignore_errors=True)


def check_log(tc, rc, out, err):
    tc.assertEqual(rc, 0, err[-2000:])
    m = re.search(r"^\[CAPTRANS\] tohum sonuc uygulanan=(\d+) .*geri_alindi=(\S+)", out, re.M)
    tc.assertIsNotNone(m, "no [CAPTRANS] tohum sonuc line")
    tc.assertGreater(int(m.group(1)), 0, "no seeds placed: the case does not exercise the seed curve")
    tc.assertEqual(m.group(2), "hayir")
    tc.assertNotIn("[TET] UYARI", out)
    tc.assertIn("[STAGE] POLY end", out)


@unittest.skipUnless(os.path.isfile(BACKEND) and os.path.isfile(STEP), "needs ./polyMesher and run/kutu_silindir.step")
class TestCapSeedCurveNotCad(unittest.TestCase):
    def test_seed_curve_not_in_cad_curves(self):
        check_log(self, *run(BACKEND))

    @unittest.skipUnless(os.environ.get("PM_ASAN_BACKEND"), "PM_ASAN_BACKEND not set")
    def test_sanitizer_clean(self):
        rc, out, err = run(os.environ["PM_ASAN_BACKEND"], {"ASAN_OPTIONS": "detect_leaks=0:halt_on_error=0", "UBSAN_OPTIONS": "print_stacktrace=1"})
        check_log(self, rc, out, err)
        self.assertNotIn("ERROR: AddressSanitizer", err)
        self.assertNotIn("runtime error:", err)


if __name__ == "__main__":
    unittest.main()
