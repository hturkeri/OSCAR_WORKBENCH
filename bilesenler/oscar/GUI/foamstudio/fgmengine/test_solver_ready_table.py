"""PDF output fgmTable carries what every project FGM solver reads at start-up."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent/'openfoam'/'tools'))
from pdf_table import SOLVER_FIELDS, THERMO_AUXILIARY, export_foam, load_mechanism, thermo_auxiliary
from check_solver_table import SolverStartError, check_folder, parse_dictionary


def synthetic_table(gas):
    axes = dict(Zmean=np.array([0., .5, 1.]), Zseg=np.array([0., 1.]), c=np.array([0., 1.]),
                eta=np.array([-1., 0., 1.]))
    shape = tuple(len(a) for a in axes.values())
    c = axes['c'][None, None, :, None]*np.ones(shape)
    eta = axes['eta'][None, None, None, :]*np.ones(shape)
    columns = dict(C=c, C_u=np.zeros(shape), C_b=np.ones(shape), h_J_kg=1e3*eta,
                   h_ad_J_kg=np.zeros(shape), h_min_J_kg=-1e3*np.ones(shape),
                   h_max_J_kg=1e3*np.ones(shape), T_K=300+1500*c, rho_kg_m3=1.+0*c,
                   cp_J_kg_K=1500.+0*c, mu_Pa_s=2e-5+0*c, lambda_W_m_K=.05+0*c,
                   omega_C_kg_m3_s=0*c)
    y = {s: np.zeros(shape) for s in gas.species_names}
    y['O2'] += 1-c
    y['H2O'] += c
    columns.update({'Y_'+s: v for s, v in y.items()})
    return axes, list(columns), np.stack(list(columns.values()), axis=-1)


class SolverReadyTableTests(unittest.TestCase):
    def setUp(self):
        self.gas = load_mechanism({'mechanism': 'h2o2.yaml'})

    def test_auxiliary_columns_idempotent(self):
        axes, names, values = synthetic_table(self.gas)
        n1, v1 = thermo_auxiliary(self.gas, names, values, 101325.)
        n2, v2 = thermo_auxiliary(self.gas, n1, v1, 101325.)
        self.assertEqual(n1, n2)
        np.testing.assert_array_equal(v1, v2)
        self.assertEqual(n1[-3:], list(THERMO_AUXILIARY))
        self.assertTrue(set(SOLVER_FIELDS) <= set(n1))

    def test_reference_pressure_and_reader_checks(self):
        axes, names, values = synthetic_table(self.gas)
        names, values = thermo_auxiliary(self.gas, names, values, 5e5)
        with tempfile.TemporaryDirectory() as tmp:
            export_foam(Path(tmp)/'fgmTable', axes, names, values, 5e5)
            d = parse_dictionary((Path(tmp)/'fgmTable').read_text())
            self.assertEqual(d['referencePressure'], 5e5)
            report = check_folder(tmp)
            for solver in ('reactingFGMFoam', 'chtMultiRegionReactingFGMFoam'):
                self.assertEqual(report['solvers'][solver], 'ok')
            self.assertIn('fgmCarrierThermo missing', report['solvers']['sprayFGMFoam'])
            self.assertIn('pressures differ', check_folder(tmp, 1e5)['solvers']['reactingFGMFoam'])
            export_foam(Path(tmp)/'fgmTable', axes, names, values)
            self.assertIn('pressures differ', check_folder(tmp, 5e5)['solvers']['reactingFGMFoam'])

    def test_reader_rejects_duplicate_field(self):
        axes, names, values = synthetic_table(self.gas)
        with tempfile.TemporaryDirectory() as tmp:
            export_foam(Path(tmp)/'fgmTable', axes, names+['C'], np.concatenate([values, values[..., :1]], -1), 1e5)
            with self.assertRaises(SolverStartError):
                check_folder(tmp)


if __name__ == '__main__':
    unittest.main()
