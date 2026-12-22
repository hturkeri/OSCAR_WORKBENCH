import unittest
import numpy as np
from fgm import Config
from fgm_legacy import resample


class ResampleTests(unittest.TestCase):
    def test_small_burned_side_overshoot_is_flattened(self):
        # n-dodecane/air at 10 bar: CO+CO2 passes its equilibrium inlet value by ~4e-5.
        progress = np.array([0., .05, .1, .19, .19 * (1 + 4e-5), .19 * (1 + 2e-5), .19])
        values = np.column_stack([np.arange(len(progress), dtype=float)])
        c, table, span = resample(progress, values, 5)
        self.assertEqual(span, .19)
        np.testing.assert_array_equal(c, np.linspace(0, 1, 5))
        self.assertTrue(np.all(np.diff(table[:, 0]) >= 0))
        self.assertEqual(table[0, 0], 0.)

    def test_overshoot_keeps_the_burned_end_state(self):
        progress = np.array([0., .1, .19, .2 * 1.008, .2 * 1.004, .2])
        temperature = np.array([700., 1500., 2300., 2440., 2455., 2460.])
        _, table, span = resample(progress, temperature[:, None], 11)
        self.assertEqual((span, table[-1, 0]), (.2, 2460.))
        self.assertTrue(np.all(np.diff(table[:, 0]) > 0))
        progress[3] = .2 * 1.2
        with self.assertRaisesRegex(ValueError, 'Nonmonotonic'):
            resample(progress, temperature[:, None], 11)

    def test_folded_progress_is_rejected(self):
        progress = np.array([0., .1, .19, .18, .19])
        with self.assertRaisesRegex(ValueError, 'Nonmonotonic'):
            resample(progress, progress[:, None], 5)


class DomainWidthTests(unittest.TestCase):
    def test_auto_width_scales_with_pressure_and_keeps_one_atm(self):
        self.assertEqual(Config().width, 0.)
        self.assertAlmostEqual(Config().resolved_width, .04)
        self.assertAlmostEqual(Config(pressure=10*101325.).resolved_width, .004)
        self.assertEqual(Config(pressure=1e9).resolved_width, 5e-4)
        self.assertEqual(Config(width=.03, pressure=1e6).resolved_width, .03)
        Config().validate()
        for width in (-1., float('nan')):
            with self.assertRaises(ValueError):
                Config(width=width).validate()


if __name__ == '__main__':
    unittest.main()
