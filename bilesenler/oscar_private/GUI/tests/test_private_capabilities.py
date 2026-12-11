"""İP-F8: OSCAR Private yetenek profili - desteklenmeyen her seçenek GUI'de kapalı, tablo F3 çeviricisiyle tutarlı."""
import copy
import json
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QToolButton

from foamstudio.core import capabilities as caps
from foamstudio.core.model import CaseModel, BoundaryCondition, ReportDefinition
from foamstudio import private_backend as pb

app = QApplication.instance() or QApplication([])


def _translator():
    try:
        return pb.load_translator()
    except pb.BackendError:
        return None


class TableTests(unittest.TestCase):
    """Tablo saf Python; F3 çeviricisi varsa her satır gerçekten "error" üretmeli."""

    PATCHES = [("inlet", "patch"), ("outlet", "patch"), ("walls", "wall"), ("frontBack", "empty")]

    def _base(self):
        m = CaseModel()
        m.boundaries = [BoundaryCondition("inlet", "velocity-inlet", "patch"),
                        BoundaryCondition("outlet", "pressure-outlet", "patch"),
                        BoundaryCondition("walls", "wall", "wall"),
                        BoundaryCondition("frontBack", "empty", "empty")]
        m.models.viscous.model = "laminar"
        return json.loads(m.to_json())

    CASES = [
        ("general.solver_type", lambda d: d["general"].__setitem__("solver_type", "density-based")),
        ("general.time", lambda d: d["general"].__setitem__("time", "transient")),
        ("general.gravity", lambda d: (d["general"].__setitem__("gravity", True),
                                       d["models"].__setitem__("energy", True))),
        ("models.viscous.model", lambda d: d["models"]["viscous"].__setitem__("model", "k-epsilon")),
        ("models.viscous.model", lambda d: d["models"]["viscous"].__setitem__("model", "spalart-allmaras")),
        ("models.viscous.model", lambda d: d["models"]["viscous"].__setitem__("model", "les")),
        ("models.viscous.kw_variant", lambda d: d["models"]["viscous"].update(model="k-omega", kw_variant="standard")),
        ("models.viscous.near_wall", lambda d: d["models"]["viscous"].update(model="k-omega", near_wall="enhanced")),
        ("models.species", lambda d: d["models"].__setitem__("species", "fgm")),
        ("models.dpm.enabled", lambda d: d["models"]["dpm"].__setitem__("enabled", True)),
        ("models.ignition.enabled", lambda d: d["models"]["ignition"].__setitem__("enabled", True)),
        ("materials.density_method", lambda d: d["materials"][0].__setitem__("density_method", "ideal-gas")),
        ("materials.density_method", lambda d: d["materials"][0].__setitem__("density_method", "boussinesq")),
        ("materials.viscosity_method", lambda d: (d["materials"][0].__setitem__("viscosity_method", "sutherland"),
                                                  d["models"].__setitem__("energy", True))),
        ("boundaries.zone_type", lambda d: d["boundaries"][0].__setitem__("zone_type", "pressure-inlet")),
        ("boundaries.shear", lambda d: d["boundaries"][2].__setitem__("shear", "zero-shear")),
        ("init.patches", lambda d: d["init"].__setitem__("patches", [{"field": "T", "value": 400}])),
    ]

    def test_every_row_has_values_or_condition(self):
        paths = {p for p, _v, _w in caps.UNSUPPORTED}
        for p, _f in self.CASES:
            self.assertIn(p, paths)

    def test_translator_agrees(self):
        tr = _translator()
        if tr is None:
            self.skipTest("F3 çeviricisi (workbench/engines/oscar_private_foamstudio.py) yok")
        base = self._base()
        _case, iss = tr.translate(base, self.PATCHES)
        self.assertFalse([i for i in iss if i[0] == "error"], iss)
        for path, mutate in self.CASES:
            d = copy.deepcopy(base)
            mutate(d)
            _case, iss = tr.translate(d, self.PATCHES)
            errs = [i for i in iss if i[0] == "error"]
            self.assertTrue(errs, f"{path}: çevirici hata üretmedi")
            # profilde aynı alan "desteklenmiyor" olarak işaretli
            self.assertIn(path.split(".")[0], {p.split(".")[0] for p, _v, _w in caps.UNSUPPORTED})

    def test_cyclic_mesh_patch_is_error(self):
        tr = _translator()
        if tr is None:
            self.skipTest("F3 çeviricisi yok")
        _case, iss = tr.translate(self._base(), self.PATCHES + [("per1", "cyclic")])
        self.assertTrue([i for i in iss if i[0] == "error"])
        self.assertIn("cyclic", caps.unsupported_values("boundaries.zone_type"))

    def test_supported_values(self):
        self.assertTrue(caps.is_supported("models.viscous.model", "laminar"))
        self.assertTrue(caps.is_supported("models.viscous.model", "k-omega"))
        self.assertTrue(caps.is_supported("models.viscous.kw_variant", "sst"))
        for nw in ("standard", "spalding", "low-re"):
            self.assertTrue(caps.is_supported("models.viscous.near_wall", nw))
        for z in ("velocity-inlet", "mass-flow-inlet", "pressure-outlet", "wall", "symmetry", "empty"):
            self.assertTrue(caps.is_supported("boundaries.zone_type", z))
        self.assertFalse(caps.is_supported("boundaries.zone_type", "pressure-inlet"))


class GuiPolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        W = pb.private_main_window_class()
        cls.w = W(pb.make_settings())
        cls.w.show()
        app.processEvents()

    @classmethod
    def tearDownClass(cls):
        cls.w.dirty = False
        cls.w.close()
        app.processEvents()

    def _show(self, dlg):
        dlg.show()
        app.processEvents()
        return dlg

    def test_title_and_no_openfoam_warning(self):
        self.assertIn("OSCAR Private CFD", self.w.windowTitle())
        self.w.console._flush()
        txt = self.w.console.text.toPlainText()
        self.assertNotIn("No OSCAR installation", txt)
        self.assertNotIn("OpenFOAM", txt)
        self.assertEqual(self.w.sb_solver.text(), "Application: oscar_private")

    def test_general_page(self):
        g = self.w.pages["general"]
        g.refresh()
        for b in (g.t_db, g.time_t):
            self.assertFalse(b.isEnabled())
            self.assertEqual(b.toolTip(), caps.UNSUPPORTED_TIP)
        self.assertTrue(g.t_pb.isEnabled())
        self.assertTrue(g.time_s.isEnabled())
        self.w.model.models.energy = True
        g.refresh()
        self.assertFalse(g.grav.isEnabled())
        self.w.model.models.energy = False
        g.refresh()
        self.assertTrue(g.grav.isEnabled())

    def test_viscous_dialog(self):
        from foamstudio.ui.dialogs.setup_dialogs import ViscousDialog
        d = self._show(ViscousDialog(self.w.model.models.viscous, False, self.w))
        for k in ("spalart-allmaras", "k-epsilon", "les"):
            self.assertFalse(d.radios[k].isEnabled(), k)
            self.assertEqual(d.radios[k].toolTip(), caps.UNSUPPORTED_TIP)
        self.assertTrue(d.radios["laminar"].isEnabled())
        self.assertTrue(d.radios["k-omega"].isEnabled())
        self.assertFalse(d.kw["standard"].isEnabled())
        self.assertTrue(d.kw["sst"].isEnabled())
        self.assertFalse(d.nw["enhanced"].isEnabled())
        for k in ("standard", "spalding", "low-re"):
            self.assertTrue(d.nw[k].isEnabled(), k)
        d.close()

    def test_material_dialog(self):
        from foamstudio.ui.dialogs.setup_dialogs import MaterialDialog
        d = self._show(MaterialDialog(self.w.model.materials[0], True, [], self.w))
        for v in ("ideal-gas", "incompressible-ideal-gas", "boussinesq"):
            self.assertFalse(caps.combo_item_enabled(d.dens_method, v), v)
        self.assertTrue(caps.combo_item_enabled(d.dens_method, "constant"))
        self.assertFalse(caps.combo_item_enabled(d.mu_method, "sutherland"))
        self.assertTrue(caps.combo_item_enabled(d.mu_method, "constant"))
        i = d.mu_method.findData("sutherland")
        self.assertEqual(d.mu_method.itemData(i, Qt.ToolTipRole), caps.UNSUPPORTED_TIP)
        d.close()

    def test_boundary_dialog_and_page(self):
        from foamstudio.ui.dialogs.setup_dialogs import BoundaryDialog
        b = BoundaryCondition("walls", "wall", "wall")
        d = self._show(BoundaryDialog(b, True, self.w.model.models.viscous, self.w))
        self.assertFalse(caps.combo_item_enabled(d.shear, "zero-shear"))
        self.assertTrue(caps.combo_item_enabled(d.shear, "no-slip"))
        self.assertTrue(caps.combo_item_enabled(d.motion, "moving"))
        d.close()
        p = self.w.pages["boundaries"]
        p.refresh()
        for v in ("pressure-inlet", "cyclic", "wedge", "constraint"):
            self.assertFalse(caps.combo_item_enabled(p.type, v), v)
        for v in ("velocity-inlet", "mass-flow-inlet", "pressure-outlet", "wall", "symmetry"):
            self.assertTrue(caps.combo_item_enabled(p.type, v), v)

    def test_methods_and_init_pages(self):
        m = self.w.pages["methods"]
        m.refresh()
        self.assertTrue(caps.combo_item_enabled(m.mom, "first-order-upwind"))
        self.assertTrue(caps.combo_item_enabled(m.mom, "second-order-upwind"))
        for v in ("quick", "bounded-central", "central"):
            self.assertFalse(caps.combo_item_enabled(m.mom, v), v)
        ini = self.w.pages["initialization"]
        ini.refresh()
        self.assertFalse(ini.hyb.isEnabled())
        self.assertTrue(ini.std.isEnabled())

    def test_models_page_and_edit_model(self):
        from PySide6.QtWidgets import QMessageBox
        mp = self.w.pages["models"]
        mp.refresh()
        tips = {mp.list.item(i).data(Qt.UserRole): mp.list.item(i).toolTip() for i in range(mp.list.count())}
        for k in caps.UNSUPPORTED_MODELS:
            self.assertEqual(tips[k], caps.UNSUPPORTED_TIP)
        shown = []
        orig = QMessageBox.information
        QMessageBox.information = staticmethod(lambda *a, **k: shown.append(a))
        try:
            for k in caps.UNSUPPORTED_MODELS:
                self.w.edit_model(k)
        finally:
            QMessageBox.information = orig
        self.assertEqual(len(shown), len(caps.UNSUPPORTED_MODELS))
        self.assertFalse(self.w.model.models.fgm_on)

    def test_openfoam_tools_disabled(self):
        btns = {b.text(): b for b in self.w.ribbon.findChildren(QToolButton)}
        for texts in caps.OPENFOAM_ONLY_BUTTONS.values():
            for t in texts:
                self.assertIn(t, btns)
                self.assertFalse(btns[t].isEnabled(), t)
        for t in ("Calculate", "Interrupt", "Initialize", "Contours..."):
            self.assertIn(t, btns)
        self.assertTrue(btns["Calculate"].isEnabled())
        self.assertTrue(btns["Initialize"].isEnabled())
        acts = {a.text(): a for a in self.w.mesh_import_menu.actions()}
        self.assertTrue(acts["OSCAR case / polyMesh folder"].isEnabled())
        for label, a in acts.items():
            if label != "OSCAR case / polyMesh folder":
                self.assertFalse(a.isEnabled(), label)

    def test_launcher_needs_no_openfoam(self):
        L = pb.private_launcher_class()
        d = self._show(L(pb.make_settings(), None))
        self.assertFalse(d.foam.isVisible())
        d._start()
        self.assertEqual(d.result(), 1)
        self.assertIsNone(d.inst)
        d.close()


if __name__ == "__main__":
    unittest.main()
