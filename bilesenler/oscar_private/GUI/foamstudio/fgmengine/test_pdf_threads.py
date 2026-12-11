"""Regression coverage for Windows PDF queue-handle failures."""
from functools import partial
import threading
import unittest
import numpy as np
from parallel_utils import ordered_thread_map
from pdf_table import _pdf_job, beta_weights


class PdfThreadTests(unittest.TestCase):
    def test_frozen_volumetric_source_survives_density_weighting(self):
        z=np.array([0.,.2,1.]);g=np.array([0.,.2,1.])
        work=np.random.default_rng(42).uniform(.1,2.,(3,4,3,5))
        original=work.copy()
        raw=_pdf_job(.1,work=work,z=z,g=g,rho_i=0,sources=[1,2])
        frozen=_pdf_job(.1,work=work,z=z,g=g,rho_i=0,sources=[1,2],frozen_source_eta_index=1)
        for field in (1,2):
            for eta in range(3):
                np.testing.assert_array_equal(frozen[:,:,eta,field],raw[:,:,1,field])
        np.testing.assert_array_equal(frozen[:,:,:,[0,3,4]],raw[:,:,:,[0,3,4]])
        np.testing.assert_array_equal(work,original)

    def test_parallel_matches_original_formula(self):
        z = np.array([0., .01, .04, .061, .062, .07, .2, 1.])
        g = np.array([0., .01, .1, .5, .9, 1.])
        work = np.random.default_rng(7).uniform(.1, 2., (len(z), 7, 3, 9))
        original = work.copy()
        work.setflags(write=False)
        job = partial(_pdf_job, work=work, z=z, g=g, rho_i=0, sources=[1, 2])
        means = np.linspace(0, 1, 81)
        for _ in range(3):
            for mean, block in zip(means, ordered_thread_map(job, means, 10)):
                expected = []
                for seg in g:
                    v = np.tensordot(beta_weights(z, mean, seg), work, axes=(0, 0))
                    v[..., 0] = 1 / v[..., 0]
                    v[..., 1:3] *= v[..., :1]
                    expected.append(v)
                np.testing.assert_allclose(block, expected, rtol=2e-14, atol=2e-14)
        np.testing.assert_array_equal(work, original)

    def test_failure_cleanup_and_reuse(self):
        def fail(value):
            if value == 2:
                raise ValueError('PDF failure')
            return value
        with self.assertRaisesRegex(ValueError, 'PDF failure'):
            list(ordered_thread_map(fail, range(81), 10))
        self.assertFalse(any(t.name.startswith('fgm-pdf') for t in threading.enumerate()))
        self.assertEqual(list(ordered_thread_map(lambda x: x, [None, 1, 2], 10)),
                         [None, 1, 2])


if __name__ == '__main__':
    unittest.main()
