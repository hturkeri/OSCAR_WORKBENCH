"""Small physics/data regressions; no solver run and no manufactured validation."""
import unittest,tempfile
from pathlib import Path
import numpy as np
from report import ref,numeric_list,crossings
from mesh import header

class BenchmarkTests(unittest.TestCase):
    def test_reference_tables(self):
        for name,n in [('A3_mean.csv',37),('A3_rms.csv',37),('A4_mean.csv',37),('A4_rms.csv',37),('A5.csv',134),('A6.csv',134),('A7.csv',235),('A8.csv',274),('A9.csv',13)]:
            data=ref(name);self.assertEqual(len(data),n)
            for col in data.dtype.names:
                self.assertTrue(np.isfinite(data[col]).all(),(name,col))
                if '_u' in col:self.assertTrue((data[col]>=0).all(),(name,col))
        for tag in ['A3','A4']:
            np.testing.assert_array_equal(ref(tag+'_mean.csv')['r_mm'],ref(tag+'_rms.csv')['r_mm'])
        self.assertAlmostEqual(ref('A7.csv')['D32_um'][0],34.)

    def test_track_crossing_and_compact_lists(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            def write(name,body): (p/name).write_text(header('scalarField',name)+body)
            write('positions','2 ((.01 0 .01) 0 (.01 0 .02) 1)')
            write('U','2 ((2 0 4) (2 0 4))')
            for name,body in [('origId','2{7}'),('origProcId','2{0}'),('age','2(0 .0025)'),('d','2(.00004 .00002)'),('nParticle','2{10}')]:write(name,body)
            np.testing.assert_array_equal(numeric_list(p/'origId'),[7,7])
            result=crossings(p)
            np.testing.assert_allclose(result,[[.015,.01,.00003,10,4,2]],rtol=1e-12)

if __name__=='__main__':unittest.main()
