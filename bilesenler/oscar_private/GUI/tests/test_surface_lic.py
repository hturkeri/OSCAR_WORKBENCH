import os,sys,unittest
from pathlib import Path
import numpy as np
import pyvista as pv
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PySide6.QtWidgets import QApplication
from foamstudio.ui.dialogs.results_dialogs import ContoursDialog
from foamstudio.ui.surface_lic import lic_surface

class SurfaceLICTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
    def test_option_round_trip_and_no_velocity(self):
        dlg=ContoursDialog({'U','p'},['plane'],{'surface_lic':True},lambda k:(0,1))
        self.assertTrue(dlg.params()['surface_lic'])
        self.assertTrue(dlg.params()['filled'])
        self.assertFalse(dlg.params()['draw_mesh'])
        dlg.close()
        dlg=ContoursDialog({'p'},['plane'],{'surface_lic':True},lambda k:(0,1))
        self.assertFalse(dlg.lic.isEnabled())
        self.assertFalse(dlg.params()['surface_lic'])
        dlg.close()
    def test_cell_velocity_is_interpolated_and_scalars_retained(self):
        mesh=pv.Plane(i_resolution=3,j_resolution=3)
        mesh.cell_data['U']=np.tile([1.,0,0],(mesh.n_cells,1))
        mesh.cell_data['_contour']=np.arange(mesh.n_cells,dtype=float)
        surface=lic_surface(mesh)
        self.assertIn('U',surface.point_data)
        self.assertIn('_contour',surface.cell_data)
        self.assertIn('Normals',surface.point_data)
    def test_missing_vectors_and_lines_rejected(self):
        with self.assertRaises(ValueError):lic_surface(pv.Plane())
        with self.assertRaises(ValueError):lic_surface(pv.Line())
