"""Tanı çıktılarının arayüz tarafı: pmgui.tani (Qt yok), 'Kötü hücreler (tanı)' paneli ve kümenin 3B görünümde
gösterilmesi; iki cfg anahtarının (diagSets, diagFields) ipucu / bağımlılık kuralı.

GUI testleri bir X ekranı ya da QT_QPA_PLATFORM=offscreen ister (yoksa atlanır):
  QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_tani_gui.py
Gerçek koşu testi ayrıca PM_BACKEND ister (polyMesher ikilisi; yoksa atlanır):
  PM_BACKEND=/yol/polyMesher LD_LIBRARY_PATH=<gmsh>/lib QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_tani_gui.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import numpy as np

REPO = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, REPO)

from pmgui import rev_deps, run_settings, tani  # noqa: E402

try:
    if not (os.environ.get("DISPLAY") or os.environ.get("QT_QPA_PLATFORM") == "offscreen"):
        raise ImportError("no X display")
    os.environ.setdefault("POLYMESHER_SETTINGS_DIR", tempfile.mkdtemp(prefix="pm_tani_settings_"))
    from PyQt5 import QtWidgets
    import polymesher_gui as g
    HAVE_GUI = True
except Exception:  # noqa: BLE001
    HAVE_GUI = False

IKILI = os.environ.get("PM_BACKEND") or ""
KAMA = os.path.join(REPO, "run", "accept", "keskin_kama")

HEAD = "FoamFile\n{{\n    version 2.0;\n    format ascii;\n    class {cls};\n    object {obj};\n}}\n"


def hex_row_case(case, n=4):
    """n birim küpün x boyunca dizildiği ASCII polyMesh: n hücre, (n - 1) iç yüz + 2 uç + 4n yan sınır yüzü."""
    d = os.path.join(case, "constant", "polyMesh")
    os.makedirs(d)
    pts = [(i, j, k) for i in range(n + 1) for j in (0, 1) for k in (0, 1)]   # nokta = 4 i + 2 j + k

    def p(i, j, k):
        return 4 * i + 2 * j + k

    def ring(i):
        return (p(i, 0, 0), p(i, 1, 0), p(i, 1, 1), p(i, 0, 1))

    faces, owner, neigh = [], [], []
    for i in range(1, n):                                                       # iç yüzler: hücre i-1 | i
        faces.append(ring(i)); owner.append(i - 1); neigh.append(i)
    faces.append(ring(0)[::-1]); owner.append(0)
    faces.append(ring(n)); owner.append(n - 1)
    for i in range(n):
        for a, b in (((0, 0), (0, 1)), ((0, 1), (1, 1)), ((1, 1), (1, 0)), ((1, 0), (0, 0))):
            faces.append((p(i, *a), p(i + 1, *a), p(i + 1, *b), p(i, *b))); owner.append(i)

    def lst(rows):
        return f"{len(rows)}\n(\n" + "\n".join(rows) + "\n)\n"

    with open(os.path.join(d, "points"), "w") as f:
        f.write(HEAD.format(cls="vectorField", obj="points") + lst([f"({x} {y} {z})" for x, y, z in pts]))
    with open(os.path.join(d, "faces"), "w") as f:
        f.write(HEAD.format(cls="faceList", obj="faces") + lst(["4(" + " ".join(map(str, q)) + ")" for q in faces]))
    with open(os.path.join(d, "owner"), "w") as f:
        f.write(HEAD.format(cls="labelList", obj="owner") + lst([str(x) for x in owner]))
    with open(os.path.join(d, "neighbour"), "w") as f:
        f.write(HEAD.format(cls="labelList", obj="neighbour") + lst([str(x) for x in neigh]))
    with open(os.path.join(d, "boundary"), "w") as f:
        f.write(HEAD.format(cls="polyBoundaryMesh", obj="boundary") +
                f"1\n(\n    walls\n    {{\n        type wall;\n        nFaces {len(faces) - (n - 1)};\n"
                f"        startFace {n - 1};\n    }}\n)\n")
    return d, len(faces)


def write_set(pm_dir, name, cls, ids):
    os.makedirs(os.path.join(pm_dir, "sets"), exist_ok=True)
    with open(os.path.join(pm_dir, "sets", name), "w") as f:
        f.write("FoamFile\n{\n    version     2.0;\n    format      ascii;\n    class       " + cls + ";\n"
                '    note        "polyMesher tani";\n    location    "constant/polyMesh/sets";\n    object      '
                + name + ";\n}\n\n" + f"{len(ids)}\n(\n" + "\n".join(map(str, ids)) + "\n)\n")


def tani_json(n_cells, n_faces):
    """Küçük ağ için elle yazılmış, şemaya uygun tanı özeti (test verisi)."""
    def cell(i, val, tur, kat, sut):
        return {"hucre": i, "merkez": [i + 0.5, 0.5, 0.5], "deger": val, "nonortho_derece": 70.0 * val,
                "carpiklik": 0.5, "oq": 0.2, "tur": tur, "katman": kat, "sutun": sut}
    return {
        "schema": "polymesher-tani/1", "yazan": "polyMesher tani", "kip": "on",
        "sinirlar": {"maxNonOrtho": 70, "maxSkewness": 4, "oq_esik": 0.1},
        "sayilar": {"hucre": n_cells, "yuz": n_faces, "ic_yuz": n_cells - 1, "kotuHucreler": 2, "nonOrthoHucreler": 2,
                    "carpikHucreler": 0, "gecersizHucreler": 0, "dusukOQHucreler": 0, "nonOrthoYuzler": 1,
                    "carpikYuzler": 0, "gecersizYuzler": 0},
        "kumeler": [
            {"ad": "kotuHucreler", "tur": "cellSet", "dosya": "constant/polyMesh/sets/kotuHucreler", "sayi": 2,
             "tur_sayilari": {"katman": 1, "gecis": 1, "cekirdek": 0},
             "kutu": {"min": [1, 0, 0], "max": [3, 1, 1]},
             "en_kotu": [cell(2, 1.25, "katman", 3, 17), cell(1, 1.1, "gecis", 0, -1)]},
            {"ad": "nonOrthoYuzler", "tur": "faceSet", "dosya": "constant/polyMesh/sets/nonOrthoYuzler", "sayi": 1,
             "tur_sayilari": {"katman": 0, "gecis": 1, "cekirdek": 0, "sinir": 0},
             "kutu": {"min": [2, 0, 0], "max": [2, 1, 1]},
             "en_kotu": [{"yuz": 1, "merkez": [2, 0.5, 0.5], "deger": 87.5, "tur": "gecis", "sahip": 1, "komsu": 2}]},
        ],
    }


def make_case(root, with_json=True, n=4):
    case = os.path.join(root, "vaka")
    pm, n_faces = hex_row_case(case, n)
    write_set(pm, "kotuHucreler", "cellSet", [1, 2])
    write_set(pm, "nonOrthoYuzler", "faceSet", [1])
    if with_json:
        with open(os.path.join(case, tani.FILE), "w", encoding="utf-8") as f:
            json.dump(tani_json(n, n_faces), f)
    return case, pm, n_faces


class _Mesh:
    """pmgui.tani.cell_set_faces'in istediği alanlar (hex_row_case ağı)."""

    def __init__(self, n=4):
        self.n_cells, self.n_int, self.n_faces = n, n - 1, (n - 1) + 2 + 4 * n
        self.owner = np.array(list(range(n - 1)) + [0, n - 1] + [i for i in range(n) for _ in range(4)], np.int32)
        self.neigh = np.arange(1, n, dtype=np.int32)


# ------------------------------------------------------------------------------------------------ Qt'siz
class TestTaniModule(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="pm_tani_")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.case, self.pm, self.n_faces = make_case(self.tmp)

    def test_read_and_texts(self):
        d = tani.read(self.pm, 4, self.n_faces)
        self.assertIsNotNone(d)
        self.assertEqual([k["ad"] for k in tani.sets(d)], ["kotuHucreler", "nonOrthoYuzler"])
        self.assertEqual(tani.summary_text(d), "Sınır dışı hücre: 2 (katman 1, geçiş 1, çekirdek 0); 70° üstü yüz: 1; "
                                               "ortogonal kalitesi < 0.1 hücre: 0")
        k = tani.sets(d)[0]
        self.assertEqual(tani.set_title(k), "Sınır dışı hücreler (kotuHucreler): 2")
        self.assertEqual(tani.kind_text(k), "katman 1, geçiş 1, çekirdek 0")
        self.assertEqual(tani.box_text(k), "Kutu: (1, 0, 0) – (3, 1, 1)")
        header, rows, ids, _val = tani.worst_rows(k)
        self.assertEqual(header, ["Hücre", "Tür", "Katman", "Sütun", "Değer", "Merkez"])
        self.assertEqual(rows, [["2", "katman", "3", "17", "1.25", "(2.5, 0.5, 0.5)"],
                                ["1", "geçiş", "-", "-", "1.1", "(1.5, 0.5, 0.5)"]])     # çekirdek: katman / sütun yok
        self.assertEqual(ids, [2, 1])
        header, rows, ids, _val = tani.worst_rows(tani.sets(d)[1])
        self.assertEqual(header, ["Yüz", "Tür", "Sahip", "Komşu", "Değer", "Merkez"])
        self.assertEqual(rows, [["1", "geçiş", "1", "2", "87.5", "(2, 0.5, 0.5)"]])

    def test_missing_broken_or_foreign_json_gives_none(self):
        p = os.path.join(self.case, tani.FILE)
        self.assertIsNone(tani.read(self.pm, 5, self.n_faces))             # başka ağın dosyası (hücre sayısı tutmuyor)
        self.assertIsNone(tani.read(self.pm, 4, self.n_faces + 1))
        for text in ("", "{", "[]", "null", "{}", '{"schema": "x/1", "sayilar": {}, "kumeler": []}',
                     '{"schema": "polymesher-tani/1", "sayilar": 3, "kumeler": []}',
                     '{"schema": "polymesher-tani/1", "sayilar": {}}'):
            with open(p, "w", encoding="utf-8") as f:
                f.write(text)
            self.assertIsNone(tani.read(self.pm, 4, self.n_faces), text)
        os.remove(p)
        self.assertIsNone(tani.read(self.pm, 4, self.n_faces))
        self.assertEqual(tani.sets(None), [])

    def test_partial_fields_do_not_raise(self):
        d = tani_json(4, self.n_faces)
        d["kumeler"][0]["en_kotu"] = [None, {"hucre": "x"}, {"hucre": 2}, {"hucre": 1, "merkez": [1], "deger": None}]
        d["kumeler"][0].pop("kutu")
        d["kumeler"][0]["tur_sayilari"] = 5
        d["kumeler"].append("bozuk")
        d["kumeler"].append({"ad": "../x", "tur": "cellSet"})
        d["sinirlar"] = None
        d["sayilar"]["kotuHucreler"] = "iki"
        self.assertEqual([k["ad"] for k in tani.sets(d)], ["kotuHucreler", "nonOrthoYuzler"])
        k = tani.sets(d)[0]
        self.assertEqual(tani.worst_rows(k)[1], [["2", "-", "-", "-", "-", "-"], ["1", "-", "-", "-", "-", "-"]])
        self.assertEqual(tani.kind_text(k), "")
        self.assertEqual(tani.box_text(k), "")
        self.assertIn("Non-ortogonal yüzler: 1", tani.summary_text(d))

    def test_read_set(self):
        np.testing.assert_array_equal(tani.read_set(self.pm, "kotuHucreler", 4), [1, 2])
        np.testing.assert_array_equal(tani.read_set(self.pm, "nonOrthoYuzler", self.n_faces), [1])
        self.assertIsNone(tani.read_set(self.pm, "yok", 4))
        self.assertIsNone(tani.read_set(self.pm, "../owner", 4))
        self.assertIsNone(tani.read_set(self.pm, "kotuHucreler", 2))        # kimlik ağın dışında
        write_set(self.pm, "bozuk", "cellSet", [1, 2])
        p = os.path.join(self.pm, "sets", "bozuk")
        text = open(p).read()
        open(p, "w").write(text.replace("\n2\n(", "\n3\n("))                # bildirilen sayı tutmuyor
        self.assertIsNone(tani.read_set(self.pm, "bozuk", 4))
        open(p, "w").write(text.replace("ascii", "binary"))
        self.assertIsNone(tani.read_set(self.pm, "bozuk", 4))
        open(p, "w").write("çöp")
        self.assertIsNone(tani.read_set(self.pm, "bozuk", 4))

    def test_cell_set_faces(self):
        m = _Mesh(4)
        # {1, 2}: iç yüz 0 (0|1) ve 2 (2|3) dışta, iç yüz 1 (1|2) içte; hücre başına 4 yan sınır yüzü
        f = tani.cell_set_faces(m, [1, 2])
        self.assertEqual(sorted(f.tolist()), [0, 2] + list(range(5 + 4, 5 + 12)))
        self.assertEqual(sorted(tani.cell_set_faces(m, [0]).tolist()), [0, 3, 5, 6, 7, 8])  # uç hücre: 6 yüzün hepsi
        d = tani.read(self.pm, 4, self.n_faces)
        cells, faces = tani.sets(d)
        self.assertEqual(len(tani.highlight_faces(m, self.pm, cells)), 10)
        self.assertEqual(len(tani.highlight_faces(m, self.pm, cells, only=[2])), 6)
        self.assertEqual(tani.highlight_faces(m, self.pm, faces).tolist(), [1])
        self.assertEqual(len(tani.highlight_faces(m, self.pm, cells, only=[99])), 0)
        shutil.rmtree(os.path.join(self.pm, "sets"))                         # küme dosyası yok: en_kotu kimlikleri
        self.assertEqual(len(tani.highlight_faces(m, self.pm, cells)), 10)


class TestCfgKeys(unittest.TestCase):
    def test_tips_and_rules(self):
        for key in ("diagSets", "diagFields"):
            self.assertIn(key, run_settings.TIPS)
            self.assertTrue(run_settings.TIPS[key].startswith(key))
            self.assertIn("Ağı değiştirmez", run_settings.TIPS[key])
            self.assertEqual(rev_deps.CFG_RULES[key], ())                    # hiçbir çıktıyı eskitmez
        a = "geometry a.step\nmaxSize 1\n"
        b = a + "diagSets on\ndiagFields on\n"
        for kind in ("geometry", "surface", "volume"):
            self.assertEqual(rev_deps.diff_cfg(a, b, kind), [])

    def test_gui_cfg_lines_do_not_write_them(self):
        """Arayüzün yazdığı cfg değişmez: iki anahtar hiçbir altın dosyada ve run_settings satırlarında yoktur."""
        d = os.path.join(REPO, "tests", "data", "ayar")
        golden = [f for f in os.listdir(d) if f.startswith("gui_varsayilan_") and f.endswith(".cfg")]
        self.assertTrue(golden)
        for f in golden:
            text = open(os.path.join(d, f), encoding="utf-8").read()
            self.assertNotIn("diagSets", text)
            self.assertNotIn("diagFields", text)
        src = open(os.path.join(REPO, "pmgui", "run_settings.py"), encoding="utf-8").read()
        body = src[src.index("# ------------------------------------------------------------------------------------------------ normalising"):]
        self.assertNotIn("diagSets", body)
        self.assertNotIn("diagFields", body)


# ------------------------------------------------------------------------------------------------ pencere
@unittest.skipUnless(HAVE_GUI, "needs PyQt5, vtk and an X display (or QT_QPA_PLATFORM=offscreen)")
class TestWindow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="pm_tani_gui_")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        w = g.MainWindow()
        w._close_without_asking = True
        self.addCleanup(w.close)
        self.w = w

    def show(self, pm):
        w = self.w
        mesh = w._present_volume("", pm)
        self.assertIsNotNone(mesh)
        return mesh

    def overlay_cells(self):
        acts = self.w.viewer.ov_actors
        return [a.GetMapper().GetInput().GetNumberOfCells() for a in acts]

    def test_panel_lists_worst_cells_and_shows_set(self):
        _case, pm, _nf = make_case(self.tmp)
        w, ts = self.w, self.w.tani_summary
        self.show(pm)
        self.assertFalse(ts.isHidden())
        self.assertIn("Sınır dışı hücre: 2", ts.lbl_info.text())
        self.assertEqual([ts.cb_set.itemText(i) for i in range(ts.cb_set.count())],
                         ["Sınır dışı hücreler (kotuHucreler): 2", "Non-ortogonal yüzler (nonOrthoYuzler): 1"])
        self.assertEqual(ts.rows_text(), [["2", "katman", "3", "17", "1.25", "(2.5, 0.5, 0.5)"],
                                          ["1", "geçiş", "-", "-", "1.1", "(1.5, 0.5, 0.5)"]])
        self.assertIn("katman 1, geçiş 1, çekirdek 0", ts.lbl_set.text())
        self.assertIn("Kutu: (1, 0, 0) – (3, 1, 1)", ts.lbl_set.text())
        # varsayılan: kutu işaretsiz, görünümde katman yok
        self.assertFalse(ts.chk_show.isChecked())
        self.assertEqual(self.overlay_cells(), [])
        ts.chk_show.setChecked(True)                                       # kotuHucreler'in dış yüzleri
        self.assertEqual(self.overlay_cells(), [10])
        self.assertTrue(w._tani_ov)
        self.assertFalse(w.viewer.ov_actors[0].GetPickable())
        ts.tbl.selectRow(0)                                                # yalnız seçilen hücre (2)
        self.assertEqual(ts.selected_ids(), [2])
        self.assertEqual(self.overlay_cells(), [6])
        ts.tbl.clearSelection()
        self.assertEqual(self.overlay_cells(), [10])
        ts.cb_set.setCurrentIndex(1)                                       # yüz kümesi
        self.assertEqual(ts.rows_text(), [["1", "geçiş", "1", "2", "87.5", "(2, 0.5, 0.5)"]])
        self.assertEqual(self.overlay_cells(), [1])
        ts.chk_show.setChecked(False)
        self.assertEqual(self.overlay_cells(), [])
        self.assertFalse(w._tani_ov)

    def test_without_json_everything_is_as_before(self):
        _case, pm, _nf = make_case(self.tmp, with_json=False)
        w, ts = self.w, self.w.tani_summary
        self.show(pm)
        self.assertTrue(ts.isHidden())
        self.assertIsNone(ts.data)
        self.assertEqual(self.overlay_cells(), [])
        self.assertEqual(w.viewer.n_cells(), 18)                           # 2 uç + 16 yan sınır yüzü çizildi

    def test_foreign_or_broken_json_hides_panel(self):
        case, pm, nf = make_case(self.tmp)
        ts = self.w.tani_summary
        p = os.path.join(case, tani.FILE)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(tani_json(7, nf), f)                                 # başka ağın özeti
        self.show(pm)
        self.assertTrue(ts.isHidden())
        open(p, "w").write("{ bozuk")
        self.show(pm)
        self.assertTrue(ts.isHidden())
        with open(p, "w", encoding="utf-8") as f:
            json.dump(tani_json(4, nf), f)
        self.show(pm)
        self.assertFalse(ts.isHidden())

    def test_missing_set_file_falls_back_to_listed_ids(self):
        _case, pm, _nf = make_case(self.tmp)
        os.remove(os.path.join(pm, "sets", "kotuHucreler"))
        ts = self.w.tani_summary
        self.show(pm)
        ts.chk_show.setChecked(True)
        self.assertEqual(self.overlay_cells(), [10])                       # en_kotu'daki iki hücre

    def test_new_volume_run_and_periodic_preview(self):
        _case, pm, _nf = make_case(self.tmp)
        w, ts = self.w, self.w.tani_summary
        self.show(pm)
        ts.chk_show.setChecked(True)
        self.assertEqual(self.overlay_cells(), [10])
        w.viewer.clear_overlay()                                           # periyodik önizleme katmanı bıraktı
        w._tani_overlay(restore=True)
        self.assertEqual(self.overlay_cells(), [10])
        w._per_ov_key = ("a",)                                             # önizleme gösterilirken dokunulmaz
        ts.chk_show.setChecked(False)
        self.assertEqual(self.overlay_cells(), [10])
        w._per_ov_key = None                                               # önizleme bitti: katmanı o temizler
        w.viewer.clear_overlay()
        w._tani_overlay(restore=True)
        self.assertEqual(self.overlay_cells(), [])                         # kutu artık işaretsiz: geri gelmez
        ts.chk_show.setChecked(True)
        self.assertEqual(self.overlay_cells(), [10])
        ts.clear()                                                         # yeni koşu başlarken panel temizlenir
        self.assertEqual(self.overlay_cells(), [])
        self.assertTrue(ts.isHidden())

    def test_commit_volume_moves_json_and_drops_old_copy(self):
        w = self.w
        wd = os.path.join(self.tmp, "proje")
        os.makedirs(wd)
        w.state["workdir"] = wd
        case = w.state["volume"]["foamCase"]
        w._new_stage()
        scase, _pm, nf = make_case(self.tmp)
        shutil.copytree(scase, w._stage("foamCase"))
        dst = w._commit_volume()
        self.assertTrue(os.path.isfile(os.path.join(dst, "sets", "kotuHucreler")))
        self.assertTrue(os.path.isfile(os.path.join(wd, case, tani.FILE)))
        self.assertIsNotNone(tani.read(dst, 4, nf))
        w._new_stage()                                                     # sonraki koşu tanı dosyası yazmadı
        scase2, _pm2, _nf2 = make_case(os.path.join(self.tmp, "b"), with_json=False)
        shutil.copytree(scase2, w._stage("foamCase"))
        dst = w._commit_volume()
        self.assertFalse(os.path.exists(os.path.join(wd, case, tani.FILE)))
        self.assertIsNone(tani.read(dst, 4, nf))


@unittest.skipUnless(HAVE_GUI and IKILI and os.path.isfile(IKILI) and os.path.isfile(KAMA + ".cfg"),
                     "PM_BACKEND (polyMesher ikilisi) ve bir ekran (ya da QT_QPA_PLATFORM=offscreen) gerekir")
class TestRealRun(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        cls.tmp = tempfile.mkdtemp(prefix="pm_tani_kosu_")
        shutil.copy(KAMA + ".step", os.path.join(cls.tmp, "keskin_kama.step"))
        with open(os.path.join(cls.tmp, "c.cfg"), "w", encoding="utf-8") as f:
            f.write(open(KAMA + ".cfg", encoding="utf-8").read().rstrip("\n") + "\nmesher mimesh\nreviewQuality off\ncheckMeshLimits off\n")
        env = dict(os.environ, PM_BL_CONST_DROP="0", PM_TANI="on")
        p = subprocess.run([IKILI, "c.cfg"], cwd=cls.tmp, env=env, capture_output=True, text=True, timeout=900)
        cls.out = p.stdout + p.stderr
        cls.case = os.path.join(cls.tmp, "keskin_kamaCase")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_real_case_panel_and_overlay(self):
        self.assertTrue(os.path.isfile(os.path.join(self.case, tani.FILE)), self.out[-1500:])
        w = g.MainWindow()
        w._close_without_asking = True
        self.addCleanup(w.close)
        pm = os.path.join(self.case, "constant", "polyMesh")
        mesh = w._present_volume(self.out, pm)
        ts = w.tani_summary
        self.assertFalse(ts.isHidden())
        raw = json.load(open(os.path.join(self.case, tani.FILE), encoding="utf-8"))
        n_bad = raw["sayilar"]["kotuHucreler"]
        self.assertGreater(n_bad, 0)
        self.assertEqual(ts.current_name(), "kotuHucreler")
        self.assertIn(f"Sınır dışı hücre: {n_bad}", ts.lbl_info.text())
        self.assertEqual(len(ts.rows_text()), min(10, n_bad))
        self.assertEqual(ts.rows_text()[0][0], str(raw["kumeler"][0]["en_kotu"][0]["hucre"]))
        ids = tani.read_set(pm, "kotuHucreler", mesh.n_cells)
        self.assertEqual(len(ids), n_bad)
        ts.chk_show.setChecked(True)
        want = len(tani.cell_set_faces(mesh, ids))
        self.assertEqual(w.viewer.ov_actors[0].GetMapper().GetInput().GetNumberOfCells(), want)
        self.assertGreater(want, 0)
        # katman yalnız kümenin noktalarını taşır ve kümenin kutusu içinde kalır (görünüm birimi: CAD birimi)
        b = w.viewer.ov_actors[0].GetBounds()
        scale = 1.0 / dict(g.UNITS)[w.state["unit"]]
        lo, hi = raw["kumeler"][0]["kutu"]["min"], raw["kumeler"][0]["kutu"]["max"]
        for a in range(3):
            self.assertGreaterEqual(b[2 * a], lo[a] * scale - 1e-6)
            self.assertLessEqual(b[2 * a + 1], hi[a] * scale + 1e-6)


if __name__ == "__main__":
    unittest.main()
