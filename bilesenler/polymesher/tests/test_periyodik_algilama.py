"""Periodic pair detection of the GUI on display tessellations (no backend, no window).

A 45 degree sector about the x axis: the side face lies in the x-r plane between r = 20 and an arc of radius 100.
The two sides are tessellated independently (the arc is split at different points, as OpenCASCADE does for a planar
face and its BSpline copy), so their chord polygons differ by up to the sagitta of one segment. The exact sagitta,
CAD face centre and area are closed forms of the construction."""
import os
import sys
import unittest

import numpy as np

REPO = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, REPO)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    import polymesher_gui as g  # noqa: E402
except ImportError as e:  # PyQt5 / vtk missing
    g = None
    SKIP = str(e)

RA, XC, YC = 100.0, 60.0, -28.0  # arc of the top boundary: centre (XC, YC) in the x-r plane, radius RA
R0, X1 = 20.0, 120.0  # bottom r and the length of the side face
ANG = -45.0  # side 2 = side 1 rotated about +x by ANG


def top(x):
    return YC + np.sqrt(RA * RA - (x - XC) ** 2)


def side_xr(nseg, phase, rows=6):
    """Structured tessellation of the side face in (x, r): columns at the arc points (equal angle steps, shifted by
    phase steps), rows from r = R0 to the arc."""
    a0, a1 = np.arctan2(top(0.0) - YC, 0.0 - XC), np.arctan2(top(X1) - YC, X1 - XC)
    s = np.unique(np.clip(np.concatenate([[0.0], (np.arange(nseg + 1) + phase) / nseg, [1.0]]), 0.0, 1.0))
    ang = a0 + (a1 - a0) * s
    xs = XC + RA * np.cos(ang)
    P, T = [], []
    for x in xs:
        for k in range(rows + 1):
            P.append((x, R0 + (top(x) - R0) * k / rows))
    n = rows + 1
    for i in range(len(xs) - 1):
        for k in range(rows):
            a, b, c, d = i * n + k, (i + 1) * n + k, (i + 1) * n + k + 1, i * n + k + 1
            T += [(a, b, c), (a, c, d)]
    return np.array(P), np.array(T)


def to_3d(P, deg, shift=0.0):
    th = np.radians(deg)
    return np.stack([P[:, 0] + shift, P[:, 1] * np.cos(th), P[:, 1] * np.sin(th)], 1)


def exact_face():
    """Area and centroid (x, r) of the exact side face (fine quadrature)."""
    x = np.linspace(0.0, X1, 200001)
    h = top(x) - R0
    area = np.trapezoid(h, x)
    return area, np.trapezoid(h * x, x) / area, np.trapezoid(0.5 * (top(x) ** 2 - R0 ** 2), x) / area


@unittest.skipIf(g is None, "PyQt5 / vtk missing")
class PeriodicDetection(unittest.TestCase):
    def build(self, nseg=8, shift=0.0, cad=True):
        Pa, Ta = side_xr(nseg, 0.0)
        Pb, Tb = side_xr(nseg, 0.5)  # independent tessellation: arc split half a step later
        V = np.vstack([to_3d(Pa, 0.0), to_3d(Pb, ANG, shift)])
        T = np.vstack([Ta, Tb + len(Pa)])
        F = np.array([1] * len(Ta) + [2] * len(Tb))
        diag = float(np.linalg.norm(V.max(0) - V.min(0)))
        A, B = g.SideGeom(V, T, F, [1], diag), g.SideGeom(V, T, F, [2], diag)
        A.bbox_centre = B.bbox_centre = (V.max(0) + V.min(0)) / 2
        if cad:
            area, cx, cr = exact_face()
            ca = to_3d(np.array([[cx, cr]]), 0.0)[0]
            cb = to_3d(np.array([[cx, cr]]), ANG, shift)[0]
            A.cad, B.cad = [(1, ca, area)], [(2, cb, area)]
        return A, B, diag

    def test_sagitta_estimate(self):
        A, _, _ = self.build()
        a0, a1 = np.arctan2(top(0.0) - YC, -XC), np.arctan2(top(X1) - YC, X1 - XC)
        phi = abs(a1 - a0) / 8
        exact = RA * (1 - np.cos(phi / 2))
        self.assertGreater(A.sag, 0.8 * exact)
        self.assertLess(A.sag, 1.3 * exact)

    def test_chord_error_is_not_a_mismatch(self):
        """The two chord polygons differ by more than PER_TOL x diagonal, the geometry is periodic: detected."""
        for cad in (False, True):
            A, B, diag = self.build(cad=cad)
            mx, _ = g.residual(g.rodrigues([1, 0, 0], np.radians(ANG)), np.zeros(3), A, B)
            self.assertGreater(mx, g.PER_TOL * diag)  # the old test (no tessellation allowance) refused this pair
            r = g.detect_periodic(A, B)
            self.assertTrue(r["ok"], r["note"])
            self.assertEqual(r["kind"], "rotational")
            self.assertAlmostEqual(r["angle"], ANG, places=6)
            self.assertEqual(r["n"], 8)
            np.testing.assert_allclose(r["axis"], [1, 0, 0], atol=1e-9)
            np.testing.assert_allclose(r["origin"], [0, 0, 0], atol=1e-6 * diag)
            self.assertEqual(r["cad_ok"], True if cad else None)

    def test_real_offset_is_refused(self):
        """Side 2 moved 0.5 along the axis: not periodic; the note names the face and the CAD test fails."""
        A, B, diag = self.build(nseg=40, shift=0.5)
        r = g.detect_periodic(A, B)
        self.assertFalse(r["ok"])
        self.assertIs(r["cad_ok"], False)
        self.assertIn("eşi bulunmayan yüz(ler): 1", r["note"])

    def test_cad_rescues_coarse_display(self):
        """Very coarse display tessellation, exact CAD faces pair up: accepted with a note."""
        A, B, diag = self.build(nseg=6)
        A.sag = B.sag = 0.0  # as if the estimate missed the chord error
        r = g.detect_periodic(A, B)
        self.assertTrue(r["ok"], r["note"])
        self.assertTrue(r["warn"])

    def test_corner_is_not_a_curve(self):
        """Field case: two straight CAD edges (93.75 and 28 long) meeting at 30 deg on a planar face. Taking the corner
        for a coarse arc gave a sagitta of 6.1 and an allowance of 9.4; a corner has no chord error."""
        c30, s30 = np.cos(np.radians(30)), np.sin(np.radians(30))
        poly = np.array([[0, 0], [93.75, 0], [93.75 + 28 * c30, 28 * s30], [60, 40], [0, 40]], dtype=float)
        V = np.vstack([np.c_[poly, np.zeros(len(poly))], [[poly[:, 0].mean(), poly[:, 1].mean(), 0.0]]])
        n = len(poly)
        T = np.array([(i, (i + 1) % n, n) for i in range(n)])
        self.assertLess(g.tess_sagitta(V, T, np.ones(len(T), dtype=int)), 1e-12)

    def test_tilted_axis_snapped_to_x(self):
        """The rotation reported in the field case (axis 0.006 rad off x, pivot 0.24 off the axis): the cleanest
        variant tried first is the exact x axis through the origin with 360/8."""
        v = g._clean_variants([0.999979, 0.0, -0.006483], np.array([0.0, 0.002715, -0.239166]), -44.99, 158.0)
        uc, pc, ac = v[0]
        np.testing.assert_allclose(uc, [1, 0, 0])
        np.testing.assert_allclose(pc, [0, 0, 0])
        self.assertEqual(ac, -45.0)
        R, t = g.spec_to_rt({"kind": "rotational", "axis": [0.999979, 0.0, -0.006483],
                             "origin": [0.0, 0.002715, -0.239166], "angle": -45.0})
        A, B, diag = self.build()
        c = g.pair_cad_test(R, t, A, B)
        self.assertFalse(c[0])  # the tilted axis moves the face centre beyond the backend's tolerance

    def test_cad_pair_check(self):
        R = g.rodrigues([1, 0, 0], np.radians(ANG))
        ca = [(1, np.array([10.0, 30.0, 0.0]), 5.0), (2, np.array([50.0, 40.0, 0.0]), 7.0)]
        cb = [(11, R @ c, ar) for _, c, ar in ca[::-1]]
        ok, worst, msgs = g.cad_pair_check(R, np.zeros(3), ca, cb, 150.0)
        self.assertTrue(ok, msgs)
        self.assertLess(worst, 1e-9)
        cb2 = [(11, R @ ca[0][1], 5.0), (12, R @ ca[1][1], 7.5)]  # area differs by 7 %
        ok, _, msgs = g.cad_pair_check(R, np.zeros(3), ca, cb2, 150.0)
        self.assertFalse(ok)
        self.assertIn("2", msgs[0])
        ok, _, msgs = g.cad_pair_check(R, np.zeros(3), ca, cb[:1], 150.0)
        self.assertFalse(ok)
        self.assertIn("CAD yüz sayıları farklı", msgs[0])


if __name__ == "__main__":
    unittest.main()
