import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from PySide6.QtWidgets import QApplication,QFileDialog
from professional_studio import RibbonStudio
from output_files import inspect_output,output_directory

class OutputPreflightTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=Path(__file__).parent/'output');self.root=Path(self.tmp.name)
        self.out=self.root/'manifold';self.out.mkdir()
        (self.out/'metadata.json').write_text(json.dumps({'schema':'fgm-manifold-4'}));(self.out/'manifold.npz').write_bytes(b'previous')
    def tearDown(self):self.tmp.cleanup()
    def test_stage_failure_preserves_previous(self):
        with self.assertRaises(RuntimeError):
            with output_directory(self.out,'manifold',True) as stage:
                (stage/'manifold.npz').write_bytes(b'new');raise RuntimeError('failed solve')
        self.assertEqual((self.out/'manifold.npz').read_bytes(),b'previous')
        with self.assertRaises(ValueError):inspect_output(self.out,'pdf')
        fresh=self.root/'fresh';self.assertEqual(inspect_output(fresh,'manifold'),[]);self.assertFalse(fresh.exists())
    def test_cancel_overwrite_and_choose(self):
        w=RibbonStudio(self.root/'ui');w.manifold.setText(str(self.out));w.pdf_source.setText(str(self.out));w.overwrite.setChecked(False)
        try:
            with patch.object(w.queue,'submit') as submit,patch.object(w,'output_collision_choice',return_value='cancel'):
                w.run_flame();submit.assert_not_called()
            with patch.object(w.queue,'submit') as submit,patch.object(w,'output_collision_choice',return_value='overwrite'):
                w.run_flame();self.assertIn('--overwrite',submit.call_args.args[1][0]);self.assertTrue(w.fgm_model.overwrite.isChecked())
            self.assertEqual((self.out/'manifold.npz').read_bytes(),b'previous')
            fresh=self.root/'fresh';fresh.mkdir();w.overwrite.setChecked(False)
            with patch.object(w,'output_collision_choice',return_value='choose'),patch.object(QFileDialog,'getExistingDirectory',return_value=str(fresh)):
                self.assertTrue(w.prepare_output('manifold'))
            self.assertEqual(w.manifold.text(),str(fresh));self.assertEqual(w.fgm_model.manifold.text(),str(fresh));self.assertEqual(w.pdf_source.text(),str(fresh))
            w.pdf_output.setText(str(fresh))
            with self.assertRaises(ValueError):w.prepare_output('pdf')
        finally:w.close();self.app.processEvents()

if __name__=='__main__':unittest.main()
