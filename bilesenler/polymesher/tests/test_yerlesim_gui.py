"""Pencere yerleşimi (referans ağ üretici düzeni): grafik alanı araç şeritleri ve veri sekmeleri, iş akışı ağacı
kökü ve görev komutları (güncelle / buraya kadar güncelle / geri al ve düzenle), gruplu Ağaç sekmesi, panel
görünürlüğü.  X ekranı ister (xvfb-run -a python3 -m pytest tests/test_yerlesim_gui.py)."""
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
    os.environ.setdefault("POLYMESHER_SETTINGS_DIR", tempfile.mkdtemp(prefix="pm_yerlesim_settings_"))
    from PyQt5 import QtCore, QtWidgets
    from PyQt5.QtCore import Qt
    import polymesher_gui as g
    from pmgui import rules
    from pmgui.workflow import T_IMPORT, T_LAYERS, T_SURFACE, T_VOLUME, T_ZONES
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


def load_box(w):
    w.cad = box_cad()
    w.faces = {t: {"type": "Plane", "area": 1.0, "com": (0.5, 0.5, 0.5), "label": str(t)} for t in range(1, 7)}
    w.volumes = [(1, 1.0)]
    w.bbox = (0, 0, 0, 1, 1, 1)
    w.status[T_IMPORT] = "done"
    w._refresh_lists()
    w._refresh_tasks()
    w._redraw()


@unittest.skipUnless(HAVE_GUI, "needs PyQt5, vtk and an X display")
class _Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.w = g.MainWindow()
        self.errors = []  # a modal error box would block the test: record the text instead
        self.w._error = lambda text: self.errors.append(text)

    def tearDown(self):
        self.w._close_without_asking = True
        self.w.close()
        self.w.deleteLater()


class TestViewStrips(_Base):
    def test_strips_use_window_actions(self):
        w = self.w
        strip = w.strip_top  # one horizontal bar above the 3D view holds the former left / right / bottom tools
        self.assertEqual(strip.orientation, QtCore.Qt.Horizontal)
        self.assertEqual(len(w.findChildren(type(strip))), 1)
        lay = strip.parentWidget().layout()
        self.assertLess(lay.indexOf(strip), lay.indexOf(w.viewer))
        for key in ("select", "box", "fit", "iso", "view+X", "view-Z", "prev", "next", "persp", "axes", "edges", "wire",
                    "transp", "clip", "hide", "isolate", "showall", "screenshot", "clear_sel", "hideface", "isolateface",
                    "showfaces"):
            self.assertIn(w.act[key], strip.buttons, key)
            self.assertIs(strip.buttons[w.act[key]].defaultAction(), w.act[key])
        self.assertEqual(w.strip_left.buttons[w.act["view+X"]].text(), "+X")

    def test_strip_button_follows_rule(self):
        w = self.w
        b = w.strip_left.buttons[w.act["fit"]]
        self.assertFalse(b.isEnabled())  # no model
        self.assertIn("Kullanılamıyor", b.toolTip())
        load_box(w)
        self.assertTrue(b.isEnabled())

    def test_view_tabs_follow_display_mode(self):
        w = self.w
        self.assertEqual([w.view_tabs.tabText(i) for i in range(w.view_tabs.count())],
                         ["Geometri", "Yüzey ağı", "Hacim ağı"])
        w.view_tabs.setCurrentIndex(2)
        self.assertEqual(w.display_mode.currentIndex(), 2)
        w.display_mode.setCurrentIndex(1)
        self.assertEqual(w.view_tabs.currentIndex(), 1)

    def test_clip_action_and_box_are_one(self):
        w = self.w
        w.act["clip"].setChecked(True)
        self.assertTrue(w.clip_box.isChecked())
        w.clip_box.setChecked(False)
        self.assertFalse(w.act["clip"].isChecked())
        self.assertFalse(w.act["clip"].isEnabled())  # no volume mesh

    def test_selection_readout(self):
        w = self.w
        load_box(w)
        self.assertEqual(w.lbl_sel_info.text(), "Seçim: yok")
        w._picked(2, False)
        self.assertIn("1 yüz", w.lbl_sel_info.text())
        self.assertIn(g.DEFAULT_ZONE, w.lbl_sel_info.text())


class TestPanels(_Base):
    def test_toggle_and_reset(self):
        w = self.w
        w.show()
        w.act["panel_left"].setChecked(False)
        w.act["panel_console"].setChecked(False)
        self.assertFalse(w.left_tabs.isVisible())
        self.assertFalse(w.console.isVisible())
        w.act["reset_layout"].trigger()
        self.assertTrue(w.left_tabs.isVisible())
        self.assertTrue(w.console.isVisible())
        self.assertTrue(w.act["panel_left"].isChecked())

    def test_state_roundtrip(self):
        w = self.w
        w.act["panel_console"].setChecked(False)
        w.save_ui_state()
        w2 = g.MainWindow()
        try:
            self.assertFalse(w2.act["panel_console"].isChecked())
            self.assertTrue(w2.act["panel_left"].isChecked())
            w2.act["panel_console"].setChecked(True)
            w2.save_ui_state()
        finally:
            w2.close()
            w2.deleteLater()


class TestWorkflowTree(_Base):
    def test_root_and_list_api(self):
        t = self.w.task_list
        self.assertEqual(t.topLevelItemCount(), 1)
        self.assertEqual(t.root.text(0), "İş Akışı")
        self.assertEqual(t.count(), 7)
        t.setCurrentRow(4)
        self.assertEqual(t.currentRow(), 4)
        self.assertEqual(self.w.stack.currentIndex(), 4)
        t.root.setExpanded(False)
        t.setCurrentRow(2)  # going to a task opens the root again
        self.assertTrue(t.root.isExpanded())
        self.assertEqual(t.currentRow(), 2)

    def test_task_menu_actions(self):
        w = self.w
        keys = [k for k in ("task_update", "task_update_to", "task_revert", "cancel")]
        acts = [a for a in w._task_menu().actions() if not a.isSeparator()]
        self.assertEqual(acts, [w.act[k] for k in keys])
        seen = []
        w.task_list.taskMenuRequested.disconnect()
        w.task_list.taskMenuRequested.connect(lambda t, pos: seen.append(t))
        it = w.task_list.item(T_SURFACE)
        w.task_list._menu_requested(w.task_list.visualItemRect(it).center())
        self.assertEqual(seen, [T_SURFACE])
        self.assertEqual(w.task_list.currentRow(), T_SURFACE)

    def test_update_rule_follows_selected_task(self):
        w = self.w
        w.task_list.setCurrentRow(T_SURFACE)
        self.assertEqual(w.rule_table()["task.update"], w.rule_table()["surface.run"])
        self.assertFalse(w.act["task_update"].isEnabled())
        self.assertIn(rules.GEO, w.act["task_update"].toolTip())
        w.task_list.setCurrentRow(T_LAYERS)
        self.assertEqual(w.rule_table()["task.update"], w.rule_table()["layers.apply"])

    def test_update_runs_the_task_action(self):
        w = self.w
        load_box(w)
        w.task_list.setCurrentRow(T_LAYERS)
        self.assertTrue(w.act["task_update"].isEnabled())
        w.act["task_update"].trigger()
        self.assertEqual(w.status[T_LAYERS], "done")

    def test_revert_and_edit(self):
        w = self.w
        load_box(w)
        w.task_list.setCurrentRow(T_LAYERS)
        self.assertFalse(w.act["task_revert"].isEnabled())
        w.apply_layers()
        w.status[T_VOLUME] = "done"
        w._refresh_tasks()
        self.assertTrue(w.act["task_revert"].isEnabled())
        rev = w._rev[T_VOLUME]
        w.act["task_revert"].trigger()
        self.assertEqual(w.status[T_LAYERS], "todo")
        self.assertEqual(w.status[T_VOLUME], "stale")  # depends on the layers
        self.assertGreater(w._rev[T_VOLUME], rev)
        self.assertEqual(w.display_status(T_LAYERS), "pending")
        self.assertFalse(w.act["task_revert"].isEnabled())
        w.task_list.setCurrentRow(T_IMPORT)  # geometry is re-imported, not reverted
        self.assertFalse(w.act["task_revert"].isEnabled())

    def test_update_to_chain(self):
        w = self.w
        load_box(w)
        self.assertEqual(w._chain_for(T_VOLUME), [T_SURFACE, T_VOLUME])
        self.assertEqual(w._chain_for(T_ZONES), [])
        w.status[T_SURFACE] = "done"
        self.assertEqual(w._chain_for(T_VOLUME), [T_VOLUME])
        w.status[T_SURFACE] = "stale"
        ran = []
        w.generate_surface = lambda: (ran.append("s"), w.status.__setitem__(T_SURFACE, "done"))
        w.generate_volume = lambda: (ran.append("v"), w.status.__setitem__(T_VOLUME, "done"))
        w.backend = sys.executable  # an existing file: the backend rule passes
        w.task_list.setCurrentRow(T_VOLUME)
        self.assertIn("boyut", w.rule_table()["task.update_to"][1])  # sizes are not set yet
        w.sp_min.setValue(0.1)
        w.sp_max.setValue(1.0)
        w.status[T_SURFACE] = "stale"  # (editing the sizes keeps it stale)
        self.assertTrue(w.rule_table()["task.update_to"][0], w.rule_table()["task.update_to"][1])
        w.update_to_task()
        self.assertEqual(ran, ["s", "v"])
        self.assertEqual(w._chain, [])
        self.assertFalse(w.rule_table()["task.update_to"][0])  # everything up to date

    def test_chain_stops_after_failure(self):
        w = self.w
        load_box(w)
        w._chain = [T_VOLUME]
        w.status[T_SURFACE] = "failed"
        w._chain_job_ended({"task": T_SURFACE}, False)
        self.assertEqual(w._chain, [])


class TestOutline(_Base):
    def setUp(self):
        super().setUp()
        w = self.w
        load_box(w)
        w.selection = [1]
        w.assign_selection("giris", "inlet")
        w.selection = [2]
        w.assign_selection("cikis", "outlet")
        w.selection = [3, 4]
        w.assign_selection("govde", "wall")

    def groups(self):
        ol = self.w.outline
        return [ol.topLevelItem(i) for i in range(ol.topLevelItemCount())]

    def zone_item(self, name):
        return next(it for it in self.w._outline_zone_items() if it.text(0) == name)

    def test_grouped_tree(self):
        w = self.w
        geo, zones, mesh = self.groups()
        self.assertEqual(geo.text(0), "Geometri")
        self.assertEqual(geo.child(0).text(2), "6 yüz")
        self.assertTrue(zones.text(0).startswith("Sınır Bölgeleri"))
        types = [zones.child(i).data(0, Qt.UserRole)[1] for i in range(zones.childCount())]
        self.assertEqual(types, ["inlet", "outlet", "wall"])
        self.assertEqual(sorted(w._outline_zone_names()), sorted(["giris", "cikis", "govde", g.DEFAULT_ZONE]))
        wall = zones.child(2)
        self.assertEqual({wall.child(i).text(0) for i in range(wall.childCount())}, {"govde", g.DEFAULT_ZONE})
        self.assertEqual(self.zone_item("govde").childCount(), 2)  # its faces
        self.assertEqual([mesh.child(i).text(0) for i in range(mesh.childCount())], ["Yüzey ağı", "Hacim ağı"])
        self.assertEqual(mesh.child(1).text(1), "henüz yok")

    def test_visibility_through_checkboxes(self):
        w = self.w
        n0 = w.viewer.n_cells()
        w._set_hidden({"govde"})
        self.assertEqual(w._hidden_zone_names(), {"govde"})
        self.assertEqual(self.zone_item("govde").checkState(0), Qt.Unchecked)
        self.assertEqual(w.viewer.n_cells(), n0 - 4)
        w._refresh_lists()  # a rebuild keeps what is hidden
        self.assertEqual(w._hidden_zone_names(), {"govde"})
        w.outline.setCurrentItem(self.zone_item("giris"))
        w.selection = []
        w.act["isolate"].trigger()
        self.assertEqual(w._hidden_zone_names(), {"cikis", "govde", g.DEFAULT_ZONE})
        w.act["showall"].trigger()
        self.assertEqual(w._hidden_zone_names(), set())

    def test_click_selects_faces_and_data_rows_switch_view(self):
        w = self.w
        w._outline_clicked(self.zone_item("govde"), 0)
        self.assertEqual(sorted(w.selection), [3, 4])
        _geo, zones, mesh = self.groups()
        w._outline_clicked(zones.child(2), 0)  # wall type group: all its zones
        self.assertEqual(sorted(w.selection), [3, 4, 5, 6])
        w._outline_clicked(mesh.child(1), 0)
        self.assertEqual(w.display_mode.currentIndex(), 2)
        w._outline_clicked(self.groups()[0], 0)
        self.assertEqual(w.display_mode.currentIndex(), 0)

    def test_set_type_rename_delete(self):
        w = self.w
        w.state["layers"]["zones"] = ["govde"]
        w._refresh_lists()
        w.set_zone_type("giris", "wall")
        self.assertEqual(next(z for z in w.state["zones"] if z["name"] == "giris")["type"], "wall")
        w._set_hidden({"govde"})
        w.rename_zone("govde", "dis duvar")
        names = [z["name"] for z in w.state["zones"]]
        self.assertIn("dis_duvar", names)
        self.assertNotIn("govde", names)
        self.assertEqual(w.state["layers"]["zones"], ["dis_duvar"])
        self.assertEqual(w._hidden_zone_names(), {"dis_duvar"})
        w.delete_zone("dis_duvar")
        self.assertNotIn("dis_duvar", [z["name"] for z in w.state["zones"]])
        self.assertIn(3, w.unassigned_faces())


if __name__ == "__main__":
    unittest.main()
