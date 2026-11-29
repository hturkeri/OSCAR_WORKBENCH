import unittest
import numpy as np
from fgm import Config,clustered_z_grid
from pdf_table import mean_grid

class ExactPdfGridTests(unittest.TestCase):
    def test_requested_defaults_and_exact_shape(self):
        c=Config()
        self.assertEqual((c.z_count,c.c_count,c.defect_number),(32,101,11))
        self.assertEqual(c.progress,'CO:1,CO2:1')
        z=clustered_z_grid(32,.10057395859048614)
        axis=mean_grid(z,32,[],'exact',.10057395859048614)
        np.testing.assert_array_equal(axis,z)
        self.assertEqual(len(axis),32)

    def test_extra_anchors_preserve_exact_count(self):
        z=clustered_z_grid(32,.1)
        extras=[.0001,.01703800786,.9]
        a=mean_grid(z,32,extras,'exact',.1)
        self.assertEqual(len(a),32)
        self.assertTrue(np.all(np.diff(a)>0))
        for value in [0,1,.1,*extras]:self.assertIn(value,a)
        with self.assertRaises(ValueError):mean_grid(z,3,extras,'exact',.1)

    def test_legacy_augmentation_preserved(self):
        z=clustered_z_grid(7,.1)
        expected=np.unique(np.r_[np.linspace(0,1,17),z,.017])
        np.testing.assert_array_equal(mean_grid(z,17,[.017],'augmented',.1),expected)

if __name__=='__main__':unittest.main()
