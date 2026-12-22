"""tests/gercek_kapi.py: log -> olcut kaydi ayristiricisi ve sinir / bilinen acik mantigi (ikili calistirilmaz).

tests/data/gercek_kapi/*.log gercek kosularin (2026-12-22, /tmp/pm/pm_yeni, 4 is parcacigi, PM_MEM=1) loglarindan
ayristiricinin okudugu satirlarla suzulmus parcalardir:
  kutu_20k_mimesh.log                    kutu_silindir, minSize 0.5 maxSize 1.2, mimesh: temiz kosu
  kutu_80k_mimesh_tohum_geri.log         minSize 0.35 maxSize 0.7, mimesh: sifir-hacimli tohum teti, cekirdek iki kez
  kutu_80k_gmsh.log                      ayni vaka, gmsh
  aerojet_kaba_mimesh.log                kaba Aerojet, katmansiz (BL / BLJOIN / AUTOREPAIR skip)
  aerojet_kaba_bl_mimesh_tet_hata.log    kaba Aerojet + katman, mimesh: [STAGE] TET fail (RESULT satiri yok)
  aerojet_orta_bl_mimesh_onarim.log      orta Aerojet + katman, mimesh: AUTOREPAIR boru hattini icinde yeniden kosturur"""
import json
import os
import sys
import tempfile
import unittest

REPO = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.join(REPO, "tests"))
import gercek_kapi as gk  # noqa: E402

VERI = os.path.join(REPO, "tests", "data", "gercek_kapi")


def oku(ad):
    return gk.log_olcut(open(os.path.join(VERI, ad), errors="replace").read())


class LogOlcut(unittest.TestCase):
    def test_temiz_kosu(self):
        r = oku("kutu_20k_mimesh.log")
        self.assertEqual((r["cekirdek"], r["sonuc"], r["gecerli"], r["sinirlar_tamam"]), ("mimesh", "tam", True, True))
        self.assertEqual((r["hucre"], r["nokta"], r["yuz"], r["tet"]), (21359, 86562, 118015, 58489))
        self.assertEqual((r["cekirdek_orgu"], r["cekirdek_orgu_toplam"], r["mimesh_3b"]), (1, 1, 1))
        self.assertEqual((r["tohum_plan"], r["tohum_uygulanan"], r["tohum_geri_alindi"], r["tohum_kayip"]), (2411, 2411, 0, 0))
        self.assertEqual((r["tohum_sifir_hacim"], r["tohumlu_kotu_tet"]), (0, 14))
        self.assertAlmostEqual(r["tetq_min"], 0.14504)
        self.assertEqual((r["tetq_esik_alti"], r["sinir_alti_hucre"], r["sinir_disi_hucre"]), (0, 0, 0))
        self.assertAlmostEqual(r["oq_min"], 0.2042)
        self.assertEqual((r["oq_010"], r["oq_020"], r["oq_025"]), (0, 0, 34))
        self.assertEqual((r["bl_duvar_yuzu"], r["bl_tam"], r["bl_gecis"], r["bl_katmansiz"]), (3285, 3285, 0, 0))
        self.assertEqual(r["bl_tam_orani"], 1.0)
        self.assertAlmostEqual(r["asama"]["TET"], 0.405)
        self.assertAlmostEqual(r["asama"]["AUTOREPAIR"], 0.010)
        self.assertAlmostEqual(r["asama_cpu"]["POLYQUALITY"], 0.522)
        self.assertEqual(r["onarim"], "gerekmedi")
        self.assertEqual(r["bellek"]["TET"], [68.8, 74.3])
        self.assertAlmostEqual(r["tepe_rss_mb"], 103.8)
        self.assertAlmostEqual(r["kb_hucre"], 103.8 * 1024 / 21359, places=3)
        self.assertAlmostEqual(r["sure_s"], 1.3)
        self.assertAlmostEqual(r["nonortho_max"], 64.57)
        self.assertAlmostEqual(r["skew_max"], 3.413)

    def test_tohum_geri_alma_iki_orgu(self):
        r = oku("kutu_80k_mimesh_tohum_geri.log")
        self.assertEqual((r["sonuc"], r["hucre"]), ("tam", 77883))
        self.assertEqual((r["tohum_geri_alindi"], r["tohum_neden"], r["tohum_uygulanan"], r["tohum_plan"]),
                         (1, "sifir-hacimli-tet", 0, 7750))
        self.assertEqual(r["tohum_kayip_orani"], 1.0)
        self.assertEqual((r["cekirdek_orgu"], r["cekirdek_orgu_toplam"], r["mimesh_3b"]), (2, 2, 2))
        self.assertEqual(r["tohum_sifir_hacim"], 1)
        self.assertEqual(r["tet"], 282655)  # ilk orgu
        g = oku("kutu_80k_gmsh.log")
        self.assertEqual((g["cekirdek"], g["cekirdek_orgu_toplam"], g["mimesh_3b"], g["tohum_geri_alindi"]), ("gmsh", 1, 0, 0))
        self.assertEqual((g["tohum_uygulanan"], g["hucre"]), (7659, 83736))
        self.assertGreater(g["tet"], 0)

    def test_katmansiz(self):
        r = oku("aerojet_kaba_mimesh.log")
        self.assertEqual((r["sonuc"], r["hucre"], r["cekirdek_orgu_toplam"]), ("tam", 46422, 1))
        self.assertNotIn("tohum_plan", r)
        self.assertNotIn("bl_katmansiz", r)
        self.assertEqual(r["onarim"], "atlandi")
        self.assertEqual((r["tetq_esik_alti"], r["oq_010"]), (18, 4))
        self.assertIsNone(gk.olcut_al(r, "bl_katmansiz"))

    def test_tet_hatasi(self):
        r = oku("aerojet_kaba_bl_mimesh_tet_hata.log")
        self.assertEqual((r["sonuc"], r["gecerli"], r["hucre"], r["hata_asama"]), ("hata", False, None, "TET"))
        self.assertIn("sinir kurtarilamadi", r["hata"])
        self.assertEqual((r["cekirdek_orgu_toplam"], r["mimesh_3b"]), (0, 0))
        self.assertIn("BL", r["asama"])
        self.assertNotIn("TET", r["asama"])

    def test_onarim_ic_kosusu(self):
        r = oku("aerojet_orta_bl_mimesh_onarim.log")
        self.assertEqual((r["sonuc"], r["gecerli"], r["sinirlar_tamam"], r["hucre"]), ("sinir_asimi", True, False, 351323))
        # ilk gecis: onarim oncesi degerler
        self.assertEqual((r["tetq_esik_alti"], r["sinir_alti_hucre"], r["tohum_neden"]), (25, 98, "tet-uretici-hatasi"))
        self.assertAlmostEqual(r["asama"]["TET"], 17.390)
        self.assertAlmostEqual(r["asama"]["AUTOREPAIR"], 85.074)
        self.assertEqual(r["onarim"], "tutuldu")
        # ic kosu ayri toplanir; CHECK / WRITE onarimdan sonradir
        self.assertAlmostEqual(r["asama_onarim_ici"]["TET"], 22.973)
        self.assertNotIn("CHECK", r["asama_onarim_ici"])
        self.assertAlmostEqual(r["asama"]["CHECK"], 3.592)
        self.assertEqual((r["cekirdek_orgu"], r["cekirdek_orgu_toplam"]), (2, 4))
        self.assertEqual((r["oq_010"], r["bl_duvar_yuzu"], r["bl_tam"], r["bl_katmansiz"]), (189, 64695, 64277, 2))
        self.assertEqual(r["bellek"]["POLYQUALITY"], [952.5, 952.5])     # ilk gecis
        self.assertEqual(r["bellek"]["AUTOREPAIR"], [1126.0, 1362.4])
        self.assertAlmostEqual(r["tepe_rss_mb"], 1362.4)


class Denetim(unittest.TestCase):
    VAR = {"sinir": {"*": {"gecerli": {"esit": True}, "cekirdek_orgu_toplam": {"esit": 1}},
                     "mimesh": {"mimesh_3b": {"en_az": 1}}},
           "oran": {"hucre": {"en_az": 0.75, "en_fazla": 1.25}}, "fark": {"sinir_alti_hucre": {"en_fazla": 0}}}
    SAB = {"katmanli": {"sinir": {"*": {"tohum_geri_alindi": {"esit": 0}, "bl_katmansiz": {"en_fazla": 0}}}}}

    def kay(self):
        return {"mimesh": oku("kutu_80k_mimesh_tohum_geri.log"), "gmsh": oku("kutu_80k_gmsh.log")}

    def test_kural(self):
        self.assertIsNone(gk.kural_ihlali(3, {"en_fazla": 3}))
        self.assertIsNotNone(gk.kural_ihlali(4, {"en_fazla": 3}))
        self.assertIsNotNone(gk.kural_ihlali(0.5, {"en_az": 0.75, "en_fazla": 1.25}))
        self.assertIsNotNone(gk.kural_ihlali(False, {"esit": True}))
        self.assertEqual(gk.kural_ihlali(None, {"en_fazla": 3}), "olcut yok")

    def test_bilinmeyen_ihlal_kirmizi(self):
        den = gk.vaka_denetle({"ad": "v", "sablon": ["katmanli"]}, self.VAR, self.kay(), self.SAB)
        ih = {(d["cekirdek"], d["tur"], d["olcut"]) for d in den if d["ihlal"]}
        self.assertEqual(ih, {("mimesh", "sinir", "tohum_geri_alindi"), ("mimesh", "sinir", "cekirdek_orgu_toplam")})
        self.assertEqual(gk.durum([d for d in den if d["cekirdek"] == "mimesh"]), "HATA")
        self.assertEqual(gk.durum([d for d in den if d["cekirdek"] == "gmsh"]), "GECTI")

    def test_bilinen_acik_yesil_ve_duzelince_kirmizi(self):
        v = {"ad": "v", "sablon": ["katmanli"], "bilinen_acik": [
            {"cekirdek": "mimesh", "olcut": "tohum_geri_alindi", "not": "n1"},
            {"cekirdek": "mimesh", "olcut": "cekirdek_orgu_toplam", "not": "n2"}]}
        den = gk.vaka_denetle(v, self.VAR, self.kay(), self.SAB)
        self.assertEqual(gk.durum(den), "BILINEN")
        k = self.kay()
        k["mimesh"]["tohum_geri_alindi"] = 0   # kusur duzeldi, girdi silinmedi
        den = gk.vaka_denetle(v, self.VAR, k, self.SAB)
        self.assertEqual(gk.durum(den), "DUZELDI")
        k["mimesh"]["bl_katmansiz"] = 3        # ayni anda yeni bir ihlal: HATA baskin
        self.assertEqual(gk.durum(gk.vaka_denetle(v, self.VAR, k, self.SAB)), "HATA")

    def test_karsiliksiz_bilinen_acik(self):
        v = {"ad": "v", "bilinen_acik": [{"cekirdek": "mimesh", "olcut": "yok_boyle_olcut"}]}
        den = gk.vaka_denetle(v, {"sinir": {"*": {"gecerli": {"esit": True}}}}, self.kay(), {})
        self.assertEqual(gk.durum(den), "HATA")

    def test_basarisiz_kosuda_tek_ihlal(self):
        k = {"mimesh": oku("aerojet_kaba_bl_mimesh_tet_hata.log")}
        v = {"ad": "v", "sablon": ["katmanli"], "bilinen_acik": [{"cekirdek": "mimesh", "olcut": "gecerli", "not": "n"}]}
        den = gk.vaka_denetle(v, self.VAR, k, self.SAB)
        self.assertEqual([d["olcut"] for d in den if d["ihlal"]], ["gecerli"])
        self.assertEqual(gk.durum(den), "BILINEN")
        self.assertEqual(gk.durum(gk.vaka_denetle({"ad": "v", "sablon": ["katmanli"]}, self.VAR, k, self.SAB)), "HATA")

    def test_oran_ve_fark(self):
        k = self.kay()
        k["mimesh"]["hucre"] = 50000           # 50000 / 83736 < 0.75
        k["mimesh"]["sinir_alti_hucre"] = 2
        den = gk.vaka_denetle({"ad": "v"}, {"oran": self.VAR["oran"], "fark": self.VAR["fark"]}, k, {})
        self.assertEqual({(d["tur"], d["olcut"]) for d in den if d["ihlal"]}, {("oran", "hucre"), ("fark", "sinir_alti_hucre")})

    def test_sinir_ezme_ve_kaldirma(self):
        v = {"ad": "v", "sablon": ["katmanli"], "sinir": {"*": {"cekirdek_orgu_toplam": None, "tohum_geri_alindi": {"esit": 1}},
                                                         "gmsh": {"tohum_geri_alindi": {"esit": 0}}}}
        den = gk.vaka_denetle(v, self.VAR, self.kay(), self.SAB)
        self.assertEqual([d for d in den if d["ihlal"]], [])
        self.assertNotIn("cekirdek_orgu_toplam", {d["olcut"] for d in den})

    def test_taban(self):
        k = oku("kutu_20k_mimesh.log")
        taban = {"kutu/mimesh": dict(k)}
        tol = {"hucre": {"bagil": 0.03}, "tepe_rss_mb": {"bagil": 0.10, "mutlak": 20, "yon": "ust"},
               "oq_min": {"bagil": 0.25, "yon": "alt"}, "oq_010": {"mutlak": 0, "yon": "ust"}}
        self.assertEqual([d for d in gk.taban_denetle("kutu", "mimesh", k, taban, tol) if d["ihlal"]], [])
        y = dict(k, hucre=25000, tepe_rss_mb=140.0, oq_min=0.1, oq_010=1)
        self.assertEqual({d["olcut"] for d in gk.taban_denetle("kutu", "mimesh", y, taban, tol) if d["ihlal"]},
                         {"hucre", "tepe_rss_mb", "oq_min", "oq_010"})
        y = dict(k, tepe_rss_mb=60.0, oq_min=0.9)      # iyilesme ihlal degildir
        self.assertEqual([d for d in gk.taban_denetle("kutu", "mimesh", y, taban, tol) if d["ihlal"]], [])
        self.assertEqual(gk.taban_denetle("baska", "mimesh", y, taban, tol), [])


class Cfg(unittest.TestCase):
    def test_cfg_yaz(self):
        with tempfile.TemporaryDirectory() as d:
            src, dst = os.path.join(d, "a.cfg"), os.path.join(d, "b.cfg")
            with open(src, "w") as f:
                f.write("geometry g.step\nmesher mimesh\nminSize 0.2\nfaceSize swirler 0.3\nfaceSize diger 0.5\n"
                        "patch wall type wall faces 1 2\nlayers n 2 patches wall\noutput openfoam a\noutput fluent a.msh\n")
            geo = gk.cfg_yaz(src, dst, ["minSize 1.0", "faceSize swirler 1.5", "-layers", "output openfoam b"], "gmsh")
            out = open(dst).read().splitlines()
            self.assertEqual(geo, "g.step")
            self.assertEqual(out, ["geometry g.step", "faceSize diger 0.5", "patch wall type wall faces 1 2", "minSize 1.0",
                                   "faceSize swirler 1.5", "output openfoam b", "mesher gmsh"])

    def test_spec_tutarli(self):
        spec = json.load(open(os.path.join(REPO, "tests", "gercek_kapi.json"), encoding="utf-8"))
        adlar = [v["ad"] for v in spec["vakalar"]]
        self.assertEqual(len(adlar), len(set(adlar)))
        for v in spec["vakalar"]:
            self.assertIn(v.get("kademe", "hizli"), gk.KADEME)
            for s in v.get("sablon", []): self.assertIn(s, spec["sablon"])
            for b in v.get("bilinen_acik", []):
                self.assertIn(b.get("cekirdek", "mimesh"), v["mesher"])
                self.assertIn(b.get("tur", "sinir"), ("sinir", "oran", "fark"))
                self.assertTrue(b.get("not"))
        self.assertTrue({"hizli", "orta", "tam"} <= {v["kademe"] for v in spec["vakalar"]})


if __name__ == "__main__":
    unittest.main()
