"""Regression: GUI pressure round trips and FGM pre-initialization checks."""
import os,sys,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PySide6.QtWidgets import QApplication
from foamstudio.ui.widgets import NumEdit
from foamstudio.core.model import CaseModel
from foamstudio.core.casewriter import CaseWriter
from foamstudio.core.fgmtable import pressures_match

class PressureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])

    def test_numeric_input_preserves_table_pressure(self):
        edit=NumEdit(100615.725)
        self.assertEqual(edit.value(),100615.725)
        self.assertEqual(edit.text(),'100615.725')

    def test_rounding_and_real_mismatch(self):
        self.assertTrue(pressures_match(100615.725,100616))
        self.assertTrue(pressures_match(100615.725,100615.725))
        for p in (100615,101325,0,-1,float('nan'),float('inf')):
            self.assertFalse(pressures_match(100615.725,p))

    def test_initialization_check_uses_rounding_tolerance(self):
        model=CaseModel();model.models.species='fgm'
        model.general.time='transient';model.general.fgm_solver='reactingFGMFoam'
        writer=CaseWriter(model,Path('.'))
        writer._table=Mock();writer._table_loaded=True
        writer._table.names=[]
        writer._table.summary.return_value=SimpleNamespace(pressure=100615.725)
        model.general.operating_pressure=100616
        self.assertFalse(any('operating pressure' in msg for _,msg in writer.check_fgm()))
        model.general.operating_pressure=101325
        errors=[msg for level,msg in writer.check_fgm() if level=='error']
        self.assertTrue(any('100615.725 Pa' in msg and '101325 Pa' in msg for msg in errors))

if __name__=='__main__':unittest.main()
