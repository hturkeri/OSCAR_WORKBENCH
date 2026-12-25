import json
import unittest
from unittest.mock import patch
import numpy as np
import tempfile
from pathlib import Path
import cantera as ct
from fgm import (Config, counterflow_mass_fluxes, generate, stream_enthalpies, set_inlet,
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
        Config().validate()
        self.assertEqual(Config().counterflow_k, 500.)
        self.assertEqual(Config().flame_type, 'counterflow-premixed')
        self.assertEqual(Config.from_dict({'flame_type': 'free'}).flame_type, 'free')
        Config(flame_type='diffusion').validate()
        for fields in ({'flame_type':'partially-premixed'}, {'counterflow_k':0},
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


class ManifoldAcceptanceTests(unittest.TestCase):
    def setUp(self):
        self.out = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.cfg = Config(mechanism='h2o2.yaml', fuel='H2:1', progress='H2O:1',
                          z_count=3, c_count=3, defect_number=3, max_cpu=1,
                          width=.01, slope=.25, curve=.4, minimum_temperature=290.)

    def test_failed_or_degenerate_interior_preserves_previous_manifold(self):
        generate(self.cfg, self.out, log=lambda _: None)
        meta = json.loads((self.out / 'metadata.json').read_text(encoding='utf-8'))
        self.assertEqual(meta['flame_attempts'][1]['status'], 'solved')
        self.assertFalse(meta['flames'][1]['progress_degenerate'])
        previous = {p.name: p.read_bytes() for p in self.out.iterdir()}

        def frozen_solution(config, gas, weights, z, h, c, eta, out, iz, log, restart=None):
            if 0 < z < 1 and fail_interior:
                retries.append(restart is not None)
                raise TimeoutError('Interior solve timed out')
            values = np.zeros((len(c), len(eta), 14 + gas.n_species))
            values[..., 0] = gas.T
            values[..., 7] = h
            values[..., 11:-3] = gas.Y
            return values, dict(Z=float(z), progress_degenerate=True)

        # Keep the injected solver in-process for both the first attempt and the retry.
        with patch('fgm.ordered_map', lambda fn, jobs, workers: map(fn, jobs)), \
                patch('fgm.solve_reference_flame', frozen_solution), patch('fgm.write_report'):
            for fail_interior in (True, False):
                with self.subTest(fail_interior=fail_interior):
                    retries = []
                    with self.assertRaisesRegex(RuntimeError, 'nondegenerate interior'):
                        generate(self.cfg, self.out, log=lambda _: None, overwrite=True)
                    self.assertEqual(retries, [False, True] if fail_interior else [])
                    self.assertEqual({p.name: p.read_bytes() for p in self.out.iterdir()}, previous)

    def test_explicit_free_solves_only_the_interior(self):
        self.cfg.flame_type = 'free'
        generate(self.cfg, self.out, log=lambda _: None)
        meta = json.loads((self.out / 'metadata.json').read_text(encoding='utf-8'))
        self.assertEqual([a['status'] for a in meta['flame_attempts']],
                         ['pure_stream', 'solved', 'pure_stream'])
        self.assertEqual(meta['flames'][0]['flame_type'], 'free')
        self.assertGreater(meta['flames'][0]['flame_speed_m_s'], 0.)


if __name__ == '__main__':
    unittest.main()
