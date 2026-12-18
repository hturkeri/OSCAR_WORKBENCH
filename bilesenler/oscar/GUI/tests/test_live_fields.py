"""Live field display (solver memory -> graphics, no files): monitor, dialog, drawing, main-window logic."""
import os
import unittest
import uuid
from types import SimpleNamespace

import numpy as np
from PySide6.QtWidgets import QApplication

from foamstudio.core import live_fields as lf
from foamstudio.core.model import LiveFields
from foamstudio.ui.graphics import GraphicsView
from foamstudio.ui.live_view import LiveFieldDialog, LiveFieldMonitor, status_text
from foamstudio.ui.mainwindow import MainWindow

app = QApplication.instance() or QApplication([])


def plane(scale: float) -> lf.LiveSurface:
    points = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0], [2, 0, 0], [2, 1, 0]], np.float32)
    faces = np.array([4, 0, 1, 2, 3, 4, 1, 4, 5, 2], np.int32)
    return lf.LiveSurface("live_plane", points, faces, 2,
                          {"U": np.array([[scale, 0, 0], [0, 2 * scale, 0]], np.float32),
                           "p": np.array([10 * scale, 20 * scale], np.float32)})


class LiveFieldTests(unittest.TestCase):
    def setUp(self):
        self.token = "g" + uuid.uuid4().hex[:10]
        self.writer = lf.LiveWriter(self.token, ranks=1, run_id=os.getpid(), interval=50)
        self.addCleanup(self.writer.close)

    def test_monitor_emits_status_and_new_frames_only(self):
        monitor = LiveFieldMonitor(lambda: self.token)
        self.addCleanup(monitor.stop)
        frames, states = [], []
        monitor.frame.connect(frames.append)
        monitor.status.connect(states.append)
        monitor.tick()
        self.assertTrue(states[-1].running)
        self.assertEqual(frames, [])
        self.writer.set_geometry([[plane(1.0)]])
        self.writer.publish(50, 50.0)
        monitor.tick()
        monitor.tick()                                  # nothing new: no second frame
        self.assertEqual([f.time_index for f in frames], [50])
        self.assertIn("last update at iteration 50", status_text(states[-1]))
        self.assertTrue(monitor.request(interval=10, fields=["p"]))
        self.assertIn("interval 10;", self.writer.take_request())
        monitor.refresh()                               # display settings changed: same frame again
        monitor.tick()
        self.assertEqual([f.time_index for f in frames], [50, 50])

    def test_monitor_without_solver_is_quiet(self):
        monitor = LiveFieldMonitor(lambda: "missing" + self.token)
        self.addCleanup(monitor.stop)
        frames = []
        monitor.frame.connect(frames.append)
        monitor.tick()
        self.assertFalse(monitor.current_status().attached)
        self.assertFalse(monitor.request(interval=5))
        self.assertEqual(frames, [])
        self.assertEqual(status_text(monitor.current_status()), "No solver is publishing live fields.")

    def test_graphics_updates_values_in_place(self):
        view = GraphicsView()
        self.addCleanup(view.close)
        reader = lf.LiveReader(self.token)
        self.addCleanup(reader.close)
        self.writer.set_geometry([[plane(1.0)]])
        self.writer.publish(50, 50.0)
        self.assertTrue(view.show_live(reader.poll(), key="U", node_values=False))
        self.assertTrue(view.live_active)
        cells, shown, actor = view._live_items["live_plane"]
        self.assertEqual(shown.cell_data["_live"].tolist(), [1.0, 2.0])
        self.writer.publish(100, 100.0, [[plane(3.0)]])
        frame = reader.poll()
        self.assertFalse(frame.geometry_changed)
        self.assertTrue(view.show_live(frame, key="U", node_values=False))
        self.assertIs(view._live_items["live_plane"][2], actor)       # same actor: no scene rebuild
        self.assertEqual(shown.cell_data["_live"].tolist(), [3.0, 6.0])
        self.assertEqual(tuple(actor.mapper.scalar_range), (3.0, 6.0))
        # another quantity rebuilds the scene; an unknown key falls back to the first field
        self.assertTrue(view.show_live(frame, key="p", node_values=True))
        self.assertEqual(view.current[1]["key"], "p")
        self.assertTrue(view.show_live(frame, key="yok"))
        self.assertEqual(view.current[1]["key"], "U")

    def test_dialog_returns_solver_and_display_settings(self):
        live = LiveFields(fields=["U", "T"], surfaces=[], interval=25)
        dialog = LiveFieldDialog(live, ["U", "p", "T", "k"], ["inlet", "wall"], None, centre=[0.5, 0.1, 0.0])
        self.addCleanup(dialog.deleteLater)
        p = dialog.params()
        self.assertEqual(p["interval"], 25)
        self.assertEqual(p["fields"], ["U", "T"])
        self.assertEqual(p["surfaces"], [{"name": "live_plane", "type": "plane", "point": [0.5, 0.1, 0.0],
                                          "normal": [0.0, 0.0, 1.0]}])
        self.assertEqual(p["draw"]["key"], "U")
        dialog.kind.setCurrentIndex(1)
        self.assertEqual(dialog.params()["surfaces"], [])            # no zone selected
        dialog.zones.item(1).setSelected(True)
        self.assertEqual(dialog.params()["surfaces"], [{"name": "live_zones", "type": "patch", "patches": ["wall"]}])

    def test_main_window_draws_only_when_armed_or_already_live(self):
        shown = []
        graphics = SimpleNamespace(live_active=False,
                                   show_live=lambda frame, **kw: shown.append((frame, kw)) or True)
        window = SimpleNamespace(_livefield_arm=False, graphics=graphics, dialog_state={},
                                 model=SimpleNamespace(live=LiveFields(display="p")),
                                 console=SimpleNamespace(error=lambda text: None))
        MainWindow._livefield_frame(window, "frame-1")
        self.assertEqual(shown, [])                                  # user is looking at something else
        window._livefield_arm = True
        MainWindow._livefield_frame(window, "frame-2")
        self.assertEqual(shown, [("frame-2", {"key": "p"})])
        self.assertFalse(window._livefield_arm)
        graphics.live_active = True
        MainWindow._livefield_frame(window, "frame-3")
        self.assertEqual(len(shown), 2)

    def test_new_run_arms_the_display_when_a_surface_is_configured(self):
        live = LiveFields(surfaces=[{"name": "live_plane", "type": "plane", "point": [0, 0, 0], "normal": [0, 0, 1]}])
        window = SimpleNamespace(_livefield_arm=False, _livefield_run=None, model=SimpleNamespace(live=live),
                                 console=SimpleNamespace(warn=lambda text: None))
        status = lf.LiveStatus(attached=True, state=lf.STATE_RUNNING, ranks=1, run_id=77)
        MainWindow._livefield_status(window, status)
        self.assertTrue(window._livefield_arm)
        window._livefield_arm = False
        MainWindow._livefield_status(window, status)                 # same run: not armed again
        self.assertFalse(window._livefield_arm)


if __name__ == "__main__":
    unittest.main()
