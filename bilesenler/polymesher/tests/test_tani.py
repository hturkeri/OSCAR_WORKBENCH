"""Tanı çıktıları (pm_tani.hpp, docs/tani_ciktilari.md): polyMesher'ın ağla birlikte yazdığı cellSet / faceSet
dosyaları, polymesher_tani.json ve 0/katmanNo, 0/sutunNo alanları günlükle ve birbirleriyle tutarlı mı.

İkili: ortam değişkeni PM_BACKEND (diğer testlerdeki gibi; yoksa PM_TANI_IKILI); verilmezse ya da çalıştırılamıyorsa testler atlanır.
Gmsh kitaplığı için LD_LIBRARY_PATH çağıran tarafından verilir. Vaka: run/accept/keskin_kama (mimesh çekirdeği;
3 katman, iki duvar; günlükte sınır dışı hücre ve 70 derece üstü yüz bulunan küçük kabul vakası).

  PM_BACKEND=/yol/polyMesher_occt LD_LIBRARY_PATH=<gmsh>/lib python -m pytest -q tests/test_tani.py
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest

REPO = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
IKILI = os.environ.get("PM_BACKEND") or os.environ.get("PM_TANI_IKILI") or ""
VAKA = os.path.join(REPO, "run", "accept", "keskin_kama")
AG_DOSYALARI = ("points", "faces", "owner", "neighbour", "boundary")
HUCRE_KUMELERI = ("kotuHucreler", "nonOrthoHucreler", "carpikHucreler", "gecersizHucreler", "dusukOQHucreler")
YUZ_KUMELERI = ("nonOrthoYuzler", "carpikYuzler", "gecersizYuzler")


def kos(dizin, ek_cfg=(), ortam=None, is_parcacigi=2):
    """keskin_kama vakasını dizin içinde koşar; (çıkış kodu, günlük metni, vaka klasörü) döner."""
    os.makedirs(dizin, exist_ok=True)
    shutil.copy(VAKA + ".step", dizin)
    with open(VAKA + ".cfg", encoding="utf-8") as f:
        cfg = f.read()
    cfg += "\nmesher mimesh\nmeshFormat ascii\nreviewQuality off\ncheckMeshLimits off\n" + "".join(s + "\n" for s in ek_cfg)
    with open(os.path.join(dizin, "keskin_kama.cfg"), "w", encoding="utf-8") as f:
        f.write(cfg)
    env = dict(os.environ, PM_THREADS=str(is_parcacigi), OMP_NUM_THREADS=str(is_parcacigi))
    # keskin kenarda katman dusurme (PM_BL_CONST_DROP) bu vakayi temizler; kumelerin dolu olmasi icin eski davranis
    env["PM_BL_CONST_DROP"] = "0"
    env.pop("PM_TANI", None)
    env.update(ortam or {})
    o = subprocess.run([IKILI, "keskin_kama.cfg"], cwd=dizin, env=env, capture_output=True, text=True, errors="replace")
    return o.returncode, o.stdout + o.stderr, os.path.join(dizin, "keskin_kamaCase")


def liste_oku(yol):
    """ASCII OpenFOAM liste dosyası (cellSet / faceSet / labelList): başlık, sayı, parantez içinde değerler."""
    with open(yol, encoding="ascii") as f:
        t = f.read()
    govde = t[t.index("}") + 1:]
    m = re.search(r"(\d+)\s*\(([^)]*)\)", govde)
    n, v = int(m.group(1)), [int(x) for x in m.group(2).split()]
    assert n == len(v), (yol, n, len(v))
    return t, v


def alan_oku(yol):
    """ASCII volScalarField: internalField değerleri (tam sayı) ve yama -> değer listesi (calculated olanlar)."""
    with open(yol, encoding="ascii") as f:
        t = f.read()
    m = re.search(r"internalField\s+nonuniform List<scalar>\s*(\d+)\s*\(([^)]*)\)", t)
    ic = [int(x) for x in m.group(2).split()]
    assert int(m.group(1)) == len(ic)
    yamalar = {}
    sinir = t[t.index("boundaryField"):]
    for b in re.finditer(r"\n    (\S+)\n    \{\n(.*?)\n    \}", sinir, re.S):
        mv = re.search(r"value\s+nonuniform List<scalar>\s*(\d+)\s*\(([^)]*)\)", b.group(2))
        yamalar[b.group(1)] = [int(x) for x in mv.group(2).split()] if mv else None
    return t, ic, yamalar


def gunluk_sayilari(log):
    m = re.search(r"faces above (\d+) deg: (\d+), above skewness ([\d.]+): (\d+); cells below the limits: (\d+)", log)
    q = re.search(r"\[POLYQ\] metric=orthogonal_quality .* esik_alti=(\d+)", log)
    c = re.search(r"points (\d+)\s+faces (\d+) \(internal (\d+)\)\s+cells (\d+)", log)
    return {"nonortho_yuz": int(m.group(2)), "carpik_yuz": int(m.group(4)), "sinir_disi_hucre": int(m.group(5)),
            "oq_esik_alti": int(q.group(1)), "yuz": int(c.group(2)), "ic_yuz": int(c.group(3)), "hucre": int(c.group(4))}


def ag_ozeti(vaka):
    d = os.path.join(vaka, "constant", "polyMesh")
    return {a: hashlib.sha1(open(os.path.join(d, a), "rb").read()).hexdigest() for a in AG_DOSYALARI}


@unittest.skipUnless(IKILI and os.path.isfile(IKILI) and os.path.isfile(VAKA + ".cfg"),
                     "PM_BACKEND (polyMesher ikilisi) verilmedi ya da keskin_kama vakası yok")
class TaniCiktilari(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kok = tempfile.mkdtemp(prefix="pm_tani_test_")
        # varsayılan (auto) + alanlar; 2 iş parçacığı
        cls.rc, cls.log, cls.vaka = kos(os.path.join(cls.kok, "alan"), ek_cfg=("diagFields on",))
        if "[STAGE] WRITE end" not in cls.log:
            shutil.rmtree(cls.kok, ignore_errors=True)
            raise unittest.SkipTest("polyMesher bu ortamda çalışmadı: " + cls.log[-300:])
        cls.sayi = gunluk_sayilari(cls.log)
        cls.sets = os.path.join(cls.vaka, "constant", "polyMesh", "sets")
        with open(os.path.join(cls.vaka, "polymesher_tani.json"), encoding="utf-8") as f:
            cls.tani = json.load(f)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.kok, ignore_errors=True)

    def kume(self, ad):
        return liste_oku(os.path.join(self.sets, ad))

    def test_vaka_sinir_disi_hucre_iceriyor(self):
        # testin anlamlı olması için: bu vakada günlük sınır dışı hücre ve 70 derece üstü yüz bildirir
        self.assertGreater(self.sayi["sinir_disi_hucre"], 0)
        self.assertGreater(self.sayi["nonortho_yuz"], 0)

    def test_kume_sayilari_gunlukle_ayni(self):
        self.assertEqual(len(self.kume("kotuHucreler")[1]), self.sayi["sinir_disi_hucre"])
        self.assertEqual(len(self.kume("nonOrthoYuzler")[1]), self.sayi["nonortho_yuz"])
        self.assertEqual(len(self.kume("dusukOQHucreler")[1]), self.sayi["oq_esik_alti"])
        carpik = os.path.join(self.sets, "carpikYuzler")
        self.assertEqual(len(liste_oku(carpik)[1]) if os.path.exists(carpik) else 0, self.sayi["carpik_yuz"])
        self.assertNotIn("[TANI] note", self.log)

    def test_kume_dosyalari_bicim_ve_sira(self):
        for ad in os.listdir(self.sets):
            t, v = self.kume(ad)
            self.assertIn(ad, HUCRE_KUMELERI + YUZ_KUMELERI)
            sinif = "cellSet" if ad in HUCRE_KUMELERI else "faceSet"
            self.assertIn("class       %s;" % sinif, t)
            self.assertIn('note        "polyMesher tani";', t)
            self.assertIn("object      %s;" % ad, t)
            self.assertTrue(v, ad + ": boş küme yazılmamalı")
            self.assertEqual(v, sorted(set(v)), ad + ": artan ve yinelemesiz olmalı")
            self.assertLess(v[-1], self.sayi["hucre"] if sinif == "cellSet" else self.sayi["yuz"])

    def test_birlesik_kume_parcalarin_birlesimi(self):
        parca = set()
        for ad in ("nonOrthoHucreler", "carpikHucreler", "gecersizHucreler"):
            if os.path.exists(os.path.join(self.sets, ad)):
                parca |= set(self.kume(ad)[1])
        self.assertEqual(parca, set(self.kume("kotuHucreler")[1]))

    def test_nonortho_hucreler_yuzlerin_hucreleri(self):
        d = os.path.join(self.vaka, "constant", "polyMesh")
        owner, neigh = liste_oku(os.path.join(d, "owner"))[1], liste_oku(os.path.join(d, "neighbour"))[1]
        yuzler = self.kume("nonOrthoYuzler")[1]
        self.assertLess(max(yuzler), len(neigh), "70 derece üstü yüzler iç yüz olmalı")
        self.assertEqual(sorted({owner[f] for f in yuzler} | {neigh[f] for f in yuzler}), self.kume("nonOrthoHucreler")[1])

    def test_json_ozet(self):
        t = self.tani
        self.assertEqual(t["schema"], "polymesher-tani/1")
        self.assertEqual(t["gunluk"], {k: self.sayi[k] for k in ("sinir_disi_hucre", "nonortho_yuz", "carpik_yuz", "oq_esik_alti")})
        self.assertEqual((t["sayilar"]["hucre"], t["sayilar"]["yuz"], t["sayilar"]["ic_yuz"]),
                         (self.sayi["hucre"], self.sayi["yuz"], self.sayi["ic_yuz"]))
        self.assertEqual(sorted(k["ad"] for k in t["kumeler"]), sorted(os.listdir(self.sets)))
        for k in t["kumeler"]:
            v = self.kume(k["ad"])[1]
            self.assertEqual(k["sayi"], len(v))
            self.assertEqual(t["sayilar"][k["ad"]], len(v))
            self.assertEqual(sum(k["tur_sayilari"].values()), len(v))
            self.assertEqual(len(k["en_kotu"]), min(10, len(v)))
            anahtar = "hucre" if k["tur"] == "cellSet" else "yuz"
            for e in k["en_kotu"]:
                self.assertIn(e[anahtar], v)
                self.assertIn(e["tur"], ("katman", "gecis", "cekirdek", "sinir"))
                for i in range(3):  # merkez kümenin sınırlayıcı kutusunun içinde
                    self.assertLessEqual(k["kutu"]["min"][i] - 1e-12, e["merkez"][i])
                    self.assertGreaterEqual(k["kutu"]["max"][i] + 1e-12, e["merkez"][i])
            deger = [e["deger"] for e in k["en_kotu"]]
            self.assertEqual(deger, sorted(deger, reverse=k["ad"] != "dusukOQHucreler"), k["ad"] + ": en kötü başta")
        no = next(k for k in t["kumeler"] if k["ad"] == "nonOrthoYuzler")
        self.assertGreater(no["en_kotu"][-1]["deger"], t["sinirlar"]["maxNonOrtho"])
        oq = next(k for k in t["kumeler"] if k["ad"] == "dusukOQHucreler")
        self.assertLess(oq["en_kotu"][0]["deger"], t["sinirlar"]["oq_esik"])
        m = re.search(r"orthogonal quality \(polyhedral, larger is better\): min ([\d.]+)", self.log)
        self.assertAlmostEqual(oq["en_kotu"][0]["deger"], float(m.group(1)), delta=5.1e-5)

    def test_katman_alanlari(self):
        t = self.tani
        self.assertEqual(t["alanlar"], ["0/katmanNo", "0/sutunNo", "0/taniKodu"])
        _, katman, yk = alan_oku(os.path.join(self.vaka, "0", "katmanNo"))
        _, sutun, _ = alan_oku(os.path.join(self.vaka, "0", "sutunNo"))
        n = self.sayi["hucre"]
        self.assertEqual((len(katman), len(sutun)), (n, n))
        n_katman = int(re.search(r"^layers n (\d+)", open(VAKA + ".cfg", encoding="utf-8").read(), re.M).group(1))
        self.assertEqual(max(katman), n_katman)
        self.assertTrue(all((k == 0) == (s == -1) for k, s in zip(katman, sutun)), "çekirdek <=> sütun -1")
        # her sütunda katmanlar 1..m birer kez
        sutunlar = {}
        for k, s in zip(katman, sutun):
            if k > 0:
                sutunlar.setdefault(s, []).append(k)
        for s, ks in sutunlar.items():
            self.assertEqual(sorted(ks), list(range(1, len(ks) + 1)), "sütun %d" % s)
        # günlük: duvar yüzleri (tam / geçiş / katmansız) ile sütun sayısı ve katman hücresi sayısı
        tam = gecis = 0
        for m in re.finditer(r"\[BL\] final patch=\S+ n_istenen=(\d+) yuz=(\d+) tam=(\d+) gecis=(\d+) katmansiz=(\d+)", self.log):
            tam, gecis = tam + int(m.group(3)), gecis + int(m.group(4))
        self.assertGreater(tam, 0)
        self.assertEqual(sum(1 for ks in sutunlar.values() if len(ks) == n_katman), tam, "tam sütun sayısı = tüm katmanları olan duvar yüzü")
        self.assertEqual(len(sutunlar), tam + gecis, "sütun sayısı = katman hücresi olan duvar yüzü")
        if gecis == 0:
            self.assertEqual(sum(1 for k in katman if k > 0), n_katman * tam, "katman sayısı x duvar yüzü = katman hücresi")
        self.assertEqual(katman.count(1), len(sutunlar))
        kb = t["katman"]
        self.assertTrue(kb["var"] and kb["tutarli"])
        self.assertEqual((kb["katman_hucre"], kb["sutun"], kb["en_buyuk_katman"]), (sum(1 for k in katman if k > 0), len(sutunlar), n_katman))
        self.assertEqual(kb["katman_basina_hucre"], [katman.count(i) for i in range(n_katman + 1)])
        self.assertEqual(kb["sutun_yukseklikleri_toplami"], kb["katman_hucre"])
        # sınır yüzleri sahibi olan hücrenin değerini taşır: katmanlı duvarlarda 1, diğerlerinde katman hücresine komşu olabilir
        d = os.path.join(self.vaka, "constant", "polyMesh")
        owner = liste_oku(os.path.join(d, "owner"))[1]
        bnd = open(os.path.join(d, "boundary"), encoding="ascii").read()
        for b in re.finditer(r"\n    (\S+)\n    \{.*?nFaces\s+(\d+);\s*startFace\s+(\d+);", bnd, re.S):
            ad, nf, bas = b.group(1), int(b.group(2)), int(b.group(3))
            self.assertEqual(yk[ad], [katman[owner[f]] for f in range(bas, bas + nf)], ad)
        for m in re.finditer(r"\[BL\] final patch=(\S+) n_istenen=\d+ yuz=(\d+) tam=(\d+) gecis=(\d+) katmansiz=(\d+)", self.log):
            self.assertEqual(sum(1 for v in yk[m.group(1)] if v == 1), int(m.group(3)) + int(m.group(4)), m.group(1))

    def test_tani_kodu_kumelerle_ayni(self):
        _, kod, _ = alan_oku(os.path.join(self.vaka, "0", "taniKodu"))
        for bit, ad in ((1, "nonOrthoHucreler"), (2, "carpikHucreler"), (4, "gecersizHucreler"), (8, "dusukOQHucreler")):
            yol = os.path.join(self.sets, ad)
            self.assertEqual([c for c, k in enumerate(kod) if k & bit], liste_oku(yol)[1] if os.path.exists(yol) else [], ad)

    def test_kapali_kip_ag_ayni_ve_dosya_yok(self):
        # PM_TANI=off: hiçbir tanı dosyası yok; ağ dosyaları bayt bayt aynı; 1 iş parçacığı da aynı kümeleri verir
        rc, log, vaka = kos(os.path.join(self.kok, "kapali"), ortam={"PM_TANI": "off"}, is_parcacigi=2)
        self.assertEqual(rc, self.rc)
        self.assertNotIn("[TANI]", log)
        self.assertFalse(os.path.exists(os.path.join(vaka, "constant", "polyMesh", "sets")))
        self.assertFalse(os.path.exists(os.path.join(vaka, "polymesher_tani.json")))
        self.assertFalse(os.path.exists(os.path.join(vaka, "0")))
        self.assertEqual(ag_ozeti(vaka), ag_ozeti(self.vaka))
        self.assertEqual(sorted(os.listdir(os.path.join(vaka, "constant", "polyMesh"))), sorted(AG_DOSYALARI))

    def test_is_parcacigi_bagimsiz_ve_eski_dosya_temizligi(self):
        d = os.path.join(self.kok, "tek")
        rc, log, vaka = kos(d, ek_cfg=("diagFields on",), is_parcacigi=1)
        for kok, _, ds in os.walk(self.vaka):
            for ad in ds:
                if ad in ("polyMesher_kayit.json", "bl_kayit.json"):
                    continue  # süre / yol içerir
                a, b = os.path.join(kok, ad), os.path.join(vaka, os.path.relpath(os.path.join(kok, ad), self.vaka))
                self.assertEqual(open(a, "rb").read(), open(b, "rb").read(), ad + ": 1 ve 2 iş parçacığı aynı baytları yazmalı")
        # aynı klasörde yeniden, alanlar kapalı: 0/ altındaki eski alanlar silinir; yabancı küme dosyasına dokunulmaz
        yabanci = os.path.join(vaka, "constant", "polyMesh", "sets", "kullaniciKumesi")
        with open(yabanci, "w", encoding="ascii") as f:
            f.write("FoamFile\n{\n    version 2.0;\n    format ascii;\n    class cellSet;\n    object kullaniciKumesi;\n}\n\n1\n(\n0\n)\n")
        rc, log, vaka = kos(d, is_parcacigi=1)
        self.assertFalse(os.path.exists(os.path.join(vaka, "0")), "diagFields kapalı: eski alan dosyaları kalmamalı")
        self.assertTrue(os.path.exists(yabanci))
        self.assertTrue(os.path.exists(os.path.join(vaka, "constant", "polyMesh", "sets", "kotuHucreler")))
        self.assertEqual(json.load(open(os.path.join(vaka, "polymesher_tani.json"), encoding="utf-8"))["alanlar"], [])


if __name__ == "__main__":
    unittest.main()
