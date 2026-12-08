import json
import tempfile
import unittest
from pathlib import Path
from output_files import output_directory
from pdf_table import generate


class OutputTests(unittest.TestCase):
    def test_replacement_failure_and_unrelated_files(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)
            (out/'metadata.json').write_text(json.dumps({'schema':'fgm-manifold-3'}))
            (out/'manifold.npz').write_bytes(b'old')
            (out/'flame_z002_adiabatic.yaml').write_text('old flame')
            (out/'notes.txt').write_text('keep')
            with self.assertRaises(FileExistsError):
                with output_directory(out,'manifold'):
                    self.fail('Must not start without overwrite')
            with self.assertRaises(RuntimeError):
                with output_directory(out,'manifold',True) as stage:
                    (stage/'manifold.npz').write_bytes(b'partial')
                    raise RuntimeError('solver failure')
            self.assertEqual((out/'manifold.npz').read_bytes(),b'old')
            self.assertTrue((out/'metadata.json').exists())
            with output_directory(out,'manifold',True) as stage:
                (stage/'manifold.npz').write_bytes(b'new')
                (stage/'metadata.json').write_text(json.dumps({'schema':'fgm-manifold-3'}))
            self.assertEqual((out/'manifold.npz').read_bytes(),b'new')
            self.assertFalse((out/'flame_z002_adiabatic.yaml').exists())
            self.assertEqual((out/'notes.txt').read_text(),'keep')
            self.assertFalse(list(out.glob('.fgm-stage-*')))
            with self.assertRaises(ValueError):
                with output_directory(out,'pdf',True):
                    self.fail('Reject foreign table')

    def test_same_input_output_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                generate(d,d,overwrite=True)


if __name__=='__main__':
    unittest.main()
