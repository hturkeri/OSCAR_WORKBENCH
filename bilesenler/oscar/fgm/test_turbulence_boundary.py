import copy,unittest,tempfile,json,time
from pathlib import Path
from turbulence_boundary import choices,parameters,condition,BLENDING
from case_boundary import import_boundary,TemperatureTable,validate_setup
from openfoam_case import CaseOptions,export_case
from test_openfoam_case import fixture
from test_boundary_editor import BOUNDARY

def patch_state(role='inlet'):
    return dict(role=role,mesh_type='wall' if role=='wall' else 'patch',k=.02,epsilon=.03)

def selected(field,kind,value=.02,**updates):
    pars=parameters(field,kind,value);pars.update(updates)
    return dict(type=kind,parameters=pars)

class TurbulenceTests(unittest.TestCase):
    def test_every_guided_type(self):
        for field in ('k','epsilon'):
            for kind,schema in choices(field).items():
                if schema is None:continue
                with self.subTest(field=field,kind=kind):
                    p=patch_state('wall' if kind.endswith('WallFunction') else 'inlet')
                    p['turbulence_bc']={field:selected(field,kind)}
                    s=condition(p,field,'kEpsilon');self.assertIn('type ',s);self.assertIn('value uniform',s)
                    self.assertNotIn('nan',s)
    def test_specific_coefficients_and_units(self):
        p=patch_state();p['turbulence_bc']={'k':selected('k','turbulentIntensityKineticEnergyInlet',intensity=.05),'epsilon':selected('epsilon','turbulentMixingLengthDissipationRateInlet',mixingLength=.01)}
        self.assertIn('intensity 0.05',condition(p,'k','kEpsilon'))
        self.assertIn('mixingLength 0.01',condition(p,'epsilon','kEpsilon'))
        p['turbulence_bc']['k']['parameters']['intensity']=5
        with self.assertRaises(ValueError):condition(p,'k','kEpsilon')
        p['turbulence_bc']['epsilon']['parameters']['mixingLength']=0
        with self.assertRaises(ValueError):condition(p,'epsilon','kEpsilon')
    def test_walls_and_model_restrictions(self):
        p=patch_state('wall');p['k']=0;p['turbulence_bc']={'k':selected('k','fixedValue')}
        self.assertIn('value uniform 0;',condition(p,'k','kEpsilon'))
        for blending in BLENDING:
            p['turbulence_bc']['epsilon']=selected('epsilon','epsilonWallFunction',blending=blending)
            self.assertIn('blending '+blending,condition(p,'epsilon','kEpsilon'))
        with self.assertRaises(ValueError):condition(p,'epsilon','fgmEWTKEpsilon')
        p['role']='inlet'
        with self.assertRaises(ValueError):condition(p,'epsilon','kEpsilon')
        p['turbulence_bc']['k']=selected('epsilon','epsilonWallFunction')
        with self.assertRaises(ValueError):condition(p,'k','kEpsilon')
    def test_advanced_function_and_custom_type(self):
        p=patch_state();s='uniformValue table ((0 0.02) (1 0.04));\nvalue uniform 0.02;'
        p['turbulence_bc']={'k':dict(type='uniformFixedValue',mode='dictionary',dictionary=s)}
        self.assertIn(s,condition(p,'k','kEpsilon'))
        p['turbulence_bc']['k']['type']='customScalarCondition'
        self.assertIn('customScalarCondition',condition(p,'k','kEpsilon'))
        for bad in ('} other {value uniform 0;','type fixedValue; value uniform 0;','#include "other"','value uniform $x;'):
            p['turbulence_bc']['k']['dictionary']=bad
            with self.assertRaises(ValueError):condition(p,'k','kEpsilon')
    def test_gui_save_switch_export(self):
        from PySide6.QtWidgets import QApplication
        from generator_gui import GeneratorWindow
        app=QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent/'output') as tmp:
            root=Path(tmp);source=root/'pdf';fixture(source);bp=root/'boundary';bp.write_text(BOUNDARY)
            w=GeneratorWindow(root/'ui')
            try:
                w.create_project_at('Turbulence',root);w.case_form.controls['turbulence'].setCurrentText('kEpsilon');e=w.boundary_editor;e.load_boundary(bp)
                e.role.setCurrentIndex(e.role.findData('inlet'));ke=e.turbulence_controls['k'];ee=e.turbulence_controls['epsilon']
                ke.type.setCurrentIndex(ke.type.findData('turbulentIntensityKineticEnergyInlet'));ke.controls['intensity'].setText('.07')
                ee.type.setCurrentIndex(ee.type.findData('turbulentMixingLengthDissipationRateInlet'));ee.controls['mixingLength'].setText('.015')
                e.list.setCurrentRow(1);e.role.setCurrentIndex(e.role.findData('outlet'));ke.type.setCurrentIndex(ke.type.findData('zeroGradient'))
                e.list.setCurrentRow(2);e.role.setCurrentIndex(e.role.findData('wall'));ee.type.setCurrentIndex(ee.type.findData('epsilonWallFunction'));ee.controls['blending'].setCurrentText('binomial')
                e.list.setCurrentRow(0);self.assertEqual(ke.controls['intensity'].text(),'.07');w.save_project_to(w.project_path);path=w.project_path
                e.restore({});w.load_project_from(path);self.assertEqual(ke.controls['intensity'].text(),'.07')
                c=e.request();o=CaseOptions(turbulence='kEpsilon');dest=root/'case';export_case(source,dest,o,write_case_files=True,boundary_setup=c)
                k=(dest/'0/k').read_text();eps=(dest/'0/epsilon').read_text()
                self.assertIn('turbulentIntensityKineticEnergyInlet',k);self.assertIn('outlet { type zeroGradient;',k)
                self.assertIn('mixingLength 0.014999',eps);self.assertIn('blending binomial',eps)
                e.load_boundary(bp);self.assertEqual(e.turbulence_controls['k'].controls['intensity'].text(),'.07')
            finally:w.close();w.deleteLater();app.processEvents()

if __name__=='__main__':unittest.main()
