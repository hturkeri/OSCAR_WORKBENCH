import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import cantera as ct
from PySide6.QtWidgets import QApplication,QPushButton
from generator_gui import GeneratorWindow


class MechanismFlowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=Path(__file__).parent/'output');self.root=Path(self.tmp.name)
        self.w=GeneratorWindow(self.root/'data');self.folder=self.w.create_project_at('Chemistry',self.root)
        self.w.show();self.app.processEvents();self.p=self.w.mechanism_page;self.m=self.w.fgm_model
    def tearDown(self):
        self.w.close();self.w.deleteLater();self.app.processEvents();self.tmp.cleanup()

    def test_new_selection_forward_and_no_repeated_loading(self):
        self.assertFalse(self.p.selected);self.w.steps.setCurrentRow(2);self.assertEqual(self.w.steps.currentRow(),1)
        self.p.accept_path('gri30.yaml');self.assertEqual(self.m.species.rowCount(),53)
        i=self.m.gas.species_index('CH4');self.m.species.item(i,1).setText('0.8')
        with patch.object(self.m,'load_species',wraps=self.m.load_species) as load:
            self.p.next.click();self.assertEqual(self.w.steps.currentRow(),2)
            self.w.steps.setCurrentRow(1);self.w.steps.setCurrentRow(2);load.assert_not_called()
        self.assertEqual(self.m.species.item(i,1).text(),'0.8')
        labels=[b.text() for b in self.p.findChildren(QPushButton)]
        self.assertFalse(any('türleri listele' in s or 'manifold içe' in s for s in labels))

    def test_bundled_example_is_copied_and_reopens(self):
        self.p.choose_example()
        target=self.w.project_path.parent/'mechanisms/SK54'
        self.assertEqual(self.m.gas.n_species,54)
        for name in ('SK54.yaml','SK54.inp','therm.dat','tran.dat'):
            self.assertTrue((target/name).is_file())
        note=target/'KAYNAK_VE_KULLANIM.txt';note.write_text('user note')
        self.p.choose_example();self.assertEqual(note.read_text(),'user note')
        self.w.load_project_from(self.w.project_path)
        self.assertEqual(self.m.gas.n_species,54)
        self.assertEqual(Path(self.m.loaded_mechanism),target/'SK54.yaml')

    def test_project_open_auto_loads_preserves_compositions(self):
        self.p.accept_path('gri30.yaml');self.m.basis.setCurrentText('Kütle kesri')
        self.w.save_project();before=self.w.project_data()['flame']
        with patch('generator_mechanism.QFileDialog.getOpenFileName',side_effect=AssertionError('No dialog expected')):
            self.w.load_project_from(self.w.project_path)
        self.assertIsNotNone(self.m.gas);self.assertEqual(self.m.species.rowCount(),53)
        self.assertEqual(self.w.project_data()['flame'],before)
        self.assertTrue(self.p.next.isEnabled());self.p.next.click();self.assertEqual(self.w.steps.currentRow(),2)

    def test_missing_file_repair_and_invalid_replacement(self):
        self.p.accept_path('gri30.yaml');path=self.w.project_path
        data=json.loads(path.read_text());data['flame']['mechanism']=str(self.folder/'missing.yaml');path.write_text(json.dumps(data))
        self.w.load_project_from(path);self.assertFalse(self.p.next.isEnabled());self.assertIsNone(self.m.gas)
        self.w.steps.setCurrentRow(2);self.assertEqual(self.w.steps.currentRow(),1)
        self.assertEqual(self.w.flame_form.values()['fuel'],data['flame']['fuel'])
        self.p.accept_path('gri30.yaml');self.assertTrue(self.p.next.isEnabled())
        old=self.m.gas
        bad=self.folder/'bad.yaml';bad.write_text('invalid: [')
        with self.assertRaises(ct.CanteraError):self.p.accept_path(bad)
        self.assertIs(self.m.gas,old);self.assertEqual(self.m.loaded_mechanism,'gri30.yaml')

    def test_incompatible_mechanism_warns_and_blocks_production(self):
        self.p.accept_path('gri30.yaml');fuel=self.m.form.controls['fuel'].text();progress=self.m.form.controls['progress'].text()
        self.p.accept_path('h2o2.yaml')
        self.assertIn('uyumsuz',self.p.message.text());self.assertIn('C tanımında',self.p.message.text())
        self.assertEqual(self.m.form.controls['progress'].text(),progress)
        self.assertIn('CH4',self.m.form.controls['fuel'].text())
        with self.assertRaises(ValueError):self.m.config_values()
        self.p.next.click();self.assertEqual(self.w.steps.currentRow(),2)  # Editing remains accessible.

    def test_relative_project_path_legacy_and_chemkin_callback(self):
        mechanism=self.folder/'saved.yaml';ct.Solution('gri30.yaml').write_yaml(str(mechanism))
        self.w.use_yaml(str(mechanism));self.assertTrue(self.p.selected);self.assertIsNotNone(self.m.gas)
        path=self.w.project_path;data=json.loads(path.read_text());data['flame']['mechanism']='saved.yaml';data['ui'].pop('mechanism_selected');path.write_text(json.dumps(data))
        self.w.load_project_from(path);self.assertEqual(Path(self.m.loaded_mechanism),mechanism)
        self.assertTrue(self.p.next.isEnabled())
        self.p.begin_change();self.p.chemkin.setChecked(True);self.assertFalse(self.p.pick.isVisible());self.assertTrue(self.p.convert.isVisible())
        self.p.cancel_change();self.assertFalse(self.p.choice.isVisible());self.assertIsNotNone(self.m.gas)

    def test_manifold_import_bypasses_chemistry(self):
        folder=self.folder/'imported';folder.mkdir();(folder/'manifold.npz').touch();(folder/'metadata.json').write_text('{}')
        with patch('fgm_workflow.QFileDialog.getExistingDirectory',return_value=str(folder)):self.m.import_manifold()
        self.assertEqual(self.w.steps.currentRow(),4);self.assertEqual(self.m.pdf_inputs['source'].text(),str(folder))

    def test_cancel_selection_and_changed_file(self):
        mechanism=self.folder/'local.yaml';ct.Solution('gri30.yaml').write_yaml(str(mechanism))
        self.p.accept_path(mechanism);old=self.m.gas
        self.p.begin_change()
        with patch('generator_mechanism.QFileDialog.getOpenFileName',return_value=('','')):self.p.choose_yaml()
        self.p.cancel_change();self.assertIs(self.m.gas,old)
        mechanism.write_text('not valid: [')
        self.w.steps.setCurrentRow(2);self.assertEqual(self.w.steps.currentRow(),1);self.assertIsNone(self.m.gas)
        ct.Solution('gri30.yaml').write_yaml(str(mechanism))
        self.p.accept_path(mechanism);self.assertIsNotNone(self.m.gas)
        self.assertEqual(self.p.intro.text(),'Projenize bağlı mekanizmayla devam edin.')


if __name__=='__main__':unittest.main()
