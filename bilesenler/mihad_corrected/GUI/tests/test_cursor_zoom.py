"""Wheel and right-drag zoom keep the point under the cursor in place (real rendering: xvfb-run)."""
import sys
import unittest
from pathlib import Path

import numpy as np
import pyvista as pv

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent, QWheelEvent
from PySide6.QtWidgets import QApplication

from foamstudio.ui.cursor_zoom import ZOOM_STEP
from foamstudio.ui.graphics import GraphicsView


class CursorZoomTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.view = GraphicsView()
        self.view.resize(900, 600)
        self.view.show()
        self.p = self.view.plotter
        self.p.add_mesh(pv.Cube(x_length=3, y_length=2, z_length=1), name="cube")
        self.view.view("iso")
        self.pump()
        self.messages = []
        self.view.message.connect(self.messages.append)

    def tearDown(self):
        self.view.close()
        self.p.close()

    def pump(self):
        for _ in range(5):
            self.app.processEvents()

    def at(self, fx, fy):
        return QPointF(int(self.p.width() * fx), int(self.p.height() * fy))

    def display(self, q):
        w, h = self.p.render_window.GetSize()
        return q.x() * w / self.p.width(), h - 1 - q.y() * h / self.p.height()

    def wheel(self, q, delta):
        self.app.sendEvent(self.p, QWheelEvent(q, QPointF(self.p.mapToGlobal(q.toPoint())), QPoint(0, 0),
                                               QPoint(0, delta), Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False))

    def mouse(self, kind, q, button, buttons):
        self.app.sendEvent(self.p, QMouseEvent(kind, q, QPointF(self.p.mapToGlobal(q.toPoint())), button, buttons,
                                               Qt.NoModifier))

    def project(self, world):
        ren = self.p.renderer
        ren.SetWorldPoint(*world, 1.0)
        ren.WorldToDisplay()
        return np.array(ren.GetDisplayPoint()[:2])

    def check_wheel(self, q, on_geometry):
        xy = self.display(q)
        world, hit = self.p.world_at(*xy)
        self.assertEqual(hit, on_geometry)
        for delta in (120, 120, 120, -120, -120, -120, -120, -120, 40):
            self.wheel(q, delta)
            np.testing.assert_allclose(self.project(world), xy, atol=0.5)
            self.pump()

    def test_wheel_on_geometry_and_background(self):
        for parallel in (True, False):
            with self.subTest(parallel=parallel):
                (self.p.enable_parallel_projection if parallel else self.p.disable_parallel_projection)()
                self.view.view("iso")
                self.pump()
                self.check_wheel(self.at(0.62, 0.42), True)
                self.view.view("iso")
                self.pump()
                self.check_wheel(self.at(0.95, 0.08), False)

    def test_one_notch_factor_and_burst(self):
        cam = self.p.renderer.GetActiveCamera()
        s0 = cam.GetParallelScale()
        for _ in range(3):                      # queued notches without a frame in between
            self.wheel(self.at(0.62, 0.42), 120)
        self.assertAlmostEqual(s0 / cam.GetParallelScale(), ZOOM_STEP ** 3, places=6)

    def test_rotation_centre_moves_to_zoomed_point(self):
        q = self.at(0.62, 0.42)
        world, _ = self.p.world_at(*self.display(q))
        self.wheel(q, 120)
        cam = self.p.renderer.GetActiveCamera()
        d = np.array(cam.GetDirectionOfProjection())
        self.assertAlmostEqual(np.dot(np.array(cam.GetFocalPoint()) - world, d), 0.0, places=5)

    def test_right_drag_zooms_about_press_point(self):
        q = self.at(0.62, 0.42)
        xy = self.display(q)
        world, _ = self.p.world_at(*xy)
        cam = self.p.renderer.GetActiveCamera()
        s0 = cam.GetParallelScale()
        self.mouse(QEvent.MouseButtonPress, q, Qt.RightButton, Qt.RightButton)
        for dy in (-20, -60, -100):
            self.mouse(QEvent.MouseMove, q + QPointF(5, dy), Qt.NoButton, Qt.RightButton)
            self.pump()
        self.mouse(QEvent.MouseButtonRelease, q + QPointF(5, -100), Qt.RightButton, Qt.NoButton)
        self.assertLess(cam.GetParallelScale(), s0)
        np.testing.assert_allclose(self.project(world), xy, atol=0.5)
        self.assertFalse(self.messages)         # a drag does not probe
        s1 = cam.GetParallelScale()
        self.mouse(QEvent.MouseMove, q, Qt.NoButton, Qt.NoButton)
        self.assertEqual(cam.GetParallelScale(), s1)

    def test_right_click_still_probes(self):
        q = self.at(0.62, 0.42)
        s0 = self.p.renderer.GetActiveCamera().GetParallelScale()
        for n in (1, 2):
            self.mouse(QEvent.MouseButtonPress, q, Qt.RightButton, Qt.RightButton)
            self.mouse(QEvent.MouseButtonRelease, q, Qt.RightButton, Qt.NoButton)
            self.mouse(QEvent.MouseMove, self.at(0.5, 0.2), Qt.NoButton, Qt.NoButton)
            self.assertEqual(sum(m.startswith("Probe at") for m in self.messages), n)
        self.assertEqual(self.p.renderer.GetActiveCamera().GetParallelScale(), s0)

    def test_left_drag_still_rotates(self):
        cam = self.p.renderer.GetActiveCamera()
        d0 = np.array(cam.GetDirectionOfProjection())
        q = self.at(0.5, 0.5)
        self.mouse(QEvent.MouseButtonPress, q, Qt.LeftButton, Qt.LeftButton)
        self.mouse(QEvent.MouseMove, q + QPointF(60, 20), Qt.NoButton, Qt.LeftButton)
        self.mouse(QEvent.MouseButtonRelease, q + QPointF(60, 20), Qt.LeftButton, Qt.NoButton)
        self.assertGreater(np.linalg.norm(np.array(cam.GetDirectionOfProjection()) - d0), 0.05)


if __name__ == "__main__":
    unittest.main()
