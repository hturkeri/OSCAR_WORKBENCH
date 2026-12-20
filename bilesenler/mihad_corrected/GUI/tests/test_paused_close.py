"""Exercise the real close event and runner signals without launching a solver."""
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QProcess, QTimer
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import QApplication, QMainWindow, QMessageBox

from foamstudio.core.runner import FoamRunner
from foamstudio.ui.mainwindow import MainWindow


APP = QApplication.instance() or QApplication([])


class CloseWindow(MainWindow):
    """Use Qt event dispatch and FoamRunner without building the VTK view."""

    def __init__(self, marker, detached, state, external):
        QMainWindow.__init__(self)
        self.runner = FoamRunner(self)
        self.runner.queue_finished.connect(self._on_queue_finished)
        if detached:
            self.runner.det_job = SimpleNamespace(job_id="test")
            self.runner.det_own = not external
        else:
            self.runner.proc = QProcess(self.runner)
        self.runner.kill = Mock()
        self.runner.request_stop = Mock()
        self._watch_external = external
        self.solver_running = True
        self._pause_state = state
        self._pause_file = marker
        self._stop_requested = False
        self._busy_changed = Mock()
        self._job_scan = QTimer(self)
        self.maybe_save = Mock(return_value=True)
        self.console = Mock()
        self.graphics = Mock()


class PausedCloseTests(unittest.TestCase):
    def window(self, detached, state="paused", external=False):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        marker = folder / "oscar-pause-test"
        marker.touch()
        self.stop = folder / "oscar-pause-test-stop"
        window = CloseWindow(marker, detached, state, external)
        self.addCleanup(window.deleteLater)
        self.assertTrue(window.runner.busy)
        self.assertEqual(window.runner.detached, detached)
        return window

    def close_event(self, window):
        event = QCloseEvent()
        APP.sendEvent(window, event)
        window.runner.kill.assert_not_called()
        window.runner.request_stop.assert_not_called()
        return event.isAccepted()

    def test_stop_waits_for_completion_and_repeated_close_is_ignored(self):
        for detached in (False, True):
            for state in ("paused", "loading", "requested"):
                with self.subTest(detached=detached, state=state):
                    w = self.window(detached, state)
                    with patch.object(QMessageBox, "question", return_value=QMessageBox.Save) as ask:
                        self.assertFalse(self.close_event(w))
                        self.assertFalse(self.close_event(w))
                    ask.assert_called_once()
                    self.assertEqual(ask.call_args.args[-2], QMessageBox.Save | QMessageBox.Cancel)
                    self.assertEqual(ask.call_args.args[-1], QMessageBox.Cancel)
                    self.assertTrue(self.stop.is_file())
                    self.assertTrue(w.runner.busy and w._stop_requested)
                    self.assertEqual(w.runner.detached, detached)
                    self.assertEqual(w._pause_state, "stopping")
                    w.maybe_save.assert_not_called()
                    w.runner.det_job = w.runner.proc = None
                    w.runner.queue_finished.emit(True)
                    APP.processEvents()
                    w.maybe_save.assert_called_once()

    def test_cancel_preserves_attachment_and_pause(self):
        for detached in (False, True):
            with self.subTest(detached=detached):
                w = self.window(detached)
                with patch.object(QMessageBox, "question", return_value=QMessageBox.Cancel):
                    self.assertFalse(self.close_event(w))
                self.assertTrue(w.runner.busy)
                self.assertEqual(w.runner.detached, detached)
                self.assertEqual(w._pause_state, "paused")
                self.assertFalse(w._stop_requested or self.stop.exists())

    def test_external_or_running_background_job_only_detaches(self):
        for state, external in (("paused", True), ("running", False)):
            with self.subTest(state=state, external=external):
                w = self.window(True, state, external)
                with patch.object(QMessageBox, "question") as ask:
                    self.assertTrue(self.close_event(w))
                ask.assert_not_called()
                self.assertFalse(w.runner.detached or self.stop.exists())

    def test_failed_stop_request_keeps_job_attached(self):
        w = self.window(True)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Save), \
                patch.object(Path, "touch", side_effect=PermissionError("read only")):
            self.assertFalse(self.close_event(w))
        self.assertTrue(w.runner.detached)
        self.assertEqual(w._pause_state, "paused")
        w.console.error.assert_called_once()

    def test_failed_snapshot_cancels_pending_exit(self):
        w = self.window(True, "requested")
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Save):
            self.assertFalse(self.close_event(w))
        w._on_runner_line(f"OSCAR_MEMORY_ERROR {w._pause_file.name}")
        self.assertFalse(w._stop_requested or self.stop.exists())
        self.assertTrue(w.runner.detached)
        self.assertEqual(w._pause_state, "running")
        w.runner.det_job = None
        w.runner.queue_finished.emit(True)
        APP.processEvents()
        w.maybe_save.assert_not_called()

    def test_failure_signal_keeps_window_open(self):
        w = self.window(True)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Save):
            self.assertFalse(self.close_event(w))
        w.runner.det_job = None
        w.runner.queue_finished.emit(False)
        APP.processEvents()
        w.maybe_save.assert_not_called()
        w.console.error.assert_called_once()
        self.assertFalse(w._stop_requested)

    def test_changed_pause_marker_during_confirmation(self):
        w = self.window(True)
        def replace_marker(*args):
            w._pause_file = w._pause_file.with_name("other")
            return QMessageBox.Save
        with patch.object(QMessageBox, "question", side_effect=replace_marker):
            self.assertFalse(self.close_event(w))
        self.assertFalse(self.stop.exists() or self.stop.with_name("other-stop").exists())
        self.assertFalse(w._stop_requested)
