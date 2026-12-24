"""Bombeli duvar çokgeni üstündeki ince katman hücresi geçersiz olmamalı (layerWarpSplit on, varsayılan).

Eğri duvarda dual çokgeni düzlemsel değildir. Bombe ilk katman kalınlığından çok büyükse katman hücresinin hacim merkezi
hücrenin dışına düşer (negatif yüz piramidi); yalnız nokta oynatmak bunu onarmaz. Böyle bir sütun çokgenin köşegeni
boyunca, bütün katmanlarıyla birlikte daha düz sütunlara bölünür.

Vaka: run/accept/kutu_silindir (R = 4 mm silindir), 2 mm yüzey ağı, 8 katman, ilk katman 0,0005 mm.

  PM_BACKEND=/yol/polyMesher_occt python -m pytest -q tests/test_bombeli_duvar.py
"""
import os
import re
import shutil
import subprocess
import tempfile
import unittest

REPO = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
IKILI = os.environ.get("PM_BACKEND") or ""
VAKA = os.path.join(REPO, "run", "accept", "kutu_silindir")
AYAR = """mesher mimesh
minSize 2
maxSize 4
curvatureAngle 60
optimizeSweeps 0
layers n 8 growth 1.2 firstHeight 0.0005 patches walls
output openfoam cCase
"""


@unittest.skipUnless(IKILI and os.path.isfile(IKILI), "PM_BACKEND (polyMesher ikilisi) verilmedi")
class BombeliDuvar(unittest.TestCase):
    def kos(self, *ek):
        """(birleştirmeden sonraki geçersiz yüz, katman hücresi, sütun, bölünen sütun, parça)"""
        with tempfile.TemporaryDirectory() as d:
            shutil.copy(VAKA + ".step", d)
            with open(VAKA + ".cfg", encoding="utf-8") as f:
                satirlar = [s for s in f.read().splitlines() if s.split(" ")[0] in ("geometry", "scale", "patch")]
            with open(os.path.join(d, "c.cfg"), "w", encoding="utf-8") as f:
                f.write("\n".join(satirlar) + "\n" + AYAR + "\n".join(ek) + "\n")
            env = dict(os.environ, PM_BL_CONST_DROP="0", PM_THREADS="2", OMP_NUM_THREADS="2")
            o = subprocess.run([IKILI, "c.cfg"], cwd=d, env=env, capture_output=True, text=True, errors="replace")
        g = o.stdout + o.stderr
        gecersiz = re.search(r"after the join: cells below the quality limits \d+ \(invalid faces (\d+)\)", g)
        self.assertTrue(gecersiz, g[-2000:])
        hucre, sutun = re.search(r"\+ (\d+) layer cells in (\d+) columns", g).groups()
        bol = re.search(r"(\d+) columns cut into (\d+) along", g)
        return (int(gecersiz.group(1)), int(hucre), int(sutun)) + (tuple(map(int, bol.groups())) if bol else (0, 0))

    def test_ince_katman_bolunen_sutunda_gecerli(self):
        eski, hucre0, sutun0, bolunen0, _ = self.kos("layerWarpSplit off")
        yeni, hucre, sutun, bolunen, parca = self.kos()
        self.assertEqual(bolunen0, 0)
        self.assertGreater(eski, 100, "vakada bombe sorunu kalmamış: test artık bir şey denetlemiyor")
        self.assertLess(yeni, eski / 20)
        # katman kaybı yok: her sütunda 8 hücre, sütun sayısı yalnız bölünenler kadar artar
        self.assertEqual((hucre0, hucre), (8 * sutun0, 8 * sutun))
        self.assertEqual(sutun - sutun0, parca - bolunen)


if __name__ == "__main__":
    unittest.main()
