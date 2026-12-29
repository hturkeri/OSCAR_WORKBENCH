"""llm/araclar.py dosya yazmayan delik alanı, eş alan çapı/köprü ve FAR oranı araçları (Sınav 2, S50/53/62)."""
import sys
import unittest
from pathlib import Path

KOK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KOK / "llm"))
import araclar as A  # noqa: E402


class DelikOranAraclari(unittest.TestCase):
    def test_r02_alanlari_il4_haric(self):
        r = A.delik_alanlari("R02")
        self.assertAlmostEqual(r["toplam_alan_mm2"], 2181.02, delta=0.5)
        self.assertAlmostEqual(r["sektor_basina_mm2"], 272.63, delta=0.1)
        p = r["rol_paylari"]
        self.assertAlmostEqual(p["birincil"], 0.2438, delta=0.001)
        self.assertAlmostEqual(p["ikincil"], 0.2471, delta=0.001)
        self.assertAlmostEqual(p["seyreltme"], 0.3450, delta=0.001)
        self.assertAlmostEqual(p["sogutma"], 0.1641, delta=0.001)
        self.assertTrue(any("IL4" in n for n in r["notlar"]))
        self.assertTrue(any("IL6" in n for n in r["notlar"]))

    def test_r02_il4_dahil(self):
        r = A.delik_alanlari("R02", bastirilmis_dahil=True)
        # ana sonuç her zaman modeldeki fiili geometri; yayınlanmış liste ikincil
        self.assertAlmostEqual(r["toplam_alan_mm2"], 2181.02, delta=0.5)
        self.assertAlmostEqual(r["ikincil_yayinlanmis_liste"]["toplam_alan_mm2"], 2506.74, delta=0.5)
        self.assertNotIn("ikincil_yayinlanmis_liste", A.delik_alanlari("R02"))
        self.assertTrue(r["notlar"][0].startswith("UYARI"))

    def test_yanma_odasi_kucuk_debide_olceklenir(self):
        """Luna turu: 0,4 kg/s'de A_ref 0,224 m² çıkıyordu (turbofan zarfı ve tasarım dışı debiler ölçeklenmiyordu)."""
        r = A.yanma_odasi_tasarla(0.4, 350000, 460, 1050)
        self.assertLess(r["A_ref_m2"], 0.03)
        self.assertGreater(r["A_ref_m2"], A.referans_alani(0.4, 460, 350000, 0.055, 20)["A_ref_m2"] * 0.9)
        self.assertTrue(any("ölçeklendi" in v for v in r["varsayimlar"]))

    def test_esdeger_cap_ve_kopru(self):
        r = A.delik_esdeger(64, 2.8, 60, 68)
        self.assertAlmostEqual(r["yeni"]["d_mm"], 2.8918, places=3)
        self.assertAlmostEqual(r["yeni"]["kopru_mm"], 4.2291, places=3)
        self.assertTrue(r["yeni"]["kopru_kurali_saglanir"])
        self.assertFalse(r["yeni"]["periyodik"])
        sec = {s["N"]: s for s in r["periyodik_secenekler"]}
        self.assertAlmostEqual(sec[56]["d_mm"], 2.9933, places=3)
        self.assertAlmostEqual(sec[56]["kopru_mm"], 4.6363, places=3)
        self.assertNotIn("periyodik_secenekler", A.delik_esdeger(64, 2.8, 72, 68))

    def test_anlik_far(self):
        r = A.yakit_hava_orani(1.6e-3, 0.31, lbo_far=0.006)
        self.assertAlmostEqual(r["FAR"], 0.00516, places=5)
        self.assertTrue(r["LBO_altinda"])
        self.assertAlmostEqual(A.yakit_hava_orani(0.0165, 1.0, birincil_pay=0.22)["phi_pz"], 1.1006, places=3)

    def test_kayit(self):
        for ad in ("delik_alanlari", "delik_esdeger", "yakit_hava_orani"):
            self.assertIn(ad, A.ARACLAR)
        self.assertIn("hata", A.calistir("yakit_hava_orani", {"m_yakit_kg_s": 0.001, "m_hava_kg_s": 0}))


if __name__ == "__main__":
    unittest.main()
