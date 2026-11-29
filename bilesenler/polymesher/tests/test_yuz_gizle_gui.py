"""Hiding single CAD faces in the 3D view (display only): menu / shortcut commands, their rules and the right-click
context menu.  Needs an X display (xvfb-run -a python3 -m pytest tests)."""
import os
import sys
import tempfile
import unittest

import numpy as np

REPO = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, REPO)
try:
    if not os.environ.get("DISPLAY"):
        raise ImportError("no X display")
    os.environ.setdefault("POLYMESHER_SETTINGS_DIR", tempfile.mkdtemp(prefix="pm_facehide_settings_"))
    from PyQt5 import QtCore, QtWidgets
    import polymesher_gui as g
    HAVE_GUI = True
except Exception:  # noqa: BLE001
    HAVE_GUI = False


def box_cad():
    """Unit cube: 6 faces (tags 1..6), 2 triangles each."""
    p = np.array([[x, y, z] for z in (0, 1) for y in (0, 1) for x in (0, 1)], float)
    quads = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)]
    tris, face = [], []
    for t, (a, b, c, d) in enumerate(quads, 1):
        tris += [(a, b, c), (a, c, d)]
        face += [t, t]
    return p, np.array(tris), np.array(face)


@unittest.skipUnless(HAVE_GUI, "needs PyQt5, vtk and an X display")
class TestFaceHide(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.w = g.MainWindow()
        self.w.cad = box_cad()
        self.w.faces = {t: {} for t in range(1, 7)} if isinstance(getattr(self.w, "faces", None), dict) else list(range(1, 7))
        self.w.display_mode.setCurrentIndex(0)
        self.w._redraw()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def drawn(self):
        return self.w.viewer.n_cells()

    def test_hide_isolate_show(self):
        w = self.w
        self.assertEqual(self.drawn(), 12)
        self.assertFalse(w.rule_table()["vis.hideface"][0])  # nothing selected
        self.assertFalse(w.rule_table()["vis.showfaces"][0])
        w._picked(2, False)
        self.assertTrue(w.rule_table()["vis.hideface"][0])
        w.act["hideface"].trigger()
        self.assertEqual(w.hidden_faces, {2})
        self.assertEqual(self.drawn(), 10)
        self.assertEqual(w.selection, [])
        self.assertTrue(w.rule_table()["vis.showfaces"][0])
        w._picked(5, False)
        w.act["isolateface"].trigger()
        self.assertEqual(self.drawn(), 2)
        w.act["showfaces"].trigger()
        self.assertEqual(self.drawn(), 12)
        self.assertEqual(w.state["zones"], [])  # display only: zones untouched

    def test_context_menu_entries(self):
        w = self.w
        seen = {}

        def grab():
            m = QtWidgets.QApplication.activePopupWidget()
            if m is not None:
                seen["items"] = [a.text() for a in m.actions() if a.text()]
                m.close()
        QtCore.QTimer.singleShot(200, grab)
        w._context_menu(3, 0, QtCore.QPoint(10, 10))
        self.assertIn("Yüzü gizle: 3", seen.get("items", []))
        self.assertIn("Yalnız bu yüzü göster: 3", seen["items"])
        self.assertTrue(any(t.startswith("Tüm yüzleri göster") for t in seen["items"]))

    def test_right_click_without_drag_asks_for_menu(self):
        from PyQt5.QtCore import Qt, QEvent, QPointF
        from PyQt5 import QtGui
        v = self.w.viewer
        got = []
        v.contextPicked.disconnect()  # the window's handler would open a (blocking) menu
        v.contextPicked.connect(lambda tag, cid, pos: got.append((tag, cid)))
        mk = lambda t, x, y: QtGui.QMouseEvent(t, QPointF(x, y), Qt.RightButton, Qt.RightButton, Qt.NoModifier)
        self.assertTrue(v._mouse_press(mk(QEvent.MouseButtonPress, 50, 50)))
        self.assertTrue(v._mouse_release(mk(QEvent.MouseButtonRelease, 51, 50)))
        self.assertEqual(len(got), 1)  # click: the menu is asked for (face may be -1 off the model)
        v._mouse_press(mk(QEvent.MouseButtonPress, 50, 50))
        v._mouse_move(mk(QEvent.MouseMove, 90, 50))  # a drag goes to VTK (zoom), no menu
        self.assertFalse(v._mouse_release(mk(QEvent.MouseButtonRelease, 90, 50)))
        self.assertEqual(len(got), 1)

    def test_cad_point_normals_give_smooth_shading(self):
        w = self.w
        p, t, f = w.cad
        w.cad_normals = np.tile([0.0, 0.0, 1.0], (len(p), 1))
        w._draw_src = None
        w._redraw()
        v = w.viewer
        self.assertIsNotNone(v.pd.GetPointData().GetNormals())
        self.assertEqual(v.actor.GetProperty().GetInterpolation(), 2)  # VTK_PHONG
        w.cad_normals = None
        w._draw_src = None
        w._redraw()
        self.assertEqual(v.actor.GetProperty().GetInterpolation(), 0)  # VTK_FLAT

    def test_shortcuts(self):
        a = self.w.act
        self.assertEqual(a["hideface"].shortcut().toString(), "H")
        self.assertEqual(a["isolateface"].shortcut().toString(), "Shift+H")
        self.assertEqual(a["showfaces"].shortcut().toString(), "Alt+H")


if __name__ == "__main__":
    unittest.main()
