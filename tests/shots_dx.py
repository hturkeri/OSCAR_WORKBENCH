"""Optimizasyon izleme ekranının görüntüleri (offscreen) -> docs/shots/:

    QT_QPA_PLATFORM=offscreen MTAGWB_NO_SYNC=1 python tests/shots_dx.py

dx_izleme_orta.png   — sahte (sözleşmeye uygun) 2 değişkenli çalışmanın ortası: çözüm adımı + canlı kalıntılar
dx_izleme_son.png    — aynı çalışmanın sonu: en iyi kartı, yakınsama, değişken düzlemi
dx_izleme_1d.png     — 1 değişkenli çalışma (değişken–amaç saçılımı), bitmiş
dx_izleme_gercek.png — sahte motorlarla GERÇEK çekirdek akışı (dx.run_optimization) bittikten sonra
dx_izleme_catal.png  — /tmp/catal/catal.wbpj kopyası (eski kayıt: outputs.history), varsa
dx_durum_cubugu.png  — ana pencere: şema rozeti + durum çubuğu özeti (çalışma ortası)
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("MTAGWB_NO_SYNC", "1")
os.environ.setdefault("MTAGWB_SETTINGS", str(Path(tempfile.gettempdir()) / "mtagwb_shots_dx_settings.json"))
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from PySide6.QtWidgets import QApplication  # noqa: E402

from workbench.app import create_app  # noqa: E402
from workbench.engines import default_registry  # noqa: E402
from workbench.ui.mainwindow import MainWindow  # noqa: E402

from test_ui_dx_monitor import FakeRun  # noqa: E402

OUT = ROOT / "docs" / "shots"


def pump(win=None, n=6):
    for _ in range(n):
        QApplication.processEvents()
    if win is not None:
        win.controller.dx_hub.flush_now()
        for _ in range(n):
            QApplication.processEvents()


def new_window():
    w = MainWindow(engines=default_registry(fake=True))
    w.confirm = False
    w.resize(1680, 1050)
    w.show()
    pump()
    from PySide6.QtCore import Qt
    w.resizeDocks([w.dock_messages], [130], Qt.Vertical)
    pump()
    return w


def base_project(w, two=True):
    c = w.controller
    s = c.add_system("fluid_flow", (40, 40))
    c.rename_system(s.id, "Boru çatallanması")
    c.set_cell_settings(s.cells[0], {"pcad": "catal.pcad"})
    c.expose_parameter("A1", "do", "Orifis çapı do", 60.0, "mm")
    c.expose_parameter("A5", "pressure_drop", "Hedeften sapma", 0.0, "", direction="output")
    if two:
        c.expose_parameter("A1", "H", "Yan hat yüksekliği H", 800.0, "mm")
    c.expose_parameter("A5", "mdot", "Giriş debisi", 0.0, "kg/s", direction="output")
    o = c.add_system("direct_opt", (40, 330))
    c.rename_system(o.id, "Orifis optimizasyonu")
    pump()
    return o.cells[0]


def shot(w, name):
    pump(w)
    OUT.mkdir(parents=True, exist_ok=True)
    w.grab().save(str(OUT / name))
    print("yazıldı:", OUT / name)


def fake_run(two=True):
    w = new_window()
    uid = base_project(w, two)
    c = w.controller
    vars_ = {"P1": {"name": "Orifis çapı do", "unit": "mm", "lo": 25.0, "hi": 100.0, "x0": 60.0}}
    if two:
        vars_["P3"] = {"name": "Yan hat yüksekliği H", "unit": "mm", "lo": 500.0, "hi": 1100.0, "x0": 800.0}
    cons = [{"pid": "P3", "name": "Yan hat yüksekliği H", "op": "<=", "value": 1000.0}] if two else []
    d = c.project.cell_dir(uid, "dp0")
    fr = FakeRun(c.project, uid, d, variables=vars_, objective=("P2", "Hedeften sapma", ""), max_evals=14,
                 constraints=cons)
    fr.t0 -= 37 * 60
    view = w.open_dx_view(uid)
    fr.start()
    pts = list(fr.points())
    for k in range(1, 9):
        fr.run_eval(k, pts[k - 1], iters=30)
    fr.run_eval(9, pts[8], iters=140, finish=False)         # çözüm sürüyor
    pump(w)
    view.monitor.poll_log()
    return w, uid, fr, view, pts


def main():
    create_app([])
    # ---- 2 değişken: orta + son
    w, uid, fr, view, pts = fake_run(two=True)
    shot(w, "dx_izleme_orta.png")
    w.tabs.setCurrentIndex(0)
    w.dock_progress.raise_()
    w.progress._dx(uid)
    pump(w)
    w.view.zoom_fit()
    w._dx_status_update(uid)
    w.scene.update()
    shot(w, "dx_durum_cubugu.png")
    for k in range(9, 15):
        fr.run_eval(k, pts[k - 1], iters=30)
    root = fr.dir / "en_iyi"
    for sub in ("geometry", "mesh/foamCase", "solution/case"):
        (root / sub).mkdir(parents=True, exist_ok=True)
    (root / "geometry" / "catal.pcad").write_text("x")
    (root / "mesh" / "mesh.cfg").write_text("x")
    (fr.dir / "run").mkdir(parents=True, exist_ok=True)
    (fr.dir / "run" / "rapor.html").write_text("<html></html>")
    (fr.dir / "run" / "history.csv").write_text("eval\n")
    fr.end()
    pump(w)
    w.open_dx_monitor(uid)
    shot(w, "dx_izleme_son.png")
    w.close()
    # ---- 1 değişken
    w, uid, fr, view, pts = fake_run(two=False)
    for k in range(9, 15):
        fr.run_eval(k, pts[k - 1], iters=30)
    fr.end()
    pump(w)
    shot(w, "dx_izleme_1d.png")
    w.close()
    # ---- gerçek çekirdek (sahte motorlar)
    w = new_window()
    uid = base_project(w, two=False)
    c = w.controller
    c.set_cell_settings(uid, {"objective": "P2", "goal": "min", "variables": {"P1": [25, 100]}, "max_evals": 10,
                              "method": "nelder-mead-py", "x0": {"P1": 60}})
    view = w.open_dx_view(uid)
    view.reload()
    view.btn_run.click()
    c.wait(120000)
    pump(w)
    shot(w, "dx_izleme_gercek.png")
    w.close()
    # ---- catal (yalnız OKUNUR: kopyası açılır)
    src = Path("/tmp/catal/catal.wbpj")
    if src.is_file():
        tmp = Path(tempfile.mkdtemp(prefix="catal_view_"))
        shutil.copy2(src, tmp / "catal.wbpj")
        w = new_window()
        w.open_project(str(tmp / "catal.wbpj"))
        pump(w)
        b = next((u for u, cc in w.controller.project.cells.items()
                  if str(getattr(cc.type, "value", cc.type)) == "optimization"), None)
        if b:
            w.open_dx_monitor(b)
            shot(w, "dx_izleme_catal.png")
        w.close()


if __name__ == "__main__":
    main()
