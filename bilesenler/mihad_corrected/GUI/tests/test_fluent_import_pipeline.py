"""Fluent import queues conversion, millimetre scaling and renumbering."""
import os,sys,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from foamstudio.ui import mainwindow as ui

class ImportTests(unittest.TestCase):
    def run_import(self,kind='fluent',missing=False):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        case=Path(tmp.name);(case/'system').mkdir()
        obj=SimpleNamespace(case_dir=case,require_foam=lambda:True,
            runner=SimpleNamespace(busy=False,submit=Mock()),settings=Mock(),
            _confirm_replace_mesh=Mock(return_value=True),writer=Mock(),console=Mock(),
            after_mesh_read=Mock(),inst=SimpleNamespace(has_app=lambda app:not(missing and app=='renumberMesh')))
        with patch.object(ui.QFileDialog,'getOpenFileName',return_value=(str(case/'input.msh'),'')), \
             patch.object(ui,'copy_through_tgrid',return_value=False), \
             patch.object(ui,'scan_fluent_mesh',return_value={'dimension':3,'zones':{'inlet':'velocity-inlet'}}), \
             patch.object(ui,'boundary_types_from_fluent',return_value={'inlet':'velocity-inlet'}), \
             patch.object(ui.QMessageBox,'warning'):
            ui.MainWindow.import_mesh(obj,kind)
        return obj
    def test_order_arguments_and_final_reload(self):
        obj=self.run_import();jobs=obj.runner.submit.call_args.args[0]
        self.assertEqual([j.app for j in jobs],['fluent3DMeshToFoam','transformPoints','renumberMesh'])
        self.assertEqual(jobs[1].args,['-scale','(0.001 0.001 0.001)'])
        self.assertEqual(jobs[2].args,['-overwrite'])
        jobs[0].on_done(0);jobs[1].on_done(0);obj.after_mesh_read.assert_not_called()
        with patch.object(ui.polymesh,'has_mesh',return_value=True):jobs[2].on_done(0)
        obj.after_mesh_read.assert_called_once_with({'inlet':'velocity-inlet'},display=True,announce=True,new_mesh=True)
        self.assertTrue(all(not j.allow_fail for j in jobs))
    def test_scale_failure_is_not_reported_as_success(self):
        obj=self.run_import();jobs=obj.runner.submit.call_args.args[0]
        jobs[0].on_done(0);jobs[1].on_done(1)
        obj.after_mesh_read.assert_not_called();obj.console.error.assert_called_once()
    def test_missing_tool_stops_before_replacing_mesh(self):
        obj=self.run_import(missing=True)
        obj.runner.submit.assert_not_called();obj._confirm_replace_mesh.assert_not_called()
    def test_other_imports_not_scaled(self):
        obj=self.run_import(kind='star')
        jobs=obj.runner.submit.call_args.args[0];self.assertEqual(len(jobs),1)

if __name__=='__main__':unittest.main()
