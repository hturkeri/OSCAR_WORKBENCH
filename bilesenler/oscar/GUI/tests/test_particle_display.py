import sys,unittest
from pathlib import Path
import numpy as np
import pyvista as pv
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PySide6.QtWidgets import QApplication
from foamstudio.ui.particle_display import particle_points
from foamstudio.ui.dialogs.results_dialogs import ParticlesDialog

class ParticleDisplayTests(unittest.TestCase):
    def cloud(self):
        cloud=pv.PolyData(np.array([[0.,0,0],[0.,0,0],[1.,0,0]]))
        cloud['U']=np.array([[3.,4,0],[0.,0,2],[1.,0,0]])
        cloud['T']=np.array([300.,400.,500.])
        return cloud
    def test_duplicate_positions_preserved_and_speed(self):
        pts,label=particle_points(self.cloud(),'Speed [m/s]')
        self.assertEqual(pts.n_points,3)
        np.testing.assert_allclose(pts['_particle_color'],[5,2,1])
    def test_sampling_and_missing_field(self):
        pts,label=particle_points(self.cloud(),'Diameter [m]',2)
        self.assertEqual(pts.n_points,2);self.assertIsNone(label)
    def test_dialog_options(self):
        app=QApplication.instance() or QApplication([])
        dlg=ParticlesDialog({'sprayCloud':self.cloud()},dict(color='Temperature [K]',size=8))
        self.assertTrue(dlg.params()['overlay'])
        self.assertEqual(dlg.params()['color'],'Temperature [K]')
        self.assertEqual(dlg.params()['size'],8)
        dlg.close()

    def test_overlay_and_hide_with_two_scalar_bars(self):
        from foamstudio.ui.graphics import GraphicsView,CaseData
        app=QApplication.instance() or QApplication([])
        data=CaseData(Path('.'))
        data.internal=pv.ImageData(dimensions=(3,3,3)).cast_to_unstructured_grid()
        data.internal.cell_data['T']=np.arange(data.internal.n_cells)+300.
        data.clouds={'sprayCloud':self.cloud()}
        view=GraphicsView();view.data=data
        view.show_contours('temperature',['interior'])
        view.set_particles(dict(enabled=True,overlay=True,color='Temperature [K]'))
        self.assertEqual(view.current[0],'contour')
        self.assertIn('particles-sprayCloud',view.plotter.renderer.actors)
        view.set_particles(dict(enabled=False,overlay=True))
        self.assertNotIn('particles-sprayCloud',view.plotter.renderer.actors)
        self.assertEqual(view.current[0],'contour')
        view.close()
