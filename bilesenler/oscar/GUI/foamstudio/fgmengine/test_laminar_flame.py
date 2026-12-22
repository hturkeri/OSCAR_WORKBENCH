import tempfile
import unittest
from pathlib import Path
import cantera as ct
import numpy as np
from fgm import Config, generate
from laminar_flame import FlameSolveError, StrainedPremixedFlame


def fresh(phi=1., temperature=300., pressure=101325.):
    gas = ct.Solution('h2o2.yaml')
    gas.transport_model = 'unity-Lewis-number'
    gas.TP = temperature, pressure
    gas.set_equivalence_ratio(phi, 'H2:1', 'O2:1,N2:3.76')
    return gas


class StrainedPremixedFlameTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.gas = fresh()
        cls.flame = StrainedPremixedFlame(cls.gas, 200.).solve()

    def test_total_enthalpy_is_constant_across_the_flame(self):
        flame = self.flame
        # Recomputed here from T and Y, independent of the solver's own bookkeeping.
        gas = fresh()
        h = np.empty(len(flame.grid))
        for i in range(len(h)):
            gas.TPY = flame.T[i], gas.P, flame.Y[i]
            h[i] = gas.enthalpy_mass
        self.assertGreater(flame.T.max()-flame.T.min(), 1500.)
        self.assertLess(np.max(np.abs(h-flame.inlet_enthalpy)), 1e-6*abs(h).max()+1e-3)
        self.assertLess(flame.stats['max_relative_enthalpy_error'], 1e-10)

    def test_boundaries_and_species_sum(self):
        flame = self.flame
        np.testing.assert_allclose(flame.Y.sum(axis=1), 1., atol=1e-9)
        np.testing.assert_allclose(flame.Y[0], fresh().Y, atol=1e-7)
        np.testing.assert_allclose(flame.Y[-1], flame.equilibrium_Y, atol=1e-5)
        self.assertAlmostEqual(flame.T[-1], flame.equilibrium_T, delta=0.5)
        self.assertGreater(flame.mass_flux[0], 0.)
        self.assertLess(flame.mass_flux[-1], 0.)   # domain reaches past the stagnation plane

    def test_weak_strain_recovers_cantera_free_flame_speed(self):
        gas = fresh()
        free = ct.FreeFlame(gas, width=0.03)
        free.transport_model = 'unity-Lewis-number'
        free.set_refine_criteria(ratio=3, slope=0.06, curve=0.12)
        free.solve(loglevel=0, auto=True)
        weak = StrainedPremixedFlame(fresh(), 20.).solve()
        self.assertAlmostEqual(weak.stats['consumption_speed_m_s']/free.velocity[0], 1., delta=0.03)

    def test_result_does_not_depend_on_the_starting_guess(self):
        other = StrainedPremixedFlame(fresh(), 200., flame_speed_guess=3.).solve()
        self.assertAlmostEqual(other.stats['consumption_speed_m_s']/self.flame.stats['consumption_speed_m_s'],
                               1., delta=5e-3)

    def test_worker_processes_give_the_identical_solution(self):
        parallel = StrainedPremixedFlame(fresh(), 200., workers=2).solve()
        np.testing.assert_array_equal(parallel.grid, self.flame.grid)
        np.testing.assert_array_equal(parallel.T, self.flame.T)
        np.testing.assert_array_equal(parallel.Y, self.flame.Y)
        np.testing.assert_array_equal(parallel.mass_flux, self.flame.mass_flux)
        self.assertEqual(parallel.stats['workers'], 2)

    def test_rejects_bad_input(self):
        with self.assertRaises(ValueError):
            StrainedPremixedFlame(fresh(), 0.)
        with self.assertRaises(ValueError):
            StrainedPremixedFlame(fresh(), 200., workers=0)
        gas = fresh()
        gas.equilibrate('HP')
        with self.assertRaises(FlameSolveError):
            StrainedPremixedFlame(gas, 200.)


class StrainedManifoldTests(unittest.TestCase):
    def test_manifold_uses_the_solver_and_never_interpolates(self):
        cfg = Config(mechanism='h2o2.yaml', fuel='H2:1', progress='H2O:1', flame_type='strained-premixed',
                     z_count=5, c_count=21, defect_number=3, max_cpu=2)
        with tempfile.TemporaryDirectory() as directory:
            out = generate(cfg, Path(directory)/'m', log=lambda _: None)
            with np.load(out/'manifold.npz') as data:
                values, columns = data['values'], list(data['columns'])
            import json
            meta = json.loads((out/'metadata.json').read_text(encoding='utf-8'))
            statuses = [row['status'] for row in meta['flame_attempts']]
            self.assertEqual(statuses, ['pure_stream', 'solved', 'solved', 'solved', 'pure_stream'])
            for flame in meta['flames']:
                self.assertLess(flame['relative_h_drift'], 1e-10)
                self.assertLess(flame['max_temperature_correction_K'], 1.)
            h, h_ad = values[..., columns.index('h_J_kg')], values[..., columns.index('h_ad_J_kg')]
            np.testing.assert_allclose(h[:, :, 1], h_ad[:, :, 1], rtol=1e-8, atol=1e-3)
            self.assertTrue((out/'flame_z002_adiabatic.npz').exists())

    def test_config_accepts_the_flame_type(self):
        Config(flame_type='strained-premixed').validate()
        with self.assertRaises(ValueError):
            Config(flame_type='strained').validate()


if __name__ == '__main__':
    unittest.main()
