"""Check slicing order against uniquely indexed data, not just array shapes."""
import unittest
import numpy as np
from plotting import table_slice, load_table


class Slices(unittest.TestCase):
    def test_axis_order_and_fixed_indices(self):
        axes = dict(Zmean=np.arange(3), Zseg=np.arange(4), c=np.arange(5), enthalpyDefect=np.arange(2))
        data = np.arange(3*4*5*2*2).reshape(3,4,5,2,2)
        fixed = dict(Zmean=1,Zseg=2,c=3,enthalpyDefect=1)
        a = table_slice(axes,data,1,['c','Zmean'],fixed)
        np.testing.assert_array_equal(a,data[:,2,:,1,1].T)
        b = table_slice(axes,data,0,['enthalpyDefect'],fixed)
        np.testing.assert_array_equal(b,data[1,2,3,:,0])
        with self.assertRaises(ValueError):
            table_slice(axes,data,0,['c','c'],fixed)

    def test_existing_tables(self):
        from pathlib import Path
        paths = ['output/verified_fgm/manifold.npz','output/verified_pdf_v2/table.npz','output/fgm/manifold.npz']
        for path in paths:
            if Path(path).exists():
                axes, columns, values = load_table(path)
                self.assertEqual(values.shape,(*[len(a) for a in axes.values()],len(columns)))


if __name__ == '__main__':
    unittest.main()
