"""Initialization has no temperature/turbulence editors; inlet sets domain values."""
import os,sys,tempfile,unittest,re
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PySide6.QtWidgets import QApplication,QLabel
from foamstudio.core.model import CaseModel,BoundaryCondition
from foamstudio.core.casewriter import CaseWriter
from foamstudio.ui.pages.solution import InitializationPage

class InletInitializationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
    def model(self):
        m=CaseModel();m.models.energy=True
        m.boundaries=[BoundaryCondition('fuel','velocity-inlet',temperature=310),
            BoundaryCondition('air','velocity-inlet',temperature=650,turb_spec='values',k_value=.4,eps_value=20)]
        return m
    def test_page_has_no_temperature_or_turbulence_inputs(self):
        m=self.model();w=CaseWriter(m,Path('.'))
        mw=SimpleNamespace(model=m,case_dir=None,mesh_info=None,writer=lambda:w,
            initialize=Mock(),dlg_patch=Mock(),set_dirty=Mock(),init_from_zone=Mock())
        page=InitializationPage(mw)
        for model in ['k-epsilon','k-omega','spalart-allmaras','laminar']:
            m.models.viscous.model=model;page.refresh();page.apply()
            self.assertEqual(m.init.temperature,310)
            labels=' '.join(label.text().lower() for label in page.findChildren(QLabel))
            for word in ['temperature','turbulent','dissipation']:
                self.assertNotIn(word,labels)
            for name in ['e','n','t']:self.assertFalse(hasattr(page,name))
        page.close()
    def test_selected_inlet_temperature_and_epsilon_written(self):
        m=self.model();m.models.viscous.model='k-epsilon';m.init.compute_from='air'
        with tempfile.TemporaryDirectory() as tmp:
            w=CaseWriter(m,Path(tmp));w.initialize_properties_from_inlet();w.write_all()
            for field,expected in [('T',650),('epsilon',20),('k',.4)]:
                data=(Path(tmp)/'0'/field).read_text()
                value=float(re.search(r'internalField\s+uniform\s+([^;]+)',data)[1])
                self.assertEqual(value,expected)
            m.boundaries[1].temperature=700
            w.initialize_properties_from_inlet();self.assertEqual(m.init.temperature,700)
    def test_no_inlet_preserves_existing_defaults(self):
        m=CaseModel();m.init.temperature=330
        self.assertIsNone(CaseWriter(m,Path('.')).initialize_properties_from_inlet())
        self.assertEqual(m.init.temperature,330)

if __name__=='__main__':unittest.main()
