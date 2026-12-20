"""MSH-style discrete phase flow: Discrete Phase > Injections... > Injections list >
Set Injection Properties, and the per-zone DPM tab of every boundary condition."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QMessageBox
from foamstudio.core.model import CaseModel, BoundaryCondition, Injection, DPMModel
from foamstudio.core.casewriter import CaseWriter
from foamstudio.core import polymesh
from foamstudio.ui.mainwindow import MainWindow
from foamstudio.ui.dialogs.fgm_dialogs import (DiscretePhaseDialog, InjectionsDialog,
                                               InjectionDialog, unique_injection_name)
from foamstudio.ui.dialogs.setup_dialogs import BoundaryDialog


ZONES = ("wall", "velocity-inlet", "mass-flow-inlet", "pressure-inlet", "pressure-outlet")


class DPMFlowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.case = Path(tmp.name)
        settings = Mock(recent=[])
        settings.get.side_effect = lambda key, default=None, typ=None: default
        for name in ("question", "warning", "critical", "information"):
            self.enterContext(patch.object(QMessageBox, name, return_value=QMessageBox.Yes))
        self.enterContext(patch.object(polymesh, "read_mesh_info",
                                       return_value=polymesh.MeshInfo(n_cells=1)))
        self.w = MainWindow(settings, None)
        self.addCleanup(self.dispose)
        self.w._job_scan.stop()
        self.w.case_dir = self.case
        m = CaseModel(title="spray")
        m.models.species = "fgm"
        m.boundaries = [BoundaryCondition(z.replace("-", "_"), zone_type=z) for z in ZONES]
        m.boundaries.append(BoundaryCondition("sym", zone_type="symmetry", mesh_type="symmetry"))
        self.w.model = m
        self.w.refresh_all()
        self.w.dirty = False

    def dispose(self):
        self.w.dirty = False
        for dlg in self.w.findChildren(InjectionsDialog):
            dlg.close()
        self.w.deleteLater()
        self.app.processEvents()

    # ---------------------------------------------------------------- #
    def test_dpm_dialog_has_injections_button_and_no_boundary_table(self):
        dlg = self.w.edit_dpm()
        self.assertIn("Injections...", dlg.btns)
        self.assertFalse(hasattr(dlg, "wall_table"))
        tabs = [dlg.tabs.tabText(i) for i in range(dlg.tabs.count())]
        self.assertEqual(tabs[:2], ["Tracking", "Physical Models"])
        dlg.btns["Injections..."].click()
        inj = dlg._injections_dlg
        self.assertIsInstance(inj, InjectionsDialog)
        self.assertIs(inj.injections, dlg.d.injections)   # working copy until OK
        for name in ("Create", "Copy", "Delete", "Display", "List Properties"):
            self.assertIn(name, inj.buttons)
        inj._create()
        editor = inj._injection_editor
        self.assertIsInstance(editor, InjectionDialog)
        tabs = [editor.tabs.tabText(i) for i in range(editor.tabs.count())]
        self.assertEqual(tabs[:4], ["Point Properties", "Physical Models",
                                    "Turbulent Dispersion", "Parcel"])
        editor.accept()
        self.app.processEvents()
        self.assertEqual([j.name for j in dlg.d.injections], ["injection-0"])
        self.assertEqual(self.w.model.models.dpm.injections, [])   # not yet applied
        dlg.on.setChecked(True)
        dlg.accept()
        self.app.processEvents()
        self.assertTrue(self.w.model.models.dpm.enabled)
        self.assertEqual([j.name for j in self.w.model.models.dpm.injections], ["injection-0"])
        self.assertIn(self.w.writer().solver, ("simpleSprayFGMFOAM", "sprayFGMFoam"))

    def test_tree_injections_node_opens_list_and_enables_dpm(self):
        item = self.w.outline.items.get("injections")
        self.assertIsNotNone(item)
        self.assertIs(item.parent(), self.w.outline.items["dpm"])
        self.w._outline_double("injections")
        dlg = self.w._injections_dlg
        self.assertIs(dlg.injections, self.w.model.models.dpm.injections)
        dlg._create()
        dlg._injection_editor.accept()
        self.app.processEvents()
        self.assertTrue(self.w.model.models.dpm.enabled)
        self.assertTrue(self.w.dirty)
        node = self.w.outline.items["injections"]
        self.assertEqual(node.childCount(), 1)
        self.assertEqual(node.child(0).data(0, 0x0100), "injection:injection-0")
        dlg.select("injection-0")
        dlg._copy()
        self.assertEqual([j.name for j in self.w.model.models.dpm.injections],
                         ["injection-0", "injection-0-copy"])
        dlg.select("injection-0-copy")
        dlg._delete()
        self.assertEqual(len(self.w.model.models.dpm.injections), 1)

    def test_duplicate_injection_name_is_refused(self):
        dpm = DPMModel(injections=[Injection("a"), Injection("b")])
        lst = InjectionsDialog(dpm.injections, self.w, self.w)
        self.addCleanup(lst.close)
        lst.select("b")
        lst._edit()
        editor = lst._injection_editor
        editor.name.setText("a")
        editor.accept()
        self.assertTrue(editor.isVisible())
        self.assertEqual([j.name for j in dpm.injections], ["a", "b"])
        self.assertEqual(unique_injection_name("a", ["a", "a-0"]), "a-1")

    # ---------------------------------------------------------------- #
    def test_every_boundary_type_has_dpm_tab(self):
        dpm = self.w.model.models.dpm
        for bc in self.w.model.boundaries:
            dlg = BoundaryDialog(bc, False, self.w.model.models.viscous, self.w, fgm=True, dpm=dpm)
            tabs = {dlg.tabs.tabText(i): i for i in range(dlg.tabs.count())}
            self.assertIn("DPM", tabs, bc.zone_type)
            self.assertTrue(dlg.tabs.isTabEnabled(tabs["DPM"]), bc.zone_type)
            if bc.zone_type == "symmetry":
                self.assertIsNone(dlg.dpm_result())
            else:
                expected = "rebound" if bc.zone_type == "wall" else "escape"
                self.assertEqual(dlg.dpm_result()["type"], expected, bc.zone_type)
            dlg.deleteLater()
        # also without FGM (DPM tab shows, values kept for later)
        dlg = BoundaryDialog(self.w.model.boundaries[1], False, self.w.model.models.viscous,
                             self.w, fgm=False, dpm=None)
        self.assertEqual(dlg.dpm_result()["type"], "escape")

    def test_boundary_dpm_tab_is_written_to_spray_cloud(self):
        m = self.w.model
        m.models.dpm.enabled = True
        m.models.dpm.injections = [Injection("inj")]
        settings = {"wall": ("stick", 1, 1), "velocity_inlet": ("rebound", 0.5, 0.25),
                    "pressure_outlet": ("rebound", 0.8, 1.0)}

        def fake_exec(dlg):
            kind, normal, tangent = settings[dlg.bc.name]
            dlg.dpm_type.setCurrentIndex(dlg.dpm_type.findData(kind))
            dlg.dpm_normal.setText(str(normal))
            dlg.dpm_tangent.setText(str(tangent))
            self.assertEqual(dlg.dpm_coef_box.isEnabled(), kind == "rebound")
            return True

        with patch.object(BoundaryDialog, "exec", fake_exec):
            for name in settings:
                self.w.edit_boundary(name)
        wi = m.models.dpm.wall_interactions
        self.assertEqual(wi["wall"]["type"], "stick")
        self.assertEqual(wi["velocity_inlet"], {"type": "rebound", "normal": 0.5, "tangent": 0.25})
        text = str(CaseWriter(m, self.case).spray_cloud_properties()["subModels"]
                   ["localInteractionCoeffs"]["patches"])
        self.assertIn('"wall" { type stick; }', text)
        self.assertIn('"velocity_inlet" { type rebound; e 0.5; mu 0.75; }', text)
        self.assertIn('"pressure_outlet" { type rebound; e 0.8; mu 0; }', text)
        self.assertIn('"mass_flow_inlet" { type escape; }', text)


if __name__ == "__main__":
    unittest.main()
