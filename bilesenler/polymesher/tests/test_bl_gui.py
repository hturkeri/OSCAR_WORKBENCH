"""Layer panel of the real main window (needs an X display, e.g. ``xvfb-run -a python3 -m pytest tests``):
cfg lines written per thickness mode / method, an old project file loading with defaults for the new keys, and the
staleness rule (a new layer key makes only the volume mesh out of date, like the existing layer keys)."""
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
    os.environ.setdefault("POLYMESHER_SETTINGS_DIR", tempfile.mkdtemp(prefix="pm_blgui_settings_"))
    from PyQt5 import QtWidgets
    import polymesher_gui as g
    HAVE_GUI = True
except Exception:  # noqa: BLE001
    HAVE_GUI = False

OLD_PROJECT = {  # project file of the GUI before the BL-first change (no new layer keys)
    "geometry": "/nonexistent/old.step", "unit": "mm", "workdir": "", "zones": [], "periodics": [], "local": [],
    "sizing": {"minSize": 0.5, "maxSize": 8.0, "growth": 1.2, "curvAngle": 18.0, "faceSizing": "auto",
               "faceSizeRatio": 1.5},
    "layers": {"enabled": True, "method": "uniform", "n": 3, "growth": 1.3, "transition": 0.272, "firstHeight": 0.02,
               "thickness": "local", "zones": []},
    "volume": {"maxNonOrtho": 70.0, "maxSkew": 4.0, "featureAngle": 40.0, "foamCase": "foamCase", "fluent": False,
               "fluentFile": "mesh.msh", "faceTetPolish": True, "renumber": True, "maxCellSize": 0.0, "threads": 0,
               "tetThreads": 1, "tetAlgorithm": "hxt"},
}


@unittest.skipUnless(HAVE_GUI, "needs PyQt5, vtk and an X display")
class TestLayerPanel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="pm_blgui_")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        w = g.MainWindow()
        w.errs = []
        w._error = lambda m, *a, **k: w.errs.append(m)
        w._close_without_asking = True
        w._layer_zones = lambda: ["walls"]  # no geometry is imported in these tests
        self.addCleanup(w.close)
        self.w = w

    def layer_lines(self):
        return [l for l in self.w._cfg_lines(False) if l.startswith(("layer", "blRecord"))]

    def test_default_is_bl_first_constant(self):
        # default (2026-12-10): constant h1 (0.05 x cell size) and constant layer count
        self.assertEqual(self.layer_lines(), ["layerMethod first", "layerThickness local", "layerKeepFirstHeight off",
                                              "layerOffsetCorrection off", "layerTermination full",
                                              "layerConstant on lastRatio 0.4 maxGrowth 1.5",
                                              "layers n 4 growth 1.2 firstHeightRel 0.05 patches walls"])
        self.w.chk_bl_const.setChecked(False)
        self.assertIn("layerConstant off", self.layer_lines())

    def test_keep_layers_at_sharp_edges(self):
        self.w.chk_bl_sharp.setChecked(True)
        self.assertIn("layerConstant on lastRatio 0.4 maxGrowth 1.5 sharpEdges keep", self.layer_lines())
        self.w.chk_bl_const.setChecked(False)
        self.assertFalse(self.w.chk_bl_sharp.isEnabled())
        self.assertIn("layerConstant off", self.layer_lines())

    def test_yplus_window_fills_the_layer_fields(self):
        from pmgui.yplus_widgets import YPlusDialog
        w = self.w
        dlg = YPlusDialog("", 1.2, w)
        self.addCleanup(dlg.close)
        dlg.apply.connect(w._apply_yplus)
        dlg.sp_t.setValue(470)
        dlg.sp_p.setValue(370000)
        dlg.bt_est.click()
        h1, n = dlg.result["h1_m"], dlg.result["layers"]
        self.assertEqual(self.layer_lines()[-1], f"layers n {n} growth 1.2 firstHeight {float(f'{h1 * 1e3:.3g}'):g} patches walls")
        w.cb_unit.setCurrentText("m")   # micron-level height in metres: not cut to 6 decimals
        dlg.bt_est.click()
        self.assertAlmostEqual(w.sp_bl_first.value() / h1, 1, delta=0.01)
        # check page: a mesh without a solution gives the heights and no recommendation
        case = os.path.join(REPO, "tests", "data", "openfoam1912_binary", "blok_3x2x2")
        dlg.ed_case.setText(case)
        dlg.check()
        self.assertTrue(dlg._worker.wait(20000))
        self.app.processEvents()
        self.assertGreater(dlg.table.rowCount(), 1)
        self.assertFalse(dlg.bt_next.isEnabled())
        self.assertTrue(dlg.bt_check.isEnabled())

    def test_three_modes_and_legacy(self):
        w = self.w
        w.chk_bl_const.setChecked(False)  # the old modes without constant h1 + N
        w.cb_bl_mode.setCurrentIndex(w.cb_bl_mode.findData("aspectRatio"))
        w.sp_bl_ar.setValue(7.5)
        self.assertEqual(self.layer_lines()[-1], "layers n 4 growth 1.2 aspectRatio 7.5 patches walls")
        self.assertIs(w.stk_bl_value.currentWidget(), w.sp_bl_ar)
        w.cb_bl_mode.setCurrentIndex(w.cb_bl_mode.findData("firstHeight"))
        w.sp_bl_first.setValue(0.05)
        self.assertEqual(self.layer_lines()[-1], "layers n 4 growth 1.2 firstHeight 0.05 patches walls")
        self.assertFalse(w.cb_bl_thick.isEnabled())
        w.cb_bl_mode.setCurrentIndex(w.cb_bl_mode.findData("transition"))
        w.cb_bl_algo.setCurrentIndex(w.cb_bl_algo.findData("legacy"))
        self.assertEqual(self.layer_lines(), ["layerMethod legacy", "layerThickness local",
                                              "layers n 4 growth 1.2 transition 0.272 patches walls"])
        item = w.cb_bl_mode.model().item(w.cb_bl_mode.findData("aspectRatio"))
        self.assertFalse(item.isEnabled())
        self.assertFalse(w.box_bl_adv.isEnabled())
        w.grp_layers.setChecked(False)
        self.assertEqual(self.layer_lines(), [])

    def test_advanced(self):
        w = self.w
        w.chk_bl_keep.setChecked(True)
        w.chk_bl_offset.setChecked(True)
        w.cb_bl_term.setCurrentIndex(w.cb_bl_term.findData("stair"))
        w.chk_bl_record.setChecked(False)
        self.assertEqual(self.layer_lines()[2:7], ["layerKeepFirstHeight grow", "layerOffsetCorrection on",
                                                   "layerTermination stair", "layerConstant on lastRatio 0.4 maxGrowth 1.5",
                                                   "blRecord off"])
        w.cb_bl_keep_mode.setCurrentIndex(w.cb_bl_keep_mode.findData("on"))
        self.assertEqual(self.layer_lines()[2], "layerKeepFirstHeight on")

    def test_last_ratio_mode(self):
        w = self.w
        w.cb_bl_mode.setCurrentIndex(w.cb_bl_mode.findData("lastRatio"))
        w.sp_bl_lr_first.setValue(0.02)
        w.sp_bl_lr_trans.setValue(0.3)
        self.assertFalse(w.sp_bl_growth.isEnabled())
        self.assertIn("lastRatio 0.02 0.3 patches", self.layer_lines()[-1])
        w.cb_bl_algo.setCurrentIndex(w.cb_bl_algo.findData("legacy"))
        item = w.cb_bl_mode.model().item(w.cb_bl_mode.findData("lastRatio"))
        self.assertFalse(item.isEnabled())

    def test_constant_first_height_and_layer_count(self):
        w = self.w
        w.chk_bl_const.setChecked(False)
        w.cb_bl_mode.setCurrentIndex(w.cb_bl_mode.findData("firstHeightRel"))
        w.sp_bl_first_rel.setValue(0.005)
        self.assertIs(w.stk_bl_value.currentWidget(), w.sp_bl_first_rel)
        self.assertEqual(self.layer_lines()[-1], "layers n 4 growth 1.2 firstHeightRel 0.005 patches walls")
        self.assertFalse(w.box_bl_const.isEnabled())
        w.chk_bl_const.setChecked(True)
        self.assertTrue(w.box_bl_const.isEnabled())
        self.assertFalse(w.sp_bl_growth.isEnabled())  # the per-column growth follows the last-layer ratio
        self.assertIn("layerConstant on lastRatio 0.4 maxGrowth 1.5", self.layer_lines())
        w.sp_bl_const_last.setValue(0)
        self.assertTrue(w.sp_bl_growth.isEnabled())
        self.assertIn("layerConstant on maxGrowth 1.5", self.layer_lines())
        # lastRatio mode: its own ratio drives the growth, the constant-N ratio field is not used
        w.cb_bl_mode.setCurrentIndex(w.cb_bl_mode.findData("lastRatio"))
        self.assertFalse(w.sp_bl_const_last.isEnabled())
        self.assertIn("layerConstant on maxGrowth 1.5", self.layer_lines())
        # a mode with a local first height cannot keep h1 constant: blocked with a notice
        w.cb_bl_mode.setCurrentIndex(w.cb_bl_mode.findData("transition"))
        self.assertEqual(w.lbl_bl_notice.objectName(), "noticeBad")
        self.assertIn("Sabit katman", w.lbl_bl_notice.text())
        w.chk_bl_const.setChecked(False)
        self.assertIn("layerConstant off", self.layer_lines())

    def test_periodic_notice_and_block(self):
        w = self.w
        w.state["periodics"] = [{"a": "p1", "b": "p2", "kind": "translational", "origin": [0, 0, 0],
                                 "axis": [0, 0, 1], "angle": 0, "shift": [1, 0, 0]}]
        w._bl_notice_update()
        # the default mode (first height as a ratio of the cell size) is BL-first only: blocked with periodic pairs
        self.assertEqual(w.lbl_bl_notice.objectName(), "noticeBad")
        w.cb_bl_mode.setCurrentIndex(w.cb_bl_mode.findData("firstHeight"))
        self.assertFalse(w.lbl_bl_notice.isHidden())
        self.assertIn("ESKİ YÖNTEMLE", w.lbl_bl_notice.text())
        self.assertEqual(self.layer_lines()[0], "layerMethod legacy")
        w.cb_bl_mode.setCurrentIndex(w.cb_bl_mode.findData("aspectRatio"))
        self.assertEqual(w.lbl_bl_notice.objectName(), "noticeBad")
        w.grp_layers.setChecked(False)
        self.assertTrue(w.lbl_bl_notice.isHidden())

    def test_old_project_loads_with_defaults(self):
        p = os.path.join(self.tmp, "old.json")
        with open(p, "w") as f:
            json.dump(OLD_PROJECT, f)
        w = self.w
        w.load_project(p)
        self.assertEqual(w.cb_bl_mode.currentData(), "firstHeight")  # old method "uniform"
        self.assertEqual(w.cb_bl_algo.currentData(), "first")
        self.assertAlmostEqual(w.sp_bl_ar.value(), 5.0)
        self.assertEqual(w.cb_bl_term.currentData(), "full")
        self.assertTrue(w.chk_bl_record.isChecked())
        self.assertEqual(self.layer_lines()[-1], "layers n 3 growth 1.3 firstHeight 0.02 patches walls")
        L = w.state["layers"]
        self.assertEqual((L["mode"], L["layerMethod"], L["method"]), ("firstHeight", "first", "uniform"))

    def test_new_layer_keys_make_only_the_volume_stale(self):
        w = self.w
        w.faces = {1: {}}  # stale rules only apply once a geometry exists; parameters are watched regardless
        changes = [lambda: w.sp_bl_n.setValue(w.sp_bl_n.value() + 1),  # existing key: the reference behaviour
                   lambda: w.cb_bl_algo.setCurrentIndex(1), lambda: w.cb_bl_mode.setCurrentIndex(1),
                   lambda: w.sp_bl_ar.setValue(w.sp_bl_ar.value() + 1), lambda: w.chk_bl_keep.toggle(),
                   lambda: w.chk_bl_offset.toggle(), lambda: w.cb_bl_term.setCurrentIndex(1),
                   lambda: w.chk_bl_record.toggle(), lambda: w.chk_bl_const.toggle(),
                   lambda: w.sp_bl_first_rel.setValue(w.sp_bl_first_rel.value() * 2),
                   lambda: w.sp_bl_const_last.setValue(0.3), lambda: w.sp_bl_const_rmax.setValue(1.3)]
        results = []
        for change in changes:
            w.status = ["done"] * 7
            change()
            results.append(list(w.status))
        expected = ["done"] * 6 + ["stale"]
        self.assertEqual(results, [expected] * len(changes))


if __name__ == "__main__":
    unittest.main()
