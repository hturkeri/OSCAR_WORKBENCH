import tempfile,time,unittest
from pathlib import Path
import numpy as np
import cantera as ct
from PySide6.QtWidgets import QApplication
from professional_studio import RibbonStudio
from fgm_workflow import ProgressDialog

class WorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=Path(__file__).parent/'output');self.root=Path(self.tmp.name)
        self.w=RibbonStudio(self.root/'settings');self.w.show();self.app.processEvents();self.m=self.w.fgm_model
    def tearDown(self):
        self.w.close();self.app.processEvents();self.tmp.cleanup()
    def test_composition_progress_and_apply(self):
        m=self.m;m.load_species();old=m.config_values()
        m.basis.setCurrentText('Kütle kesri');new=m.config_values()
        g=ct.Solution('gri30.yaml');g.X=old['oxidizer'];before=g.X.copy();g.X=new['oxidizer'];np.testing.assert_allclose(g.X,before,atol=1e-14)
        m.basis.setCurrentText('Mol kesri');np.testing.assert_allclose(m.values(2),before,atol=1e-14)
        row=g.species_index('CH4');m.species.item(row,1).setText('2')
        with self.assertRaises(ValueError):m.apply()
        self.assertEqual(self.w.flame_form.values()['fuel'],'CH4:1')
        m.normalize();m.form.controls['fuel_temperature'].setText('430');m.form.controls['oxidizer_temperature'].setText('350');m.apply()
        self.assertEqual(float(self.w.flame_form.controls['minimum_temperature'].text()),350)
        d=ProgressDialog(m,g.species_names,'CO2:1,H2O:1,CO:1');d.defaults();self.assertIn('CO2:1',d.value());d.close()
        m.form.controls['mechanism'].setText('h2o2.yaml');m.load_species()
        self.assertEqual(m.species.rowCount(),10);self.assertEqual(sum(m.values(1)),0)
        with self.assertRaises(ValueError):m.apply()
    def wait_job(self):
        deadline=time.monotonic()+150
        while (self.w.queue.current or self.w.queue.pending) and time.monotonic()<deadline:self.app.processEvents();time.sleep(.02)
        self.app.processEvents();self.assertIsNone(self.w.queue.current,'Job timeout')
        self.assertEqual(self.w.queue.history[-1]['state'],'Tamamlandı',self.w.log.toPlainText()[-3000:])
    def test_actual_flame_and_pdf_actions(self):
        self.w.create_project_at('workflow',self.root);m=self.m
        m.form.set_values({'z_count':3,'c_count':7,'defect_number':3,'max_cpu':2,'flame_timeout':60.,'slope':.15,'curve':.25})
        m.load_species();m.calculate_flame();self.wait_job()
        self.assertTrue((Path(m.manifold.text())/'manifold.npz').exists())
        m.pdf_inputs['source'].setText(m.manifold.text());m.pdf_inputs['means'].setText('5');m.pdf_inputs['cpu'].setText('2');m.pdf_inputs['segs'].setText('0,0.5,1')
        m.calculate_pdf();self.wait_job()
        m.display_table(m.pdf_inputs['output'].text(),'table.npz');self.assertTrue(self.w.table_plot.axes)
        self.w.open_fgm(4);self.assertEqual(m.tabs.currentIndex(),4)
        self.w.load_project_from(self.w.project_path);self.assertEqual(m.pdf_inputs['means'].text(),'5')

if __name__=='__main__':unittest.main()
