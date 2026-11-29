"""End-to-end check of the volume size field / volume transition / planarity / dual cleanup / surface option controls
with the real backend on run/kutu_silindir.step, plus screenshots for docs/ayar_gui/.

    xvfb-run -a -s "-screen 0 1600x1300x24" python3 bench/e2e_ayarlar.py [outdir]

Run 1: everything default -> the cfg has none of the new keywords, the stage list shows 'Yüz düzleştirme' between
'Poly kalite' and 'Denetim', the PLANAR result and the volume-transition summary fill in.
Run 2: maxVolumeRatio, sizeSources cap + capStart, featureEdges wall + surfaceImprove set through the widgets -> the cfg
lines, the backend accepts them, the summaries fill in (limit column, improvement lines, feature-edge decision).

Screenshots are taken from the X root window with ImageMagick 'import' (QWidget.grab gives noise in the VTK area).
Exit code 1 when a check fails."""
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))
sys.path.insert(0, ROOT)
os.environ["POLYMESHER_SETTINGS_DIR"] = "/tmp/e2e_ayar_settings_%d" % os.getpid()
shutil.rmtree(os.environ["POLYMESHER_SETTINGS_DIR"], ignore_errors=True)
from PyQt5 import QtCore, QtGui, QtWidgets  # noqa: E402

import polymesher_gui as g  # noqa: E402

OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "docs", "ayar_gui")
os.makedirs(OUT, exist_ok=True)
WD = "/tmp/e2e_ayar_wd_%d" % os.getpid()
shutil.rmtree(WD, ignore_errors=True)
app = QtWidgets.QApplication([])
fails = []

NEW_KEYS = ("surfaceCurvature", "surfaceGrowth", "gapCells", "gapAngle", "narrowFaceCells", "surfaceImprove",
            "maxVolumeRatio", "sizeSources", "capStart", "capThicknessRatio", "capGapCells", "sizeGrowth",
            "sizeFieldMode", "volumeSizeScale", "featureEdges", "planarFaces", "facePlanarTol", "planarSplit",
            "planarStrict", "edgeMerge", "smallFace", "smoothTarget", "smoothPerturb")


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
w.resize(1500, 1240)
w.show()
pump(40)


def wait(limit=600):
    t0 = time.time()
    while (w.proc is not None or w._boi_pending) and time.time() - t0 < limit:
        app.processEvents()
        time.sleep(0.01)
    pump(30)


def grab(widget, name):
    pump(10)
    w.viewer.render_now()
    pump(5)
    root = "/tmp/e2e_ayar_root_%d.png" % os.getpid()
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
    return w.stack.parentWidget()


def show(widget):
    w.stack.currentWidget().ensureWidgetVisible(widget, 0, 10)
    pump(15)


def show_top(widget):
    """Scroll so that the top of ``widget`` is at the top of the panel."""
    sc = w.stack.currentWidget()
    y = widget.mapTo(sc.widget(), QtCore.QPoint(0, 0)).y()
    sc.verticalScrollBar().setValue(max(0, y - 4))
    pump(15)


def scroll_top():
    w.stack.currentWidget().verticalScrollBar().setValue(0)
    pump(10)


def tooltip(widget, name):
    """Show the tooltip of ``widget`` and photograph the whole window (the tooltip is a separate top-level window)."""
    pos = widget.mapToGlobal(QtCore.QPoint(widget.width() // 2, widget.height()))
    QtWidgets.QToolTip.showText(pos, widget.toolTip(), widget)
    pump(25)
    grab(w, name)
    QtWidgets.QToolTip.hideText()
    pump(5)


def cfg_lines():
    return [l.strip() for l in open(os.path.join(WD, "mesh.cfg")).read().splitlines() if l.strip()]


def new_key_lines(lines):
    return [l for l in lines if l.split()[0] in NEW_KEYS]


# ---------------------------------------------------------------- import + default surface run
w.ed_geom.setText(os.path.join(ROOT, "run", "kutu_silindir.step"))
w.ed_workdir.setText(WD)
w.import_geometry()
wait()
chk("geometry imported", bool(w.faces) and not w.errs, w.errs)
w.task_list.setCurrentRow(g.T_SURFACE)
w.split_left.setSizes([170, 1100])
pump(20)
scroll_top()
grab(left_panel(), "01_yuzey_gelismis_kapali")
chk("surface: advanced group collapsed by default", not w.grp_surf_adv.isExpanded() and
    not w.grp_surf_adv.body.isVisible())
chk("growth label is 'Uzunluk büyüme oranı'", w.sp_growth.accessibleName() == "Uzunluk büyüme oranı")
w.generate_surface()
wait()
chk("default surface run", w.surf is not None and not w.errs, w.errs)
chk("surface cfg: no new keyword for defaults", not new_key_lines(
    [l.strip() for l in open(os.path.join(WD, "surface.cfg")).read().splitlines() if l.strip()]))
chk("surface summary hidden (no [SURF] lines with defaults)", w.surf_summary.isHidden())

# ---------------------------------------------------------------- run 1: everything default, volume run
w.task_list.setCurrentRow(g.T_LAYERS)
w.apply_layers()
w.task_list.setCurrentRow(g.T_VOLUME)
w.split_left.setSizes([170, 1100])
pump(20)
scroll_top()
grab(left_panel(), "10_hacim_gruplar_kapali")
chk("volume: three option groups collapsed", not any(x.isExpanded() for x in (w.grp_size_adv, w.grp_planar, w.grp_dual)))
# the three growth controls: separate widgets, labels and tooltips differ
tips = {w.sp_growth_vol.toolTip(), w.sp_vol_ratio.toolTip(), w.lbl_layer_growth.toolTip()}
chk("three growth controls have three different tooltips", len(tips) == 3)
chk("length growth tooltip: g^3 / 1.728", "g³" in w.sp_growth_vol.toolTip() and "1.728" in w.sp_growth_vol.toolTip())
chk("volume ratio tooltip: independent of the length growth", "bağımsız" in w.sp_vol_ratio.toolTip())
chk("layer growth tooltip cross-references the other two",
    "growthRate" in w.sp_bl_growth.toolTip() and "maxVolumeRatio" in w.sp_bl_growth.toolTip())
tooltip(w.sp_growth_vol, "11_buyume_uzunluk_ipucu")
tooltip(w.sp_vol_ratio, "12_buyume_hacim_orani_ipucu")
tooltip(w.lbl_layer_growth, "13_buyume_katman_ipucu")
for name, grp in (("14_hacim_boyut_alani_acik", w.grp_size_adv), ("15_yuz_duzlestirme_acik", w.grp_planar),
                  ("16_dual_temizligi_acik", w.grp_dual)):
    grp.setExpanded(True)
    show_top(grp)
    grab(left_panel(), name)
    grp.setExpanded(False)
w.chk_planar_strict.setChecked(True)
w.grp_planar.setExpanded(True)
show_top(w.grp_planar)
w.stack.currentWidget().ensureWidgetVisible(w.lbl_planar_warn, 0, 10)
pump(10)
grab(left_panel(), "17_planar_siki_uyarisi")
w.chk_planar_strict.setChecked(False)
w.grp_planar.setExpanded(False)
w.grp_size_adv.setExpanded(False)

w.generate_volume()
wait()
chk("run 1: volume mesh", w.mesh is not None and w.status[g.T_VOLUME] == "done", (w.errs, w.status))
lines = cfg_lines()
chk("run 1: mesh.cfg has none of the new keywords", not new_key_lines(lines), new_key_lines(lines))
rows = list(w.stage_list.rows)
chk("stage list order: Poly kalite, Yüz düzleştirme, Denetim", rows.index("PLANAR") == rows.index("POLYQUALITY") + 1 ==
    rows.index("CHECK") - 1, rows)
st = w.stage_list.states()
chk("'Yüz düzleştirme' finished", st["PLANAR"].startswith("bitti"), st)
chk("stage list names", w.stage_list.rows["PLANAR"][1].text() == "Yüz düzleştirme")
ps = w.planar_summary
chk("planar summary shown with before / after / final rows", ps.isVisible() and len(ps.rows_text()) == 6, ps.rows_text())
print(ps.rows_text())
rows_p = dict((r[0], r[1]) for r in ps.rows_text())
chk("planar: counts consistent with the [PLANAR] line", int(rows_p["Toleransın üstünde (başlangıç)"]) ==
    w._bl_log.planar[-1]["ustu_once"] and rows_p["Son (kesmeden sonra)"].lstrip("⚠ ") == str(w._bl_log.planar[-1]["ustu_sonra"]))
chk("planar: warning when faces remain above the tolerance", ps.view["warn"] == ("⚠" in rows_p["Son (kesmeden sonra)"]))
vs = w.volratio_summary
chk("volume transition summary shown", vs.isVisible())
chk("R table: four scopes, no limit column", [r[0] for r in vs.table_text("R")] ==
    ["tümü", "core–core", "BL–core", "BL–BL"] and vs.tbl_r.columnCount() == 6, vs.table_text("R"))
chk("SC table: separate, three scopes", [r[0] for r in vs.table_text("SC")] ==
    ["tümü", "core", "BL"], vs.table_text("SC"))
chk("interface numbers shown", "d_n / t_N" in vs.lbl_iface.text() and "d_t / h_kap" in vs.lbl_iface.text(), vs.lbl_iface.text())
chk("no limit: no warning cell", not any("⚠" in c for r in vs.table_text("R") + vs.table_text("SC") for c in r))
show_top(w.stage_list)
grab(left_panel(), "20_asamalar_yuz_duzlestirme")
show_top(w.planar_summary)
grab(left_panel(), "21_planar_sonucu")
show_top(w.volratio_summary)
grab(left_panel(), "22_hacim_gecisi_ozeti")
vs.lbl_head.setFocus()

# ---------------------------------------------------------------- run 2: options set through the widgets
w.task_list.setCurrentRow(g.T_SURFACE)
w.grp_surf_adv.setExpanded(True)
w.chk_surf_improve.setChecked(True)
w.cb_feature.setCurrentIndex(w.cb_feature.findData("wall"))
w.sp_narrow.setValue(1)
w.cb_face_sizing.setCurrentText("local")
pump(10)
chk("faceSizing local: curvature checkbox greyed out, face ratio greyed out", not w.chk_surf_curv.isEnabled() and
    not w.sp_face_ratio.isEnabled())
chk("surfaceGrowth value spin greyed while mode is default", not w.sp_surf_growth.isEnabled())
w.cb_surf_growth.setCurrentIndex(w.cb_surf_growth.findData("value"))
w.sp_surf_growth.setValue(1.2)
pump(10)
chk("surfaceGrowth spin enabled in 'value' mode", w.sp_surf_growth.isEnabled())
scroll_top()
show_top(w.grp_surf_adv)
grab(left_panel(), "02_yuzey_gelismis_acik")
w.generate_surface()
wait()
sl = [l.strip() for l in open(os.path.join(WD, "surface.cfg")).read().splitlines() if l.strip()]
print([l for l in sl if l.split()[0] in NEW_KEYS or l.startswith("faceSizing")])
chk("surface cfg: faceSizing local", "faceSizing local" in sl)
chk("surface cfg: narrowFaceCells 1, surfaceGrowth 1.2, surfaceImprove on",
    all(x in sl for x in ("narrowFaceCells 1", "surfaceGrowth 1.2", "surfaceImprove on")), sl)
chk("surface cfg: featureEdges not written to the surface run (volume only)", "featureEdges wall" not in sl)
chk("surface run accepted by the backend", w.surf is not None and not w.errs and w.status[g.T_SURFACE] == "done", w.errs)
chk("surface summary filled", not w.surf_summary.isHidden() and any("Yüzey iyileştirme" in t for t, _ in w.surf_summary.lines),
    [t for t, _ in w.surf_summary.lines])
w.task_list.setCurrentRow(g.T_SURFACE)
pump(15)
show_top(w.surf_summary)
grab(left_panel(), "03_yuzey_ozeti")

w.task_list.setCurrentRow(g.T_VOLUME)
pump(10)
w.sp_vol_ratio.setValue(5.0)
w.grp_size_adv.setExpanded(True)
w.cb_size_sources.setCurrentIndex(w.cb_size_sources.findData("cap"))
chk("capStart enabled (BL-first + layers)", w.chk_cap_start.isEnabled() and not w.sp_cap_ratio.isEnabled())
w.chk_cap_start.setChecked(True)
pump(10)
chk("capStart on: sizeSources greyed (implied), k and n enabled", not w.cb_size_sources.isEnabled() and
    w.sp_cap_ratio.isEnabled() and w.sp_cap_gap.isEnabled())
chk("envelope: sizeFieldMode greyed", not w.cb_size_mode.isEnabled())
show_top(w.grp_size_adv)
grab(left_panel(), "18_hacim_boyut_alani_capstart")
w.grp_size_adv.setExpanded(False)
chk("changing a volume key does not make the surface stale", w.status[g.T_SURFACE] == "done", w.status)
w.generate_volume()
wait()
lines = cfg_lines()
newl = new_key_lines(lines)
print(newl)
chk("run 2: cfg lines", all(x in lines for x in ("maxVolumeRatio 5", "capStart on", "featureEdges wall", "surfaceImprove on",
                                                   "faceSizing local", "narrowFaceCells 1", "surfaceGrowth 1.2")), lines)
chk("run 2: sizeSources not written (capStart implies it)", "sizeSources cap" not in lines)
chk("run 2: backend accepted the cfg, mesh valid", w.mesh is not None and w.status[g.T_VOLUME] == "done" and not w.errs,
    (w.errs, w.status))
vs = w.volratio_summary
chk("run 2: limit column in both tables", vs.tbl_r.columnCount() == 7 and vs.tbl_sc.columnCount() == 7 and
    vs.view["tau"] == 5.0, vs.table_text("R"))
chk("run 2: improvement lines", "Yerel iyileştirme" in vs.lbl_improve.text(), vs.lbl_improve.text())
chk("run 2: feature-edge decision shown", "Özellik kenarı kararı" in vs.lbl_feature.text(), vs.lbl_feature.text())
warn_cells = [c for r in vs.table_text("R") + vs.table_text("SC") for c in r if "⚠" in c]
print("cells above the limit:", warn_cells)
chk("run 2: only the 'τ üstü' column carries warnings", all(r[-1].startswith("⚠") or r[-1] == "0" for r in vs.table_text("R")),
    vs.table_text("R"))
show_top(w.volratio_summary)
grab(left_panel(), "23_hacim_gecisi_sinirli")

# ---------------------------------------------------------------- planar: tolerance + strict, planar off
w.chk_planar_strict.setChecked(True)
w.sp_planar_tol.setValue(0.02)
w.generate_volume()
wait()
lines = cfg_lines()
chk("planar cfg lines: facePlanarTol 0.02, planarStrict on", "facePlanarTol 0.02" in lines and "planarStrict on" in lines, lines)
chk("planar result with a tolerance of 0.02", w.planar_summary.isVisible() and w.planar_summary.view["tolerans"] == 0.02,
    w.planar_summary.view)
show_top(w.planar_summary)
grab(left_panel(), "24_planar_sonucu_tolerans_0_02")
w.chk_planar.setChecked(False)
pump(10)
chk("planarFaces off: tolerance / split / strict greyed", not w.sp_planar_tol.isEnabled() and
    not w.chk_planar_split.isEnabled() and not w.chk_planar_strict.isEnabled())
w.generate_volume()
wait()
lines = cfg_lines()
chk("planar off: only 'planarFaces off' written", "planarFaces off" in lines and "facePlanarTol 0.02" not in lines and
    "planarStrict on" not in lines, lines)
chk("planar off: stage skipped, note shown", w.stage_list.states()["PLANAR"].startswith("atlandı") and
    "kapalı" in w.planar_summary.lbl_off.text(), w.stage_list.states()["PLANAR"])

print("\n%d failed" % len(fails), fails)
w.close()
sys.exit(1 if fails else 0)
