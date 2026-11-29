import unittest
from equilibrium_report import compare_temperatures, plot_comparison
from matplotlib.figure import Figure


class EquilibriumChecks(unittest.TestCase):
    def test_signed_errors_and_threshold(self):
        r=compare_temperatures(2200.,2205.,2199.)
        self.assertEqual(r['delta_T_raw_K'],5.)
        self.assertEqual(r['delta_T_corrected_K'],-1.)
        self.assertFalse(r['equilibrium_raw_pass'])
        self.assertTrue(r['equilibrium_corrected_pass'])
        self.assertAlmostEqual(r['equilibrium_tolerance_K'],2.2)
        r.update(Z=.05,phi=1.)
        fig=Figure()
        plot_comparison(fig,[r])
        self.assertEqual(len(fig.axes),2)
        self.assertEqual(fig.axes[0].lines[0].get_ydata()[0],2200.)
        self.assertEqual(fig.axes[1].lines[0].get_ydata()[0],5.)


if __name__=='__main__':
    unittest.main()
