"""Saved surface mesh (backend surfaceSave / surfaceLoad, docs/yuzey_yeniden_kullanim.md):

* the GUI's surface keys (pmgui/rev_deps.py: every cfg keyword whose change makes the surface stale) are all in the
  backend fingerprint (pm_surfreuse.hpp, surfaceFingerprint) - a key the GUI treats as a surface key but the backend
  does not hash would let a stale saved surface be re-used;
* the surface options the GUI writes (run_settings.surface_cfg_lines) are classified as surface keys;
* the log parser / Turkish texts of the re-use line;
* the cfg lines of the GUI (surfaceSave in the surface run, surfaceLoad only when a saved surface exists)."""
import os
import re
import shutil
import sys
import tempfile
import unittest

REPO = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, REPO)

from pmgui import bl_log, rev_deps, run_settings  # noqa: E402

try:
    if not os.environ.get("DISPLAY"):
        raise ImportError("no X display")
    os.environ.setdefault("POLYMESHER_SETTINGS_DIR", tempfile.mkdtemp(prefix="pm_yy_settings_"))
    from PyQt5 import QtWidgets
    import polymesher_gui as g
    HAVE_GUI = True
except Exception:  # noqa: BLE001
    HAVE_GUI = False

# cfg keyword of the GUI -> key of the backend fingerprint (the geometry is hashed by its content)
CFG_TO_FP = {"geometry": "geometry.sha256"}


def backend_fingerprint_keys():
    src = open(os.path.join(REPO, "pm_surfreuse.hpp")).read()
    body = src[src.index("static KeyList surfaceFingerprint("):]
    body = body[:body.index("\n}\n")]
    return set(re.findall(r'k\.push_back\(\{"([^"]+)"', body))


class TestFingerprintKeys(unittest.TestCase):
    def test_backend_list_found(self):
        keys = backend_fingerprint_keys()
        for k in ("program.sha256", "geometry.sha256", "minSize", "patch", "periodic", "boiBody"):
            self.assertIn(k, keys)

    def test_gui_surface_keys_are_in_backend_fingerprint(self):
        keys = backend_fingerprint_keys()
        gui = sorted(k for k, kinds in rev_deps.CFG_RULES.items() if "surface" in kinds)
        self.assertTrue(gui)
        missing = [k for k in gui if CFG_TO_FP.get(k, k) not in keys]
        self.assertEqual(missing, [], "GUI surface keys missing from the backend fingerprint")

    def test_surface_option_lines_are_surface_keys(self):
        s = run_settings.normalize_sizing({})
        s.update(surfaceCurvature=True, surfaceGrowthMode="value", surfaceGrowth=1.3, gapCells=3, gapAngle=30.0,
                 narrowFaceCells=2, surfaceImprove=True)
        for line in run_settings.surface_cfg_lines(s):
            key = line.split()[0]
            self.assertIn("surface", rev_deps.CFG_RULES.get(key, ()), line)

    def test_save_load_keywords_are_not_parameters(self):
        self.assertEqual(rev_deps.CFG_RULES["surfaceSave"], ())
        self.assertEqual(rev_deps.CFG_RULES["surfaceLoad"], ())


class TestTetThreadsNotSurfaceKey(unittest.TestCase):
    """tetThreads does not change the surface (General.NumThreads = surfaceThreads during the surface passes): it is
    not in the fingerprint, so a surface saved with tetThreads 1 is re-used with tetThreads 2 (owner's 13.8 M run
    meshed the surface again only because tetThreads changed)."""

    def test_not_in_fingerprint(self):
        self.assertNotIn("tetThreads", backend_fingerprint_keys())
        self.assertNotIn("surface", rev_deps.CFG_RULES["tetThreads"])

    BACKEND = os.path.join(REPO, "polyMesher")
    STEP = os.path.join(REPO, "run", "kutu_silindir.step")

    @unittest.skipUnless(os.path.isfile(BACKEND) and os.path.isfile(STEP), "needs ./polyMesher and run/kutu_silindir.step")
    def test_reused_across_tet_threads(self):
        import subprocess
        d = tempfile.mkdtemp(prefix="pm_yy_tt_")
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        shutil.copy(self.STEP, os.path.join(d, "g.step"))
        base = ["geometry g.step", "scale 0.001", "minSize 1", "maxSize 4", "output openfoam case"]
        logs = []
        for name, extra in (("a.cfg", ["tetThreads 1", "surfaceSave s.pmsurf"]), ("b.cfg", ["tetThreads 2", "surfaceLoad s.pmsurf"])):
            with open(os.path.join(d, name), "w") as f:
                f.write("\n".join(base + extra) + "\n")
            p = subprocess.run([self.BACKEND, name], cwd=d, capture_output=True, text=True, timeout=600, env=dict(os.environ, PM_THREADS="2"))
            self.assertEqual(p.returncode, 0, p.stdout[-2000:] + p.stderr[-2000:])
            logs.append(p.stdout)
        self.assertIn("yeniden_kullanim=evet", logs[1], [l for l in logs[1].splitlines() if "[SURFACE]" in l])


class TestReuseLog(unittest.TestCase):
    def test_reused(self):
        log = bl_log.BLLog().feed('[STAGE] SURFACE begin\n'
                                  '[SURFACE] yeniden_kullanim=evet dosya="a b.pmsurf" dugum=5293 ucgen=10586 '
                                  'neden="ayarlar, geometri ve program ayni"\n'
                                  '[STAGE] SURFACE end 0.25s yeniden_kullanim=evet\n').finish()
        self.assertTrue(log.surface_reuse["kullanildi"])
        self.assertEqual(log.surface_reuse["dosya"], "a b.pmsurf")
        self.assertTrue(bl_log.surface_reuse_text(log.surface_reuse).startswith("Yüzey ağı yeniden kullanıldı"))
        self.assertTrue(log.stages["SURFACE"].state_text().endswith("(yeniden kullanıldı)"))
        self.assertIn('[SURFACE] yeniden_kullanim=evet dosya="a b.pmsurf" dugum=5293 ucgen=10586 '
                      'neden="ayarlar, geometri ve program ayni"', log.tag_lines)

    def test_meshed_again_with_reason(self):
        log = bl_log.BLLog().feed('[SURFACE] yeniden_kullanim=hayir dosya="s.pmsurf" neden="ayar degismis: minSize,patch"\n'
                                  '[STAGE] SURFACE end 6.4s yeniden_kullanim=hayir\n').finish()
        self.assertEqual(bl_log.surface_reuse_text(log.surface_reuse),
                         "Yüzey ağı yeniden üretildi: yüzey ayarları değişti: minSize, patch")
        self.assertTrue(log.stages["SURFACE"].state_text().endswith("(yeniden üretildi)"))

    def test_reason_texts(self):
        for raw, tr in (("dosya yok", "kayıtlı yüzey ağı dosyası yok"),
                        ("dosya bozuk (kesik veya fazla veri)", "kayıtlı yüzey ağı dosyası bozuk"),
                        ("program farkli (baska bir polyMesher / Gmsh surumuyle kaydedilmis)", "arka uç programı"),
                        ("geometri dosyasi degismis", "geometri dosyası değişti")):
            self.assertTrue(bl_log.reuse_reason_tr(raw).startswith(tr), raw)

    def test_no_reuse_line(self):
        log = bl_log.BLLog().feed("[STAGE] SURFACE end 1.0s\n").finish()
        self.assertIsNone(log.surface_reuse)
        self.assertEqual(log.stages["SURFACE"].state_text(), "bitti 1.0 s")


@unittest.skipUnless(HAVE_GUI, "needs PyQt5, vtk and an X display")
class TestGuiCfgLines(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="pm_yy_")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        w = g.MainWindow()
        w.errs = []
        w._error = lambda m, *a, **k: w.errs.append(m)
        w._close_without_asking = True
        w._layer_zones = lambda: ["walls"]
        w.ed_workdir.setText(self.tmp)  # _cfg_lines collects the widgets into the state
        w.backend = os.path.join(REPO, "polyMesher.cpp")  # contains the keyword like a backend that supports it
        self.addCleanup(w.close)
        self.w = w

    def test_surface_run_saves(self):
        self.assertIn("surfaceSave .pm_stage/surface.pmsurf", self.w._cfg_lines(True, staged=True))
        # the user's surface.cfg is unchanged (tests/test_ayar_gui.py golden file)
        self.assertFalse(any(l.startswith("surfaceSave") for l in self.w._cfg_lines(True)))

    def test_volume_run_loads_only_an_existing_save(self):
        lines = self.w._cfg_lines(False)
        self.assertFalse(any(l.startswith("surfaceLoad") for l in lines), lines)
        open(os.path.join(self.tmp, "surface.pmsurf"), "w").close()
        self.assertIn("surfaceLoad surface.pmsurf", self.w._cfg_lines(False))
        staged = self.w._cfg_lines(False, staged=True)
        self.assertIn("surfaceLoad surface.pmsurf", staged)
        self.assertIn("surfaceSave .pm_stage/surface.pmsurf", staged)
        self.assertFalse(any(l.startswith("surfaceSave") for l in self.w._cfg_lines(False)))


    def test_older_backend_gets_no_new_keywords(self):
        old = os.path.join(self.tmp, "old_backend")
        with open(old, "wb") as f:
            f.write(b"\x7fELF an older polyMesher without the keywords")
        self.w.backend = old
        open(os.path.join(self.tmp, "surface.pmsurf"), "w").close()
        for lines in (self.w._cfg_lines(True, staged=True), self.w._cfg_lines(False), self.w._cfg_lines(False, staged=True)):
            self.assertFalse(any(l.startswith(("surfaceSave", "surfaceLoad")) for l in lines), lines)


if __name__ == "__main__":
    unittest.main()
