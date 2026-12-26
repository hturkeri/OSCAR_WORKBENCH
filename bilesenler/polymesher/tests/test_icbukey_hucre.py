"""concaveFix: içbükey hücre düzeltmesinin uçtan uca testi (periyodik ağ).

PM_BACKEND ya da PM_TANI_IKILI ile polyMesher ikilisi verilmezse atlanır (test_tani.py ile aynı).  Birim testi:
tests/cpp/convex_tests.cpp.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

import numpy as np

REPO = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, REPO)
from pmgui import quality as Q  # noqa: E402
from pmgui.meshio_poly import read_openfoam_polymesh  # noqa: E402

IKILI = os.environ.get("PM_BACKEND") or os.environ.get("PM_TANI_IKILI") or ""
VERI = os.path.join(REPO, "tests", "data", "periyodik", "cift_periyodik")


def kos(dizin, *ek, is_parcacigi=2):
    os.makedirs(dizin)
    shutil.copy(VERI + ".step", dizin)
    with open(VERI + ".cfg", encoding="utf-8") as f:
        cfg = f.read()
    with open(os.path.join(dizin, "c.cfg"), "w", encoding="utf-8") as f:
        f.write(cfg + "\n" + "\n".join(("mesher mimesh", "output openfoam case") + ek) + "\n")
    env = dict(os.environ, PM_THREADS=str(is_parcacigi), OMP_NUM_THREADS=str(is_parcacigi))
    o = subprocess.run([IKILI, "c.cfg"], cwd=dizin, env=env, capture_output=True, text=True, errors="replace")
    return o.stdout + o.stderr, os.path.join(dizin, "case", "constant", "polyMesh")


@unittest.skipUnless(IKILI and os.path.exists(IKILI), "polyMesher ikilisi yok (PM_BACKEND)")
class TestIcbukeyHucre(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kok = tempfile.mkdtemp(prefix="icbukey_")
        cls.acik, cls.d_acik = kos(os.path.join(cls.kok, "acik"))
        cls.kapali, cls.d_kapali = kos(os.path.join(cls.kok, "kapali"), "concaveFix off")
        cls.m = read_openfoam_polymesh(cls.d_acik)
        cls.m0 = read_openfoam_polymesh(cls.d_kapali)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.kok, ignore_errors=True)

    @staticmethod
    def sayi(gunluk, ad):
        return int(re.search(r"^\[CHECKMESH\].*\b%s=(\d+)" % ad, gunluk, re.M).group(1))

    def test_icbukey_azalir_digerleri_kotulesmez(self):
        durum = json.loads(re.search(r"^\[ICBUKEY\] (\{.*\})$", self.acik, re.M).group(1))
        self.assertEqual(durum["status"], "accepted")
        once, sonra = self.sayi(self.kapali, "icbukey_hucre"), self.sayi(self.acik, "icbukey_hucre")
        self.assertEqual((durum["concaveBefore"], durum["concaveAfter"]), (once, sonra))
        self.assertLess(sonra, once / 2)
        for ad in ("det_alti", "agirlik_alti", "yuz_tet"):
            self.assertLessEqual(self.sayi(self.acik, ad), self.sayi(self.kapali, ad), ad)
        self.assertIn("RESULT: mesh valid", self.acik)

    def test_kapali_eski_ag(self):
        self.assertIn('"status":"disabled"', self.kapali)

    def test_hucre_ve_duvar_degismez(self):
        self.assertEqual(self.m.n_cells, self.m0.n_cells)
        for p, p0 in zip(self.m.patches, self.m0.patches):
            self.assertEqual(p.name, p0.name)
            if p.type == "wall":
                self.assertEqual(p.size, p0.size)
        duvar = tuple(p.name for p in self.m.patches if p.type == "wall")
        a, a0 = Q.boundary_layer_cells(self.m, duvar), Q.boundary_layer_cells(self.m0, duvar)
        self.assertGreater(len(a0[0]), 0)
        np.testing.assert_array_equal(a[0], a0[0])
        np.testing.assert_array_equal(a[1], a0[1])

    def test_periyodik_yuzler_eslesir(self):
        m, denetlenen = self.m, 0
        for p in m.patches:
            if p.type != "cyclic":
                continue
            es = m.patches[m.patch_index(p.extra["neighbourPatch"])]
            self.assertEqual(p.size, es.size)
            if es.start < p.start:
                continue
            fark = None
            for i in range(p.size):
                x, y = (m.points[m.face_nodes[m.face_offsets[f]:m.face_offsets[f + 1]]] for f in (p.start + i, es.start + i))
                self.assertEqual(len(x), len(y))
                y = np.roll(y[::-1], 1, axis=0)  # ilk nokta ortak, sıra ters
                fark = (y - x)[0] if fark is None else fark
                np.testing.assert_allclose(y - x, np.broadcast_to(fark, x.shape), atol=1e-7 * np.abs(m.points).max())
                denetlenen += 1
        self.assertGreater(denetlenen, 0)

    def test_is_parcacigi_sayisindan_bagimsiz(self):
        _, d = kos(os.path.join(self.kok, "dort"), is_parcacigi=4)
        for ad in ("points", "faces", "owner", "neighbour", "boundary"):
            with open(os.path.join(d, ad), "rb") as f, open(os.path.join(self.d_acik, ad), "rb") as g:
                self.assertEqual(f.read(), g.read(), ad)


if __name__ == "__main__":
    unittest.main()
