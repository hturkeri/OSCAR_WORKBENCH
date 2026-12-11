import copy,json,os,tempfile,unittest
from pathlib import Path
from case_import import import_case,save_case_fields,read_field
from field_boundary import choices,parameters,condition
from test_boundary_editor import BOUNDARY

ROOT=Path(__file__).parent
def fixture(root):
    (root/'constant/polyMesh').mkdir(parents=True);(root/'constant/polyMesh/boundary').write_text(BOUNDARY)
    (root/'0').mkdir()
    for field,value in dict(T='410',U='(2 3 4)',p='101325',k='.04',epsilon='.08',Zmean='0',Zvar='0',C='0').items():
        body='type fixedValue; value uniform '+value+';'
        if field=='U':body='type fixedValue; value nonuniform List<vector> 2 ((1 0 0) (2 0 0));'
        wall='type noSlip;' if field=='U' else 'type zeroGradient;'
        text=f'FoamFile {{ format ascii; object {field}; }}\ninternalField uniform {value};\nboundaryField {{\nairInlet {{ {body} }}\noutlet {{ type zeroGradient; }}\nwalls {{ {wall} }}\nfrontAndBack {{ type empty; }}\nperiodicA {{ type cyclic; }}\nperiodicB {{ type cyclic; }}\n}}'
        (root/'0'/field).write_text(text)

class CaseImportTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=ROOT/'output');self.root=Path(self.tmp.name);fixture(self.root)
    def tearDown(self):self.tmp.cleanup()
    def test_read_edit_backup_preserve_profiles(self):
        c=import_case(self.root);p=c['patches'][0]
        self.assertEqual(p['T'],410);self.assertEqual(c['initial']['U'],'2 3 4')
        self.assertEqual(p['field_bc']['U']['mode'],'dictionary')
        self.assertIn('nonuniform',p['field_bc']['U']['dictionary'])
        before=(self.root/'0/U').read_text();other=(self.root/'0/C').read_bytes()
        p['T']=420;p['field_bc']['p']={'type':'totalPressure','parameters':parameters('p','totalPressure',101325)}
        backup=save_case_fields(c)
        self.assertEqual((backup/'0/U').read_text(),before)
        self.assertEqual((self.root/'0/C').read_bytes(),other)
        self.assertIn('value uniform 420;', (self.root/'0/T').read_text())
        self.assertIn('nonuniform List<vector> 2 ((1 0 0) (2 0 0))',(self.root/'0/U').read_text())
        self.assertIn('internalField uniform (2 3 4);',(self.root/'0/U').read_text())
        fresh=import_case(self.root);self.assertEqual(fresh['patches'][0]['field_bc']['p']['type'],'totalPressure')
        # Can save twice without a false stale-file conflict.
        save_case_fields(c)
    def test_stale_or_malformed_does_not_write(self):
        c=import_case(self.root);old=(self.root/'0/T').read_bytes()
        (self.root/'0/U').write_text((self.root/'0/U').read_text()+'\n// changed')
        with self.assertRaisesRegex(ValueError,'değişti'):save_case_fields(c)
        self.assertEqual((self.root/'0/T').read_bytes(),old)
        (self.root/'0/U').write_text('#include "hidden"')
        with self.assertRaisesRegex(ValueError,'Include'):import_case(self.root)
    def test_regex_and_nonuniform_internal(self):
        f=self.root/'0/k';f.write_text('internalField nonuniform List<scalar> 2 (0.02 0.03);\nboundaryField { ".*" {type zeroGradient;} airInlet {type fixedValue; value uniform .09;} }')
        c=import_case(self.root);self.assertEqual(c['patches'][0]['k'],.09)
        save_case_fields(c)
        self.assertIn('internalField nonuniform List<scalar> 2 (0.02 0.03);',f.read_text())
    def test_guided_choices(self):
        for field in ('T','U','p'):
            for kind in choices(field):
                if kind=='auto':continue
                value='1 0 0' if field=='U' else 300 if field=='T' else 101325
                p=dict(mesh_type='wall',role='wall',**{field:value},field_bc={field:dict(type=kind,parameters=parameters(field,kind,value))})
                self.assertIn('type '+kind+';',condition(p,field))
        p={'T':300,'field_bc':{'T':dict(type='fixedValue',mode='dictionary',dictionary='')}}
        with self.assertRaises(ValueError):condition(p,'T')
    def test_gui_import_switch_persist_and_save(self):
        from PySide6.QtWidgets import QApplication
        from generator_gui import GeneratorWindow
        app=QApplication.instance() or QApplication([]);w=GeneratorWindow(self.root/'ui')
        try:
            w.case_form.controls['turbulence'].setCurrentText('kEpsilon');e=w.boundary_editor;e.load_case(self.root)
            self.assertEqual(e.read_button.text(),'Case oku…');self.assertEqual(e.controls['T'].value(),410)
            self.assertTrue(e.field_controls['U'].expert.isChecked())
            t=e.field_controls['T'];t.type.setCurrentIndex(t.type.findData('inletOutlet'));t.controls['inletValue'].setText('430')
            e.list.setCurrentRow(1);t.type.setCurrentIndex(t.type.findData('zeroGradient'));self.assertEqual(t.controls,{})
            e.list.setCurrentRow(0);self.assertEqual(t.controls['inletValue'].text(),'430')
            state=json.loads(json.dumps(e.state()));e.restore(state);self.assertEqual(t.controls['inletValue'].text(),'430')
            e.save_case();self.assertIn('inletValue uniform 430;', (self.root/'0/T').read_text())
            self.assertIn('nonuniform List<vector>',(self.root/'0/U').read_text())
            u=e.field_controls['U'];u.type.setCurrentIndex(u.type.findData('flowRateInletVelocity'))
            self.assertTrue(u.controls['rho'].isHidden());u.controls['flowRateMode'].setCurrentText('massFlowRate');self.assertFalse(u.controls['rho'].isHidden())
        finally:w.close();w.deleteLater();app.processEvents()

if __name__=='__main__':unittest.main()
