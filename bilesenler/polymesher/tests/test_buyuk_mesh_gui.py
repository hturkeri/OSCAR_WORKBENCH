"""Very large volume meshes in the GUI: chunked int32 loader == one-shot semantics, boundary-only default, cut data on
demand (big mode), background load with progress, decimated static display above the draw threshold, thresholds as
user preferences. A small structured hex mesh is written as an ASCII OpenFOAM polyMesh; the thresholds are lowered
so that it counts as 'big'. Needs an X display for the window tests (xvfb-run -a python3 -m pytest)."""
import os
import shutil
import sys
import tempfile
import unittest

REPO = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, REPO)
os.environ.setdefault("POLYMESHER_SETTINGS_DIR", tempfile.mkdtemp(prefix="pm_bigmesh_settings_"))

import numpy as np  # noqa: E402

from pmgui.settings import ViewerPrefs, settings  # noqa: E402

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


def write_hex_polymesh(d, n):
    """n x n x n unit hex cells; boundary patches: xmin, xmax (inlet/outlet), walls (the other four sides)."""
    os.makedirs(d, exist_ok=True)
    P = lambda i, j, k: i + (n + 1) * (j + (n + 1) * k)  # noqa: E731
    C = lambda i, j, k: i + n * (j + n * k)  # noqa: E731
    pts = [(i, j, k) for k in range(n + 1) for j in range(n + 1) for i in range(n + 1)]
    internal, boundary = [], {"xmin": [], "xmax": [], "walls": []}
    for k in range(n):
        for j in range(n):
            for i in range(n):
                c = C(i, j, k)
                # +x, +y, +z faces (outward normals) are internal when the neighbour exists
                fx = [P(i + 1, j, k), P(i + 1, j + 1, k), P(i + 1, j + 1, k + 1), P(i + 1, j, k + 1)]
                fy = [P(i, j + 1, k), P(i, j + 1, k + 1), P(i + 1, j + 1, k + 1), P(i + 1, j + 1, k)]
                fz = [P(i, j, k + 1), P(i + 1, j, k + 1), P(i + 1, j + 1, k + 1), P(i, j + 1, k + 1)]
                if i + 1 < n:
                    internal.append((c, C(i + 1, j, k), fx))
                if j + 1 < n:
                    internal.append((c, C(i, j + 1, k), fy))
                if k + 1 < n:
                    internal.append((c, C(i, j, k + 1), fz))
                if i + 1 == n:
                    boundary["xmax"].append((c, fx))
                if j + 1 == n:
                    boundary["walls"].append((c, fy))
                if k + 1 == n:
                    boundary["walls"].append((c, fz))
                if i == 0:
                    boundary["xmin"].append((c, [P(0, j, k), P(0, j, k + 1), P(0, j + 1, k + 1), P(0, j + 1, k)]))
                if j == 0:
                    boundary["walls"].append((c, [P(i, 0, k), P(i + 1, 0, k), P(i + 1, 0, k + 1), P(i, 0, k + 1)]))
                if k == 0:
                    boundary["walls"].append((c, [P(i, j, 0), P(i, j + 1, 0), P(i + 1, j + 1, 0), P(i + 1, j, 0)]))
    internal.sort(key=lambda t: (t[0], t[1]))  # upper-triangular order, as OpenFOAM requires
    faces = [f for _, _, f in internal]
    owner = [o for o, _, _ in internal]
    neigh = [nb for _, nb, _ in internal]
    patches, start = [], len(faces)
    for name, typ in (("xmin", "patch"), ("xmax", "patch"), ("walls", "wall")):
        for c, f in boundary[name]:
            faces.append(f)
            owner.append(c)
        patches.append((name, typ, start, len(boundary[name])))
        start += len(boundary[name])
    hdr = lambda cls, obj: ('FoamFile\n{\n    version 2.0;\n    format ascii;\n    class %s;\n    object %s;\n}\n\n' % (cls, obj))  # noqa: E731
    with open(os.path.join(d, "points"), "w") as f:
        f.write(hdr("vectorField", "points") + f"{len(pts)}\n(\n" + "".join("(%g %g %g)\n" % p for p in pts) + ")\n")
    with open(os.path.join(d, "faces"), "w") as f:
        f.write(hdr("faceList", "faces") + f"{len(faces)}\n(\n" + "".join("4(%d %d %d %d)\n" % tuple(q) for q in faces) + ")\n")
    for name, arr in (("owner", owner), ("neighbour", neigh)):
        with open(os.path.join(d, name), "w") as f:
            f.write(hdr("labelList", name) + f"{len(arr)}\n(\n" + "".join("%d\n" % x for x in arr) + ")\n")
    with open(os.path.join(d, "boundary"), "w") as f:
        f.write(hdr("polyBoundaryMesh", "boundary") + f"{len(patches)}\n(\n")
        for nm, typ, st, nf in patches:
            f.write(f"    {nm}\n    {{\n        type {typ};\n        nFaces {nf};\n        startFace {st};\n    }}\n")
        f.write(")\n")
    return len(faces)


class TestPrefs(unittest.TestCase):
    def test_defaults_and_round_trip(self):
        p = ViewerPrefs()
        self.assertEqual(p.big_mesh_faces, 2_000_000)  # below: loaded and drawn exactly as before
        self.assertEqual(ViewerPrefs.load(settings()).big_mesh_faces, 2_000_000)
        p.big_mesh_faces, p.max_draw_faces = 3_000_000, 400_000
        qs = settings()
        p.save(qs)
        q = ViewerPrefs.load(qs)
        self.assertEqual((q.big_mesh_faces, q.max_draw_faces), (3_000_000, 400_000))
        ViewerPrefs().save(qs)

    def test_sanitize(self):
        p = ViewerPrefs(big_mesh_faces=5, max_draw_faces=-1).sanitize()
        self.assertEqual((p.big_mesh_faces, p.max_draw_faces), (100_000, 50_000))


@unittest.skipUnless(g is not None, "needs PyQt5 and vtk")
class TestPolyMeshData(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="pm_bigmesh_")
        cls.nf = write_hex_polymesh(os.path.join(cls.tmp, "polyMesh"), 6)
        cls.d = os.path.join(cls.tmp, "polyMesh")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_declared_faces(self):
        self.assertEqual(g.declared_faces(self.d), self.nf)
        self.assertEqual(g.declared_faces(os.path.join(self.tmp, "yok")), -1)

    def test_big_mode_equals_normal_mode_and_cut_data_is_lazy(self):
        a = g.PolyMeshData(self.d)
        b = g.PolyMeshData(self.d, big=True)
        self.assertEqual((a.n_cells, a.n_faces), (216, self.nf))
        self.assertTrue(a.cc_ready)
        self.assertFalse(b.cc_ready)  # not computed at load time
        sel = b.select()  # boundary only: no cut data needed
        self.assertFalse(b.cc_ready)
        self.assertEqual(len(sel[0]), 6 * 36)
        for clip in ((0, 0.5, False), (1, 0.3, True)):
            ia, za = a.select((1,), clip)
            ib, zb = b.select((1,), clip)
            self.assertTrue(b.cc_ready)
            self.assertTrue(np.array_equal(ia, ib) and np.array_equal(za, zb))
        np.testing.assert_allclose(a.cc, b.cc)
        np.testing.assert_allclose(a.cc[0], [0.5, 0.5, 0.5])

    def test_progress_and_cancel(self):
        seen = []
        g.PolyMeshData(self.d, progress=lambda f, t: seen.append(f))
        self.assertEqual(seen[-1], 1.0)
        self.assertEqual(seen, sorted(seen))

        def stop(f, t):
            raise g.bigmesh.LoadCancelled("x")
        with self.assertRaises(g.bigmesh.LoadCancelled):
            g.PolyMeshData(self.d, progress=stop)

    def test_chunked_parse_across_chunk_boundaries(self):
        old = g.CHUNK_BYTES
        g.CHUNK_BYTES = 64  # many tiny chunks: every list is split many times
        try:
            c = g.PolyMeshData(self.d)
        finally:
            g.CHUNK_BYTES = old
        a = g.PolyMeshData(self.d)
        for k in ("pts", "conn", "sizes", "owner", "neigh", "cc"):
            self.assertTrue(np.array_equal(getattr(a, k), getattr(c, k)), k)


@unittest.skipUnless(HAVE_GUI, "needs PyQt5, vtk and an X display")
class TestWindow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        cls.tmp = tempfile.mkdtemp(prefix="pm_bigmesh_gui_")
        cls.d = os.path.join(cls.tmp, "polyMesh")
        write_hex_polymesh(cls.d, 6)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        w = g.MainWindow()
        w._close_without_asking = True
        self.addCleanup(w.close)
        self.w = w

    def show(self, mesh):
        w = self.w
        w.mesh = mesh
        w.display_mode.setCurrentIndex(2)
        w._redraw()

    def test_small_mesh_unchanged(self):  # default thresholds: synchronous, not 'big', fully drawn
        m = self.w._load_polymesh(self.d)
        self.assertFalse(m.big)
        self.assertTrue(m.cc_ready)
        self.show(m)
        self.assertFalse(self.w.viewer.decimated)
        self.assertEqual(self.w.viewer.pd.GetNumberOfCells(), 216)  # boundary faces only

    def test_big_mesh_background_load_and_lazy_cut(self):
        self.w.prefs.big_mesh_faces = 100  # the 6x6x6 mesh counts as big
        m = self.w._load_polymesh(self.d)  # runs in a QThread with a progress dialog
        self.assertTrue(m.big)
        self.assertFalse(m.cc_ready)
        self.show(m)
        self.assertFalse(m.cc_ready)  # boundary view needs no cell data
        self.assertEqual(self.w.viewer.pd.GetNumberOfCells(), 216)
        self.w.clip_box.setChecked(True)
        self.w._redraw()
        self.assertTrue(m.cc_ready)
        self.assertLess(self.w.viewer.pd.GetNumberOfCells(), 216 + 36 * 6)

    def test_decimated_display_above_threshold(self):
        self.w.prefs.big_mesh_faces = 100
        self.w.prefs.max_draw_faces = 50  # 216 boundary polygons > 50
        old = g.DECIMATE_DIVISIONS
        g.DECIMATE_DIVISIONS = 3  # coarse bins: the 6x6 faces of the cube sides merge
        self.addCleanup(setattr, g, "DECIMATE_DIVISIONS", old)
        m = self.w._load_polymesh(self.d)
        self.show(m)
        v = self.w.viewer
        self.assertTrue(v.decimated)
        self.assertEqual(v.actor.GetMapper(), v.lod_mapper)
        self.assertIn("seyreltilmiş", v.caption.GetInput())
        self.assertLess(v.lod_mapper.GetInput().GetNumberOfCells(), 216)
        self.w.prefs.max_draw_faces = 1000  # threshold raised: full display again
        self.w._redraw()
        self.assertFalse(v.decimated)
        self.assertEqual(v.actor.GetMapper(), v.mapper)
        self.assertNotIn("seyreltilmiş", v.caption.GetInput())

    def test_cancelled_load_raises(self):
        self.w.prefs.big_mesh_faces = 100
        orig = g.PolyMeshData

        class Slow(orig):
            def __init__(s, d, scale, pr, big):
                pr(0.1, "x")
                raise g.bigmesh.LoadCancelled("iptal")
        g.PolyMeshData = Slow
        try:
            with self.assertRaises(g.bigmesh.LoadCancelled):
                self.w._load_polymesh(self.d)
        finally:
            g.PolyMeshData = orig


if __name__ == "__main__":
    unittest.main()
