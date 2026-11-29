"""End-to-end check of the saved surface mesh in the GUI (surfaceSave / surfaceLoad, docs/yuzey_yeniden_kullanim.md)
with the real backend on run/kutu_silindir.step, in the style of bench/e2e_bl.py, plus a screenshot for
docs/yuzey_yeniden_kullanim/.

    xvfb-run -a -s "-screen 0 1600x1000x24" python3 bench/e2e_yuzey_yeniden.py [outdir]

1. surface step -> the saved surface (surface.pmsurf) is committed next to surface.vtk;
   volume step -> surfaceLoad in mesh.cfg, the backend re-uses it: '[SURFACE] yeniden_kullanim=evet', the stage list
   shows 'Yüzey ... (yeniden kullanıldı)' and the note / console line 'Yüzey ağı yeniden kullanıldı';
2. a surface setting changed (maximum size), volume step without a new surface step -> the backend meshes the surface
   again and says why ('Yüzey ağı yeniden üretildi: yüzey ayarları değişti: maxSize'); the volume run saves the new
   surface;
3. only a boundary-layer setting changed (number of layers) -> volume step re-uses the surface again;
4. the re-used run's mesh files are byte-identical to the run that meshed the surface itself with the same settings.
Exit code 1 when a check fails."""
import filecmp
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))
sys.path.insert(0, ROOT)
os.environ["POLYMESHER_SETTINGS_DIR"] = "/tmp/e2e_yy_settings_%d" % os.getpid()
shutil.rmtree(os.environ["POLYMESHER_SETTINGS_DIR"], ignore_errors=True)
from PyQt5 import QtCore, QtGui, QtWidgets  # noqa: E402

import polymesher_gui as g  # noqa: E402

OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "docs", "yuzey_yeniden_kullanim")
os.makedirs(OUT, exist_ok=True)
WD = "/tmp/e2e_yy_wd_%d" % os.getpid()
shutil.rmtree(WD, ignore_errors=True)
app = QtWidgets.QApplication([])
fails = []
console = []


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
_log = w.log
w.log = lambda t: (console.append(t), _log(t))
w.move(0, 0)
w.resize(1500, 920)
w.show()
pump(40)


def wait(limit=900):
    t0 = time.time()
    while (w.proc is not None or w._boi_pending) and time.time() - t0 < limit:
        app.processEvents()
        time.sleep(0.01)
    pump(30)


def grab(widget, name):
    pump(10)
    w.viewer.render_now()
    pump(5)
    root = "/tmp/e2e_yy_root_%d.png" % os.getpid()
    os.system(f"import -window root {root}")
    full = QtGui.QImage(root)
    r = widget.devicePixelRatioF()
    o = widget.mapToGlobal(QtCore.QPoint(0, 0))
    img = full.copy(int(o.x() * r), int(o.y() * r), int(widget.width() * r), int(widget.height() * r))
    path = os.path.join(OUT, name + ".png")
    img.save(path)
    os.remove(root)
    print("saved", path, img.width(), img.height())
    return path


def left_panel():
    return w.stack.parentWidget()


def run_volume():
    del console[:]
    w.task_list.setCurrentRow(g.T_VOLUME)
    w.generate_volume()
    wait()
    out = "\n".join(console)
    reuse = w._bl_log.surface_reuse if w._bl_log else None
    return reuse, w.stage_list.states().get("SURFACE", ""), w.stage_list.lbl_note.text(), out


def keep_mesh(tag):
    """copy of the committed polyMesh + Fluent file (for the byte comparison)"""
    dst = os.path.join(WD + "_kopya", tag)
    shutil.rmtree(dst, ignore_errors=True)
    shutil.copytree(os.path.join(WD, "foamCase", "constant", "polyMesh"), os.path.join(dst, "polyMesh"))
    if os.path.isfile(os.path.join(WD, "mesh.msh")):
        shutil.copy(os.path.join(WD, "mesh.msh"), dst)
    return dst


# ---------------------------------------------------------------- import + surface step
w.ed_geom.setText(os.path.join(ROOT, "run", "kutu_silindir.step"))
w.ed_workdir.setText(WD)
w.import_geometry()
wait()
chk("geometry imported", bool(w.faces) and not w.errs, w.errs)
w.task_list.setCurrentRow(g.T_SURFACE)
w.generate_surface()
wait()
chk("surface mesh", w.surf is not None and not w.errs, w.errs)
save = os.path.join(WD, g.SURF_SAVE)
chk("surface step: saved surface committed next to surface.vtk", os.path.isfile(save) and
    os.path.isfile(os.path.join(WD, "surface.vtk")) and not os.path.exists(os.path.join(WD, g.STAGE_DIR, g.SURF_SAVE)))
chk("surface run copy has surfaceSave", "surfaceSave .pm_stage/surface.pmsurf" in w._cfg_lines(True, staged=True))

# ---------------------------------------------------------------- 1. volume step re-uses the surface
reuse, st, note, out = run_volume()
chk("1: volume mesh", w.mesh is not None and w.status[g.T_VOLUME] == "done", (w.errs, w.status))
chk("1: mesh.cfg (user copy) has surfaceLoad", "surfaceLoad surface.pmsurf" in open(os.path.join(WD, "mesh.cfg")).read())
chk("1: backend re-used the saved surface", bool(reuse) and reuse["kullanildi"], reuse)
chk("1: stage list 'Yüzey ... (yeniden kullanıldı)'", st.endswith("(yeniden kullanıldı)"), st)
chk("1: note 'Yüzey ağı yeniden kullanıldı'", "Yüzey ağı yeniden kullanıldı" in note and w.stage_list.lbl_note.isVisible(), note)
chk("1: console line", "Yüzey ağı yeniden kullanıldı" in out, out[-300:])
w.stack.currentWidget().ensureWidgetVisible(w.stage_list)
pump(10)
shot = grab(left_panel(), "01_hacim_yuzey_yeniden_kullanildi")
mesh1 = keep_mesh("1_yeniden")

# ---------------------------------------------------------------- 2. surface setting changed -> meshed again
w.task_list.setCurrentRow(g.T_SURFACE)
w.sp_max.setValue(w.sp_max.value() * 0.9)
pump(5)
reuse, st, note, out = run_volume()
chk("2: volume mesh", w.mesh is not None and w.status[g.T_VOLUME] == "done", (w.errs, w.status))
chk("2: backend meshed the surface again", bool(reuse) and not reuse["kullanildi"], reuse)
chk("2: reason names maxSize", bool(reuse) and "maxSize" in reuse["neden"], reuse)
chk("2: stage list '(yeniden üretildi)'", st.endswith("(yeniden üretildi)"), st)
chk("2: note 'Yüzey ağı yeniden üretildi: yüzey ayarları değişti: maxSize'",
    "Yüzey ağı yeniden üretildi: yüzey ayarları değişti: maxSize" in note, note)
w.stack.currentWidget().ensureWidgetVisible(w.stage_list)
pump(10)
grab(left_panel(), "02_hacim_yuzey_yeniden_uretildi")
mesh2 = keep_mesh("2_uretildi")

# ---------------------------------------------------------------- 3. only a BL setting changed -> re-used
w.task_list.setCurrentRow(g.T_LAYERS)
w.sp_bl_n.setValue(w.sp_bl_n.value() - 1)
w.apply_layers()
pump(5)
reuse, st, note, out = run_volume()
chk("3: volume mesh", w.mesh is not None and w.status[g.T_VOLUME] == "done", (w.errs, w.status))
chk("3: backend re-used the surface (saved by run 2)", bool(reuse) and reuse["kullanildi"], reuse)
chk("3: stage list '(yeniden kullanıldı)'", st.endswith("(yeniden kullanıldı)"), st)

# ---------------------------------------------------------------- 4. byte identity: run 3 settings, surface meshed fresh
os.remove(save)
w.task_list.setCurrentRow(g.T_VOLUME)
mesh3 = keep_mesh("3_yeniden")
reuse, st, note, out = run_volume()
chk("4: no saved surface -> no surfaceLoad line, no re-use line", reuse is None and
    "surfaceLoad" not in open(os.path.join(WD, "mesh.cfg")).read(), reuse)
mesh4 = keep_mesh("4_taze")
same = []
for f in sorted(os.listdir(os.path.join(mesh3, "polyMesh"))):
    same.append((f, filecmp.cmp(os.path.join(mesh3, "polyMesh", f), os.path.join(mesh4, "polyMesh", f), shallow=False)))
if os.path.isfile(os.path.join(mesh3, "mesh.msh")):
    same.append(("mesh.msh", filecmp.cmp(os.path.join(mesh3, "mesh.msh"), os.path.join(mesh4, "mesh.msh"), shallow=False)))
chk("4: re-used run == fresh run, byte for byte (polyMesh files, Fluent .msh)", all(s for _, s in same) and len(same) >= 5, same)
chk("4: volume run saved the surface again", os.path.isfile(save))

print("\n%d failure(s)" % len(fails), fails)
shutil.rmtree(WD + "_kopya", ignore_errors=True)
w.close()
sys.exit(1 if fails else 0)
