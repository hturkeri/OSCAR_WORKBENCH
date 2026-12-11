import sys, unittest
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PySide6.QtWidgets import QApplication, QPushButton
from foamstudio.core.model import IgnitionModel
from foamstudio.ui.ignition_display import ignition_surface
from foamstudio.ui.dialogs.fgm_dialogs import SparkIgnitionDialog

class IgnitionDisplayTests(unittest.TestCase):
    def test_shapes_and_invalid_geometry(self):
        ig=IgnitionModel();ig.shape='box';ig.box_min=[0,1,2];ig.box_max=[1,3,5]
        np.testing.assert_allclose(ignition_surface(ig).bounds,[0,1,1,3,2,5])
        ig.shape='cylinder';ig.point1=[0,0,0];ig.point2=[0,0,2];ig.radius=.5
        np.testing.assert_allclose(ignition_surface(ig).bounds,[-.5,.5,-.5,.5,0,2],atol=1e-6)
        ig.point2=ig.point1
        with self.assertRaises(ValueError):ignition_surface(ig)
        ig.shape='sphere';ig.radius=-1
        with self.assertRaises(ValueError):ignition_surface(ig)
    def test_preview_uses_unsaved_values_without_changing_model(self):
        app=QApplication.instance() or QApplication([])
        ig=IgnitionModel();ig.shape='sphere';ig.radius=.01
        dlg=SparkIgnitionDialog(ig);dlg.r.setValue(.025)
        received=[];dlg.preview.connect(received.append)
        next(b for b in dlg.findChildren(QPushButton) if b.text()=='Display Ignition Region').click()
        self.assertEqual(len(received),1)
        self.assertAlmostEqual(received[0].radius,.025)
        self.assertEqual(ig.radius,.01)
        dlg.close()
