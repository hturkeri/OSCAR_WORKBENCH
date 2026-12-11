import json,tempfile,time,unittest,sys
from pathlib import Path
from unittest.mock import patch
from PySide6.QtWidgets import QApplication
from generator_gui import GeneratorWindow
from openfoam_case import CaseOptions,SOLVERS,export_case
from test_openfoam_case import fixture

class GeneratorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=Path(__file__).parent/'output');self.root=Path(self.tmp.name)
    def tearDown(self):self.tmp.cleanup()
    def wait(self,w):
        deadline=time.monotonic()+150
        while (w.queue.current or w.queue.pending) and time.monotonic()<deadline:self.app.processEvents();time.sleep(.02)
        self.assertIsNone(w.queue.current,'Timeout');self.assertEqual(w.queue.history[-1]['state'],'Tamamlandı',w.log.toPlainText()[-3000:])
    def test_end_to_end_generator(self):
        w=GeneratorWindow(self.root/'ui');w.show();self.app.processEvents()
        try:
            self.assertFalse(hasattr(w,'viewer'));self.assertFalse(hasattr(w,'run_case'))
            self.assertFalse(any(name.startswith('vtkmodules') for name in sys.modules))
            w.create_project_at('Generator test',self.root);m=w.fgm_model
            m.form.set_values({'z_count':3,'c_count':7,'defect_number':3,'max_cpu':2,'slope':.15,'curve':.25,'flame_timeout':60.})
            m.load_species();m.calculate_flame();self.wait(w)
            m.pdf_inputs['means'].setText('5');m.pdf_inputs['segs'].setText('0,0.5,1');m.pdf_inputs['cpu'].setText('2');m.calculate_pdf();self.wait(w)
            target=Path(w.export_destination.text())
            with patch('generator_gui.QDesktopServices.openUrl',return_value=True) as opened:
                w.export_files(True);self.wait(w);self.assertFalse(target.exists());opened.assert_not_called()
                w.export_files(False);self.wait(w);self.assertTrue((target/'constant/thermophysicalProperties').exists())
                opened.assert_called_once();self.assertEqual(Path(opened.call_args.args[0].toLocalFile()),target)
            self.assertTrue((target/'constant/fgmTable').exists());self.assertTrue((target/'system/controlDict').exists());self.assertTrue((target/'0/ha').exists())
            saved=w.project_data();w.load_project_from(w.project_path);self.assertEqual(w.project_data(),saved)
            m.display_table(w.pdf_output.text(),'table.npz');self.assertEqual(w.steps.currentRow(),6)
        finally:w.close();self.app.processEvents()
    def test_thermo_all_solvers_and_solids(self):
        source=self.root/'pdf';fixture(source)
        solid={'region':'wall','rho':7800,'Cp':500,'kappa':15,'Hf':0,'molWeight':56}
        for solver in SOLVERS:
            cht=solver.startswith('cht');spray='Spray' in solver or solver=='sprayFGMFoam'
            options=CaseOptions(solver=solver,region='gas' if cht else '',platform='windows')
            target=self.root/solver;report=export_case(source,target,options,solids=[solid] if cht else [])
            dest=target/'constant'/options.region
            for filename in ('fgmTable','table.npz','tableMetadata.json','thermophysicalProperties','fgmProperties','radiationProperties','turbulenceProperties','fgmControlDict.inc'):self.assertTrue((dest/filename).is_file(),filename)
            if spray:self.assertTrue((dest/'fgmCarrierThermo').exists());self.assertTrue((dest/'sprayCloudProperties').exists())
            if cht:
                text=(target/'constant/wall/thermophysicalProperties').read_text();self.assertIn('rho 7800.0',text);self.assertIn('kappa 15.0',text);self.assertEqual(report['solid_regions'],['wall'])
            self.assertTrue(all(name.endswith('.dll') for name in report['libraries']))
        with self.assertRaises(ValueError):export_case(source,self.root/'invalid',CaseOptions(solver=SOLVERS[-1],region='gas'),solids=[dict(solid,region='gas')])
        self.assertFalse((self.root/'invalid').exists())
    def test_missing_existing_solid_is_rejected(self):
        w=GeneratorWindow(self.root/'ui')
        try:
            w.create_project_at('CHT',self.root)
            w.case_form.set_values({'solver':SOLVERS[-1],'region':'gas'})
            w.keep_solids.setChecked(True)
            w.auto_liquid.setChecked(False)
            with self.assertRaisesRegex(ValueError,'heSolidThermo'):w.export_files(True)
            self.assertIsNone(w.queue.current)
        finally:w.close();self.app.processEvents()

if __name__=='__main__':unittest.main()
