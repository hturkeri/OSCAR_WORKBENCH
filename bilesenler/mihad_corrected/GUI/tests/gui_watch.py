"""Real FoamStudio window watching background jobs (CANLI_IZLEME_PLAN §9 C 5).

Run: QT_QPA_PLATFORM=offscreen python tests/gui_watch.py   (exit 0 = ok; skipped without pyqtgraph/pyvista)
Covers: own job finished while FoamStudio was closed -> collected once on open; close while an
own job runs -> no question, job keeps running, reopen -> replay + live; external (MiHAD-like)
engine job -> watch only, plots filled, nothing written but the residual history.
"""
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    import pyqtgraph  # noqa: F401
    import pyvista  # noqa: F401
    import pyvistaqt  # noqa: F401
except ImportError as exc:
    print(f"SKIP: {exc}")
    sys.exit(0)
FAKE = Path(__file__).resolve().parent / "detjob_fakes" / "fake_tool.py"
if not FAKE.is_file():
    raise FileNotFoundError(FAKE)

from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

app = QApplication.instance() or QApplication(sys.argv)
from foamstudio.config import Settings  # noqa: E402
from foamstudio.core import detjob  # noqa: E402
from foamstudio.core.model import CaseModel  # noqa: E402
from foamstudio.ui import mainwindow as mw  # noqa: E402
from test_detached_runner import ENGINE_SCRIPT  # noqa: E402

QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
QMessageBox.critical = staticmethod(lambda *a, **k: QMessageBox.Ok)
DONE = []
_orig_done = mw.MainWindow._solver_done


def _solver_done(self, code, stage=None):
    DONE.append((code, stage))
    return _orig_done(self, code, stage)


mw.MainWindow._solver_done = _solver_done


def spin(cond, timeout=60.0):
    t0 = time.monotonic()
    while not cond():
        if time.monotonic() - t0 > timeout:
            raise AssertionError("timeout")
        app.processEvents()
        time.sleep(0.01)


def settle(sec=0.5):
    t0 = time.monotonic()
    while time.monotonic() - t0 < sec:
        app.processEvents()
        time.sleep(0.01)


def window():
    w = mw.MainWindow(Settings(), None)
    w.show()
    return w


def own_chain(case, iters, delay):
    st = detjob.Step(name="fakeFoam", argv=[sys.executable, str(FAKE), "--solver", "-case", str(case),
                                            "--iters", str(iters), "--delay", str(delay)],
                     cwd=str(case), log=str(case / "log.fakeFoam"), role="main",
                     stop_file=str(case / "foamstudio.stop"), grace_s=120)
    return detjob.start_chain(str(case), [st], tool="openfoam", title="fakeFoam - case",
                              owner={"app": "foamstudio"},
                              meta={"solver": "fakeFoam", "start_iteration": 0, "transient": False,
                                    "steps": ["fakeFoam"]})


def main():
    tmp = Path(tempfile.mkdtemp(prefix="fs_gui_watch_"))
    try:
        case = tmp / "cell" / "case"
        case.mkdir(parents=True)
        CaseModel(title="case").save(case)

        # 1) own job finished while FoamStudio was closed -> collected once on open
        info = own_chain(case, 15, 0.01)
        detjob.wait(info, timeout=60)
        w = window()
        w.open_case(case)
        assert w.runner.detached, "own finished job not adopted"
        spin(lambda: not w.runner.busy)
        assert DONE == [(0, "fakeFoam")], DONE
        assert detjob.get(info.job_dir).collected
        assert len(w.residual_history) == 15, len(w.residual_history)
        assert w.model.iteration_count == 15
        w.dirty = False
        w.close()
        w2 = window()
        w2.open_case(case)
        assert not w2.runner.busy and DONE == [(0, "fakeFoam")], "collected twice"
        w2.dirty = False
        w2.close()

        # 2) close while an own job runs: no question, job keeps running; reopen -> replay + live
        DONE.clear()
        info = own_chain(case, 60, 0.05)
        w = window()
        w.open_case(case)
        spin(lambda: w.parser is not None and w.parser.iteration >= 5)
        asked = []
        QMessageBox.question = staticmethod(lambda *a, **k: asked.append(a) or QMessageBox.No)
        w.dirty = False
        w.close()
        assert not asked, "closing asked about the background job"
        assert detjob.get(info.job_dir).active(), "job died with the window"
        settle(0.5)
        w = window()
        w.open_case(case)
        assert w.runner.detached
        spin(lambda: not w.runner.busy, 60)
        assert DONE == [(0, "fakeFoam")], DONE
        its = [h["i"] for h in w.residual_history]
        assert its == list(range(1, 61)), its[:5]
        assert w.model.iteration_count == 60
        w.dirty = False
        w.close()
        QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)

        # 3) external engine job (MiHAD-like) anchored at the cell folder: watch only
        DONE.clear()
        model_before = (case / "foamstudio.json").read_text(encoding="utf-8")
        (case / "foamstudio_residuals.json").unlink(missing_ok=True)
        script = tmp / "fake_engine.py"
        # The engine copies every 4th iteration of the solver output to its own log, like Workbench.
        echo = ENGINE_SCRIPT.replace(
            '    s.log("[oscar] çözücü bitti', """    show = False
    for ln in open(log, encoding="utf-8").read().splitlines():
        if ln.startswith("Time = "):
            show = float(ln.split()[2]) % 4 == 0
        if show:
            s.log(ln)
    s.log("[oscar] çözücü bitti""")
        assert echo != ENGINE_SCRIPT
        script.write_text(echo, encoding="utf-8")
        core = Path(detjob.__file__).parent
        ext = detjob.start_custom(str(case.parent), [sys.executable, "-I", str(script), str(core), str(FAKE),
                                                     str(case), "{job_dir}"],
                                  kind="engine", tool="openfoam", title="Solution (MiHAD)", owner={"app": "mihad"})
        w = window()
        w.open_case(case)
        if not w.runner.detached:                # opened before the runner registered: the scanner finds it
            spin(lambda: w.runner.detached, 5)
        assert w._watch_external
        assert not w.rb_calc.isEnabled()
        spin(lambda: not w.runner.busy, 60)
        assert DONE == [], "external job ran _solver_done"
        saved = json.loads((case / "foamstudio_residuals.json").read_text(encoding="utf-8"))
        assert [h["i"] for h in saved] == list(range(1, 13)), saved[:3]
        assert (case / "foamstudio.json").read_text(encoding="utf-8") == model_before, "model written"
        assert detjob.get(ext.job_dir).state == "done"
        settle(0.6)                               # console flushes on a timer
        text = w.console.text.toPlainText()
        assert "Watching: Solution (MiHAD)" in text, text[-800:]
        assert "Preparing: prepare" in text and "Solver running: fakeFoam" in text, text[-1500:]
        assert "Finishing: post" in text
        assert "[oscar] vaka hazırlanıyor" in text
        assert "Watched job finished (done)" in text, text[-800:]
        assert "Solving for" not in text and "Time = " not in text, "raw solver output in the table"
        assert "[oscar] çözücü bitti" in text
        rows = [ln.split()[0] for ln in text.splitlines() if ln[:6].strip().isdigit()]
        assert rows == [str(i) for i in range(1, 13)], rows
        w.dirty = False
        w.close()
        print("gui_watch: OK")
        return 0
    finally:
        for d in tmp.rglob(".detjob"):
            for jd in d.iterdir():
                if jd.is_dir():
                    try:
                        i = detjob.get(jd)
                        if i.active():
                            detjob.cancel(i, force=True)
                            detjob.wait(i, timeout=10)
                    except Exception:
                        pass
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
