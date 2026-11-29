"""One shared Gradient control, Gauss linear by default."""
import os,sys,unittest,tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PySide6.QtWidgets import QApplication,QLabel
from foamstudio.core.model import CaseModel
from foamstudio.core.casewriter import CaseWriter
from foamstudio.ui.pages.solution import MethodsPage

class GradientTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
    def test_single_default_scheme(self):
        m=CaseModel()
        self.assertEqual(CaseWriter(m,Path('.')).fv_schemes()['gradSchemes'],{'default':'Gauss linear'})
    def test_gui_selection_and_default(self):
        m=CaseModel();mw=SimpleNamespace(model=m,set_dirty=Mock(),apply_recommended_controls=Mock())
        page=MethodsPage(mw);page.refresh()
        self.assertEqual(page.grad.currentText(),'Gauss linear')
        self.assertFalse(hasattr(page,'pgrad'))
        self.assertNotIn('Pressure Gradient',[x.text() for x in page.findChildren(QLabel)])
        page.grad.setCurrentIndex(1);page.apply()
        with tempfile.TemporaryDirectory() as tmp:
            m.save(Path(tmp));loaded=CaseModel.load(Path(tmp))
            self.assertEqual(CaseWriter(loaded,Path(tmp)).fv_schemes()['gradSchemes'],{'default':'leastSquares'})
        page.default();self.assertEqual(page.grad.currentText(),'Gauss linear');page.close()
    def test_legacy_pressure_override_ignored(self):
        m=CaseModel.from_dict({'methods':{'gradient':'green-gauss-cell','pressure_gradient':'least-squares'}})
        self.assertEqual(CaseWriter(m,Path('.')).fv_schemes()['gradSchemes'],{'default':'Gauss linear'})

if __name__=='__main__':unittest.main()
