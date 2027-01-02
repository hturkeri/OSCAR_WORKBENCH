"""cad_dikis acceptance case (F3): CAD face boundary below featureAngle (soft kinks, tangent seams, narrow / needle strips, full
cylinder seam), layered and layerless cfg variants.

Static checks need only the repository (manifest, cfg files, STEP face list).  The generator check needs python gmsh and
rebuilds the STEP into a temp dir: the face numbering must equal the committed one (cfg files are never edited by hand).
The run check needs ./polyMesher (or PM_BACKEND): nt 1 = nt 2 byte equal, mesh valid, a few seconds.  With the measurement tool
(tools/feat_ihlal.py, $PM_FEAT_IHLAL or the temporary /home/claude/feat/arac/feat_ihlal.py) the violation count of a v33.1
binary is > 0 only with PM_FEAT_EXPECT=v331; by default (v33.2 binary) the v33.2 bound is asserted.  Skipped parts are listed by unittest."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
ACC = os.path.join(REPO, "run", "accept")
BACKEND = os.environ.get("PM_BACKEND", os.path.join(REPO, "polyMesher"))


def env():
    """Environment without PM_MESHER: GUI tests of the same run leave the GUI's mesher there; a build without OCCT stops on it."""
    return {k: v for k, v in os.environ.items() if k != "PM_MESHER"}

CASES = ("cad_dikis", "cad_dikis_bl_yok", "cad_dikis_dar")
CFGS = ["cad_dikis.cfg", "cad_dikis_first.cfg", "cad_dikis_ar.cfg", "cad_dikis_bl_yok.cfg", "cad_dikis_bl_yok_first.cfg",
        "cad_dikis_dar.cfg", "cad_dikis_dar_first.cfg", "cad_dikis_dar_ar.cfg"]


def manifest():
    return {t["ad"]: t for t in json.load(open(os.path.join(ACC, "kabul_listesi.json"), encoding="utf-8"))["testler"]}


def feat_tool():
    for c in (os.path.join(REPO, "tools", "feat_ihlal.py"), os.environ.get("PM_FEAT_IHLAL"), "/home/claude/feat/arac/feat_ihlal.py"):
        if c and os.path.isfile(c):
            return c
    return None


def cfg_faces(path):
    out = {}
    for ln in open(path, encoding="utf-8"):
        m = re.match(r"patch (\w+) type \w+ faces ([\d ]+)", ln)
        if m:
            out[m.group(1)] = sorted(map(int, m.group(2).split()))
    return out


class Statik(unittest.TestCase):
    def test_manifest_ve_cfg(self):
        M = manifest()
        for ad in CASES:
            self.assertIn(ad, M)
            t = M[ad]
            self.assertTrue(t.get("v332"), ad)
            self.assertEqual(t["tur"], "cad_dikis")
            self.assertIn("ozellik", t)
            for fn in t["cfg"].values():
                self.assertTrue(os.path.isfile(os.path.join(ACC, fn)), fn)
                self.assertEqual(cfg_faces(os.path.join(ACC, fn)), t["yuz_kimlikleri"], fn)
            self.assertTrue(os.path.isfile(os.path.join(ACC, t["geometri"])))
        got = sorted(fn for ad in CASES for fn in M[ad]["cfg"].values())
        self.assertEqual(got, sorted(CFGS))

    def test_cfg_icerik(self):
        for fn in CFGS:
            txt = open(os.path.join(ACC, fn), encoding="utf-8").read()
            self.assertIn("faceSize walls 0.8", txt)
            self.assertIn("narrowFaceCells 1", txt)
            self.assertIn("featureAngle 40", txt)
            self.assertEqual("bl_yok" in fn, "layers n" not in txt, fn)   # katmansiz cfg'de layers satiri yok
            self.assertEqual(txt.count("patch inlet") + txt.count("patch outlet"), 2)
            self.assertEqual(len(cfg_faces(os.path.join(ACC, fn))["walls"]), 16)


def step_yuzleri(path):
    import gmsh
    gmsh.clear()
    gmsh.model.add("t")
    gmsh.model.occ.importShapes(path)
    gmsh.model.occ.synchronize()
    out = []
    for _, tag in gmsh.model.getEntities(2):
        c = gmsh.model.occ.getCenterOfMass(2, tag)
        out.append((tag, round(gmsh.model.occ.getMass(2, tag), 4), tuple(round(x, 4) for x in c)))
    return out


@unittest.skipUnless(shutil.which("python3") and __import__("importlib").util.find_spec("gmsh"), "python gmsh gerekli")
class Uretec(unittest.TestCase):
    def test_yuz_numaralari_ayni(self):
        import gmsh
        sys.path.insert(0, os.path.join(REPO, "tools"))
        import kabul_geometrileri as G
        gmsh.initialize(["-noenv"])
        gmsh.option.setNumber("General.Terminal", 0)
        try:
            with tempfile.TemporaryDirectory() as d:
                for ad, serit in (("cad_dikis", 0.5), ("cad_dikis_dar", 0.3)):
                    gmsh.clear()
                    gmsh.model.add(ad)
                    G.g_cad_dikis(serit)
                    gmsh.model.occ.synchronize()
                    p = os.path.join(d, ad + ".step")
                    gmsh.write(p)
                    self.assertEqual(step_yuzleri(p), step_yuzleri(os.path.join(ACC, ad + ".step")), ad)
        finally:
            gmsh.finalize()


def kos(cfg, nt):
    d = tempfile.mkdtemp(prefix="pm_cad_dikis_")
    step = [ln.split()[1] for ln in open(os.path.join(ACC, cfg)) if ln.startswith("geometry ")][0]
    out = [ln.split()[2] for ln in open(os.path.join(ACC, cfg)) if ln.startswith("output ")][0]
    shutil.copy(os.path.join(ACC, step), d)
    with open(os.path.join(d, "c.cfg"), "w") as f:
        f.write("".join(l for l in open(os.path.join(ACC, cfg)) if not l.startswith("threads")) + f"threads {nt}\n")
    p = subprocess.run([BACKEND, "c.cfg"], cwd=d, env=env(), capture_output=True, text=True, timeout=300)
    files = {}
    pdir = os.path.join(d, out, "constant", "polyMesh")
    if os.path.isdir(pdir):
        for fn in sorted(os.listdir(pdir)):
            files[fn] = open(os.path.join(pdir, fn), "rb").read()
    return d, out, p.stdout, files


@unittest.skipUnless(os.path.isfile(BACKEND), "needs ./polyMesher (or PM_BACKEND)")
class Kosu(unittest.TestCase):
    def _ihlal(self, d, out, step):
        tool = feat_tool()
        if not tool:
            self.skipTest("feat_ihlal.py yok")
        vtk = os.path.join(d, "cad.vtk")
        subprocess.run([BACKEND, "--tessellate", os.path.join(ACC, step), vtk], env=env(), capture_output=True, timeout=120)
        r = subprocess.run([sys.executable, tool, "--mesh", os.path.join(d, out), "--cad", vtk], capture_output=True, text=True,
                           timeout=300)
        m = re.search(r"IHLAL toplam=(\d+) keskin=(\d+) yumusak=(\d+) teget=(\d+)", r.stdout)
        self.assertTrue(m, r.stdout + r.stderr)
        return tuple(map(int, m.groups()))

    def _vaka(self, cfg, ad):
        oz = manifest()[ad]["ozellik"]["beklenen"]
        d1, out, log1, f1 = kos(cfg, 1)
        d2, _, _, f2 = kos(cfg, 2)
        try:
            self.assertIn("RESULT: mesh valid", log1)
            self.assertTrue(f1)
            self.assertEqual(f1, f2, "nt 1 != nt 2")
            _, kes, yum, teg = self._ihlal(d1, out, manifest()[ad]["geometri"])
            if os.environ.get("PM_FEAT_EXPECT", "v332") == "v332":
                self.assertLessEqual(yum + teg, oz["v332"]["yumusak_teget_en_cok"])
                self.assertLessEqual(kes, oz["v332"]["keskin_taban_en_cok"])
            else:
                self.assertGreaterEqual(yum + teg, oz["v331"]["yumusak_teget_en_az"])
        finally:
            shutil.rmtree(d1, ignore_errors=True)
            shutil.rmtree(d2, ignore_errors=True)

    def test_katmanli(self):
        self._vaka("cad_dikis_first.cfg", "cad_dikis")

    def test_katmansiz(self):
        self._vaka("cad_dikis_bl_yok.cfg", "cad_dikis_bl_yok")


if __name__ == "__main__":
    unittest.main()
