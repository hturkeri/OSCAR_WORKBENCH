"""Optimizasyon canlı izleme ekranı (offscreen): sahte dx_progress akışı (işçi iş parçacığından), geçmiş tablosu,
grafikler, en iyi kartı, kalan süre, günlük kuyruk okuyucu, run/ kayıtlarından yeniden doldurma, düğme yolları."""
from __future__ import annotations

import json
import math
import os
import threading
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QPointF, Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from workbench.app import create_app  # noqa: E402
from workbench.engines import default_registry  # noqa: E402
from workbench.ui import dx_monitor_view  # noqa: E402
from workbench.ui.dx_charts import ExplorationChart  # noqa: E402
from workbench.ui.dx_monitor import LogTail, RunState, fmt_eta  # noqa: E402
from workbench.ui.mainwindow import MainWindow  # noqa: E402


# =========================================================================== sahte çalışma (shots_dx.py de kullanır)
def residual_block(it: int, fields=("Ux", "Uy", "p", "k", "omega")) -> str:
    out = [f"Time = {it}", ""]
    for n, f in enumerate(fields):
        r = 10 ** (-(it / 40.0) * (1 + 0.25 * n)) * (1 + 0.3 * math.sin(it / 3 + n))
        out.append(f"smoothSolver:  Solving for {f}, Initial residual = {r:.6g}, Final residual = {r / 50:.4g}, "
                   f"No Iterations 2")
        if f == "p":   # aynı adımda ikinci düzeltici: yalnız ilki alınmalı
            out.append(f"GAMG:  Solving for p, Initial residual = {r / 10:.6g}, Final residual = 1e-9, No Iterations 4")
    out.append("ExecutionTime = 1.0 s  ClockTime = 1 s")
    out.append("")
    return "\n".join(out) + "\n"


class FakeRun:
    """Sözleşmeye (docs/DX_IZLEME.md) uygun dx_progress akışı üretir; çözücü günlüğünü diske yazar."""

    def __init__(self, project, uid, workdir: Path, variables=None, objective=("P2", "Basınç düşümü", "Pa"),
                 max_evals=8, constraints=None, keep="best"):
        self.project = project
        self.uid = uid
        self.dir = Path(workdir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.variables = variables or {"P1": {"name": "Çap", "unit": "mm", "lo": 25.0, "hi": 100.0, "x0": 60.0}}
        self.obj = objective
        self.max_evals = max_evals
        self.constraints = constraints or []
        self.keep = keep
        self.t0 = time.time()
        self.rows: list[dict] = []
        self.best = None

    def f(self, x: dict) -> float:
        s = 0.0008
        for i, (pid, v) in enumerate(self.variables.items()):
            mid = v["lo"] + (v["hi"] - v["lo"]) * (0.5 + 0.08 * (i + 1))
            s += ((x[pid] - mid) / (v["hi"] - v["lo"])) ** 2 * (0.4 / (i + 1))
        return s

    def points(self):
        seq = [0.47, 0.72, 0.35, 0.58, 0.52, 0.55, 0.61, 0.54, 0.56, 0.545, 0.555, 0.548, 0.552, 0.55]
        for k in range(self.max_evals):
            u = seq[k % len(seq)]
            yield {pid: v["lo"] + (v["hi"] - v["lo"]) * min(1, max(0, u + 0.13 * i * math.sin(k + i)))
                   for i, (pid, v) in enumerate(self.variables.items())}

    def emit(self, phase, **kw):
        # çekirdek gibi: "cell" = DX hücresi (stage'de zincir hücresi), yönlendirme için her olayda "dx_cell"
        kw.setdefault("cell", self.uid)
        self.project.emit("dx_progress", run_id="r1", phase=phase, dx_cell=self.uid, **kw)

    def start(self):
        self.emit("start", method="nelder-mead", objective={"pid": self.obj[0], "name": self.obj[1],
                                                            "unit": self.obj[2], "goal": "min"},
                  variables=self.variables, constraints=self.constraints, max_evals=self.max_evals, keep=self.keep,
                  started_at=self.t0, run_dir=str(self.dir / "run"))

    def run_eval(self, n: int, x: dict, iters=60, cached=False, sleep=0.0, write_log=True, finish=True):
        ed = self.dir / f"eval_{n:03d}"
        log = ed / "solution" / "log.simpleFoam"
        self.emit("eval_start", eval=n, inputs=x, dp_name=f"opt{n}", eval_dir=str(ed), cached=cached)
        if not cached:
            for ct, uid in (("geometry", "A1"), ("mesh", "A2"), ("setup", "A3"), ("solution", "A4"),
                            ("results", "A5")):
                self.emit("stage", eval=n, cell=uid, cell_type=ct, state="pending", message="", log=None)
            for ct, uid in (("geometry", "A1"), ("mesh", "A2"), ("setup", "A3")):
                self.emit("stage", eval=n, cell=uid, cell_type=ct, state="running", message="")
                self.emit("stage", eval=n, cell=uid, cell_type=ct, state="uptodate", message="tamam")
            log.parent.mkdir(parents=True, exist_ok=True)
            self.emit("stage", eval=n, cell="A4", cell_type="solution", state="running",
                      message="simpleFoam çalışıyor", log=str(log))
            if write_log:
                with open(log, "w", encoding="utf-8") as fh:
                    fh.write("/* OpenFOAM */\nStarting time loop\n\n")
                    for it in range(1, iters + 1):
                        fh.write(residual_block(it))
                        fh.flush()
                        if sleep:
                            time.sleep(sleep)
            if not finish:
                return None
            self.emit("stage", eval=n, cell="A4", cell_type="solution", state="uptodate", message="yakınsadı",
                      log=str(log))
            self.emit("stage", eval=n, cell="A5", cell_type="results", state="uptodate", message="")
        y = self.f(x)
        viol = {}
        for c in self.constraints:
            if c["op"] == "<=" and x.get(c["pid"], 0) > c["value"]:
                viol[c["pid"]] = x[c["pid"]] - c["value"]
        row = {"eval": n, "ok": True, "feasible": not viol, "score": y + 1e6 * sum(viol.values()), "objective": y,
               "duration_s": 0.0 if cached else 42.0 + n, "dp_name": f"opt{n}", "eval_dir": str(ed), "message": "",
               "violations": viol, **x, self.obj[0]: y, "P9": 0.048 + 0.0001 * n}
        self.rows.append(row)
        good = [r for r in self.rows if r["ok"] and r["feasible"]]
        self.best = min(good, key=lambda r: r["score"]) if good else None
        mean = sum(r["duration_s"] for r in self.rows) / len(self.rows)
        self.emit("eval_end", eval=n, row=row, best=self.best, elapsed_s=mean * n, mean_eval_s=mean,
                  eta_s=mean * (self.max_evals - n))
        return row

    def end(self, status="done"):
        self.emit("end", status=status, best=self.best, best_dp="DP1", best_dir=str(self.dir / "en_iyi"),
                  report=str(self.dir / "run" / "rapor.html"), csv=str(self.dir / "run" / "history.csv"))

    def run_all(self, n=None, end=True, iters=40):
        self.start()
        for k, x in enumerate(self.points(), start=1):
            if n is not None and k > n:
                break
            self.run_eval(k, x, iters=iters)
        if end:
            self.end()

    def write_disk(self, status="done", n=None):
        run = self.dir / "run"
        run.mkdir(parents=True, exist_ok=True)
        rows = []
        self.rows = []
        for k, x in enumerate(self.points(), start=1):
            if n is not None and k > n:
                break
            y = self.f(x)
            rows.append({"eval": k, "ok": True, "feasible": True, "score": y, "objective": y, "duration_s": 30.0,
                         "dp_name": f"opt{k}", "eval_dir": "", **x, self.obj[0]: y})
        best = min(rows, key=lambda r: r["score"])
        with open(run / "history.jsonl", "w", encoding="utf-8") as fh:
            for r in rows:
                fh.write(json.dumps(r) + "\n")
            fh.write('{"eval": 99, "ok": tr')        # yarıda kesilmiş satır: yok sayılmalı
        st = {"method": "nelder-mead", "objective": {"pid": self.obj[0], "name": self.obj[1], "unit": self.obj[2],
                                                     "goal": "min"},
              "variables": self.variables, "constraints": [], "max_evals": self.max_evals, "keep": "best",
              "started_at": self.t0 - 600, "run_dir": str(run), "phase": "end", "eval": len(rows), "best": best,
              "evaluations": len(rows), "elapsed_s": 600.0, "eta_s": 0, "status": status, "updated_at": time.time()}
        (run / "status.json").write_text(json.dumps(st), encoding="utf-8")
        (run / "rapor.html").write_text("<html></html>", encoding="utf-8")
        (run / "history.csv").write_text("eval;P1\n", encoding="utf-8")
        return run, rows, best


# =========================================================================== kurulum
@pytest.fixture(scope="module")
def app():
    return create_app([])


@pytest.fixture
def win(app, tmp_path, monkeypatch):
    monkeypatch.setenv("MTAGWB_SETTINGS", str(tmp_path / "settings.json"))
    w = MainWindow(engines=default_registry(fake=True))
    w.confirm = False
    w.resize(1500, 950)
    w.show()
    QApplication.processEvents()
    yield w
    w.controller.stop()
    w.controller.wait(10000)
    w.close()
    w.deleteLater()
    QApplication.processEvents()


def flush(win=None):
    for _ in range(3):
        QApplication.processEvents()
    if win is not None:
        win.controller.dx_hub.flush_now()
        QApplication.processEvents()


def setup_opt(win):
    c = win.controller
    s = c.add_system("fluid_flow", (40, 40))
    c.set_cell_settings(s.cells[0], {"pcad": "boru.pcad"})
    c.expose_parameter("A1", "D", "Çap", 50.0, "mm")
    c.expose_parameter("A5", "pressure_drop", "Basınç düşümü", 0.0, "Pa", direction="output")
    o = c.add_system("direct_opt", (40, 400))
    flush()
    uid = o.cells[0]
    c.set_cell_settings(uid, {"objective": "P2", "goal": "min", "variables": {"P1": [25, 100]}, "max_evals": 8,
                              "method": "nelder-mead-py"})
    return uid


def cell_dir(win, uid):
    return win.controller.project.cell_dir(uid, "dp0")


# =========================================================================== testler
def test_fake_stream_from_worker_thread_fills_monitor(win):
    uid = setup_opt(win)
    view = win.open_dx_view(uid)
    mon = view.monitor
    fr = FakeRun(win.controller.project, uid, cell_dir(win, uid))
    th = threading.Thread(target=lambda: fr.run_all(n=5, end=False, iters=30))
    th.start()
    th.join(30)
    flush(win)
    assert view.tabs.currentWidget() is mon                   # çalışma başlayınca İzleme öne gelir
    st = mon.state
    assert st.running and st.n_done == 5 and st.max_evals == 8
    assert mon.table.rowCount() == 5 and view.history is mon.table
    assert len(mon.conv.values) == 5 and mon.conv.best_index is not None
    assert mon.explore.mode == "scatter" and len(mon.explore.rows) == 5
    assert "Değerlendirme 5 / 8" in mon.count.text()
    assert mon.bar.value() == int(round(5 / 8 * 1000))
    assert "Çalışıyor" in mon.chip.text()
    assert "P2" in mon.problem.text() and "en küçük" in mon.problem.text() and "P1" in mon.problem.text()
    # en iyi satır vurgulu ve en iyi kartı
    b = st.best_eval
    assert b == min(fr.rows, key=lambda r: r["score"])["eval"]
    row = next(r for r in range(mon.table.rowCount()) if int(mon.table.item(r, 0).text()) == b)
    assert "En iyi" in mon.table.item(row, 1).text()
    assert mon.table.item(row, 0).background().color().name() == "#d7f0da"
    assert f"#{b}" in mon.best_title.text()
    # kalan süre: eta_s = ort × kalan
    eta = st.eta()
    assert eta is not None and abs(eta - st.mean_eval_s * 3) < 5
    assert "Kalan" in mon.lbl_eta.text() and "dk" in mon.lbl_eta.text()
    # ana pencere: durum çubuğu özeti + şema rozeti + ilerleme paneli
    win._dx_status_update(uid)
    assert win.dx_status.isVisible()
    assert f"Optimizasyon {uid}: 5/8" in win.dx_status.text() and "en iyi P2=" in win.dx_status.text()
    assert "kaldı" in win.dx_status.text()
    assert uid in win.progress.rows
    r = win.progress.rows[uid]
    assert win.progress.table.cellWidget(r, 2).value() == 5
    ci = win.scene._cell_item_for(uid)
    assert ci._dx_run(win.controller.project.cells[uid]) is not None
    assert not ci.scene().views()[0].grab().isNull()
    # tıklanınca izleme sekmesi
    view.show_settings()
    win.dx_status.click()
    assert win.tabs.currentWidget() is view and view.tabs.currentWidget() is mon
    # bitiş
    fr.run_eval(6, {"P1": 64.0})
    fr.end()
    flush(win)
    assert not st.running and st.status == "done"
    assert "Tamamlandı" in mon.chip.text() and mon.bar.value() == 1000
    win._dx_status_update(uid)
    assert "Tamamlandı" in win.dx_status.text()


def test_current_eval_stages_and_live_residuals(win):
    uid = setup_opt(win)
    view = win.open_dx_view(uid)
    mon = view.monitor
    fr = FakeRun(win.controller.project, uid, cell_dir(win, uid))
    fr.start()
    fr.run_eval(1, {"P1": 50.0}, iters=25, finish=False)       # çözüm sürüyor
    flush(win)
    cur = mon.state.current
    assert cur["eval"] == 1 and cur["stages"]["solution"]["state"] == "running"
    assert cur["stages"]["solution"]["cell"] == "A4"
    assert mon.stages.state_of("geometry") == "uptodate" and mon.stages.state_of("solution") == "running"
    assert "P1" in mon.cur_inputs.text()
    mon.poll_log()
    assert mon.residuals.iteration == 25
    assert set(mon.residuals.fields) == {"Ux", "Uy", "p", "k", "omega"}
    assert len(mon.residuals.fields["p"]) == 25                # ikinci p düzelticisi alınmadı
    # günlük büyür -> yalnız yeni baytlar
    log = Path(cur["stages"]["solution"]["log"])
    with open(log, "a", encoding="utf-8") as fh:
        for it in range(26, 31):
            fh.write(residual_block(it))
    mon.poll_log()
    assert mon.residuals.iteration == 30
    assert not mon.residuals.grab().isNull()
    # önbellekten gelen değerlendirme
    fr.run_eval(2, {"P1": 70.0}, cached=True)
    fr.emit("eval_start", eval=3, inputs={"P1": 80.0}, dp_name="opt3", eval_dir="", cached=True)
    flush(win)
    assert mon.cur_cached.isVisibleTo(mon)
    assert mon.stages.state_of("solution") == "cached"
    assert "Önbellek" in mon.table.item(
        next(r for r in range(mon.table.rowCount()) if mon.table.item(r, 0).text() == "2"), 1).text() or \
        mon.state.best_eval == 2


def test_logtail_incremental_parsing(tmp_path):
    p = tmp_path / "log.simpleFoam"
    t = LogTail(p)
    assert not t.poll()                                      # dosya yok
    p.write_text("Starting\n" + residual_block(1) + residual_block(2), encoding="utf-8")
    assert t.poll()
    assert t.iteration == 2 and len(t.fields["Ux"]) == 2
    off = t.offset
    assert not t.poll() and t.offset == off                  # yeni bayt yok
    # yarım satır: tamamlanana kadar ayrıştırılmaz
    with open(p, "a", encoding="utf-8") as fh:
        fh.write("Time = 3\n\nsmoothSolver:  Solving for Ux, Initial resid")
    t.poll()
    assert t.iteration == 3 and len(t.fields["Ux"]) == 2
    with open(p, "a", encoding="utf-8") as fh:
        fh.write("ual = 0.0125, Final residual = 1e-5, No Iterations 2\n")
    assert t.poll()
    assert t.fields["Ux"][-1] == (3, 0.0125)
    # dosya yeniden yazıldı (yeni değerlendirme) -> sıfırlanır
    p.write_text(residual_block(1), encoding="utf-8")
    t.poll()
    assert t.iteration == 1 and len(t.fields["Ux"]) == 1
    with open(p, "a", encoding="utf-8") as fh:
        fh.write("\nEnd\n")
    t.poll()
    assert t.ended


def test_reload_from_run_status_on_open(win):
    uid = setup_opt(win)
    fr = FakeRun(win.controller.project, uid, cell_dir(win, uid))
    run, rows, best = fr.write_disk(status="done", n=7)
    view = win.open_dx_view(uid)                            # ekran çalışma bittikten SONRA açılıyor
    mon = view.monitor
    st = mon.state
    assert st.source == "disk" and st.status == "done"
    assert st.n_done == 7 and mon.table.rowCount() == 7      # yarım satır atlandı
    assert st.best_eval == best["eval"]
    assert view.tabs.currentWidget() is mon
    assert "Tamamlandı" in mon.chip.text()
    assert "10 dk" in mon.lbl_elapsed.text()
    assert mon.paths.get("report", "").endswith("rapor.html") and mon.paths.get("csv", "").endswith("history.csv")
    # "running" kaydı ama çalışan iş yok -> yarıda kaldı
    win.controller.dx_hub.clear()
    fr.write_disk(status="running", n=3)
    st2 = win.controller.dx_hub.state(uid)
    assert st2.status == "stale" and st2.n_done == 3


def test_reload_from_outputs_when_no_run_dir(win):
    """Eski projeler (run/ yok): outputs.history'den (ör. /tmp/catal B1)."""
    uid = setup_opt(win)
    c = win.controller
    cell = c.project.cells[uid]
    cell.outputs = {"history": [{"eval": 1, "ok": True, "feasible": True, "score": 0.04, "P1": 60.0, "P2": 0.04},
                                {"eval": 2, "ok": False, "feasible": True, "score": 1e30, "P1": 78.0, "P2": None},
                                {"eval": 3, "ok": True, "feasible": True, "score": 0.002, "P1": 63.0, "P2": 0.002}],
                    "evaluations": 3, "objective": "P2", "goal": "min",
                    "best": {"eval": 3, "ok": True, "feasible": True, "score": 0.002, "P1": 63.0, "P2": 0.002}}
    view = win.open_dx_view(uid)
    mon = view.monitor
    assert mon.state.source == "outputs" and mon.table.rowCount() == 3
    assert mon.state.best_eval == 3
    r2 = next(r for r in range(3) if mon.table.item(r, 0).text() == "2")
    assert mon.table.item(r2, 1).text() == "Başarısız"
    assert mon.table.item(r2, 0).background().color().name() == "#fbdcd9"
    # sıralanabilir: amaç sütununa göre
    col = [mon.table.horizontalHeaderItem(i).text() for i in range(mon.table.columnCount())].index(
        next(h for h in [mon.table.horizontalHeaderItem(i).text() for i in range(mon.table.columnCount())]
             if h.startswith("Amaç")))
    mon.table.sortItems(col, Qt.AscendingOrder)
    assert mon.table.item(0, 0).text() == "3"


def _make_best_tree(base: Path):
    (base / "geometry").mkdir(parents=True)
    (base / "geometry" / "catal.pcad").write_text("x")
    (base / "geometry" / "geometry.step").write_text("x")
    (base / "mesh" / "foamCase").mkdir(parents=True)
    (base / "mesh" / "mesh.cfg").write_text("x")
    (base / "setup" / "case").mkdir(parents=True)
    (base / "solution" / "case").mkdir(parents=True)
    (base / "solution" / "case" / "log.simpleFoam").write_text(residual_block(1))


def test_best_card_buttons_open_right_paths(win, monkeypatch):
    uid = setup_opt(win)
    c = win.controller
    d = cell_dir(win, uid)
    fr = FakeRun(c.project, uid, d)
    fr.run_all(n=4, end=False, iters=5)
    _make_best_tree(d / "en_iyi")
    fr.write_disk(status="done", n=4)
    fr.end()
    calls = []
    monkeypatch.setattr(c, "open_path", lambda p: calls.append(("os", str(p))) or True)
    monkeypatch.setattr(c, "open_in_persistcad", lambda p: calls.append(("pcad", str(p))) or True)
    monkeypatch.setattr(c, "open_in_polymesher", lambda cfg, case, step: calls.append(("mesh", cfg, case)) or True)
    monkeypatch.setattr(c, "open_in_foamstudio", lambda p: calls.append(("foam", str(p))) or True)
    from workbench.core import dx
    monkeypatch.delattr(dx, "best_paths", raising=False)       # çekirdeksiz tahmin yolu
    view = win.open_dx_view(uid)
    flush(win)
    mon = view.monitor
    mon._best_key = None
    mon.refresh()
    base = d / "en_iyi"
    for b in (mon.btn_geom, mon.btn_mesh, mon.btn_case, mon.btn_dir, mon.btn_report, mon.btn_csv):
        assert b.isEnabled(), b.objectName()
    mon.btn_geom.click()
    mon.btn_mesh.click()
    mon.btn_case.click()
    mon.btn_dir.click()
    mon.btn_report.click()
    mon.btn_csv.click()
    assert calls[0] == ("pcad", str(base / "geometry" / "catal.pcad"))
    assert calls[1] == ("mesh", str(base / "mesh" / "mesh.cfg"), str(base / "mesh" / "foamCase"))
    assert calls[2] == ("foam", str(base / "solution" / "case"))
    assert calls[3] == ("os", str(base))
    assert calls[4][1].endswith("rapor.html") and calls[5][1].endswith("history.csv")
    # çekirdek dx.best_paths varsa o kullanılır
    monkeypatch.setattr(dx, "best_paths", lambda prj, u: {"dir": str(base / "mesh"),
                                                         "solution_case": str(base / "setup" / "case")},
                        raising=False)
    mon._best_key = None
    mon.refresh()
    assert mon.paths["dir"] == str(base / "mesh") and not mon.btn_geom.isEnabled()
    mon.btn_case.click()
    assert calls[-1] == ("foam", str(base / "setup" / "case"))
    # satıra çift tık -> değerlendirme dizini (yoksa durum iletisi)
    ed = Path(next(r for r in mon.state.rows if r["eval"] == 1)["eval_dir"])
    ed.mkdir(parents=True, exist_ok=True)
    r = next(r for r in range(mon.table.rowCount()) if mon.table.item(r, 0).text() == "1")
    mon._row_activated(r, 0)
    assert calls[-1] == ("os", str(ed))


def test_apply_best_and_update_question(win, monkeypatch):
    uid = setup_opt(win)
    c = win.controller
    fr = FakeRun(c.project, uid, cell_dir(win, uid))
    fr.run_all(n=6, iters=3)
    flush(win)
    view = win.open_dx_view(uid)
    mon = view.monitor
    from workbench.core import dx
    asked = []
    monkeypatch.setattr(dx_monitor_view, "ask_yes_no", lambda *a: asked.append(a[2]) or False)
    if not callable(getattr(dx, "apply_best", None)):
        best = mon.state.best
        mon._best_key = None
        mon.refresh()
        assert mon.btn_apply.isEnabled()
        mon.btn_apply.click()
        assert abs(c.project.parameters["P1"].value - best["P1"]) < 1e-9
    else:
        seen = []
        monkeypatch.setattr(dx, "apply_best", lambda prj, u: seen.append(u) or "DP1")
        mon.btn_apply.click()
        assert seen == [uid]
    assert asked and "güncellensin" in asked[0]
    updates = []
    monkeypatch.setattr(dx_monitor_view, "ask_yes_no", lambda *a: True)
    monkeypatch.setattr(c, "update_project", lambda: updates.append(1))
    mon.apply_best()
    assert updates == [1]


def test_exploration_modes_and_hover(app):
    rows = [{"eval": i, "ok": True, "feasible": i != 2, "P1": 10.0 + i, "P2": 5.0 - i * 0.5, "P3": i * 2.0,
             "objective": (i - 3) ** 2} for i in range(1, 7)]
    ch = ExplorationChart()
    ch.resize(500, 300)
    for vars_, mode in (([("P1", "P1", 0, 20)], "scatter"),
                        ([("P1", "P1", 0, 20), ("P2", "P2", None, None)], "plane"),
                        ([("P1", "P1", 0, 20), ("P2", "P2", None, None), ("P3", "P3", None, None)], "parallel")):
        ch.set_data(rows, vars_, ("P9", "amaç"), "min", best_eval=3, tipfn=lambda r: f"tip#{r['eval']}")
        assert ch.mode == mode
        img = ch.grab()
        assert not img.isNull()
        assert ch._hits, mode
        pt, txt = next((h for h in ch._hits if "EN İYİ" in h[1]))
        assert "tip#3" in txt
        assert ch.hit(pt + QPointF(1, 1)) == txt


def test_runstate_eta_and_summary():
    st = RunState("B1")
    st.apply({"phase": "start", "objective": {"pid": "P14", "goal": "min"}, "max_evals": 14,
              "variables": {"P1": {"lo": 25, "hi": 100}}, "started_at": time.time() - 100})
    st.apply({"phase": "eval_end", "eval": 1, "row": {"eval": 1, "ok": True, "feasible": True, "score": 0.5,
                                                       "objective": 0.5}, "eta_s": 720, "mean_eval_s": 60})
    st.apply({"phase": "eval_end", "eval": 2, "row": {"eval": 2, "ok": True, "feasible": False, "score": 1e6,
                                                       "objective": 0.001}})
    assert st.best_eval == 1                                 # uygunsuz nokta en iyi sayılmaz
    assert st.eta() is None or st.eta() >= 0
    st.apply({"phase": "eval_end", "eval": 3, "row": {"eval": 3, "ok": True, "feasible": True, "score": 0.0038,
                                                       "objective": 0.0038}, "eta_s": 660, "mean_eval_s": 60,
              "best": None})
    assert st.best_eval == 3
    s = st.summary()
    assert s.startswith("Optimizasyon B1: 3/14") and "en iyi P14=0.0038" in s and "~11 dk kaldı" in s
    assert fmt_eta(30) == "~30 sn" and fmt_eta(7200) == "~2.0 sa"


def test_cancelled_eval_is_labelled_stopped_not_completed(win):
    """Gerçek koşumda bulundu: iptal edilen değerlendirme kartta '(tamamlandı)' görünüyordu."""
    uid = "B1"
    st = win.controller.dx_hub.state(uid)
    st.apply({"phase": "start", "objective": {"pid": "P2", "goal": "min"}, "max_evals": 5,
              "variables": {"P1": {"lo": 1, "hi": 2}}, "started_at": time.time()})
    st.apply({"phase": "eval_start", "eval": 2, "inputs": {"P1": 1.5}, "dp_name": "opt2"})
    st.apply({"phase": "eval_end", "eval": 2, "row": {"eval": 2, "ok": False, "message": "İptal edildi"}})
    assert st.current["cancelled"] and not st.rows
    from workbench.ui.dx_monitor_view import MonitorWidget
    m = MonitorWidget(win.controller, uid)
    m.hub.states[uid] = st
    m._update_current(st)
    txt = m.cur_title.text()
    assert "durduruldu" in txt and "tamamland" not in txt


# --------------------------------------------------------------------------- gerçek çekirdek akışı (sahte motorlar)
def test_real_core_stream_drives_monitor(win, monkeypatch):
    uid = setup_opt(win)
    c = win.controller
    view = win.open_dx_view(uid)
    view.reload()
    view.max_evals.setValue(6)
    seen = []
    # `changed` ~8 Hz'de birleştirilir: hızlı koşuda yalnız son durumu bildirebilir
    c.dx_hub.runStarted.connect(lambda u: seen.append(c.dx_hub.states[u].status))
    view.btn_run.click()
    assert c.wait(120000)
    flush(win)
    mon = view.monitor
    st = mon.state
    out = c.project.cells[uid].outputs
    assert view.tabs.currentWidget() is mon
    assert "running" in seen and st.status in ("done", "budget")
    assert st.n_done == out["evaluations"] == mon.table.rowCount() == len(mon.conv.values)
    assert st.best_eval == out["best"]["eval"]
    assert st.obj_pid == "P2" and "P1" in st.variables
    assert st.current and set(st.current["stages"]) >= {"geometry", "mesh", "solution"}
    assert mon.paths.get("dir") and mon.btn_dir.isEnabled()
    assert mon.btn_report.isEnabled() and mon.btn_csv.isEnabled()
    assert mon.btn_apply.isEnabled()
    win._dx_status_update(uid)
    assert win.dx_status.isVisible() and uid in win.dx_status.text()
    # ekran kapalıyken: hub'ı temizle -> run/ kayıtlarından aynı tablo
    n = st.n_done
    c.dx_hub.clear()
    st2 = c.dx_hub.state(uid)
    assert st2.n_done == n and st2.best_eval == out["best"]["eval"]
    # sürdürme: aynı problem -> önbellekten
    view.btn_run.click()
    assert c.wait(120000)
    flush(win)
    st3 = c.dx_hub.states[uid]
    assert any(r.get("cached") for r in st3.rows)
    # uygula
    monkeypatch.setattr(dx_monitor_view, "ask_yes_no", lambda *a: False)
    mon._best_key = None
    mon.refresh()
    assert mon.apply_best()


def test_doe_view_has_compact_monitor_fed_by_core(win):
    c = win.controller
    s = c.add_system("fluid_flow", (40, 40))
    c.set_cell_settings(s.cells[0], {"pcad": "boru.pcad"})
    c.expose_parameter("A1", "D", "Çap", 50.0, "mm")
    d = c.add_system("doe", (40, 400))
    flush()
    uid = d.cells[0]
    c.set_cell_settings(uid, {"method": "full_factorial", "ranges": {"P1": [40, 60]}, "levels": 3})
    view = win.open_dx_view(uid)
    assert view.tabs.count() == 2 and view.monitor.compact
    view.btn_run.click()
    assert c.wait(120000)
    flush(win)
    st = view.monitor.state
    assert view.tabs.currentWidget() is view.monitor
    assert st.kind == "doe" and st.n_done == 3 and view.monitor.table.rowCount() == 3
    assert st.status in ("done", "budget")
