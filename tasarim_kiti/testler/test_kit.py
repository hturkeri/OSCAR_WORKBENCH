"""Kit testleri (stdlib): python -m unittest discover -s testler"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KIT / "rag"))
sys.path.insert(0, str(KIT / "kancalar"))
import indeks  # noqa: E402
import kanca  # noqa: E402
import ornek  # noqa: E402


class Kanca(unittest.TestCase):
    def test_bar_pa_karisikligi_engellenir(self):
        self.assertEqual(kanca.once("yanma-hesap_referans_alani", {"P3_Pa": 3.5})["karar"], "engelle")

    def test_celsius_kelvin_karisikligi_engellenir(self):
        self.assertEqual(kanca.once("x_far_hesapla", {"T3_K": 25.0})["karar"], "engelle")

    def test_dogru_si_gecer(self):
        self.assertEqual(kanca.once("x_far_hesapla", {"T4_K": 1500, "T3_K": 700})["karar"], "izin")

    def test_ic_ice_arguman_denetlenir(self):
        self.assertEqual(kanca.once("x_aerojet_ister_analiz", {"degisiklikler": {"P3_Pa": 3.5}})["karar"], "engelle")

    def test_orijinal_model_korunur(self):
        r = kanca.once("mitcad_document_save", {"path": "models/AeroJET-CC-R02.mitcad"})
        self.assertEqual(r["karar"], "engelle")
        self.assertEqual(kanca.once("mitcad_document_save", {"path": "models/AeroJET-CC-R05.mitcad"})["karar"], "izin")

    def test_komut_satiri_ve_gunluk(self):
        with tempfile.TemporaryDirectory() as d:
            g = Path(d) / "g.jsonl"
            r = subprocess.run([sys.executable, str(KIT / "kancalar" / "kanca.py")], text=True, encoding="utf-8",
                               input=json.dumps({"olay": "sonra", "arac": "a", "girdi": {}, "sonuc": {"x": 1},
                                                 "gunluk": str(g)}), capture_output=True)
            self.assertEqual(json.loads(r.stdout)["karar"], "izin")
            self.assertEqual(json.loads(g.read_text(encoding="utf-8").splitlines()[0])["sonuc"], {"x": 1})


class Rag(unittest.TestCase):
    def test_yplus_terimi_korunur(self):
        self.assertIn("yplus", indeks.terimler("y+ çok yüksek"))
        self.assertIn("yplus", indeks.terimler("hedef y plus 1"))
        self.assertNotIn("yapayım"[:indeks.KOK], indeks.terimler("ne yapayım"))

    def test_kur_ve_ara(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "a.md").write_text("# Swirler\nSwirler havası artarsa birincil bölge fakirleşir.\n", encoding="utf-8")
            (Path(d) / "b.md").write_text("# Liner\nFilm soğutma ve TBC metal sıcaklığını düşürür.\n", encoding="utf-8")
            self.assertEqual(indeks.kur(d)["parca"], 2)
            sonuc = indeks.ara(d, "swirlerin havası")
            self.assertEqual(sonuc[0]["yol"], "a.md")

    def test_turkce_kucuk_harf(self):
        self.assertEqual(indeks.terimler("İSTERLER Işık"), ["isterl", "ışık"])


class AltGorevKancasi(unittest.TestCase):
    """Luna: paralel görevlerde başka görevin oturumu sürdürüldü, kartlar karıştı; uydurulmuş oturumla görev başlamadı."""

    def setUp(self):
        import tempfile
        self.g = str(Path(tempfile.mkdtemp()) / "arac_gunlugu.jsonl")

    def test_etiketsiz_gorev_engellenir(self):
        self.assertEqual(kanca.alt_gorev_once({"agent": "lider-tasarim", "description": "nozul"}, self.g)["karar"],
                         "engelle")
        self.assertIsNone(kanca.alt_gorev_once({"agent": "lider-tasarim", "description": "[S1] nozul"}, self.g))

    def test_oturum_yalniz_ayni_gorevle_surdurulur(self):
        kanca.alt_gorev_sonra({"agent": "lider-tasarim", "description": "[S1] nozul"},
                              {"output": {"sessionID": "ses_abc123"}}, self.g)
        ayni = {"agent": "lider-tasarim", "description": "[S1] düzelt", "sessionID": "ses_abc123"}
        self.assertIsNone(kanca.alt_gorev_once(ayni, self.g))
        baska = {"agent": "lider-tasarim", "description": "[S2] başka", "sessionID": "ses_abc123"}
        self.assertEqual(kanca.alt_gorev_once(baska, self.g)["karar"], "engelle")
        ajan = {"agent": "lider-cad", "description": "[S1] cad", "sessionID": "ses_abc123"}
        self.assertEqual(kanca.alt_gorev_once(ajan, self.g)["karar"], "engelle")
        uydurma = {"agent": "lider-cad", "description": "[S1] cad", "sessionID": "ses_yok999"}
        self.assertEqual(kanca.alt_gorev_once(uydurma, self.g)["karar"], "engelle")


if __name__ == "__main__":
    unittest.main()


def _yaz_jsonl(yol, satirlar):
    with open(yol, "w", encoding="utf-8") as f:
        for s in satirlar:
            f.write(json.dumps(s, ensure_ascii=False) + "\n")


def _konusma(soru, ad, arg, cevap):
    return {"gorev": ad, "soru": soru, "messages": [
        {"role": "system", "content": "s"}, {"role": "user", "content": soru},
        {"role": "assistant", "content": "", "tool_calls": [{"type": "function", "function": {"name": ad, "arguments": arg}}]},
        {"role": "tool", "name": ad, "content": "{}"}, {"role": "assistant", "content": cevap}]}


class OrnekBankasi(unittest.TestCase):
    def test_kur_ara_ve_test_dislanir(self):
        with tempfile.TemporaryDirectory() as t:
            v, h = Path(t) / "veri", Path(t) / "bilgi"
            v.mkdir()
            _yaz_jsonl(v / "egitim.jsonl", [
                _konusma("FAR 0.024 ve hava 640 K iken adyabatik alev sıcaklığı?", "alev_sicakligi",
                         {"T3_K": 640.0, "FAR": 0.024}, "SONUÇ: 2100 K"),
                _konusma("T4 1500 K için gereken FAR nedir, T3 700 K?", "far_hesapla",
                         {"T3_K": 700.0, "T4_K": 1500.0}, "SONUÇ: 0.025 -")])
            _yaz_jsonl(v / "test.jsonl", [_konusma("GİZLİ test sorusu alev", "alev_sicakligi", {"FAR": 0.03}, "x")])
            aj = Path(t) / "araclar.json"
            aj.write_text(json.dumps({"yanma-hesap": {"alev_sicakligi": {}, "far_hesapla": {}}}), encoding="utf-8")
            oz = ornek.kur(v, h, aj)
            self.assertEqual(oz["ornek"], 2)                  # test dosyası dizine girmez
            r = ornek.ara(h, "adyabatik alev sıcaklığı hesapla", k=1)
            self.assertEqual(r["ornekler"][0]["cagrilar"][0]["arac"], "yanma-hesap_alev_sicakligi")
            self.assertIn("kopyalama", r["not"])

    def test_kopya_denetimi_bir_kez_uyarir(self):
        with tempfile.TemporaryDirectory() as t:
            g = str(Path(t) / "gunluk.jsonl")
            kanca.ornek_kaydet({"ornekler": [{"cagrilar": [{"argumanlar": {"T3_K": 640.0, "FAR": 0.024}}]}]}, g)
            ilk = kanca.kopya_denetle("yanma-hesap_alev_sicakligi", {"T3_K": 640.0, "FAR": 0.031}, g)
            self.assertEqual(ilk["karar"], "engelle")
            self.assertIsNone(kanca.kopya_denetle("yanma-hesap_alev_sicakligi", {"T3_K": 640.0, "FAR": 0.031}, g))
            self.assertIsNone(kanca.kopya_denetle("yanma-hesap_alev_sicakligi", {"T3_K": 700.0, "FAR": 0.031}, g))


class Kurulum(unittest.TestCase):
    """Model sunucusu bağlantısı ve kitle gelen araç kodları."""

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(KIT))
        import kur
        cls.kur = kur

    def test_vllm_saglayici_anahtar_dosyaya_yazilmaz(self):
        d = self.kur.saglayici_tanimi("vllm/Qwen/Qwen3-32B", "http://llm.kurum:8000/v1/", "VLLM_API_KEY", 32768)
        p = d["vllm"]
        self.assertEqual(p["options"]["baseURL"], "http://llm.kurum:8000/v1")
        self.assertEqual(p["options"]["apiKey"], "{env:VLLM_API_KEY}")
        self.assertIn("Qwen/Qwen3-32B", p["models"])
        self.assertEqual(p["models"]["Qwen/Qwen3-32B"]["limit"]["context"], 32768)
        self.assertNotIn("apiKey", self.kur.saglayici_tanimi("vllm/m", "http://x/v1")["vllm"]["options"])
        with self.assertRaises(ValueError):
            self.kur.saglayici_tanimi("model_adi_yalniz", "http://x/v1")

    def test_arac_sunuculari_kitten_calisir(self):
        llm = KIT / "araclar" / "yanma_ajan" / "llm"
        for ad in ("mcp_sunucu.py", "araclar.py", "aerojet_araclar.py", "atolye_araclar.py", "cfd_kesit.py",
                   "sicak_paket.py", "hava_dagilimi.py"):
            self.assertTrue((llm / ad).exists(), ad)
        self.assertTrue((KIT / "araclar" / "yanma_ajan" / "combustor" / "__init__.py").exists())
        self.assertTrue((KIT / "araclar" / "ANSYS_WORKBENCH" / "aerojet" / "komut" / "ortak.py").exists())
        with tempfile.TemporaryDirectory() as t:
            s = self.kur.mcp_sunuculari(Path(t), "py.exe", None, None)
        self.assertEqual(Path(s["yanma-hesap"]["command"][1]), llm / "mcp_sunucu.py")
        self.assertEqual(s["yanma-cfd"]["environment"]["ANSYS_WORKBENCH"], str(self.kur.WB_AYNA))

    def test_kit_kodunda_kisisel_yol_yok(self):
        for f in (KIT / "araclar").rglob("*.py"):
            for i, satir in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
                kod = satir.split("#")[0]
                if "Users\\\\hasret" in kod or "Users/hasret" in kod:
                    self.assertTrue(kod.strip().startswith(("python ", "\"\"\"")) or "hepsi.py" in kod,
                                    f"{f.name}:{i}")


class AracKurali(unittest.TestCase):
    """Araç yokken modelin hesabı kendi koduna dökmemesi için kurulum önlemleri."""

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(KIT))
        sys.path.insert(0, str(KIT / "araclar" / "yanma_ajan" / "llm"))
        import kur
        import cli_araci
        cls.kur, cls.cli = kur, cli_araci

    def test_ajanlar_hesap_kuralini_tasir_ve_hazir_ajanlar_kapali(self):
        with tempfile.TemporaryDirectory() as t:
            h = Path(t)
            self.kur.ajanlari_yaz(h, "vllm/m", ["rag", "yanma-hesap", "yanma-cfd", "yanma-atolye"])
            for f in (h / ".opencode" / "agents").glob("*.md"):
                self.assertIn("Hesap kuralı", f.read_text(encoding="utf-8"), f.name)
            self.kur.opencode_json(h, "vllm/m", {}, "http://x/v1")
            d = json.loads((h / "opencode.json").read_text(encoding="utf-8"))
        self.assertTrue(d["agent"]["build"]["disable"])
        self.assertIn("yanma-hesap", self.kur.AJANLAR["c-mitcad"]["mcp"])

    def test_ajanlar_eksik_veri_kuralini_tasir_ve_skill_kurulur(self):
        with tempfile.TemporaryDirectory() as t:
            h = Path(t)
            self.kur.ajanlari_yaz(h, "vllm/m", ["rag"])
            for f in (h / ".opencode" / "agents").glob("*.md"):
                metin = f.read_text(encoding="utf-8")
                self.assertIn("Eksik veri kuralı", metin, f.name)
                self.assertIn("or-y-eksik-veri-tumu", metin, f.name)
            adlar = self.kur.skilleri_kopyala(h)["ortak"]
        self.assertIn("or-y-eksik-veri-tumu", adlar)

    def test_skill_ekleri_mevcut(self):
        tum = "\n".join(f.read_text(encoding="utf-8") for f in (KIT / "skills").rglob("SKILL.md"))
        for ifade in ("katı", "geçerlilik aralığı", "p_ref", "E_min", "ağ bağımsızlığı", "Ağ isteği geldiğinde",
                      "reverse-flow", "görüş kartı"):
            self.assertIn(ifade, tum, ifade)

    def test_combustor_araci_korur(self):
        self.assertIn("hata", self.cli.combustor("rm", ["-rf"]))
        self.assertIn("hata", self.cli.combustor("tune", ["requirements/aerojet_cc_r02.json", "--out-mitcad",
                                                          "models/AeroJET-CC-R02.mitcad"]))
        self.assertIn("hata", self.cli.combustor("run", ["requirements/x.json", "-o", "C:/Windows/x"]))
        self.assertIn("hata", self.cli.combustor("tune", ["requirements/aerojet_cc_r02.json"]))

    def test_skill_komutlari_arac_notu_tasir(self):
        for f in (KIT / "skills").rglob("*.md"):
            s = f.read_text(encoding="utf-8")
            if "python -m combustor" in s:
                self.assertIn("yanma-hesap_combustor", s, f)
