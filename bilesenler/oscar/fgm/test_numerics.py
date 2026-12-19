import json
import tempfile
import unittest
from pathlib import Path
import numpy as np
from scipy.integrate import quad
from scipy.special import beta
from pdf_table import beta_weights, generate, export_foam
from fgm import Config


class Numerics(unittest.TestCase):
    def test_moments_and_limits(self):
        z = np.array([0,.001,.03,.06,.2,.8,1.])
        for m in (0,1e-6,.03,.5,.999999,1):
            for g in (0,1e-8,.01,.3,.99,1):
                w = beta_weights(z,m,g)
                self.assertTrue(np.all(w >= 0))
                self.assertAlmostEqual(w.sum(),1,places=10)
                self.assertAlmostEqual(w@z,m,places=8)
        np.testing.assert_allclose(beta_weights(z,.045,0),[0,0,.5,.5,0,0,0])
        np.testing.assert_allclose(beta_weights(z,.3,1),[.7,0,0,0,0,0,.3])

    def test_independent_quadrature(self):
        z = np.array([0,.02,.1,.4,.7,1])
        v = np.array([2,4,1,8,3,7.])
        for a,b in ((.2,.4),(2,5),(10,3)):
            m=a/(a+b)
            actual=beta_weights(z,m,1/(a+b+1))@v
            expected=quad(lambda x: np.interp(x,z,v),0,1,weight='alg',
                          wvar=(a-1,b-1),epsabs=1e-8,limit=500)[0]/beta(a,b)
            self.assertAlmostEqual(actual,expected,places=6)

    def test_pdf_favre_and_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            src=root/'source'
            src.mkdir()
            (src/'metadata.json').write_text(json.dumps({'schema':'fgm-manifold-2'}))
            names=['rho_kg_m3','omega_c_kg_m3_s','omega_C_kg_m3_s','Y_A','Y_B']
            v=np.empty((2,2,2,5))
            v[0]=[1,2,4,1,0]
            v[1]=[2,8,16,0,1]
            np.savez(src/'manifold.npz',Z=[0.,1.],c=[0.,1.],enthalpy_defect=[0.,100.],values=v,columns=names)
            dest=generate(src,root/'result',3,[0,.5,1],log=lambda x:None)
            with np.load(dest/'table.npz') as t:
                np.testing.assert_allclose(t['values'][1,1,0,0],[4/3,4,8,.5,.5])
                self.assertEqual(t['values'].shape,(3,3,2,2,5))
            text=(dest/'fgmTable').read_text()
            self.assertFalse((dest/'table.csv').exists())
            with_csv=generate(src,root/'csv',3,[0,.5,1],log=lambda x:None,write_csv=True)
            self.assertEqual(len((with_csv/'table.csv').read_text().splitlines()),1+3*3*2*2)
            self.assertEqual(text,(with_csv/'fgmTable').read_text())
            parallel=generate(src,root/'parallel',3,[0,.5,1],log=lambda x:None,max_cpu=2)
            with np.load(dest/'table.npz') as serial, np.load(parallel/'table.npz') as other:
                np.testing.assert_array_equal(serial['values'],other['values'])
            self.assertEqual(text,(parallel/'fgmTable').read_text())
            self.assertIn('shape (3 3 2 2);',text)
            self.assertIn('f000\n36\n(',text)
            extra=0.15637226482558783
            dest2=generate(src,root/'extra',3,[0,.5,1],log=lambda x:None,extra_means=[extra])
            with np.load(dest2/'table.npz') as t:
                self.assertEqual(t['Zmean'][1],extra)
                np.testing.assert_allclose(t['values'][1,0,0,0,3:], [1-extra,extra])
            with self.assertRaises(ValueError):
                generate(src,root/'invalid',3,[0,1],log=lambda x:None,extra_means=[1.1])

    def test_validation(self):
        for z,m,g in (([.1,1],.5,.1),([0,1],.5,-.1),([0,1],float('nan'),0)):
            with self.assertRaises(ValueError):
                beta_weights(z,m,g)
        with self.assertRaises(ValueError):
            Config(defect_number=1).validate()


if __name__=='__main__':
    unittest.main()
