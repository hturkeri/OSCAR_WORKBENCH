import unittest
import numpy as np
import tempfile
from pathlib import Path
import cantera as ct
from fgm import (Config, counterflow_mass_fluxes, stream_enthalpies, set_inlet,
                 solve_reference_flame)


class CounterflowTests(unittest.TestCase):
    def test_user_flux_prescription(self):
        # u_u=K L/2, u_b=K L sqrt(rho_u/rho_b)/4.
        # The user's factor 0.5 implies reactant momentum flux is 4x product.
        ru, rb = 1.2, .15
        mu, mb = counterflow_mass_fluxes(500., .04, ru, rb)
        self.assertAlmostEqual(mu / ru, 10.)
        self.assertAlmostEqual(mb / rb, 5.*np.sqrt(8.))
        self.assertAlmostEqual((mu**2/ru)/(mb**2/rb), 4.)

    def test_mode_and_k_validation(self):
        Config(flame_type='counterflow-premixed').validate()
        self.assertEqual(Config().counterflow_k, 500.)
        self.assertEqual(Config().flame_type, 'free')
        for fields in ({'flame_type':'diffusion'}, {'counterflow_k':0},
                       {'counterflow_k':float('nan')}):
            with self.assertRaises(ValueError):
                Config(**fields).validate()

    def test_pure_fuel_solve_boundary_and_degenerate_table(self):
        cfg=Config(flame_type='counterflow-premixed',c_count=3,defect_number=3,
                   slope=.15,curve=.25)
        gas=ct.Solution(cfg.mechanism)
        gas.transport_model='unity-Lewis-number'
        hf,ho=stream_enthalpies(gas,cfg)
        h=set_inlet(gas,cfg,1.,0.,hf,ho)
        yu=gas.Y.copy()
        weights={gas.species_index(s):1. for s in ('CO2','H2O','CO')}
        with tempfile.TemporaryDirectory() as directory:
            table,summary=solve_reference_flame(cfg,gas,weights,1.,h,np.linspace(0,1,3),
                np.array([-1.,0.,1.]),Path(directory),0,lambda _:None)
            self.assertIsNone(summary['phi'])
            self.assertTrue(summary['progress_degenerate'])
            self.assertLess(summary['product_boundary_species_error'],1e-12)
            self.assertLess(abs(summary['product_boundary_temperature_error_K']),1e-8)
            np.testing.assert_allclose(table[:,1,11:-3],np.tile(yu,(3,1)),atol=1e-12)
            np.testing.assert_allclose(table[...,5:7],0.,atol=1e-15)
            np.testing.assert_allclose(table[:,1,7],h,atol=1e-4)
            self.assertNotIn('flame_speed_m_s',summary)
            set_inlet(gas,cfg,1.,0.,hf,ho)
            restarted,again=solve_reference_flame(cfg,gas,weights,1.,h,np.linspace(0,1,3),
                np.array([-1.,0.,1.]),Path(directory),1,lambda _:None,
                restart=Path(directory)/'flame_z000_adiabatic.yaml')
            np.testing.assert_allclose(restarted,table,rtol=1e-7,atol=1e-4)
            self.assertLess(again['reactant_boundary_species_error'],1e-12)


if __name__ == '__main__':
    unittest.main()
