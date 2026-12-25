"""CAD yüzü içindeki kapak kırışığı duvarı bölmemeli (capCreases off, varsayılan).

Katman kapağı, sütun yükseklikleri / yönleri farklı olduğu için düzgün bir CAD yüzünün üstünde de kırışır. Bu kırışık
dualde özellik kenarı sayılınca (v34.0'a kadar) duvar çokgeni zikzak bir çizgiyle ince bir kama ve çentikli bir parçaya
bölünüyordu; çentikli parçanın iç açısı 320 dereceyi buluyordu (CRM, 35 katman: 901 katlanmış duvar yüzü).

Vaka: run/accept/cad_dikis; kapağında, CAD yüzü içinde birkaç kırışık kenar var.

  PM_BACKEND=/yol/polyMesher_occt python -m pytest -q tests/test_kapak_kirisigi.py
"""
import os
import re
import shutil
import subprocess
import tempfile
import unittest

REPO = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
IKILI = os.environ.get("PM_BACKEND") or ""
VAKA = os.path.join(REPO, "run", "accept", "cad_dikis")


@unittest.skipUnless(IKILI and os.path.isfile(IKILI), "PM_BACKEND (polyMesher ikilisi) verilmedi")
class KapakKirisigi(unittest.TestCase):
    def kos(self, *ek):
        """(dualin özellik kenarı, CAD yüzü içinde yalnız kapakta kırışan kenar)"""
        with tempfile.TemporaryDirectory() as d:
            shutil.copy(VAKA + ".step", d)
            with open(VAKA + ".cfg", encoding="utf-8") as f:
                satirlar = [s for s in f.read().splitlines() if not s.startswith("mesher ")]
            with open(os.path.join(d, "c.cfg"), "w", encoding="utf-8") as f:
                f.write("\n".join(satirlar + ["mesher mimesh", *ek]) + "\n")
            o = subprocess.run([IKILI, "c.cfg"], cwd=d, capture_output=True, text=True, errors="replace")
        g = o.stdout + o.stderr
        self.assertIn("RESULT: mesh valid, all quality limits met", g, g[-2000:])
        kirisik = re.search(r"yalniz_kapakta_ozellik_olurdu .*?yuz_ici:(\d+)", g)
        self.assertTrue(kirisik, "vakada yüz içi kapak kırışığı kalmamış: test artık bir şey denetlemiyor")
        return int(re.search(r"(\d+) feature edges kept", g).group(1)), int(kirisik.group(1))

    def test_yuz_ici_kirisik_ozellik_kenari_degil(self):
        kapali, kirisik = self.kos()
        yalniz_duvar, _ = self.kos("featureEdges wall")
        acik, _ = self.kos("capCreases on")
        self.assertGreater(kirisik, 0)
        self.assertEqual(acik - kapali, kirisik)
        self.assertEqual(kapali, yalniz_duvar)


if __name__ == "__main__":
    unittest.main()
