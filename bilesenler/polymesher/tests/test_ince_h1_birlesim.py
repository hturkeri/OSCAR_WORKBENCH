"""Eğri duvar + ince ilk katman, komşu sınırla birleşim kenarı (pm_blhost.hpp, blEntityPoint): duvardaki kenar ortası CAD
eğrisine taşınırken üstündeki katman noktaları da taşınmalı. Kenarın sehim yüksekliği h1'den büyükse, yalnız duvar noktası
taşınınca ilk katmanlar duvarın arkasında kalıyordu (uçak burnu, simetri düzlemi: 169 sınır dışı hücre).

Vaka: run/accept/boru (r = 5 mm), h1 = 0.005 mm; kenar sehmi ~0.02 mm. Düzeltmeden önce 110 hücre sınır dışıydı.

  PM_BACKEND=/yol/polyMesher_occt python -m pytest -q tests/test_ince_h1_birlesim.py
"""
import os
import re
import shutil
import subprocess
import tempfile
import unittest

REPO = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
IKILI = os.environ.get("PM_BACKEND") or ""
VAKA = os.path.join(REPO, "run", "accept", "boru")


@unittest.skipUnless(IKILI and os.path.isfile(IKILI), "PM_BACKEND (polyMesher ikilisi) verilmedi")
class InceIlkKatman(unittest.TestCase):
    def test_birlesimde_sinir_disi_hucre_yok(self):
        with tempfile.TemporaryDirectory() as d:
            shutil.copy(VAKA + ".step", d)
            with open(VAKA + ".cfg", encoding="utf-8") as f:
                satirlar = [s for s in f.read().splitlines() if not s.startswith(("layers ", "mesher "))]
            satirlar += ["layers n 10 growth 1.2 firstHeight 0.005 patches boru_duvar", "mesher mimesh",
                         "reviewQuality off", "checkMeshLimits off", "layerDetGuard off"]
            with open(os.path.join(d, "boru.cfg"), "w", encoding="utf-8") as f:
                f.write("\n".join(satirlar) + "\n")
            o = subprocess.run([IKILI, "boru.cfg"], cwd=d, capture_output=True, text=True, errors="replace")
            g = o.stdout + o.stderr
            self.assertIn("RESULT: mesh valid, all quality limits met", g, g[-2000:])
            m = re.search(r"after the join: cells below the quality limits (\d+)", g)
            self.assertTrue(m and int(m.group(1)) == 0, m and m.group(0))


if __name__ == "__main__":
    unittest.main()
