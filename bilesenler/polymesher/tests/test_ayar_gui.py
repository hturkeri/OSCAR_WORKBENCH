"""The option groups and result summaries of the real main window (needs an X display: xvfb-run -a python3 -m pytest):
an untouched project writes the cfg of the GUI before these controls existed (golden files tests/data/ayar, made with
the GUI at commit f84754a), every widget writes exactly its cfg line, ignored options are greyed out, old project files
load with defaults, only the right step becomes stale, and the summaries fill from real backend logs."""
import json
import os
import shutil
import sys
import tempfile
import unittest

REPO = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, REPO)

try:
    if not os.environ.get("DISPLAY"):
        raise ImportError("no X display")
    os.environ.setdefault("POLYMESHER_SETTINGS_DIR", tempfile.mkdtemp(prefix="pm_ayargui_settings_"))
    from PyQt5 import QtWidgets
    import polymesher_gui as g
    HAVE_GUI = True
except Exception:  # noqa: BLE001
    HAVE_GUI = False

from pmgui import bl_log, run_settings  # noqa: E402
from tests.test_bl_gui import OLD_PROJECT  # noqa: E402

DATA = os.path.join(REPO, "tests", "data")


def golden(name):
    return open(os.path.join(DATA, "ayar", name), encoding="utf-8").read().splitlines()


def runlog(name):
    return bl_log.BLLog().feed(open(os.path.join(DATA, "run_log", name), encoding="utf-8").read()).finish()


@unittest.skipUnless(HAVE_GUI, "needs PyQt5, vtk and an X display")
class TestOptionGroups(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="pm_ayargui_")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        w = g.MainWindow()
        w.errs = []
        w._error = lambda m, *a, **k: w.errs.append(m)
        w._close_without_asking = True
        w._layer_zones = lambda: ["walls"]  # no geometry is imported in these tests
        w.sp_min.setValue(0.5)
        w.sp_max.setValue(2.0)
        self.addCleanup(w.close)
        self.w = w

    def cfg(self, surface_only=False):
        return self.w._cfg_lines(surface_only, False)

    # ------------------------------------------------------------------------------------- untouched = old cfg
    def test_untouched_project_writes_the_cfg_of_the_old_gui(self):
        self.assertEqual(self.cfg(False), golden("gui_varsayilan_hacim.cfg"))
        self.assertEqual(self.cfg(True), golden("gui_varsayilan_yuzey.cfg"))

    def test_mesher_choice_one_selector_mimesh_default(self):
        w = self.w
        vol, surf = self.cfg(False), self.cfg(True)
        self.assertIn("mesher mimesh", vol)  # default: MiMesh (Gmsh is not used anywhere)
        self.assertIn("mesher mimesh", surf)
        self.assertFalse(any(l.startswith(("mimeshTet", "tetAlgorithm", "tetThreads")) for l in vol))
        self.assertFalse(w.cb_tet.isEnabled())  # Gmsh-only settings are off
        self.assertFalse(w.sp_tet_threads.isEnabled())
        self.assertFalse(hasattr(w, "chk_mimesh_tet"))  # one selector, no separate tet box
        w.cb_mesher.setCurrentIndex(w.cb_mesher.findData("gmsh"))
        vol = self.cfg(False)
        self.assertFalse(any(l.startswith("mesher") for l in vol))  # Gmsh: the backend's default, no line
        self.assertTrue(any(l.startswith("tetAlgorithm") for l in vol))
        self.assertTrue(w.cb_tet.isEnabled())
        self.assertEqual(w.state["volume"]["mesher"], "gmsh")

    def test_groups_are_collapsed_and_state_defaults_are_the_module_defaults(self):
        w = self.w
        for grp in (w.grp_surf_adv, w.grp_size_adv, w.grp_planar, w.grp_dual):
            self.assertFalse(grp.isExpanded())
            self.assertTrue(grp.body.isHidden())
        w._collect_widgets()
        for k, v in run_settings.SIZING_DEFAULTS.items():
            self.assertEqual(w.state["sizing"][k], v, k)
        for k, v in run_settings.VOLUME_DEFAULTS.items():
            self.assertEqual(w.state["volume"][k], v, k)
        w.grp_size_adv.setExpanded(True)
        self.assertFalse(w.grp_size_adv.body.isHidden())
        w.grp_size_adv.setExpanded(False)

    # ------------------------------------------------------------------------------------- one widget, one line
    def test_surface_widgets(self):
        w = self.w
        w.cb_face_sizing.setCurrentText("local")
        self.assertIn("faceSizing local", self.cfg(True))
        self.assertFalse(w.sp_face_ratio.isEnabled())  # not used by local sizing
        self.assertFalse(w.chk_surf_curv.isEnabled())  # implied by local
        w.cb_face_sizing.setCurrentText("auto")
        self.assertTrue(w.chk_surf_curv.isEnabled())
        self.assertFalse(w.cb_surf_growth.isEnabled() and w.sp_surf_growth.isEnabled())
        w.chk_surf_curv.setChecked(True)
        self.assertIn("surfaceCurvature on", self.cfg(True))
        self.assertTrue(w.cb_surf_growth.isEnabled())  # a surface size request exists now
        w.cb_surf_growth.setCurrentIndex(w.cb_surf_growth.findData("value"))
        w.sp_surf_growth.setValue(1.1)
        self.assertIn("surfaceGrowth 1.1", self.cfg(True))
        w.cb_surf_growth.setCurrentIndex(w.cb_surf_growth.findData("off"))
        self.assertIn("surfaceGrowth off", self.cfg(True))
        self.assertFalse(w.sp_surf_growth.isEnabled())
        w.sp_gap_cells.setValue(4)
        w.sp_gap_angle.setValue(35)
        self.assertIn("gapCells 4", self.cfg(True))
        self.assertIn("gapAngle 35", self.cfg(True))
        self.assertTrue(w.sp_gap_angle.isEnabled() and w.lst_gap.isEnabled())
        w.sp_narrow.setValue(2)
        w.chk_surf_improve.setChecked(True)
        lines = self.cfg(True)
        self.assertIn("narrowFaceCells 2", lines)
        self.assertIn("surfaceImprove on", lines)
        self.assertEqual(lines[-1], "surfaceOnly surface.vtk")
        w.sp_gap_cells.setValue(0)
        self.assertFalse(w.sp_gap_angle.isEnabled() or w.lst_gap.isEnabled())
        self.assertFalse(any(l.startswith(("gapCells", "gapAngle")) for l in self.cfg(True)))

    def test_feature_edges_is_a_volume_line_in_the_surface_panel(self):
        w = self.w
        w.cb_feature.setCurrentIndex(w.cb_feature.findData("wall"))
        self.assertIn("featureEdges wall", self.cfg(False))
        self.assertNotIn("featureEdges wall", self.cfg(True))  # the surface run does not decide feature edges
        w.cb_bl_algo.setCurrentIndex(w.cb_bl_algo.findData("legacy"))
        self.assertFalse(w.cb_feature.isEnabled())
        self.assertNotIn("featureEdges wall", self.cfg(False))
        self.assertIn("Kullanılamıyor", w.cb_feature.toolTip())

    def test_cad_features_checkbox_writes_only_off(self):
        w = self.w
        self.assertTrue(w.chk_cad_features.isChecked())
        self.assertFalse(any(l.startswith("cadFeatures") for l in self.cfg(False)))
        w.chk_cad_features.setChecked(False)
        self.assertIn("cadFeatures off", self.cfg(False))
        self.assertFalse(any(l.startswith("cadFeatures") for l in self.cfg(True)))  # volume run only
        w.cb_bl_algo.setCurrentIndex(w.cb_bl_algo.findData("legacy"))
        self.assertTrue(w.chk_cad_features.isEnabled())
        self.assertIn("cadFeatures off", self.cfg(False))
        w.chk_cad_features.setChecked(True)
        self.assertFalse(any(l.startswith("cadFeatures") for l in self.cfg(False)))

    def test_volume_widgets(self):
        w = self.w
        w.sp_vol_ratio.setValue(4.0)
        self.assertIn("maxVolumeRatio 4", self.cfg(False))
        w.sp_vol_ratio.setValue(1.0)  # the lowest value of the box is 'kapalı'
        self.assertFalse(any(l.startswith("maxVolumeRatio") for l in self.cfg(False)))
        self.assertEqual(w.sp_vol_ratio.text(), "kapalı")
        w.cb_size_growth.setCurrentIndex(w.cb_size_growth.findData("graph"))
        self.assertIn("sizeGrowth graph", self.cfg(False))
        self.assertTrue(w.cb_size_mode.isEnabled())
        self.assertFalse(w.cb_size_sources.isEnabled())  # sources only matter for the envelope
        w.cb_size_mode.setCurrentIndex(w.cb_size_mode.findData("field"))
        self.assertIn("sizeFieldMode field", self.cfg(False))
        w.cb_size_growth.setCurrentIndex(w.cb_size_growth.findData("envelope"))
        self.assertFalse(w.cb_size_mode.isEnabled())
        self.assertNotIn("sizeFieldMode field", self.cfg(False))
        w.cb_size_sources.setCurrentIndex(w.cb_size_sources.findData("cap"))
        self.assertIn("sizeSources cap", self.cfg(False))
        w.chk_cap_start.setChecked(True)
        lines = self.cfg(False)
        self.assertIn("capStart on", lines)
        self.assertNotIn("sizeSources cap", lines)  # implied by capStart
        self.assertFalse(w.cb_size_sources.isEnabled())
        self.assertTrue(w.sp_cap_ratio.isEnabled() and w.sp_cap_gap.isEnabled())
        w.sp_cap_ratio.setValue(2.0)
        w.sp_cap_gap.setValue(0.0)
        self.assertIn("capThicknessRatio 2", self.cfg(False))
        self.assertIn("capGapCells 0", self.cfg(False))
        w.sp_vol_scale.setValue(0.85)
        self.assertIn("volumeSizeScale 0.85", self.cfg(False))

    def test_cap_options_follow_the_layer_settings(self):
        w = self.w
        w.chk_cap_start.setChecked(True)
        self.assertTrue(w.chk_cap_start.isEnabled())
        w.grp_layers.setChecked(False)
        self.assertFalse(w.chk_cap_start.isEnabled() or w.cb_size_sources.isEnabled())
        self.assertIn("Kullanılamıyor", w.chk_cap_start.toolTip())
        self.assertNotIn("capStart on", self.cfg(False))
        w.grp_layers.setChecked(True)
        self.assertIn("capStart on", self.cfg(False))
        w.cb_bl_algo.setCurrentIndex(w.cb_bl_algo.findData("legacy"))
        self.assertFalse(w.chk_cap_start.isEnabled())
        self.assertNotIn("capStart on", self.cfg(False))
        w.cb_bl_algo.setCurrentIndex(w.cb_bl_algo.findData("first"))
        w.cb_face_sizing.setCurrentText("uniform")  # envelope field is not renewed with uniform sizing
        self.assertFalse(w.chk_cap_start.isEnabled())
        w.cb_face_sizing.setCurrentText("auto")
        self.assertTrue(w.chk_cap_start.isEnabled())

    def test_planar_and_dual_widgets(self):
        w = self.w
        w.sp_planar_tol.setValue(0.02)
        w.chk_planar_strict.setChecked(True)
        lines = self.cfg(False)
        self.assertIn("facePlanarTol 0.02", lines)
        self.assertIn("planarStrict on", lines)
        self.assertFalse(w.lbl_planar_warn.isHidden())  # inline warning while strict is on
        self.assertIn("KALİTE SINIRLARININ ÖNÜNE", w.chk_planar_strict.toolTip())
        w.chk_planar_split.setChecked(False)
        self.assertIn("planarSplit off", self.cfg(False))
        self.assertFalse(w.chk_planar_strict.isEnabled())
        self.assertNotIn("planarStrict on", self.cfg(False))
        w.chk_planar.setChecked(False)
        lines = self.cfg(False)
        self.assertIn("planarFaces off", lines)
        self.assertFalse(any(l.startswith(("facePlanarTol", "planarSplit", "planarStrict")) for l in lines))
        self.assertFalse(w.sp_planar_tol.isEnabled() or w.chk_planar_split.isEnabled())
        for box, kw in ((w.chk_edge_merge, "edgeMerge"), (w.chk_small_face, "smallFace"),
                        (w.chk_smooth_target, "smoothTarget"), (w.chk_smooth_perturb, "smoothPerturb")):
            self.assertTrue(box.isChecked())
            box.setChecked(False)
            self.assertIn(f"{kw} off", self.cfg(False))
            self.assertNotIn(f"{kw} off", self.cfg(True))  # surface cfg has no volume keywords

    def test_mesh_format(self):
        w = self.w
        self.assertEqual(w.cb_mesh_format.currentData(), "binary")  # default since v27.1
        self.assertEqual(w.cb_mesh_format.itemData(0), "binary")
        self.assertFalse(any(l.startswith("meshFormat") for l in self.cfg(False)))  # default writes nothing
        w.cb_mesh_format.setCurrentIndex(w.cb_mesh_format.findData("ascii"))
        self.assertIn("meshFormat ascii", self.cfg(False))
        self.assertNotIn("meshFormat ascii", self.cfg(True))  # surface cfg has no volume keywords
        self.assertFalse(any(l.startswith("meshFormat") for l in self.cfg(True)))
        w.cb_mesh_format.setCurrentIndex(0)
        self.assertFalse(any(l.startswith("meshFormat") for l in self.cfg(False)))
        self.assertIn("binary", run_settings.TIPS["meshFormat"])
        self.assertIn("ilk kez", run_settings.TIPS["meshFormat"])

    # ------------------------------------------------------------------------------------- three growth controls
    def test_three_separate_growth_controls(self):
        w = self.w
        self.assertIsNot(w.sp_growth, w.sp_vol_ratio)
        self.assertIsNot(w.sp_vol_ratio, w.sp_bl_growth)
        self.assertEqual(w.sp_growth.accessibleName(), "Uzunluk büyüme oranı")
        self.assertEqual(w.sp_vol_ratio.accessibleName(), "Komşu hacim oranı sınırı")
        self.assertEqual(w.sp_bl_growth.accessibleName(), "Katman kalınlık büyümesi")
        tips = {w.sp_growth.toolTip(), w.sp_vol_ratio.toolTip(), w.sp_bl_growth.toolTip()}
        self.assertEqual(len(tips), 3)
        self.assertIn("1.728", w.sp_growth.toolTip())
        self.assertIn("g³", w.sp_growth.toolTip())
        self.assertIn("maxVolumeRatio", w.sp_bl_growth.toolTip())
        # changing one never changes another
        w.sp_growth.setValue(1.35)
        self.assertEqual((w.sp_bl_growth.value(), w.sp_vol_ratio.value()), (1.2, 1.0))
        w.sp_bl_growth.setValue(1.15)
        self.assertEqual(w.sp_growth.value(), 1.35)
        w.sp_vol_ratio.setValue(3.0)
        self.assertEqual((w.sp_growth.value(), w.sp_bl_growth.value()), (1.35, 1.15))
        lines = self.cfg(False)
        self.assertIn("growthRate 1.35", lines)
        self.assertIn("layers n 4 growth 1.15 firstHeightRel 0.05 patches walls", lines)
        self.assertIn("maxVolumeRatio 3", lines)

    def test_length_growth_is_one_value_shown_in_two_panels(self):
        w = self.w
        w.sp_growth_vol.setValue(1.5)  # volume panel -> surface panel
        self.assertEqual(w.sp_growth.value(), 1.5)
        self.assertIn("growthRate 1.5", self.cfg(True))
        w.sp_growth.setValue(1.25)  # surface panel -> volume panel
        self.assertEqual(w.sp_growth_vol.value(), 1.25)
        w.sp_growth.setValue(1.0)  # the backend accepts g >= 1 (1 = constant size)
        self.assertIn("growthRate 1", self.cfg(True))
        self.assertEqual(w.sp_growth.minimum(), 1.0)
        self.assertIn("1.2", w.lbl_layer_growth.text())
        w.sp_bl_growth.setValue(1.3)
        self.assertIn("1.3", w.lbl_layer_growth.text())

    # ------------------------------------------------------------------------------------- old projects, save / load
    def test_old_project_file_loads_with_defaults(self):
        w = self.w
        path = os.path.join(self.tmp, "old.json")
        json.dump(OLD_PROJECT, open(path, "w"))
        w.load_project(path)
        self.assertEqual(w.errs, [])
        w._collect_widgets()
        for k, v in run_settings.SIZING_DEFAULTS.items():
            self.assertEqual(w.state["sizing"][k], v, k)
        for k, v in run_settings.VOLUME_DEFAULTS.items():
            self.assertEqual(w.state["volume"][k], v, k)
        self.assertEqual(w.sp_min.value(), 0.5)
        self.assertEqual(w.state["volume"]["fluent"], False)
        self.assertFalse(any(l.split()[0] in run_settings.SIZING_DEFAULTS or l.split()[0] in run_settings.VOLUME_DEFAULTS
                             for l in self.cfg(False) if l.split()[0] not in ("faceSizing",)))

    def test_old_project_with_saved_ascii_keeps_it_and_hints(self):
        w = self.w
        logs = []
        w.log = logs.append
        proj = json.loads(json.dumps(OLD_PROJECT))
        proj.setdefault("volume", {})["meshFormat"] = "ascii"  # what a v23-v27 GUI saved for an untouched project
        path = os.path.join(self.tmp, "old_ascii.json")
        json.dump(proj, open(path, "w"))
        w.load_project(path)
        self.assertEqual(w.cb_mesh_format.currentData(), "ascii")  # the saved choice is kept (no silent re-mesh)
        self.assertIn("meshFormat ascii", self.cfg(False))
        self.assertTrue(any("ikili" in m and "ascii" in m for m in logs), logs)
        del proj["volume"]["meshFormat"]  # very old project: no key -> the new default
        json.dump(proj, open(path, "w"))
        w.load_project(path)
        self.assertEqual(w.cb_mesh_format.currentData(), "binary")
        self.assertFalse(any(l.startswith("meshFormat") for l in self.cfg(False)))

    def test_settings_survive_save_and_load(self):
        w = self.w
        w.sp_vol_ratio.setValue(7.5)
        w.chk_cap_start.setChecked(True)
        w.cb_size_growth.setCurrentIndex(w.cb_size_growth.findData("source"))
        w.chk_planar_strict.setChecked(True)
        w.sp_planar_tol.setValue(0.03)
        w.chk_smooth_perturb.setChecked(False)
        w.sp_gap_cells.setValue(3)
        w.sp_gap_angle.setValue(40)
        w.cb_face_sizing.setCurrentText("local")
        w.chk_surf_improve.setChecked(True)
        w.cb_feature.setCurrentIndex(w.cb_feature.findData("wall"))
        w.cb_surf_growth.setCurrentIndex(w.cb_surf_growth.findData("value"))
        w.sp_surf_growth.setValue(1.15)
        before = self.cfg(False)
        w.project_file = os.path.join(self.tmp, "p.json")
        w._save_project()
        data = json.load(open(w.project_file))
        self.assertEqual(data["volume"]["maxVolumeRatio"], 7.5)
        self.assertEqual(data["sizing"]["gapCells"], 3)
        w2 = g.MainWindow()
        w2._close_without_asking = True
        w2._layer_zones = lambda: ["walls"]
        self.addCleanup(w2.close)
        w2.load_project(w.project_file)
        self.assertEqual(w2.sp_vol_ratio.value(), 7.5)
        self.assertTrue(w2.chk_cap_start.isChecked())
        self.assertEqual(w2.cb_size_growth.currentData(), "source")
        self.assertEqual(w2.cb_surf_growth.currentData(), "value")
        self.assertEqual(w2._cfg_lines(False, False), before)

    # ------------------------------------------------------------------------------------- staleness
    def test_surface_keys_make_the_surface_stale_volume_keys_only_the_volume(self):
        w = self.w
        fresh = lambda: setattr(w, "status", ["done"] * len(w.status))  # noqa: E731
        surface_changes = (lambda: w.sp_gap_cells.setValue(3), lambda: w.chk_surf_improve.setChecked(True),
                           lambda: w.sp_narrow.setValue(1), lambda: w.chk_surf_curv.setChecked(True),
                           lambda: w.sp_growth.setValue(1.3), lambda: w.sp_growth_vol.setValue(1.4),
                           lambda: w.cb_face_sizing.setCurrentText("local"))
        for change in surface_changes:
            fresh()
            change()
            self.assertEqual((w.status[g.T_SURFACE], w.status[g.T_VOLUME]), ("stale", "stale"), change)
        volume_changes = (lambda: w.sp_vol_ratio.setValue(5), lambda: w.chk_cap_start.setChecked(True),
                          lambda: w.cb_size_growth.setCurrentIndex(1), lambda: w.sp_vol_scale.setValue(0.9),
                          lambda: w.cb_feature.setCurrentIndex(1), lambda: w.chk_cad_features.setChecked(False),
                          lambda: w.chk_planar.setChecked(False),
                          lambda: w.chk_edge_merge.setChecked(False), lambda: w.chk_smooth_perturb.setChecked(False))
        for change in volume_changes:
            fresh()
            change()
            self.assertEqual((w.status[g.T_SURFACE], w.status[g.T_VOLUME]), ("done", "stale"), change)


@unittest.skipUnless(HAVE_GUI, "needs PyQt5, vtk and an X display")
class TestSummaryWidgets(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        w = g.MainWindow()
        w._close_without_asking = True
        self.addCleanup(w.close)
        self.w = w

    def test_planar_summary(self):
        ps = self.w.planar_summary
        self.assertTrue(ps.isHidden())
        ps.show_log(runlog("kutu_varsayilan.log"))
        rows = dict((a, b) for a, b in ps.rows_text())
        self.assertFalse(ps.isHidden())
        self.assertEqual(rows["Toleransın üstünde (başlangıç)"], "21535")
        self.assertEqual(rows["Nokta taşıma sonrası"], "975")
        self.assertEqual(rows["Son (kesmeden sonra)"], "⚠ 43")
        self.assertEqual((rows["Kesilen yüz"], rows["Eklenen yüz"]), ("939", "1057"))
        self.assertEqual(rows["En kötü W (önce → sonra)"], "0.4448 → 0.3401")
        self.assertIn("Kalite sınırı: 42", ps.lbl_why.text())
        self.assertIn("Alan / köşegen: 1", ps.lbl_why.text())
        self.assertIn("43 yüz toleransın (0.05) üstünde kaldı", ps.lbl_warn.text())
        self.assertFalse(ps.lbl_warn.isHidden())
        ps.show_log(runlog("kutu_ayarli.log"))
        self.assertIn("kalite sınırını aşan yüz: 77", ps.lbl_why.text())
        ps.show_log(runlog("kutu_planar_kapali.log"))  # switched off: a note, no table
        self.assertIn("kapalı", ps.lbl_off.text())
        self.assertTrue(ps.tbl.isHidden() and not ps.isHidden())
        ps.show_log(runlog("kutu_varsayilan.log"))
        ps.show_log(bl_log.BLLog().feed(open(os.path.join(DATA, "bl_log", "kutu_tr_eski_arka_uc.log")).read()).finish())
        self.assertTrue(ps.isHidden())  # older backend: nothing to show

    def test_planar_without_faces_left_has_no_warning(self):
        log = bl_log.BLLog().feed("[STAGE] PLANAR begin\n[PLANAR] yuz=10 tolerans=0.05 ustu_once=4 tasinan_nokta=3 "
                                  "tasima_sonrasi_ustu=0 bolunen_yuz=0 eklenen_yuz=0 ustu_sonra=0 en_kotu=0.01 "
                                  "en_kotu_once=0.2\n[STAGE] PLANAR end 0.1s\n").finish()
        ps = self.w.planar_summary
        ps.show_log(log)
        self.assertTrue(ps.lbl_warn.isHidden() and ps.lbl_why.isHidden())
        self.assertFalse(any("⚠" in b for _a, b in ps.rows_text()))

    def test_volume_transition_summary_without_limit(self):
        vs = self.w.volratio_summary
        self.assertTrue(vs.isHidden())
        vs.show_log(runlog("kutu_varsayilan.log"))
        self.assertFalse(vs.isHidden())
        r, sc = vs.table_text("R"), vs.table_text("SC")
        self.assertEqual([x[0] for x in r], ["tümü", "core–core", "BL–core", "BL–BL"])
        self.assertEqual([x[0] for x in sc], ["tümü", "core", "BL"])
        self.assertEqual(vs.tbl_r.columnCount(), 6)  # no limit column
        self.assertEqual(r[1], ["core–core", "69989", "1.304", "3.37", "6.118", "18.74"])
        self.assertNotIn("⚠", "".join("".join(x) for x in r + sc))  # nothing is coloured / flagged without a limit
        self.assertIn("yalnız rapor", vs.lbl_info.text())
        self.assertIn("d_n / t_N", vs.lbl_iface.text())
        self.assertIn("d_t / h_kap", vs.lbl_iface.text())
        self.assertTrue(vs.lbl_improve.isHidden())
        self.assertTrue(vs.lbl_feature.isHidden())

    def test_volume_transition_summary_with_limit(self):
        vs = self.w.volratio_summary
        vs.show_log(runlog("kutu_ayarli.log"))
        self.assertEqual(vs.tbl_r.columnCount(), 7)
        self.assertEqual(vs.tbl_r.horizontalHeaderItem(6).text(), "τ üstü")
        self.assertEqual([x[-1] for x in vs.table_text("R")], ["⚠ 1038", "⚠ 1035", "⚠ 1", "⚠ 2"])
        self.assertEqual([x[-1] for x in vs.table_text("SC")], ["⚠ 915", "⚠ 910", "⚠ 5"])
        # only the limit column is flagged
        self.assertFalse(any("⚠" in c for x in vs.table_text("R") + vs.table_text("SC") for c in x[:-1]))
        self.assertIn("τ = 5", vs.lbl_info.text())
        self.assertIn("1660 → 491", vs.lbl_improve.text())
        self.assertIn("Özellik kenarı kararı", vs.lbl_feature.text())

    def test_summaries_stay_hidden_for_an_older_backend(self):
        vs = self.w.volratio_summary
        vs.show_log(bl_log.BLLog().feed(open(os.path.join(DATA, "bl_log", "kutu_tr.log")).read()).finish())
        self.assertTrue(vs.isHidden())
        ss = self.w.surf_summary
        ss.show_log(bl_log.BLLog().feed(open(os.path.join(DATA, "bl_log", "kutu_tr.log")).read()).finish())
        self.assertTrue(ss.isHidden())

    def test_surface_summary(self):
        ss = self.w.surf_summary
        ss.show_log(runlog("swirler_yuzey_yerel.log"))
        self.assertFalse(ss.isHidden())
        text = ss.lbl_body.text() + ss.lbl_warn.text()
        self.assertIn("karşı duvar bulunan 5973", text)
        self.assertIn("Yüz içi büyüme", text)
        self.assertIn("Yüzey iyileştirme", text)
        self.assertIn("⚠ Dar yüz", ss.lbl_warn.text())  # nodes cannot reach the requested size (minSize)
        ss.show_log(runlog("kutu_varsayilan.log"))
        self.assertTrue(ss.isHidden())

    def test_restored_project_log_fills_the_summaries(self):
        a = runlog("kutu_ayarli.log")
        b = bl_log.BLLog().feed("\n".join(a.tag_lines) + "\n").finish()
        self.w.volratio_summary.show_log(b)
        self.w.planar_summary.show_log(b)
        self.assertFalse(self.w.volratio_summary.isHidden() or self.w.planar_summary.isHidden())
        self.assertEqual(self.w.volratio_summary.table_text("R")[0][-1], "⚠ 1038")

    def test_stage_list_has_the_planarity_stage_in_the_right_place(self):
        sl = self.w.stage_list
        names = list(sl.rows)
        self.assertEqual(names.index("PLANAR"), names.index("POLYQUALITY") + 1)
        self.assertEqual(names.index("AUTOREPAIR"), names.index("PLANAR") + 1)
        self.assertEqual(names.index("CHECK"), names.index("AUTOREPAIR") + 1)
        self.assertEqual(sl.rows["PLANAR"][1].text(), "Yüz düzleştirme")
        sl.update_from(runlog("kutu_varsayilan.log"), finished=True)
        self.assertTrue(sl.states()["PLANAR"].startswith("bitti"))
        sl.update_from(runlog("kutu_planar_kapali.log"), finished=True)
        self.assertEqual(sl.states()["PLANAR"], "atlandı (kapalı)")


if __name__ == "__main__":
    unittest.main()
