"""Sekmeli şerit (ribbon) menü: sayfalar, düğme-eylem bağı, daraltma, kalıcı durum ve şerit simgeleri.
Pencere testleri X ekranı ister (xvfb-run -a python3 -m pytest tests); simge dosyası testleri istemez."""
import importlib.util
import os
import sys
import tempfile
import unittest

REPO = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, REPO)
ICON_DIR = os.path.join(REPO, "pmgui", "resources", "mihad_icons")
try:
    if not os.environ.get("DISPLAY"):
        raise ImportError("no X display")
    os.environ.setdefault("POLYMESHER_SETTINGS_DIR", tempfile.mkdtemp(prefix="pm_ribbon_settings_"))
    from PyQt5 import QtWidgets
    import polymesher_gui as g
    from pmgui import icons
    HAVE_GUI = True
except Exception:  # noqa: BLE001
    HAVE_GUI = False


def _generator(name="serit_simgeleri_uret"):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ICON_DIR, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestRibbonIconFiles(unittest.TestCase):
    def test_files_match_generator(self):
        u = _generator()
        for theme, (ink, hi) in u.THEMES.items():
            for name, (a, b) in u.ICONS.items():
                path = os.path.join(ICON_DIR, theme, name + ".svg")
                self.assertTrue(os.path.isfile(path), path)
                with open(path, encoding="utf-8") as f:
                    self.assertEqual(f.read(), u.svg(a, b, ink, hi), f"{theme}/{name}.svg: üreticiyi yeniden çalıştırın")

    def test_colour_files_match_generator(self):
        u = _generator("renkli_simgeler_uret")
        folder = os.path.join(ICON_DIR, "renkli")
        self.assertEqual(sorted(os.listdir(folder)), sorted(n + ".svg" for n in u.ICONS))
        for name, body in u.ICONS.items():
            with open(os.path.join(folder, name + ".svg"), encoding="utf-8") as f:
                self.assertEqual(f.read(), u.svg(body), f"renkli/{name}.svg: üreticiyi yeniden çalıştırın")

    @unittest.skipUnless(HAVE_GUI, "needs PyQt5")
    def test_colour_pack_is_used_first(self):
        folder = os.path.join(ICON_DIR, "renkli")
        for key in ("open", "save", "task_volume", "surface_mesh", "prefs", "grp_zones"):
            pack = key if os.path.isfile(os.path.join(folder, key + ".svg")) else icons._PACK_MAP[key]
            self.assertTrue(os.path.isfile(os.path.join(folder, pack + ".svg")), key)


@unittest.skipUnless(HAVE_GUI, "needs PyQt5, vtk and an X display")
class TestRibbon(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.w = g.MainWindow()
        self.rb = self.w.ribbon

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()

    def test_pages_and_groups(self):
        self.assertEqual([p.name for p in self.rb.pages], ["proje", "ag", "gorunum", "yardim"])
        self.assertEqual([p.title for p in self.rb.pages], ["Proje", "Ağ", "Görünüm", "Yardım"])
        for p in self.rb.pages:
            self.assertTrue(p.groups, p.name)
        self.assertIsNotNone(self.rb.page("ag").group("Üret"))
        # Ağ sayfası: gruplar kullanım sırasıyla yan yana (üret, kesit, fare, gösterim, incele)
        for title in ("Üret", "Kesit Düzlemi", "Fare", "Gösterim", "İncele"):
            self.assertIsNotNone(self.rb.page("ag").group(title), title)
        for title in ("Kamera", "Görünürlük", "Pencere"):
            self.assertIsNotNone(self.rb.page("gorunum").group(title), title)
        self.assertIsNotNone(self.rb.page("proje").group("Görev"))

    def test_ribbon_is_the_only_command_bar(self):
        """TabToolbar yapısı: menü çubuğu gösterilmez; menüdeki her komut pencerenin eylemidir (kısayollar çalışır)
        ve gösterim seçenekleri şeritte eylem düğmesidir."""
        self.assertTrue(self.w.menuBar().isHidden())
        own = set(self.w.actions())
        for m in self.w.menuBar().findChildren(QtWidgets.QMenu):
            for a in m.actions():
                if not a.isSeparator() and a.menu() is None and not a.shortcut().isEmpty():
                    self.assertIn(a, own, a.text())
        for key, chk in (("edges", self.w.chk_edges), ("wire", self.w.chk_wire), ("transp", self.w.chk_transp),
                         ("boi", self.w.chk_boi)):
            b = self.w.ribbon.button(self.w.act[key])
            self.assertIsNotNone(b, key)
            self.assertEqual(b.accessibleName(), chk.accessibleName())
            if not b.isEnabled():  # e.g. mesh edges without a mesh
                continue
            before = chk.isChecked()
            b.click()
            self.assertEqual(chk.isChecked(), not before, key)
            b.click()

    def test_unwired_commands_are_not_offered(self):
        """Henüz bağlanmamış (her zaman gri) komutlar şeritte ve menülerde yer almaz; eylemleri durur."""
        on_ribbon = set(self.rb.actions())
        in_menus = {a for m in self.w.menuBar().findChildren(QtWidgets.QMenu) for a in m.actions()}
        for key in ("check", "quality", "bounds", "undo", "revisions", "report_quality"):
            self.assertIn(key, self.w.act)
            self.assertNotIn(self.w.act[key], on_ribbon, key)
            self.assertNotIn(self.w.act[key], in_menus, key)

    def test_first_start_opens_mesh_page(self):
        g.settings().remove("ui/ribbonPage")  # kayıtlı sekme yok: ilk açılış
        w2 = g.MainWindow()
        try:
            self.assertEqual(w2.ribbon.current_page().name, "ag")
        finally:
            w2.close()
            w2.deleteLater()

    def test_every_button_has_icon_or_axis_text(self):
        axis = {self.w.act["view" + n] for n in ("+X", "-X", "+Y", "-Y", "+Z", "-Z")}
        for act, buttons in self.rb.buttons.items():
            self.assertIn(act, self.w.act.values())
            for b in buttons:
                self.assertIs(b.defaultAction(), act)
                if act not in axis:
                    self.assertFalse(act.icon().isNull(), act.text())
                self.assertTrue(b.text().strip(), act.text())

    def test_main_commands_are_on_the_ribbon(self):
        on_ribbon = set(self.rb.actions())
        for key in ("new", "open", "save", "saveas", "browse", "import", "surface", "volume", "cancel", "report_mesh",
                    "task_update", "task_revert", "fit", "iso", "persp", "prefs", "hide", "isolate",
                    "showall", "hideface", "isolateface", "showfaces", "select", "box", "shortcuts", "about"):
            self.assertIn(self.w.act[key], on_ribbon, key)

    def test_label_survives_action_change(self):
        act = self.w.act["surface"]
        b = self.rb.button(act)
        self.assertEqual(b.text(), "Yüzey\nAğı")
        act.setEnabled(not act.isEnabled())  # ActionChanged: Qt düğme yazısını eylemin yazısına döndürür
        act.setToolTip("x")
        self.assertEqual(b.text(), "Yüzey\nAğı")
        self.assertEqual(b.isEnabled(), act.isEnabled())

    def test_button_triggers_action(self):
        hits = []
        act = self.w.act["shortcuts"]
        act.triggered.disconnect()
        act.triggered.connect(lambda *_: hits.append(1))
        self.rb.button(act).click()
        self.assertEqual(hits, [1])

    def test_collapse_and_state_roundtrip(self):
        self.w.show()
        self.assertFalse(self.rb.is_collapsed())
        self.rb.set_current_page("gorunum")
        self.rb.act_collapse.trigger()
        self.assertTrue(self.rb.is_collapsed())
        self.assertFalse(self.rb.stack.isVisible())
        self.rb._tab_clicked(1)  # daraltılmışken sekmeye tık: sayfa geçici açılır
        self.assertTrue(self.rb.stack.isVisible())
        self.rb._end_peek()
        self.assertFalse(self.rb.stack.isVisible())
        w2 = g.MainWindow()
        try:
            self.assertTrue(w2.ribbon.is_collapsed())
            self.assertEqual(w2.ribbon.current_page().name, "gorunum")
            w2.ribbon.set_collapsed(False)
            w2.ribbon.set_current_page("proje")
        finally:
            w2.close()
            w2.deleteLater()
        self.rb.set_collapsed(False)
        self.assertTrue(self.rb.stack.isVisible())

    def test_ribbon_icons_come_from_pack(self):
        u = _generator()
        for name in u.ICONS:
            self.assertIsNotNone(icons._pack_renderer(name), name)

    def test_display_controls_still_work(self):
        self.assertEqual(self.w.display_mode.count(), 3)
        self.w.act["wire"].setChecked(True)
        self.assertTrue(self.w.chk_wire.isChecked())
        self.w.act["wire"].setChecked(False)
        self.assertEqual(self.w.clip_slider.value(), 50)


if __name__ == "__main__":
    unittest.main()
