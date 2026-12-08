"""tools/yuzey_kapak_tara.py icin testler: yapay ucgen aglar (elle turetilmis beklenenler), dosya okuyucular
(VTK, PMYUZEY/MSH 4.1 ikili), gen5 yuzeyi (varsa) ve mikro_kose kabul vakasi (gmsh / polyMesher varsa).

Calistirma: python3 -m pytest -q tests/test_yuzey_kapak_tara.py
"""
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import yuzey_kapak_tara as YK  # noqa: E402

GEN5_PMSURF = "/home/claude/gen5/girdi/surface.pmsurf"
MIKRO_KOSE = os.path.join(ROOT, "run", "accept", "mikro_kose.step")


def _polymesher():
    for p in (os.environ.get("PM_BINARY"), os.path.join(ROOT, "polyMesher"), "/home/claude/pm_v33"):
        if p and os.path.isfile(p) and os.access(p, os.X_OK):
            return p
    return None


# ------------------------------------------------------------------------------------------ yapay aglar
def _ag(P, T, F=None):
    return YK.Ag(np.array(P, float), np.array(T, np.int64), None if F is None else np.array(F, np.int64), "test")


def kapakli_ag(h=0.02, L=3.0):
    """Yassi kapak ucgeni: a=(0,0,0), b=(L,0,0), tepe c=(L/2,h,0); komsu ucgen d=(L/2,-2,0) alti.  Yuz 1 ve 2."""
    P = [(0, 0, 0), (L, 0, 0), (L / 2, h, 0), (L / 2, -2, 0), (L / 2, 2.5, 0), (-1, 1, 0)]
    # t0 = (a,b,c) kapak (yuz 1); t1 = (b,a,d) alttaki komsu (yuz 2); t2 = (a,c,f) ve t3 = (c,b,e) ust komsular (yuz 1)
    T = [(0, 1, 2), (1, 0, 3), (0, 2, 5), (2, 1, 4)]
    F = [1, 2, 1, 1]
    return _ag(P, T, F)


class SentetikAgTest(unittest.TestCase):
    def test_kapak_bulunur(self):
        r = YK.tara(kapakli_ag())
        self.assertEqual(r["kapak"], 1)
        k = r["kapaklar"][0]
        self.assertEqual(k["ucgen"], 0)
        # elle: tepe aci = 180 - 2 atan(h / (L/2)) = 180 - 2 atan(0.02/1.5)
        self.assertAlmostEqual(k["max_aci"], 180 - 2 * np.degrees(np.arctan(0.02 / 1.5)), places=6)
        self.assertAlmostEqual(k["h_oran"], 0.02 / 3.0, places=9)
        self.assertAlmostEqual(k["u"], 0.5, places=9)
        self.assertTrue(k["egri_kenari"])           # uzun kenarin karsisi baska yuz
        self.assertEqual(k["tepe_yuz_sayisi"], 1)   # tepe dugumu (c) yalniz yuz 1'e degiyor? c t0,t2,t3: hepsi yuz 1

    def test_kapak_degil_ise_bulunmaz(self):
        # aci 170 altinda: h/L = 0.1 -> aci ~ 180 - 2 atan(0.1/1.5)... = 172.4 > 170; h = 0.3 -> 168.6 < 170
        self.assertEqual(YK.tara(kapakli_ag(h=0.3))["kapak"], 0)
        self.assertEqual(YK.tara(kapakli_ag(h=0.02), aci=179.5)["kapak"], 0)

    def test_igne_ve_mikro_kenar(self):
        # mikro kenar (a,m) uzunluk 1e-3 < 1e-2 x minSize: ucgen igne sayilir, kapak sayilmaz
        P = [(0, 0, 0), (1e-3, 0, 0), (0.0005, 2, 0), (0.0005, -2, 0)]
        r = YK.tara(_ag(P, [(0, 1, 2), (1, 0, 3)]))
        self.assertEqual(r["mikro_kenar"], 1)
        self.assertEqual(r["igne"], 2)
        self.assertEqual(r["kapak"], 0)
        # minSize 0.05 -> esik 5e-4: 1e-3 kenar artik mikro degil
        self.assertEqual(YK.tara(_ag(P, [(0, 1, 2), (1, 0, 3)]), min_size=0.05)["mikro_kenar"], 0)

    def test_duvara_dik_ucgen(self):
        # taban (a,b,c) +z normalli; uc kenarina 90 derece menteseli duvar ucgenleri -> dihedral 90 > 60: dik
        a, b, c = (0, 0, 0), (1, 0, 0), (0, 1, 0)
        pa, pb, pc = (0, 0, 1), (1, 0, 1), (0, 1, 1)
        P = [a, b, c, pa, pb, pc]
        T = [(0, 1, 2), (1, 0, 3), (2, 1, 4), (0, 2, 5)]
        r = YK.tara(_ag(P, T))
        self.assertEqual(r["duvara_dik"], 1)
        self.assertEqual(r["duvara_dik_ucgenler"][0]["ucgen"], 0)
        self.assertAlmostEqual(r["duvara_dik_ucgenler"][0]["min_dihedral"], 90.0, places=6)

    def test_duz_ag_temiz(self):
        # 5x5 duzlemsel dogru ag: kapak, igne, dik yok
        n = 5
        P = [(i, j, 0) for j in range(n + 1) for i in range(n + 1)]
        T = []
        for j in range(n):
            for i in range(n):
                v = j * (n + 1) + i
                T += [(v, v + 1, v + n + 2), (v, v + n + 2, v + n + 1)]
        r = YK.tara(_ag(P, T))
        self.assertEqual((r["kapak"], r["igne"], r["mikro_kenar"], r["duvara_dik"]), (0, 0, 0, 0))

    def test_komsular(self):
        nb = YK.komsular(np.array([(0, 1, 2), (1, 0, 3)]))
        self.assertEqual(nb[0].tolist(), [1, -1, -1])
        self.assertEqual(nb[1].tolist(), [0, -1, -1])


# ------------------------------------------------------------------------------------------ dosya okuyucular
def vtk_yaz(path, ag):
    with open(path, "w") as f:
        f.write("# vtk DataFile Version 3.0\npolyMesher surface\nASCII\nDATASET POLYDATA\n")
        f.write(f"POINTS {len(ag.P)} double\n")
        for p in ag.P:
            f.write("%.12g %.12g %.12g\n" % tuple(p))
        f.write(f"POLYGONS {len(ag.T)} {4 * len(ag.T)}\n")
        for t in ag.T:
            f.write("3 %d %d %d\n" % tuple(t))
        f.write(f"CELL_DATA {len(ag.T)}\nSCALARS face int 1\nLOOKUP_TABLE default\n")
        for q in ag.F:
            f.write(f"{q}\n")
        f.write("SCALARS patch int 1\nLOOKUP_TABLE default\n")
        for _ in ag.T:
            f.write("0\n")


class OkuyucuTest(unittest.TestCase):
    def test_vtk_gidis_donus(self):
        ag = kapakli_ag()
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "surface.vtk")
            vtk_yaz(p, ag)
            b = YK.oku(p)
            np.testing.assert_allclose(b.P, ag.P)
            np.testing.assert_array_equal(b.T, ag.T)
            np.testing.assert_array_equal(b.F, ag.F)
            self.assertEqual(YK.oku(d).T.shape, ag.T.shape)           # klasor: surface.vtk aranir
            r = YK.tara(b)
            self.assertEqual(r["kapak"], 1)

    def test_cli_cikis_kodlari(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "surface.vtk")
            vtk_yaz(p, kapakli_ag())
            js = os.path.join(d, "o.json")
            cmd = [sys.executable, os.path.join(ROOT, "tools", "yuzey_kapak_tara.py")]
            r = subprocess.run(cmd + [p, "--json", js], capture_output=True, text=True)
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)    # kapak var
            self.assertIn("KAPAK", r.stdout)
            self.assertEqual(json.load(open(js))["kapak"], 1)
            self.assertEqual(subprocess.run(cmd + [p, "--beklenen-kapak", "1"], capture_output=True).returncode, 0)
            self.assertEqual(subprocess.run(cmd + [p, "--beklenen-kapak", "0"], capture_output=True).returncode, 1)
            self.assertEqual(subprocess.run(cmd + [os.path.join(d, "yok.vtk")], capture_output=True).returncode, 2)

    def test_pmsurf_msh41_ikili(self):
        gmsh = _gmsh_or_skip(self)
        with tempfile.TemporaryDirectory() as d:
            gmsh.initialize(["-noenv"])
            try:
                gmsh.option.setNumber("General.Terminal", 0)
                gmsh.model.add("t")
                gmsh.model.occ.addBox(0, 0, 0, 3, 2, 1)
                gmsh.model.occ.synchronize()
                gmsh.option.setNumber("Mesh.MeshSizeMax", 1.0)
                gmsh.option.setNumber("Mesh.Binary", 1)
                gmsh.option.setNumber("Mesh.MshFileVersion", 4.1)
                gmsh.model.mesh.generate(2)
                msh = os.path.join(d, "k.msh")
                gmsh.write(msh)
                tags, xyz, _ = gmsh.model.mesh.getNodes()
                idx = {int(t): i for i, t in enumerate(tags)}
                nT = 0
                for _, f in gmsh.model.getEntities(2):
                    nT += len(gmsh.model.mesh.getElements(2, f)[2][0]) // 3
                P = np.array(xyz).reshape(-1, 3)
            finally:
                gmsh.finalize()
            veri = open(msh, "rb").read()
            # PMYUZEY sarmali: baslik + 'son' + msh baytlari
            baslik = (f"PMYUZEY 1\nmsh_bayt {len(veri)}\ntablo_bayt 0\nson\n").encode()
            pm = os.path.join(d, "s.pmsurf")
            open(pm, "wb").write(baslik + veri)
            for yol in (pm, msh):
                ag = YK.oku(yol)
                self.assertEqual(len(ag.T), nT)
                self.assertEqual(len(ag.P), len(P))
                self.assertEqual(sorted(set(ag.F.tolist())), list(range(1, 7)))   # 6 kutu yuzu
                # tum ucgenler kutu yuzeyinde: en az bir koordinat 0 / L
                X = ag.P[ag.T].mean(1)
                on = (np.isclose(X[:, 0], 0) | np.isclose(X[:, 0], 3) | np.isclose(X[:, 1], 0) | np.isclose(X[:, 1], 2)
                      | np.isclose(X[:, 2], 0) | np.isclose(X[:, 2], 1))
                self.assertTrue(on.all())
                self.assertEqual(YK.tara(ag)["kapak"], 0)

    def test_gen5_pmsurf_dort_kapak(self):
        if not os.path.isfile(GEN5_PMSURF):
            self.skipTest("gen5 surface.pmsurf yok")
        r = YK.tara(YK.oku(GEN5_PMSURF), min_size=1.0)
        self.assertEqual(sorted(k["ucgen"] for k in r["kapaklar"]), [89196, 106865, 187016, 204636])
        self.assertEqual(r["ucgen"], 224908)
        self.assertEqual(r["mikro_kenar"], 24)
        self.assertEqual(r["igne"], 40)
        # kapaklarin hepsi duvara dik (komsu dihedral 88-92 derece) ve eğri kenarında
        self.assertEqual(r["duvara_dik_kapak"], 4)
        for k in r["kapaklar"]:
            self.assertTrue(k["egri_kenari"])
            self.assertGreater(k["max_aci"], 178)
            self.assertAlmostEqual(k["u"], 0.5, delta=0.01)


def _gmsh_or_skip(tc):
    try:
        import gmsh
    except Exception:  # noqa: BLE001
        tc.skipTest("gmsh python modulu yok")
    return gmsh


# ------------------------------------------------------------------------------------------ mikro_kose vakasi
class MikroKoseTest(unittest.TestCase):
    def test_saf_gmsh_kapak(self):
        """STEP'i sabit boyut 5 ile (polyMesher'siz) ag: yuzey agi bir kapak + 8 igne + 4 mikro kenar icerir."""
        gmsh = _gmsh_or_skip(self)
        if not os.path.isfile(MIKRO_KOSE):
            self.skipTest("run/accept/mikro_kose.step yok")
        gmsh.initialize(["-noenv"])
        try:
            gmsh.option.setNumber("General.Terminal", 0)
            gmsh.model.occ.importShapes(MIKRO_KOSE)
            gmsh.model.occ.synchronize()
            for k, v in (("Mesh.MeshSizeMin", 5.0), ("Mesh.MeshSizeMax", 5.0), ("Mesh.MeshSizeFromCurvature", 0),
                         ("Mesh.MeshSizeFromPoints", 0), ("Mesh.MeshSizeExtendFromBoundary", 0)):
                gmsh.option.setNumber(k, v)
            gmsh.model.mesh.generate(2)
            tags, xyz, _ = gmsh.model.mesh.getNodes()
            idx = {int(t): i for i, t in enumerate(tags)}
            P = np.array(xyz).reshape(-1, 3)
            T, F = [], []
            for _, f in gmsh.model.getEntities(2):
                en = gmsh.model.mesh.getElements(2, f)[2][0]
                for t in np.array(en).reshape(-1, 3):
                    T.append([idx[int(v)] for v in t])
                    F.append(f)
        finally:
            gmsh.finalize()
        r = YK.tara(_ag(P, T, F))
        self.assertEqual((r["kapak"], r["igne"], r["mikro_kenar"]), (1, 8, 4))
        k = r["kapaklar"][0]
        self.assertAlmostEqual(k["nokta"][0], 745.0774, delta=0.01)   # gen5 kapak yeri (745.08, ., .)
        self.assertGreater(k["max_aci"], 175)
        self.assertTrue(k["egri_kenari"])

    def test_polymesher_yuzey_ve_katmansiz(self):
        """polyMesher ikilisi varsa: surfaceOnly yuzeyinde 1 kapak; v33'te katmansiz tam kosu MESH INVALID."""
        pm = _polymesher()
        if pm is None:
            self.skipTest("polyMesher ikilisi yok (PM_BINARY)")
        if not os.path.isfile(MIKRO_KOSE):
            self.skipTest("run/accept/mikro_kose.step yok (tools/mikro_kose_kes.py ile gen5_full'dan üretilir)")
        with tempfile.TemporaryDirectory() as d:
            r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "kabul_kapak_vaka.py"), "--backend", pm,
                                "--is-dizini", d, "--bekle", "v33"], capture_output=True, text=True, timeout=300)
            # surfaceOnly cikisi surume gore degisebilir (v33.1'de ilk-gecis temizligi sonrasi 0 kapak olabilir);
            # v33 referans ikilisinde ham yuzeyde tam olarak 1 kapak + 4 mikro kenar + 8 igne beklenir
            self.assertIn("yüzey", r.stdout, r.stdout + r.stderr)
            self.assertIn(r.returncode, (0, 1), r.stdout + r.stderr)
            if os.path.basename(pm) == "pm_v33":
                self.assertIn("kapak 1 (beklenen 1)", r.stdout)
                self.assertIn("mikro kenar 4 (4)", r.stdout)
                self.assertIn("bl_yok", r.stdout)
                self.assertIn("MESH INVALID", r.stdout)


if __name__ == "__main__":
    unittest.main()
