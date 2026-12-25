import json
import tempfile
import unittest
from pathlib import Path
import cantera as ct
import numpy as np
import fgm
import pdf_table
from fgm import Config, diffusion_node, generate
from diffusion_flamelet import DiffusionFlamelet, dissipation_shape, flamelet_grid

FUEL, OXIDIZER, PRESSURE = 'H2:1,N2:6', 'O2:1,N2:3.76', 101325.


def streams():
    gas = ct.Solution('h2o2.yaml')
    gas.TPX = 300., PRESSURE, FUEL
    fuel = gas.Y.copy(), gas.enthalpy_mass
    gas.TPX = 300., PRESSURE, OXIDIZER
    oxidizer = gas.Y.copy(), gas.enthalpy_mass
    gas.set_equivalence_ratio(1., FUEL, OXIDIZER)
    return gas, fuel, oxidizer, float(gas.mixture_fraction(FUEL, OXIDIZER))


def solver(**options):
    gas, (fuel_y, fuel_h), (oxidizer_y, oxidizer_h), z_st = streams()
    progress = np.array([1. if name == 'H2O' else 0. for name in gas.species_names])
    return DiffusionFlamelet(gas, flamelet_grid(z_st), fuel_y, fuel_h, oxidizer_y, oxidizer_h, PRESSURE, z_st,
                             progress=progress, **options)


class GridTests(unittest.TestCase):
    def test_grid_holds_the_streams_and_stoichiometry_and_grows_smoothly(self):
        for z_st in (0.03, 0.055, 0.35, 0.71, 0.95):
            grid = flamelet_grid(z_st)
            self.assertEqual((grid[0], grid[-1]), (0., 1.))
            self.assertTrue(np.all(np.diff(grid) > 0.))
            self.assertLess(np.min(np.abs(grid-z_st)), 1e-12)
            cells = np.diff(grid)
            self.assertLess(np.max(cells[1:]/cells[:-1]), 1.6)
            self.assertLess(np.max(cells[:-1]/cells[1:]), 1.6)
            self.assertLess(cells.max(), 0.02)
            self.assertLess(len(grid), 250)

    def test_dissipation_shape(self):
        shape = dissipation_shape(np.array([0., 0.25, 0.5, 0.75, 1.]))
        self.assertEqual((shape[0], shape[-1]), (0., 0.))
        self.assertAlmostEqual(shape[2], 1.)           # erfcinv(1) = 0
        self.assertAlmostEqual(shape[1], shape[3])


class FamilyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.solver = solver()
        cls.family = cls.solver.solve_family(chi_min=0.01)

    def test_order_from_burnt_to_mixture(self):
        kinds = [state.kind for state in self.family.states]
        steady = kinds.count('steady')
        self.assertGreater(steady, 5)
        self.assertEqual(kinds[:steady], ['steady']*steady)
        self.assertEqual(set(kinds[steady:-1]), {'extinguishing'})
        self.assertEqual(kinds[-1], 'mixing')
        chi = [state.chi_st for state in self.family.states[:steady]]
        self.assertAlmostEqual(chi[0], 0.01)
        self.assertTrue(np.all(np.diff(chi) > 0.))
        peak = [state.T.max() for state in self.family.states[:steady]]
        self.assertTrue(np.all(np.diff(peak) < 0.))     # more mixing, colder flame
        stats = self.family.stats
        self.assertTrue(stats['extinction'])
        self.assertLess(stats['chi_extinction_s_inv']/stats['chi_last_steady_s_inv'], 1.0101)
        self.assertLess(stats['last_rise_K'], 1.)       # the flame is out at the end

    def test_no_state_differs_much_from_its_neighbour(self):
        states = self.family.states[:-1]
        steps = [np.max(np.abs(a.T-b.T)) for a, b in zip(states[:-1], states[1:])]
        self.assertLess(max(steps), 40.+1e-9)

    def test_total_enthalpy_is_the_mixing_line_in_every_state(self):
        gas = ct.Solution('h2o2.yaml')
        family = self.family
        worst = 0.
        for state in family.states[::7]:
            for i in range(len(family.z)):
                gas.TPY = state.T[i], PRESSURE, state.Y[i]
                worst = max(worst, abs(gas.enthalpy_mass-family.enthalpy[i]))
        self.assertLess(worst, 1e-2)                    # J/kg; enthalpies are of order 1e5 to 1e6
        _, (_, fuel_h), (_, oxidizer_h), _ = streams()
        np.testing.assert_allclose(family.enthalpy, (1.-family.z)*oxidizer_h+family.z*fuel_h, rtol=0., atol=1e-9)

    def test_boundaries_and_species_sum(self):
        _, (fuel_y, _), (oxidizer_y, _), _ = streams()
        for state in self.family.states:
            np.testing.assert_allclose(state.Y.sum(axis=1), 1., atol=1e-8)
            np.testing.assert_allclose(state.Y[0], oxidizer_y, atol=1e-12)
            np.testing.assert_allclose(state.Y[-1], fuel_y, atol=1e-12)
            self.assertGreaterEqual(state.Y.min(), 0.)

    def test_newton_step_stops_at_zero_and_ignores_species_resting_there(self):
        # A radical resting at zero that the linearisation pushes further down must not
        # keep the iteration from converging (partially premixed fuel streams did that).
        Y = np.array([[0., 0.2], [1e-9, 0.3]])
        step = np.array([[-1e-7, 0.1], [-5e-9, -0.1]])
        projected = self.solver._projected(Y, step)
        np.testing.assert_allclose(projected, [[0., 0.1], [-1e-9, -0.1]], atol=1e-15)
        self.assertGreaterEqual((Y+projected).min(), 0.)

    def test_steady_flamelet_satisfies_the_flamelet_equations(self):
        # Residual rebuilt here from T and Y, independent of the solver's own arrays.
        gas, _, _, z_st = streams()
        z = self.family.z
        state = self.family.states[4]
        chi = state.chi_st*dissipation_shape(z)/dissipation_shape(np.array([z_st]))[0]
        source = np.empty_like(state.Y)
        for i in range(len(z)):
            gas.TPY = state.T[i], PRESSURE, state.Y[i]
            source[i] = gas.net_production_rates*gas.molecular_weights/gas.density
        left, right = np.diff(z)[:-1, None], np.diff(z)[1:, None]
        second = 2.*((state.Y[2:]-state.Y[1:-1])/right-(state.Y[1:-1]-state.Y[:-2])/left)/(left+right)
        residual = 0.5*chi[1:-1, None]*second+source[1:-1]
        self.assertLess(np.max(np.abs(residual)), 1e-4*np.max(np.abs(source)))

    def test_matches_cantera_counterflow_diffusion_flame_at_equal_dissipation(self):
        gas, _, _, z_st = streams()
        gas.transport_model = 'unity-Lewis-number'
        flame = ct.CounterflowDiffusionFlame(gas, width=0.03)
        flame.P = PRESSURE
        flame.fuel_inlet.X, flame.fuel_inlet.T, flame.fuel_inlet.mdot = FUEL, 300., 0.12
        flame.oxidizer_inlet.X, flame.oxidizer_inlet.T, flame.oxidizer_inlet.mdot = OXIDIZER, 300., 0.12
        flame.transport_model = 'unity-Lewis-number'
        flame.set_refine_criteria(ratio=3, slope=0.05, curve=0.08)
        flame.solve(loglevel=0, auto=True)
        z = flame.mixture_fraction('Bilger')
        chi = 2.*flame.thermal_conductivity/(flame.density*flame.cp_mass)*np.gradient(z, flame.grid)**2
        order = np.argsort(z)
        chi_st = float(np.interp(z_st, z[order], chi[order]))
        steady = [state for state in self.family.states if state.kind == 'steady']
        self.assertTrue(steady[0].chi_st < chi_st < steady[-1].chi_st)
        peak = np.interp(np.log(chi_st), np.log([s.chi_st for s in steady]), [s.T.max() for s in steady])
        self.assertAlmostEqual(peak, flame.T.max(), delta=15.)

    def test_workers_do_not_change_the_family(self):
        other = solver(workers=2).solve_family(chi_min=0.01)
        self.assertEqual(len(other.states), len(self.family.states))
        for a, b in zip(other.states[::11], self.family.states[::11]):
            np.testing.assert_array_equal(a.T, b.T)

    def test_no_burning_flamelet_is_reported(self):
        from laminar_flame import FlameSolveError
        with self.assertRaises(FlameSolveError):
            solver().solve_family(chi_min=1e4)          # far above extinction
        with self.assertRaises(ValueError):
            solver().solve_family(chi_min=0.)


class NodeTests(unittest.TestCase):
    def setUp(self):
        self.gas = ct.Solution('h2o2.yaml')
        self.config = Config(mechanism='h2o2.yaml', fuel=FUEL, oxidizer=OXIDIZER, progress='H2O:1',
                             flame_type='diffusion', c_count=11, defect_number=3)
        self.weights = {self.gas.species_index('H2O'): 1.}
        self.hf, self.ho = fgm.stream_enthalpies(self.gas, self.config)
        self.z = 0.6
        self.h = fgm.set_inlet(self.gas, self.config, self.z, 0., self.hf, self.ho)
        self.mix_t, self.mix_y = self.gas.T, self.gas.Y.copy()
        self.gas.equilibrate('HP')
        self.burnt_t, self.burnt_y = self.gas.T, self.gas.Y.copy()

    def node(self, shares):
        Y = np.array([s*self.burnt_y+(1-s)*self.mix_y for s in shares])
        T = np.array([s*self.burnt_t+(1-s)*self.mix_t for s in shares])
        return diffusion_node(self.gas, self.config, self.weights, self.z, self.h, np.linspace(0., 1., 11),
                              fgm.defect_grid(3), Y, T)

    def test_progress_axis_runs_from_mixture_to_first_state(self):
        # the third state has more progress than the second: it is skipped, not sorted in
        values, summary = self.node([1., 0.7, 0.8, 0.4, 0.])
        self.assertEqual(values.shape, (11, 3, 11+self.gas.n_species+3))
        adiabatic = values[:, 1]
        self.assertEqual(summary['states_used'], 4)
        np.testing.assert_allclose(adiabatic[:, 8], np.linspace(adiabatic[0, 9], adiabatic[0, 10], 11), atol=1e-12)
        self.assertAlmostEqual(adiabatic[0, 0], self.mix_t, delta=1e-6)
        self.assertAlmostEqual(adiabatic[-1, 0], self.burnt_t, delta=1e-3)
        np.testing.assert_allclose(adiabatic[:, 7], self.h, atol=1e-3)
        np.testing.assert_array_equal(adiabatic[[0, -1], 5:7], 0.)
        self.assertGreater(adiabatic[5, 6], 0.)
        self.assertAlmostEqual(adiabatic[5, 5], adiabatic[5, 6]/(adiabatic[0, 10]-adiabatic[0, 9]))
        self.assertFalse(summary['progress_degenerate'])

    def test_node_without_progress_is_frozen(self):
        values, summary = self.node([0., 0., 0.])
        self.assertTrue(summary['progress_degenerate'])
        np.testing.assert_array_equal(values[:, :, 5:7], 0.)
        np.testing.assert_allclose(values[:, 1, 0], self.mix_t, atol=1e-6)


class ManifoldTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.root = Path(cls.folder.name)
        cls.config = Config(mechanism='h2o2.yaml', fuel=FUEL, oxidizer=OXIDIZER, progress='H2O:1',
                            flame_type='diffusion', z_count=9, c_count=21, defect_number=3, max_cpu=2)
        cls.messages = []
        generate(cls.config, cls.root/'manifold', log=cls.messages.append)
        cls.meta = json.loads((cls.root/'manifold/metadata.json').read_text(encoding='utf-8'))
        with np.load(cls.root/'manifold/manifold.npz') as data:
            cls.values, cls.columns = data['values'], [str(name) for name in data['columns']]
            cls.z, cls.c, cls.eta = data['Z'], data['c'], data['eta']

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def test_metadata_describes_the_diffusion_family(self):
        meta = self.meta
        self.assertEqual(meta['schema'], 'fgm-manifold-4')
        self.assertEqual(meta['config']['flame_type'], 'diffusion')
        self.assertIn('diffusion_flamelet', meta['flame_solver'])
        self.assertIn('extinguishing', meta['tail_closure'])
        statistics = meta['diffusion_flamelets']['statistics']
        self.assertTrue(statistics['extinction'])
        self.assertEqual(len(meta['diffusion_flamelets']['steady']), statistics['steady_flamelets'])
        self.assertEqual([row['status'] for row in meta['flame_attempts']],
                         ['pure_stream']+['solved']*7+['pure_stream'])
        self.assertEqual(len(meta['flames']), 7)
        self.assertTrue((self.root/'manifold/diffusion_flamelets.npz').is_file())
        self.assertTrue((self.root/'manifold/equilibrium_report.md').is_file())

    def test_table_runs_from_mixture_to_burnt_at_every_node(self):
        col = self.columns.index
        adiabatic = self.values[:, :, 1]
        self.assertTrue(np.isfinite(self.values).all())
        np.testing.assert_allclose(adiabatic[:, 0, col('T_K')], 300., atol=1e-6)
        self.assertGreater(adiabatic[1:-1, -1, col('T_K')].max(), 1000.)
        span = adiabatic[1:-1, 0, col('C_b')]-adiabatic[1:-1, 0, col('C_u')]
        self.assertTrue(np.all(span > 1e-4))
        np.testing.assert_allclose(adiabatic[1:-1, :, col('C')],
                                   adiabatic[1:-1, :1, col('C_u')]+self.c*span[:, None], atol=1e-10)
        np.testing.assert_array_equal(self.values[:, [0, -1], :, col('omega_C_kg_m3_s')], 0.)
        self.assertGreater(adiabatic[:, :, col('omega_C_kg_m3_s')].max(), 1.)
        species = [i for i, name in enumerate(self.columns) if name.startswith('Y_')]
        np.testing.assert_allclose(self.values[..., species].sum(axis=-1), 1., atol=1e-8)
        # adiabatic level: h is the mixing line of the two streams
        h_fuel, h_oxidizer = (self.meta['stream_enthalpies_J_kg'][key] for key in ('fuel', 'oxidizer'))
        np.testing.assert_allclose(adiabatic[:, :, col('h_J_kg')],
                                   (self.z*h_fuel+(1-self.z)*h_oxidizer)[:, None]*np.ones(len(self.c)), atol=1e-2)

    def test_pdf_table_is_integrated_from_the_diffusion_manifold(self):
        pdf_table.generate(self.root/'manifold', self.root/'pdf', mean_count=7,
                           segregations=(0., 0.1, 1.), log=lambda message: None, max_cpu=2)
        meta = json.loads((self.root/'pdf/metadata.json').read_text(encoding='utf-8'))
        self.assertEqual(meta['schema'], 'fgm-pdf-3')
        self.assertEqual(meta['source_metadata']['config']['flame_type'], 'diffusion')
        with np.load(self.root/'pdf/table.npz') as data:
            table, means = data['values'], data['Zmean']
        self.assertEqual(table.shape[1:], (3, 21, 3, len(self.columns)))
        self.assertTrue(np.isfinite(table).all())
        # no variance: the PDF table is the manifold at the mean mixture fraction
        col = self.columns.index('T_K')
        for iz, z in enumerate(self.z):
            np.testing.assert_allclose(table[np.argmin(np.abs(means-z)), 0, :, :, col], self.values[iz, :, :, col],
                                       rtol=1e-12)
        self.assertTrue((self.root/'pdf/fgmTable').is_file())


class ConfigTests(unittest.TestCase):
    def test_default_flame_type_is_unchanged(self):
        self.assertEqual(Config().flame_type, 'counterflow-premixed')
        self.assertEqual(Config().diffusion_chi_min, 0.01)

    def test_lowest_dissipation_rate_must_be_positive(self):
        for value in (0., -1., float('nan'), float('inf')):
            with self.assertRaises(ValueError):
                Config(flame_type='diffusion', diffusion_chi_min=value).validate()
        Config(flame_type='diffusion', diffusion_chi_min=2.).validate()


if __name__ == '__main__':
    unittest.main()
