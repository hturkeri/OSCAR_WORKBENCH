import tempfile
import unittest
from pathlib import Path
import numpy as np
from openfoam.tools.table_query import Table
from case_boundary import TemperatureTable


class NoProgressClippingTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.path=Path(self.temp.name)/'table.npz'
        self.names=['C_u','C_b','h_min_J_kg','h_ad_J_kg','h_max_J_kg','h_J_kg','T_K','omega_C_kg_m3_s']
        self.values=np.zeros((2,2,2,3,len(self.names)))
        for c in range(2):
            for e in range(3):
                self.values[:,:,c,e,:]=[0,.2,-100,0,100,(e-1)*100,300+100*e,-2+5*c]
        self.save()

    def save(self):
        np.savez(self.path,Zmean=[0,1],Zseg=[0,1],c=[0,1],eta=[-1,0,1],columns=self.names,values=self.values)

    def tearDown(self):
        self.temp.cleanup()

    def test_endpoint_sources_unchanged(self):
        tab=Table(self.path)
        for C,expected in [(0.,-2.),(.2,3.)]:
            _,row=tab.query(.5,0,C,0)
            self.assertAlmostEqual(row[-1],expected)

    def test_out_of_range_C_selects_endpoint_without_changing_C(self):
        tab=Table(self.path)
        for C,expected in [(-.01,0.),(.21,1.),(1.8,1.),(.1,.5)]:
            original=C
            q,row=tab.query(.5,0,C,0)
            self.assertEqual(C,original)
            self.assertAlmostEqual(q[2],expected)
            np.testing.assert_allclose(row,tab.at(.5,0,expected,0))
        for C in (float('nan'),float('inf')):
            with self.assertRaises(ValueError):tab.query(.5,0,C,0)

    def test_direct_lookup_does_not_clip(self):
        tab=Table(self.path)
        with self.assertRaises(ValueError):tab.at(.5,0,1.01,0)
        # Floating-point tolerance accepts the original coordinate, not zero.
        c=-1e-10
        self.assertLess(tab.at(.5,0,c,0)[-1],-2.)

    def test_degenerate_coordinate_is_checked(self):
        self.values[...,1]=0.;self.save();tab=Table(self.path)
        self.assertEqual(tab.query(.5,0,0,0)[0][2],0.)
        self.assertEqual(tab.query(.5,0,.01,0)[0][2],1.)
        self.assertEqual(tab.query(.5,0,-.01,0)[0][2],0.)

    def test_small_positive_span_keeps_true_normalization(self):
        self.values[...,1]=1e-12;self.save();tab=Table(self.path)
        self.assertEqual(tab.query(.5,0,5e-13,0)[0][2],.5)

    def test_boundary_editor_preserves_physical_C(self):
        tab=TemperatureTable(self.path)
        s=dict(Zmean=.5,Zvar=0,C=.3,T=400)
        state=tab.state(s)
        self.assertEqual(state['C'],.3)
        self.assertEqual(state['c'],1.)
        s['C']=.1
        self.assertAlmostEqual(tab.state(s)['c'],.5)


if __name__=='__main__':unittest.main()
