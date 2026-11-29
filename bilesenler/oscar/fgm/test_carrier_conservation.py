import unittest
import numpy as np
from openfoam.tools.prepare_spray_thermo import validate_coordinates

class ConservationTests(unittest.TestCase):
    def check(self,y,z=.3,c=0.):
        return validate_coordinates(np.array([y]),np.array([z]),np.array([c]),
            np.array([1.,0.,0.]),np.zeros(3),np.eye(3),np.array([1.,0.,0.]),np.array([0.,1.,0.]),['A','B','C'])
    def test_bounded_numerical_drift(self):
        result=self.check([.3+3e-6,.7-3e-6,0])
        self.assertFalse(result['strict_Z_check_passed']);self.assertFalse(result['table_modified'])
    def test_reject_wrong_stream_or_progress(self):
        for y,c in [([.3+6e-6,.7-6e-6,0],0),([.3,.7-2e-5,2e-5],0),([.3,.7,0],.01),([.3,.8,0],0)]:
            with self.subTest(y=y,c=c),self.assertRaises(ValueError):self.check(y,c=c)
    def test_export_refresh_and_busy_buttons(self):
        import json,tempfile
        from pathlib import Path
        from unittest.mock import patch
        from PySide6.QtWidgets import QApplication
        from generator_gui import GeneratorWindow
        app=QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent/'output') as tmp:
            root=Path(tmp);w=GeneratorWindow(root/'ui')
            try:
                w.create_project_at('test',root);source=root/'pdf';source.mkdir()
                (source/'metadata.json').write_text(json.dumps({'source_metadata':{'config':{'fuel':'NC12H26:1'}}}))
                w.export_source.setText(str(source));w.case_form.set_values({'solver':'simpleSprayFGMFOAM','liquid':'CH3OH'})
                with patch.object(w.queue,'submit') as submit:
                    w.export_files(True);submit.assert_called_once()
                    self.assertEqual(w.case_form.controls['liquid'].text(),'C12H26')
                self.assertGreaterEqual(len(w.busy_buttons),4)
                w.queue.current={'title':'export','state':'Çalışıyor'};w.job_changed()
                self.assertTrue(all(not b.isEnabled() for b in w.busy_buttons))
                w.queue.current=None;w.job_changed();self.assertTrue(all(b.isEnabled() for b in w.busy_buttons))
            finally:w.queue.current=None;w.close();app.processEvents()

if __name__=='__main__':unittest.main()
