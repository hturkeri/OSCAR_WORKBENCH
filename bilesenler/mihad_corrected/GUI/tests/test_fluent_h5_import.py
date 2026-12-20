"""Exercise the actual worker and GUI completion path with isolated cases."""
import os
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from foamstudio.ui import fluent_h5_import as ui
from foamstudio.ui.mainwindow import MESH_FORMATS
from foamstudio.core.fluenth5_worker import publish
from test_fluent_h5_converter import fixture


class HdfImportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.case = Path(self.tmp.name)
        self.source = self.case/'input with spaces.msh.h5'
        fixture(self.source)
        self.obj = SimpleNamespace(case_dir=self.case, console=Mock(),
            runner=SimpleNamespace(submit=Mock()), writer=Mock(),
            _confirm_replace_mesh=Mock(return_value=True), after_mesh_read=Mock())

    def run_worker(self):
        ui.start_import(self.obj, self.source)
        self.obj._confirm_replace_mesh.assert_not_called()
        job = self.obj.runner.submit.call_args.args[0]
        result = subprocess.run([job.program]+job.args, cwd=job.cwd,
                                capture_output=True, timeout=30,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        return job, result.returncode

    def test_menu_option(self):
        self.assertTrue(any(key == 'fluent-h5' and 'Read Fluent .msh.h5' in label
                            for key, label, _ in MESH_FORMATS))

    def test_real_conversion_published_in_active_case(self):
        job, code = self.run_worker()
        self.assertEqual(code, 0)
        self.assertFalse(job.add_case_arg)
        job.on_done(code)
        pm = self.case/'constant/polyMesh'
        self.assertTrue((pm/'points').is_file())
        self.assertTrue((pm/'conversion.json').is_file())
        from foamstudio.core.polymesh import read_mesh_info
        info = read_mesh_info(self.case)
        self.assertEqual((info.n_cells, info.n_faces, info.n_points), (2, 7, 5))
        self.obj.after_mesh_read.assert_called_once_with(
            {'wall_a':'wall','wall_a_2':'wall'}, display=True, announce=True, new_mesh=True)
        self.assertFalse(list(self.case.glob('.fluent-h5-*')))

    def old_case(self):
        pm = self.case/'constant/polyMesh'
        pm.mkdir(parents=True)
        (pm/'points').write_text('old mesh')
        (self.case/'0').mkdir()
        (self.case/'0/U').write_text('old field')
        return pm

    def test_failed_conversion_keeps_mesh_and_results(self):
        pm = self.old_case()
        self.source.write_bytes(b'not HDF5')
        job, code = self.run_worker()
        self.assertNotEqual(code, 0)
        with patch.object(ui.QMessageBox, 'warning'):
            job.on_done(code)
        self.obj._confirm_replace_mesh.assert_not_called()
        self.obj.after_mesh_read.assert_not_called()
        self.assertEqual((pm/'points').read_text(), 'old mesh')
        self.assertEqual((self.case/'0/U').read_text(), 'old field')

    def test_cancel_keeps_mesh_and_results(self):
        pm = self.old_case()
        self.obj._confirm_replace_mesh.return_value = False
        job, code = self.run_worker()
        job.on_done(code)
        self.obj.after_mesh_read.assert_not_called()
        self.assertEqual((pm/'points').read_text(), 'old mesh')
        self.assertEqual((self.case/'0/U').read_text(), 'old field')

    def test_case_switch_never_writes_to_new_case(self):
        job, code = self.run_worker()
        self.obj.case_dir = self.case/'other-case'
        job.on_done(code)
        self.obj._confirm_replace_mesh.assert_not_called()
        self.assertFalse(self.obj.case_dir.exists())

    def test_initialization_failure_retains_recovery_copy_after_install(self):
        pm = self.old_case()
        job, code = self.run_worker()
        self.assertEqual(code, 0)
        self.obj.after_mesh_read.side_effect = OSError("locked dictionary")
        with patch.object(ui.QMessageBox, 'warning') as warning:
            job.on_done(code)
        backup, = self.case.glob(".oscar-rollback-*")
        self.assertIn(str(backup), warning.call_args.args[-1])
        self.assertEqual((backup/"polyMesh/points").read_text(), "old mesh")
        self.assertEqual((backup/"0/U").read_text(), "old field")
        self.assertTrue((pm/"conversion.json").is_file())

    def test_approved_install_retires_only_old_solution_files(self):
        pm = self.old_case()
        (self.case/"notes.txt").write_text("retain")
        job, code = self.run_worker()
        self.assertEqual(code, 0)
        job.on_done(code)
        self.obj._confirm_replace_mesh.assert_called_once_with(staged=True)
        self.assertTrue((pm/"conversion.json").is_file())
        self.assertFalse((self.case/"0").exists())
        self.assertEqual((self.case/"notes.txt").read_text(), "retain")
        self.assertFalse(list(self.case.glob('.oscar-rollback-*')))

    def test_publication_restores_mesh_on_rename_failure(self):
        pm = self.old_case()
        for name in ("5/p", "processor0/5/U", "processors2/0/p", "postProcessing/data",
                     "foamstudio_residuals.json"):
            target = self.case/name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"old results")
        def snapshot():
            return {p.relative_to(self.case): p.read_bytes() for p in self.case.rglob("*")
                    if p.is_file() and not p.relative_to(self.case).parts[0].startswith((".fluent-h5-", "log."))}
        before = snapshot()
        job, code = self.run_worker()
        self.assertEqual(code, 0)
        stage = next(self.case.glob('.fluent-h5-*'))
        original = Path.rename
        def rename(path, dest):
            if path == stage/'constant/polyMesh':
                raise OSError('simulated publication failure')
            return original(path, dest)
        with patch.object(Path, 'rename', rename), self.assertRaises(OSError):
            publish(stage, self.case, reset_results=True)
        self.assertEqual(before, snapshot())
        self.assertFalse(list(self.case.glob('.oscar-rollback-*')))
        self.assertEqual((pm/'points').read_text(), 'old mesh')
        self.obj._confirm_replace_mesh.return_value = False
        job.on_done(code)  # close owned staging directory


if __name__ == '__main__':
    unittest.main()
