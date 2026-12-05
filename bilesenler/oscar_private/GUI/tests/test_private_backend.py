"""İP-F7: OSCAR Private Calculate arka ucu - stdout ayrıştırma, canlı kalıntı grafiği, rapor grafikleri, Interrupt.

Uçtan uca testler gerçek çözücüyle (OSCAR_PRIVATE_EXE ya da bilesenler/oscar_private/bin/oscar_private[.exe]) ve
bir sahte çözücüyle (Python betiği; yalnız POSIX) koşar. Gerçek çözücü ya da F3 çeviricisi yoksa ilgili test atlanır.
"""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtWidgets import QApplication, QMessageBox

from foamstudio import private_backend as pb
from foamstudio.core.model import ReportDefinition

app = QApplication.instance() or QApplication([])

SAMPLE = """Vaka: /tmp/c/oscar_private_case.json
UYARI: output: bilinmeyen anahtar 'foam' yok sayıldı
Fizik: akış açık (k-ω SST), enerji açık | rho 1.225, mu 1.7894e-05, cp 1006.43, k 0.0242
Iter      1  Ux 1.0000e+00  Uy 5.0000e-01  p 1.0000e+00  cont 2.000e-01  pIt 12  k 1.0000e+00  omega 9.0000e-01  T 1.0000e+00  t 0.1s
Iter      2  Ux 5.0000e-01  Uy 2.5000e-01  p 4.0000e-01  cont 1.000e-01  pIt 10  k 5.0000e-01  omega 4.0000e-01  T 3.0000e-01  t 0.2s
YAKINSADI: 2 iterasyonda tüm kalıntılar ölçütün altında
Rapor outlet                   A=0.001  mdot=-0.0122 kg/s  p=0 Pa  T=301.5 K  Q=12.3 W
Sonuçlar: /tmp/c/results
Bitti: 2 iterasyon, 0.20 s, durum YAKINSADI
"""


def real_solver():
    exe = pb.solver_exe()
    if not exe.is_file() or (sys.platform != "win32" and exe.suffix == ".exe"):
        return None
    try:
        r = subprocess.run([str(exe), "--version"], capture_output=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    return exe if r.returncode == 0 else None


def have_translator():
    try:
        pb.load_translator()
        return True
    except pb.BackendError:
        return False


class ParserTests(unittest.TestCase):
    def test_iteration_lines(self):
        p = pb.PrivateLogParser()
        evs = [e for ln in SAMPLE.splitlines() for e in p.feed(ln)]
        its = [e[1] for e in evs if e[0] == "iteration"]
        self.assertEqual([r.iteration for r in its], [1, 2])
        self.assertEqual(its[0].residuals, {"x-velocity": 1.0, "y-velocity": 0.5, "continuity": 1.0,
                                            "k": 1.0, "omega": 0.9, "energy": 1.0})
        self.assertAlmostEqual(its[1].clock, 0.2)
        self.assertIn(("converged", 2), evs)
        self.assertEqual(evs[-1], ("end",))
        self.assertTrue(p.finished)
        self.assertEqual(p.status, "YAKINSADI")
        self.assertEqual(p.iteration, 2)
        self.assertAlmostEqual(p.patch_reports["outlet"]["mdot"], -0.0122)
        self.assertEqual(len(p.warnings), 1)

    def test_error_and_stop(self):
        p = pb.PrivateLogParser()
        self.assertEqual(p.feed("HATA: çözüm ıraksadı (NaN/Inf)."), [("fatal", "çözüm ıraksadı (NaN/Inf).")])
        self.assertEqual(p.feed("DURDURULDU: kullanıcı isteğiyle 7. iterasyonda"), [])
        self.assertTrue(p.stopped)
        self.assertEqual(p.feed("  sınır inlet  velocity-inlet"), [])

    def test_labels_match_translator(self):
        if not have_translator():
            self.skipTest("F3 çeviricisi yok")
        tr = pb.load_translator()
        for k, v in pb.RESIDUAL_LABELS.items():
            self.assertEqual(tr.RESIDUAL_LABELS.get(k), v, k)

    def test_report_dat(self):
        d = Path(tempfile.mkdtemp())
        try:
            f = d / "postProcessing" / "massOut" / "0" / "surfaceFieldValue.dat"
            f.parent.mkdir(parents=True)
            f.write_text("# Time  sum(phi)\n1 -0.5\n2 -0.25\n3 (1 2 3)\nbad line\n")
            self.assertEqual(pb.report_dat_files(d, "massOut"), [f])
            self.assertEqual(pb.read_report_dat(f), [(1, [-0.5]), (2, [-0.25]), (3, [1.0, 2.0, 3.0])])
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_missing_translator_message(self):
        old = os.environ.get("OSCAR_PRIVATE_TRANSLATOR")
        os.environ["OSCAR_PRIVATE_TRANSLATOR"] = "/nonexistent/oscar_private_foamstudio.py"
        try:
            with self.assertRaises(pb.BackendError) as cm:
                pb.load_translator(force=True)
            self.assertIn("çeviricisi bulunamadı", str(cm.exception))
        finally:
            if old is None:
                os.environ.pop("OSCAR_PRIVATE_TRANSLATOR")
            else:
                os.environ["OSCAR_PRIVATE_TRANSLATOR"] = old
            pb._translator = None


FAKE = textwrap.dedent('''\
    #!{py}
    import json, os, sys, time
    case = sys.argv[1]
    root = os.path.dirname(case)
    c = json.load(open(case))
    n = c["control"]["iterations"]
    print("Vaka:", case, flush=True)
    rep = os.path.join(root, "postProcessing", "outflow", "0")
    os.makedirs(rep, exist_ok=True)
    out = open(os.path.join(rep, "surfaceFieldValue.dat"), "w")
    out.write("# Time sum(phi)\\n")
    for i in range(1, n + 1):
        r = 1.0 / i
        print("Iter %6d  Ux %.4e  Uy %.4e  p %.4e  cont %.3e  pIt 3  t %.1fs" % (i, r, r / 2, r, r / 10, i * 0.01),
              flush=True)
        out.write("%d %.6g\\n" % (i, -0.01 * i)); out.flush()
        if os.path.exists(os.path.join(root, "oscar_private.stop")):
            print("DURDURULDU: kullanıcı isteğiyle %d. iterasyonda" % i, flush=True)
            break
        time.sleep({delay})
    print("Bitti: %d iterasyon, 0.1 s, durum ITERASYON SINIRI" % i, flush=True)
''')


class _CaseMixin:
    """Gerçek çözücüyle küçük kutu ağı (polyMesh) üreten ve PrivateMainWindow açan yardımcılar."""

    @classmethod
    def make_window(cls):
        W = pb.private_main_window_class()
        w = W(pb.make_settings())
        w.show()
        app.processEvents()
        return w

    @staticmethod
    def box_mesh(exe: Path, case: Path, n=(20, 8, 1)):
        spec = {"schema": "oscar-private-case/1",
                "mesh": {"type": "box", "n": list(n), "min": [0, 0, 0], "max": [0.2, 0.02, 0.002],
                         "faces": {"xmin": "inlet", "xmax": "outlet", "ymin": "walls", "ymax": "walls",
                                   "zmin": "frontBack", "zmax": "frontBack"},
                         "types": {"walls": "wall", "frontBack": "empty"}},
                "boundaries": {"inlet": {"type": "velocity-inlet", "velocity_magnitude": 0.1},
                               "outlet": {"type": "pressure-outlet"}, "walls": {"type": "wall"}}}
        tmp = Path(tempfile.mkdtemp())
        try:
            (tmp / "box.json").write_text(json.dumps(spec))
            dst = case / "constant" / "polyMesh"
            r = subprocess.run([str(exe), str(tmp / "box.json"), "--check-mesh", "--write-mesh", str(dst)],
                               capture_output=True, text=True, timeout=60)
            assert r.returncode == 0 and (dst / "boundary").is_file(), r.stdout + r.stderr
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    @staticmethod
    def wait(w, timeout=120, until=None):
        t = time.time()
        while time.time() - t < timeout:
            app.processEvents()
            if until is not None:
                if until():
                    return True
            elif not w.runner.busy:
                return True
            time.sleep(0.01)
        return False

    def open_case(self, w, case: Path):
        w.new_case(str(case))
        w.after_mesh_read({}, display=False, announce=False)
        m = w.model
        m.models.viscous.model = "laminar"
        inlet = m.boundary("inlet")
        inlet.zone_type = "velocity-inlet"
        inlet.vel_mag = 0.1
        self.assertEqual(m.boundary("outlet").zone_type, "pressure-outlet")
        self.assertEqual(m.boundary("walls").zone_type, "wall")
        m.reports = [ReportDefinition(name="outflow", kind="surface", operation="mass-flow-rate",
                                      surfaces=["outlet"], plot=True)]
        w.dirty = False


@unittest.skipUnless(have_translator(), "F3 çeviricisi (workbench/engines/oscar_private_foamstudio.py) yok")
class EndToEndRealSolver(_CaseMixin, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = real_solver()
        if cls.exe is None:
            raise unittest.SkipTest("OSCAR Private çözücüsü bu platformda yok (OSCAR_PRIVATE_EXE)")
        cls.root = Path(tempfile.mkdtemp(prefix="op_gui_"))
        cls._q = QMessageBox.question, QMessageBox.critical, QMessageBox.warning, QMessageBox.information
        QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
        cls.msgs = []
        for n in ("critical", "warning", "information"):
            setattr(QMessageBox, n, staticmethod(lambda *a, _n=n, **k: cls.msgs.append((_n, a[1:3]))))

    @classmethod
    def tearDownClass(cls):
        QMessageBox.question, QMessageBox.critical, QMessageBox.warning, QMessageBox.information = cls._q
        shutil.rmtree(cls.root, ignore_errors=True)

    def setUp(self):
        self.msgs.clear()
        self.w = self.make_window()

    def tearDown(self):
        if self.w.runner.busy:
            self.w.runner.kill()
            self.wait(self.w, 20)
        self.w.dirty = False
        self.w.close()
        app.processEvents()

    def test_calculate_fills_residual_plot(self):
        case = self.root / "run"
        case.mkdir()
        self.box_mesh(self.exe, case)
        w = self.w
        self.open_case(w, case)
        w.model.run.iterations = 60
        w.model.residuals.check_convergence = False
        w.calculate()
        self.assertTrue(w.runner.busy, self.msgs)
        self.assertTrue(w.rb_stop.isEnabled())
        self.assertTrue(self.wait(w, 120))
        self.assertFalse([m for m in self.msgs if m[0] in ("critical", "warning")], self.msgs)
        data = w.residual_plot.data
        for lab in ("continuity", "x-velocity", "y-velocity"):
            self.assertIn(lab, data)
            self.assertEqual(len(data[lab][0]), 60, lab)
        self.assertNotIn("z-velocity", data)            # 2D (empty) yön çözücüde atlanır
        self.assertEqual(w.model.iteration_count, 60)
        self.assertTrue((case / pb.CASE_JSON).is_file())
        self.assertTrue((case / pb.LOG_NAME).is_file())
        self.assertTrue((case / "results" / "residuals.csv").is_file())
        hist = json.loads((case / "foamstudio_residuals.json").read_text())
        self.assertEqual(len(hist), 60)
        self.assertEqual(set(hist[0]["r"]), {"continuity", "x-velocity", "y-velocity"})
        self.assertFalse(w.rb_stop.isEnabled())
        self.assertFalse(w.solver_running)
        self.assertEqual(w._completion_notice.windowTitle(), "OSCAR Private CFD")
        self.assertEqual(w._completion_notice.text(), "Calculation completed.")
        w._completion_notice.close()
        # İP-F1 (output.foam) varsa sonuç zaman dizini; İP-F2 (output.reports) varsa rapor grafiği
        tdirs = [d.name for d in case.iterdir() if d.is_dir() and d.name.replace(".", "").isdigit() and d.name != "0"]
        if tdirs:
            self.assertIn("60", tdirs)
        if (case / "postProcessing" / "outflow").is_dir():
            self.assertTrue(w.report_plots["outflow"].data)

    def test_new_case_hint(self):
        case = self.root / "empty_new"
        case.mkdir()
        w = self.w
        w.console._flush()
        w.console.clear()
        w.new_case(str(case))
        w.console._flush()
        log = w.console.text.toPlainText()
        self.assertIn(pb.NEW_CASE_HINT, log)
        self.assertNotIn("Box Mesh", log)
        self.assertIn("New case:", log)
        w.console.write("x")                         # geçici sarmalayıcı kaldırıldı, normal yazım sürüyor
        self.assertNotIn("write", w.console.__dict__)

    def test_stop(self):
        case = self.root / "stop"
        case.mkdir()
        self.box_mesh(self.exe, case, n=(60, 30, 1))
        w = self.w
        self.open_case(w, case)
        w.model.run.iterations = 100000
        w.model.residuals.check_convergence = False
        w.calculate()
        self.assertTrue(w.runner.busy, self.msgs)
        self.assertTrue(self.wait(w, 60, until=lambda: w.parser is not None and w.parser.iteration >= 5))
        w.stop_calculation()
        self.assertTrue((case / pb.STOP_NAME).is_file())
        t0 = time.time()
        self.assertTrue(self.wait(w, 60))
        self.assertLess(time.time() - t0, 30)
        self.assertTrue(w.parser.stopped)
        self.assertTrue(5 <= w.model.iteration_count < 100000)
        self.assertFalse((case / pb.STOP_NAME).exists())
        self.assertTrue((case / "results" / "residuals.csv").is_file())     # durdurulunca da sonuç yazılır
        self.assertFalse([m for m in self.msgs if m[0] == "critical"], self.msgs)

    def test_unsupported_case_is_refused(self):
        case = self.root / "refused"
        case.mkdir()
        self.box_mesh(self.exe, case)
        w = self.w
        self.open_case(w, case)
        w.model.general.time = "transient"
        w.calculate()
        self.assertFalse(w.runner.busy)
        self.assertTrue([m for m in self.msgs if m[0] == "warning" and "cannot solve" in str(m[1])], self.msgs)
        self.assertFalse((case / pb.CASE_JSON).exists())


@unittest.skipIf(sys.platform == "win32", "sahte çözücü POSIX betiği")
@unittest.skipUnless(have_translator(), "F3 çeviricisi yok")
class EndToEndFakeSolver(_CaseMixin, unittest.TestCase):
    """Gerçek çözücü olmadan: sahte çözücü stdout + postProcessing .dat -> kalıntı ve rapor grafikleri, stop."""

    @classmethod
    def setUpClass(cls):
        cls.real = real_solver()
        if cls.real is None:
            raise unittest.SkipTest("polyMesh üretmek için gerçek çözücü gerekli")
        cls.root = Path(tempfile.mkdtemp(prefix="op_fake_"))
        cls._q = QMessageBox.question, QMessageBox.critical, QMessageBox.warning
        QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
        QMessageBox.critical = QMessageBox.warning = staticmethod(lambda *a, **k: None)
        cls._env = os.environ.get("OSCAR_PRIVATE_EXE")

    @classmethod
    def tearDownClass(cls):
        QMessageBox.question, QMessageBox.critical, QMessageBox.warning = cls._q
        if cls._env is None:
            os.environ.pop("OSCAR_PRIVATE_EXE", None)
        else:
            os.environ["OSCAR_PRIVATE_EXE"] = cls._env
        shutil.rmtree(cls.root, ignore_errors=True)

    def fake(self, delay):
        f = self.root / f"fake_{delay}.py"
        f.write_text(FAKE.format(py=sys.executable, delay=delay))
        f.chmod(f.stat().st_mode | stat.S_IEXEC)
        return f

    def run_case(self, name, iterations, delay):
        case = self.root / name
        case.mkdir()
        self.box_mesh(self.real, case)
        os.environ["OSCAR_PRIVATE_EXE"] = str(self.fake(delay))
        w = self.make_window()
        self.open_case(w, case)
        w.model.run.iterations = iterations
        return w, case

    def test_report_plot_and_residuals(self):
        w, case = self.run_case("fake_rep", 25, 0.0)
        try:
            w.calculate()
            self.assertTrue(self.wait(w, 60))
            self.assertEqual(len(w.residual_plot.data["continuity"][0]), 25)
            xs, ys = w.report_plots["outflow"].data["outflow"]
            self.assertEqual(xs[:3], [1, 2, 3])
            self.assertEqual(len(xs), 25)
            # FoamStudio kuralı: kütle debisi içeri pozitif, -phi * rho (sıkıştırılamaz)
            self.assertAlmostEqual(ys[0], 0.01 * w.model.fluid.density)
        finally:
            w.dirty = False
            w.close()

    def test_stop_and_kill(self):
        w, case = self.run_case("fake_stop", 100000, 0.02)
        try:
            w.calculate()
            self.assertTrue(self.wait(w, 30, until=lambda: w.parser.iteration >= 3))
            w.stop_calculation()
            self.assertTrue(self.wait(w, 30))
            self.assertTrue(w.parser.stopped)
            # ikinci senaryo: iki kez Interrupt -> süreç öldürülür
            w.calculate()
            self.assertTrue(self.wait(w, 30, until=lambda: w.parser.iteration >= 3))
            (case / pb.STOP_NAME).unlink(missing_ok=True)
            w._stop_requested = True                    # ilk istek gönderilmiş say (dosya yok sayılsın)
            w.stop_calculation()                        # ikinci basış -> kill
            self.assertTrue(self.wait(w, 30))
            self.assertFalse(w.parser.stopped)
            self.assertFalse(w.runner.busy)
        finally:
            w.dirty = False
            w.close()


if __name__ == "__main__":
    unittest.main()
