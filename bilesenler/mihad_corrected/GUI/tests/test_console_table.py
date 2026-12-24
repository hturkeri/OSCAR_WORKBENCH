"""Iteration table in the console of a window that watches a MiHAD Workbench run."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from foamstudio.core.echofilter import EchoFilter  # noqa: E402
from foamstudio.core.logparse import (TIME_HEADER, IterationRecord, SolverLogParser,  # noqa: E402
                                      table_header, table_row)


def block(n):
    return [f"Time = {n}", "", "Solving for cloud",
            f"smoothSolver:  Solving for Ux, Initial residual = 0.{n:03d}, Final residual = 1e-05, No Iterations 1",
            f"ExecutionTime = {8 * n} s  ClockTime = {8 * n} s", ""]


class EchoFilterTest(unittest.TestCase):
    def setUp(self):
        self.now = 0.0
        self.f = EchoFilter(hold_s=2.0, clock=lambda: self.now)

    def test_copy_of_solver_output_is_dropped(self):
        for ln in block(10):
            self.f.note(ln)
        self.assertEqual(self.f.release(), [])          # not in the solver log yet: held
        for ln in block(9) + block(10):
            self.f.solver(ln)
        self.now = 10.0
        self.assertEqual(self.f.release(), [])

    def test_copy_read_after_the_solver_log(self):
        for ln in block(10):
            self.f.solver(ln)
        for ln in block(10):
            self.f.note(ln)
        self.assertEqual(self.f.release(everything=True), [])

    def test_engine_message_is_shown_after_the_hold_time(self):
        self.f.note("Eski sonuçlar silindi: 0.001")
        self.assertEqual(self.f.release(), [])
        self.now = 2.0
        self.assertEqual(self.f.release(), ["Eski sonuçlar silindi: 0.001"])
        self.assertEqual(self.f.release(), [])

    def test_engine_message_before_a_known_time_line_is_shown_at_once(self):
        self.f.note("Canlı alan kanalı açık")
        for ln in block(1):
            self.f.note(ln)
            self.f.solver(ln)
        self.assertEqual(self.f.release(), ["Canlı alan kanalı açık"])

    def test_everything(self):
        self.f.note("Koşu durduruldu")
        self.assertEqual(self.f.release(everything=True), ["Koşu durduruldu"])


class TableTest(unittest.TestCase):
    def test_columns_line_up_with_and_without_remaining_time(self):
        rec = IterationRecord(7, 7.0, {"continuity": 1e-3, "k": 2e-3})
        labels = ["continuity", "k"]
        n = len(table_header(labels))
        self.assertTrue(table_header(labels).endswith(TIME_HEADER))
        for secs, left in ((8.084, None), (8.084, 2471), (30.0, 99999)):
            self.assertEqual(len(table_row(rec, labels, secs, left)), n, (secs, left))

    def test_report_of_the_first_iteration(self):
        p = SolverLogParser()
        text = ("Time = 1\nsurfaceFieldValue p_inlet write:\n    total faces   = 262\n"
                "    total area    = 0.0003\n\n    areaAverage(inlet) of p = 385317.09\n\n"
                "Time = 2\nsurfaceFieldValue p_inlet write:\n    areaAverage(inlet) of p = 5\n\n"
                "    areaAverage(other) of p = 6\n")
        got = [(p.iteration, ev[1].value) for ln in text.splitlines() for ev in p.feed(ln)
               if ev[0] == "report"]
        self.assertEqual(got, [(1, [385317.09]), (2, [5.0])])


if __name__ == "__main__":
    unittest.main()
