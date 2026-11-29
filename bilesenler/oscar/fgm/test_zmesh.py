import unittest
import numpy as np
import cantera as ct
from fgm import Config, clustered_z_grid, interpolate_enthalpy_slice, correct_table_enthalpy, heat_loss_slices


class ZMeshTests(unittest.TestCase):
    def test_mesh_size_endpoints_and_clustering(self):
        st=.055
        for n in range(3,42):
            z=clustered_z_grid(n,st,3.)
            self.assertEqual(len(z),n)
            self.assertEqual(z[0],0.)
            self.assertEqual(z[-1],1.)
            self.assertIn(st,z)
            self.assertTrue(np.all(np.diff(z)>0))
        z=clustered_z_grid(31,st,3.)
        k=list(z).index(st)
        self.assertLess(z[k]-z[k-1],z[1]-z[0])
        self.assertLess(z[k+1]-z[k],z[-1]-z[-2])
        for n in (0,2,3.5,True):
            with self.assertRaises(ValueError):
                clustered_z_grid(n,st)

    def test_enthalpy_species_source_interpolation(self):
        gas=ct.Solution('gri30.yaml')
        gas.transport_model='unity-Lewis-number'
        weights={gas.species_index('CO2'):1.,gas.species_index('H2O'):1.}
        eta=np.array([-1.,0.,1.])
        anchors=[]
        for phi in (.8,1.2):
            gas.TP=500.,ct.one_atm
            gas.set_equivalence_ratio(phi,'CH4:1','O2:1,N2:3.76')
            h=gas.enthalpy_mass; yu=gas.Y.copy()
            gas.equilibrate('HP'); yb=gas.Y.copy()
            Cb=sum(w*yb[i] for i,w in weights.items())
            t=np.zeros((3,11+gas.n_species))
            t[:,0]=[500.,1000.,gas.T]
            t[:,11:]=[yu,(yu+yb)/2,yb]
            t[:,10]=Cb
            correct_table_enthalpy(gas,t,h,ct.one_atm,weights,Cb)
            anchors.append(heat_loss_slices(gas,t,h,ct.one_atm,weights,Cb,eta,300.))
        low,high=anchors
        f=.37
        result=interpolate_enthalpy_slice(gas,low,high,f,ct.one_atm,weights)
        linear=(1-f)*low+f*high
        np.testing.assert_allclose(result[...,7],linear[...,7],atol=1e-4)
        np.testing.assert_allclose(result[...,11:-3],linear[...,11:-3],atol=1e-14)
        np.testing.assert_allclose(result[...,6],linear[...,6])
        for idx in np.ndindex(result.shape[:-1]):
            r=result[idx]
            gas.TPY=r[0],ct.one_atm,r[11:-3]
            self.assertLess(abs(gas.enthalpy_mass-r[7]),1e-4)
            self.assertAlmostEqual(r[1],gas.density)
            self.assertAlmostEqual(r[5],r[6]/(r[10]-r[9]))
        np.testing.assert_allclose(result[:,0,0],300.,atol=1e-6)

    def test_config(self):
        for fields in ({'z_count':2},{'z_count':True},{'z_cluster_power':7},{'flame_timeout':0}):
            with self.assertRaises(ValueError):
                Config(**fields).validate()
        with self.assertRaises(ValueError):
            Config.from_dict({'phi_count':7})


if __name__=='__main__':
    unittest.main()
