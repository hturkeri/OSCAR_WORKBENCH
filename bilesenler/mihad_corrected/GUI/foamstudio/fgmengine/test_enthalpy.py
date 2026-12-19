import unittest
import cantera as ct
import numpy as np
from fgm import Config, stream_enthalpies, set_inlet, correct_table_enthalpy, heat_loss_slices, defect_grid


class EnthalpyTests(unittest.TestCase):
    def test_mixing_and_endpoints(self):
        cfg = Config(fuel_temperature=350., oxidizer_temperature=700.)
        gas = ct.Solution(cfg.mechanism)
        hf, ho = stream_enthalpies(gas,cfg)
        for z, expected in [(0.,700.),(1.,350.)]:
            set_inlet(gas,cfg,z,0.,hf,ho)
            self.assertAlmostEqual(gas.T,expected,places=6)
        target = set_inlet(gas,cfg,.1,10000.,hf,ho)
        self.assertAlmostEqual(target,.1*hf+.9*ho-10000.)
        self.assertAlmostEqual(gas.enthalpy_mass,target,places=3)
        self.assertGreater(abs(gas.T-(.1*350+.9*700)),1.)

    def test_correction_thermo_and_source(self):
        gas = ct.Solution('gri30.yaml')
        gas.transport_model = 'unity-Lewis-number'
        gas.TPX = 600.,ct.one_atm,'CH4:1,O2:2,N2:7.52'
        target = gas.enthalpy_mass
        y0 = gas.Y.copy()
        gas.equilibrate('HP')
        y1 = gas.Y.copy()
        weights = {gas.species_index('CO2'):1.,gas.species_index('H2O'):1.}
        span = sum(w*y1[i] for i,w in weights.items())
        table = np.zeros((2,11+gas.n_species))
        table[:,0] = [650.,gas.T+100.]
        table[:,11:] = [y0,y1]
        change = correct_table_enthalpy(gas,table,target,ct.one_atm,weights,span)
        self.assertGreater(change,99.)
        for row,y in zip(table,[y0,y1]):
            np.testing.assert_allclose(row[11:],y,atol=1e-14)
            gas.TPY = row[0],ct.one_atm,row[11:]
            self.assertAlmostEqual(gas.enthalpy_mass,target,places=3)
            self.assertAlmostEqual(row[1],gas.density)
            rate = sum(w*gas.molecular_weights[i]*gas.net_production_rates[i] for i,w in weights.items())
            np.testing.assert_allclose(row[6],rate,rtol=1e-8,atol=1e-9)
            self.assertAlmostEqual(row[5],row[6]/span)

    def test_legacy_config(self):
        cfg=Config.from_dict({'temperature':450.,'fuel_temperature':320.})
        self.assertEqual(cfg.fuel_temperature,320.)
        self.assertEqual(cfg.oxidizer_temperature,450.)
        with self.assertRaises(ValueError):
            Config(fuel_temperature=float('nan')).validate()

    def test_normalized_heat_loss(self):
        gas=ct.Solution('gri30.yaml')
        gas.transport_model='unity-Lewis-number'
        gas.TPX=300.,ct.one_atm,'CH4:1,O2:2,N2:7.52'
        h_ad=gas.enthalpy_mass
        unburnt=gas.Y.copy()
        gas.equilibrate('HP')
        burnt=gas.Y.copy()
        table=np.zeros((2,11+gas.n_species))
        table[:,0]=[300.,gas.T]
        table[:,11:]=[unburnt,burnt]
        weights={gas.species_index('CO2'):1.,gas.species_index('H2O'):1.}
        span=sum(w*burnt[i] for i,w in weights.items())
        correct_table_enthalpy(gas,table,h_ad,ct.one_atm,weights,span)
        eta=defect_grid(5)
        v=heat_loss_slices(gas,table,h_ad,ct.one_atm,weights,span,eta,300.)
        np.testing.assert_allclose(v[:,0,0],300.,atol=1e-7)
        np.testing.assert_allclose(v[:,2,0],table[:,0],atol=1e-7)
        # c=0, equal inlet temperatures: zero enthalpy span must stay finite.
        np.testing.assert_allclose(v[0,:3,0],300.,atol=1e-7)
        expected=v[:,:,-3]+eta[None,:]*np.where(eta[None,:]<=0,v[:,:,-3]-v[:,:,-2],v[:,:,-1]-v[:,:,-3])
        np.testing.assert_allclose(v[:,-1,0],table[:,0].max()+500.,atol=1e-6)
        np.testing.assert_allclose(v[:,:,7],expected,atol=1e-5,rtol=0)
        self.assertTrue(np.all(np.diff(v[:,:,0],axis=1)>=-1e-7))
        for j in range(len(eta)):
            np.testing.assert_allclose(v[:,j,11:-3],table[:,11:],atol=1e-14)
            np.testing.assert_array_equal(v[:,j,5:7],0.)
        self.assertGreater(np.ptp(v[1,:,1]),.01)  # Density still responds to heat transfer.
        interior=np.vstack([table[0],table[1],table[1]])
        interior[1,5:7]=[10.,2.]
        out=heat_loss_slices(gas,interior,h_ad,ct.one_atm,weights,span,eta,300.)
        np.testing.assert_array_equal(out[[0,-1],:,5:7],0.)
        for j in range(len(eta)):
            np.testing.assert_array_equal(out[1,j,5:7],[10.,2.])

    def test_defect_grid(self):
        for n in range(3,14):
            axis=defect_grid(n)
            self.assertEqual(len(axis),n)
            self.assertTrue(all(x in axis for x in (-1,0,1)))
            self.assertTrue(np.all(np.diff(axis)>0))
        for rise in (0,-1,float("nan"),float("inf")):
            with self.assertRaises(ValueError):
                Config(temperature_rise=rise).validate()

    def test_defect_config_validation(self):
        for n in (0,1,2,2.5,True):
            with self.assertRaises(ValueError):
                Config(defect_number=n).validate()
        with self.assertRaises(ValueError):
            Config(minimum_temperature=400.).validate()
        with self.assertRaises(ValueError):
            Config.from_dict({'enthalpy_defects':[0,10000]})
        self.assertEqual(Config(fuel_temperature=350.,oxidizer_temperature=600.).resolved_minimum_temperature,350.)


if __name__=='__main__':
    unittest.main()
