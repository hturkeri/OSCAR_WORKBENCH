"""Screenshots of the new workspace with real data (Slice 1).

    [QT_SCALE_FACTOR=1.25] xvfb-run -a -s "-screen 0 WxHx24" python3 bench/shots_s1.py W H [case] [outdir] [tag]

case: swirler (run/swirler.scdoc, surface + volume mesh with clip, ~15 s volume) or kutu (run/kutu_silindir.step).
The whole window is captured from the X root window (ImageMagick 'import'): QWidget.grab() does not contain the
OpenGL (VTK) area under Xvfb. Logical window size = W x H / QT_SCALE_FACTOR."""
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))
sys.path.insert(0, ROOT)
os.environ.setdefault("POLYMESHER_SETTINGS_DIR", "/tmp/s1_shots_settings")
from PyQt5 import QtCore, QtGui, QtWidgets  # noqa: E402
from PyQt5.QtCore import Qt  # noqa: E402

for attr in ("AA_EnableHighDpiScaling", "AA_UseHighDpiPixmaps"):
    QtWidgets.QApplication.setAttribute(getattr(Qt, attr), True)
import polymesher_gui as g  # noqa: E402

W, H = int(sys.argv[1]), int(sys.argv[2])
CASE = sys.argv[3] if len(sys.argv) > 3 else "swirler"
OUT = sys.argv[4] if len(sys.argv) > 4 else os.path.join(ROOT, "docs", "yeni_gorunum")
SCALE = os.environ.get("QT_SCALE_FACTOR", "")
TAG = sys.argv[5] if len(sys.argv) > 5 else f"{W}x{H}" + (f"_olcek{int(float(SCALE) * 100)}" if SCALE else "")
os.makedirs(OUT, exist_ok=True)
shutil.rmtree(os.environ["POLYMESHER_SETTINGS_DIR"], ignore_errors=True)
app = QtWidgets.QApplication([])
w = g.MainWindow()
w.errs = []
w._error = lambda m, *a, **k: (w.errs.append(m), print("GUI-ERROR:", m))
w.backend = os.path.join(ROOT, "polyMesher")
scale = float(SCALE) if SCALE else 1.0
w.move(0, 0)
w.resize(int(W / scale), int(H / scale))
w.show()


def pump(n=30, dt=0.01):
    for _ in range(n):
        app.processEvents()
        time.sleep(dt)


def wait(limit=900):
    t0 = time.time()
    while (w.proc is not None or w._boi_pending) and time.time() - t0 < limit:
        app.processEvents()
        time.sleep(0.02)
    pump(40)


def grab_window(widget, path):
    pump(20)
    w.viewer.render_now()
    pump(10)
    root = "/tmp/s1_root_%d.png" % os.getpid()
    os.system(f"import -window root {root}")
    full = QtGui.QImage(root)
    r = widget.devicePixelRatioF()
    o = widget.mapToGlobal(QtCore.QPoint(0, 0))
    img = full.copy(int(o.x() * r), int(o.y() * r), int(widget.width() * r), int(widget.height() * r))
    img.save(path)
    print("saved", path, img.width(), img.height())


def shot(name):
    grab_window(w, os.path.join(OUT, f"{name}_{TAG}.png"))


if __name__ == "__main__":
    pump(60)
    only = os.environ.get("S1_ONLY", "")
    if only != "geo":
        shot("01_bos")
    wd = f"/tmp/s1_shots_wd_{TAG}"
    shutil.rmtree(wd, ignore_errors=True)
    geo = os.path.join(ROOT, "run", "swirler.scdoc" if CASE == "swirler" else "kutu_silindir.step")
    w.ed_geom.setText(geo)
    w.ed_workdir.setText(wd)
    w.import_geometry()
    wait()
    print("faces", len(w.faces), "zones", [z["name"] for z in w.state["zones"]], "errs", w.errs)
    w.task_list.setCurrentRow(g.T_ZONES)
    shot("02_geometri_bolgeler")
    if CASE == "swirler":
        w.sp_min.setValue(0.559)
        w.sp_max.setValue(8.95)
    w.task_list.setCurrentRow(g.T_SURFACE)
    w.generate_surface()
    wait()
    print("surface", w.surf is not None, w.errs)
    shot("03_yuzey_agi")
    w.task_list.setCurrentRow(g.T_LAYERS)
    w.apply_layers()
    w.task_list.setCurrentRow(g.T_VOLUME)
    w.generate_volume()
    wait()
    print("volume", w.mesh is not None, w.errs, w.status)
    w.clip_box.setChecked(True)
    w.clip_axis.setCurrentIndex(1)
    w.clip_slider.setValue(50)
    w._redraw()
    w.viewer.view("iso")
    pump(40)
    shot("04_hacim_agi_kesit")
    # out-of-date state: a surface parameter changes after the volume mesh was generated
    w.sp_max.setValue(w.sp_max.value() * 1.1)
    pump(10)
    shot("05_hacim_agi_guncel_degil")
    if os.environ.get("S1_PREFS"):
        w._show_prefs_nonmodal = True
        from pmgui.prefs_dialog import PreferencesDialog
        dlg = PreferencesDialog(w.prefs, w.apply_viewer_prefs, g.Viewer.background_supported, w)
        dlg.show()
        dlg.move(int(w.width() * 0.3), int(w.height() * 0.2))
        pump(30)
        grab_window(dlg, os.path.join(OUT, f"06_tercihler_penceresi_{TAG}.png"))
        p = dlg.prefs()
        p.bg_style = "diagonal"
        p.bg1 = "#8C9FC2"
        p.color_scheme = "type"
        dlg.set_prefs(p)
        dlg._ok()
        pump(20)
        shot("07_tercih_capraz_gradyan_tur_renkleri")
        w.apply_viewer_prefs(g.ViewerPrefs())
    print("errs", w.errs)
    w._close_without_asking = True
    w.close()
