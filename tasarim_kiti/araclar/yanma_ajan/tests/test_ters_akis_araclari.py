"""llm/araclar.py ters akışlı (turboşaft) araçları: dönüş kanalı ve uçtan uca 1D tasarım."""
import sys
import unittest
from pathlib import Path

KOK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KOK / "llm"))
import araclar as A  # noqa: E402
from combustor.geometry.reverse_flow import reverse_flow  # noqa: E402


class TersAkisAraclari(unittest.TestCase):
    def test_donus_sarmalayici_cekirdekle_ayni(self):
        r = A.ters_akis_donus(0.11, 0.02, 0.06, 0.016, 0.024, m_gaz_kg_s=1.8, T4_K=1400, P4_Pa=8.5e5)
        c = reverse_flow(0.11, 0.02, 0.06, 0.016, 0.024, m_gas=1.8, T4=1400, P4=8.5e5)
        self.assertAlmostEqual(r["K_kayip"], c["donus_kanali"]["K_kayip"], places=4)
        self.assertAlmostEqual(r["dP_Pa"] / c["donus_kanali"]["dP_Pa"], 1.0, places=4)
        self.assertAlmostEqual(r["toplam_hacim_m3"] / c["toplam"]["hacim_m3"], 1.0, places=4)

    def test_tasarim_tutarli(self):
        r = A.ters_akis_tasarla(2.0, 9e5, 560, 1400, Rc_bolu_Ht=2.0, Ht_bolu_H=0.75)
        self.assertNotIn("hata", r)
        self.assertAlmostEqual(r["donus"]["Rc_bolu_Ht"], 2.0, places=4)
        self.assertGreater(r["A_ref_m2"], 0)
        self.assertGreater(r["dP_donus_bolu_P3"], 0)
        self.assertTrue(any("ölçeklendi" in v for v in r["varsayimlar"]))

    def test_buyuk_egrilik_kaybi_azaltir(self):
        a = A.ters_akis_tasarla(2.0, 9e5, 560, 1400, Rc_bolu_Ht=1.2)
        b = A.ters_akis_tasarla(2.0, 9e5, 560, 1400, Rc_bolu_Ht=2.5)
        self.assertLess(b["donus"]["K_kayip"], a["donus"]["K_kayip"])
        self.assertGreater(b["donus"]["donus_yuzeyi_m2"], a["donus"]["donus_yuzeyi_m2"])

    def test_tasarim_disi_debi_olceklenir(self):
        r = A.ters_akis_tasarla(3.6, 9e5, 560, 1400)
        self.assertTrue(any("tasarım dışı" in v for v in r["varsayimlar"]))

    def test_arac_kaydi(self):
        self.assertIn("ters_akis_tasarla", A.ARACLAR)
        self.assertIn("hata", A.calistir("ters_akis_donus", {"r_mean_m": -1, "H_m": 0.02, "L_m": 0.06,
                                                             "H_t_m": 0.016, "R_c_m": 0.02}))


if __name__ == "__main__":
    unittest.main()
