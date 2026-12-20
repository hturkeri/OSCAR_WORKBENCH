"""Log replay on (re)attach (CANLI_IZLEME_PLAN §5.2, §9 C 2)."""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from foamstudio.core import detjob
from foamstudio.core.logparse import SolverLogParser
from foamstudio.core.replay import ReplayPump, collect, replay, trim_history


def solver_log(n=60, transient=False) -> list[str]:
    out = ["/*---------------------------------------------------------------------------*\\",
           "Starting time loop", ""]
    for k in range(1, n + 1):
        out += [f"Time = {k * (0.001 if transient else 1):g}", ""]
        if transient:
            out += [f"Courant Number mean: 0.1 max: {0.5 + k / 1000:g}", "deltaT = 0.001"]
        out += [f"smoothSolver:  Solving for Ux, Initial residual = {1.0 / (k + 1):.6g}, Final residual = 1e-06, No Iterations 3",
                f"smoothSolver:  Solving for Uy, Initial residual = {0.5 / (k + 1):.6g}, Final residual = 1e-06, No Iterations 3",
                f"GAMG:  Solving for p, Initial residual = {0.8 / (k + 1):.6g}, Final residual = 1e-05, No Iterations 7",
                f"smoothSolver:  Solving for k, Initial residual = {0.3 / (k + 1):.6g}, Final residual = 1e-06, No Iterations 2",
                "",
                "surfaceFieldValue massFlow_inlet write:",
                f"    sum(inlet) of phi = {-0.25 - k * 1e-4:.8g}",
                "",
                "surfaceFieldValue pAvg_outlet write:",
                f"    areaAverage(outlet) of p = {101325 + k:.8g}",
                "",
                "forces drag write:",
                "    Sum of forces",
                f"        Total    : ({1.5 + k / 100:.6g} {0.2:.6g} 0)",
                "        Pressure : (1 0 0)",
                "    Sum of moments",
                f"        Total    : (0 0 {k:.6g})",
                "",
                f"ExecutionTime = {k * 0.11:.2f} s  ClockTime = {k} s",
                ""]
    out += ["End", ""]
    return out


class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="fs_replay_"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_collect_reads_residuals_reports_and_forces(self):
        hist, reps = collect(solver_log(10), start_iteration=0)
        self.assertEqual([h["i"] for h in hist], list(range(1, 11)))
        self.assertEqual(set(hist[0]["r"]), {"x-velocity", "y-velocity", "continuity", "k"})
        self.assertEqual(sorted(reps), ["drag", "massFlow_inlet", "pAvg_outlet"])
        self.assertEqual(reps["drag"][10], [1.6, 0.2, 0.0])           # force total, not moments
        self.assertEqual(reps["pAvg_outlet"][3], [101328.0])

    def test_interrupted_reading_equals_continuous(self):
        lines = solver_log(80, transient=True)
        ref_hist, ref_reps = collect(lines, start_iteration=0, transient=True)
        data = ("\n".join(lines)).encode("utf-8")
        log = self.tmp / "log.fakeFoam"
        # the solver writes in arbitrary chunks (half lines); a first window reads part, then is closed
        first = detjob.LogFollower(log)
        with open(log, "wb") as fh:
            pos = 0
            for size in (7, 333, 1, 1500, 64, 4096):
                fh.write(data[pos:pos + size])
                fh.flush()
                pos += size
                first.poll()
            # the window reopens later: a fresh follower from the start, while writing continues
            second = detjob.LogFollower(log, from_start=True)
            got = []
            while pos < len(data):
                fh.write(data[pos:pos + 977])
                fh.flush()
                pos += 977
                got += second.poll()
            fh.write(b"\n")
        got += second.poll()
        self.assertEqual(got, lines)
        hist, reps = collect(got, start_iteration=0, transient=True)
        self.assertEqual(hist, ref_hist)
        self.assertEqual(reps, ref_reps)

    def test_pump_slices_a_large_backlog(self):
        lines = solver_log(400)
        log = self.tmp / "log.big"
        log.write_text("\n".join(lines) + "\n", encoding="utf-8")
        pump = ReplayPump(detjob.LogFollower(log), slice_ms=1000, max_lines=1000)
        parser = SolverLogParser(start_iteration=0)
        events, slices = [], 0
        while True:
            n = pump.pump(lambda ln: replay([ln], parser, events.append))
            if n == 0 and pump.backlog == 0:
                break
            self.assertLessEqual(n, 1000)
            slices += 1
        self.assertGreater(slices, 5)
        events += parser.close()
        ref = replay(lines, SolverLogParser(start_iteration=0), close=True)
        self.assertEqual([e[0] for e in events], [e[0] for e in ref])
        self.assertEqual(pump.total, len(lines))

    def test_start_iteration_offset_and_history_trim(self):
        hist, reps = collect(solver_log(5), start_iteration=120)
        self.assertEqual([h["i"] for h in hist], [121, 122, 123, 124, 125])
        self.assertEqual(sorted(reps["drag"]), [121, 122, 123, 124, 125])
        saved = [{"i": i, "t": i, "r": {"continuity": 1.0 / i}} for i in range(1, 124)]
        # a previous window saved part of this run (121..123): replay must not duplicate it
        merged = trim_history(saved, 120) + hist
        self.assertEqual([h["i"] for h in merged], list(range(1, 126)))
        self.assertEqual(trim_history(saved, 0), [])


if __name__ == "__main__":
    unittest.main()
