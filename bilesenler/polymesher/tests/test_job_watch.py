"""Live watching of detached backend runs (pmgui.job_watch, CANLI_IZLEME_PLAN §4 / §9 B).

The window hooks of polymesher_gui.MainWindow need vtk; here a small host stands in for the window (same contract:
proc / _job / _out, output fed into BLLog, on_done on the own job's end, display only for jobs of others). The real
window is exercised by tests/pmgui_gercek_izleme.py in a subprocess (skipped without vtk).
Run: QT_QPA_PLATFORM=offscreen QT_API=pyqt5 python -m pytest -q bilesenler/polymesher/tests/test_job_watch.py"""
import importlib.util
import os
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PM = os.path.normpath(os.path.join(HERE, ".."))
ROOT = os.path.normpath(os.path.join(PM, "..", ".."))
FAKE_TOOL = os.path.join(ROOT, "tests", "detjob_fakes", "fake_tool.py")
REAL_SCRIPT = os.path.join(ROOT, "tests", "pmgui_gercek_izleme.py")
sys.path.insert(0, PM)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PyQt5 import QtCore, QtWidgets
    from pmgui import bl_log, detjob, job_watch
    HAVE = os.path.isfile(FAKE_TOOL)
except Exception:  # noqa: BLE001
    HAVE = False

APP = None


def app():
    global APP
    APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    return APP


def pump(cond, timeout=20.0):
    t0 = time.monotonic()
    while not cond():
        if time.monotonic() - t0 > timeout:
            return False
        APP.processEvents()
        time.sleep(0.02)
    APP.processEvents()
    return True


class Host(QtCore.QObject):
    """Stand-in for MainWindow: the same flow as run_backend(detach=True) / _attach_job / _proc_finished."""

    def __init__(self, workdir, fingerprint="fp1"):
        super().__init__()
        self.wd, self.fp = workdir, fingerprint
        self.proc, self._job, self._out, self._bl_log = None, None, "", None
        self.done_calls, self.presented, self.lines_seen = [], [], 0
        self.status = "todo"
        self.scanner = job_watch.JobScanner(lambda: (self.wd, None), lambda: self.proc is None, self, interval=1500)
        self.scanner.jobFound.connect(self.attach)

    def start(self, delay=0.25, fail=False, owner=job_watch.GUI_APP):
        cfg = os.path.join(self.wd, "mesh.cfg")
        with open(cfg, "w") as f:
            f.write("output openfoam .pm_stage/foamCase\n")
        args = [FAKE_TOOL, "--mesh", "mesh.cfg", "--delay", str(delay)] + (["--fail"] if fail else [])
        steps = job_watch.build_steps(sys.executable, args, self.wd, os.path.join(self.wd, job_watch.LOG_NAME))
        job = detjob.start_chain(self.wd, steps, tool="polymesher", title="Hacim Ağını Üret", owner={"app": owner},
                                 meta={"role": "volume", "task": 6, "label": "Hacim Ağını Üret",
                                       "fingerprint": self.fp, "stage": ".pm_stage"})
        if owner == job_watch.GUI_APP:
            self._watch(job, True)
        return job

    def attach(self, job, own):
        self._watch(job, own)

    def _watch(self, job, own):
        self._out, self._bl_log = "", bl_log.BLLog()
        self._job = {"job_id": job.job_id, "own": own, "role": (job.meta or {}).get("role"),
                     "fingerprint": (job.meta or {}).get("fingerprint", "")}
        self.proc = job_watch.DetachedProc(job, self)
        self.proc.readyReadStandardOutput.connect(self._output)
        self.proc.finished.connect(self._finished)
        self.scanner.mark_seen(job.job_id)

    def _output(self):
        text = bytes(self.proc.readAllStandardOutput()).decode(errors="replace")
        self._out += text
        self._bl_log.feed(text)
        self.lines_seen += len(text.splitlines())

    def _finished(self, code, info):
        self._output()
        self.proc.deleteLater()
        self.proc = None
        job, self._job = self._job, None
        self._bl_log.finish(cancelled=info.state == "cancelled")
        ok = code == 0 and "RESULT:" in self._out
        if job["own"]:
            if info.state != "cancelled":
                self.done_calls.append((job["role"], ok, self._out))
                self.status = "done" if ok else "failed"
                if job["fingerprint"] != self.fp:
                    self.status = "stale"
            detjob.mark_collected(info, job_watch.GUI_APP)
        else:
            self.presented.append((ok, self._out, dict(info.watch)))

    def detach(self):
        self.proc.detach()
        self.proc.deleteLater()
        self.proc = None


@unittest.skipUnless(HAVE, "PyQt5 / pmgui.detjob / tests/detjob_fakes yok")
class JobWatchTest(unittest.TestCase):
    def setUp(self):
        app()
        self.tmp = tempfile.TemporaryDirectory(prefix="pm_jobwatch_")
        self.wd = os.path.join(self.tmp.name, "çalışma")  # non-ASCII path
        os.makedirs(self.wd)
        os.environ.pop(job_watch.WATCH_ENV, None)

    def tearDown(self):
        for info in [detjob.latest(self.wd)]:
            if info is not None and info.active():
                detjob.cancel(info, force=True)
                detjob.wait(info, timeout=10)
        os.environ.pop(job_watch.WATCH_ENV, None)
        self.tmp.cleanup()

    def test_own_job_detach_and_reattach(self):
        h1 = Host(self.wd)
        job = h1.start(delay=0.3)
        self.assertTrue(pump(lambda: "[2]" in h1._out, 15), h1._out)
        self.assertTrue(h1._bl_log.has_stages)
        h1.detach()
        self.assertTrue(detjob.get(job.job_dir).active())
        self.assertTrue(job_watch.stage_in_use(self.wd))
        self.assertFalse((os.path.exists(os.path.join(job.job_dir, "cancel.request"))))
        h2 = Host(self.wd)
        self.assertIsNotNone(h2.scanner.scan())
        self.assertTrue(h2._job["own"])
        self.assertTrue(pump(lambda: h2.proc is None, 30))
        self.assertEqual(len(h2.done_calls), 1)
        role, ok, out = h2.done_calls[0]
        self.assertEqual(role, "volume")
        self.assertTrue(ok, out)
        # history + live: every line of the log once
        with open(os.path.join(self.wd, job_watch.LOG_NAME), encoding="utf-8") as f:
            self.assertEqual(out, f.read())
        self.assertEqual(out.count("[STAGE] S1 begin"), 1)
        self.assertEqual(h2.status, "done")
        self.assertTrue(detjob.get(job.job_dir).collected)
        self.assertFalse(job_watch.stage_in_use(self.wd))
        h3 = Host(self.wd)
        self.assertIsNone(h3.scanner.scan())  # collected: on_done is not called again
        self.assertEqual(job_watch.find_job(self.wd), (None, False))

    def test_own_job_finished_while_closed(self):
        h1 = Host(self.wd, fingerprint="eski")
        job = h1.start(delay=0.02)
        h1.detach()
        self.assertEqual(detjob.wait(job, timeout=30).state, "done")
        self.assertTrue(job_watch.stage_in_use(self.wd))  # not collected yet: the stage belongs to the job
        h2 = Host(self.wd, fingerprint="yeni")
        found = h2.scanner.scan()
        self.assertIsNotNone(found)
        self.assertTrue(found[1])
        self.assertTrue(pump(lambda: h2.proc is None, 15))
        self.assertEqual(len(h2.done_calls), 1)
        self.assertIn("RESULT: mesh valid", h2.done_calls[0][2])
        self.assertEqual(h2.status, "stale")  # settings changed since the job started: "Güncel değil"
        self.assertIsNone(Host(self.wd).scanner.scan())

    def test_external_job_is_only_watched(self):
        h0 = Host(self.wd)
        job = h0.start(delay=0.1, owner="polymesher_mcp")
        self.assertIsNone(h0.proc)
        h = Host(self.wd)
        found = h.scanner.scan()
        self.assertEqual((found[0].job_id, found[1]), (job.job_id, False))
        self.assertTrue(pump(lambda: h.proc is None, 30))
        self.assertEqual(h.done_calls, [])
        self.assertEqual(len(h.presented), 1)
        self.assertTrue(h.presented[0][0])
        self.assertFalse(detjob.get(job.job_dir).collected)
        self.assertIsNone(Host(self.wd).scanner.scan())  # finished jobs of others are not reported again

    def test_watch_env_first(self):
        other = os.path.join(self.tmp.name, "baska")
        os.makedirs(other)
        h0 = Host(other)
        job = h0.start(delay=0.1, owner="mihad")
        os.environ[job_watch.WATCH_ENV] = job.job_dir
        found, own = job_watch.find_job(self.wd, None)
        self.assertEqual(found.job_id, job.job_id)
        self.assertFalse(own)
        self.assertFalse(job_watch.stage_in_use(self.wd))
        self.assertFalse(job_watch.stage_in_use(other))  # not a GUI job
        detjob.wait(job, timeout=30)

    def test_kill_and_detach(self):
        h = Host(self.wd)
        job = h.start(delay=2.0)
        self.assertTrue(pump(lambda: "[1]" in h._out, 15))
        p = h.proc
        p.detach()
        self.assertFalse(os.path.exists(os.path.join(job.job_dir, "cancel.request")))
        self.assertEqual(p.state(), QtCore.QProcess.NotRunning)
        h._watch(job, True)
        h.proc.kill()
        req = detjob.read_json(os.path.join(job.job_dir, "cancel.request"))
        self.assertTrue(req["force"])
        self.assertTrue(pump(lambda: h.proc is None, 15))
        self.assertEqual(detjob.get(job.job_dir).state, "cancelled")
        self.assertEqual(h.done_calls, [])

    def test_wait_for_finished_and_exit_code(self):
        h = Host(self.wd)
        h.start(delay=0.01, fail=True)
        p = h.proc
        self.assertEqual(p.state(), QtCore.QProcess.Running)
        self.assertTrue(p.waitForFinished(20000))
        self.assertIsNone(h.proc)
        self.assertEqual(len(h.done_calls), 1)
        self.assertFalse(h.done_calls[0][1])
        self.assertEqual(h.status, "failed")
        self.assertEqual(job_watch.exit_code(detjob.latest(self.wd)), 1)

    def test_scanner_reports_later_job(self):
        h = Host(self.wd)
        h.scanner.start()
        got = []
        h.scanner.jobFound.connect(lambda j, o: got.append(time.monotonic()))
        pump(lambda: False, 0.5)
        other = Host(self.wd)
        t0 = time.monotonic()
        other.start(delay=0.3, owner="polymesher_mcp")
        self.assertTrue(pump(lambda: bool(got), 5))
        self.assertLessEqual(got[0] - t0, 3.0)
        self.assertTrue(pump(lambda: h.proc is None, 30))
        h.scanner.stop()

    def test_build_steps(self):
        env = dict(os.environ, PM_TEST_X="1")
        st = job_watch.build_steps("/x/polyMesher", ["mesh.cfg"], self.wd, "/x/log", env)[0]
        self.assertEqual(st.argv, ["/x/polyMesher", "mesh.cfg"])
        self.assertEqual((st.cwd, st.log, st.role), (self.wd, "/x/log", "main"))
        self.assertEqual(st.env_set, {"PM_TEST_X": "1"})
        self.assertEqual(job_watch.build_steps("b", [], self.wd, "l")[0].env_set, {})


@unittest.skipUnless(HAVE and importlib.util.find_spec("vtk") is not None and os.path.isfile(REAL_SCRIPT),
                     "vtk yok: gerçek polymesher_gui.MainWindow kurulamıyor")
class RealWindowTest(unittest.TestCase):
    def test_real_window(self):
        env = dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_API="pyqt5")
        env.pop(job_watch.WATCH_ENV, None)
        with tempfile.TemporaryDirectory(prefix="pm_gercek_izleme_") as d:
            r = subprocess.run([sys.executable, "-I", REAL_SCRIPT, d], capture_output=True, text=True, timeout=300,
                               env=env)
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-3000:])
        self.assertIn("TAMAM", r.stdout)


if __name__ == "__main__":
    unittest.main()
