"""FoamRunner detached mode (CANLI_IZLEME_PLAN §5.1, §9 C 1/3/4) with the fake OpenFOAM tool."""
import json
import os
import re
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtWidgets import QApplication

from foamstudio.core import detjob
from foamstudio.core.runner import FoamRunner, FoamJob

FAKE = Path(__file__).resolve().parents[4] / "tests" / "detjob_fakes" / "fake_tool.py"
APP = QApplication.instance() or QApplication([])   # widgets tests share the instance
EXEC_RE = re.compile(r"^ExecutionTime = .*")


def spin(cond, timeout=30.0):
    t0 = time.monotonic()
    while not cond():
        if time.monotonic() - t0 > timeout:
            return False
        APP.processEvents()
        time.sleep(0.01)
    return True


class Recorder:
    def __init__(self, runner):
        self.events = []
        self.lines = []
        runner.line.connect(lambda s: (self.lines.append(s), self.events.append(("line", s))))
        runner.job_started.connect(lambda a: self.events.append(("started", a)))
        runner.job_finished.connect(lambda a, c: self.events.append(("finished", a, c)))
        runner.queue_finished.connect(lambda ok: self.events.append(("queue", ok)))
        runner.busy_changed.connect(lambda b: self.events.append(("busy", b)))

    def done(self):
        return any(e[0] == "queue" for e in self.events)

    def norm(self):
        return [("line", EXEC_RE.sub("ExecutionTime", e[1])) if e[0] == "line" else e for e in self.events]


@unittest.skipUnless(FAKE.is_file(), "tests/detjob_fakes/fake_tool.py missing")
class DetachedRunnerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="fs_det_"))
        self.case = self.tmp / "case ğş"          # spaces and Turkish letters in the path
        self.case.mkdir()
        self.runners = []

    def tearDown(self):
        for r in self.runners:
            if r.det_job is not None:
                try:
                    detjob.cancel(r.det_job, force=True)
                    detjob.wait(r.det_job, timeout=10)
                except Exception:
                    pass
                r.detach()
        for d in (self.case / ".detjob").glob("*") if (self.case / ".detjob").is_dir() else []:
            if d.is_dir():
                try:
                    info = detjob.get(d)
                    if info.active():
                        detjob.cancel(info, force=True)
                        detjob.wait(info, timeout=10)
                except Exception:
                    pass
        shutil.rmtree(self.tmp, ignore_errors=True)

    def runner(self):
        r = FoamRunner()
        r.configure(None, self.case)
        self.runners.append(r)
        return r

    def jobs(self, calls, iters=8, delay=0.02, extra=()):
        decomp = FoamJob("decomposePar", [str(FAKE), "--util", "decomposePar", "--delay", "0.01"],
                         program=sys.executable, log_name="log.decomposePar",
                         on_done=lambda c: calls.append(("decomposePar", c)))
        solver = FoamJob("fakeFoam", [str(FAKE), "--solver", "-case", str(self.case), "--iters", str(iters),
                                      "--delay", str(delay), *extra],
                         program=sys.executable, log_name="log.fakeFoam", allow_fail=True,
                         on_done=lambda c: calls.append(("fakeFoam", c)))
        return [decomp, solver]

    # 1 ------------------------------------------------------------------ #
    def test_signal_order_matches_qprocess_mode(self):
        calls_d = []
        for _attempt in range(3):       # reference run (QProcess); retried if its output got lost
            calls_q = []
            rq = self.runner()
            rec_q = Recorder(rq)
            rq.submit(self.jobs(calls_q))
            self.assertTrue(spin(rec_q.done))
            if "End" in rec_q.lines:
                break
        for p in self.case.iterdir():                # fresh case for the detached run
            if p.name[0].isdigit():
                shutil.rmtree(p)
        rd = self.runner()
        rec_d = Recorder(rd)
        info = rd.submit_detached(self.jobs(calls_d), meta={"solver": "fakeFoam", "start_iteration": 0})
        self.assertIsNotNone(info)
        self.assertTrue(rd.busy and rd.detached)
        self.assertTrue(spin(rec_d.done))
        self.assertEqual(rec_d.norm(), rec_q.norm())
        self.assertEqual(calls_d, calls_q)
        self.assertFalse(rd.busy)
        job = detjob.get(info.job_dir)
        self.assertEqual(job.state, "done")
        self.assertTrue(job.collected)                       # processed once
        steps = json.loads((Path(info.job_dir) / "job.json").read_text(encoding="utf-8"))["steps"]
        self.assertEqual([s["role"] for s in steps], ["pre", "main"])
        self.assertTrue(steps[1]["stop_file"].endswith("foamstudio.stop"))
        self.assertEqual(steps[1]["grace_s"], FoamRunner.STOP_GRACE_S)
        self.assertTrue((self.case / "log.fakeFoam").is_file())

    def test_detach_then_reattach_replays_from_start(self):
        calls = []
        r1 = self.runner()
        rec1 = Recorder(r1)
        info = r1.submit_detached(self.jobs(calls, iters=40, delay=0.05), meta={"solver": "fakeFoam"})
        self.assertTrue(spin(lambda: any(l.startswith("Time = 3") for l in rec1.lines)))
        r1.detach()
        self.assertFalse(r1.busy)
        self.assertIn(detjob.get(info.job_dir).state, detjob.ACTIVE)    # the job keeps running
        time.sleep(0.3)
        self.assertFalse(rec1.done())
        r2 = self.runner()
        rec2 = Recorder(r2)
        handled = []
        r2.set_step_handler("main", lambda c: handled.append(("main", c)))
        r2.attach(detjob.get(info.job_dir), from_start=True, collect_by="foamstudio")
        self.assertTrue(r2.replaying)
        self.assertTrue(spin(rec2.done))
        self.assertEqual(calls, [("decomposePar", 0)])    # the detached first window got nothing more
        self.assertEqual(handled, [("main", 0)])
        full = (self.case / "log.fakeFoam").read_text(encoding="utf-8").splitlines()
        got = [l for l in rec2.lines if not l.startswith("> ")]
        self.assertEqual(got[-len(full):], full)          # all solver lines, from the start
        self.assertIn(("started", "decomposePar"), rec2.events)
        self.assertTrue(detjob.get(info.job_dir).collected)
        # once collected, a further attach replays but nobody calls find_active for it
        self.assertIsNone(detjob.find_active(self.case, include_uncollected=True))

    def test_finished_uncollected_job_is_found_once(self):
        calls = []
        r1 = self.runner()
        info = r1.submit_detached(self.jobs(calls, iters=4), meta={"solver": "fakeFoam"})
        r1.detach()
        detjob.wait(info, timeout=30)
        found = detjob.find_active(self.case, parents=1, include_uncollected=True)
        self.assertIsNotNone(found)
        r2 = self.runner()
        rec = Recorder(r2)
        handled = []
        r2.set_step_handler("fakeFoam", lambda c: handled.append(c))
        r2.attach(found, collect_by="foamstudio")
        self.assertTrue(spin(rec.done))
        self.assertEqual(handled, [0])
        self.assertIsNone(detjob.find_active(self.case, parents=1, include_uncollected=True))

    # 3 ------------------------------------------------------------------ #
    def test_request_stop_writes_stop_file_and_solver_exits_zero(self):
        calls = []
        r = self.runner()
        rec = Recorder(r)
        info = r.submit_detached(self.jobs(calls, iters=500, delay=0.05), meta={"solver": "fakeFoam"})
        self.assertTrue(spin(lambda: any(l.startswith("Time = 3") for l in rec.lines)))
        self.assertTrue(r.request_stop())
        self.assertTrue(spin(rec.done, 30))
        self.assertIn(("fakeFoam", 0), calls)
        self.assertTrue(any("foamstudioStop" in l for l in rec.lines))
        self.assertEqual(detjob.get(info.job_dir).state, "cancelled")
        self.assertEqual(r.last_detached.state, "cancelled")

    def test_second_press_kills_the_tree(self):
        calls = []
        r = self.runner()
        rec = Recorder(r)
        info = r.submit_detached(self.jobs(calls, iters=5000, delay=0.05, extra=("--ignore-stop",)),
                                 meta={"solver": "fakeFoam"})
        self.assertTrue(spin(lambda: any(l.startswith("Time = 3") for l in rec.lines)))
        r.request_stop()
        time.sleep(0.6)
        self.assertTrue(r.busy)                               # ignores foamstudio.stop (grace 120 s)
        t0 = time.monotonic()
        r.kill()
        self.assertTrue(spin(rec.done, 15))
        self.assertLess(time.monotonic() - t0, 10)
        job = detjob.get(info.job_dir)
        self.assertEqual(job.state, "cancelled")
        self.assertTrue(job.cancel_force)

    def test_missing_application_reports_like_qprocess(self):
        r = self.runner()
        rec = Recorder(r)
        self.assertIsNone(r.submit_detached([FoamJob("simpleFoam")], meta={"solver": "simpleFoam"}))
        self.assertEqual(rec.events[-1], ("queue", False))
        self.assertFalse(r.busy)
        self.assertFalse((self.case / ".detjob").exists())

    def test_busy_case_raises_jobbusy(self):
        r1 = self.runner()
        r1.submit_detached(self.jobs([], iters=200, delay=0.05), meta={"solver": "fakeFoam"})
        r2 = self.runner()
        with self.assertRaises(detjob.JobBusy):
            r2.submit_detached(self.jobs([], iters=3), meta={"solver": "fakeFoam"})
        r1.kill()

    # 4 ------------------------------------------------------------------ #
    def test_external_engine_job_is_watched_by_phase(self):
        script = self.tmp / "fake_engine.py"
        script.write_text(ENGINE_SCRIPT, encoding="utf-8")
        core = Path(detjob.__file__).parent
        info = detjob.start_custom(
            str(self.tmp), [sys.executable, "-I", str(script), str(core), str(FAKE), str(self.case), "{job_dir}"],
            kind="engine", tool="openfoam", title="Solution (MiHAD)", owner={"app": "mihad"})
        r = self.runner()
        rec = Recorder(r)
        notes, phases = [], []
        r.note.connect(notes.append)
        r.watch_changed.connect(lambda w: phases.append((w.get("phase"), len(rec.lines))))
        found = detjob.find_active(self.case, parents=1)
        self.assertIsNotNone(found)
        self.assertEqual(found.job_id, info.job_id)
        r.attach(found)                                     # external: no collect
        self.assertTrue(spin(rec.done, 60))
        seq = [p for p, _ in phases]
        self.assertEqual([p for i, p in enumerate(seq) if i == 0 or seq[i - 1] != p][:3],
                         ["prepare", "solver", "post"])
        first_solver = next(n for p, n in phases if p == "solver")
        self.assertEqual(first_solver, 0)                   # no solver line before the solver phase
        self.assertTrue(any("vaka hazırlanıyor" in n for n in notes))
        self.assertFalse(any(n.startswith("Time =") for n in notes))
        full = (self.case / "log.fakeFoam").read_text(encoding="utf-8").splitlines()
        self.assertEqual(rec.lines, full)                   # solver log only, complete
        # finished only once exit.json exists
        self.assertEqual(rec.events[-1], ("queue", True))
        self.assertEqual(detjob.get(info.job_dir).state, "done")
        self.assertFalse(detjob.get(info.job_dir).collected)


ENGINE_SCRIPT = r'''
import subprocess, sys, time
from pathlib import Path
core, fake, case, job_dir = sys.argv[1:5]
sys.path.insert(0, core)
import detjob
with detjob.RunnerSession(job_dir) as s:
    s.publish(phase="prepare", gui_ready=True, case_dir=case)
    s.log("[oscar] vaka hazırlanıyor")
    time.sleep(0.8)
    log = Path(case) / "log.fakeFoam"
    s.publish(phase="solver", log=str(log), solver="fakeFoam", start_iteration=0, transient=False)
    with open(log, "wb") as fh:
        rc = subprocess.call([sys.executable, fake, "--solver", "-case", case, "--iters", "12",
                              "--delay", "0.05"], stdout=fh, stderr=subprocess.STDOUT)
    s.log("[oscar] çözücü bitti rc=%d" % rc)
    s.publish(phase="post")
    time.sleep(0.6)
    s.log("[oscar] reconstructPar")
    s.finish("done", rc)
'''


if __name__ == "__main__":
    unittest.main()
