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
    """The CPU count is set once: never asked again when a case is opened."""

    def window(self, directory, count=4, saved=1):
        for rank in range(count):
            (Path(directory) / f'processor{rank}').mkdir()
        model = CaseModel()
        model.run.cores = saved
        return SimpleNamespace(case_dir=Path(directory), model=model,
                               settings=SimpleNamespace(set=Mock()),
                               console=SimpleNamespace(write=Mock(), warn=Mock()))

    def test_processor_folders_set_count_without_prompt(self):
        with tempfile.TemporaryDirectory() as tmp:
            w = self.window(tmp, saved=2)
            with patch.object(QMessageBox, 'question') as question:
                self.assertTrue(MainWindow._confirm_case_processor_count(w, 2))
            question.assert_not_called()
            self.assertEqual(w.model.run.cores, 4)
            w.settings.set.assert_not_called()        # the global preference is not rewritten

    def test_matching_count_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            w = self.window(tmp, saved=4)
            with patch.object(QMessageBox, 'question') as question:
                self.assertFalse(MainWindow._confirm_case_processor_count(w, 2))
            question.assert_not_called()
            self.assertEqual(w.model.run.cores, 4)

    def test_incomplete_ranks_warn_in_console_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            w = self.window(tmp, saved=2)
            (Path(tmp) / 'processor1').rmdir()
            with patch.object(QMessageBox, 'warning') as warning:
                self.assertFalse(MainWindow._confirm_case_processor_count(w, 3))
            warning.assert_not_called()
            w.console.warn.assert_called_once()
            self.assertEqual(w.model.run.cores, 2)

    def test_serial_case_keeps_saved_case_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            w = self.window(tmp, 0, saved=8)
            self.assertFalse(MainWindow._confirm_case_processor_count(w, 2))
            self.assertEqual(w.model.run.cores, 8)

    def test_workbench_count_wins(self):
        with tempfile.TemporaryDirectory() as tmp:
            w = self.window(tmp, 4, saved=4)
            with patch.object(QMessageBox, 'question') as question:
                self.assertTrue(MainWindow._confirm_case_processor_count(w, 2, forced=6))
            question.assert_not_called()
            self.assertEqual(w.model.run.cores, 6)
            w.console.warn.assert_called_once()
        with tempfile.TemporaryDirectory() as tmp:
            w = self.window(tmp, 0, saved=1)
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


if __name__ == '__main__':
    unittest.main()
