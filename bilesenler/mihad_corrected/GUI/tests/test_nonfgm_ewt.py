"""Non-FGM EWT UI, solver selection and wall-field contract."""
import os,sys,unittest
from pathlib import Path
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PySide6.QtWidgets import QApplication
from foamstudio.core.model import CaseModel,BoundaryCondition,Viscous
from foamstudio.core.casewriter import CaseWriter
from foamstudio.ui.dialogs.setup_dialogs import ViscousDialog

class EWTTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
    def test_nonfgm_model_wall_and_library_selection(self):
        for thermal in [False,True]:
            for variant in ['standard','realizable']:
                m=CaseModel();m.models.energy=thermal
                m.models.viscous=Viscous(model='k-epsilon',ke_variant=variant,near_wall='enhanced')
                w=CaseWriter(m,Path('.'));wall=BoundaryCondition('wall','wall','wall')
                self.assertTrue(w.ewt)
                self.assertEqual(w.turbulence_properties()['RAS']['RASModel'],'fgmEWTKEpsilon' if variant=='standard' else 'fgmEWTRealizableKEpsilon')
                self.assertIn('fgmEnhancedWallTreatment',str(w.control_dict()['libs']))
                self.assertEqual(w._bc_nut(wall,{},300)['type'],'fgmEWTNutWallFunction')
                for f in ['k','epsilon']:self.assertEqual(getattr(w,'_bc_'+f)(wall,{},300)['type'],'zeroGradient')
                if thermal:self.assertEqual(w._bc_alphat(wall,{},300)['type'],'fgmEWTAlphatWallFunction')
    def test_gui_allows_both_models_without_fgm(self):
        for variant in ['standard','realizable']:
            d=ViscousDialog(Viscous(model='k-epsilon',ke_variant=variant,near_wall='enhanced'),True,fgm=False)
            self.assertTrue(d.nw['enhanced'].isEnabled());self.assertEqual(d.result().near_wall,'enhanced');d.close()
    def test_rng_rejected_and_standard_wall_unchanged(self):
        m=CaseModel();m.models.viscous=Viscous(model='k-epsilon',ke_variant='rng',near_wall='enhanced')
        w=CaseWriter(m,Path('.'));self.assertFalse(w.ewt)
        self.assertTrue(any('requires standard or realizable' in text for _,text in w.check()))
        m.models.viscous.near_wall='standard'
        self.assertNotIn('fgmEnhancedWallTreatment',str(w.control_dict().get('libs','')))
        self.assertEqual(w._bc_epsilon(BoundaryCondition('w','wall'),{},300)['type'],'epsilonWallFunction')

if __name__=='__main__':unittest.main()
