"""Offscreen GUI regressions using small disposable cases and no local user settings."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QMessageBox
from PySide6.QtCore import QTimer
from foamstudio.core.model import CaseModel, PROJECT_FILE
from foamstudio.core.casewriter import CaseWriter
from foamstudio.core import polymesh
from foamstudio.ui.mainwindow import MainWindow


def snapshot(root):
    return {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}


class CaseSafetyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.a, self.b = (Path(tmp.name)/name for name in ("A", "B"))
        for path in (self.a, self.b):
            for file in ("0/p", "5/U", "processor0/5/U", "postProcessing/data",
                         "constant/polyMesh/boundary", "constant/polyMesh/owner"):
                p = path / file
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(b"previous")
            CaseModel(title=path.name).save(path)
        settings = Mock(recent=[])
        settings.get.side_effect = lambda key, default=None, typ=None: default
        self.question = self.enterContext(patch.object(QMessageBox, "question",
                                                        return_value=QMessageBox.Yes))
        self.warning = self.enterContext(patch.object(QMessageBox, "warning"))
        self.enterContext(patch.object(QMessageBox, "critical"))
        self.enterContext(patch.object(polymesh, "read_mesh_info",
                                      return_value=polymesh.MeshInfo(n_cells=1)))
        self.w = MainWindow(settings, None)
        self.addCleanup(self.dispose)
        self.w._job_scan.stop()
        self.w.case_dir = self.a
        self.w.runner.configure(None, self.a)
        self.w.model = CaseModel(title="active")
        self.w.dirty = False

    def dispose(self):
        self.w.dirty = False
        self.w.deleteLater()
        self.app.processEvents()

    def test_failed_mesh_operation_does_not_initialize_the_next_case(self):
        before = snapshot(self.b)
        self.assertTrue(self.w._confirm_replace_mesh())
        # The external converter fails, so after_mesh_read is never called for A.
        with patch.object(CaseWriter, "write_all", side_effect=OSError("write failed")) as write:
            self.w.open_case(self.b)
            self.assertEqual(self.w.case_dir, self.b)
            write.assert_not_called()
        self.assertEqual(before, snapshot(self.b))

    def test_case_switch_during_graphics_wait_cannot_clear_other_results(self):
        before = snapshot(self.b)
        for staged in (False, True):
            self.w.case_dir = self.a
            def wait():
                QTimer.singleShot(0, lambda: setattr(self.w, "case_dir", self.b))
                self.app.processEvents()
            with patch.object(self.w.graphics, "wait", side_effect=wait):
                self.assertFalse(self.w._confirm_replace_mesh(staged=staged))
            self.assertEqual(self.w.case_dir, self.b)
            self.assertEqual(before, snapshot(self.b))

    def test_unreadable_project_keeps_previous_session_and_bytes(self):
        (self.b/PROJECT_FILE).write_bytes(b'{"broken":')
        before = snapshot(self.b)
        model = self.w.model
        self.w.open_case(self.b)
        self.assertIs(model, self.w.model)
        self.assertEqual(self.w.case_dir, self.a)
        self.warning.assert_called_once()
        self.assertEqual(before, snapshot(self.b))

    def test_refused_or_failed_write_stops_case_switch(self):
        self.w.dirty = True
        with patch.object(self.w, "write_case", return_value=False) as save:
            self.w.open_case(self.b)
            save.assert_called_once()
            self.assertEqual(self.w.case_dir, self.a)
            self.assertTrue(self.w.dirty)
            self.question.return_value = QMessageBox.Cancel
            self.assertFalse(self.w.maybe_save())
            self.question.return_value = QMessageBox.No
            self.assertTrue(self.w.maybe_save())
            save.assert_called_once()

    def test_failed_atomic_project_save_keeps_previous_json(self):
        before = snapshot(self.a)
        with patch.object(Path, "replace", side_effect=PermissionError("locked project")):
            with self.assertRaises(PermissionError):
                self.w.model.save(self.a)
        self.assertEqual(before, snapshot(self.a))

    def test_results_without_a_mesh_require_confirmation(self):
        with patch.object(polymesh, "has_mesh", return_value=False):
            before = snapshot(self.a)
            self.question.return_value = QMessageBox.No
            self.assertFalse(self.w._confirm_replace_mesh())
            self.question.assert_called_once()
            self.assertEqual(before, snapshot(self.a))

    def test_local_mesh_copy_failure_preserves_previous_case(self):
        from PySide6.QtWidgets import QFileDialog
        before = snapshot(self.a)
        with patch.object(self.w, "require_foam", return_value=True), \
                patch.object(QFileDialog, "getExistingDirectory", return_value=str(self.b)), \
                patch("foamstudio.ui.mainwindow.shutil.copytree", side_effect=OSError("disk full")):
            self.w.import_mesh("openfoam")
        self.warning.assert_called_once()
        self.assertEqual(before, snapshot(self.a))

    def test_successful_install_reinitializes_once(self):
        self.w.model.iteration_count = 23
        self.w.model.run.cores = 1
        self.w.residual_history = [{"old": 1}]
        with patch.object(CaseWriter, "write_all") as write:
            self.w.after_mesh_read(display=False, new_mesh=True)
            self.w.after_mesh_read(display=False)
            write.assert_called_once_with(write_fields=True)
        self.assertEqual(self.w.residual_history, [])
        self.assertEqual(CaseModel.load(self.a).iteration_count, 0)
