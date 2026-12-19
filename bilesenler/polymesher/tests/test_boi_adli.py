"""Adı BOI... olan katı akış hacmi değil etki gövdesidir (v33.9, pmgui/boi_auto.py ve polymesher_gui).

Arka uç katı adlarını yazar (`VOLUME <id> <V> name <ad>`); GUI içe aktarmada bu katılar için otomatik
`boiBody volume` girdisi ekler (boyut 0.5 x maxSize, en az minSize; kullanıcı ayarlar), yüzlerini bölgelerden ve
periyodik çiftlerden çıkarır, seçtirmez; son akış katısını asla işaretlemez.  Veri: tests/data/boi_adli (akis_boi.step
ve gerçek arka ucun --tessellate çıktısı / cad.vtk'si).  Pencere testleri X ekranı ya da QT_QPA_PLATFORM=offscreen ister."""
import os
import shutil
import sys
import tempfile
import unittest

REPO = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, REPO)

from pmgui import boi_auto  # noqa: E402

try:
    if not (os.environ.get("DISPLAY") or os.environ.get("QT_QPA_PLATFORM") == "offscreen"):
        raise ImportError("no X display")
    os.environ.setdefault("POLYMESHER_SETTINGS_DIR", tempfile.mkdtemp(prefix="pm_boiadli_settings_"))
    from PyQt5 import QtWidgets
    import polymesher_gui as g
    HAVE_GUI = True
except Exception:  # noqa: BLE001
    HAVE_GUI = False

DATA = os.path.join(REPO, "tests", "data", "boi_adli")
TESS = open(os.path.join(DATA, "akis_boi_tessellate.txt"), encoding="utf-8").read()


class TestBoiAuto(unittest.TestCase):
    def test_name_rule(self):
        for n in ("BOI", "BOI_FlameTube", "boi-swirler", "Boi 2", " BOI_x "):
            self.assertTrue(boi_auto.is_boi_name(n), n)
        for n in ("", None, "BOIler", "CC", "my_BOI", "BO", "Akis"):
            self.assertFalse(boi_auto.is_boi_name(n), n)

    def test_parse(self):
        names = boi_auto.parse_volume_names(TESS.splitlines() + ["volume 3  V=6597.34  name BOI Swirler"])
        self.assertEqual(names, {1: "Akis", 2: "BOI_Kutu", 3: "BOI Swirler"})
        self.assertEqual(boi_auto.parse_volume_names(["VOLUME 1 160", "volume 2  V=3"]), {})
        fv = boi_auto.parse_facevol_all(TESS.splitlines() + ["FACEVOL 13 1 2"])
        self.assertEqual(fv[7], [2])
        self.assertEqual(boi_auto.boi_faces(fv, {2}), set(range(7, 13)))  # 13 is shared with the fluid: kept
        self.assertEqual(boi_auto.boi_faces(fv, set()), set())

    def test_default_size(self):
        self.assertEqual(boi_auto.default_size(4, 0.5), 2.0)
        self.assertEqual(boi_auto.default_size(0.6, 0.5), 0.5)  # floor: minSize
        self.assertEqual(boi_auto.default_size(0, 0.5), 0.5)

    def test_auto_volumes_never_take_the_last_fluid(self):
        names = {1: "CC", 2: "BOI_FlameTube", 3: "BOI_Swirler"}
        self.assertEqual(boi_auto.auto_boi_volumes(names, [1, 2, 3]), ([2, 3], ""))
        self.assertEqual(boi_auto.auto_boi_volumes(names, [1, 2, 3], {2}), ([3], ""))
        self.assertEqual(boi_auto.auto_boi_volumes({1: "BOI_a"}, [1]), ([], ""))  # single solid: never
        add, note = boi_auto.auto_boi_volumes({1: "BOI_a", 2: "BOI_b"}, [1, 2])
        self.assertEqual(add, [])
        self.assertIn("akış katısı kalmazdı", note)
        add, note = boi_auto.auto_boi_volumes({1: "CC", 2: "BOI_b"}, [1, 2], {1})  # the fluid is already a BOI
        self.assertEqual(add, [])
        self.assertTrue(note)

    def test_strip(self):
        zones = [{"name": "periodic_1", "type": "patch", "faces": [5, 229]}, {"name": "x", "type": "wall", "faces": [230]},
                 {"name": "y", "type": "wall", "faces": [1]}]
        out, removed = boi_auto.strip_faces(zones, {229, 230})
        self.assertEqual(out, [{"name": "periodic_1", "type": "patch", "faces": [5]}, zones[2]])
        self.assertEqual(removed, {"periodic_1": [229], "x": [230]})
        self.assertEqual(zones[0]["faces"], [5, 229])  # input untouched
        p, r = boi_auto.strip_patch_faces([("a", "wall", []), ("b", "wall", [1, 9]), ("c", "wall", [9])], {9})
        self.assertEqual(p, [("a", "wall", []), ("b", "wall", [1])])
        self.assertEqual(r, {"b": [9], "c": [9]})

    def test_entries_and_text(self):
        e, note = boi_auto.auto_boi_entries({1: "CC", 2: "BOI_FlameTube"}, [1, 2], (), 1.0, 0.1)
        self.assertEqual(note, "")
        self.assertEqual(e, [{"kind": "boi", "source": "volume", "body": 2, "size": 0.5, "name": "BOI_FlameTube",
                              "auto": True}])
        self.assertEqual(boi_auto.cfg_line(e[0]), "boiBody volume 2 0.5")
        self.assertIn("otomatik", boi_auto.describe(e))


@unittest.skipUnless(HAVE_GUI, "needs PyQt5, vtk and an X display (or QT_QPA_PLATFORM=offscreen)")
class TestGuiAutoBoi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="pm_boiadli_")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        w = g.MainWindow()
        w.errs, w.logs = [], []
        w._error = lambda m, *a, **k: w.errs.append(m)
        log = w.log
        w.log = lambda m, *a, **k: (w.logs.append(m), log(m, *a, **k))
        w._close_without_asking = True
        w.viewer.render = lambda *a, **k: None  # no OpenGL frame (offscreen); a pending frame would outlive the window
        w.viewer._render_timer.stop()
        self.addCleanup(self._close, w)
        self.w = w

    def _close(self, w):
        w.viewer._render_timer.stop()
        w.close()
        w.deleteLater()
        QtWidgets.QApplication.processEvents()

    def imp(self, keep_setup=False, out=TESS):
        """_import_done with the real backend output of tests/data/boi_adli/akis_boi.step (no backend run)."""
        w = self.w
        wd = os.path.join(self.tmp, "gui")
        os.makedirs(wd, exist_ok=True)
        shutil.copyfile(os.path.join(DATA, "akis_boi.step"), os.path.join(wd, "geometry.step"))
        shutil.copyfile(os.path.join(DATA, "akis_boi_cad.vtk"), os.path.join(wd, "cad.vtk"))
        w.state["geometry"] = os.path.join(DATA, "akis_boi.step")
        w.state["workdir"] = wd
        w._import_args = (keep_setup, {}, [])
        w._import_done(True, out + "\nRESULT: geometry imported, 12 faces, 2 solids\n")
        return w

    def cfg(self):
        return self.w._cfg_lines(False, False)

    def test_new_geometry_marks_the_boi_solid(self):
        w = self.imp()
        auto = [l for l in w.state["local"] if l.get("auto")]
        self.assertEqual(len(auto), 1)
        e = auto[0]
        self.assertEqual((e["kind"], e["source"], e["body"], e["name"]), ("boi", "volume", 2, "BOI_Kutu"))
        self.assertAlmostEqual(e["size"], max(0.5 * w.sp_max.value(), w.sp_min.value()))
        self.assertEqual(w.boi_volume_ids(), {2})
        self.assertEqual(w.boi_faces(), set(range(7, 13)))
        self.assertEqual(w.unassigned_faces(), [1, 2, 3, 4, 5, 6])  # only the flow solid's faces are boundaries
        cfg = self.cfg()
        self.assertIn(f"boiBody volume 2 {e['size']:g}", cfg)
        self.assertFalse(any(l.startswith("patch") and any(f in l.split() for f in map(str, range(7, 13))) for l in cfg))
        # name in the body selector, list text and hint; the log says it is an automatic default
        items = [w.cb_loc_body.itemText(i) for i in range(w.cb_loc_body.count())]
        self.assertEqual(items, ["1  Akis", "2  BOI_Kutu"])
        self.assertIn("BOI_Kutu", w.lst_loc.item(0).text())
        self.assertIn("otomatik", w.lst_loc.item(0).text())
        self.assertIn("otomatik", w.lbl_boi_hint.text())
        self.assertTrue(any("BOI_Kutu" in m and "otomatik" in m for m in w.logs))
        # BOI faces are not picked and not assigned
        w._picked(8, False)
        self.assertEqual(w.selection, [])
        w.selection = [8, 1]
        w.assign_selection("inlet", "inlet")
        self.assertEqual([z["faces"] for z in w.state["zones"] if z["name"] == "inlet"], [[1]])

    def test_body_selector_adds_by_id(self):
        w = self.imp()
        w.state["local"] = []
        w.cb_loc_kind.setCurrentIndex(2)
        w.cb_boi_src.setCurrentIndex(w.cb_boi_src.findData("volume"))
        w.cb_loc_body.setCurrentIndex(1)
        w.sp_loc_size.setValue(0.3)
        w.add_local()
        self.assertEqual(w.errs, [])
        self.assertEqual([(l["body"], l["size"]) for l in w.state["local"]], [(2, 0.3)])

    def test_reimport_strips_boi_faces_from_zones_and_periodics(self):
        """The user's case: an old project with no BOI entry whose periodic zones hold faces of the BOI solid."""
        w = self.w
        w.state["zones"] = [{"name": "periodic_1", "type": "patch", "faces": [3, 9]},
                            {"name": "periodic_2", "type": "patch", "faces": [4, 10]},
                            {"name": "boi_only", "type": "wall", "faces": [11]},
                            {"name": "boi_only2", "type": "wall", "faces": [12]}]
        w.state["periodics"] = [{"a": "periodic_1", "b": "periodic_2", "kind": "translational", "shift": [0, 4, 0]},
                                {"a": "boi_only", "b": "boi_only2", "kind": "translational", "shift": [0, 2, 0]}]
        self.imp(keep_setup=True)
        self.assertEqual({z["name"]: z["faces"] for z in w.state["zones"]}, {"periodic_1": [3], "periodic_2": [4]})
        self.assertEqual([(p["a"], p["b"]) for p in w.state["periodics"]], [("periodic_1", "periodic_2")])
        self.assertTrue(any("periodic_1: 9" in m and "boi_only: 11" in m for m in w.logs))
        cfg = self.cfg()
        self.assertIn("patch periodic_1 type patch faces 3", cfg)
        self.assertIn("patch periodic_2 type patch faces 4", cfg)
        self.assertTrue(any(l.startswith("boiBody volume 2 ") for l in cfg))

    def test_existing_boi_entry_is_kept(self):
        w = self.w
        w.state["local"] = [{"kind": "boi", "source": "volume", "body": 2, "size": 0.3}]
        self.imp(keep_setup=True)
        self.assertEqual(w.state["local"], [{"kind": "boi", "source": "volume", "body": 2, "size": 0.3}])

    def test_all_solids_named_boi_marks_none(self):
        w = self.imp(out=TESS.replace("name Akis", "name BOI_Akis"))
        self.assertEqual(w.state["local"], [])
        self.assertTrue(any(m.startswith("UYARI") and "akış katısı kalmazdı" in m for m in w.logs))

    def test_old_backend_without_names_reads_the_step_text(self):
        # a v33.9-before exe prints no solid names: the names come from the STEP text (same count, file order)
        out = "\n".join(l.split(" name ")[0] if l.startswith("VOLUME") else l for l in TESS.splitlines())
        w = self.imp(out=out)
        self.assertEqual(w.volume_names, {1: "Akis", 2: "BOI_Kutu"})
        self.assertEqual([(l["body"], l.get("auto")) for l in w.state["local"]], [(2, True)])
        self.assertEqual([w.cb_loc_body.itemText(i) for i in range(w.cb_loc_body.count())], ["1  Akis", "2  BOI_Kutu"])
        self.assertTrue(any("STEP dosyasından" in m for m in w.logs))

    def test_old_backend_and_unnamed_step_changes_nothing(self):
        out = "\n".join(l.split(" name ")[0] if l.startswith("VOLUME") else l for l in TESS.splitlines())
        plain = os.path.join(self.tmp, "adsiz.step")
        with open(os.path.join(DATA, "akis_boi.step"), encoding="latin-1") as f:
            txt = f.read().replace("'BOI_Kutu'", "''").replace("'Akis'", "''")
        with open(plain, "w", encoding="latin-1") as f:
            f.write(txt)
        w = self.w
        wd = os.path.join(self.tmp, "gui")
        os.makedirs(wd, exist_ok=True)
        shutil.copyfile(plain, os.path.join(wd, "geometry.step"))
        shutil.copyfile(os.path.join(DATA, "akis_boi_cad.vtk"), os.path.join(wd, "cad.vtk"))
        w.state["geometry"], w.state["workdir"] = plain, wd
        w._import_args = (False, {}, [])
        w._import_done(True, out + "\nRESULT: geometry imported, 12 faces, 2 solids\n")
        self.assertEqual(w.state["local"], [])
        self.assertEqual(w.volume_names, {})
        self.assertEqual([w.cb_loc_body.itemText(i) for i in range(w.cb_loc_body.count())], ["1", "2"])


if __name__ == "__main__":
    unittest.main()
