"""Regression tests for the optional mean-and-endpoints Favre PDF."""
from inspect import signature
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

from pdf_table import beta_weights, generate, three_delta_weights


class ThreeDeltaTests(unittest.TestCase):
    z = np.array([0., .02, .055, .2, .7, 1.])

    def test_moments_at_mean_nodes(self):
        # Include the mean as a knot to test the physical second moment.
        for m in [0., 1e-12, .02, .055, .103, .805, 1-1e-12, 1.]:
            nodes = np.unique(np.r_[self.z, m])
            for g in (0., 1e-12, .01, .9, 1.):
                w = three_delta_weights(nodes, m, g)
                self.assertGreaterEqual(w.min(), 0.)
                self.assertAlmostEqual(w.sum(), 1., places=14)
                self.assertAlmostEqual(w @ nodes, m, places=14)
                self.assertAlmostEqual(w @ (nodes-m)**2, g*m*(1-m), places=14)

    def test_off_grid_linear_interpolant(self):
        y = np.array([.01, .05, .23, .3, .1, .02])
        for m in np.linspace(0., 1., 51):
            for g in (0., .03, .8, 1.):
                w = three_delta_weights(self.z, m, g)
                exact = (1-g)*np.interp(m, self.z, y) + g*((1-m)*y[0]+m*y[-1])
                self.assertAlmostEqual(w @ y, exact, places=14)
                self.assertAlmostEqual(w @ self.z, m, places=14)

    def test_pure_stream_and_variance_limits_match_beta(self):
        for m in [0., .02, .3, .71, 1.]:
            for g in [0., 1.] + ([.14, .77] if m in (0., 1.) else []):
                np.testing.assert_array_equal(three_delta_weights(self.z, m, g),
                                              beta_weights(self.z, m, g))

    def test_invalid_inputs(self):
        for x in (-.1, 1.01, np.inf, -np.inf, np.nan):
            for m,g in ((x,.2), (.2,x)):
                with self.assertRaises(ValueError):
                    three_delta_weights(self.z, m, g)
        for z in ([0.], [0.,1.,1.], [.1,.8,1.], [0.,.5], [0.,np.nan,1.]):
            with self.assertRaises(ValueError):
                three_delta_weights(z, .4, .2)

    def test_unknown_model_not_silently_accepted(self):
        self.assertEqual(signature(generate).parameters['pdf_model'].default, 'beta')
        with tempfile.TemporaryDirectory() as folder:
            dest = Path(folder)/'dest'
            for invalid in ('typo', 'Beta', '', None):
                with self.assertRaisesRegex(ValueError, 'pdf_model'):
                    generate(folder, dest, pdf_model=invalid)
            self.assertFalse(dest.exists())

    def test_source_and_density_reduction(self):
        z = np.array([0.,.1,1.])
        rho = np.array([2.,1.5,.7])
        omega = np.array([0.,5.,0.])
        values = np.zeros((3,3,3,3))
        values[...,0] = rho[:,None,None]
        values[:,1,:,1:] = omega[:,None,None]
        with tempfile.TemporaryDirectory() as folder:
            src = Path(folder)/'src'
            src.mkdir()
            (src/'metadata.json').write_text(json.dumps(dict(schema='fgm-manifold-4')))
            np.savez(src/'manifold.npz', Z=z, c=[0.,.5,1.], eta=[-1.,0.,1.],
                     columns=['rho_kg_m3','omega_C_kg_m3_s','omega_c_kg_m3_s'], values=values)
            out = Path(folder)/'dest'
            generate(src, out, mean_count=3, segregations=(0.,.4,1.), log=lambda x:None,
                     max_cpu=1, pdf_model='three-delta')
            info = json.loads((out/'metadata.json').read_bytes())
            self.assertEqual(info['pdf_model'], 'three-delta')
            self.assertNotIn('beta', info['pdf'].lower())
            with np.load(out/'table.npz') as tab:
                r = tab['values'][1,1,1,1]
            weights = np.array([.36,.6,.04])
            expected_rho = 1/(weights @ (1/rho))
            expected_omega = expected_rho*(weights @ (omega/rho))
            np.testing.assert_allclose(r, [expected_rho, expected_omega, expected_omega],
                                       rtol=1e-13, atol=1e-13)


if __name__ == '__main__':
    unittest.main()
