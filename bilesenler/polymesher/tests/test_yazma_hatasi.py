"""Write failures (disk full, file locked, missing folder) are reported, not crashed on, and the GUI tells them apart
from an invalid mesh.

Before: a failing fwrite threw from inside FastOut; the destructor flushed again while the exception unwound, threw a
second time and the process ended with "terminate called after throwing ... write error" (owner's 13.8M-cell run,
Fluent .msh on a full disk).  The GUI then took the non-zero exit for an invalid mesh.  Now the backend prints
"[STAGE] WRITE fail write error: cannot write <file>: <system reason> (<n> bytes written ...)" and exits with 1.

Backend test: the Fluent file is /dev/full (Linux: every write fails with ENOSPC), the OpenFOAM case is written
normally first.  Log tests: pmgui.bl_log.write_failure / write_failure_text."""
import os
import shutil
import subprocess
import tempfile
import unittest

from pmgui import bl_log

REPO = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
BACKEND = os.path.join(REPO, "polyMesher")
STEP = os.path.join(REPO, "run", "kutu_silindir.step")
CFG = ["geometry g.step", "scale 0.001", "minSize 1", "maxSize 4", "output openfoam case", "output fluent /dev/full"]


@unittest.skipUnless(os.path.isfile(BACKEND) and os.path.isfile(STEP) and os.path.exists("/dev/full"), "needs ./polyMesher, the box STEP and /dev/full")
class TestBackendWriteFailure(unittest.TestCase):
    def test_disk_full(self):
        d = tempfile.mkdtemp(prefix="pm_yazma_")
        try:
            shutil.copy(STEP, os.path.join(d, "g.step"))
            with open(os.path.join(d, "m.cfg"), "w") as f:
                f.write("\n".join(CFG) + "\n")
            p = subprocess.run([BACKEND, "m.cfg"], cwd=d, capture_output=True, text=True, timeout=900, env=dict(os.environ, PM_THREADS="2"))
            self.assertEqual(p.returncode, 1, p.stderr[-2000:])
            self.assertNotIn("terminate called", p.stderr)
            self.assertIn("[STAGE] CHECK end", p.stdout)
            self.assertIn("[STAGE] WRITE fail write error: cannot write /dev/full: No space left on device", p.stdout)
            self.assertIn("bytes written to this file before the failure", p.stdout)
            self.assertTrue(os.path.isfile(os.path.join(d, "case", "constant", "polyMesh", "faces")))  # written before the failure
            log = bl_log.BLLog().feed(p.stdout).finish()
            reason = bl_log.write_failure(log)
            self.assertIsNotNone(reason)
            self.assertIn("No space left on device", reason)
            self.assertIn("Disk dolu", bl_log.write_failure_text(reason))
        finally:
            shutil.rmtree(d, ignore_errors=True)


class TestWriteFailureLog(unittest.TestCase):
    def test_write_fail_line(self):
        log = bl_log.BLLog().feed("[STAGE] CHECK begin\n[STAGE] CHECK end 1.0s gecerli=evet\n[STAGE] WRITE begin\n"
                                  "[STAGE] WRITE fail write error: cannot write x.msh: No space left on device (5 bytes written to this file "
                                  "before the failure)\n").finish()
        r = bl_log.write_failure(log)
        self.assertTrue(r.startswith("write error: cannot write x.msh"))
        t = bl_log.write_failure_text(r)
        self.assertIn("YAZILAMADI", t)
        self.assertIn("Disk dolu", t)
        self.assertIn("Önceki geçerli ağ korunuyor", t)

    def test_locked_file_hint(self):
        t = bl_log.write_failure_text("write error: cannot open for writing mesh.msh: Permission denied (0 bytes written ...)")
        self.assertIn("başka bir programda açık", t)

    def test_no_write_failure(self):
        log = bl_log.BLLog().feed("[STAGE] WRITE begin\n[STAGE] WRITE end 1.0s cpu_s=1.0 is_parcacigi=2\n").finish()
        self.assertIsNone(bl_log.write_failure(log))
        log2 = bl_log.BLLog().feed("[STAGE] POLY begin\n[STAGE] POLY fail boom\n").finish()
        self.assertIsNone(bl_log.write_failure(log2))


try:
    if not os.environ.get("DISPLAY"):
        raise ImportError("no X display")
    os.environ.setdefault("POLYMESHER_SETTINGS_DIR", tempfile.mkdtemp(prefix="pm_yazma_settings_"))
    import sys
    sys.path.insert(0, REPO)
    from PyQt5 import QtWidgets
    import polymesher_gui as g
    HAVE_GUI = True
except Exception:  # noqa: BLE001
    HAVE_GUI = False


@unittest.skipUnless(HAVE_GUI, "needs PyQt5, vtk and an X display")
class TestGuiWriteFailure(unittest.TestCase):
    """The main window: a run whose mesh passed CHECK but whose Fluent file could not be written is a write failure,
    not an invalid mesh (owner's 13.8M run: OpenFOAM written, Fluent .msh failed on a full disk; v24 moved the mesh to
    foamCase_invalid and reported it invalid)."""

    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def test_write_failure_is_not_invalid_mesh(self):
        tmp = tempfile.mkdtemp(prefix="pm_yazma_gui_")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        w = g.MainWindow()
        w.errs = []
        w._error = lambda m, *a, **k: w.errs.append(m)
        w._close_without_asking = True
        self.addCleanup(w.close)
        w.state["workdir"] = tmp
        w.state["volume"]["fluent"] = True
        valid = os.path.join(tmp, w.state["volume"]["foamCase"], "constant", "polyMesh")
        os.makedirs(valid)
        with open(os.path.join(valid, "faces"), "w") as f:
            f.write("previous valid mesh")
        staged = w._stage("foamCase", "constant", "polyMesh")
        os.makedirs(staged)
        for n in ("points", "faces", "owner", "neighbour", "boundary"):
            with open(os.path.join(staged, n), "w") as f:
                f.write("new")
        out = ("[STAGE] CHECK begin\n[STAGE] CHECK end 1.0s gecerli=evet\n[STAGE] WRITE begin\n"
               "  wrote OpenFOAM mesh  " + w._stage("foamCase") + "/constant/polyMesh\n"
               "[STAGE] WRITE fail write error: cannot write " + w._stage("fluent.msh") + ": No space left on device "
               "(1048576 bytes written to this file before the failure)\n")
        w._bl_log = None
        w._volume_done(False, out)
        self.assertFalse(os.path.exists(os.path.join(tmp, w.state["volume"]["foamCase"] + "_invalid")))
        with open(os.path.join(valid, "faces")) as f:
            self.assertEqual(f.read(), "previous valid mesh")
        self.assertEqual(w.status[g.T_VOLUME], "failed")
        self.assertEqual(len(w.errs), 1)
        self.assertIn("YAZILAMADI", w.errs[0])
        self.assertIn("No space left on device", w.errs[0])
        self.assertNotIn("geçersiz", w.errs[0].lower())


if __name__ == "__main__":
    unittest.main()
