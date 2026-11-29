"""Binary mesh output (cfg `meshFormat binary`, the default since v27.1): pmgui reads the binary OpenFOAM polyMesh like
the ASCII one, the structure checks accept both OpenFOAM and Fluent binary files, and the GUI setting writes the cfg line
only when it differs from the default (binary).  Qt-free.  The binary files are written here with struct, in the layout
polyMesher.cpp writes (OpenFOAM: LSB, label 32, scalar 64, faceCompactList; Fluent: 3010 / 2013 sections).
tests/data/openfoam1912_binary: polyMesh files written by OpenFOAM v1912 itself (blockMesh, writeFormat binary): banner,
"// * * *" divider after the header, an empty neighbour list written as "0" without parentheses."""
import os
import shutil
import struct
import sys
import tempfile
import unittest

import numpy as np

REPO = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, REPO)
from pmgui import meshio_poly as mp, rev_checks, run_settings as rs  # noqa: E402

CUBE = [[0, 1, 2, 3], [4, 7, 6, 5], [0, 4, 5, 1], [1, 5, 6, 2], [2, 6, 7, 3], [3, 7, 4, 0]]  # outward for the unit cube


def two_hex():
    pts = [(x, y, z) for z in (0, 1) for y in (0, 1) for x in (0, 1, 2)]  # 12 points, 3 x 2 x 2
    idx = lambda i, j, k: i + 3 * j + 6 * k  # noqa: E731
    cells = []
    for i in (0, 1):
        v = [idx(i, 0, 0), idx(i + 1, 0, 0), idx(i + 1, 1, 0), idx(i, 1, 0),
             idx(i, 0, 1), idx(i + 1, 0, 1), idx(i + 1, 1, 1), idx(i, 1, 1)]
        cells.append([[v[a] for a in f] for f in CUBE])
    return mp.build_polymesh(pts, cells)


HDR = ('FoamFile\n{\n    version     2.0;\n    format      binary;\n    arch        "LSB;label=32;scalar=64";\n'
       '    class       %s;\n%s    location    "constant/polyMesh";\n    object      %s;\n}\n\n')


def write_binary_polymesh(m, d):
    os.makedirs(d, exist_ok=True)
    note = f'    note        "nPoints:{m.n_points} nCells:{m.n_cells} nFaces:{m.n_faces} nInternalFaces:{m.n_internal}";\n'

    def w(name, cls, body, nt=""):
        with open(os.path.join(d, name), "wb") as f:
            f.write((HDR % (cls, nt, name)).encode() + body)

    lst = lambda n, raw: b"%d\n(" % n + raw + b")\n"  # noqa: E731
    w("points", "vectorField", lst(m.n_points, np.asarray(m.points, "<f8").tobytes()))
    w("faces", "faceCompactList", lst(m.n_faces + 1, np.asarray(m.face_offsets, "<i4").tobytes()) + b"\n" +
      lst(len(m.face_nodes), np.asarray(m.face_nodes, "<i4").tobytes()))
    w("owner", "labelList", lst(len(m.owner), np.asarray(m.owner, "<i4").tobytes()), note)
    w("neighbour", "labelList", lst(len(m.neighbour), np.asarray(m.neighbour, "<i4").tobytes()), note)
    mp.write_openfoam_polymesh(m, d + "_ascii_tmp")
    txt = open(os.path.join(d + "_ascii_tmp", "boundary")).read().replace(
        "format      ascii;", 'format      binary;\n    arch        "LSB;label=32;scalar=64";')
    open(os.path.join(d, "boundary"), "w", newline="\n").write(txt)


class OpenFoamBinary(unittest.TestCase):
    def test_roundtrip_equals_ascii(self):
        m = two_hex()
        with tempfile.TemporaryDirectory() as t:
            a = os.path.join(t, "a", "constant", "polyMesh")
            b = os.path.join(t, "b", "constant", "polyMesh")
            mp.write_openfoam_polymesh(m, a)
            write_binary_polymesh(m, b)
            A, B = mp.read_openfoam_polymesh(os.path.join(t, "a")), mp.read_openfoam_polymesh(os.path.join(t, "b"))
            self.assertTrue(np.array_equal(A.points, B.points))
            for k in ("face_offsets", "face_nodes", "owner", "neighbour"):
                self.assertTrue(np.array_equal(getattr(A, k), getattr(B, k)), k)
            self.assertEqual([(p.name, p.type, p.start, p.size) for p in A.patches],
                             [(p.name, p.type, p.start, p.size) for p in B.patches])
            r = rev_checks.check_polymesh(b, deep=True)
            self.assertTrue(r["ok"], r)
            self.assertEqual((r["nPoints"], r["nCells"], r["nFaces"]), (12, 2, 11))

    def test_big_endian_and_label64(self):
        m = two_hex()
        with tempfile.TemporaryDirectory() as t:
            d = os.path.join(t, "constant", "polyMesh")
            write_binary_polymesh(m, d)
            # rewrite owner as MSB / label 64
            p = os.path.join(d, "owner")
            raw = open(p, "rb").read()
            raw = raw[:raw.index(b"}") + 1].replace(b"LSB;label=32", b"MSB;label=64") + b"\n\n" + \
                b"%d\n(" % len(m.owner) + np.asarray(m.owner, ">i8").tobytes() + b")\n"
            open(p, "wb").write(raw)
            self.assertTrue(np.array_equal(mp.read_openfoam_polymesh(t).owner, m.owner))

    def test_truncated_binary_is_reported(self):
        m = two_hex()
        with tempfile.TemporaryDirectory() as t:
            d = os.path.join(t, "constant", "polyMesh")
            write_binary_polymesh(m, d)
            p = os.path.join(d, "points")
            open(p, "wb").write(open(p, "rb").read()[:-40])
            self.assertFalse(rev_checks.check_polymesh(d)["ok"])
            with self.assertRaises(mp.MeshFormatError):
                mp.read_openfoam_polymesh(t)


class FluentBinary(unittest.TestCase):
    def test_structure_check(self):
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, "m.msh")
            pts = np.arange(12, dtype="<f8")
            face = np.array([3, 1, 2, 3, 1, 0], "<i4")
            with open(p, "wb") as f:
                f.write(b'(0 "x")\n(2 3)\n(10 (0 1 4 0 3))\n(12 (0 1 1 0 0))\n(13 (0 1 1 0 0))\n(3010 (1 1 4 1 3)(' +
                        pts.tobytes() + b")\nEnd of Binary Section   3010)\n(12 (2 1 1 1 7))\n(2013 (3 1 1 2 5)(" +
                        face.tobytes() + b")\nEnd of Binary Section   2013)\n(45 (2 fluid fluid)())\n")
            r = rev_checks.check_fluent_msh(p)
            self.assertTrue(r["ok"], r)
            self.assertTrue(r.get("binary"))
            data = open(p, "rb").read()
            open(p, "wb").write(data[:len(data) // 2])  # truncated: no closing zone section
            self.assertFalse(rev_checks.check_fluent_msh(p)["ok"])


class Setting(unittest.TestCase):
    def test_default_writes_nothing_ascii_writes_line(self):
        lay = {"enabled": False}
        base = rs.volume_cfg_lines(rs.normalize_volume({}), rs.normalize_sizing({}), lay, [])
        self.assertFalse([l for l in base if l.startswith("meshFormat")])
        v = rs.normalize_volume({"meshFormat": "ascii"})
        self.assertIn("meshFormat ascii", rs.volume_cfg_lines(v, rs.normalize_sizing({}), lay, []))
        v = rs.normalize_volume({"meshFormat": "binary"})
        self.assertFalse([l for l in rs.volume_cfg_lines(v, rs.normalize_sizing({}), lay, []) if l.startswith("meshFormat")])
        self.assertEqual(rs.normalize_volume({"meshFormat": "nonsense"})["meshFormat"], "binary")
        self.assertEqual(rs.normalize_volume({})["meshFormat"], "binary")  # project files without the key
        self.assertEqual(rs.normalize_volume({"meshFormat": "ascii"})["meshFormat"], "ascii")  # a saved choice is kept



class StandaloneReader(unittest.TestCase):
    def test_foam_binary(self):
        from pmgui import foam_binary as fb
        m = two_hex()
        with tempfile.TemporaryDirectory() as t:
            write_binary_polymesh(m, os.path.join(t, "constant", "polyMesh"))
            self.assertTrue(fb.is_binary_polymesh(t))
            r = fb.read_binary_polymesh(t)
            self.assertTrue(np.array_equal(r["points"], m.points))
            self.assertTrue(np.array_equal(r["offsets"], m.face_offsets) and np.array_equal(r["conn"], m.face_nodes))
            self.assertTrue(np.array_equal(r["owner"], m.owner) and np.array_equal(r["neighbour"], m.neighbour))
            self.assertEqual([(p["name"], p["startFace"], p["nFaces"]) for p in r["patches"]],
                             [(p.name, p.start, p.size) for p in m.patches])
            self.assertEqual(r["n_cells"], 2)
            p = os.path.join(t, "constant", "polyMesh", "owner")
            open(p, "wb").write(open(p, "rb").read()[:-10])
            with self.assertRaises(fb.BinaryFormatError):
                fb.read_binary_polymesh(t)


OF1912 = os.path.join(REPO, "tests", "data", "openfoam1912_binary")


class OpenFoamWrittenBinary(unittest.TestCase):
    """Files written by OpenFOAM v1912 (the .com fork): every reader of pmgui reads them."""

    def test_block_mesh(self):
        from pmgui import foam_binary as fb
        d = os.path.join(OF1912, "blok_3x2x2")
        m = fb.read_binary_polymesh(d)
        self.assertEqual((len(m["points"]), len(m["owner"]), len(m["neighbour"]), m["n_cells"]), (36, 52, 20, 12))
        self.assertEqual(m["conn"].dtype, np.int32)  # label=32 stays int32 (no widening copy)
        self.assertTrue(np.array_equal(np.diff(m["offsets"]), np.full(52, 4)))
        M = mp.read_openfoam_polymesh(d)
        self.assertTrue(np.array_equal(M.points, m["points"]) and np.array_equal(M.face_nodes, m["conn"]))
        self.assertEqual((M.n_cells, M.n_internal), (12, 20))
        r = rev_checks.check_polymesh(d, deep=True)
        self.assertTrue(r["ok"], r)
        self.assertEqual((r["nPoints"], r["nCells"], r["nFaces"], r["nInternalFaces"]), (36, 12, 52, 20))

    def test_empty_list_without_parentheses(self):
        from pmgui import foam_binary as fb
        d = os.path.join(OF1912, "tek_hucre")
        self.assertIn(b"\n0\n", open(os.path.join(d, "neighbour"), "rb").read())  # OpenFOAM: no "()" for size 0
        m = fb.read_binary_polymesh(d)
        self.assertEqual((len(m["owner"]), len(m["neighbour"]), m["n_cells"]), (6, 0, 1))
        M = mp.read_openfoam_polymesh(d)
        self.assertEqual((M.n_faces, M.n_internal, M.n_cells), (6, 0, 1))
        r = rev_checks.check_polymesh(d, deep=True)
        self.assertTrue(r["ok"], r)

    def test_empty_list_with_parentheses_is_accepted_too(self):
        from pmgui import foam_binary as fb
        with tempfile.TemporaryDirectory() as t:
            d = os.path.join(t, "constant", "polyMesh")
            shutil.copytree(os.path.join(OF1912, "tek_hucre"), d)
            p = os.path.join(d, "neighbour")
            raw = open(p, "rb").read()
            open(p, "wb").write(raw.replace(b"\n0\n", b"\n0\n()\n", 1))
            self.assertEqual(len(fb.read_binary_polymesh(t)["neighbour"]), 0)
            self.assertEqual(mp.read_openfoam_polymesh(t).n_internal, 0)
            self.assertTrue(rev_checks.check_polymesh(d, deep=True)["ok"])


class BinaryDeepCheck(unittest.TestCase):
    def test_deep_check_reads_binary_owner_neighbour(self):
        m = two_hex()
        with tempfile.TemporaryDirectory() as t:
            d = os.path.join(t, "constant", "polyMesh")
            write_binary_polymesh(m, d)
            self.assertTrue(rev_checks.check_polymesh(d, deep=True)["ok"])
            p = os.path.join(d, "neighbour")  # neighbour 1 -> 0: owner >= neighbour on the internal face
            raw = open(p, "rb").read()
            i = raw.index(b"(", raw.index(b"}")) + 1
            open(p, "wb").write(raw[:i] + np.array([0], "<i4").tobytes() + raw[i + 4:])
            r = rev_checks.check_polymesh(d, deep=True)
            self.assertFalse(r["ok"])
            self.assertTrue(any("owner >= neighbour" in x for x in r["problems"]), r)

    def test_fluent_binary_node_section_length(self):
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, "m.msh")
            pts = np.arange(12, dtype="<f8")
            face = np.array([3, 1, 2, 3, 1, 0], "<i4")

            def write(npts_decl):
                with open(p, "wb") as f:
                    f.write(b'(0 "x")\n(2 3)\n(10 (0 1 4 0 3))\n(12 (0 1 1 0 0))\n(13 (0 1 1 0 0))\n(3010 (1 1 %x 1 3)(' % npts_decl +
                            pts.tobytes() + b")\nEnd of Binary Section   3010)\n(12 (2 1 1 1 7))\n(2013 (3 1 1 2 5)(" +
                            face.tobytes() + b")\nEnd of Binary Section   2013)\n(45 (2 fluid fluid)())\n")
            write(4)
            self.assertTrue(rev_checks.check_fluent_msh(p)["ok"])
            write(3)  # declared node count does not match the data
            self.assertFalse(rev_checks.check_fluent_msh(p)["ok"])


if __name__ == "__main__":
    unittest.main()
