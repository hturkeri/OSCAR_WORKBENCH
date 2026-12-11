"""OSCAR debug kipi (core/debugmode) ve log tabanlı debug raporu (core/debugreport)."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from foamstudio.core import debugmode, debugreport
from foamstudio.core.casewriter import CaseWriter
from foamstudio.core.model import BoundaryCondition, CaseModel


def diverging_log(n=40, crash=True) -> str:
    out = ["/*---------------------------------------------------------------------------*\\",
           "Build  : _abc-OpenFOAM-v2106", "Exec   : simpleFoam -case x", "nProcs : 1", "", "Starting time loop", ""]
    for k in range(1, n + 1):
        r = 1e-3 * (0.7 ** k) if k < n // 2 else 1e-3 * (0.7 ** (n // 2)) * (3.0 ** (k - n // 2))
        out += [f"Time = {k}", "",
                f"smoothSolver:  Solving for Ux, Initial residual = {r:.6g}, Final residual = {r / 10:.3g}, No Iterations 2",
                f"GAMG:  Solving for p, Initial residual = {r * 2:.6g}, Final residual = {r / 50:.3g}, "
                f"No Iterations {1000 if k > n - 3 else 7}",
                f"time step continuity errors : sum local = {r:.3g}, global = 1e-9, cumulative = 1e-9",
                f"bounding k, min: -{k * 1e-3:g} max: 3 average: 0.1" if k > n // 2 else "",
                "fieldMinMax oscarDebugMinMax execute:",
                f"    min(T) = {300 - k} in cell 5 at location (0.1 0.2 0.3)",
                f"    max(T) = {1500 + 200 * k} in cell 77 at location (0.5 0.01 0)",
                "",
                f"ExecutionTime = {k * 0.5} s  ClockTime = {k} s", ""]
    if crash:
        out += ["#0  Foam::error::printStack(Foam::Ostream&) at ??:?",
                "#1  Foam::sigFpe::sigHandler(int) at ??:?",
                "#2  Foam::FGMThermo::correct() at ??:?",
                "Floating point exception (core dumped)"]
    return "\n".join(out) + "\n"


FGM_FATAL = """Time = 12

--> FOAM FATAL ERROR: (openfoam-2106)
Pressure outside single-pressure table tolerance: 0.081

    From void Foam::FGMThermo::checkPressure() const
    in file FGMThermo.C at line 210.

FOAM exiting

"""


class DebugModeTest(unittest.TestCase):
    def test_levels_and_env(self):
        self.assertEqual(debugmode.normalise("FULL"), "full")
        self.assertEqual(debugmode.normalise(True), "on")
        self.assertEqual(debugmode.normalise("x"), "off")
        self.assertEqual(debugmode.env_for("off"), {})
        self.assertIn("FOAM_ABORT", debugmode.env_for("on"))
        self.assertNotIn("FOAM_SETNAN", debugmode.env_for("on"))
        self.assertEqual(debugmode.env_for("full")["FOAM_SETNAN"], "true")

    def test_control_dict_overlay(self):
        m = CaseModel()
        m.boundaries = [BoundaryCondition("inlet", "velocity-inlet"), BoundaryCondition("outlet", "pressure-outlet")]
        d = tempfile.mkdtemp()
        try:
            w = CaseWriter(m, Path(d))
            cd = w.control_dict()
            self.assertFalse(any(k.startswith("oscarDebug") for k in cd["functions"]))
            m.run.debug_level = "on"
            cd = CaseWriter(m, Path(d)).control_dict()
            fo = cd["functions"]["oscarDebugMinMax"]
            self.assertEqual(fo["type"], "fieldMinMax")
            self.assertIn("U", str(fo["fields"]))
            self.assertNotIn("rho", str(fo["fields"]))          # incompressible
            self.assertNotIn("DebugSwitches", cd)
            # convergenceEnd stays last when present
            self.assertNotEqual(list(cd["functions"])[-1], "oscarDebugMinMax") if "convergenceEnd" in cd[
                "functions"] else None
            m.run.debug_level = "full"
            m.run.debug_snapshot_every = 10
            m.run.debug_snapshot_keep = 2
            cd = CaseWriter(m, Path(d)).control_dict()
            self.assertEqual(cd["DebugSwitches"], {"FGMThermo": 1})
            self.assertEqual((cd["writeInterval"], cd["purgeWrite"]), (10, 2))
            # old project files: no debug keys -> off
            raw = json.loads(m.to_json())
            for k in ("debug_level", "debug_snapshot_every", "debug_snapshot_keep"):
                raw["run"].pop(k)
            self.assertEqual(CaseModel.from_dict(raw).run.debug_level, "off")
        finally:
            shutil.rmtree(d, ignore_errors=True)


class DebugReportTest(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        m = CaseModel()
        m.boundaries = [BoundaryCondition("inlet", "velocity-inlet"), BoundaryCondition("outlet", "pressure-outlet")]
        m.save(self.d)

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def test_crash_report(self):
        (self.d / "log.simpleFoam").write_text(diverging_log(), encoding="utf-8")
        rep = debugreport.write_report(self.d)
        self.assertEqual(rep["schema"], "oscar.debug/1")
        self.assertEqual(rep["durum"], "coktu")
        kods = [f["kod"] for f in rep["bulgular"]]
        for k in ("OSCAR-SINYAL", "OSCAR-IRAKSAMA", "OSCAR-T-ARALIK", "OSCAR-SINIRLAMA", "OSCAR-LINEER-MAX",
                  "OSCAR-DEBUG-KAPALI"):
            self.assertIn(k, kods)
        self.assertEqual(rep["bulgular"][0]["oncelik"], 1)
        self.assertEqual(rep["alanlar"]["T"]["max_yer"], "(0.5 0.01 0) hücre 77")
        self.assertIn("#2 Foam::FGMThermo::correct() at ??:?", rep["cokme"]["yigin"])
        self.assertTrue(rep["plan"])
        self.assertEqual(rep["sonuc"]["baslik"]["exec"], "simpleFoam -case x")
        self.assertTrue((self.d / "OSCAR_debug.md").read_text(encoding="utf-8").startswith("# OSCAR debug"))
        self.assertTrue(list((self.d / ".oscar_debug").glob("*.json")))

    def test_fgm_fatal_classified(self):
        (self.d / "log.simpleSprayFGMFOAM").write_text(diverging_log(10, crash=False) + FGM_FATAL, encoding="utf-8")
        rep = debugreport.build_report(self.d)
        f = next(f for f in rep["bulgular"] if f["kod"] == "OSCAR-FGM-BASINC")
        self.assertEqual(f["oncelik"], 1)
        self.assertTrue(any(o["arac"] == "apply_recommended_controls" for o in f["oneriler"]))
        self.assertIn("Pressure outside", rep["hatalar"][0]["metin"])
        self.assertTrue(rep["hata_cevresi"]["satirlar"])

    def test_healthy_converged(self):
        lines = ["Starting time loop", ""]
        for k in range(1, 30):
            r = 1e-2 * 0.7 ** k
            lines += [f"Time = {k}", "", f"smoothSolver:  Solving for Ux, Initial residual = {r}, "
                      f"Final residual = {r / 10}, No Iterations 2", f"ExecutionTime = {k} s  ClockTime = {k} s", ""]
        lines += ["SIMPLE solution converged in 29 iterations", "", "End", ""]
        (self.d / "log.simpleFoam").write_text("\n".join(lines), encoding="utf-8")
        rep = debugreport.build_report(self.d)
        self.assertEqual(rep["durum"], "yakinsadi")
        self.assertFalse([f for f in rep["bulgular"] if f["oncelik"] == 1 and f["kod"] != "OSCAR-DENETIM"])  # no mesh here
        self.assertAlmostEqual(rep["sonuc"]["sn_per_iter"], 1.0)

    def test_residual_history_downsamples(self):
        p = self.d / "log.simpleFoam"
        p.write_text(diverging_log(40, crash=False), encoding="utf-8")
        h = debugreport.residual_history(p, max_points=10)
        self.assertLessEqual(len(h["artiklar"]["x-velocity"]), 11)
        self.assertEqual(h["artiklar"]["x-velocity"][-1][0], 40)


if __name__ == "__main__":
    unittest.main()
