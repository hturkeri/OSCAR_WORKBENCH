"""Full debug option and live feed of the real main window (needs an X display: xvfb-run -a python3 -m pytest).

'Debug raporu' (Hacim Ağı panel): off writes nothing (cfg unchanged), on / full write 'debug <level>' and
'debugFile debug/polyMesher_debug_{yuzey,hacim}.log' for a backend that knows the key; the level is saved in the
project.  Live feed (pmgui/live_feed.py): a settings change becomes an 'ayar' event, the task change a 'gorev' event."""
import json
import os
import shutil
import sys
import tempfile
import unittest

REPO = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, REPO)

try:
    if not os.environ.get("DISPLAY"):
        raise ImportError("no X display")
    os.environ.setdefault("POLYMESHER_SETTINGS_DIR", tempfile.mkdtemp(prefix="pm_debuggui_settings_"))
    from PyQt5 import QtWidgets
    import polymesher_gui as g
    HAVE_GUI = True
except Exception:  # noqa: BLE001
    HAVE_GUI = False

from pmgui import live_feed  # noqa: E402


class TestBackendCheck(unittest.TestCase):
    def test_backend_supports_debug(self):
        tmp = tempfile.mkdtemp(prefix="pm_dbgsup_")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        if not HAVE_GUI:
            self.skipTest("needs PyQt5")
        new, old, script = (os.path.join(tmp, n) for n in ("new.exe", "old.exe", "fake.py"))
        open(new, "wb").write(b"MZ....polyMesher.debug/1....")
        open(old, "wb").write(b"MZ....surfaceLoad....")
        open(script, "w").write("print('x')\n")
        self.assertTrue(g.backend_supports_debug(new))
        self.assertFalse(g.backend_supports_debug(old))
        self.assertTrue(g.backend_supports_debug(script))  # test backends (scripts) count as capable
        self.assertFalse(g.backend_supports_debug(os.path.join(tmp, "missing")))


@unittest.skipUnless(HAVE_GUI, "needs PyQt5, vtk and an X display")
class TestDebugOption(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="pm_debuggui_")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        os.environ["PM_CANLI_DIR"] = os.path.join(self.tmp, "canli")
        self.addCleanup(os.environ.pop, "PM_CANLI_DIR", None)
        w = g.MainWindow()
        w.errs = []
        w._error = lambda m, *a, **k: w.errs.append(m)
        w._close_without_asking = True
        w._layer_zones = lambda: ["walls"]
        w.sp_min.setValue(0.5)
        w.sp_max.setValue(2.0)
        fake = os.path.join(self.tmp, "fake_backend.py")
        open(fake, "w").write("print('x')\n")
        w.backend = fake
        self.addCleanup(w.close)
        self.w = w

    def test_off_writes_nothing(self):
        self.assertEqual(self.w.cb_debug.currentData(), "off")
        for surf in (True, False):
            self.assertFalse(any(l.split()[0].startswith("debug") for l in self.w._cfg_lines(surf, False)))

    def test_full_and_on(self):
        w = self.w
        w.cb_debug.setCurrentIndex(w.cb_debug.findData("full"))
        vol, surf = w._cfg_lines(False, False), w._cfg_lines(True, False)
        self.assertIn("debug full", vol)
        self.assertIn("debugFile debug/polyMesher_debug_hacim.log", vol)
        self.assertIn("debugFile debug/polyMesher_debug_yuzey.log", surf)
        self.assertEqual(w.state["volume"]["debug"], "full")
        w.cb_debug.setCurrentIndex(w.cb_debug.findData("on"))
        self.assertIn("debug on", w._cfg_lines(False, False))
        w.backend = os.path.join(self.tmp, "old.exe")
        open(w.backend, "wb").write(b"MZ old backend")
        self.assertFalse(any(l.startswith("debug") for l in w._cfg_lines(False, False)))

    def test_live_feed_events(self):
        w = self.w
        self.assertIsNotNone(w._live)
        w._live_tick()                         # baseline
        w.sp_min.setValue(0.25)
        w.cb_debug.setCurrentIndex(w.cb_debug.findData("full"))
        w._live_tick()
        w._goto_task(g.T_SURFACE)
        w.log("HATA: deneme")
        w._live_tick()
        folder = w._live.dir
        evs = [json.loads(l) for l in open(os.path.join(folder, "olaylar.jsonl"), encoding="utf-8")]
        ayar = [e for e in evs if e["tur"] == "ayar"]
        self.assertTrue(ayar)
        paths = {c["yol"]: c for e in ayar for c in e["degisen"]}
        self.assertEqual(paths["sizing.minSize"]["yeni"], 0.25)
        self.assertEqual(paths["volume.debug"]["yeni"], "full")
        self.assertTrue(any(e["tur"] == "gorev" and e["yeni"] == "surface" for e in evs))
        self.assertTrue(any(e["tur"] == "konsol" and "HATA: deneme" in e["onemli"] for e in evs))
        snap = json.load(open(os.path.join(folder, "durum.json"), encoding="utf-8"))
        self.assertEqual(snap["gorev"], "surface")
        self.assertIn("debug full", snap["cfg_onizleme"])
        w.close()
        evs = [json.loads(l) for l in open(os.path.join(folder, "olaylar.jsonl"), encoding="utf-8")]
        self.assertEqual(evs[-1]["tur"], "oturum_kapandi")

    def test_feed_can_be_switched_off(self):
        os.environ["PM_GUI_CANLI"] = "0"
        self.addCleanup(os.environ.pop, "PM_GUI_CANLI", None)
        self.assertFalse(live_feed.enabled())
        w2 = g.MainWindow()
        w2._close_without_asking = True
        self.addCleanup(w2.close)
        self.assertIsNone(w2._live)


if __name__ == "__main__":
    unittest.main()
