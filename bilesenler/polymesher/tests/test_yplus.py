"""pmgui.yplus: EWT wall law, first height estimate, first cell heights and y+ of a case (ascii, binary, decomposed)."""
import math
import os
import shutil
import sys
import tempfile
import unittest

import numpy as np

REPO = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, REPO)

from pmgui import yplus  # noqa: E402
from pmgui.meshio_poly import build_polymesh, write_openfoam_polymesh  # noqa: E402

NU, UTAU, H1 = 1e-5, 2.0, 1e-5
HEAD = "FoamFile\n{\n    version 2.0;\n    format %s;\n    arch \"LSB;label=32;scalar=64\";\n    class vol%sField;\n    object %s;\n}\n// *** //\n"


def channel(heights, nx=3, ny=2, dx=1e-3):
    """Boxes stacked in z with the given heights; patches: taban (z-, wall), ust (z+), yan (sides)."""
    z = np.concatenate([[0.0], np.cumsum(heights)])
    nz = len(heights)
    pts = [(i * dx, j * dx, z[k]) for k in range(nz + 1) for j in range(ny + 1) for i in range(nx + 1)]

    def p(i, j, k):
        return k * (nx + 1) * (ny + 1) + j * (nx + 1) + i
    cells = [[[p(i, j, k), p(i, j + 1, k), p(i + 1, j + 1, k), p(i + 1, j, k)],
              [p(i, j, k + 1), p(i + 1, j, k + 1), p(i + 1, j + 1, k + 1), p(i, j + 1, k + 1)],
              [p(i, j, k), p(i, j, k + 1), p(i, j + 1, k + 1), p(i, j + 1, k)],
              [p(i + 1, j, k), p(i + 1, j + 1, k), p(i + 1, j + 1, k + 1), p(i + 1, j, k + 1)],
              [p(i, j, k), p(i + 1, j, k), p(i + 1, j, k + 1), p(i, j, k + 1)],
              [p(i, j + 1, k), p(i, j + 1, k + 1), p(i + 1, j + 1, k + 1), p(i + 1, j + 1, k)]]
             for k in range(nz) for j in range(ny) for i in range(nx)]

    def side(_c, f):
        zs = {round(pts[v][2], 12) for v in f}
        return "taban" if zs == {0.0} else "ust" if zs == {round(z[-1], 12)} else "yan"
    return build_polymesh(pts, cells, side, {"taban": "wall", "ust": "patch", "yan": "symmetry"}), z


def write_field(path, name, internal, walls, binary):
    """walls: {patch: array}; every other patch gets zeroGradient (no value entry)."""
    vec = internal.ndim == 2

    def lst(a):
        k = "vector" if vec else "scalar"
        if binary:
            return f"nonuniform List<{k}> \n{len(a)}\n(".encode() + a.astype("<f8").tobytes() + b")"
        rows = "\n".join("(%.17g %.17g %.17g)" % tuple(r) if vec else "%.17g" % r for r in a)
        return f"nonuniform List<{k}> \n{len(a)}\n(\n{rows}\n)\n".encode()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write((HEAD % ("binary" if binary else "ascii", "Vector" if vec else "Scalar", name)).encode())
        f.write(b"dimensions [0 0 0 0 0 0 0];\ninternalField   " + lst(internal) + b";\nboundaryField\n{\n")
        for n in ("ust", "yan"):
            f.write(f"    {n}\n    {{\n        type zeroGradient;\n    }}\n".encode())
        for n, a in walls.items():
            f.write(f"    {n}\n    {{\n        type fixedValue; // value uniform 7;\n        value ".encode() + lst(a) + b";\n    }\n")
        f.write(b"}\n")


def write_case(case, heights, time="0.5", binary=False, ewt=True, fields=("U", "k", "yPlus")):
    """Case with the exact EWT profile U = u_tau u+(y+), constant k: every number of the report is known."""
    mesh, z = channel(heights)
    write_openfoam_polymesh(mesh, os.path.join(case, "constant", "polyMesh"))
    if ewt is not None:
        with open(os.path.join(case, "constant", "turbulenceProperties"), "w") as f:
            f.write("RAS\n{\n    RASModel  %s;\n}\n" % ("fgmEWTKEpsilon" if ewt else "kEpsilon"))
    zc = np.repeat(0.5 * (z[1:] + z[:-1]), mesh.n_cells // len(heights))
    yp = zc * UTAU / NU
    U = np.zeros((mesh.n_cells, 3))
    U[:, 0] = UTAU * yplus.u_plus(yp)
    n = mesh.patches[mesh.patch_index("taban")].size
    data = {"U": (U, np.zeros((n, 3))), "k": (np.full(mesh.n_cells, UTAU ** 2), np.zeros(n)),
            "yPlus": (np.zeros(mesh.n_cells), np.full(n, yp[0]))}
    for name in fields:
        write_field(os.path.join(case, time, name), name, data[name][0], {"taban": data[name][1]}, binary)
    return yp[0]


class TestLaw(unittest.TestCase):
    def test_limits_and_inverse(self):
        self.assertAlmostEqual(float(yplus.u_plus(0.1)), 0.1, places=6)
        self.assertAlmostEqual(float(yplus.u_plus(300.0)), math.log(9.8 * 300) / 0.41, places=3)
        y = np.array([0.0, 1e-3, 1.0, 5.0, 11.0, 30.0, 500.0])
        np.testing.assert_allclose(yplus.y_plus_from_re(y * yplus.u_plus(y)), y, rtol=1e-9, atol=1e-12)


class TestSuggest(unittest.TestCase):
    def test_duct_by_hand(self):
        s = yplus.suggest(50, 0.02, "duct", 1.0, 1.2, rho=1.0, mu=1e-5)       # Re = 1e5
        f = (0.79 * math.log(1e5) - 1.64) ** -2
        ut = 50 * math.sqrt(f / 8)
        self.assertAlmostEqual(s["reynolds"], 1e5)
        self.assertAlmostEqual(s["h1_m"], 2 * 1e-5 / ut)            # y+ belongs to the cell centre, h1 / 2
        self.assertAlmostEqual(0.018, f, delta=0.0003)              # Moody chart, smooth, Re 1e5
        self.assertAlmostEqual(s["total_m"], sum(s["h1_m"] * 1.2 ** i for i in range(s["layers"])))
        # the stack covers y+ 110 (Re_y 200), one layer less does not
        self.assertGreaterEqual(s["total_m"] * ut / 1e-5, 200 / math.sqrt(1 / 0.3))
        self.assertLess((s["total_m"] - s["h1_m"] * 1.2 ** (s["layers"] - 1)) * ut / 1e-5, 200 / math.sqrt(1 / 0.3))

    def test_target_scales_and_plate(self):
        a = yplus.suggest(50, 1.0, "plate", 1.0, temperature=300, pressure=101325)
        b = yplus.suggest(50, 1.0, "plate", 5.0, temperature=300, pressure=101325)
        self.assertAlmostEqual(b["h1_m"] / a["h1_m"], 5.0)
        self.assertAlmostEqual(a["rho_kg_m3"], 1.177, places=2)
        self.assertAlmostEqual(a["mu_Pa_s"], 1.846e-5, delta=2e-8)
        self.assertGreaterEqual(b["layers"], yplus.CELLS_REY)

    def test_bad_input(self):
        for kw in ({"speed": 0, "length": 1, "rho": 1, "mu": 1}, {"speed": 1, "length": 1},
                   {"speed": 1, "length": 1, "temperature": -5, "pressure": 1e5},
                   {"speed": 1, "length": 1, "rho": 1, "mu": 1, "target": 0}, {"speed": 1, "length": 1, "rho": 1, "mu": 1, "kind": "x"}):
            with self.assertRaises(yplus.YPlusError):
                yplus.suggest(**kw)


class TestCase(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="pm_yplus_")
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        self.heights = [H1 * 1.2 ** i for i in range(16)]

    def expected_cells(self):
        z = np.concatenate([[0], np.cumsum(self.heights)])
        return int((0.5 * (z[1:] + z[:-1]) * UTAU / NU < 200).sum())

    def test_heights_yplus_and_column(self):
        for binary in (False, True):
            case = os.path.join(self.d, str(binary))
            yp = write_case(case, self.heights, binary=binary)
            self.assertAlmostEqual(yp, 1.0)
            r = yplus.check_case(case)
            p, = r["patches"]
            self.assertEqual((p["patch"], p["faces"], r["time"], r["ewt"], r["yplus_source"]), ("taban", 6, "0.5", True, "solver"))
            self.assertAlmostEqual(p["h1_um"]["p50"], 10.0, places=6)
            self.assertAlmostEqual(p["h1_within_10pct_area"], 1.0)
            self.assertAlmostEqual(p["yplus"]["p95"], 1.0)
            self.assertAlmostEqual(r["h1_next_um"], 10.0, places=6)
            self.assertAlmostEqual(yplus.check_case(case, target=5)["h1_next_um"], 50.0, places=5)
            self.assertEqual(p["cells_rey200"]["p50"], self.expected_cells())
            self.assertIn("taban", yplus.report_text(r))

    def test_states(self):
        for h1, state in ((H1 * 0.9, "resolved"), (H1 * 4, "sublayer"), (H1 * 15, "buffer"), (H1 * 80, "log")):
            case = os.path.join(self.d, state)
            write_case(case, [h1, h1])
            self.assertEqual(yplus.check_case(case)["patches"][0]["state"], state)

    def test_yplus_from_velocity(self):
        write_case(self.d, self.heights, fields=("U",))
        r = yplus.check_case(self.d, nu=NU)
        self.assertEqual(r["yplus_source"], "U + nu")
        self.assertAlmostEqual(r["patches"][0]["yplus"]["p50"], 1.0, places=6)
        self.assertNotIn("yplus", yplus.check_case(self.d)["patches"][0])   # nu unknown: heights only

    def test_mesh_only(self):
        write_case(self.d, self.heights, ewt=None, fields=())
        for path in (self.d, os.path.join(self.d, "constant", "polyMesh")):
            r = yplus.check_case(path)
            self.assertIsNone(r["yplus_source"])
            self.assertNotIn("h1_next_um", r)
            self.assertIn("yalnız ilk katman", yplus.report_text(r))

    def test_decomposed_newer_time_wins(self):
        write_case(self.d, self.heights, time="0.5")
        for i in range(2):
            write_case(os.path.join(self.d, f"processor{i}"), [H1 * 4] * 3, time="0.7")
        r = yplus.check_case(self.d)
        self.assertEqual((r["time"], r["parallel_parts"], r["patches"][0]["faces"]), ("0.7", 2, 12))
        self.assertAlmostEqual(r["patches"][0]["yplus"]["p50"], 4.0)
        self.assertEqual(yplus.check_case(self.d, time="0.50")["parallel_parts"], 0)

    def test_errors_are_clear(self):
        write_case(self.d, self.heights)
        with self.assertRaisesRegex(yplus.YPlusError, "0.9"):
            yplus.check_case(self.d, time="0.9")
        with self.assertRaisesRegex(yplus.YPlusError, "yok_boyle.*taban"):
            yplus.check_case(self.d, patches=["yok_boyle"])
        fn = os.path.join(self.d, "0.5", "yPlus")
        with open(fn, "rb") as f:
            b = f.read()
        with open(fn, "wb") as f:
            f.write(b[:-40])   # a file still being written
        with self.assertRaisesRegex(yplus.YPlusError, "yPlus"):
            yplus.check_case(self.d)

    def test_command_line(self):
        self.assertEqual(yplus.main(["denetle", os.path.join(self.d, "yok")]), 2)
        self.assertEqual(yplus.main(["oner", "--hiz", "50", "--boy", "0.02", "--sicaklik", "470", "--basinc", "370000"]), 0)


if __name__ == "__main__":
    unittest.main()
