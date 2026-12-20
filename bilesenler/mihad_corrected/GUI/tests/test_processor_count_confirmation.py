import os, sys, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from foamstudio.core.model import CaseModel
from foamstudio.ui import mainwindow
from foamstudio.ui.mainwindow import MainWindow, QMessageBox

class ProcessorCountTests(unittest.TestCase):
    def window(self, directory, count=4):
        for rank in range(count):
            (Path(directory) / f'processor{rank}').mkdir()
        return SimpleNamespace(case_dir=Path(directory), model=CaseModel(),
                               settings=SimpleNamespace(set=Mock()),
                               console=SimpleNamespace(write=Mock(), warn=Mock()))

    def test_accept_updates_model_and_launcher_setting(self):
        with tempfile.TemporaryDirectory() as tmp:
            w = self.window(tmp)
            with patch.object(QMessageBox, 'question', return_value=QMessageBox.Yes) as question:
                self.assertTrue(MainWindow._confirm_case_processor_count(w, 2))
            question.assert_called_once()
            self.assertEqual(w.model.run.cores, 4)
            w.settings.set.assert_called_once_with('solver_processes', 4)

    def test_decline_preserves_selected_count_without_setting_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            w = self.window(tmp)
            w.model.run.cores = 4
            with patch.object(QMessageBox, 'question', return_value=QMessageBox.No):
                MainWindow._confirm_case_processor_count(w, 2)
            self.assertEqual(w.model.run.cores, 2)
            w.settings.set.assert_not_called()

    def test_matching_count_does_not_prompt(self):
        with tempfile.TemporaryDirectory() as tmp:
            w = self.window(tmp)
            with patch.object(QMessageBox, 'question') as question:
                MainWindow._confirm_case_processor_count(w, 4)
            question.assert_not_called()
            self.assertEqual(w.model.run.cores, 4)

    def test_incomplete_ranks_warn_without_changing_selected_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            w = self.window(tmp)
            (Path(tmp) / 'processor1').rmdir()
            with patch.object(QMessageBox, 'warning') as warning:
                MainWindow._confirm_case_processor_count(w, 2)
            warning.assert_called_once()
            self.assertEqual(w.model.run.cores, 2)
            w.settings.set.assert_not_called()

    def test_serial_case_keeps_saved_case_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            w = self.window(tmp, 0)
            w.model.run.cores = 8
            self.assertFalse(MainWindow._confirm_case_processor_count(w, 2))
            self.assertEqual(w.model.run.cores, 8)

    def test_workbench_count_wins(self):
        """MiHAD Workbench'in çekirdek sayısı (hücrenin Çalıştırma Konumu) sorulmadan uygulanır."""
        with tempfile.TemporaryDirectory() as tmp:
            w = self.window(tmp, 4)
            w.model.run.cores = 4
            with patch.object(QMessageBox, 'question') as question:
                self.assertTrue(MainWindow._confirm_case_processor_count(w, 2, forced=6))
            question.assert_not_called()
            self.assertEqual(w.model.run.cores, 6)
            w.console.warn.assert_called_once()
            w.settings.set.assert_not_called()
        with tempfile.TemporaryDirectory() as tmp:
            w = self.window(tmp, 0)
            w.model.run.cores = 1
            self.assertTrue(MainWindow._confirm_case_processor_count(w, 2, forced=3))
            self.assertEqual(w.model.run.cores, 3)

    def test_workbench_env(self):
        with patch.dict(os.environ, {'MIHAD_CFD_CORES': '5', 'MIHAD_CFD_WB_KURULUM': '1'}):
            self.assertEqual(mainwindow._workbench_cores(), 5)
            self.assertTrue(mainwindow._workbench_setup_case())
        with patch.dict(os.environ, {'MIHAD_CFD_CORES': 'x'}):
            self.assertIsNone(mainwindow._workbench_cores())
        env = {k: v for k, v in os.environ.items() if k not in ('MIHAD_CFD_CORES', 'MIHAD_CFD_WB_KURULUM')}
        with patch.dict(os.environ, env, clear=True):
            self.assertIsNone(mainwindow._workbench_cores())
            self.assertFalse(mainwindow._workbench_setup_case())
