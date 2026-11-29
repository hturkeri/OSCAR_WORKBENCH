"""tools/bl_olcum.py, tools/lb_olcum.py ve tools/mesh_denetim.py testleri.

Sentetik meshler kodda kurulur: karışık çokgenli (beşgen, üçgen, dörtgen) 2B döşemenin z yönünde katman
katman ötelenmesiyle kesin bilinen çokgen prizma katmanları.  Referans yeniden üretim testi beklenen sayıları
tests/beklenen_referans.json'dan okur; referans dosyası yoksa atlanır.

Çalıştırma: python3 -m pytest tests/test_bl_olcum.py   veya   python3 -m unittest tests.test_bl_olcum
"""
import json
import math
import os
import sys
import tempfile
import unittest

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, ROOT)

import bl_olcum as B  # noqa: E402
import lb_olcum as LB  # noqa: E402
import mesh_denetim as MD  # noqa: E402
from pmgui.meshio_poly import Patch, PolyMesh, build_polymesh, validate_mesh  # noqa: E402

# 2B karışık döşeme (saat yönü tersine): A ve B beşgen (ortak kenarda ara düğüm 6), C üçgen, D dörtgen
P2 = np.array([(0, 0), (1, 0), (2, 0), (2, 1), (1, 1), (0, 1), (1, 0.5), (0, 2), (2, 2)], float)
POLYS = [[0, 1, 6, 4, 5], [1, 2, 3, 4, 6], [5, 4, 7], [4, 3, 8, 7]]


def prizma_mesh(z, shear=None, ekle=None):
    """z: seviye yükseklikleri (z[0]=0 duvar).  shear: seviye başına (dx, dy) kaydırma.  ekle: (seviye L, kenar
    (p,q)) -> L seviyesinde p-q kenarının ortasına ek düğüm (L. ve L+1. katman hücreleri prizma olmaz)."""
    nl = len(z)
    shear = shear or [(0.0, 0.0)] * nl
    pts, idx = [], {}

    def node(l, v):
        key = (l, v)
        if key not in idx:
            x, y = P2[v]
            idx[key] = len(pts)
            pts.append((x + shear[l][0], y + shear[l][1], z[l]))
        return idx[key]

    def mid(l, p, q):
        key = (l, "m", min(p, q), max(p, q))
        if key not in idx:
            a, b = np.array(pts[node(l, p)]), np.array(pts[node(l, q)])
            idx[key] = len(pts)
            pts.append(tuple(0.5 * (a + b)))
        return idx[key]

    def has_ins(l, p, q):
        return ekle is not None and ekle[0] == l and set(ekle[1]) == {p, q}

    def path(l, p, q):  # p -> q kenar yolu, l seviyesinde (ek düğüm dahil)
        return [node(l, p)] + ([mid(l, p, q)] if has_ins(l, p, q) else [])

    def ring(l, poly):
        r = []
        for i, p in enumerate(poly):
            r += path(l, p, poly[(i + 1) % len(poly)])
        return r

    cells = []
    for l in range(1, nl):
        for poly in POLYS:
            faces = [ring(l - 1, poly)[::-1], ring(l, poly)]
            for i, p in enumerate(poly):
                q = poly[(i + 1) % len(poly)]
                bot = path(l - 1, p, q) + [node(l - 1, q)]
                top = path(l, q, p) + [node(l, p)]
                faces.append(bot + top)
            cells.append(faces)
    ztop = z[-1]

    def bp(ci, verts):
        zz = [pts[v][2] for v in verts]
        if max(zz) < 1e-12:
            return "wall"
        if min(zz) > ztop - 1e-12:
            return "top"
        return "side"

    return build_polymesh(np.array(pts), cells, bp, {"wall": "wall", "top": "patch", "side": "wall"})


class TestSentetik(unittest.TestCase):
    def setUp(self):
        self.h1, self.r = 0.1, 1.2
        h = [self.h1 * self.r ** i for i in range(3)]
        self.z = [0.0, h[0], h[0] + h[1], sum(h), sum(h) + 0.5]  # 3 BL + 1 çekirdek prizması
        self.h = h

    def test_mesh_gecerli(self):
        m = prizma_mesh(self.z)
        self.assertTrue(validate_mesh(m).ok)
        self.assertEqual(len(MD.yon_tutarliligi(m)), 0)
        v = MD.hucre_hacimleri(m)
        self.assertTrue(np.all(v > 0))
        self.assertAlmostEqual(v.sum(), 4.0 * self.z[-1], places=12)  # alan 4 (2x1 + 0.5 + 1.5)

    def test_duz_plaka_ideal(self):
        m = prizma_mesh(self.z)
        out, yur, o = B.olc(m, ["wall"], n=3, r=1.2, scale=1.0)
        s = out["yamalar"]["wall"]
        self.assertEqual(s["yuz_sayisi"], 4)
        self.assertEqual(s["taninan_yuz"], 4)
        self.assertEqual(s["derinlik_histogrami"]["4+"], 4)  # çekirdek prizması da sıkı prizma -> 4+
        for i in range(3):
            self.assertAlmostEqual(s["d_medyan_mm"][i], self.h[i], places=12)
        for i in range(2):
            self.assertAlmostEqual(s["oran_medyan"][i], 1.2, places=12)
            self.assertAlmostEqual(s["konum_sapmasi_medyan"][i], 0.0, places=12)
        T = self.h1 * (1.2 ** 3 - 1) / 0.2
        t = s["toplam_medyan_mm"]
        for k in ("katman_medyan_toplami", "yol_uzunlugu", "normal_izdusum", "uctan_uca"):
            self.assertAlmostEqual(t[k], T, places=12, msg=k)
        self.assertAlmostEqual(s["izdusum"]["min_mm"], self.h1, places=12)
        self.assertTrue(s["izdusum"]["hepsi_pozitif"])
        # karışık çokgen kapakları: 5,5,3,4 düğümlü yüzler hepsi tanındı
        self.assertEqual(sorted(np.diff(yur.node_off).tolist()), [3, 4, 5, 5])

    def test_n_genel(self):
        m = prizma_mesh(self.z)
        out, yur, _ = B.olc(m, ["wall"], n=2, r=1.2, scale=1.0)
        s = out["yamalar"]["wall"]
        self.assertEqual(s["gerceklesen_N_histogrami"], {"0": 0, "1": 0, "2": 4})
        self.assertEqual(s["N_ustu_prizma_yuz"], 4)
        self.assertAlmostEqual(s["toplam_medyan_mm"]["katman_medyan_toplami"], self.h[0] + self.h[1], places=12)

    def test_egik_sutun(self):
        # her seviyede x yönünde a_i kayma: d_i = sqrt(a_i^2 + h_i^2), t_i = h_i, uç-uca = |sum|
        a = [0.0, 0.05, 0.15, 0.3, 0.3]
        m = prizma_mesh(self.z, shear=[(x, 0.0) for x in a])
        out, _, _ = B.olc(m, ["wall"], n=3, r=1.2, scale=1.0)
        s = out["yamalar"]["wall"]
        dd = [math.hypot(a[i + 1] - a[i], self.h[i]) for i in range(3)]
        for i in range(3):
            self.assertAlmostEqual(s["d_medyan_mm"][i], dd[i], places=12)
        t = s["toplam_medyan_mm"]
        self.assertAlmostEqual(t["yol_uzunlugu"], sum(dd), places=12)
        self.assertAlmostEqual(t["katman_medyan_toplami"], sum(dd), places=12)
        self.assertAlmostEqual(t["normal_izdusum"], sum(self.h), places=12)
        self.assertAlmostEqual(t["uctan_uca"], math.hypot(a[3], sum(self.h)), places=12)
        self.assertGreater(t["yol_uzunlugu"], t["uctan_uca"])
        self.assertGreater(t["uctan_uca"], t["normal_izdusum"])
        self.assertAlmostEqual(s["izdusum"]["min_mm"], self.h[0], places=12)
        self.assertAlmostEqual(s["oran_medyan"][0], dd[1] / dd[0], places=12)
        # konum sapması: |dx3 - 1.2 dx2| / |dx2|
        dx2 = np.array([a[2] - a[1], 0, self.h[1]])
        dx3 = np.array([a[3] - a[2], 0, self.h[2]])
        self.assertAlmostEqual(s["konum_sapmasi_medyan"][1], np.linalg.norm(dx3 - 1.2 * dx2) / np.linalg.norm(dx2),
                               places=12)

    def test_ucuncu_hucre_prizma_degil(self):
        # 3. seviyede A ile B'nin ortak kenarı (6-4) üzerine ek düğüm: A ve B'nin 3. hücresi tanınmaz
        m = prizma_mesh(self.z, ekle=(3, (6, 4)))
        self.assertTrue(validate_mesh(m).ok)
        out, yur, _ = B.olc(m, ["wall"], n=3, r=1.2, scale=1.0)
        s = out["yamalar"]["wall"]
        self.assertEqual(s["taninan_yuz"], 2)  # C ve D tam
        self.assertEqual(s["tanınmayan_gecis"]["derinlige_gore"]["2"], 2)
        self.assertEqual(s["tanınmayan_gecis"]["nedenler"], {"kapak_dugum_sayisi": 2})
        self.assertEqual(sorted(yur.depth.tolist()), [2, 2, 4, 4])
        # tanınmayanlar 'BL yok' sayılmaz: ilk iki katman yine ölçülür
        self.assertAlmostEqual(s["katman_dagilimi_mm"][0]["medyan"], self.h[0], places=12)
        self.assertEqual(s["katman_dagilimi_mm"][0]["adet"], 4)

    def test_sinir_nedeni(self):
        # yalnız 3 katman, üstü sınır: yürüyüş 'sinir' ile durur, derinlik 3
        m = prizma_mesh(self.z[:4])
        out, yur, _ = B.olc(m, ["wall"], n=3, r=1.2, scale=1.0)
        self.assertTrue(np.all(yur.depth == 3))
        self.assertTrue(np.all(yur.stop == B.SINIR))
        self.assertEqual(out["yamalar"]["wall"]["taninan_yuz"], 4)

    def test_yan_yuz_dortgen_degil(self):
        # 2. seviyede ek düğüm: 1. katmanın üst kapağı 6 düğümlü -> 1. hücre (yan yüzü beşgen, kapak farklı)
        m = prizma_mesh(self.z, ekle=(1, (6, 4)))
        _, yur, _ = B.olc(m, ["wall"], n=3, r=1.2, scale=1.0)
        self.assertEqual(sorted(yur.depth.tolist()), [0, 0, 4, 4])
        self.assertTrue(set(yur.stop[yur.depth == 0].tolist()) <= {B.KAPAK_DUGUM, B.YAN_YUZ, B.YUZ_SAYISI})

    def test_eksik_ve_bos_yama(self):
        m = prizma_mesh(self.z)
        with self.assertRaises(KeyError):
            B.olc(m, ["yok_boyle_yama"], n=3, scale=1.0)
        m.patches.append(Patch("bos", "wall", m.n_faces, 0))
        out, _, _ = B.olc(m, ["bos", "wall"], n=3, scale=1.0)
        self.assertEqual(out["yamalar"]["bos"]["yuz_sayisi"], 0)
        self.assertEqual(out["yamalar"]["wall"]["taninan_yuz"], 4)

    def test_grouped_median(self):
        v = np.array([3.0, 1.0, 2.0, 10.0, 4.0, 5.0, 7.0])
        g = np.array([0, 0, 0, 1, 1, 1, 1])
        np.testing.assert_allclose(B.grouped_median(v, g, 3)[:2], [2.0, 6.0])
        self.assertTrue(np.isnan(B.grouped_median(v, g, 3)[2]))
        np.testing.assert_allclose(B.grouped_median(v, g, 2, lower=True), [2.0, 5.0])

    def test_kayit_karsilastirma_dugum_eslesmesi(self):
        m = prizma_mesh(self.z)
        out, yur, o = B.olc(m, ["wall"], n=3, scale=1.0)
        # kayıt: 2B düğümler 0..8 için ideal sütunlar (son mesh ile aynı)
        cols = [[[*P2[v], zz] for zz in self.z[:4]] for v in range(len(P2))]
        J = {"sema": "polyMesher.bl_kayit/1", "asama": "BL_SONRASI_TET_ONCESI", "birim": "CAD", "olcek": 1.0,
             "istek": {"n": 3, "r": 1.2, "mod": "firstHeight", "h1": self.h1}, "yamalar": ["wall"],
             "sutunlar": {"yama": [0] * len(P2), "dugum": list(range(len(P2))), "n": [3] * len(P2), "xyz": cols,
                          "n_duvar": [[0, 0, 1]] * len(P2), "h_istenen": [self.h1] * len(P2),
                          "durum": ["tam"] * len(P2)}}
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "bl_kayit.json")
            json.dump(J, open(p, "w"))
            rec = B.kayit_oku(p)
        c = B.kayit_karsilastir(m, yur, o, rec, 1.0)
        self.assertEqual(c["eslesme"]["dugum_cakismasi"], len(P2))
        w = c["yamalar"]["wall"]
        self.assertEqual(w["iki_tarafta_N_katman"], len(P2))
        self.assertAlmostEqual(w["toplam_yol_fark_mm"]["maks"], 0.0, places=12)
        self.assertAlmostEqual(w["ilk_adim_yon_degisimi_derece"]["maks"], 0.0, places=5)

    def test_cakisma_ornekleme(self):
        m = prizma_mesh(self.z)
        _, yur, o = B.olc(m, ["wall"], n=3, scale=1.0)
        P, E = MD.bl_ornek_noktalari(m, yur, o, 3, np.random.default_rng(0))
        tot, nin, nfr = MD.sarim_sayilari(m, P)
        self.assertTrue(np.all(nin == 1) and np.all(nfr == 0))
        np.testing.assert_allclose(tot, 1.0, atol=1e-9)
        # bükülmüş mesh: 1. seviyedeki ortak düğüm 4'ü 3. seviyenin üstüne it -> çakışma veya negatif hacim
        m2 = prizma_mesh(self.z)
        k = int(np.flatnonzero((np.abs(m2.points[:, 2] - self.z[1]) < 1e-12) &
                               (np.linalg.norm(m2.points[:, :2] - P2[4], axis=1) < 1e-12))[0])
        m2.points[k, 2] = self.z[3] + 0.1
        vol = MD.hucre_hacimleri(m2)
        self.assertTrue(np.any(vol <= 0))
        # düğüm çevresinde ızgara örneklemesi: bükülen bölgede nokta 0 veya >1 hücrede ya da kesirli sarım
        g = 0.5317 + 0.1311 * np.arange(8)  # yüz düzlemlerine denk gelmeyen değerler
        G = np.array([(x, y, zz) for x in g for y in g for zz in np.linspace(0.01, self.z[3] + 0.15, 9)])
        tot2, nin2, nfr2 = MD.sarim_sayilari(m2, G)
        self.assertTrue(np.any(nin2 != 1) or np.any(nfr2 > 0))
        tot1, nin1, nfr1 = MD.sarim_sayilari(m, G)
        self.assertTrue(np.all(nin1 == 1) and np.all(nfr1 == 0))


class TestLb(unittest.TestCase):
    def test_benzersiz_komsu_ortalamasi(self):
        # düzenli altıgen fan: merkez + 6 komşu uzaklık 1 -> L_b = 1; yinelenen yüz komşuyu tekrar ağırlıklandırmaz
        ang = np.arange(6) * np.pi / 3
        pts = np.vstack([[0, 0, 0], np.c_[np.cos(ang), np.sin(ang), np.zeros(6)], [[3.0, 0, 0]]])
        tris = np.array([[0, 1 + i, 1 + (i + 1) % 6] for i in range(6)])
        y = LB.Yuzey(pts, tris, np.zeros(len(tris), np.int64), ["z"], "test", "mm")
        L, m, ntri, hata = LB.lb_hesapla(y)
        self.assertAlmostEqual(L[0], 1.0, places=12)
        self.assertEqual(m[0], 6)
        y2 = LB.Yuzey(pts, np.vstack([tris, tris[:2]]), np.zeros(8, np.int64), ["z"], "test", "mm")
        L2, m2, ntri2, _ = LB.lb_hesapla(y2)
        self.assertAlmostEqual(L2[0], 1.0, places=12)
        self.assertEqual(ntri2[0], 8)
        self.assertEqual(hata[7], 1)  # bağlantısız düğüm: m = 0 -> açık hata kodu
        self.assertTrue(np.isnan(L[7]))
        # ölçekleme ve öteleme
        y3 = LB.Yuzey(pts * 2.5 + 7.0, tris, np.zeros(6, np.int64), ["z"], "t", "mm")
        self.assertAlmostEqual(LB.lb_hesapla(y3)[0][0], 2.5, places=12)
        # aspect-ratio bölmesi: L_b = 1 mm, A1 -> h1 = 0.188888889
        self.assertAlmostEqual(1.0 / LB.A1_VARSAYILAN, 0.188888888888889, places=12)


BEKLENEN = os.path.join(ROOT, "tests", "beklenen_referans.json")


class TestReferans(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.E = json.load(open(BEKLENEN, encoding="utf-8"))

    def test_bl_referans(self):
        Bx = self.E["bl_mesh"]
        if not os.path.isfile(Bx["dosya"]):
            self.skipTest("referans mesh yok")
        try:
            import h5py  # noqa: F401
        except ImportError:
            self.skipTest("h5py yok")
        mesh, ident = B.mesh_oku(Bx["dosya"])
        self.assertEqual(ident["sha256"], Bx["sha256"])
        out, _, _ = B.olc(mesh, list(Bx["yamalar"]), Bx["N"], Bx["r"], kimlik=ident)
        for y, e in Bx["yamalar"].items():
            s = out["yamalar"][y]
            self.assertEqual(s["taninan_yuz"], e["taninan"])
            self.assertEqual(s["yuz_sayisi"], e["toplam"])
            self.assertEqual(s["tanınmayan_gecis"]["adet"], e["ucuncu_taninmayan"])
            for i in range(3):
                self.assertAlmostEqual(s["d_medyan_mm"][i], e["d"][i], places=9)
            for i in range(2):
                self.assertAlmostEqual(s["oran_medyan"][i], e["oran"][i], places=9)
            self.assertAlmostEqual(s["toplam_medyan_mm"]["katman_medyan_toplami"], e["toplam_mm"], places=9)
            self.assertAlmostEqual(s["izdusum"]["min_mm"], e["min_izdusum"], places=9)
            self.assertTrue(s["izdusum"]["hepsi_pozitif"])
            self.assertAlmostEqual(s["konum_sapmasi_medyan"][1], e["konum3"], places=9)

    def test_lb_referans(self):
        Lx = self.E["lb"]
        if not os.path.isfile(Lx["dosya"]):
            self.skipTest("referans yüzey yok")
        try:
            import h5py  # noqa: F401
        except ImportError:
            self.skipTest("h5py yok")
        yz = LB.oku_fluent_yuzey(Lx["dosya"])
        L, m, ntri, hata = LB.lb_hesapla(yz)
        ids, _ = LB.sec(yz, "plenum_wall", -12, 3, 30.0, None, True, 5)
        self.assertEqual(len(ids), Lx["dugum_sayisi"])
        dL, dh = LB.dagilim(L[ids]), LB.dagilim(L[ids] / Lx["A1"])
        for k in ("min", "p5", "medyan", "p95", "maks"):
            self.assertAlmostEqual(dL[k], Lx["L_b"][k], places=9)
            self.assertAlmostEqual(dh[k], Lx["h_istenen"][k], places=9)


if __name__ == "__main__":
    unittest.main()
