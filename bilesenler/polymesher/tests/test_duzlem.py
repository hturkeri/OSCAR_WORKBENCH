"""Tests of the face-planarity tools (no Qt): the independent checker tools/duzlem_denetim.py, the piece merging of
tools/bl_olcum.py (pieces of a cut face are one face again for the prism-column topology) and, when ./polyMesher
exists, an end-to-end run of the box case with planarFaces off / on.

The expected values are closed forms or bookkeeping identities, not numbers copied from the backend."""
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
sys.path.insert(0, os.path.join(REPO, "tools"))
import bl_olcum  # noqa: E402
import duzlem_denetim as dd  # noqa: E402
from pmgui.meshio_poly import Patch, PolyMesh, read_openfoam_polymesh  # noqa: E402

BACKEND = os.path.join(REPO, "polyMesher")


def faces_to_arrays(faces):
    offs = np.concatenate([[0], np.cumsum([len(f) for f in faces])])
    return offs, np.concatenate([np.asarray(f) for f in faces])


class TestMeasure(unittest.TestCase):
    def test_closed_forms(self):
        e = 0.05
        pts = np.array([[0, 0, e], [1, 0, -e], [1, 1, e], [0, 1, -e],      # warped unit square
                        [0, 0, 5], [2, 0, 5], [2, 1, 5], [0, 1, 5],        # planar rectangle
                        [0, 0, 9], [1, 0, 9], [0, 1, 9.5]], float)         # triangle
        offs, nodes = faces_to_arrays([[0, 1, 2, 3], [4, 5, 6, 7], [8, 9, 10]])
        m = dd.yuz_olculeri(pts, offs, nodes)
        self.assertAlmostEqual(m["W"][0], e * np.sqrt(1 + 4 * e * e), places=13)  # d = e, A = 1, P = 4 sqrt(1 + 4 e^2)
        self.assertAlmostEqual(m["d_sqrtA"][0], e, places=13)
        self.assertLess(m["flat"][0], 1.0)
        self.assertAlmostEqual(m["W"][1], 0.0, places=14)
        self.assertAlmostEqual(m["flat"][1], 1.0, places=14)
        self.assertEqual(m["W"][2], 0.0)  # triangles: zero by definition
        self.assertEqual(m["aci"][2], 0.0)

    def test_scale_free(self):
        rng = np.random.default_rng(3)
        pts = rng.normal(size=(7, 3))
        offs, nodes = faces_to_arrays([[0, 1, 2, 3, 4, 5, 6]])
        a = dd.yuz_olculeri(pts, offs, nodes)["W"][0]
        b = dd.yuz_olculeri(0.001 * pts, offs, nodes)["W"][0]
        self.assertAlmostEqual(a, b, delta=1e-12 * a)

    def test_concave_polygon_keeps_the_sign(self):
        c = np.array([[0, 0, 0], [3, 0, 0], [3, 1, 0], [1, 1, 0], [1, 2, 0], [3, 2, 0], [3, 3, 0], [0, 3, 0]], float)
        offs, nodes = faces_to_arrays([list(range(8))])
        m = dd.yuz_olculeri(c, offs, nodes)
        self.assertAlmostEqual(m["alan"][0], 7.0, places=12)  # shoelace: 9 - 2
        self.assertAlmostEqual(m["W"][0], 0.0, places=14)


def one_hex(cut=True):
    """Unit cube, one cell.  With cut: the top quad is two triangles (same owner, same patch)."""
    pts = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0], [0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1]], float)
    side = [[0, 3, 2, 1], [0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]]
    top = [[4, 5, 6], [6, 7, 4]] if cut else [[4, 5, 6, 7]]
    faces = side + top
    offs, nodes = faces_to_arrays(faces)
    patches = [Patch("alt", "wall", 0, 1), Patch("yan", "patch", 1, 4), Patch("ust", "wall", 5, len(top))]
    return PolyMesh(pts, offs, nodes, np.zeros(len(faces), int), np.zeros(0, int), patches, n_cells=1)


class TestPieceMerge(unittest.TestCase):
    def test_pieces_become_one_face(self):
        m = one_hex(cut=True)
        m2, info = bl_olcum.parcalari_birlestir(m, [[5, 2]])
        self.assertTrue(info["birlestirildi"])
        self.assertEqual((info["grup"], info["parca"], info["yuz_once"], info["yuz_sonra"]), (1, 2, 7, 6))
        self.assertEqual(m2.n_faces, 6)
        top = m2.face_nodes[m2.face_offsets[5]:m2.face_offsets[6]].tolist()
        self.assertEqual(top, [4, 5, 6, 7])  # the original polygon, same orientation, starting at the first vertex
        self.assertEqual([(p.name, p.start, p.size) for p in m2.patches], [("alt", 0, 1), ("yan", 1, 4), ("ust", 5, 1)])
        self.assertTrue(np.array_equal(m2.points, m.points))
        ref = one_hex(cut=False)
        self.assertTrue(np.array_equal(m2.face_nodes, ref.face_nodes))
        self.assertTrue(np.array_equal(m2.face_offsets, ref.face_offsets))

    def test_no_groups_is_identity(self):
        m = one_hex(cut=True)
        m2, info = bl_olcum.parcalari_birlestir(m, [])
        self.assertIs(m2, m)
        self.assertFalse(info["birlestirildi"])
        m3, info3 = bl_olcum.parcalari_birlestir(m)  # no polymesh_dir, no file
        self.assertIs(m3, m)

    def test_invalid_groups_are_refused(self):
        m = one_hex(cut=True)
        with self.assertRaises(ValueError):  # faces of different patches are not pieces of one face
            bl_olcum.parcalari_birlestir(m, [[4, 2]])
        with self.assertRaises(ValueError):
            bl_olcum.parcalari_birlestir(m, [[6, 2]])  # beyond the last face

    def test_prism_walk_sees_the_cut_cap_as_one_face(self):
        # the strict prism criterion needs k + 2 faces: with the cut cap the cell has 7 faces, merged 6
        m = one_hex(cut=True)
        m2, _ = bl_olcum.parcalari_birlestir(m, [[5, 2]])
        cut = bl_olcum.sutun_yuru(m, np.array([0]), 2)
        merged = bl_olcum.sutun_yuru(m2, np.array([0]), 2)
        self.assertEqual(int(cut.depth[0]), 0)
        self.assertEqual(int(merged.depth[0]), 1)


class TestCompare(unittest.TestCase):
    def test_cut_keeps_boundary_vector_area_and_volume_of_a_planar_face(self):
        a, b = one_hex(cut=False), one_hex(cut=True)
        k = dd.karsilastir(a, b)
        self.assertTrue(k["sinir_korundu"])
        self.assertEqual(k["tasinan_sinir_noktasi"], 0)
        self.assertEqual(k["yamalar"]["ust"]["yuz"], [1, 2])
        self.assertAlmostEqual(k["hacim"][0], 1.0, places=14)
        self.assertAlmostEqual(k["hacim_farki_bagil"], 0.0, places=14)

    def test_moved_boundary_point_is_reported(self):
        a, b = one_hex(cut=False), one_hex(cut=False)
        b.points[6, 2] += 0.01
        k = dd.karsilastir(a, b)
        self.assertFalse(k["sinir_korundu"])
        self.assertEqual(k["tasinan_sinir_noktasi"], 1)


@unittest.skipUnless(os.path.isfile(BACKEND) and os.path.isfile(os.path.join(REPO, "run", "kutu_silindir.step")), "backend / geometry missing")
class TestBackendEndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="pm_duzlem_")
        shutil.copy(os.path.join(REPO, "run", "kutu_silindir.step"), cls.tmp)
        cls.log = {}
        for name, extra in (("off", "planarFaces off\n"), ("on", "facePlanarTol 0.05\n")):
            with open(os.path.join(cls.tmp, name + ".cfg"), "w") as f:
                f.write("geometry kutu_silindir.step\nscale 0.001\nlayers n 3 growth 1.2 transition 0.272 patches walls\n"
                        f"output openfoam {name}\n" + extra)
            r = subprocess.run([BACKEND, name + ".cfg"], cwd=cls.tmp, capture_output=True, text=True)
            cls.log[name] = r.stdout
            assert r.returncode == 0, r.stdout[-2000:] + r.stderr
        cls.off = read_openfoam_polymesh(os.path.join(cls.tmp, "off"))
        cls.on = read_openfoam_polymesh(os.path.join(cls.tmp, "on"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def planar_line(self):
        ln = [l for l in self.log["on"].splitlines() if l.startswith("[PLANAR]")][0]
        return {k: v for k, v in (kv.split("=", 1) for kv in ln.split()[1:])}

    def test_stage_markers(self):
        self.assertIn("[STAGE] PLANAR skip kapali", self.log["off"])
        on = self.log["on"]
        self.assertLess(on.index("[STAGE] POLYQUALITY end"), on.index("[STAGE] PLANAR begin"))
        self.assertLess(on.index("[STAGE] PLANAR end"), on.index("[STAGE] CHECK begin"))

    def test_independent_count_matches_the_backend(self):
        p = self.planar_line()
        m = dd.yuz_olculeri(self.on.points, self.on.face_offsets, self.on.face_nodes)
        self.assertEqual(int((m["W"] > 0.05).sum()), int(p["ustu_sonra"]))
        self.assertEqual(self.on.n_faces, int(p["yuz"]))
        m0 = dd.yuz_olculeri(self.off.points, self.off.face_offsets, self.off.face_nodes)
        self.assertEqual(int((m0["W"] > 0.05 * (1 - 1e-6)).sum()), int(p["ustu_once"]))
        self.assertLess(int(p["ustu_sonra"]), int(p["ustu_once"]) // 20)
        self.assertLessEqual(float(m["W"].max()), float(m0["W"].max()))

    def test_cells_points_boundary_preserved(self):
        k = dd.karsilastir(self.off, self.on)
        self.assertTrue(k["hucre_sayisi_ayni"] and k["nokta_sayisi_ayni"])
        self.assertTrue(k["sinir_korundu"], k)
        self.assertEqual(k["tasinan_sinir_noktasi"], 0)
        self.assertLess(abs(k["hacim_farki_bagil"]), 1e-5)
        self.assertEqual(self.on.n_faces - self.off.n_faces, int(self.planar_line()["eklenen_yuz"]))

    def test_piece_file_restores_the_face_count(self):
        d = json.load(open(os.path.join(self.tmp, "on", "duzlem_parcalar.json")))
        self.assertEqual(d["yuz"], self.on.n_faces)
        self.assertEqual(len(d["gruplar"]), int(self.planar_line()["bolunen_yuz"]))
        merged, info = bl_olcum.parcalari_birlestir(self.on)
        self.assertEqual(merged.n_faces, self.off.n_faces)
        self.assertEqual(merged.n_internal, self.off.n_internal)
        # layer measurement on the merged mesh: every wall face recognised with 3 layers, heights as without the stage
        a, _, _ = bl_olcum.olc(self.off, ["walls"], 3, 1.2)
        b, _, _ = bl_olcum.olc(merged, ["walls"], 3, 1.2)
        ja, jb = json.dumps(bl_olcum._jsonable(a["yamalar"]), sort_keys=True), json.dumps(bl_olcum._jsonable(b["yamalar"]), sort_keys=True)
        self.assertEqual(ja, jb)


if __name__ == "__main__":
    unittest.main()
