"""Analytic / geometric fixtures for pmgui.quality (python3 -m unittest tests.test_quality_fixtures; pytest works too).

Every expected value is derived by hand from the geometry of the fixture (derivation in the comments), not by
re-running the formula under test.  Meshes are built in code (pmgui.meshio_poly.build_polymesh).
"""
import hashlib
import math
import os
import sys
import tempfile
import threading
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pmgui import quality as Q  # noqa: E402
from pmgui.meshio_poly import (PolyMesh, Patch, build_polymesh, mesh_fingerprint, read_openfoam_polymesh,  # noqa: E402
                               validate_mesh, write_openfoam_polymesh, CELL_TYPE_NAMES, POLYPRISM, POLYHEDRON)


# ------------------------------------------------------------------------------------------- cell builders
def hex_faces(v):
    """Outward faces of a hex with vertices v[0..7] (bottom 0-3 counter-clockwise seen from +z, top 4-7)."""
    a = v
    return [[a[0], a[3], a[2], a[1]], [a[4], a[5], a[6], a[7]], [a[0], a[1], a[5], a[4]],
            [a[1], a[2], a[6], a[5]], [a[2], a[3], a[7], a[6]], [a[3], a[0], a[4], a[7]]]


def tet_faces(v):
    """Outward faces of a positively oriented tet (v3 on the positive side of v0 v1 v2)."""
    a, b, c, d = v
    return [[a, c, b], [a, b, d], [b, c, d], [c, a, d]]


def prism_faces(bottom, top):
    """Polygonal prism: bottom n-gon counter-clockwise seen from +z, top above it in the same order."""
    n = len(bottom)
    f = [list(reversed(bottom)), list(top)]
    for i in range(n):
        j = (i + 1) % n
        f.append([bottom[i], bottom[j], top[j], top[i]])
    return f


def positive_tet(points, v):
    a, b, c, d = (np.asarray(points[i], float) for i in v)
    return v if np.dot(np.cross(b - a, c - a), d - a) > 0 else [v[0], v[2], v[1], v[3]]


def box_points(x0, x1, y0, y1, z0, z1):
    return [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0), (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]


def single(points, faces, patch="walls"):
    return build_polymesh(points, [faces], lambda c, f: patch)


def cell_value(mesh, metric, cell=0, **opt):
    r = Q.evaluate_cells(mesh, metric, **opt)
    i = int(np.flatnonzero(r.ids == cell)[0])
    return r.values[i], int(r.status[i]), r


def regular_tet_mesh():
    # vertices of a cube corner set: all six edges have length 2*sqrt(2)
    pts = [(1, 1, 1), (1, -1, -1), (-1, 1, -1), (-1, -1, 1)]
    return single(pts, tet_faces(positive_tet(pts, [0, 1, 2, 3])))


def axis_tet_mesh(h):
    """Equilateral base (side 1) in z=0, apex at height h above the base centroid."""
    r = 1.0 / math.sqrt(3.0)
    pts = [(r, 0, 0), (r * math.cos(2 * math.pi / 3), r * math.sin(2 * math.pi / 3), 0),
           (r * math.cos(4 * math.pi / 3), r * math.sin(4 * math.pi / 3), 0), (0, 0, h)]
    return single(pts, tet_faces(positive_tet(pts, [0, 1, 2, 3])))


def axis_tet_equivolume(h):
    """Hand derivation: base circumradius r_b^2 = 1/3, the circumcentre lies on the axis at z0 with
    r_b^2 + z0^2 = (h - z0)^2  ->  R = (h^2 + r_b^2) / (2h);  V = (sqrt(3)/4) h / 3;
    V_opt (equilateral tet of circumradius R) = 8 sqrt(3) R^3 / 27;  skew = (V_opt - V) / V_opt."""
    R = (h * h + 1.0 / 3.0) / (2.0 * h)
    V = math.sqrt(3.0) / 4.0 * h / 3.0
    Vopt = 8.0 * math.sqrt(3.0) / 27.0 * R ** 3
    return (Vopt - V) / Vopt


def two_cells_x(second_points_fn=None, left="left", right="right"):
    """Unit cube [0,1]^3 and a second hex on [1,2] (optionally deformed) sharing the face x = 1."""
    orig = box_points(0, 1, 0, 1, 0, 1) + [(2, 0, 0), (2, 1, 0), (2, 1, 1), (2, 0, 1)]
    p = [second_points_fn(q) if (second_points_fn and q[0] == 2) else q for q in orig]
    c0 = hex_faces([0, 1, 2, 3, 4, 5, 6, 7])
    c1 = hex_faces([1, 8, 9, 2, 5, 11, 10, 6])

    def patch(c, f):
        xs = [orig[i][0] for i in f]
        if max(xs) == 0:
            return left
        if min(xs) == 2:
            return right
        return "walls"
    return build_polymesh(p, [c0, c1], patch)


# =========================================================================================== tests
class TestTetrahedra(unittest.TestCase):
    def test_regular_tet(self):
        m = regular_tet_mesh()
        self.assertEqual(CELL_TYPE_NAMES[m.cell_types[0]], "tet")
        # all faces equilateral -> equiangle 0; V = V_opt -> equivolume 0
        self.assertAlmostEqual(cell_value(m, "fluent_equivolume_skewness")[0], 0.0, places=12)
        self.assertAlmostEqual(cell_value(m, "fluent_equiangle_skewness")[0], 0.0, places=12)
        # f_i (centroid -> face centroid) is parallel to the face normal: orthogonality 1; OQ = min(1, 1 - 0)
        self.assertAlmostEqual(cell_value(m, "fluent_orthogonal_quality")[0], 1.0, places=12)
        # edge a = 2 sqrt 2: V = a^3 / (6 sqrt 2) = 8/3
        self.assertAlmostEqual(cell_value(m, "cell_volume")[0], 8.0 / 3.0, places=12)
        # Fluent AR = circumradius / inradius = sqrt(3) / (sqrt(3)/3) = 3
        self.assertAlmostEqual(cell_value(m, "fluent_aspect_ratio")[0], 3.0, places=12)
        self.assertAlmostEqual(cell_value(m, "fluent_edge_ratio")[0], 1.0, places=12)

    def test_flattened_tets(self):
        # regular when h = sqrt(2/3); skewness grows monotonically as the tet is flattened
        prev = -1.0
        for h in (math.sqrt(2.0 / 3.0), 0.5, 0.2, 0.1, 0.02):
            m = axis_tet_mesh(h)
            v = cell_value(m, "fluent_equivolume_skewness")[0]
            self.assertAlmostEqual(v, axis_tet_equivolume(h), places=10, msg=f"h={h}")
            self.assertGreater(v, prev)
            prev = v
            # Fluent Skewness (default tet method = equilateral volume) is the same number for a tet
            self.assertAlmostEqual(cell_value(m, "fluent_skewness")[0], v, places=12)
        self.assertAlmostEqual(axis_tet_equivolume(math.sqrt(2.0 / 3.0)), 0.0, places=12)

    def test_flat_tet_orthogonal_quality_uses_skewness(self):
        # tet rule: OQ = min(orthogonality, 1 - skewness); for h = 0.1, 1 - skew = 0.00556 << orthogonality
        h = 0.1
        m = axis_tet_mesh(h)
        sk = axis_tet_equivolume(h)
        orth = 1.0 - cell_value(m, "fluent_ortho_skew")[0]  # Ortho Skew of a tet = 1 - orthogonality
        self.assertGreater(orth, 1.0 - sk + 0.01)
        self.assertAlmostEqual(cell_value(m, "fluent_orthogonal_quality")[0], 1.0 - sk, places=10)
        self.assertAlmostEqual(cell_value(m, "fluent_inverse_orthogonal_quality")[0], sk, places=10)
        # Ortho Skew (no skewness term for tets) and Inverse OQ are different measures here
        self.assertGreater(abs(cell_value(m, "fluent_ortho_skew")[0] - sk), 0.01)

    def test_sliver_equiangle_vs_equivolume(self):
        # sliver: four points nearly on the unit circle at alternating small heights.  Its faces are right
        # isosceles triangles (45/45/90): equiangle = max((90-60)/120, (60-45)/60) = 0.25, while the volume
        # vanishes -> equivolume -> 1.  Shows why the tet default is the volume method.
        e = 1e-4
        pts = [(1, 0, 0), (-1, 0, 0), (0, 1, e), (0, -1, e)]
        m = single(pts, tet_faces(positive_tet(pts, [0, 1, 2, 3])))
        self.assertAlmostEqual(cell_value(m, "fluent_equiangle_skewness")[0], 0.25, places=6)
        # V = |(-2,0,0).((-1,1,e) x (-1,-1,e))|/6 = 4e/6; circumcentre (0,0,e/2): R^2 = 1 + e^2/4
        R = math.sqrt(1 + e * e / 4)
        expect = 1 - (4 * e / 6) / (8 * math.sqrt(3) / 27 * R ** 3)
        self.assertAlmostEqual(cell_value(m, "fluent_equivolume_skewness")[0], expect, places=12)
        self.assertGreater(expect, 0.9998)
        self.assertGreater(cell_value(m, "fluent_skewness", tet_method="equiangle")[0], 0.2499)
        self.assertLess(cell_value(m, "fluent_skewness", tet_method="equiangle")[0], 0.2501)


class TestHexahedra(unittest.TestCase):
    def test_unit_cube(self):
        m = single(box_points(0, 1, 0, 1, 0, 1), hex_faces(list(range(8))))
        self.assertEqual(CELL_TYPE_NAMES[m.cell_types[0]], "hex")
        self.assertAlmostEqual(cell_value(m, "cell_volume")[0], 1.0, places=14)
        # Fluent guide example: max distance 0.866 (corner), min 0.5 (face) -> 1.732
        self.assertAlmostEqual(cell_value(m, "fluent_aspect_ratio")[0], math.sqrt(3.0), places=12)
        # OpenFOAM: S_k = 2 for every direction -> 1; (1/6) * 6 / 1^(2/3) = 1
        self.assertAlmostEqual(cell_value(m, "of_aspect_ratio")[0], 1.0, places=12)
        self.assertAlmostEqual(cell_value(m, "fluent_orthogonal_quality")[0], 1.0, places=12)
        self.assertAlmostEqual(cell_value(m, "fluent_equiangle_skewness")[0], 0.0, places=12)
        self.assertAlmostEqual(cell_value(m, "of_cell_openness")[0], 0.0, places=14)

    def test_cube_block_determinant(self):
        # 3x3x3 unit cubes: the centre cell has 6 internal axis-aligned unit faces;
        # sum (S/A)(S/A) = 2 I, det = 8, checkMesh normalisation /8 -> 1
        pts, idx = [], {}
        for k in range(4):
            for j in range(4):
                for i in range(4):
                    idx[i, j, k] = len(pts)
                    pts.append((i, j, k))
        cells = []
        for k in range(3):
            for j in range(3):
                for i in range(3):
                    v = [idx[i, j, k], idx[i + 1, j, k], idx[i + 1, j + 1, k], idx[i, j + 1, k],
                         idx[i, j, k + 1], idx[i + 1, j, k + 1], idx[i + 1, j + 1, k + 1], idx[i, j + 1, k + 1]]
                    cells.append(hex_faces(v))
        m = build_polymesh(pts, cells)
        self.assertAlmostEqual(cell_value(m, "of_cell_determinant", cell=13)[0], 1.0, places=12)
        r = Q.evaluate_faces(m, "of_non_orthogonality")
        self.assertAlmostEqual(float(np.nanmax(r.values[r.valid])), 0.0, places=6)

    def test_sheared_hex_pair(self):
        # shear y += x tan(a): the shared face x = 1 keeps the normal (1,0,0); the centres are
        # (0.5, 0.5 + 0.5 t, 0.5) and (1.5, 0.5 + 1.5 t, 0.5) -> d = (1, t, 0) -> non-orthogonality = a.
        # Every face of both cells then has cos(A, f) = cos(A, c) = cos a  ->  OQ (hex) = cos a.
        a = math.radians(30.0)
        t = math.tan(a)
        p = box_points(0, 1, 0, 1, 0, 1) + [(2, 0, 0), (2, 1, 0), (2, 1, 1), (2, 0, 1)]
        p = [(x, y + x * t, z) for (x, y, z) in p]
        m = build_polymesh(p, [hex_faces([0, 1, 2, 3, 4, 5, 6, 7]), hex_faces([1, 8, 9, 2, 5, 11, 10, 6])])
        r = Q.evaluate_faces(m, "of_non_orthogonality", Q.Scope(patches=("internal",)))
        self.assertEqual(r.n, 1)
        self.assertAlmostEqual(r.values[0], 30.0, places=10)
        # the centre line crosses the shared face exactly at its centre -> OpenFOAM skewness 0
        self.assertAlmostEqual(Q.evaluate_faces(m, "of_skewness", Q.Scope(ids=tuple(r.ids))).values[0], 0.0, places=12)
        oq = Q.evaluate_cells(m, "fluent_orthogonal_quality")
        np.testing.assert_allclose(oq.values, math.cos(a), atol=1e-12)
        # the two measures are reported separately: angle in degrees (low good) vs OQ 0..1 (high good)
        self.assertEqual(Q.REGISTRY["of_non_orthogonality"].good_direction, "low")
        self.assertEqual(Q.REGISTRY["fluent_orthogonal_quality"].good_direction, "high")

    def test_stretched_hex(self):
        s = 10.0
        m = single(box_points(0, 1, 0, 1, 0, s), hex_faces(list(range(8))))
        # OpenFOAM: S_x = S_y = 2s, S_z = 2 -> max/min = s; (1/6)(4s + 2)/s^(2/3) = 1.508 < s
        self.assertAlmostEqual(cell_value(m, "of_aspect_ratio")[0], s, places=9)
        # Fluent: half diagonal sqrt(1 + 1 + s^2)/2 over half width 1/2
        self.assertAlmostEqual(cell_value(m, "fluent_aspect_ratio")[0], math.sqrt(2 + s * s), places=10)
        self.assertAlmostEqual(cell_value(m, "fluent_edge_ratio")[0], s, places=12)
        # the three aspect-type measures are different numbers for the same cell
        self.assertNotAlmostEqual(cell_value(m, "of_aspect_ratio")[0], cell_value(m, "fluent_aspect_ratio")[0], 3)

    def test_skewness_by_construction(self):
        # second cell: far face moved by delta in y (affine image of a cube -> centroid (1.5, 0.5 + delta/2, 0.5)).
        # d = (1, delta/2, 0); line meets x = 1 at y = 0.5 + delta/4; face centre y = 0.5 ->
        # |sv| = delta/4; fd = max(0.2|d|, 0.5) = 0.5  ->  skewness = delta/2; angle = atan(delta/2)
        dl = 0.4
        m = two_cells_x(lambda q: (q[0], q[1] + dl, q[2]))
        r = Q.evaluate_faces(m, "of_skewness", Q.Scope(patches=("internal",)))
        self.assertAlmostEqual(r.values[0], dl / 2, places=12)
        r = Q.evaluate_faces(m, "of_non_orthogonality", Q.Scope(patches=("internal",)))
        self.assertAlmostEqual(r.values[0], math.degrees(math.atan(dl / 2)), places=10)


class TestFacesAndPrisms(unittest.TestCase):
    def test_warped_quad(self):
        # saddle quad (+-1, +-1, -+w): by symmetry x_f = 0; the four fan triangles have area sqrt(1 + w^2) each,
        # their area vectors sum to (0, 0, 8)/2 -> |S| = 4 -> flatness = 1/sqrt(1 + w^2).
        # Corner angle: cos = w^2/(1 + w^2) at every corner -> equiangle skew = (90 - theta)/90.
        w = 0.5
        pts = [(-1, -1, -w), (1, -1, w), (1, 1, -w), (-1, 1, w), (-1, -1, 3), (1, -1, 3), (1, 1, 3), (-1, 1, 3)]
        m = single(pts, hex_faces(list(range(8))))
        fid = [i for i in range(m.n_faces) if set(m.face_nodes[m.face_offsets[i]:m.face_offsets[i + 1]]) == {0, 1, 2, 3}][0]
        sc = Q.Scope(ids=(fid,))
        self.assertAlmostEqual(Q.evaluate_faces(m, "of_face_flatness", sc).values[0], 1 / math.sqrt(1 + w * w), places=12)
        theta = math.degrees(math.acos(w * w / (1 + w * w)))
        self.assertAlmostEqual(Q.evaluate_faces(m, "fluent_face_skewness", sc).values[0], (90 - theta) / 90, places=10)
        self.assertAlmostEqual(Q.evaluate_faces(m, "face_area", sc).values[0], 4.0, places=12)
        warp = Q.evaluate_faces(m, "fluent_warp", sc)
        self.assertEqual((warp.n_valid, warp.n_na), (0, 1))  # undocumented formula -> N/A, not a number

    def test_thin_triangular_prism(self):
        t = 0.01
        r = 1 / math.sqrt(3)
        tri = [(r * math.cos(2 * math.pi * k / 3), r * math.sin(2 * math.pi * k / 3)) for k in range(3)]
        pts = [(x, y, 0) for x, y in tri] + [(x, y, t) for x, y in tri]
        m = single(pts, prism_faces([0, 1, 2], [3, 4, 5]))
        self.assertEqual(CELL_TYPE_NAMES[m.cell_types[0]], "prism")
        # OpenFOAM: S_z = 2 (sqrt(3)/4) = 0.866, S_x = sqrt(3) t, S_y = 2t (side normals at 120 deg)
        # -> max/min = (sqrt(3)/2)/(sqrt(3) t) = 1/(2t) = 50 (the hydraulic term is only 5.7)
        self.assertAlmostEqual(cell_value(m, "of_aspect_ratio")[0], 1 / (2 * t), places=8)
        # Fluent: max = sqrt(r^2 + (t/2)^2) (node), min = t/2 (cap)
        self.assertAlmostEqual(cell_value(m, "fluent_aspect_ratio")[0], math.sqrt(1 / 3 + (t / 2) ** 2) / (t / 2),
                               places=8)
        # equilateral caps (60 deg) and rectangles (90 deg): equiangle 0; OQ = min(1, 1 - 0) = 1
        self.assertAlmostEqual(cell_value(m, "fluent_equiangle_skewness")[0], 0.0, places=12)
        self.assertAlmostEqual(cell_value(m, "fluent_orthogonal_quality")[0], 1.0, places=12)

    def bl_stack(self, join=False):
        # 3 layers of a regular-hexagon prism, heights h, 1.2 h, 1.44 h (growth 1.2) on patch 'wall'
        h, g = 0.1, 1.2
        z = [0.0, h, h + g * h, h + g * h + g * g * h]
        ring = [(math.cos(math.pi * k / 3), math.sin(math.pi * k / 3)) for k in range(6)]
        pts = [(x, y, zz) for zz in z for x, y in ring]
        cells = [prism_faces(list(range(6 * l, 6 * l + 6)), list(range(6 * l + 6, 6 * l + 12))) for l in range(3)]
        if join:  # sides 0-1 and 1-2 of the ring become one face with 6 vertices
            cells = [c[:2] + [c[2][:2] + c[3][1:3] + c[2][2:]] + c[4:] for c in cells]

        def patch(c, f):
            zs = [pts[i][2] for i in f]
            return "wall" if max(zs) == 0 else ("top" if min(zs) == z[-1] else "side")
        return build_polymesh(pts, cells, patch)

    def test_three_layer_polygonal_prism_stack(self):
        m = self.bl_stack()
        self.assertTrue(all(CELL_TYPE_NAMES[t] == "polyprism" for t in m.cell_types))
        # size change = neighbour volume ratio = growth ratio 1.2 for every layer
        np.testing.assert_allclose(Q.evaluate_cells(m, "fluent_size_change").values, 1.2, rtol=1e-12)
        # volume ratio of the two internal faces = 1/1.2
        r = Q.evaluate_faces(m, "of_volume_ratio", Q.Scope(patches=("internal",)))
        np.testing.assert_allclose(r.values, 1 / 1.2, rtol=1e-12)
        # boundary-layer scope: 3 strict prism layers grown from 'wall'
        ids, layer = Q.boundary_layer_cells(m, ("wall",))
        self.assertEqual(ids.tolist(), [0, 1, 2])
        self.assertEqual(layer.tolist(), [1, 2, 3])
        self.assertEqual(Q.evaluate_cells(m, "cell_volume", Q.Scope(boundary_layer=("wall",))).n, 3)
        # the same stack with two side quads of every cell joined (concaveFix) is still three layers
        joined = self.bl_stack(join=True)
        ids, layer = Q.boundary_layer_cells(joined, ("wall",))
        self.assertEqual(ids.tolist(), [0, 1, 2])
        self.assertEqual(layer.tolist(), [1, 2, 3])
        # Fluent skewness is not documented for polygonal prisms -> N/A with reason, never 0
        sk = Q.evaluate_cells(m, "fluent_skewness")
        self.assertEqual((sk.n_valid, sk.n_na), (0, 3))
        self.assertIn("polyprism", sk.na_breakdown())
        self.assertTrue(np.all(np.isnan(sk.values)))
        # right prisms: every f_i and c_i is parallel to its face normal -> OQ = 1 (polyhedron rule)
        np.testing.assert_allclose(Q.evaluate_cells(m, "fluent_orthogonal_quality").values, 1.0, atol=1e-12)


class TestInvalidAndNA(unittest.TestCase):
    def test_inverted_cell(self):
        # all faces reversed (pointing inward): volume -1 -> invalid, kept raw, excluded from the statistics
        f = [list(reversed(x)) for x in hex_faces(list(range(8)))]
        m = single(box_points(0, 1, 0, 1, 0, 1), f)
        r = Q.evaluate_cells(m, "cell_volume")
        self.assertEqual((r.n_valid, r.n_invalid), (0, 1))
        self.assertAlmostEqual(r.values[0], -1.0, places=12)
        self.assertIn("negative_volume", r.invalid_breakdown())
        s = r.summary()
        self.assertIsNone(s["min"])
        oq = Q.evaluate_cells(m, "fluent_orthogonal_quality")
        self.assertEqual(oq.n_invalid, 1)
        self.assertEqual(oq.histogram(10).counts.sum(), 0)
        self.assertEqual(len(oq.select(-1e9, 1e9)), 0)
        pyr = Q.evaluate_faces(m, "of_face_pyramids")
        self.assertTrue(np.all(pyr.values < 0))
        self.assertEqual(Q.evaluate_faces(m, "issue_invalid_normals").values.sum(), 6)

    def test_degenerate_zero_area_faces(self):
        # zero-height prism: the three side quads have zero area, the cell has zero volume
        tri = [(0, 0, 0), (1, 0, 0), (0, 1, 0)]
        m = single(tri + tri, prism_faces([0, 1, 2], [3, 4, 5]))
        fa = Q.evaluate_faces(m, "face_area")
        self.assertEqual(fa.n_invalid, 3)
        self.assertEqual(fa.n_valid, 2)
        self.assertIn("degenerate_face", fa.invalid_breakdown())
        for mid in ("fluent_orthogonal_quality", "cell_volume", "of_aspect_ratio", "fluent_aspect_ratio"):
            r = Q.evaluate_cells(m, mid)
            self.assertEqual((r.n_valid, r.n_invalid), (0, 1), mid)

    def test_mixed_mesh_na_by_type(self):
        # hex + pyramid on top (shared quad), a separate tet and a separate polyhedron (cube with a split face)
        pts = box_points(0, 1, 0, 1, 0, 1) + [(0.5, 0.5, 1.6)]
        cells = [hex_faces(list(range(8)))]
        cells.append([[4, 5, 6, 7][::-1], [4, 5, 8], [5, 6, 8], [6, 7, 8], [7, 4, 8]])
        base = len(pts)
        pts += [(3, 0, 0), (4, 0, 0), (3, 1, 0), (3, 0, 1)]
        cells.append(tet_faces(positive_tet(pts, [base, base + 1, base + 2, base + 3])))
        b2 = len(pts)
        pts += box_points(6, 7, 0, 1, 0, 1)
        hf = hex_faces(list(range(b2, b2 + 8)))
        top = hf.pop(1)
        hf += [[top[0], top[1], top[2]], [top[0], top[2], top[3]]]
        cells.append(hf)
        m = build_polymesh(pts, cells)
        self.assertTrue(validate_mesh(m).ok, validate_mesh(m).text())
        types = [CELL_TYPE_NAMES[t] for t in m.cell_types]
        self.assertEqual(types, ["hex", "pyramid", "tet", "polyhedron"])
        sk = Q.evaluate_cells(m, "fluent_skewness")
        self.assertEqual(sk.status.tolist(), [0, 0, 0, 1])
        self.assertEqual(list(sk.na_breakdown()), ["polyhedron"])
        ev = Q.evaluate_cells(m, "fluent_equivolume_skewness")
        self.assertEqual(ev.status.tolist(), [1, 1, 0, 1])
        oq = Q.evaluate_cells(m, "fluent_orthogonal_quality")
        self.assertEqual(oq.n_valid, 4)
        z = oq.by_zone()
        self.assertEqual(z["type:polyhedron"]["count"], 1)
        iso = Q.evaluate_cells(m, "issue_isolated_cells")
        self.assertEqual(iso.values.tolist(), [0, 0, 1, 1])
        self.assertEqual(iso.aggregates["regions"], 3)

    def test_unsupported_and_unknown_metric(self):
        m = regular_tet_mesh()
        for mid in ("fluent_icemcfd_quality", "fluent_aspect_ratio_meshing", "fluent_enhanced_orthogonal_quality"):
            r = Q.evaluate_cells(m, mid)
            self.assertEqual((r.n_valid, r.n_na), (0, 1))
            reason = list(r.na_breakdown().values())[0]["reason"]
            self.assertTrue(len(reason) > 20)
            self.assertFalse(Q.REGISTRY[mid].implemented)
            self.assertTrue(np.all(np.isnan(r.values)))  # never zeros
        with self.assertRaises(Q.UnknownMetricError):
            Q.evaluate_cells(m, "no_such_metric")
        with self.assertRaises(Q.WrongDomainError):
            Q.evaluate_cells(m, "of_skewness")
        with self.assertRaises(Q.WrongDomainError):
            Q.evaluate_faces(m, "cell_volume")

    def test_empty_mesh_and_empty_scope(self):
        m = PolyMesh(np.zeros((0, 3)), np.zeros(1, np.int64), np.zeros(0, np.int64), np.zeros(0, np.int64),
                     np.zeros(0, np.int64), [], 0)
        for mid in ("cell_volume", "fluent_orthogonal_quality", "of_aspect_ratio"):
            r = Q.evaluate_cells(m, mid)
            s = r.summary()
            self.assertEqual((s["count"], s["valid"]), (0, 0))
            self.assertEqual(r.histogram(5).counts.sum(), 0)
            r.to_json()
            r.to_csv()
        r = Q.evaluate_faces(m, "of_non_orthogonality")
        self.assertEqual(r.n, 0)
        m2 = regular_tet_mesh()
        r = Q.evaluate_cells(m2, "cell_volume", Q.Scope(ids=()))
        self.assertEqual(r.n, 0)
        self.assertEqual(r.worst(5)[0].tolist(), [])


class TestScopeHistogramReports(unittest.TestCase):
    def setUp(self):
        self.m = two_cells_x(lambda q: (q[0] + 0.5, q[1] + 0.3, q[2]))

    def test_scope_and_zones(self):
        m = self.m
        r = Q.evaluate_cells(m, "cell_volume", Q.Scope(patches=("left",)))
        self.assertEqual(r.ids.tolist(), [0])
        r = Q.evaluate_faces(m, "face_area", Q.Scope(patches=("right",)))
        self.assertEqual(len(r.ids), 1)
        self.assertEqual(m.face_patch[r.ids[0]], m.patch_index("right"))
        z = Q.evaluate_faces(m, "face_area").by_zone()
        self.assertEqual(set(z), {"internal", "left", "right", "walls"})
        self.assertEqual(z["walls"]["count"], 8)
        zc = Q.evaluate_cells(m, "cell_volume").by_zone()
        self.assertEqual(zc["adjacent:left"]["count"], 1)
        self.assertEqual(zc["type:hex"]["count"], 2)
        r = Q.evaluate_cells(m, "cell_volume", Q.Scope(predicate=lambda mesh, g, ids: g.cell_volumes[ids] > 1.0))
        self.assertEqual(r.ids.tolist(), [1])  # second cell stretched to x = 2.5: volume 1.5

    def test_histogram_conservation_and_selection(self):
        m = TestFacesAndPrisms().bl_stack()
        r = Q.evaluate_faces(m, "face_area")
        for rng in (None, (0.1, 2.0), (2.0, 3.0), (2.598, 2.599)):
            h = r.histogram(4, rng)
            self.assertEqual(int(h.counts.sum()) + h.below + h.above, r.n_valid)
            got = sum(len(r.select_bin(h, k)) for k in range(4))
            self.assertEqual(got, int(h.counts.sum()))
            for k in range(4):
                self.assertEqual(len(r.select_bin(h, k)), h.counts[k])
        # hexagon caps: area 3 sqrt(3)/2 = 2.598...; sides 1 x 0.1, 1 x 0.12, 1 x 0.144
        cap = 3 * math.sqrt(3) / 2
        sel = r.select(cap - 1e-9, cap + 1e-9)
        self.assertEqual(len(sel), 4)  # bottom + top boundary caps and the two internal caps
        ids, vals = Q.evaluate_cells(m, "cell_volume").worst(1)  # volume: high is good -> smallest first
        self.assertEqual(ids.tolist(), [0])

    def test_reports_contain_identity(self):
        with tempfile.TemporaryDirectory() as d:
            pm = os.path.join(d, "constant", "polyMesh")
            write_openfoam_polymesh(self.m, pm)
            m = read_openfoam_polymesh(d)
            np.testing.assert_array_equal(m.face_nodes, self.m.face_nodes)
            np.testing.assert_allclose(m.points, self.m.points)
            # fingerprint definition: sha256 over points|faces|owner|neighbour|boundary bytes
            h = hashlib.sha256()
            for n in ("points", "faces", "owner", "neighbour", "boundary"):
                with open(os.path.join(pm, n), "rb") as f:
                    h.update(f.read())
            self.assertEqual(mesh_fingerprint(d), h.hexdigest())
            r = Q.evaluate_cells(m, "fluent_orthogonal_quality")
            j = r.to_json()
            for key in ('"mesh_fingerprint": "' + h.hexdigest(), '"definition_version"', '"units"', '"scope"',
                        '"timestamp_utc"', '"metric_id": "fluent_orthogonal_quality"'):
                self.assertIn(key, j)
            c = r.to_csv()
            self.assertIn("# mesh_fingerprint: " + h.hexdigest(), c)
            self.assertIn("# definition_version: ", c)
            self.assertEqual(len([l for l in c.splitlines() if l and not l.startswith("#")]), 1 + m.n_cells)

    def test_thread_determinism(self):
        m = TestFacesAndPrisms().bl_stack()
        res = [None] * 4

        def work(i):
            res[i] = Q.evaluate_cells(m, "fluent_orthogonal_quality").values.copy()
        ts = [threading.Thread(target=work, args=(i,)) for i in range(4)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        for r in res[1:]:
            np.testing.assert_array_equal(r, res[0])


class TestValidationAndIssues(unittest.TestCase):
    def test_open_cell_and_free_faces(self):
        m = single(box_points(0, 1, 0, 1, 0, 1), hex_faces(list(range(8))))
        # drop the last boundary face (the face x = 0): the four neighbouring faces each get one free edge
        k = m.n_faces - 1
        m2 = PolyMesh(m.points, m.face_offsets[:k + 1], m.face_nodes[:m.face_offsets[k]], m.owner[:k], m.neighbour,
                      [Patch("walls", "wall", 0, k)], 1)
        rep = validate_mesh(m2)
        self.assertFalse(rep.ok)
        self.assertIn("cell_not_closed", [e.code for e in rep.errors])
        ff = Q.evaluate_faces(m2, "issue_free_faces")
        self.assertEqual(int(ff.values.sum()), 4)
        self.assertEqual(int(np.count_nonzero(ff.values)), 4)
        self.assertEqual(Q.evaluate_faces(m2, "issue_multi_faces").values.sum(), 0)

    def test_connectivity_errors_reported(self):
        m = two_cells_x()
        bad = PolyMesh(m.points, m.face_offsets, m.face_nodes, m.owner, m.neighbour + 5, m.patches, 2)
        self.assertIn("neighbour_index", [e.code for e in validate_mesh(bad).errors])
        gap = PolyMesh(m.points, m.face_offsets, m.face_nodes, m.owner, m.neighbour,
                       [Patch(p.name, p.type, p.start + 1, p.size) for p in m.patches], 2)
        self.assertIn("patch_coverage", [e.code for e in validate_mesh(gap).errors])
        self.assertTrue(validate_mesh(m).ok)

    def test_cells_with_fewer_than_four_faces_are_invalid(self):
        """WP4 (v33.1): a cell with 2 or 3 faces is a zero-thickness sheet, never valid (polyMesher CHECK 'yuz_az_hucre')."""
        # two faces (different vertex sets) around one cell: not a closed polyhedron
        pts = [(0, 0, 0), (1, 0, 0), (0, 1, 0), (1, 1, 0)]
        two = single(pts, [[0, 1, 2], [0, 2, 3]])
        rep = validate_mesh(two, topology=False)
        self.assertFalse(rep.ok)
        self.assertEqual([e.count for e in rep.errors if e.code == "cell_faces"], [1])
        # the zero-thickness sheet itself (two faces on the same vertex set) is merged by build_polymesh into one
        # internal face of one cell with itself: invalid as well
        sheet = single(pts[:3], [[0, 1, 2], [0, 2, 1]])
        self.assertFalse(validate_mesh(sheet, topology=False).ok)
        # three faces around one corner point: also not a closed polyhedron
        pts3 = [(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)]
        three = single(pts3, [[0, 2, 1], [0, 1, 3], [0, 3, 2]])
        self.assertIn("cell_faces", [e.code for e in validate_mesh(three, topology=False).errors])
        # a tetrahedron (4 faces) is not flagged
        tet = single(pts3, tet_faces([0, 1, 2, 3]))
        self.assertNotIn("cell_faces", [e.code for e in validate_mesh(tet, topology=False).errors + validate_mesh(tet, topology=False).warnings])

    def test_registry_lists_every_ui_name(self):
        cell_list = ["Orthogonal", "Skewness", "Volume", "Size Change", "Aspect Ratio", "ICEMCFD"]
        panel = ["Orthogonal Quality", "Skewness", "Size Change", "Edge Ratio", "Aspect Ratio", "Squish", "Warp",
                 "Dihedral Angle", "ICEMCFD Quality", "Ortho Skew", "FLUENT Aspect Ratio", "Inverse Orthogonal Quality"]
        self.assertEqual([n for n, _ in Q.UI_CELL_QUALITY_MEASURES], cell_list)
        self.assertEqual([n for n, _ in Q.UI_QUALITY_MEASURE_PANEL], panel)
        self.assertEqual([n for n, _, _ in Q.UI_TET_SKEWNESS_METHODS],
                         ["Equilateral Volume Deviation", "Normalized Equiangle Deviation"])
        for _, mid in Q.UI_CELL_QUALITY_MEASURES + Q.UI_QUALITY_MEASURE_PANEL + Q.UI_FACE_QUALITY_MEASURES:
            self.assertIn(mid, Q.REGISTRY)
        for _, mid in Q.UI_DIAGNOSTIC_ISSUES:
            self.assertTrue(mid is None or mid in Q.REGISTRY)
        # different names never share an evaluator (Aspect Ratio / FLUENT Aspect Ratio / Edge Ratio ...)
        evs = [d.evaluator for d in Q.REGISTRY.values() if d.implemented]
        self.assertEqual(len(evs), len(set(map(id, evs))))
        for d in Q.REGISTRY.values():
            self.assertIn(d.good_direction, ("high", "low"))
            self.assertIn(d.entity_domain, ("cell", "face", "boundary-face"))
            self.assertTrue(d.provenance.get("section"))
            if not d.implemented:
                self.assertTrue(d.provenance.get("na_reason"))


if __name__ == "__main__":
    unittest.main()
