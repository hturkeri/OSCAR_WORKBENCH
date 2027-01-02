"""Result Files: the same settings on Run Calculation and Calculation Activities reach controlDict."""
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_API", "pyside6")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtWidgets import QApplication

from foamstudio.core.casewriter import CaseWriter
from foamstudio.core.model import CaseModel
from foamstudio.ui.pages.solution import ActivitiesPage, RunPage

app = QApplication.instance() or QApplication([])


class ResultFilesGui(unittest.TestCase):
    def setUp(self):
        self.m = CaseModel()
        self.w = CaseWriter(self.m, Path("yok"))
        mw = SimpleNamespace(model=self.m, case_dir=None, writer=lambda: self.w, set_dirty=Mock(),
                             check_case=Mock(), preview_case=Mock(), calculate=Mock(), stop_calculation=Mock(),
                             runner=SimpleNamespace(busy=False), _pause_state="")
        self.run_page, self.activities = RunPage(mw), ActivitiesPage(mw)

    def controls(self):
        d = self.w.control_dict()
        return d["writeInterval"], d["writeFormat"], d["purgeWrite"]

    def test_both_pages_edit_the_same_settings(self):
        self.run_page.refresh()
        self.assertEqual(self.controls(), ("100", "binary", 2))
        f = self.run_page.files
        self.assertEqual((f.every.value(), f.fmt.currentData(), f.keep.value()), (100, "binary", 2))
        f.every.setValue(250)
        f.fmt.setCurrentIndex(f.fmt.findData("ascii"))
        f.keep.setValue(0)
        self.assertEqual(self.controls(), ("250", "ascii", 0))
        self.activities.refresh()
        g = self.activities.files
        self.assertEqual((g.every.value(), g.fmt.currentData(), g.keep.value()), (250, "ascii", 0))
        g.keep.setValue(5)
        self.assertEqual(self.controls(), ("250", "ascii", 5))

    def test_label_follows_time_mode(self):
        self.m.general.time = "transient"
        self.run_page.refresh()
        self.assertIn("Time Steps", self.run_page.files.every_lbl.text())


if __name__ == "__main__":
    unittest.main()
