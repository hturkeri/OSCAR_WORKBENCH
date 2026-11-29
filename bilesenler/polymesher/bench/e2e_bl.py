"""End-to-end check of the boundary-layer GUI (layer panel modes, stage list, BL result table) with the real backend
on run/kutu_silindir.step, plus screenshots for docs/bl_gui/.

    xvfb-run -a -s "-screen 0 1600x1000x24" python3 bench/e2e_bl.py [outdir]

Screenshots are taken from the X root window with ImageMagick 'import' (QWidget.grab gives noise in the VTK area).
Exit code 1 when a check fails."""
import json
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))
sys.path.insert(0, ROOT)
os.environ["POLYMESHER_SETTINGS_DIR"] = "/tmp/e2e_bl_settings_%d" % os.getpid()
shutil.rmtree(os.environ["POLYMESHER_SETTINGS_DIR"], ignore_errors=True)
from PyQt5 import QtCore, QtGui, QtWidgets  # noqa: E402

import polymesher_gui as g  # noqa: E402
from pmgui import bl_log  # noqa: E402

OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "docs", "bl_gui")
os.makedirs(OUT, exist_ok=True)
WD = "/tmp/e2e_bl_wd_%d" % os.getpid()
shutil.rmtree(WD, ignore_errors=True)
app = QtWidgets.QApplication([])
fails = []


def chk(name, ok, extra=None):
    print(("PASS " if ok else "FAIL ") + name + (("  " + str(extra)) if extra is not None else ""))
    if not ok:
        fails.append(name)


def pump(n=20, dt=0.01):
    for _ in range(n):
        app.processEvents()
        time.sleep(dt)


w = g.MainWindow()
w.errs = []
w._error = lambda m, *a, **k: (w.errs.append(m), print("GUI-ERROR:", m))
w._close_without_asking = True
w.backend = os.path.join(ROOT, "polyMesher")
w.move(0, 0)
w.resize(1500, 920)
w.show()
pump(40)


def wait(limit=600, on_tick=None):
    t0 = time.time()
    while (w.proc is not None or w._boi_pending) and time.time() - t0 < limit:
        app.processEvents()
        if on_tick:
            on_tick()
        time.sleep(0.01)
    pump(30)


def grab(widget, name):
    pump(10)
    w.viewer.render_now()
    pump(5)
    root = "/tmp/e2e_bl_root_%d.png" % os.getpid()
    os.system(f"import -window root {root}")
    full = QtGui.QImage(root)
    r = widget.devicePixelRatioF()
    o = widget.mapToGlobal(QtCore.QPoint(0, 0))
    img = full.copy(int(o.x() * r), int(o.y() * r), int(widget.width() * r), int(widget.height() * r))
    path = os.path.join(OUT, name + ".png")
    img.save(path)
    print("saved", path, img.width(), img.height())
    return path


def left_panel():
    return w.stack.parentWidget()  # task title + settings + action row


# ---------------------------------------------------------------- import + surface
w.ed_geom.setText(os.path.join(ROOT, "run", "kutu_silindir.step"))
w.ed_workdir.setText(WD)
w.import_geometry()
wait()
chk("geometry imported", bool(w.faces) and not w.errs, w.errs)
w.task_list.setCurrentRow(g.T_SURFACE)
w.generate_surface()
wait()
chk("surface mesh", w.surf is not None and not w.errs, w.errs)

# ---------------------------------------------------------------- layer panel, three thickness modes
w.task_list.setCurrentRow(g.T_LAYERS)
w.split_left.setSizes([170, 900])
pump(20)
for i, (mode, fname) in enumerate((("transition", "01_katman_gecis_orani"), ("aspectRatio", "02_katman_en_boy_orani"),
                                   ("firstHeight", "03_katman_ilk_yukseklik"))):
    w.cb_bl_mode.setCurrentIndex(w.cb_bl_mode.findData(mode))
    pump(10)
    vis = {k: wdg.isVisible() for k, (_l, wdg) in w._bl_value_widgets.items()}
    chk(f"mode {mode}: only its value field shown", vis == {k: k == mode for k in vis} and
        w.lbl_bl_value.text() == w._bl_value_widgets[mode][0], (vis, w.lbl_bl_value.text()))
    grab(left_panel(), fname)
# advanced section opened + legacy method chosen
w.btn_bl_adv.setChecked(True)
w.cb_bl_algo.setCurrentIndex(w.cb_bl_algo.findData("legacy"))
pump(10)
ar_item = w.cb_bl_mode.model().item(w.cb_bl_mode.findData("aspectRatio"))
chk("legacy: aspect ratio item disabled, advanced options disabled", not ar_item.isEnabled() and
    not w.box_bl_adv.isEnabled())
chk("legacy: inline notice", w.lbl_bl_notice.isVisible() and "Eski yöntem" in w.lbl_bl_notice.text(),
    w.lbl_bl_notice.text())
w.stack.currentWidget().ensureWidgetVisible(w.box_bl_adv)
pump(10)
grab(left_panel(), "04_katman_eski_yontem_gelismis")
w.stack.currentWidget().verticalScrollBar().setValue(0)
# periodic pair defined -> notice that the old method is used (state only; no real periodic geometry here)
w.cb_bl_algo.setCurrentIndex(w.cb_bl_algo.findData("first"))
w.state["periodics"] = [{"a": "x", "b": "y", "kind": "translational", "origin": [0, 0, 0], "axis": [0, 0, 1],
                         "angle": 0, "shift": [1, 0, 0]}]
w._bl_notice_update()
pump(10)
chk("periodic + layers: notice 'eski yöntemle'", w.lbl_bl_notice.isVisible() and "ESKİ YÖNTEMLE" in
    w.lbl_bl_notice.text(), w.lbl_bl_notice.text())
grab(left_panel(), "05_katman_periyodik_uyarisi")
w.cb_bl_mode.setCurrentIndex(w.cb_bl_mode.findData("aspectRatio"))
w._bl_notice_update()
pump(10)
chk("periodic + aspect ratio: blocking notice", w.lbl_bl_notice.objectName() == "noticeBad", w.lbl_bl_notice.text())
grab(left_panel(), "05b_katman_periyodik_en_boy_engel")
w.state["periodics"] = []
w._bl_notice_update()
w.btn_bl_adv.setChecked(False)

# ---------------------------------------------------------------- aspect-ratio run
w.cb_bl_mode.setCurrentIndex(w.cb_bl_mode.findData("aspectRatio"))
w.sp_bl_ar.setValue(5.0)
w.sp_bl_n.setValue(4)
w.apply_layers()
cfg_lines = w._cfg_lines(False)
chk("cfg: aspect ratio layers line", any(l.startswith("layers n 4 growth 1.2 aspectRatio 5 patches") for l in cfg_lines),
    [l for l in cfg_lines if l.startswith("layer")])
chk("cfg: layerMethod first", "layerMethod first" in cfg_lines)
w.task_list.setCurrentRow(g.T_VOLUME)
w.split_left.setSizes([170, 900])
pump(10)
seen_running = set()
mid = {"done": False}


def tick():
    run = w._bl_log.running_stage() if w._bl_log else None
    if run:
        seen_running.add(run.name)
        if not mid["done"] and run.name in ("POLY", "BLJOIN", "POLYQUALITY", "TET"):
            mid["done"] = True
            sc = w.stack.currentWidget()
            sc.ensureWidgetVisible(w.stage_list)
            grab(left_panel(), "06_asamalar_calisirken")


w.generate_volume()
wait(on_tick=tick)
chk("volume mesh", w.mesh is not None and w.status[g.T_VOLUME] == "done", (w.errs, w.status))
chk("stage list shown while running (some stage seen running)", bool(seen_running), sorted(seen_running))
st = w.stage_list.states()
chk("all stages finished ('bitti')", all(v.startswith("bitti") for v in st.values()), st)
rows = w.bl_summary.rows_text()
chk("BL table: one row for 'walls'", len(rows) == 1 and rows[0][0] == "walls", rows)
chk("BL table: tet and poly quality lines separate", w.bl_summary.lbl_tetq.text().startswith(("Tet", "⚠ Tet")) and
    w.bl_summary.lbl_polyq.text().startswith(("Poly", "⚠ Poly")),
    (w.bl_summary.lbl_tetq.text(), w.bl_summary.lbl_polyq.text()))
recs = w.bl_summary.records
chk("records committed next to the mesh", len(recs) == 2 and all(os.path.isfile(p) for _, p in recs) and
    all(os.path.dirname(p) == os.path.join(WD, "foamCase") for _, p in recs), recs)
opened = []
w.bl_summary.open_path = opened.append
btns = [b for b in w.bl_summary.rec_box.findChildren(QtWidgets.QPushButton) if b.text() == "Aç"]
if btns:
    btns[0].click()
chk("'Aç' opens the record file", opened and opened[0] == recs[0][1], opened)
with open(os.path.join(WD, "mesh.cfg")) as f:
    cfg = f.read()
print(cfg)
chk("user mesh.cfg has aspectRatio", "aspectRatio 5" in cfg)
neg = [r for r in rows if r[8].startswith("⚠")]
print("BL rows:", rows, "warn rows:", len(neg))
sc = w.stack.currentWidget()
sc.ensureWidgetVisible(w.stage_list)
pump(10)
grab(left_panel(), "07_asamalar_bitti")
sc.ensureWidgetVisible(w.bl_summary)
pump(10)
grab(left_panel(), "08_bl_sonuc_tablosu")
grab(w, "09_pencere_tamami")

# project save / load keeps the new fields and the summary
proj = os.path.join(WD, "p.json")
w.project_file = proj
w._save_project()
data = json.load(open(proj))
chk("project file: new layer keys saved", data["layers"]["mode"] == "aspectRatio" and data["layers"]["layerMethod"] == "first"
    and "blLog" in data["workflow"], data["layers"])
w2 = g.MainWindow()
w2.errs = []
w2._error = lambda m, *a, **k: w2.errs.append(m)
w2._close_without_asking = True
w2.backend = w.backend
w2.load_project(proj)
t0 = time.time()
while (w2.proc is not None) and time.time() - t0 < 120:
    app.processEvents()
    time.sleep(0.02)
pump(30)
chk("reloaded project: mode / table restored", w2.cb_bl_mode.currentData() == "aspectRatio" and
    w2.bl_summary.rows_text() == w.bl_summary.rows_text(), (w2.cb_bl_mode.currentData(), w2.bl_summary.rows_text(), w2.errs))
w2.close()

# ---------------------------------------------------------------- layers off: BL stage skipped
w.task_list.setCurrentRow(g.T_LAYERS)
w.grp_layers.setChecked(False)
w.apply_layers()
w.task_list.setCurrentRow(g.T_VOLUME)
w.generate_volume()
wait()
st = w.stage_list.states()
chk("layers off: BL and BLJOIN skipped", st["BL"].startswith("atlandı") and st["BLJOIN"].startswith("atlandı"), st)
chk("layers off: summary says no BL", "Sınır tabakası yok" in w.bl_summary.lbl_info.text(), w.bl_summary.lbl_info.text())

# ---------------------------------------------------------------- failing run: stage marked 'hata'
w.task_list.setCurrentRow(g.T_LAYERS)
w.grp_layers.setChecked(True)
w.cb_bl_mode.setCurrentIndex(w.cb_bl_mode.findData("transition"))
w.state["layers"]["zones"] = []
w.apply_layers()
real = w._layer_zones
w._layer_zones = lambda: ["yok_boyle_yama"]  # unknown patch: the backend fails in the REGIONS stage
w.task_list.setCurrentRow(g.T_VOLUME)
w.errs.clear()
w.generate_volume()
wait()
w._layer_zones = real
st = w.stage_list.states()
chk("failed run: REGIONS 'hata', later stages 'bekliyor'", st["REGIONS"] == "hata" and st["TET"] == "bekliyor", st)
chk("failed run: error shown, previous mesh kept", bool(w.errs) and w.mesh is not None, w.errs[-1:] if w.errs else None)
w.stack.currentWidget().ensureWidgetVisible(w.stage_list)
pump(10)
grab(left_panel(), "10_asamalar_hata")

# ---------------------------------------------------------------- optional: swirler, three wall patches (E2E_SWIRLER=1)
if os.environ.get("E2E_SWIRLER"):
    run = os.path.join(ROOT, "run")
    zones = []
    for line in open(os.path.join(run, "swirler_ar.cfg")):
        p = line.split()
        if p and p[0] == "patch":
            zones.append({"name": p[1], "type": p[3], "faces": [int(x) for x in p[5:]]})
    wd2 = WD + "_swirler"
    shutil.rmtree(wd2, ignore_errors=True)
    w.errs.clear()
    w.ed_geom.setText(os.path.join(run, "geometry.step"))
    w.ed_workdir.setText(wd2)
    w.import_geometry()
    wait()
    w.state["zones"] = zones
    w._refresh_lists()
    w.sp_min.setValue(0.559)
    w.sp_max.setValue(8.95)
    w.generate_surface()
    wait()
    w.grp_layers.setChecked(True)
    w.cb_bl_algo.setCurrentIndex(w.cb_bl_algo.findData("first"))
    w.cb_bl_mode.setCurrentIndex(w.cb_bl_mode.findData("aspectRatio"))
    w.sp_bl_ar.setValue(5.294117647058823)
    w.sp_bl_n.setValue(3)
    w.state["layers"]["zones"] = []
    w.apply_layers()
    w.task_list.setCurrentRow(g.T_VOLUME)
    w.generate_volume()
    wait()
    rows = w.bl_summary.rows_text()
    print("swirler rows", rows, w.errs)
    chk("swirler: three wall patches in the BL table", sorted(r[0] for r in rows) ==
        ["chamber_wall", "plenum_wall", "swirler_wall"], rows)
    w.stack.currentWidget().ensureWidgetVisible(w.bl_summary)
    pump(10)
    grab(left_panel(), "11_bl_sonuc_tablosu_swirler")

# ---------------------------------------------------------------- periodic sector + layers -> old method (run/periodic/a30)
A30 = os.path.join(ROOT, "run", "periodic", "a30.step")
if os.path.isfile(A30):
    wd3 = WD + "_a30"
    shutil.rmtree(wd3, ignore_errors=True)
    w.errs.clear()
    w.ed_geom.setText(A30)
    w.ed_workdir.setText(wd3)
    w.import_geometry()
    wait()
    w.state["zones"] = [{"name": n, "type": t, "faces": [f]} for n, t, f in
                        (("hub", "wall", 1), ("inlet", "patch", 2), ("outlet", "patch", 5), ("per1", "patch", 3),
                         ("per2", "patch", 4), ("shroud", "wall", 7), ("vane", "wall", 6))]
    w._refresh_lists()
    w.sp_min.setValue(0.5)
    w.sp_max.setValue(3.0)
    w.add_periodic({"a": "per1", "b": "per2", "kind": "rotational", "origin": [0, 0, 0], "axis": [1, 0, 0],
                    "angle": 30.0, "shift": [0, 0, 0]}, validate=False)
    w.grp_layers.setChecked(True)
    w.cb_bl_algo.setCurrentIndex(w.cb_bl_algo.findData("first"))
    w.cb_bl_mode.setCurrentIndex(w.cb_bl_mode.findData("transition"))
    w.task_list.setCurrentRow(g.T_LAYERS)
    pump(10)
    chk("a30: periodic notice shown in the layer panel", w.lbl_bl_notice.isVisible() and "ESKİ YÖNTEMLE" in
        w.lbl_bl_notice.text(), w.lbl_bl_notice.text())
    grab(left_panel(), "12_katman_periyodik_a30")
    w.apply_layers()
    w.generate_surface()
    wait()
    w.task_list.setCurrentRow(g.T_VOLUME)
    w.generate_volume()
    wait()
    cfg = open(os.path.join(wd3, "mesh.cfg")).read()
    chk("a30: mesh.cfg has 'layerMethod legacy'", "layerMethod legacy" in cfg.splitlines(),
        [l for l in cfg.splitlines() if l.startswith("layer")])
    chk("a30: volume mesh", w.mesh is not None and w.status[g.T_VOLUME] == "done", (w.errs, w.status))
    chk("a30: stage list notes the old order", w.stage_list.lbl_note.isVisible() and "Eski yöntem" in
        w.stage_list.lbl_note.text(), w.stage_list.lbl_note.text())
    chk("a30: summary explains the missing table", "Eski yöntem" in w.bl_summary.lbl_info.text(),
        w.bl_summary.lbl_info.text())
    w.stack.currentWidget().ensureWidgetVisible(w.stage_list)
    pump(10)
    grab(left_panel(), "13_asamalar_eski_yontem_a30")

print("\n%d failure(s)" % len(fails), fails)
w.close()
sys.exit(1 if fails else 0)
