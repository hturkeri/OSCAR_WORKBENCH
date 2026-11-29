"""Slice 1 shell tests: layout, persistence, enable/disable rules, 1366x768 / high-DPI geometry, workflow status
transitions, viewer preferences, cancel of a running job, project loading. Real rendering:

    xvfb-run -a -s "-screen 0 1920x1080x24" python3 bench/test_shell.py

The geometry checks are repeated in child processes with QT_SCALE_FACTOR=1.25 and 1.5 (window = 1366x768 physical
pixels, i.e. 1093x614 and 911x512 logical pixels)."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))
sys.path.insert(0, ROOT)
SET_DIR = "/tmp/s1_test_shell_settings_%d" % os.getpid()
os.environ["POLYMESHER_SETTINGS_DIR"] = SET_DIR
shutil.rmtree(SET_DIR, ignore_errors=True)
from PyQt5 import QtCore, QtWidgets  # noqa: E402
from PyQt5.QtCore import Qt  # noqa: E402

for attr in ("AA_EnableHighDpiScaling", "AA_UseHighDpiPixmaps"):
    QtWidgets.QApplication.setAttribute(getattr(Qt, attr), True)
import numpy as np  # noqa: E402
import vtk  # noqa: E402
from vtk.util import numpy_support as nps  # noqa: E402

import polymesher_gui as g  # noqa: E402
from pmgui.settings import ViewerPrefs  # noqa: E402

MODE = sys.argv[1] if len(sys.argv) > 1 else "all"
app = QtWidgets.QApplication([])
fails = []
STEP = os.path.join(ROOT, "run", "kutu_silindir.step")
OUT = "/tmp/s1_test_shell_%d" % os.getpid()


def chk(name, ok, extra=None):
    print(("PASS " if ok else "FAIL ") + name + (("  " + str(extra)) if extra is not None else ""))
    if not ok:
        fails.append(name)


def pump(n=10, dt=0.01):
    for _ in range(n):
        app.processEvents()
        time.sleep(dt)


def wait(w, t=600):
    t0 = time.time()
    while (w.proc is not None or w._boi_pending) and time.time() - t0 < t:
        app.processEvents()
        time.sleep(0.02)
    pump(20)


def mk(size=(1500, 920)):
    w = g.MainWindow()
    w.errs = []
    w._error = lambda m, *a, **k: w.errs.append(m)
    w._close_without_asking = True
    w.backend = os.path.join(ROOT, "polyMesher")
    w.move(0, 0)
    w.resize(*size)
    w.show()
    pump(20)
    return w


def import_kutu(w, name):
    wd = os.path.join(OUT, name)
    shutil.rmtree(wd, ignore_errors=True)
    w.ed_geom.setText(STEP)
    w.ed_workdir.setText(wd)
    w.import_geometry()
    wait(w)
    return wd


# ------------------------------------------------------------------ helpers: rules / geometry walks
INTERNAL_PARENTS = (QtWidgets.QTabBar, QtWidgets.QScrollBar, QtWidgets.QAbstractSpinBox, QtWidgets.QComboBox,
                    QtWidgets.QDialogButtonBox, QtWidgets.QMenu, QtWidgets.QMenuBar, QtWidgets.QStatusBar.__base__)


def _internal(b):
    if b.objectName().startswith("qt_"):
        return True
    p = b.parent()
    return isinstance(p, (QtWidgets.QTabBar, QtWidgets.QScrollBar, QtWidgets.QAbstractSpinBox, QtWidgets.QComboBox))


def action_connected(a):
    return a.receivers(a.triggered) + a.receivers(a.toggled) > 0


def rule_walk(w, label):
    """Every enabled button / action has a slot; every disabled one explains why in its tooltip."""
    bad_slot, bad_tip, n = [], [], 0
    for b in w.findChildren(QtWidgets.QAbstractButton):
        if _internal(b) or not isinstance(b, (QtWidgets.QPushButton, QtWidgets.QToolButton, QtWidgets.QCheckBox)):
            continue
        n += 1
        name = b.text() or b.accessibleName() or b.objectName()
        if isinstance(b, QtWidgets.QToolButton) and b.defaultAction() is not None:
            a = b.defaultAction()
            ok_slot = action_connected(a)
        else:
            ok_slot = b.receivers(b.clicked) + b.receivers(b.toggled) + b.receivers(b.pressed) > 0
        if b.isEnabled() and not ok_slot:
            bad_slot.append(name)
        if not b.isEnabled() and "Kullanılamıyor" not in b.toolTip() and not (b.parentWidget() and not b.parentWidget().isEnabled()):
            bad_tip.append(name)
    for a in w.findChildren(QtWidgets.QAction):
        if a.isSeparator() or a.menu() is not None or not a.text():
            continue
        n += 1
        if a.isEnabled() and not action_connected(a):
            bad_slot.append("action " + a.text())
        if not a.isEnabled() and "Kullanılamıyor" not in a.toolTip():
            bad_tip.append("action " + a.text())
    chk(f"[{label}] enabled controls have a slot ({n} checked)", not bad_slot, bad_slot)
    chk(f"[{label}] disabled controls explain why", not bad_tip, bad_tip)


def inside(child, parent_rect, tol=1):
    r = child.geometry()
    return (r.left() >= parent_rect.left() - tol and r.top() >= parent_rect.top() - tol and
            r.right() <= parent_rect.right() + tol and r.bottom() <= parent_rect.bottom() + tol)


def in_scroll_page(wdg, stop):
    p = wdg.parentWidget()
    while p is not None and p is not stop:
        if p.objectName() in ("taskPage", "ribbonInner"):
            return True
        p = p.parentWidget()
    return False


def geometry_checks(w, label):
    """At the current window size: nothing of the left panel / ribbon is clipped by its parent, buttons are not
    narrower than their minimum (no elided text), the task settings need no horizontal scrolling, the action row of
    every task is fully visible in the window."""
    pump(20)
    clipped = []
    for root in (w.left_tabs, w.ribbon):
        for wdg in root.findChildren(QtWidgets.QWidget):
            if not wdg.isVisible() or wdg.parentWidget() is None or wdg.isWindow():
                continue
            par = wdg.parentWidget()
            if isinstance(par, (QtWidgets.QAbstractScrollArea,)) or par.objectName() in ("qt_scrollarea_viewport",):
                continue
            if isinstance(wdg, QtWidgets.QAbstractScrollArea) or wdg.objectName().startswith("qt_"):
                continue
            if isinstance(par, (QtWidgets.QAbstractSpinBox, QtWidgets.QComboBox, QtWidgets.QTabBar)):
                continue
            if not inside(wdg, par.rect()):
                clipped.append(f"{type(wdg).__name__}:{wdg.objectName() or getattr(wdg, 'text', lambda: '')()}")
            if isinstance(wdg, QtWidgets.QAbstractButton) and wdg.width() < wdg.minimumSizeHint().width() - 1:
                clipped.append(f"narrow {type(wdg).__name__}:{wdg.text()} {wdg.width()}<{wdg.minimumSizeHint().width()}")
    chk(f"[{label}] left panel / ribbon widgets inside their parents, no squeezed buttons", not clipped, clipped[:8])
    ribbon_ok = w.ribbon.inner.minimumSizeHint().height() <= w.ribbon.viewport().height() + 1
    chk(f"[{label}] ribbon content not clipped vertically (scrolls horizontally if needed)", ribbon_ok,
        (w.ribbon.inner.minimumSizeHint().height(), w.ribbon.viewport().height()))
    win = w.rect()
    bad_rows, hscroll = [], []
    for i in range(len(g.TASKS)):
        w.task_list.setCurrentRow(i)
        pump(5)
        row = w.action_stack.currentWidget()
        for b in row.findChildren(QtWidgets.QPushButton):
            tl = b.mapTo(w, QtCore.QPoint(0, 0))
            r = QtCore.QRect(tl, b.size())
            if not (b.isVisible() and win.contains(r) and b.width() >= b.minimumSizeHint().width() - 1):
                bad_rows.append(f"{i}:{b.text()} {r.getRect()} vis={b.isVisible()}")
        sc = w.stack.currentWidget()
        if sc.horizontalScrollBar().isVisible():
            hscroll.append(i)
    chk(f"[{label}] action row of every task fully visible", not bad_rows, bad_rows)
    chk(f"[{label}] task settings need no horizontal scrolling", not hscroll, hscroll)
    tl = w.viewer.mapTo(w, QtCore.QPoint(0, 0))
    chk(f"[{label}] 3D view has a usable size", w.viewer.width() >= 200 and w.viewer.height() >= 150 and
        win.contains(QtCore.QRect(tl, w.viewer.size())), (w.viewer.width(), w.viewer.height()))


def bg_pixels(w):
    v = w.viewer
    v.render_now()
    f = vtk.vtkWindowToImageFilter()
    f.SetInput(v.rw)
    f.ReadFrontBufferOff()
    f.Update()
    img = f.GetOutput()
    W, H, _ = img.GetDimensions()
    a = nps.vtk_to_numpy(img.GetPointData().GetScalars()).reshape(H, W, -1)[:, :, :3].astype(int)
    return a  # row 0 = bottom


def files_hash(d):
    h = hashlib.sha1()
    for n in sorted(os.listdir(d)):
        with open(os.path.join(d, n), "rb") as f:
            h.update(f.read())
    return h.hexdigest()


# ================================================================== geometry-only child mode (scaled)
if MODE == "geometry":
    scale = float(os.environ.get("QT_SCALE_FACTOR", "1"))
    w = mk((int(1366 / scale), int(768 / scale)))
    lab = f"1366x768 @ {int(scale * 100)} %"
    geometry_checks(w, lab + " empty")
    import_kutu(w, "geo")
    w.generate_surface()
    wait(w)
    geometry_checks(w, lab + " with mesh")
    w.close()
    print("FAILED:" if fails else "ALL PASSED", fails)
    sys.exit(1 if fails else 0)

# ================================================================== 1) layout regions, resizable panels
w = mk()
mb = [a.text().replace("&", "") for a in w.menuBar().actions()]
chk("menu bar: Dosya Sınır Mesh Görünüm Rapor Yardım", mb == ["Dosya", "Sınır", "Mesh", "Görünüm", "Rapor", "Yardım"], mb)
titles = [gr.title.text() for gr in w.ribbon.groups]
chk("ribbon groups", titles[:4] == ["Dosya", "Mesh", "Sınırlar", "Kesit Düzlemleri"] and "Görünüm" in titles and
    "Gösterim" in titles and "Fare" in titles, titles)
chk("left tabs İş Akışı / Ağaç", [w.left_tabs.tabText(i) for i in range(2)] == ["İş Akışı", "Ağaç"])
chk("workflow tree has 7 tasks", w.task_list.topLevelItemCount() == 7)
chk("3D view right of the left panel, console below the view",
    w.viewer.mapTo(w, QtCore.QPoint(0, 0)).x() >= w.left_tabs.width() and
    w.console.mapTo(w, QtCore.QPoint(0, 0)).y() > w.viewer.mapTo(w, QtCore.QPoint(0, 0)).y() + w.viewer.height() - 2)
ft = w.cb_workflow.model().item(1)
chk("fault-tolerant workflow shown as not supported", not ft.isEnabled() and "desteklenmiyor" in ft.text().lower()
    and ft.toolTip())
s0 = w.split_main.sizes()
w.split_main.setSizes([s0[0] + 80, s0[1] - 80])
w.split_right.setSizes([500, 260])
w.split_left.setSizes([180, 500])
pump()
chk("panels resizable by splitters", abs(w.split_main.sizes()[0] - (s0[0] + 80)) <= 2 and
    abs(w.split_right.sizes()[1] - 260) <= 30, (w.split_main.sizes(), w.split_right.sizes()))
saved = (w.split_main.sizes(), w.split_right.sizes(), w.split_left.sizes())
w.left_tabs.setCurrentIndex(1)
rule_walk(w, "empty project")
blocked = [w.display_status(i) for i in range(7)]
chk("before import: import pending, others blocked", blocked == ["pending"] + ["blocked"] * 6, blocked)
chk("blocked task tooltip names the reason", "Önce geometriyi içe aktarın" in w.task_list.topLevelItem(4).toolTip(0))
chk("disabled surface button explains why", not w.btn_surface.isEnabled() and
    "Önce geometriyi içe aktarın" in w.btn_surface.toolTip(), w.btn_surface.toolTip())
sc = w.shortcut_list()
chk("shortcut list (Yardım > Kısayollar)", len(sc) > 20 and all(k for k, _ in sc[:20]), sc[:3])
names = [x.accessibleName() for x in (w.task_list, w.viewer, w.console, w.display_mode, w.clip_box, w.cb_workflow,
                                      w.sp_min, w.sp_max, w.btn_surface, w.btn_volume)]
chk("accessible names of main controls", all(names), names)
chk("units / ranges on numeric fields", w.sp_max.suffix().strip() == "mm" and "Geçerli aralık" in w.sp_max.toolTip()
    and w.sp_curv.suffix().strip() == "°", (w.sp_max.suffix(), w.sp_max.toolTip()[-40:]))
# viewer preferences: uniform background colour, saved per user
p = ViewerPrefs(bg_style="uniform", bg1="#204060", bg2="#FFFFFF", wall="#A0B0C0", edge="#102030", edge_width=2.0,
                projection="parallel", axes=False)
w.apply_viewer_prefs(p)
pump()
bg = w.viewer.ren.GetBackground()
chk("preferences change the VTK background (uniform)", not w.viewer.ren.GetGradientBackground() and
    np.allclose(bg, (0x20 / 255, 0x40 / 255, 0x60 / 255), atol=1e-3), bg)
w.close()
pump()

# ================================================================== 2) persistence across instances
w = mk()
chk("active left tab restored", w.left_tabs.currentIndex() == 1)
w.left_tabs.setCurrentIndex(0)  # the hidden workflow tab gets its final size when shown
pump()
chk("splitter sizes restored", all(abs(a - b) <= 3 for s1, s2 in zip(saved, (w.split_main.sizes(), w.split_right.sizes(),
                                                                         w.split_left.sizes())) for a, b in zip(s1, s2)),
    (saved, w.split_main.sizes(), w.split_right.sizes(), w.split_left.sizes()))
bg = w.viewer.ren.GetBackground()
chk("preferences survive a restart", w.prefs.bg_style == "uniform" and np.allclose(bg, (0x20 / 255, 0x40 / 255, 0x60 / 255),
                                                                                    atol=1e-3)
    and w.viewer.is_parallel() and not w.act["persp"].isChecked() and
    abs(w.viewer.actor.GetProperty().GetLineWidth() - 2.0) < 1e-6, (w.prefs, bg))
px = bg_pixels(w)
chk("uniform background rendered", np.abs(px[5, 5] - (0x20, 0x40, 0x60)).max() <= 3, px[5, 5])
w.apply_viewer_prefs(ViewerPrefs())  # defaults again

# ================================================================== 3) workflow statuses and dependencies
wd = import_kutu(w, "status")
chk("import ok", w.cad is not None and not w.errs, w.errs)
st = [w.display_status(i) for i in range(7)]
chk("after import: import done, rest pending (none blocked)", st[0] == "done" and all(s == "pending" for s in st[1:]), st)
rule_walk(w, "geometry imported")
geometry_checks(w, "1500x920")
w.task_list.setCurrentRow(g.T_ZONES)
w.selection = [sorted(w.faces)[0]]
w.assign_selection("inlet", "inlet")
chk("zones done", w.status[g.T_ZONES] == "done")
w.generate_surface()
wait(w)
chk("surface done", w.status[g.T_SURFACE] == "done" and w.surf is not None, (w.status, w.errs))
w.apply_layers()
w.generate_volume()
wait(w)
chk("volume done", w.status[g.T_VOLUME] == "done" and w.mesh is not None, (w.status, w.errs))
rule_walk(w, "volume mesh")
w.clip_box.setChecked(True)
w.clip_axis.setCurrentIndex(1)
w.clip_slider.setValue(40)
w.chk_transp.setChecked(True)
pump(10)
before = list(w.status)
cam = w.viewer.ren.GetActiveCamera()
w.viewer.view("+X")
w.viewer.zoom_at(100, 100, 1.5)
w.viewer.camera_step(-1)
pump()
chk("camera moves change no status", w.status == before and w.status[g.T_VOLUME] == "done", w.status)
chk("camera history: previous view", w.act["next"].isEnabled())
# preferences do not reset camera / clip / opacity / selection
pos0, fp0 = cam.GetPosition(), cam.GetFocalPoint()
w.selection = [sorted(w.faces)[1]]
w.apply_viewer_prefs(ViewerPrefs(bg_style="diagonal", bg1="#000080", bg2="#FFFFFF"))
pump()
chk("preferences keep camera, clip, opacity, selection", np.allclose(cam.GetPosition(), pos0) and
    np.allclose(cam.GetFocalPoint(), fp0) and w.clip_box.isChecked() and w.clip_slider.value() == 40 and
    abs(w.viewer.actor.GetProperty().GetOpacity() - 0.45) < 1e-6 and w.selection == [sorted(w.faces)[1]])
px = bg_pixels(w)
H, W_ = px.shape[:2]
tl, br = px[H - 3, 2], px[2, W_ - 3]
chk("diagonal gradient rendered (top left dark blue, bottom right white)", tl[2] > 90 and tl[0] < 40 and br.min() > 225,
    (tl, br))
w.apply_viewer_prefs(ViewerPrefs(bg_style="horizontal", bg1="#000080", bg2="#FFFFFF"))
px = bg_pixels(w)
lft, rgt = px[H // 2, 2], px[H // 2, W_ - 3]
chk("left-right gradient rendered", lft[0] < 40 and rgt.min() > 225, (lft, rgt))
w.apply_viewer_prefs(ViewerPrefs())
px = bg_pixels(w)
top, bot = px[H - 3, W_ // 2], px[2, W_ // 2]
chk("default top-bottom gradient #CCD3E3 -> #FFFFFF", np.abs(top - (0xCC, 0xD3, 0xE3)).max() <= 6 and bot.min() >= 248,
    (top, bot))
w.chk_transp.setChecked(False)
w.selection = []
# surface parameter -> surface and volume stale, nothing else
w.sp_max.setValue(w.sp_max.value() * 0.9)
pump()
st = list(w.status)
chk("max size change: surface + volume stale only", st[g.T_SURFACE] == "stale" and st[g.T_VOLUME] == "stale" and
    all(st[i] == "done" for i in (0, 1, 2, 3, 5)), st)
w.display_mode.setCurrentIndex(2)
pump()
chk("stale volume: visible notice in view header and 3D view", w.lbl_stale.isVisible() and "güncel değil" in
    w.lbl_stale.text() and w.viewer.notice.GetVisibility() == 1, w.lbl_stale.text())
chk("stale task shows text + icon", w.task_list.topLevelItem(g.T_VOLUME).text(1) == "Güncel değil")
w.generate_surface()
wait(w)
w.generate_volume()
wait(w)
chk("regenerated: all done, notice gone", all(s == "done" for s in w.status) and not w.lbl_stale.isVisible(), w.status)
# boundary-layer parameter -> only volume stale
w.sp_bl_n.setValue(w.sp_bl_n.value() + 1)
pump()
st = list(w.status)
chk("BL change: only volume stale", st[g.T_VOLUME] == "stale" and all(st[i] == "done" for i in range(6)), st)
# zone change -> volume stale; surface stays (no periodic pair / face size refers to zones)
w.generate_volume()
wait(w)
w.selection = [sorted(w.faces)[1]]
w.assign_selection("outlet", "outlet")
st = list(w.status)
chk("zone change: volume stale, surface still done", st[g.T_VOLUME] == "stale" and st[g.T_SURFACE] == "done", st)
w.generate_volume()
wait(w)
chk("volume done again", w.status[g.T_VOLUME] == "done", w.status)

# ================================================================== 4) cancel a running volume job
pm_dir = os.path.join(wd, "foamCase", "constant", "polyMesh")
h0 = files_hash(pm_dir)
mesh0 = w.mesh
cells0 = w.viewer.n_cells()
msh0 = hashlib.sha1(open(os.path.join(wd, "mesh.msh"), "rb").read()).hexdigest()
w.sp_max.setValue(w.sp_max.value() * 0.35)  # finer: the run takes long enough to be cancelled
w.sp_min.setValue(w.sp_min.value() * 0.35)
w.generate_volume()
t0 = time.time()
while w.proc is not None and time.time() - t0 < 1.5:
    app.processEvents()
    time.sleep(0.02)
running_shown = w.display_status(g.T_VOLUME) == "running" and w.task_list.topLevelItem(g.T_VOLUME).text(1).startswith(
    "Çalışıyor") and w.act["cancel"].isEnabled()
was_running = w.proc is not None
w.cancel_job()
wait(w)
chk("job was running and shown as running (elapsed time)", was_running and running_shown,
    w.task_list.topLevelItem(g.T_VOLUME).text(1))
chk("cancel: process gone, previous mesh object still displayed", w.proc is None and w.mesh is mesh0 and
    w.viewer.n_cells() == cells0)
chk("cancel: previous OpenFOAM / Fluent mesh on disk unchanged", files_hash(pm_dir) == h0 and
    hashlib.sha1(open(os.path.join(wd, "mesh.msh"), "rb").read()).hexdigest() == msh0)
chk("cancel: staging folder removed", not os.path.exists(os.path.join(wd, g.STAGE_DIR)))
chk("cancel: volume stays stale (not running, not done)", w.status[g.T_VOLUME] == "stale" and
    w.display_status(g.T_VOLUME) == "stale", w.status)
chk("cancel logged", "İptal edildi" in w.console.toPlainText())
chk("cancel button disabled again with reason", not w.act["cancel"].isEnabled() and "Çalışan bir iş yok" in
    w.act["cancel"].toolTip())

# ================================================================== 4b) visibility: hide / isolate / show all
w.display_mode.setCurrentIndex(0)
pump()
n_all = w.viewer.n_cells()
inlet_face = w._zone_faces("inlet")[0]
w.selection = [inlet_face]
w._update_selection_label()
chk("hide enabled with a selection", w.act["hide"].isEnabled() and not w.act["showall"].isEnabled())
w.act["hide"].trigger()
pump()
n_hid = w.viewer.n_cells()
chk("hide: zone of the selected face hidden", w._hidden_zone_names() == {"inlet"} and n_hid < n_all and
    w.act["showall"].isEnabled(), (w._hidden_zone_names(), n_all, n_hid))
w.selection = [inlet_face]
w.act["showall"].trigger()
w.act["isolate"].trigger()
pump()
chk("isolate: only that zone visible", w._hidden_zone_names() == set(w.all_zone_names()) - {"inlet"} and
    0 < w.viewer.n_cells() < n_hid, w._hidden_zone_names())
w.act["showall"].trigger()
pump()
chk("show all", not w._hidden_zone_names() and w.viewer.n_cells() == n_all)
png = os.path.join(OUT, "shot.png")
w.viewer.screenshot(png)
chk("screenshot to PNG", os.path.getsize(png) > 1000)
w.selection = []

# ================================================================== 5) project files: save/load with results, old JSON
w.sp_max.setValue(w.sp_max.value() / 0.35)
w.sp_min.setValue(w.sp_min.value() / 0.35)
w.generate_surface()
wait(w)
w.generate_volume()
wait(w)
pj = os.path.join(wd, "project.json")
w.project_file = pj
w._save_project()
rec = json.load(open(pj))
chk("project file keeps the old keys + workflow record", all(k in rec for k in g.default_state()) and
    rec["workflow"]["status"] == ["done"] * 7, rec.get("workflow", {}).get("status"))
w.close()
pump()
w2 = mk()
w2.load_project(pj)
wait(w2)
pump(20)
chk("reloaded project: statuses and meshes restored", w2.status == ["done"] * 7 and w2.surf is not None and
    w2.mesh is not None and w2.display_mode.currentIndex() == 2, (w2.status, w2.errs))
w2.close()
old = {"geometry": STEP, "unit": "mm", "workdir": os.path.join(OUT, "old"), "zones": [{"name": "inlet", "type": "inlet",
                                                                                      "faces": [1]}],
       "periodics": [], "local": [{"kind": "boi", "size": 1.0, "zone": "", "body": 1, "box": [0, 0, 0, 1, 1, 1]}],
       "sizing": {"minSize": 0.05, "maxSize": 1.2, "growth": 1.2, "curvAngle": 18.0},
       "layers": {"enabled": True, "method": "smooth-transition", "n": 3, "growth": 1.2, "transition": 0.272,
                  "firstHeight": 0.1, "zones": []},
       "volume": {"maxNonOrtho": 70.0, "maxSkew": 4.0, "featureAngle": 40.0, "foamCase": "foamCase", "fluent": False,
                  "fluentFile": "mesh.msh", "faceTetPolish": True}}
op = os.path.join(OUT, "old_project.json")
json.dump(old, open(op, "w"))
w3 = mk()
w3.load_project(op)
wait(w3)
chk("old project JSON loads (zones kept, BOI source migrated, statuses)", w3.cad is not None and
    [z["name"] for z in w3.state["zones"]] == ["inlet"] and w3.state["local"][0]["source"] == "box" and
    w3.status[g.T_IMPORT] == "done" and w3.status[g.T_ZONES] == "done" and w3.state["sizing"]["faceSizing"] == "auto",
    (w3.status, w3.errs))
w3.close()

# ================================================================== 6) 1366x768, and 125 % / 150 % in child processes
w4 = mk((1366, 768))
import_kutu(w4, "small")
geometry_checks(w4, "1366x768 @ 100 %")
w4.close()
for sc in ("1.25", "1.5"):
    env = dict(os.environ, QT_SCALE_FACTOR=sc)
    r = subprocess.run([sys.executable, os.path.abspath(__file__), "geometry"], env=env, capture_output=True, text=True,
                       timeout=600)
    lines = [l for l in r.stdout.splitlines() if l.startswith(("PASS", "FAIL"))]
    for l in lines:
        print("  " + l)
    chk(f"geometry checks at QT_SCALE_FACTOR={sc}", r.returncode == 0 and lines, r.stdout[-600:] + r.stderr[-600:])

shutil.rmtree(SET_DIR, ignore_errors=True)
print("FAILED:" if fails else "ALL PASSED", fails)
sys.exit(1 if fails else 0)
