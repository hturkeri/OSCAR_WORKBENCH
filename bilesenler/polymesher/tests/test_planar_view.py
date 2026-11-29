"""Display-only merging of the PLANAR pieces (pmgui/planar_view.py, PolyMeshData.display_polys, the 'Bölünmüş yüzleri
birleşik göster' view option): ring of 2 / 3 / 7 pieces in the orientation of the pieces, invalid groups left as
pieces, missing / broken / foreign duzlem_parcalar.json = old behaviour, flat (Newell) cell normals, the view toggle.
The window tests need an X display (xvfb-run -a python3 -m pytest)."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from types import SimpleNamespace

REPO = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, REPO)
os.environ.setdefault("POLYMESHER_SETTINGS_DIR", tempfile.mkdtemp(prefix="pm_planar_settings_"))

import numpy as np  # noqa: E402

from pmgui import planar_view as pv  # noqa: E402

try:
    if not os.environ.get("DISPLAY"):
        raise ImportError("no X display")
    from PyQt5 import QtWidgets
    import polymesher_gui as g
    HAVE_GUI = True
except Exception:  # noqa: BLE001
    HAVE_GUI = False
    try:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        import polymesher_gui as g  # the data class does not need a display
    except Exception:  # noqa: BLE001
        g = None


def faces_obj(faces, n_points):
    """Minimal face arrays (sizes, cstart, conn) of a list of vertex lists."""
    sizes = np.array([len(f) for f in faces], np.int32)
    conn = np.array([v for f in faces for v in f], np.int32)
    cstart = (np.cumsum(sizes) - sizes).astype(np.int64)
    return SimpleNamespace(sizes=sizes, cstart=cstart, conn=conn, n_points=n_points)


def cyc_equal(a, b):
    """Same cyclic sequence (same direction)."""
    a, b = list(a), list(b)
    if len(a) != len(b) or not a:
        return False
    k = b.index(a[0]) if a[0] in b else -1
    return k >= 0 and b[k:] + b[:k] == a


class TestRings(unittest.TestCase):
    def rings(self, faces, groups, n_points=20):
        o = faces_obj(faces, n_points)
        first = np.array([x[0] for x in groups], np.int64)
        cnt = np.array([x[1] for x in groups], np.int64)
        ok, offs, ring = pv.merge_rings(o.sizes, o.cstart, o.conn, first, cnt, n_points)
        out, j = [], 0
        for k in range(len(groups)):
            if ok[k]:
                out.append(ring[offs[j]:offs[j + 1]].tolist())
                j += 1
            else:
                out.append(None)
        return out

    def test_two_pieces(self):  # quad 0-1-2-3 cut along 0-2
        r = self.rings([[0, 1, 2], [0, 2, 3]], [(0, 2)])
        self.assertEqual(r[0], [0, 1, 2, 3])

    def test_three_pieces_and_start_vertex(self):  # pentagon 4-5-6-7-8, pieces not starting at the same vertex
        r = self.rings([[5, 6, 7], [5, 7, 8], [8, 4, 5]], [(0, 3)])
        self.assertEqual(r[0][0], 5)  # ring starts at the first vertex of the first piece
        self.assertTrue(cyc_equal(r[0], [4, 5, 6, 7, 8]))

    def test_seven_pieces_fan_and_orientation(self):  # 9-gon as a fan of 7 triangles, both orientations
        poly = list(range(10, 19))
        fan = [[poly[0], poly[i], poly[i + 1]] for i in range(1, 8)]
        rev = [f[::-1] for f in fan]
        r = self.rings(fan + rev, [(0, 7), (7, 7)])
        self.assertEqual(r[0], poly)
        self.assertTrue(cyc_equal(r[1], poly[::-1]))  # reversed pieces: reversed ring (orientation kept)
        self.assertEqual(r[1][0], rev[0][0])

    def test_mixed_split_pieces_non_fan(self):  # hexagon cut into quad + two triangles (two diagonals)
        r = self.rings([[0, 1, 2, 3], [0, 3, 4], [0, 4, 5]], [(0, 3)])
        self.assertEqual(r[0], [0, 1, 2, 3, 4, 5])

    def test_invalid_groups_not_merged(self):
        faces = [[0, 1, 2], [2, 0, 3],          # opposite orientation: shared edge 0-2 used in the same direction
                 [4, 5, 6], [7, 8, 9],          # not adjacent: two rings
                 [0, 1, 2], [0, 2, 3]]          # a valid group after the invalid ones
        r = self.rings(faces, [(0, 2), (2, 2), (4, 2)])
        self.assertIsNone(r[0])
        self.assertIsNone(r[1])
        self.assertEqual(r[2], [0, 1, 2, 3])

    def test_newell_flat_normal(self):
        pts = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0.2], [0, 1, 0]], float) + 1e6  # warped quad far from the origin
        n = pv.newell_normals(pts, np.array([0, 4]), np.array([0, 1, 2, 3]))
        P = pts - pts.mean(0)
        ref = np.cross(P, np.roll(P, -1, 0)).sum(0)
        np.testing.assert_allclose(n[0], ref / np.linalg.norm(ref), atol=1e-6)
        m = pv.newell_normals(pts, np.array([0, 3, 6]), np.array([0, 1, 2, 0, 2, 3]), chunk=1)  # chunking
        self.assertEqual(m.shape, (2, 3))
        self.assertGreater(float(m[0] @ m[1]), 0.9)


def write_polymesh(d, pts, faces, owner, neigh, patches):
    os.makedirs(d, exist_ok=True)
    hdr = lambda cls, obj: ('FoamFile\n{\n    version 2.0;\n    format ascii;\n    class %s;\n    object %s;\n}\n\n' % (cls, obj))  # noqa: E731
    with open(os.path.join(d, "points"), "w") as f:
        f.write(hdr("vectorField", "points") + f"{len(pts)}\n(\n" + "".join("(%r %r %r)\n" % tuple(p) for p in pts) + ")\n")
    with open(os.path.join(d, "faces"), "w") as f:
        f.write(hdr("faceList", "faces") + f"{len(faces)}\n(\n" +
                "".join("%d(%s)\n" % (len(q), " ".join(map(str, q))) for q in faces) + ")\n")
    for name, arr in (("owner", owner), ("neighbour", neigh)):
        with open(os.path.join(d, name), "w") as f:
            f.write(hdr("labelList", name) + f"{len(arr)}\n(\n" + "".join("%d\n" % x for x in arr) + ")\n")
    with open(os.path.join(d, "boundary"), "w") as f:
        f.write(hdr("polyBoundaryMesh", "boundary") + f"{len(patches)}\n(\n")
        for nm, typ, st, nf in patches:
            f.write(f"    {nm}\n    {{\n        type {typ};\n        nFaces {nf};\n        startFace {st};\n    }}\n")
        f.write(")\n")


def split_two_cell_case(case):
    """Two hex cells side by side (x = 0..2), the interface face and the +y wall face of cell 1 warped and cut into
    two triangles each (consecutive faces, as the PLANAR stage writes them). Returns the face count."""
    P = lambda i, j, k: i + 3 * (j + 2 * k)  # noqa: E731
    pts = [[float(i), float(j), float(k)] for k in range(2) for j in range(2) for i in range(3)]
    pts[P(1, 1, 1)][0] += 0.15  # warp: the interface and the +y faces of the cells are no longer planar
    faces, owner, neigh = [], [], []
    iface = [P(1, 0, 0), P(1, 1, 0), P(1, 1, 1), P(1, 0, 1)]  # normal +x: owner 0 -> neighbour 1
    for t in ([iface[0], iface[1], iface[2]], [iface[0], iface[2], iface[3]]):
        faces.append(t), owner.append(0), neigh.append(1)
    walls, sides = [], []
    for c in range(2):
        i = c
        quads = {
            "-y": [P(i, 0, 0), P(i + 1, 0, 0), P(i + 1, 0, 1), P(i, 0, 1)],
            "+y": [P(i, 1, 0), P(i, 1, 1), P(i + 1, 1, 1), P(i + 1, 1, 0)],
            "-z": [P(i, 0, 0), P(i, 1, 0), P(i + 1, 1, 0), P(i + 1, 0, 0)],
            "+z": [P(i, 0, 1), P(i + 1, 0, 1), P(i + 1, 1, 1), P(i, 1, 1)],
        }
        for k, q in quads.items():
            if c == 1 and k == "+y":  # cut along the diagonal q0-q2
                walls += [(c, [q[0], q[1], q[2]]), (c, [q[0], q[2], q[3]])]
            else:
                walls.append((c, q))
    sides.append((0, [P(0, 0, 0), P(0, 0, 1), P(0, 1, 1), P(0, 1, 0)]))
    sides.append((1, [P(2, 0, 0), P(2, 1, 0), P(2, 1, 1), P(2, 0, 1)]))
    patches, start = [], len(faces)
    for name, typ, lst in (("walls", "wall", walls), ("ends", "patch", sides)):
        for c, q in lst:
            faces.append(q), owner.append(c)
        patches.append((name, typ, start, len(lst)))
        start += len(lst)
    write_polymesh(os.path.join(case, "constant", "polyMesh"), pts, faces, owner, neigh, patches)
    wall_split = next(k for k, q in enumerate(faces) if len(q) == 3 and k >= 2)
    with open(os.path.join(case, pv.FILE), "w") as f:
        f.write('{"sema": "polyMesher.duzlem_parcalar/1", "aciklama": "x", "tolerans": 0.05, "yuz": %d, '
                '"kesilen_yuz": 2,\n "gruplar": [\n  [0, 2], [%d, 2]\n ]}\n' % (len(faces), wall_split))
    return len(faces)


@unittest.skipUnless(g is not None, "needs PyQt5 and vtk")
class TestMeshData(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="pm_planar_")
        self.case = os.path.join(self.tmp, "case")
        self.nf = split_two_cell_case(self.case)
        self.d = os.path.join(self.case, "constant", "polyMesh")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_groups_loaded_and_merged(self):
        m = g.PolyMeshData(self.d)
        self.assertIsNotNone(m.planar_groups)
        self.assertEqual(len(m.planar_groups), 2)
        self.assertTrue(m.planar_groups.ok.all())
        idx, zone = m.select()
        self.assertEqual(len(idx), 11)  # 10 boundary quads, one of them as two triangles
        pos, off, conn, nrm, nm = m.display_polys(idx, True)
        self.assertEqual((len(pos), nm), (10, 1))
        self.assertTrue(np.all(np.diff(off) == 4))  # every polygon a quad again
        self.assertEqual(nrm.shape, (10, 3))
        # the merged polygon stands for the first piece: same patch, ring in its orientation
        gf = int(m.planar_groups.first[1])
        k = int(np.flatnonzero(idx[pos] == gf)[0])
        ring = conn[off[k]:off[k + 1]].tolist()
        a = m.conn[m.cstart[gf]:m.cstart[gf] + 3].tolist()
        b = m.conn[m.cstart[gf + 1]:m.cstart[gf + 1] + 3].tolist()
        self.assertEqual(ring, [a[0], a[1], a[2], b[2]])
        self.assertEqual(m.face_patch[idx[pos[k]]], m.face_patch[gf])
        P = m.pts[ring] - m.pts[ring].mean(0)
        ref = np.cross(P, np.roll(P, -1, 0)).sum(0)
        np.testing.assert_allclose(nrm[k], ref / np.linalg.norm(ref), atol=1e-6)
        # off: exactly the old arrays
        pos0, off0, conn0, nrm0, nm0 = m.display_polys(idx, False)
        o, c = m.poly_arrays(idx)
        self.assertTrue(np.array_equal(off0, o) and np.array_equal(conn0, c))
        self.assertIsNone(nrm0)
        self.assertEqual(nm0, 0)

    def test_cut_view_merges_interface(self):
        m = g.PolyMeshData(self.d)
        idx, zone = m.select((), (0, 0.5, False))  # keep cell 0: the two interface pieces are the cut faces
        self.assertEqual(int(np.sum(idx < m.n_int)), 2)
        pos, off, conn, nrm, nm = m.display_polys(idx, True)
        self.assertEqual(nm, 1)
        self.assertEqual(len(pos), len(idx) - 1)
        self.assertEqual(int(np.sum(idx[pos] < m.n_int)), 1)

    def test_partial_group_and_hidden_patch(self):
        m = g.PolyMeshData(self.d)
        idx, _ = m.select()
        gf = int(m.planar_groups.first[1])
        part = idx[idx != gf + 1]  # one piece missing: drawn as it is
        pos, off, conn, nrm, nm = m.display_polys(part, True)
        self.assertEqual((nm, len(pos)), (0, len(part)))
        idx, _ = m.select(hidden_patches=(0,))
        self.assertEqual(m.display_polys(idx, True)[4], 0)

    def check_old_behaviour(self, why_part):
        m = g.PolyMeshData(self.d)
        self.assertIsNone(m.planar_groups)
        self.assertIn(why_part, m.planar_note)
        idx, _ = m.select()
        pos, off, conn, nrm, nm = m.display_polys(idx, True)
        o, c = m.poly_arrays(idx)
        self.assertTrue(np.array_equal(off, o) and np.array_equal(conn, c) and nrm is None and nm == 0)

    def test_no_file(self):
        os.remove(os.path.join(self.case, pv.FILE))
        self.check_old_behaviour("yok")

    def test_broken_file(self):
        with open(os.path.join(self.case, pv.FILE), "w") as f:
            f.write('{"sema": "polyMesher.duzlem_parcalar/1", "yuz": 1')
        self.check_old_behaviour("okunamadı")

    def test_foreign_or_bad_file(self):
        p = os.path.join(self.case, pv.FILE)
        with open(p, "w") as f:
            json.dump({"sema": "polyMesher.duzlem_parcalar/1", "yuz": self.nf + 5, "gruplar": [[0, 2]]}, f)
        self.check_old_behaviour("yüz sayısı")
        with open(p, "w") as f:
            json.dump({"sema": "baska/1", "yuz": self.nf, "gruplar": [[0, 2]]}, f)
        self.check_old_behaviour("şema")
        with open(p, "w") as f:
            json.dump({"sema": "polyMesher.duzlem_parcalar/1", "yuz": self.nf, "gruplar": [[0, 3], [2, 2]]}, f)
        self.check_old_behaviour("sıralı")

    def test_plain_json_layout(self):  # other key order / indentation: the plain JSON parse
        p = os.path.join(self.case, pv.FILE)
        d = json.load(open(p))
        with open(p, "w") as f:
            json.dump({"gruplar": d["gruplar"], "yuz": d["yuz"], "sema": d["sema"]}, f, indent=2)
        m = g.PolyMeshData(self.d)
        self.assertEqual(len(m.planar_groups), 2)

    def test_group_of_other_cells_not_merged(self):  # a group whose pieces belong to different cells / patches
        p = os.path.join(self.case, pv.FILE)
        with open(p, "w") as f:
            json.dump({"sema": "polyMesher.duzlem_parcalar/1", "yuz": self.nf, "gruplar": [[0, 2], [5, 2]]}, f)
        m = g.PolyMeshData(self.d)
        self.assertEqual(m.planar_groups.ok.tolist(), [True, False])  # faces 5, 6: cell 0 and cell 1
        idx, _ = m.select()
        self.assertEqual(m.display_polys(idx, True)[4], 0)


@unittest.skipUnless(HAVE_GUI, "needs PyQt5, vtk and an X display")
class TestWindow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        cls.tmp = tempfile.mkdtemp(prefix="pm_planar_gui_")
        split_two_cell_case(os.path.join(cls.tmp, "case"))
        cls.d = os.path.join(cls.tmp, "case", "constant", "polyMesh")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        w = g.MainWindow()
        w._close_without_asking = True
        self.addCleanup(w.close)
        self.w = w
        w.mesh = w._load_polymesh(self.d)
        w.display_mode.setCurrentIndex(2)
        w._redraw()

    def test_toggle(self):
        w, v = self.w, self.w.viewer
        a = w.act["planar_merge"]
        self.assertTrue(a.isChecked())  # default on
        self.assertTrue(a.isCheckable() and a.toolTip())
        self.assertEqual(v.pd.GetNumberOfCells(), 10)
        self.assertIsNotNone(v.pd.GetCellData().GetNormals())
        self.assertEqual(len(w._draw_ids), 10)
        self.assertEqual(len(w._draw_faces), 10)
        a.setChecked(False)
        self.assertEqual(v.pd.GetNumberOfCells(), 11)  # pieces as written, as before
        self.assertIsNone(v.pd.GetCellData().GetNormals())
        a.setChecked(True)
        self.assertEqual(v.pd.GetNumberOfCells(), 10)

    def test_cut_and_colours(self):
        w, v = self.w, self.w.viewer
        w.clip_box.setChecked(True)
        w.clip_axis.setCurrentIndex(0)
        w.clip_slider.setValue(50)
        w._redraw()
        n_on = v.pd.GetNumberOfCells()
        w.act["planar_merge"].setChecked(False)
        self.assertEqual(v.pd.GetNumberOfCells(), n_on + 1)  # the interface: two pieces
        w.act["planar_merge"].setChecked(True)
        # recolouring (same geometry) keeps the per-polygon zone ids aligned
        self.assertTrue(v.set_colors(np.zeros((n_on, 3), np.uint8)))
        w._redraw()
        self.assertEqual(v.pd.GetNumberOfCells(), n_on)

    def test_commit_moves_and_drops_piece_file(self):
        w = self.w
        wd = tempfile.mkdtemp(prefix="pm_planar_commit_")
        self.addCleanup(shutil.rmtree, wd, True)
        src, dst = os.path.join(wd, "a.json"), os.path.join(wd, "b.json")
        open(src, "w").write("{}")
        w._commit_side_file(src, dst)
        self.assertTrue(os.path.isfile(dst) and not os.path.exists(src))
        w._commit_side_file(src, dst)  # this run wrote none: the old one must not stay with the new mesh
        self.assertFalse(os.path.exists(dst))


if __name__ == "__main__":
    unittest.main()
