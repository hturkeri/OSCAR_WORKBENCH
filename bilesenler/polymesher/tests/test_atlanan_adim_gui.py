"""Atlanan adım yarım görünmez: ayar görevleri (bölgeler, periyodik çiftler, yerel boyutlar, sınır tabakası) iş
akışı ağacında "işlem bekliyor" olarak değil, projede ne tanımlıysa onunla gösterilir; tanım yoksa "kullanılmıyor".
Panelin durum satırı, "Atla / Sonraki" düğmesi ve girdi görevlerinde "Güncelle" komutu.
X ekranı ister (xvfb-run -a python3 -m pytest tests/test_atlanan_adim_gui.py)."""
import os
import sys
import tempfile
import unittest

REPO = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, REPO)
try:
    if not os.environ.get("DISPLAY"):
        raise ImportError("no X display")
    os.environ.setdefault("POLYMESHER_SETTINGS_DIR", tempfile.mkdtemp(prefix="pm_atlanan_settings_"))
    from PyQt5 import QtWidgets
    import polymesher_gui as g
    from pmgui.workflow import (T_LAYERS, T_LOCAL, T_PERIODIC, T_SURFACE, T_VOLUME, T_ZONES,
                                UNUSED_TEXT)
    from tests.test_yerlesim_gui import load_box
    HAVE_GUI = True
except Exception:  # noqa: BLE001
    HAVE_GUI = False

FACE_SIZE = {"kind": "face", "size": 0.05, "zone": "walls", "body": 1, "box": [0, 0, 0, 1, 1, 1]}


@unittest.skipUnless(HAVE_GUI, "needs PyQt5, vtk and an X display")
class TestSkippedStep(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.w = g.MainWindow()
        self.errors = []
        self.w._error = lambda text: self.errors.append(text)
        load_box(self.w)

    def tearDown(self):
        self.w._close_without_asking = True
        self.w.close()
        self.w.deleteLater()

    def text(self, task):
        return self.w.task_list.item(task).text(1)

    def test_unused_steps_are_not_pending(self):
        w = self.w
        for t in (T_PERIODIC, T_LOCAL):
            self.assertEqual(self.text(t), UNUSED_TEXT)
            self.assertEqual(w._step_state(t)[0], False)
            self.assertIn("isteğe bağlı", w.task_list.item(t).toolTip(0))
        self.assertEqual(self.text(T_ZONES), "Varsayılan")
        # stored and displayed status keys are unchanged (Workbench link, live MCP)
        self.assertEqual(w.status[T_LOCAL], "todo")
        self.assertEqual(w.display_status(T_LOCAL), "pending")
        self.assertEqual(w.task_list.status_of(T_LOCAL), "pending")

    def test_same_look_after_meshing(self):
        w = self.w
        for t in (T_SURFACE, T_VOLUME):
            w.status[t] = "done"
        w._refresh_tasks()
        self.assertEqual(self.text(T_PERIODIC), UNUSED_TEXT)
        self.assertEqual(self.text(T_SURFACE), "Tamam")

    def test_entry_counts(self):
        w = self.w
        w.add_local(dict(FACE_SIZE))
        self.assertEqual(self.text(T_LOCAL), "1 boyut")
        self.assertFalse(w.lst_loc.isHidden())
        w.lst_loc.setCurrentRow(0)
        w._remove_from("local", w.lst_loc)
        self.assertEqual(self.text(T_LOCAL), UNUSED_TEXT)  # was "Tamam" with no entry left
        self.assertTrue(w.lst_loc.isHidden())

    def test_layers_follow_the_switch(self):
        w = self.w
        w.grp_layers.setChecked(True)
        w._collect_widgets()
        w._refresh_tasks()
        self.assertEqual(self.text(T_LAYERS), f"{w.state['layers']['n']} katman")
        w.grp_layers.setChecked(False)
        w._collect_widgets()
        w._refresh_tasks()
        self.assertEqual(self.text(T_LAYERS), "Kapalı")

    def test_state_line_and_next_button(self):
        w = self.w
        self.assertIn("atlayın", w._step_notes[T_LOCAL].text())
        self.assertEqual(w._next_buttons[T_LOCAL].text(), "Atla ›")
        self.assertEqual(w._next_buttons[T_SURFACE].text(), "Sonraki ›")
        self.assertNotIn(T_VOLUME, w._next_buttons)
        w.add_local(dict(FACE_SIZE))
        self.assertEqual(w._next_buttons[T_LOCAL].text(), "Sonraki ›")
        self.assertIn("1 yerel boyut", w._step_notes[T_LOCAL].text())
        w.task_list.setCurrentRow(T_PERIODIC)
        w._next_buttons[T_PERIODIC].click()
        self.assertEqual(w.current_task(), T_LOCAL)

    def test_update_does_not_duplicate_entries(self):
        w = self.w
        w.add_local(dict(FACE_SIZE))
        w.task_list.setCurrentRow(T_LOCAL)
        self.assertFalse(w.act["task_update"].isEnabled())
        w.update_task(T_LOCAL)
        self.assertEqual(len(w.state["local"]), 1)

    def test_blocked_without_geometry(self):
        w2 = g.MainWindow()
        try:
            self.assertEqual(w2.display_status(T_LOCAL), "blocked")
            self.assertEqual(w2.task_list.item(T_LOCAL).text(1), "Engelli")
        finally:
            w2._close_without_asking = True
            w2.close()
            w2.deleteLater()

    def test_cancel_shown_only_while_running(self):
        w = self.w
        w.show()
        w._apply_rules()
        self.assertFalse(w.btn_cancel_sb.isVisible())
        self.assertFalse(w.progress.isVisible())


if __name__ == "__main__":
    unittest.main()
