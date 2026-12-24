"""Son yerel onarım açı tavanını (maxNonOrthoCap) korumalı: sınırların hepsi tutmadığında önce tavanı aşan yüzler giderilir.

Vaka: run/accept/keskin_kama (keskin içbükey kenar), katman düşürme kapalı (PM_BL_CONST_DROP=0).

  PM_BACKEND=/yol/polyMesher_occt python -m pytest -q tests/test_aci_tavani.py
"""
import os
import re
import shutil
import subprocess
import tempfile
import unittest

REPO = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
IKILI = os.environ.get("PM_BACKEND") or ""
VAKA = os.path.join(REPO, "run", "accept", "keskin_kama")


@unittest.skipUnless(IKILI and os.path.isfile(IKILI), "PM_BACKEND (polyMesher ikilisi) verilmedi")
class AciTavani(unittest.TestCase):
    def kos(self, *ek):
        with tempfile.TemporaryDirectory() as d:
            shutil.copy(VAKA + ".step", d)
            with open(VAKA + ".cfg", encoding="utf-8") as f:
                satirlar = [s for s in f.read().splitlines() if not s.startswith("output")]
            with open(os.path.join(d, "c.cfg"), "w", encoding="utf-8") as f:
                f.write("\n".join(satirlar + ["mesher mimesh", "output openfoam cCase", *ek]) + "\n")
            env = dict(os.environ, PM_BL_CONST_DROP="0", PM_THREADS="2", OMP_NUM_THREADS="2")
            o = subprocess.run([IKILI, "c.cfg"], cwd=d, env=env, capture_output=True, text=True, errors="replace")
        return o.returncode, o.stdout + o.stderr

    @staticmethod
    def en_buyuk_aci(gunluk):
        return float(re.findall(r"^  non-orthogonality max ([\d.]+)", gunluk, re.M)[-1])

    def test_tavani_asan_yuz_kalmaz(self):
        _, eski = self.kos()
        _, yeni = self.kos("maxNonOrthoCap 80")
        self.assertNotIn("hard angle cap", eski)
        self.assertGreater(self.en_buyuk_aci(eski), 80, "vaka tavansız da 80 dereceyi aşmıyor: test artık bir şey denetlemiyor")
        self.assertLessEqual(self.en_buyuk_aci(yeni), 80)
        self.assertIn("RESULT: mesh valid", yeni)

    def test_gecersiz_deger_reddedilir(self):
        kod, gunluk = self.kos("maxNonOrthoCap 95")
        self.assertNotEqual(kod, 0)
        self.assertIn("maxNonOrthoCap", gunluk)


if __name__ == "__main__":
    unittest.main()
