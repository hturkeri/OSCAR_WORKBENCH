"""Açılış göstergesi (ayrı süreç) ve ana pencerenin hazır olana kadar gizli açılması."""
import os
import sys
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QRect, QSize, Qt, QTimer                     # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog, QMainWindow, QWidget  # noqa: E402

from foamstudio.app import _case_arg, _case_label                       # noqa: E402
from foamstudio.ui.hidden_opening import HiddenOpening, fitted_geometry  # noqa: E402
from foamstudio.ui.loading_window import LoadingWindow, make_panel      # noqa: E402

app = QApplication.instance() or QApplication([])


def pump(cond, timeout=5.0):
    t = time.monotonic()
    while not cond() and time.monotonic() - t < timeout:
        app.processEvents()
        time.sleep(0.01)
    return cond()


class FakeLoading:
    def __init__(self):
        self.visible, self.closed, self.steps = [], False, []

    def step(self, text):
        self.steps.append(text)

    def set_visible(self, on):
        self.visible.append(on)

    def close(self):
        self.closed = True


class FakeGraphics:
    loading = False


class LoadingProcess(unittest.TestCase):
    def test_process_lives_until_closed(self):
        lw = LoadingWindow()
        proc = lw._proc
        lw.case("A4/case")
        lw.step("Ağ okunuyor")
        time.sleep(1.5)
        self.assertTrue(lw.active, "gösterge süreci hemen kapandı")
        lw.close()
        self.assertEqual(proc.wait(10), 0)
        lw.step("kapandıktan sonra")         # hata fırlatmaz
        lw.close()

    def test_panel_messages_and_rotation(self):
        p = make_panel()
        p.message({"case": "A4/case", "step": "Sonuçlar yükleniyor"})
        self.assertIn("Case hazırlanıyor", p.windowTitle())
        first = p.grab().toImage()
        time.sleep(0.2)
        self.assertNotEqual(first, p.grab().toImage())      # halka dönüyor
        p.message({"visible": False})
        self.assertFalse(p.isVisible())


class HiddenWindow(unittest.TestCase):
    def setUp(self):
        self.w = QMainWindow()
        self.w.setCentralWidget(QWidget())
        self.w.graphics = FakeGraphics()
        self.loading = FakeLoading()

    def tearDown(self):
        self.w.close()

    def hidden(self):
        return self.w.testAttribute(Qt.WA_DontShowOnScreen)

    def test_revealed_only_after_drawing(self):
        o = HiddenOpening(app, self.w, self.loading)
        o.begin()
        self.assertTrue(self.hidden())
        self.w.graphics.loading = True
        o.finish_when_drawn()
        self.assertFalse(pump(lambda: not self.hidden(), 0.4))
        self.assertFalse(self.loading.closed)
        self.w.graphics.loading = False
        self.assertTrue(pump(lambda: self.loading.closed))
        self.assertTrue(self.w.isVisible() and not self.hidden())
        self.assertTrue(app.quitOnLastWindowClosed())

    def test_revealed_after_time_limit(self):
        o = HiddenOpening(app, self.w, self.loading, max_wait=0.2)
        o.begin()
        self.w.graphics.loading = True
        o.finish_when_drawn()
        self.assertTrue(pump(lambda: self.loading.closed))

    def test_dialog_is_not_covered(self):
        o = HiddenOpening(app, self.w, self.loading)
        o.begin()
        d = QDialog(self.w)
        QTimer.singleShot(200, d.accept)
        d.exec()
        self.assertEqual(self.loading.visible, [False, True])
        o.finish_when_drawn()
        self.assertTrue(pump(lambda: self.loading.closed))


class WindowGeometry(unittest.TestCase):
    def test_window_fits_screen(self):
        for avail in (QRect(0, 0, 1920, 1040), QRect(1920, 0, 1366, 728)):
            r = fitted_geometry(QSize(1600, 960), avail)
            self.assertTrue(avail.contains(r.adjusted(-8, -32, 8, 8)), (avail, r))
        self.assertEqual(fitted_geometry(QSize(1600, 960), QRect(0, 0, 1920, 1040)).size(), QSize(1600, 960))


class CaseArgument(unittest.TestCase):
    def test_case_argument_and_label(self):
        self.assertEqual(_case_arg(["x", "/p/A4/case", "--no-launcher"]), Path("/p/A4/case"))
        self.assertIsNone(_case_arg(["x", "--no-launcher"]))
        self.assertEqual(_case_label(Path("/p/dp0/MCFD/setup/case")), "MCFD/setup")
        self.assertEqual(_case_label(Path("/case")), "case")
        self.assertEqual(_case_label(Path("/p/boru")), "boru")


if __name__ == "__main__":
    unittest.main()
