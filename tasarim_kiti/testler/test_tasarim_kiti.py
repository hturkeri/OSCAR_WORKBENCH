"""Tasarım kiti: mikro skill taksonomisi, alt grup ajanları, konsey, örnek üreticisi ve parçalı örnek bankası."""
import gzip
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KIT))
sys.path.insert(0, str(KIT / "rag"))
sys.path.insert(0, str(KIT / "uretim"))


class Taksonomi(unittest.TestCase):
    def setUp(self):
        self.t = json.loads((KIT / "taksonomi.json").read_text(encoding="utf-8"))

    def test_uc_mimari_ve_bes_grup(self):
        self.assertEqual({k["mimari"] for k in self.t}, {"ortak", "aerojet", "turbofan", "turbosaft"})
        for mm in ("turbofan", "turbosaft"):
            gr = {k["grup"] for k in self.t if k["mimari"] == mm}
            self.assertTrue({"tasarim", "analiz", "cad", "degisiklik", "kok-neden"} <= gr, mm)

    def test_kimlikler_tekil_ve_dosyalar_var(self):
        ids = [k["id"] for k in self.t]
        self.assertEqual(len(ids), len(set(ids)))
        for k in self.t:
            f = KIT / "skills" / k["mimari"] / k["grup"] / k["altgrup"] / k["id"] / "SKILL.md"
            self.assertTrue(f.exists(), f)
            self.assertRegex(k["id"], r"^[a-z0-9-]{3,64}$")
            self.assertIn(f"name: {k['id']}", f.read_text(encoding="utf-8"))

    def test_mikro_skill_kucuk(self):
        self.assertLessEqual(max(k["kelime"] for k in self.t), 900)


class Ajanlar(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import kur
        cls.kur = kur
        cls.ids = {k["id"] for k in json.loads((KIT / "taksonomi.json").read_text(encoding="utf-8"))}

    def test_hiyerarsi(self):
        A = self.kur.AJANLAR
        self.assertEqual(A["sef"]["mod"], "primary")
        liderler = [a for a in A if a.startswith("lider-")]
        self.assertEqual(len(liderler), 5)
        for l in liderler:
            for u in A[l]["alt_ajan"]:
                self.assertIn(u, A)
            self.assertLessEqual(len(A[l]["alt_ajan"]), 9)
        for a in A["sef"]["alt_ajan"]:
            self.assertIn(a, A)

    def test_her_skill_var_ve_uzman_baglami_kucuk(self):
        sozluk = {k["id"]: k["kelime"] for k in json.loads((KIT / "taksonomi.json").read_text(encoding="utf-8"))}
        for ad, a in self.kur.AJANLAR.items():
            for s in a["skill"]:
                self.assertIn(s, self.ids, f"{ad}: {s}")
            self.assertTrue(a["skill"], ad)
            if not ad.startswith(("sef", "lider", "denetci")):
                self.assertLess(sum(sozluk[s] for s in a["skill"]), 12000, ad)

    def test_konsey_protokolu_liderlerde(self):
        with tempfile.TemporaryDirectory() as t:
            self.kur.ajanlari_yaz(Path(t), "vllm/m", ["rag", "yanma-hesap"])
            m = (Path(t) / ".opencode" / "agents" / "lider-tasarim.md").read_text(encoding="utf-8")
        self.assertIn("or-y-konsey-protokolu", m)
        self.assertIn("action: \"subagent\"", m)

    def test_lider_hesabi_aracli_uzmana_devreder(self):
        """Lider araç görmez; yönergesi hesabı aracı olan uzmana devretmeyi söylemeli (2. ödev teslimindeki VETO)."""
        A = self.kur.AJANLAR
        for l in [a for a in A if a.startswith("lider-")]:
            self.assertEqual(A[l]["mcp"], ["rag", "yanma-hesap"])
            self.assertIn("devret", A[l]["metin"])
        m = A["lider-tasarim"]["metin"]
        self.assertIn("t-boyut: yanma-hesap", m)
        self.assertIn("ters_akis_tasarla", "".join(open(KIT / "araclar" / "yanma_ajan" / "llm" / "araclar.py",
                                                         encoding="utf-8").read().split("ARACLAR", 1)[1:]))
        self.assertIn("yanma-hesap", A["t-boyut"]["mcp"])

    def test_yerlesik_saglayici_provider_yazmaz(self):
        import json as _j
        with tempfile.TemporaryDirectory() as t:
            self.kur.opencode_json(Path(t), "openai/gpt-x", {}, "yok")
            d = _j.loads((Path(t) / "opencode.json").read_text(encoding="utf-8"))
            self.assertNotIn("provider", d)
            self.kur.opencode_json(Path(t), "vllm/q", {}, "http://h:8000/v1", "VLLM_API_KEY")
            d = _j.loads((Path(t) / "opencode.json").read_text(encoding="utf-8"))
            self.assertEqual(d["provider"]["vllm"]["options"]["apiKey"], "{env:VLLM_API_KEY}")

    def test_eksik_veri_kurali_arac_ciktisini_sormaz(self):
        """3. ödev denemesinde ajan delik çapı, H_t, yakıt gibi araç çıktılarını 'eksik' sayıp durdu."""
        m = next((KIT / "skills").rglob("or-y-eksik-veri-tumu/SKILL.md")).read_text(encoding="utf-8")
        self.assertIn("Araçla sentez", m)
        self.assertIn("çıktısı ya da kendi varsayımıdır", m)

    def test_alt_ajan_derinligi_uzmana_yeter(self):
        """Sınav 2 3. tur: lider uzmanı çağıramadı, 'Subagent depth limit reached (1)'."""
        with tempfile.TemporaryDirectory() as t:
            self.kur.opencode_json(Path(t), "openai/m", {}, url="yok")
            d = json.loads((Path(t) / "opencode.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(d["experimental"]["subagent_depth"], 2)

    def test_hesap_araclari_sorusuz_calisir(self):
        """MCP varsayılanı 'ask': alt ajanda cevapsız kalır, araç çalışmaz (Sınav 2, Luna turu)."""
        with tempfile.TemporaryDirectory() as t:
            self.kur.opencode_json(Path(t), "openai/m", {"rag": {}, "yanma-hesap": {}}, url="yok")
            izin = json.loads((Path(t) / "opencode.json").read_text(encoding="utf-8"))["permissions"]
        etki = {p["action"]: p["effect"] for p in izin}
        self.assertEqual(etki["yanma-hesap_*"], "allow")
        self.assertEqual(etki["rag_*"], "allow")
        self.assertEqual(etki["yanma-hesap_aerojet_revizyon"], "ask")
        self.assertEqual(etki["shell"], "deny")

    def test_denetci_baglama_bakmadan_eksik_demez(self):
        """Luna turu: denetçi bağlamda yazan enjektör sayısını 'eksik' sayıp veto etti."""
        m = self.kur.AJANLAR["denetci"]["metin"]
        self.assertIn("bağlam/ister", m)
        self.assertIn("ona bağlı sayıyı engeller", m)
        self.assertIn("Eksik girdi yalnız kendisine bağlı sayıyı", self.kur.SORU_KURALI)

    def test_denetci_duzeltme_listesi_doner(self):
        """Luna turu: veto doğru sayıları geri çektirdi; denetçi düzeltme listesi dönmeli, şef bir tur düzeltmeli."""
        A = self.kur.AJANLAR
        self.assertIn("'DÜZELT:'", A["denetci"]["metin"])
        self.assertIn("yuvarlama farkı", A["denetci"]["metin"])
        self.assertIn("yanma-hesap", A["denetci"]["mcp"])
        self.assertIn("tek bir düzeltme turu", A["sef"]["metin"])
        self.assertIn("ikinci kez", A["sef"]["metin"])
        self.assertIn("üçüncü tur yok", A["sef"]["metin"])
        self.assertIn("İkinci denetimde yalnız değişen bölümlere", A["denetci"]["metin"])
        self.assertIn("kanit: <araç adı>(<argümanlar>) → <çıktı>", A["lider-tasarim"]["metin"])

    def test_sef_denetciyi_bir_kez_sonda_cagirir(self):
        """Luna denemesi: denetçi sonuçlar gelmeden ~12 kez çağrıldı; ara rapor da yayımlandı."""
        m = self.kur.AJANLAR["sef"]["metin"]
        self.assertIn("yalnız bir kez, bütün görevler sonuçlandıktan", m)
        self.assertIn("Denetimden önce öğrenciye rapor yazma", m)

    def test_denetci_sozel_iddiayi_kaynakla_denetler(self):
        m = self.kur.AJANLAR["denetci"]["metin"]
        self.assertIn("rag_bilgi_ara", m)
        self.assertIn("kaynaksız", m)

    def test_bastirilmis_desen_ana_sonuc_degil(self):
        for m in (self.kur.AJANLAR["denetci"]["metin"], self.kur.ARAC_KURALI, self.kur.LIDER_ARAC_KURALI):
            self.assertIn("fiili geometri", m)

    def test_eksik_girdi_ve_onay_bagimsiz_kismi_bekletmez(self):
        """Luna: şef işe başlamadan eksik girdi ve onay sorup durdu."""
        m = self.kur.AJANLAR["sef"]["metin"]
        self.assertNotIn("lidere gitmeden öğrenciye sor", m)
        self.assertIn("ona bağlı olmayan kısımların çözülmesini bekletmez", m)
        self.assertIn("Sorular ve onay istekleri", m)
        self.assertIn("bağımsız kısımları çöz", self.kur.SORU_KURALI)

    def test_sef_gorev_etiketi_yeniden_deneme_ve_bosta_beklemez(self):
        """Luna: paralel görevlerde kart karıştı, CAD görevi dönmedi, şef 'bekliyorum' deyip durdu."""
        m = self.kur.AJANLAR["sef"]["metin"]
        for parca in ("'[etiket] açıklama'", "bir kez yeni görev olarak yeniden", "'alınamadı: <neden>'",
                      "Asla boşta bekleme", "Başka bir görevin oturumunu (sessionID)"):
            self.assertIn(parca, m)
        self.assertIn("görev etiketini", self.kur.AJANLAR["lider-tasarim"]["metin"])
        self.assertIn("gerçekten ihtiyaç duyduğu girdiler", self.kur.AJANLAR["lider-degisiklik"]["metin"])

    def test_genelleme_kurallari(self):
        """Genelleme turu: özel aracı olmayan hesap boş kaldı, verilen gözlemler atıldı, delik değişikliğinde salt
        okuma denetimi yapılmadı, onay isteği değerlendirilmedi, modelde olmayan özellik söylenmedi."""
        K = self.kur
        for m in (K.ARAC_KURALI, K.LIDER_ARAC_KURALI):
            self.assertIn("yanma-hesap_hesap_makinesi", m)
            self.assertIn("onay ya da eksik girdi sormadan önce", m)
            self.assertIn("yayınlanmış parametrelerinde yoksa", m)
        self.assertIn("veridir", K.SORU_KURALI)
        self.assertIn("destekliyor mu, çürütüyor mu", K.SORU_KURALI)
        self.assertIn("daha güvenli seçeneği", K.SORU_KURALI)
        self.assertIn("daha güvenli seçeneği", K.AJANLAR["sef"]["metin"])

    def test_lider_araci_yok_diye_durmaz(self):
        """3. denemede lider, tüm ajanlara eklenen 'araç listende yoksa DUR' kuralı yüzünden devretmedi."""
        with tempfile.TemporaryDirectory() as t:
            self.kur.ajanlari_yaz(Path(t), "vllm/m", ["rag", "yanma-hesap"])
            lider = (Path(t) / ".opencode" / "agents" / "lider-tasarim.md").read_text(encoding="utf-8")
            uzman = (Path(t) / ".opencode" / "agents" / "t-boyut.md").read_text(encoding="utf-8")
        self.assertNotIn("listende yoksa, çalışmıyorsa ya da hata veriyorsa DUR", lider)
        self.assertIn("yanma-hesap_delik_esdeger", lider)
        self.assertIn("yanma-hesap_ters_akis_tasarla", uzman)
        self.assertIn("yanma-hesap_delik_esdeger", uzman)

    def test_ister_dosyalari_bilgi_dizinine_girer(self):
        with tempfile.TemporaryDirectory() as t:
            self.kur.bilgi_topla(Path(t), None, None)
            for ad in ("ornek_turbosaft_ters_akis.json", "ornek_annular_turbofan.json", "aerojet_cc_r02.json"):
                self.assertTrue((Path(t) / "bilgi" / "requirements" / ad).exists(), ad)


class Uretec(unittest.TestCase):
    def test_kok_neden_kurallari_iki_yonlu(self):
        from kok_neden_kurallari import KURALLAR, kural_bul
        for k in KURALLAR:
            self.assertTrue(k["yan"] and k["etki"] and k["dogrulama"], k["desen"])
            self.assertIsNone(re.search(r"\d+\.\d", k.get("oneri", "")), k["desen"])  # kuralda sayı yok
        self.assertEqual(kural_bul("Dış liner metal sıcaklığı")["desen"], "metal sıcaklığı")
        self.assertEqual(kural_bul("OL4 (seyreltme) jet nüfuzu Y/(H/2)")["desen"], "jet nüfuzu")

    def test_ucuz_ornekler_deterministik_ve_aracli(self):
        import random
        import ornek_uret as V
        a = [V.u_far(random.Random(5), "turbofan") for _ in range(1)][0]
        b = [V.u_far(random.Random(5), "turbofan") for _ in range(1)][0]
        self.assertEqual(a, b)
        self.assertEqual(a["cagrilar"][0]["arac"], "yanma-hesap_far_hesapla")
        o = V.u_donus(random.Random(7), "turbosaft")
        self.assertEqual(o["mimari"], "turbosaft")
        self.assertIn("SONUÇ:", o["cevap"])

    def test_eksik_veri_ornegi_sayi_uretmez(self):
        import random
        import ornek_uret as V
        for i in range(20):
            o = V.e_eksik(random.Random(i), "turbosaft")
            self.assertEqual(o["cagrilar"], [])
            self.assertNotIn("SONUÇ", o["cevap"])


class ParcaliBanka(unittest.TestCase):
    def test_kur_ve_mimari_suzgecli_ara(self):
        import ornek_fts
        ornekler = [
            {"id": "a1", "mimari": "turbosaft", "grup": "tasarim", "altgrup": "boyut", "tur": "arac", "ajan": "t-boyut",
             "konu": "ts-t-liner-donus", "soru": "Ters akışlı oda dönüş kanalı kaybı?",
             "cagrilar": [{"arac": "yanma-hesap_ters_akis_donus", "argumanlar": {}}], "cevap": "x"},
            {"id": "a2", "mimari": "turbofan", "grup": "tasarim", "altgrup": "termo", "tur": "arac", "ajan": "t-boyut",
             "konu": "or-t-termo", "soru": "Dönüş kanalı yok; FAR nedir?",
             "cagrilar": [{"arac": "yanma-hesap_far_hesapla", "argumanlar": {}}], "cevap": "y"}]
        with tempfile.TemporaryDirectory() as t:
            k = Path(t) / "ornekler"
            for o in ornekler:
                (k / o["mimari"]).mkdir(parents=True, exist_ok=True)
                with gzip.open(k / o["mimari"] / "p000.jsonl.gz", "wt", encoding="utf-8") as f:
                    f.write(json.dumps(o, ensure_ascii=False) + "\n")
            h = Path(t) / "dizin"
            self.assertEqual(ornek_fts.kur(k, h), {"turbofan": 1, "turbosaft": 1})
            r = ornek_fts.ara(h, "dönüş kanalı kaybı", k=2, mimari="turbosaft")
            self.assertEqual(r["ornekler"][0]["cagrilar"][0]["arac"], "yanma-hesap_ters_akis_donus")
            self.assertEqual({o["mimari"] for o in ornek_fts.ara(h, "dönüş kanalı", k=2)["ornekler"]},
                             {"turbofan", "turbosaft"})


if __name__ == "__main__":
    unittest.main()
