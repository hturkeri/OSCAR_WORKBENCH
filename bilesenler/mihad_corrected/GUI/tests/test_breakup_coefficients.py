"""Breakup model coefficients: editable in Discrete Phase, saved and written to the case."""
import os
import unittest
from dataclasses import asdict
from pathlib import Path
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QMessageBox
from foamstudio.core.casewriter import (BREAKUP_COEFFS, BREAKUP_PRESETS, MADABHUSHI, CaseWriter,
                                        breakup_coefficients)
from foamstudio.core.model import CaseModel, DPMModel, Injection
from foamstudio.ui.dialogs.fgm_dialogs import DiscretePhaseDialog

LITERATURE = next(iter(BREAKUP_PRESETS["ReitzDiwakar"]))


def cloud(dpm):
    m = CaseModel(title="spray")
    m.models.species = "fgm"
    dpm.enabled = True
    dpm.injections = [Injection("i", material="C12H26")]
    m.models.dpm = dpm
    return CaseWriter(m, Path("unused")).spray_cloud_properties()["subModels"]


class CoefficientTests(unittest.TestCase):
    def test_defaults_are_unchanged(self):
        for model, coeffs in BREAKUP_COEFFS.items():
            if model == MADABHUSHI:             # no OpenFOAM breakup model, own test file
                continue
            self.assertEqual(cloud(DPMModel(breakup=model))[f"{model}Coeffs"], coeffs)

    def test_changes_are_written_for_the_selected_model_only(self):
        dpm = DPMModel(breakup="ReitzDiwakar",
                       breakup_coeffs={"ReitzDiwakar": {"Cs": 4.1}, "ReitzKHRT": {"B1": 5}})
        sub = cloud(dpm)
        self.assertEqual(sub["ReitzDiwakarCoeffs"],
                         {**BREAKUP_COEFFS["ReitzDiwakar"], "Cs": 4.1})
        self.assertNotIn("ReitzKHRTCoeffs", sub)
        self.assertEqual(sub["TABCoeffs"], BREAKUP_COEFFS["TAB"])

    def test_invalid_values_are_rejected(self):
        for bad in ({"Cs": 0}, {"Cs": -1}, {"Cs": float("nan")}, {"typo": 1},
                    {"solveOscillationEq": 1}):
            with self.assertRaises(ValueError):
                breakup_coefficients("ReitzDiwakar", bad)
        self.assertEqual(breakup_coefficients("TAB", {"y0": 0})["y0"], 0)

    def test_case_file_round_trip_and_old_files(self):
        m = CaseModel(title="spray")
        m.models.dpm.breakup_coeffs = {"ReitzKHRT": {"B1": 5.0}}
        saved = asdict(m)
        self.assertEqual(CaseModel.from_dict(saved).models.dpm.breakup_coeffs,
                         {"ReitzKHRT": {"B1": 5.0}})
        del saved["models"]["dpm"]["breakup_coeffs"]
        self.assertEqual(CaseModel.from_dict(saved).models.dpm.breakup_coeffs, {})


class DialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def dialog(self, **kw):
        mw = Mock()
        mw.writer.return_value = Mock(steady=True, unsteady_particles=True)
        dlg = DiscretePhaseDialog(DPMModel(enabled=True, **kw), mw)
        self.addCleanup(dlg.deleteLater)
        return dlg

    def test_untouched_dialog_stores_nothing(self):
        dlg = self.dialog(breakup="ReitzDiwakar")
        self.assertEqual(list(dlg.coeff_edits), ["Cbag", "Cb", "Cstrip", "Cs"])
        self.assertEqual(dlg.coeff_set.currentData(), "Default")
        self.assertEqual(dlg.result().breakup_coeffs, {})

    def test_literature_set_custom_value_and_back_to_default(self):
        dlg = self.dialog(breakup="ReitzDiwakar")
        dlg.coeff_set.setCurrentIndex(dlg.coeff_set.findData(LITERATURE))
        dlg.coeff_set.activated.emit(dlg.coeff_set.currentIndex())
        self.assertEqual(dlg.coeff_edits["Cs"].value(), 4.1)
        self.assertEqual(dlg.coeff_set.currentData(), LITERATURE)
        self.assertEqual(dlg.result().breakup_coeffs,
                         {"ReitzDiwakar": {"Cbag": 12.0, "Cb": 1.0, "Cs": 4.1}})
        dlg.coeff_edits["Cs"].setText("7")
        self.assertEqual(dlg.coeff_set.currentData(), "Custom")
        self.assertEqual(dlg.result().breakup_coeffs["ReitzDiwakar"]["Cs"], 7.0)
        dlg.coeff_set.setCurrentIndex(0)
        dlg.coeff_set.activated.emit(0)
        self.assertEqual(dlg.result().breakup_coeffs, {})

    def test_values_survive_a_model_switch_and_reopening(self):
        dlg = self.dialog(breakup="ReitzDiwakar")
        dlg.coeff_edits["Cs"].setText("4.1")
        dlg.breakup.setCurrentIndex(dlg.breakup.findData("ReitzKHRT"))
        self.assertIn("B1", dlg.coeff_edits)
        self.assertNotIn("Cs", dlg.coeff_edits)
        dlg.breakup.setCurrentIndex(dlg.breakup.findData("ReitzDiwakar"))
        self.assertEqual(dlg.coeff_edits["Cs"].value(), 4.1)
        again = self.dialog(breakup="ReitzDiwakar", breakup_coeffs=dlg.result().breakup_coeffs)
        self.assertEqual(again.coeff_edits["Cs"].value(), 4.1)
        self.assertEqual(again.coeff_set.currentData(), "Custom")

    def test_invalid_value_keeps_the_dialog_open(self):
        dlg = self.dialog(breakup="ReitzDiwakar")
        dlg.show()
        dlg.coeff_edits["Cs"].setText("0")
        with patch.object(QMessageBox, "warning") as warning:
            dlg.accept()
        warning.assert_called_once()
        self.assertTrue(dlg.isVisible())
        dlg.breakup_on.setChecked(False)        # coefficients are not used any more
        dlg.accept()
        self.assertFalse(dlg.isVisible())


if __name__ == "__main__":
    unittest.main()
