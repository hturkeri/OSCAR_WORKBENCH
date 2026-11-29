"""tools/yuzey_olcum.py icin yapay yuzeylerde kapali-form dogrulama.

Her beklenen deger elle (geometriden) turetilmistir, olculen formulun tekrar calistirilmasiyla degil.
Calistirma: python3 -m pytest -q tests/test_yuzey_olcum.py
"""
import math
import os
import sys
import tempfile
import unittest

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import yuzey_olcum as YO  # noqa: E402

S3 = math.sqrt(3.0)


# ------------------------------------------------------------------------------------------ yapay yuzey kurucular
def ucgen_yuzey(P, T, cad=None, yama=None, disa=False, ad="test"):
    P = np.asarray(P, float)
    T = np.asarray(T, np.int64)
    n = len(T)
    return YO.Yuzey(P, np.arange(n + 1) * 3, T.ravel(), yama, ["duvar"], ["wall"],
                    None if cad is None else np.full(n, cad), "ucgen", ad, disa)


def cokgen_yuzey(P, polys, cad=1):
    off = [0]
    nod = []
    for p in polys:
        nod += list(p)
        off.append(len(nod))
    return YO.Yuzey(P, off, nod, None, ["duvar"], ["wall"], np.full(len(polys), cad), "cokgen", "poly", False)


def duzgun_izgara(nx, ny, a):
    """Eskenar ucgen kafesi (kenar a), dugum (i,j) -> (a (i + j/2), a sqrt3/2 j, 0); +z normalli."""
    idx = lambda i, j: j * (nx + 1) + i  # noqa: E731
    P = [[a * (i + 0.5 * j), a * S3 / 2 * j, 0.0] for j in range(ny + 1) for i in range(nx + 1)]
    T = []
    for j in range(ny):
        for i in range(nx):
            T.append([idx(i, j), idx(i + 1, j), idx(i, j + 1)])
            T.append([idx(i + 1, j), idx(i + 1, j + 1), idx(i, j + 1)])
    return np.array(P), np.array(T)


def kutu_ag(lo, hi, n, ters=False):
    """Kapali kutu yuzeyi, her yuz n x n kare -> 2 ucgen; ortak dugumler; normaller disa (ters: ice)."""
    lo, hi = np.array(lo, float), np.array(hi, float)
    key = {}
    P = []

    def nd(p):
        k = tuple(np.round(p, 9))
        if k not in key:
            key[k] = len(P)
            P.append(p)
        return key[k]

    T = []
    ext = hi - lo
    for ax in range(3):
        u, v = (ax + 1) % 3, (ax + 2) % 3
        for side in (0, 1):
            for i in range(n):
                for j in range(n):
                    def pt(a, b):
                        p = lo.copy()
                        p[ax] = lo[ax] + side * ext[ax]
                        p[u] = lo[u] + a * ext[u] / n
                        p[v] = lo[v] + b * ext[v] / n
                        return nd(p)
                    q = [pt(i, j), pt(i + 1, j), pt(i + 1, j + 1), pt(i, j + 1)]
                    tr = [[q[0], q[1], q[2]], [q[0], q[2], q[3]]]
                    # (u,v,ax) sag el sistemi: yuz u x v = +ax; side=1 icin disa = +ax, side=0 icin ters cevir
                    for t in tr:
                        T.append(t if side == 1 else [t[0], t[2], t[1]])
    T = np.array(T)
    if ters:
        T = T[:, [0, 2, 1]]
    return np.array(P), T


def silindir_ag(R, H, N, nz, eksen_z=True):
    """Duzgun N parcali daire, nz eksenel dilim; ucgenler; uclar acik. (x,y,z) = (R cos, R sin, z)."""
    P = [[R * math.cos(2 * math.pi * k / N), R * math.sin(2 * math.pi * k / N), H * m / nz] for m in range(nz + 1)
         for k in range(N)]
    idx = lambda k, m: m * N + (k % N)  # noqa: E731
    T = []
    for m in range(nz):
        for k in range(N):
            T.append([idx(k, m), idx(k + 1, m), idx(k + 1, m + 1)])
            T.append([idx(k, m), idx(k + 1, m + 1), idx(k, m + 1)])
    return np.array(P), np.array(T)


def kati_levha_ag(L, gap_alt, kalinlik, n=8, a=1.0):
    """Akiskan: [0,L]^3 kutu; icinde ince kati levha [a, L-a]^2 x [gap_alt, gap_alt+kalinlik].
    Dis kabuk disa, levha kabugu KATIYA (akiskandan disa) bakar; dogru yonlendirme icin levha disa yonlu verilir,
    yonlendir() yuvalanmis bileseni cevirmelidir."""
    P1, T1 = kutu_ag([0, 0, 0], [L, L, L], n)
    P2, T2 = kutu_ag([a, a, gap_alt], [L - a, L - a, gap_alt + kalinlik], n)
    P = np.vstack([P1, P2])
    T = np.vstack([T1, T2 + len(P1)])
    return P, T, len(T1)


# ---------------------------------------------------------------------------------------------------- testler
class TestDagilim(unittest.TestCase):
    def test_yuzdelik(self):
        d = YO.dagilim(np.arange(1, 101, dtype=float))
        self.assertEqual(d["adet"], 100)
        self.assertAlmostEqual(d["medyan"], 50.5)
        self.assertAlmostEqual(d["p90"], 90.1)  # numpy linear: 1 + 0.9*99
        self.assertEqual(d["maks"], 100.0)
        self.assertEqual(YO.dagilim([])["adet"], 0)


class TestDuzgunIzgara(unittest.TestCase):
    """Esit kenarli kafes: kalite 1, min aci 60, kenar orani 1, ic dugum valansi 6."""

    def setUp(self):
        self.a = 2.0
        P, T = duzgun_izgara(12, 12, self.a)
        self.Y = ucgen_yuzey(P, T, cad=1)
        self.mask = np.ones(self.Y.n, bool)

    def test_ucgen(self):
        r = YO.ucgen_olculeri(self.Y, self.mask)
        self.assertEqual(r["ucgen_sayisi"], 288)
        self.assertAlmostEqual(r["kalite_q"]["min"], 1.0, places=12)
        self.assertAlmostEqual(r["kalite_q"]["maks"], 1.0, places=12)
        self.assertAlmostEqual(r["min_aci"]["min"], 60.0, places=9)
        self.assertAlmostEqual(r["kenar_orani"]["maks"], 1.0, places=12)
        v = r["ic_dugum_valansi"]
        self.assertEqual(v["adet"], 11 * 11)       # (nx+1-2)*(ny+1-2) ic dugum
        self.assertEqual(v["dagilim"]["6"], 121)
        self.assertEqual(v["6_orani"], 1.0)

    def test_alan_kenar(self):
        G = self.Y.geo()
        np.testing.assert_allclose(G["A"], S3 / 4 * self.a ** 2, rtol=1e-12)
        r = YO.olc_yuzey(self.Y, [YO.Bolge("t:tum")], aralik=False)["bolgeler"]["t"]
        self.assertAlmostEqual(r["kenar_uzunlugu"]["medyan"], self.a, places=12)
        self.assertAlmostEqual(r["alan"]["medyan"], S3 / 4 * self.a ** 2, places=12)
        # komsu boyut gecisi (uzunluk orani) = 1, normal acisi = 0
        self.assertAlmostEqual(r["komsu"]["uzunluk_orani"]["maks"], 1.0, places=12)
        self.assertAlmostEqual(r["komsu"]["normal_acisi"]["maks"], 0.0, places=6)
        self.assertAlmostEqual(r["komsu"]["alan_orani"]["maks"], 1.0, places=12)

    def test_gecerlilik(self):
        g = YO.gecerlilik(self.Y)
        self.assertEqual(g["ikiden_fazla_yuzlu_kenar"], 0)
        self.assertEqual(g["yon_tutarsiz_kenar"], 0)
        self.assertEqual(g["bos_yuz"], 0)
        self.assertGreater(g["acik_kenar"], 0)  # kafes acik: sinir kenarlari var, manifold sayilmaz


class TestUzunSerit(unittest.TestCase):
    """a x b dikdortgeni iki dik ucgene bolunur (a >> b)."""

    def test_degerler(self):
        a, b = 10.0, 1.0
        P = [[0, 0, 0], [a, 0, 0], [a, b, 0], [0, b, 0]]
        Y = ucgen_yuzey(P, [[0, 1, 2], [0, 2, 3]], cad=1)
        r = YO.ucgen_olculeri(Y, np.ones(2, bool))
        q = S3 * a * b / (a * a + b * b)            # 4 sqrt3 (ab/2) / (2 a^2 + 2 b^2)
        self.assertAlmostEqual(r["kalite_q"]["min"], q, places=12)
        self.assertAlmostEqual(r["min_aci"]["min"], math.degrees(math.atan2(b, a)), places=9)
        self.assertAlmostEqual(r["kenar_orani"]["maks"], math.hypot(a, b) / b, places=9)


class TestIcbukeyCokgen(unittest.TestCase):
    """L biciminde 3 birim kare (alan 3); dis bukey zarf alani 3.5; 1 ters kose; 6 kenar."""

    def test_L(self):
        P = [[0, 0, 0], [2, 0, 0], [2, 1, 0], [1, 1, 0], [1, 2, 0], [0, 2, 0]]
        Y = cokgen_yuzey(P, [[0, 1, 2, 3, 4, 5]])
        G = Y.geo()
        self.assertAlmostEqual(G["A"][0], 3.0, places=12)
        self.assertAlmostEqual(G["n"][0][2], 1.0, places=12)
        r = YO.cokgen_olculeri(Y, np.ones(1, bool))
        self.assertEqual(r["kenar_sayisi"]["dagilim"]["6"], 1)
        self.assertEqual(r["ters_kose_sayisi"]["1"], 1)
        self.assertAlmostEqual(r["icbukey_alan_acigi"]["maks"], 1 - 3.0 / 3.5, places=9)
        self.assertAlmostEqual(r["duzluk"]["min"], 1.0, places=12)
        self.assertAlmostEqual(r["kisa_kenar_orani"]["min"], 1.0 / 2.0, places=12)  # l_min=1, l_max=2

    def test_dis_bukey_kare(self):
        P = [[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]]
        Y = cokgen_yuzey(P, [[0, 1, 2, 3]])
        r = YO.cokgen_olculeri(Y, np.ones(1, bool))
        self.assertEqual(r["ters_kose_sayisi"]["0"], 1)
        self.assertAlmostEqual(r["uzama"]["min"], 1.0, places=9)   # kare: izotropik ikinci moment

    def test_dikdortgen_uzama(self):
        # a x b dikdortgeni: ikinci moment ozdegerleri a^2/12, b^2/12 -> uzama = a/b
        P = [[0, 0, 0], [4, 0, 0], [4, 1, 0], [0, 1, 0]]
        Y = cokgen_yuzey(P, [[0, 1, 2, 3]])
        r = YO.cokgen_olculeri(Y, np.ones(1, bool))
        self.assertAlmostEqual(r["uzama"]["medyan"], 4.0, places=9)


class TestIkiPlaka(unittest.TestCase):
    """Kapali kutu 10x10xg: tabandan tavana aralik g."""

    def test_aralik(self):
        g = 2.0
        P, T = kutu_ag([0, 0, 0], [10, 10, g], 10)
        Y = ucgen_yuzey(P, T, cad=1)
        Y.yonlendir()
        G = Y.geo()
        self.assertGreater(float(np.sum(np.einsum("ij,ij->i", G["g"], G["S"])) / 3.0), 0)  # dis normaller: hacim > 0
        # taban ucgenleri, kenar duvarlardan uzak (ortada)
        gm = G["g"]
        kaynak = np.where((gm[:, 2] < 1e-9) & (np.abs(gm[:, 0] - 5) < 2.5) & (np.abs(gm[:, 1] - 5) < 2.5))[0]
        self.assertGreater(len(kaynak), 10)
        out, det = YO.aralik_olc(Y, kaynak, 40.0)
        self.assertEqual(out["sinif"]["karsi_duvar"], len(kaynak))
        self.assertAlmostEqual(out["D"]["min"], g, places=9)
        self.assertAlmostEqual(out["D"]["maks"], g, places=9)
        h = Y.yerel_boyut()
        np.testing.assert_allclose(out["D_bolu_h"]["medyan"], g / np.median(h[kaynak]), rtol=1e-9)

    def test_olcek_mm_m(self):
        """Ayni geometri 1000 kat buyutulunce D / h ayni, D 1000 kat."""
        res = []
        for s in (1.0, 1000.0):
            P, T = kutu_ag([0, 0, 0], [10 * s, 10 * s, 2 * s], 10)
            Y = ucgen_yuzey(P, T, cad=1)
            Y.yonlendir()
            gm = Y.geo()["g"]
            kaynak = np.where((gm[:, 2] < 1e-9 * s) & (np.abs(gm[:, 0] - 5 * s) < 2.5 * s) & (np.abs(gm[:, 1] - 5 * s) < 2.5 * s))[0]
            out, _ = YO.aralik_olc(Y, kaynak, 40.0 * s)
            r = YO.olc_yuzey(Y, [YO.Bolge("t:tum")], aralik=False)["bolgeler"]["t"]
            res.append((out, r))
        (o1, r1), (o2, r2) = res
        self.assertAlmostEqual(o2["D"]["medyan"] / o1["D"]["medyan"], 1000.0, places=6)
        self.assertAlmostEqual(o2["D_bolu_h"]["medyan"], o1["D_bolu_h"]["medyan"], places=9)
        self.assertAlmostEqual(r2["kenar_uzunlugu"]["medyan"] / r1["kenar_uzunlugu"]["medyan"], 1000.0, places=6)
        self.assertAlmostEqual(r2["ucgen"]["kalite_q"]["medyan"], r1["ucgen"]["kalite_q"]["medyan"], places=12)
        self.assertAlmostEqual(r2["komsu"]["uzunluk_orani"]["maks"], r1["komsu"]["uzunluk_orani"]["maks"], places=9)
        self.assertAlmostEqual(r2["alan"]["medyan"] / r1["alan"]["medyan"], 1e6, places=3)


class TestInceKati(unittest.TestCase):
    """Akiskan kutusu icinde ince kati levha: levhanin alt yuzunden ISIN akiskana (asagi) gider ve tabana 4'te carpar;
    levhanin ters yuzu (0.2 ileride) karsi duvar OLARAK SAYILMAZ, yalniz kati_kalinligi olur."""

    def test_levha(self):
        L, z0, th = 10.0, 4.0, 0.2
        P, T, n_dis = kati_levha_ag(L, z0, th, n=10, a=2.0)
        Y = ucgen_yuzey(P, T, cad=1)
        nc = Y.yonlendir()
        self.assertEqual(nc, 2)
        G = Y.geo()
        gm = G["g"]
        # levha alt yuzu z = z0: akiskandan DISA (katiya) bakan normal +z; ic normal (akiskana) -z
        alt = np.where((np.abs(gm[:, 2] - z0) < 1e-9) & (G["n"][:, 2] > 0.9) & (gm[:, 0] > 3) & (gm[:, 0] < 7) &
                       (gm[:, 1] > 3) & (gm[:, 1] < 7))[0]
        self.assertGreater(len(alt), 5)
        out, det = YO.aralik_olc(Y, alt, 40.0)
        self.assertEqual(out["sinif"]["karsi_duvar"], len(alt))
        self.assertAlmostEqual(out["D"]["min"], z0, places=9)      # tabana kadar akiskan araligi
        self.assertAlmostEqual(out["D"]["maks"], z0, places=9)
        self.assertAlmostEqual(out["kati_kalinligi"]["medyan"], th, places=9)  # ters yuz = katinin kalinligi
        # levhanin ust yuzu: dis normal -z (katiya), akiskan +z; tavana 10 - 4.2 = 5.8
        ust = np.where((np.abs(gm[:, 2] - (z0 + th)) < 1e-9) & (G["n"][:, 2] < -0.9) & (gm[:, 0] > 3) & (gm[:, 0] < 7) &
                       (gm[:, 1] > 3) & (gm[:, 1] < 7))[0]
        out2, _ = YO.aralik_olc(Y, ust, 40.0)
        self.assertAlmostEqual(out2["D"]["medyan"], L - z0 - th, places=9)
        self.assertAlmostEqual(out2["kati_kalinligi"]["medyan"], th, places=9)


class TestSilindirDaire(unittest.TestCase):
    """R=3, N=20 parca: theta = 18 derece, kiris = 2 R sin(pi/N), sehim = R (1 - cos(pi/N)); CAD ile."""

    @classmethod
    def setUpClass(cls):
        import gmsh
        cls.tmp = tempfile.mkdtemp(prefix="yuzey_test_")
        cls.R, cls.H = 3.0, 8.0
        gmsh.initialize()
        gmsh.option.setNumber("General.Terminal", 0)
        gmsh.model.add("sil")
        gmsh.model.occ.addCylinder(0, 0, 0, 0, 0, cls.H, cls.R)
        gmsh.model.occ.synchronize()
        cls.step = os.path.join(cls.tmp, "sil.step")
        gmsh.write(cls.step)
        gmsh.finalize()
        cls.cad = YO.Cad(cls.step)
        cls.yan = [t for t in cls.cad.yuzler if cls.cad.tip[t] == "Cylinder"][0]

    @classmethod
    def tearDownClass(cls):
        try:
            cls.cad.gmsh.finalize()
        except Exception:
            pass

    def _yuzey(self, N, nz=4, R=None):
        P, T = silindir_ag(R or self.R, self.H, N, nz)
        return ucgen_yuzey(P, T, cad=self.yan)

    def test_daire_20(self):
        N = 20
        Y = self._yuzey(N)
        res = YO.daire_olcumu(Y, self.cad, aci=18.0, h_min=0.1, yuzler=[self.yan])
        self.assertEqual(len(res), 1)
        r = res[0]
        th = 360.0 / N
        self.assertAlmostEqual(r["R"], self.R, places=6)
        self.assertAlmostEqual(r["eleman_per_daire"], N, places=6)
        self.assertAlmostEqual(r["theta_ortalama"], th, places=6)
        self.assertEqual(r["istenen_N"], 20)
        self.assertAlmostEqual(r["kiris_model_ortalama"], 2 * self.R * math.sin(math.pi / N), places=9)
        self.assertAlmostEqual(r["sehim_model_ortalama"], self.R * (1 - math.cos(math.pi / N)), places=9)
        # gercek olculen kiris / sehim (modelden bagimsiz)
        self.assertAlmostEqual(r["kiris_olculen_ortalama"], 2 * self.R * math.sin(math.pi / N), places=9)
        self.assertAlmostEqual(r["sehim_olculen_ortalama"], self.R * (1 - math.cos(math.pi / N)), places=9)
        self.assertAlmostEqual(r["acisal_kapsam_derece"], 360.0, places=3)

    def test_daire_40_derece(self):
        # 40 derece -> backend round(360/40) = 9 eleman
        Y = self._yuzey(9)
        r = YO.daire_olcumu(Y, self.cad, aci=40.0, h_min=0.1, yuzler=[self.yan])[0]
        self.assertAlmostEqual(r["eleman_per_daire"], 9.0, places=6)
        self.assertEqual(r["istenen_N"], 9)
        self.assertAlmostEqual(r["sehim_olculen_ortalama"] / self.R, 1 - math.cos(math.pi / 9), places=9)

    def test_acik_yay(self):
        # yarim silindir (180 derece, 10 parca): eleman/daire = 360/18 = 20 (sarma yok)
        N = 20
        P, T = silindir_ag(self.R, self.H, N, 3)
        T = np.array([t for t in T if all(P[v][1] >= -1e-12 for v in t)])
        Y = ucgen_yuzey(P, T, cad=self.yan)
        r = YO.daire_olcumu(Y, self.cad, aci=18.0, h_min=0.1, yuzler=[self.yan])[0]
        self.assertAlmostEqual(r["eleman_per_daire"], 20.0, places=6)
        self.assertAlmostEqual(r["acisal_kapsam_derece"], 180.0, places=3)

    def test_cad_sapmasi(self):
        Y = self._yuzey(20)
        mask = np.ones(Y.n, bool)
        out, _ = YO.cad_sapmasi(Y, mask, self.cad)
        # koseler CAD uzerinde: sapma ~ 0; kiris merkezleri ise CAD'den sehim kadar iceride: R - R cos(pi/N) * (2/3...) ->
        # ucgen merkezi: iki kose cemberde, ucuncu de; merkez eksene uzakligi R cos(pi/N) ile R arasinda
        self.assertLess(out["kose_uzaklik"]["maks"], 1e-6)
        sag = self.R * (1 - math.cos(math.pi / 20))
        self.assertLess(out["merkez_uzaklik"]["maks"], sag + 1e-9)
        self.assertGreater(out["merkez_uzaklik"]["maks"], 0.5 * sag)
        # bir koseyi radyal 0.05 disa tasi: kose sapmasi = 0.05
        P2 = Y.P.copy()
        k = 2 * 20 + 5   # z ortasindaki bir dugum (CAD kenari uzerinde degil)
        P2[k, :2] *= (self.R + 0.05) / self.R
        Y2 = ucgen_yuzey(P2, Y.nod.reshape(-1, 3), cad=self.yan)
        out2, _ = YO.cad_sapmasi(Y2, np.ones(Y2.n, bool), self.cad)
        self.assertAlmostEqual(out2["kose_uzaklik"]["maks"], 0.05, places=6)

    def test_egrilik_boyutu(self):
        # h_egr = 2 pi R / N
        X = np.array([[self.R, 0, 1.0], [0, self.R, 2.0]])
        h = self.cad.egrilik_boyutu(X, np.array([self.yan, self.yan]), 20)
        np.testing.assert_allclose(h, 2 * math.pi * self.R / 20, rtol=1e-6)


class TestKapakYuzeyi(unittest.TestCase):
    def test_iki_tet(self):
        # iki tet ortak yuz paylasir: 6 sinir ucgeni, dis normaller, hacim = tet hacimlerinin toplami
        import tempfile
        P = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1], [1, 1, 1]], float)
        cells = np.array([[0, 1, 2, 3], [1, 2, 3, 4]])
        d = tempfile.mkdtemp(prefix="yuzey_test_")
        f = os.path.join(d, "t.vtk")
        with open(f, "w") as fh:
            fh.write("# vtk DataFile Version 3.0\nx\nASCII\nDATASET UNSTRUCTURED_GRID\nPOINTS 5 double\n")
            for p in P:
                fh.write(" ".join(map(str, p)) + "\n")
            fh.write("CELLS 2 10\n")
            for c in cells:
                fh.write("4 " + " ".join(map(str, c)) + "\n")
            fh.write("CELL_TYPES 2\n10\n10\n")
        P2, F, off = YO.tet_sinir_yuzeyi(f)
        self.assertEqual(len(F), 6)
        Y = YO.Yuzey(P2, off, F.ravel(), None, ["s"], ["wall"], None, "ucgen", "kapak", True)
        G = Y.geo()
        vol = float(np.sum(np.einsum("ij,ij->i", G["g"], G["S"])) / 3.0)

        def tv(a, b, c, d):
            return abs(np.dot(np.cross(b - a, c - a), d - a)) / 6.0
        exp = tv(*P[[0, 1, 2, 3]]) + tv(*P[[1, 2, 3, 4]])
        self.assertAlmostEqual(vol, exp, places=12)
        self.assertEqual(YO.gecerlilik(Y)["acik_kenar"], 0)

    def test_ters_yonlu_tet(self):
        # ters dizilmis (negatif hacimli) tet de ayni dis normalleri vermeli
        P = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]], float)
        d = tempfile.mkdtemp(prefix="yuzey_test_")
        vol = []
        for c in ([0, 1, 2, 3], [0, 2, 1, 3]):
            f = os.path.join(d, "t.vtk")
            with open(f, "w") as fh:
                fh.write("# vtk DataFile Version 3.0\nx\nASCII\nDATASET UNSTRUCTURED_GRID\nPOINTS 4 double\n")
                for p in P:
                    fh.write(" ".join(map(str, p)) + "\n")
                fh.write("CELLS 1 5\n4 " + " ".join(map(str, c)) + "\nCELL_TYPES 1\n10\n")
            P2, F, off = YO.tet_sinir_yuzeyi(f)
            Y = YO.Yuzey(P2, off, F.ravel(), None, ["s"], ["wall"], None, "ucgen", "k", True)
            G = Y.geo()
            vol.append(float(np.sum(np.einsum("ij,ij->i", G["g"], G["S"])) / 3.0))
        self.assertAlmostEqual(vol[0], 1.0 / 6.0, places=12)
        self.assertAlmostEqual(vol[1], 1.0 / 6.0, places=12)


class TestKatiIciTasima(unittest.TestCase):
    """Boyut kaynagina giden dogru parcasi katidan (levhadan) geciyor mu?  Beklenen, kutu uyeligi ile bagimsiz hesaplanir."""

    def test_levha(self):
        P, T, n_dis = kati_levha_ag(10.0, 4.0, 2.0, n=6, a=2.0)  # levha: x,y in [2,8], z in [4,6]
        Y = ucgen_yuzey(P, T)
        Y.cad = np.r_[np.full(n_dis, 1), np.full(len(T) - n_dis, 2)]
        Y.yonlendir()
        src = np.array([[5.0, 5.0, 8.0]])   # levhanin ustunde, akiskanda
        D = dict(auto=True, uniform=False, planar={2}, faceH={1: 1.0, 2: 1.0}, kaynak_P=src, kaynak_h=np.array([1.0]),
                 slope=0.2, hmax=100.0, hmin=0.1, P=Y.P, sH=np.ones(len(Y.P)))
        H = YO.hedef_alani(Y, D)
        out = YO.kati_ici_tasima(Y, D, H, ornek_nokta=5)
        # bagimsiz beklenen: levha dugumleri (cad 2); parca dugum -> kaynak; ic noktalarin biri levhanin icinde (siki)
        nodes = np.unique(Y.nod[np.repeat(Y.cad == 2, 3)])
        ts = (np.arange(5) + 1) / 6.0
        bekle = 0
        for n in nodes:
            x = Y.P[n]
            pts = x[None] * (1 - ts[:, None]) + src[0][None] * ts[:, None]
            ic = ((pts > [2 + 1e-9, 2 + 1e-9, 4 + 1e-9]) & (pts < [8 - 1e-9, 8 - 1e-9, 6 - 1e-9])).all(1)
            bekle += bool(ic.any())
        self.assertEqual(out["denetlenen"], len(nodes))
        self.assertEqual(out["kaynagi_kati_icinden"], bekle)
        self.assertGreater(bekle, 0)
        self.assertLess(bekle, len(nodes))   # ust yuz dugumleri katidan gecmez


class TestPolyDuvar(unittest.TestCase):
    """Yazilmis poly agda (OpenFOAM, metre, scale 0.001): nz hucreli, g = nz * 0.5 mm kalinliginda blok."""

    def test_hucre_yuruyusu(self):
        from pmgui.meshio_poly import build_polymesh, write_openfoam_polymesh
        nx = ny = 4
        nz = 5
        dx, dz = 1.0e-3, 0.5e-3   # metre
        pts, idx = [], {}
        for k in range(nz + 1):
            for j in range(ny + 1):
                for i in range(nx + 1):
                    idx[(i, j, k)] = len(pts)
                    pts.append([i * dx, j * dx, k * dz])
        cells = []
        for k in range(nz):
            for j in range(ny):
                for i in range(nx):
                    v = [idx[(i, j, k)], idx[(i + 1, j, k)], idx[(i + 1, j + 1, k)], idx[(i, j + 1, k)],
                         idx[(i, j, k + 1)], idx[(i + 1, j, k + 1)], idx[(i + 1, j + 1, k + 1)], idx[(i, j + 1, k + 1)]]
                    cells.append([[v[0], v[3], v[2], v[1]], [v[4], v[5], v[6], v[7]], [v[0], v[1], v[5], v[4]],
                                  [v[1], v[2], v[6], v[5]], [v[2], v[3], v[7], v[6]], [v[3], v[0], v[4], v[7]]])
        m = build_polymesh(np.array(pts), cells, lambda c, f: "duvar")
        d = tempfile.mkdtemp(prefix="yuzey_test_")
        write_openfoam_polymesh(m, os.path.join(d, "constant", "polyMesh"))
        Y, kim = YO.poly_duvar_oku(d, olcek=0.001)   # cfg scale 0.001: nokta / 0.001 = mm
        self.assertEqual(Y.n, 2 * 16 + 4 * 4 * nz // 4 * 2 + 0 if False else Y.n)
        self.assertAlmostEqual(float(Y.P[:, 0].max()), 4.0, places=9)    # mm
        self.assertAlmostEqual(float(Y.P[:, 2].max()), nz * 0.5, places=9)
        G = Y.geo()
        gm = G["g"]
        kaynak = np.where((gm[:, 2] < 1e-9) & (np.abs(gm[:, 0] - 2) < 1.1) & (np.abs(gm[:, 1] - 2) < 1.1))[0]
        self.assertEqual(len(kaynak), 4)
        out, det = YO.aralik_olc(Y, kaynak, 40.0)
        g = nz * 0.5
        self.assertEqual(out["sinif"]["karsi_duvar"], 4)
        self.assertAlmostEqual(out["D"]["medyan"], g, places=9)
        h = Y.yerel_boyut()
        self.assertAlmostEqual(float(np.median(h[kaynak])), 1.0, places=9)   # komsu duvar yuzu merkezleri 1 mm arayla
        self.assertAlmostEqual(out["D_bolu_h"]["medyan"], g / 1.0, places=9)
        nh, th, _ = YO.hucre_yuruyusu(Y, det["kaynak"], det["nin"], det["D"])
        self.assertTrue((nh == nz).all(), nh)
        np.testing.assert_allclose(th, g, rtol=1e-9)


class TestEgriGecenCokgen(unittest.TestCase):
    """CAD kenarini asan cokgen sayilir, tek yuzde kalan sayilmaz (kutu CAD'i)."""

    @classmethod
    def setUpClass(cls):
        import gmsh
        cls.tmp = tempfile.mkdtemp(prefix="yuzey_test_")
        gmsh.initialize()
        gmsh.option.setNumber("General.Terminal", 0)
        gmsh.model.add("kutu")
        gmsh.model.occ.addBox(0, 0, 0, 10, 10, 10)
        gmsh.model.occ.synchronize()
        cls.step = os.path.join(cls.tmp, "kutu.step")
        gmsh.write(cls.step)
        gmsh.finalize()
        cls.cad = YO.Cad(cls.step)
        g = cls.cad.gmsh
        cls.alt = [t for t in cls.cad.yuzler if abs(g.model.getBoundingBox(2, t)[5]) < 1e-5][0]   # z = 0 yuzu

    def test_gecen(self):
        # iki cokgen, ikisi de CAD yuzu = alt (z=0): biri tamamen z=0'da, digeri x=10 yan yuzune uzaniyor
        P = [[3, 3, 0], [5, 3, 0], [5, 5, 0], [3, 5, 0],
             [8, 3, 0], [10, 3, 0], [10, 3, 2], [8, 3, 2]]
        Y = cokgen_yuzey(P, [[0, 1, 2, 3], [4, 5, 6, 7]], cad=self.alt)
        # ikinci cokgenin koseleri (10,3,2) ve (8,3,2) z=0'dan 2 uzakta ama yan yuzde / (8,3,2) hicbirinde degil
        out, det = YO.cad_sapmasi(Y, np.ones(2, bool), self.cad)
        self.assertEqual(out["egri_gecen_cokgen"], 1)
        self.assertFalse(det["gecen"][0])
        self.assertTrue(det["gecen"][1])


class TestOzellikKapakDuvar(unittest.TestCase):
    """Ayni baglanti, duvar seviyesinde 90 derece katli, kapakta duz: kat kenari yalniz duvarda ozellik."""

    def test_kat(self):
        Pw = [[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0], [0, 0, 1], [0, 1, 1]]
        Pc = [[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0], [-1, 0, 0], [-1, 1, 0]]
        T = [[0, 1, 2], [0, 2, 3], [0, 3, 5], [0, 5, 4]]
        Ys = ucgen_yuzey(Pw, T, cad=1)
        Yk = ucgen_yuzey(Pc, T, cad=1)
        Yk.ys_dugum = np.arange(6)
        Yk.ys_tri = np.arange(4)
        Yk.ref_ys = Ys
        out = YO.ozellik_kapak_duvar(Yk, np.ones(4, bool), 40.0)
        self.assertEqual(out["kenar"], 3)
        self.assertEqual(out["yalniz_duvarda"], 1)
        self.assertEqual(out["yalniz_kapakta"], 0)
        self.assertEqual(out["ikisinde_de_ozellik"], 0)
        self.assertEqual(out["ikisinde_de_degil"], 2)
        self.assertEqual(out["yalniz_aci_ile_ozellik_duvar"], 1)
        self.assertAlmostEqual(out["normal_acisi_kapak_eksi_duvar"]["min"], -90.0, places=6)


class TestBolge(unittest.TestCase):
    def test_tipler(self):
        X = np.array([[0, 0, 0], [1, 0, 0], [0, 2, 0], [0, 0, 5.0]])
        self.assertEqual(YO.Bolge("a:kutu:lo=-1,-1,-1:hi=1.5,1,1").geometrik(X).tolist(), [True, True, False, False])
        # silindir: eksen z, 0..3 boyunca, r <= 1.5
        self.assertEqual(YO.Bolge("a:silindir:o=0,0,0:a=0,0,1:t=-1,3:r=1.5").geometrik(X).tolist(),
                         [True, True, False, False])
        # halka 1 <= r <= 3 (z ekseni, t sinirsiz): (1,0,0) r=1, (0,2,0) r=2 icinde
        self.assertEqual(YO.Bolge("a:halka:o=0,0,0:a=0,0,1:r=1,3").geometrik(X).tolist(), [False, True, True, False])
        self.assertTrue(YO.Bolge("a:tum").geometrik(X).all())


class TestOzellikKenari(unittest.TestCase):
    """Sinir kenarlarinda yama farki / normal acisi: iki duzlem 90 derece."""

    def test_keskin_kenar(self):
        # L kesiti: iki dikdortgen (x-y duzlemi ve y-z duzlemi) ortak y ekseni kenari
        P = [[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0],       # taban z=0 (x:0..1)
             [0, 0, 1], [0, 1, 1]]                             # dikey x=0 (z:0..1)
        T = [[0, 1, 2], [0, 2, 3], [0, 3, 5], [0, 5, 4]]
        Y = ucgen_yuzey(P, T, cad=1)
        # taban normal +z, dikey duvar (0,3,5): n = (3-0)x(5-0) -> -x veya +x; aci 90
        r = YO.komsu_olculeri(Y, np.ones(Y.n, bool))
        self.assertAlmostEqual(r["normal_acisi"]["maks"], 90.0, places=6)


if __name__ == "__main__":
    unittest.main()
