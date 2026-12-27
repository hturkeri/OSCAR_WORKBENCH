import tempfile
import unittest
from pathlib import Path
import cantera as ct
import numpy as np
import fgm
from fgm import Config, generate, strained_solutions_differ, strained_start_plan
from parallel_utils import JobQueue, completed_map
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

    def test_central_convection_is_second_order_and_upwind_still_selectable(self):
        def solve(slope, convection):
            flame = StrainedPremixedFlame(fresh(), 200., slope=slope, curve=2.*slope, convection=convection,
                                          max_points=4000).solve()
            return flame.stats
        fine = solve(0.015, 'central')
        speed = lambda stats: stats['reference_flame_speed_m_s']/fine['reference_flame_speed_m_s']-1.
        integral = lambda stats: abs(stats['consumption_speed_m_s']/fine['consumption_speed_m_s']-1.)
        coarse, medium = solve(0.12, 'central'), solve(0.03, 'central')
        upwind = solve(0.06, 'upwind')
        self.assertEqual((self.flame.stats['convection'], upwind['convection']), ('central', 'upwind'))
        # default grid: first-order upwind is percent-level off, the default scheme is not
        self.assertLess(abs(speed(self.flame.stats)), 5e-3)
        self.assertGreater(speed(upwind), 1e-2)
        self.assertLess(abs(speed(medium)), 5e-3)
        # error of the integrated source against the number of points
        order = np.log(integral(coarse)/integral(medium))/np.log(medium['points']/coarse['points'])
        self.assertGreater(order, 1.5)
        with self.assertRaises(ValueError):
            StrainedPremixedFlame(fresh(), 200., convection='quick')

    def test_inlets_sit_at_the_same_place_whatever_the_start(self):
        other = StrainedPremixedFlame(fresh(), 200., flame_speed_guess=3.).solve()
        for flame in (self.flame, other):
            np.testing.assert_allclose(flame.stats['inlet_peclet'], 30., rtol=1e-3)
            self.assertAlmostEqual(flame.stats['approach_length_m'], -flame.grid[0])
        np.testing.assert_allclose(other.grid[[0, -1]], self.flame.grid[[0, -1]], rtol=5e-3)
        far = StrainedPremixedFlame(fresh(), 200., inlet_peclet=40.).solve()
        np.testing.assert_allclose(far.stats['inlet_peclet'], 40., rtol=1e-3)
        self.assertLess(far.grid[0], self.flame.grid[0])
        # hydrogen at 300 K does not react before the flame: only conduction reaches that far
        self.assertLess(abs(self.flame.stats['fresh_gas_self_heating_K']), 0.2)

    def test_start_from_a_neighbouring_flame_gives_the_cold_start_solution(self):
        cold = StrainedPremixedFlame(fresh(0.9), 200.).solve()
        warm = StrainedPremixedFlame(fresh(0.9), 200., initial=self.flame).solve()
        self.assertEqual((cold.stats['start'], warm.stats['start']), ('built-in', 'profile'))
        for key in ('reference_flame_speed_m_s', 'consumption_speed_m_s'):
            self.assertAlmostEqual(warm.stats[key]/cold.stats[key], 1., delta=5e-3)
        np.testing.assert_allclose(warm.grid[[0, -1]], cold.grid[[0, -1]], rtol=5e-3)
        np.testing.assert_allclose(np.interp(cold.grid, warm.grid, warm.T), cold.T, atol=5.)
        # the neighbour is only a first iterate: the result is this mixture's own flame
        self.assertLess(warm.stats['max_relative_enthalpy_error'], 1e-10)
        self.assertEqual(warm.inlet_enthalpy, cold.inlet_enthalpy)
        np.testing.assert_allclose(warm.Y[0], fresh(0.9).Y, atol=1e-7)
        self.assertAlmostEqual(warm.T[-1], cold.equilibrium_T, delta=0.5)
        # the same mapping works from plain arrays
        arrays = dict(grid=self.flame.grid, mass_flux=self.flame.mass_flux, U=self.flame.U, T=self.flame.T,
                      Y=self.flame.Y)
        again = StrainedPremixedFlame(fresh(0.9), 200., initial=arrays).solve()
        np.testing.assert_array_equal(again.T, warm.T)
        with self.assertRaises(ValueError):
            StrainedPremixedFlame(fresh(0.9), 200., initial=dict(arrays, Y=self.flame.Y[:, :3])).solve()
        with self.assertRaises(FlameSolveError):
            StrainedPremixedFlame(fresh(0.9), 200., flame_speed_guess=30., max_time_steps=1).solve()

    def test_rejects_bad_input(self):
        with self.assertRaises(ValueError):
            StrainedPremixedFlame(fresh(), 0.)
        with self.assertRaises(ValueError):
            StrainedPremixedFlame(fresh(), 200., workers=0)
        gas = fresh()
        gas.equilibrate('HP')
        with self.assertRaises(FlameSolveError):
            StrainedPremixedFlame(gas, 200.)


    def test_heat_loss_removes_that_share_of_the_enthalpy_and_weakens_the_flame(self):
        cold, loss = 280., 0.2
        flame = StrainedPremixedFlame(fresh(), 200., initial=self.flame, heat_loss=loss, cold_temperature=cold).solve()
        gas, h_u = fresh(), fresh().enthalpy_mass
        for i in range(0, len(flame.grid), 5):
            gas.TPY = flame.T[i], gas.P, flame.Y[i]
            h = gas.enthalpy_mass
            gas.TP = cold, gas.P
            self.assertAlmostEqual((h_u-h)/(h_u-gas.enthalpy_mass), loss, delta=1e-5)
        self.assertLess(flame.T[-1], self.flame.T[-1]-200.)
        self.assertLess(flame.stats['consumption_speed_m_s'], 0.9*self.flame.stats['consumption_speed_m_s'])
        nothing = StrainedPremixedFlame(fresh(), 200., heat_loss=0., cold_temperature=cold).solve()
        np.testing.assert_array_equal(nothing.T, self.flame.T)
        np.testing.assert_array_equal(nothing.Y, self.flame.Y)
        for bad in (dict(heat_loss=-.1), dict(heat_loss=1.1), dict(heat_loss=.1), dict(heat_loss=.1, cold_temperature=400.)):
            with self.assertRaises(ValueError):
                StrainedPremixedFlame(fresh(), 200., **bad)


class StrainedManifoldTests(unittest.TestCase):
    def test_source_of_flames_with_heat_loss(self):
        import json
        settings = dict(mechanism='h2o2.yaml', fuel='H2:1', progress='H2O:1', flame_type='strained-premixed',
                        z_count=5, c_count=21, max_cpu=2)
        data = {}
        with tempfile.TemporaryDirectory() as directory:
            for name, extra in (('off', dict(defect_number=11)), ('on', dict(defect_number=8, heat_loss_source=True))):
                out = generate(Config(**settings, **extra), Path(directory)/name, log=lambda _: None)
                with np.load(out/'manifold.npz') as saved:
                    data[name] = {k: saved[k] for k in ('eta', 'values', 'columns')}
                data[name]['meta'] = json.loads((out/'metadata.json').read_text(encoding='utf-8'))
        off, on = data['off'], data['on']
        self.assertEqual(off['meta']['source_enthalpy_policy'], 'adiabatic-volumetric-frozen')
        self.assertEqual(on['meta']['source_enthalpy_policy'], 'heat-loss-flames')
        i = list(on['columns']).index('omega_C_kg_m3_s')
        zero_on, zero_off = (int(np.flatnonzero(d['eta'] == 0.)[0]) for d in (on, off))
        adiabatic = on['values'][:, :, zero_on]
        np.testing.assert_array_equal(adiabatic, off['values'][:, :, zero_off])        # eta = 0 is untouched
        source = on['values'][:, :, :, i]
        peak = source[2].max(axis=0)                                                 # stoichiometric flame
        self.assertTrue(np.all(np.diff(peak[:zero_on+1]) >= 0))
        self.assertLess(peak[zero_on-1], 0.95*peak[zero_on])
        self.assertTrue(np.all(source <= np.maximum(source[:, :, [zero_on]], 0.)))
        np.testing.assert_array_equal(source[:, :, zero_on+1:], np.repeat(source[:, :, [zero_on]], 2, axis=2))
        flame = on['meta']['flames'][2]
        self.assertGreater(flame['heat_loss']['flames'], 0)
        self.assertNotIn('heat_loss', off['meta']['flames'][2])

    def test_heat_loss_source_needs_premixed_flames_and_a_fine_axis(self):
        base = dict(heat_loss_source=True, defect_number=16)
        Config(flame_type='strained-premixed', **base).validate()
        for bad in (dict(flame_type='diffusion', **base), dict(flame_type='strained-premixed', heat_loss_source=True, defect_number=7)):
            with self.assertRaises(ValueError):
                Config(**bad).validate()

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

    def test_start_plan_depends_on_the_mesh_only(self):
        z_st = 0.0625
        z = fgm.clustered_z_grid(50, z_st)
        plan = strained_start_plan(z, z_st)
        centre = int(np.argmin(abs(z-z_st)))
        self.assertEqual(sorted(plan), list(range(1, 49)))
        self.assertIsNone(plan[centre])
        cold = [i for i, parent in plan.items() if parent is None]
        for i, parent in plan.items():
            if parent is None:
                continue
            # the starting neighbour is the next flame towards stoichiometry, a small step away
            self.assertEqual(parent, i+(1 if i < centre else -1))
            self.assertLessEqual(abs(z[i]-z[parent]), fgm.STRAINED_WARM_DZ*z_st)
        # chains are bounded, and large Z steps start cold
        lean = [i for i in cold if i < centre]
        self.assertEqual(lean[:2], [centre-fgm.STRAINED_CHAIN_LENGTH, centre-2*fgm.STRAINED_CHAIN_LENGTH])
        self.assertTrue(all(plan[i] is None for i in range(centre+1, 49)
                            if z[i]-z[i-1] > fgm.STRAINED_WARM_DZ*z_st))
        self.assertGreater(sum(parent is not None for parent in plan.values()), 20)
        self.assertEqual(strained_start_plan(fgm.clustered_z_grid(5, z_st), z_st), {2: None, 1: None, 3: None})
        self.assertFalse(strained_solutions_differ(0.400, 0.405, 0.03))
        self.assertTrue(strained_solutions_differ(0.40, 0.45, 0.03))
        self.assertFalse(strained_solutions_differ(1e-4, 3e-4, 0.03))   # not a flame: speeds near zero

    def test_job_queue_takes_jobs_that_depend_on_results(self):
        queue = JobQueue([1, 2])
        seen = []
        for value in completed_map(abs, queue, 2):
            seen.append(value)
            if value < 4:
                queue.add(value+2)
                queue.add(-(value+2))
        self.assertEqual(sorted(seen), [1, 2, 3, 3, 4, 4, 5, 5, 5, 5])

    def test_manifold_chain_and_second_start(self):
        """Every flame from its neighbour, every flame solved twice: same table as cold starts."""
        cfg = Config(mechanism='h2o2.yaml', fuel='H2:1', progress='H2O:1', flame_type='strained-premixed',
                     z_count=5, c_count=11, defect_number=3, max_cpu=2, z_cluster_power=1.)
        import json
        from unittest import mock
        with tempfile.TemporaryDirectory() as directory:
            cold = generate(cfg, Path(directory)/'cold', log=lambda _: None)
            lines = []
            with mock.patch.multiple(fgm, STRAINED_WARM_DZ=100., STRAINED_SELF_HEATING_K=-1.):
                chained = generate(cfg, Path(directory)/'chained', log=lines.append)
            metas = [json.loads((out/'metadata.json').read_text(encoding='utf-8')) for out in (cold, chained)]
            self.assertEqual([row['start'] for row in metas[0]['flame_attempts']], ['']+['cold']*3+[''])
            self.assertEqual(sum(row['start'].startswith('Z=') for row in metas[1]['flame_attempts']), 2)
            for flame in metas[1]['flames']:
                self.assertIn(flame['branch_check']['status'], ('same', 'different'))
                self.assertNotEqual([flame['branch_check'][key] for key in ('start', 'speed_guess_m_s')],
                                    [flame[key] for key in ('start', 'speed_guess_m_s')])
                self.assertLess(flame['relative_h_drift'], 1e-10)
                np.testing.assert_allclose(flame['inlet_peclet'], 30., rtol=1e-3)
            self.assertFalse(any(flame['multi_solution'] for flame in metas[1]['flames']))
            self.assertTrue(any('Two starts' in line for line in lines))
            self.assertEqual(sorted(path.name for path in chained.glob('flame_z*')),
                             [f'flame_z{i:03d}_adiabatic.npz' for i in range(1, 4)])
            for a, b in zip(metas[0]['flames'], metas[1]['flames']):
                self.assertFalse(strained_solutions_differ(a['reference_flame_speed_m_s'],
                    b['reference_flame_speed_m_s'], a['strain_diffusion_speed_m_s']))
                if a['consumption_speed_m_s'] > 0.01:    # the very rich mixtures do not burn
                    self.assertAlmostEqual(b['consumption_speed_m_s']/a['consumption_speed_m_s'], 1., delta=1e-2)
            with np.load(cold/'manifold.npz') as first, np.load(chained/'manifold.npz') as second:
                columns = list(first['columns'])
                T = columns.index('T_K')
                np.testing.assert_allclose(second['values'][..., T], first['values'][..., T], atol=3.)

    def test_config_accepts_the_flame_type(self):
        Config(flame_type='strained-premixed').validate()
        with self.assertRaises(ValueError):
            Config(flame_type='strained').validate()


if __name__ == '__main__':
    unittest.main()
