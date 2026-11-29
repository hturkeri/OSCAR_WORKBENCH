"""Real CHEMKIN conversion and desktop project/YAML workflow tests."""
import tempfile,time,unittest,re
from pathlib import Path
from unittest.mock import patch
import cantera as ct
from cantera import yaml2ck
from PySide6.QtWidgets import QApplication,QFileDialog
from project_yaml import convert_yaml,YamlDialog,safe_name
from professional_studio import RibbonStudio

class ProjectYamlTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])
        cls.tmp=tempfile.TemporaryDirectory(dir=Path(__file__).parent/'output')
        cls.root=Path(cls.tmp.name);cls.inputs=cls.root/'girdi dosyalari';cls.inputs.mkdir()
        cls.gas=ct.Solution('h2o2.yaml')
        cls.chem,cls.thermo,cls.transport=yaml2ck.convert(cls.gas,mechanism_path=cls.inputs/'chem.inp',thermo_path=cls.inputs/'thermo.dat',transport_path=cls.inputs/'tran.dat')
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def test_conversion_validation_and_overwrite(self):
        target=self.root/'conversion';target.mkdir()
        args=dict(project_dir=target,name='hidrojen',chemistry=str(self.chem),thermo=str(self.thermo),transport=str(self.transport))
        result=convert_yaml(**args);gas=ct.Solution(result['path'])
        self.assertEqual(gas.n_reactions,self.gas.n_reactions);self.assertEqual(gas.species_names,self.gas.species_names)
        gas.TPX=900,ct.one_atm,'H2:2,O2:1,N2:3.76';self.gas.TPX=gas.TPX
        self.assertAlmostEqual(gas.cp_mass,self.gas.cp_mass,places=4)
        self.assertAlmostEqual(gas.viscosity,self.gas.viscosity,places=10)
        before=Path(result['path']).read_bytes()
        with self.assertRaises(FileExistsError):convert_yaml(**args)
        bad=self.inputs/'bad.inp';bad.write_text('invalid chemistry')
        with self.assertRaises(Exception):convert_yaml(**dict(args,chemistry=str(bad),overwrite=True))
        self.assertEqual(before,Path(result['path']).read_bytes())
        convert_yaml(**dict(args,overwrite=True))
        self.assertFalse(list(target.glob('.yaml-*')))
    def test_project_and_dialog(self):
        w=RibbonStudio(self.root/'ui');w.show();self.app.processEvents()
        try:
            folder=w.create_project_at('Deneme proje',self.root)
            self.assertTrue(w.project_path.is_file());self.assertEqual(w.manifold.text(),str(folder/'manifold'))
            with self.assertRaises(FileExistsError):w.create_project_at('Deneme proje',self.root)
            dialog=YamlDialog(w,folder,w.yaml_state,w.use_yaml)
            selections=iter([str(self.chem),str(self.thermo),str(self.transport)]);starts=[]
            def choose(*args):starts.append(args[2]);return next(selections),''
            with patch.object(QFileDialog,'getOpenFileName',side_effect=choose):
                for key in ('chemistry','thermo','transport'):dialog.browse(key)
            self.assertEqual(starts[1:], [str(self.inputs)]*2)
            dialog.name.setText('proje kimyasi.yaml');dialog.start()
            deadline=time.monotonic()+30
            while dialog.worker.isRunning() and time.monotonic()<deadline:
                self.app.processEvents();dialog.worker.wait(10)
            self.assertFalse(dialog.worker.isRunning());self.app.processEvents()
            output=folder/'proje kimyasi.yaml';self.assertTrue(output.is_file(),dialog.status.text())
            self.assertEqual(w.flame_form.controls['mechanism'].text(),str(output))
            self.assertEqual(w.case_form.controls['mechanism'].text(),str(output))
            data=w.project_data();w.yaml_state={};w.load_project_from(w.project_path)
            self.assertEqual(w.project_data(),data);dialog.close()
        finally:w.close();self.app.processEvents()
    def test_names(self):
        for value in ('../outside','NUL','COM1.txt','bad/name','file.',''):
            with self.assertRaises(ValueError):safe_name(value)

    def test_endofdata_preserves_source_and_strict_validation(self):
        target=self.root/'endofdata';target.mkdir()
        original=self.thermo.read_bytes()
        modified,count=re.subn(rb'(?m)^END\s*$',b'ENDOFDATA\r\n',original)
        self.assertGreater(count,0)
        source=target/'therm.dat';source.write_bytes(modified)
        result=convert_yaml(target,'normalized',str(self.chem),str(source),str(self.transport))
        self.assertEqual(source.read_bytes(),modified)
        self.assertEqual(len(result['normalizations']),1)
        self.assertEqual(ct.Solution(result['path']).n_species,self.gas.n_species)
        # Corrupt a coefficient: the terminator adaptation must not hide errors.
        broken=modified.replace(b'E+',b'X+',1);self.assertNotEqual(broken,modified)
        source.write_bytes(broken)
        with self.assertRaises(Exception):convert_yaml(target,'bad',str(self.chem),str(source),str(self.transport))
        self.assertFalse((target/'bad.yaml').exists())

if __name__=='__main__':unittest.main()
