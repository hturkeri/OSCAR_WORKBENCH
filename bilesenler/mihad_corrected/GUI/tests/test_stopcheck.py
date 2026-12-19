"""Memory-stop checks must use the exact pause time, never latestTime."""
import gzip
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from foamstudio.core.stopcheck import check_stop, memory_target
from foamstudio.ui.mainwindow import MainWindow


def write_checkpoint(case, label, ranks=1, binary=False, compressed=False):
    for rank in range(ranks):
        part = case if ranks == 1 else case / f"processor{rank}"
        for name in ("uniform/time", "U", "T", "p", "rho", "Zmean", "Zvar", "C", "ha"):
            path = part / label / name
            path.parent.mkdir(exist_ok=True, parents=True)
            kind = "volVectorField" if name == "U" else "volScalarField"
            fmt = "binary" if binary else "ascii"
            location = label
            literal = b"(1 0 0)" if name == "U" else b"1"
            body = b"internalField uniform " + literal + b";\nboundaryField {}\n"
            if binary:
                element = b"vector" if name == "U" else b"scalar"
                payload = b"\x00\x00\x00\x00\x00\x00\xf0?" * (3 if name == "U" else 1)
                body = b"internalField nonuniform List<"+element+b"> 1\n"+payload+b";\nboundaryField {}\n"
            if name == "uniform/time":
                location += "/uniform"
                kind = "dictionary"
                body = f'name "{label}";\nvalue {label};\n'.encode()
            header = (f'FoamFile {{ format {fmt}; class {kind}; location "{location}"; '
                      f'object {path.name}; }}\n').encode()
            body += b"\n// " + b"*"*73 + b" //\n"
            if compressed:
                path.with_suffix(".gz").write_bytes(gzip.compress(header + body))
            else:
                path.write_bytes(header + body)


class StopCheckTests(unittest.TestCase):
    def setUp(self):
        self.case = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.marker = self.case / "oscar-pause-test"
        self.window = SimpleNamespace(
            runner=SimpleNamespace(busy=False, replaying=False), _pause_state="stopping",
            _stop_requested=True, _pause_file=self.marker, _memory_pause=True,
            _watch_external=False, console=Mock(), close=Mock(), reload_graphics=Mock())
        self.window._restore_pause_marker = lambda line: MainWindow._restore_pause_marker(self.window, line)
        self.dialog = self.enterContext(patch("foamstudio.ui.mainwindow.QMessageBox.critical"))
        self.timer = self.enterContext(patch("foamstudio.ui.mainwindow.QTimer.singleShot"))

    def marker_line(self, label, count):
        MainWindow._on_runner_line(self.window, f"OSCAR_MEMORY_PAUSED {self.marker.name} {label} {count}")

    def test_early_stop_accepts_late_marker_and_exact_printed_time(self):
        write_checkpoint(self.case, "1.000e-05")
        self.marker_line("1.000e-05", 1)
        self.assertEqual(self.window._pause_state, "stopping")
        self.window.reload_graphics.assert_not_called()
        # The solver completion handler clears the request file before queue_finished.
        self.window._pause_file = None
        MainWindow._on_queue_finished(self.window, True)
        self.timer.assert_called_once_with(0, self.window.close)
        self.dialog.assert_not_called()

    def test_missing_ha_blocks_even_clean_exit_and_preserves_previous_time(self):
        for ranks in (1, 2):
            with self.subTest(ranks=ranks):
                write_checkpoint(self.case, "1", ranks)
                write_checkpoint(self.case, "2", ranks)
                part = self.case if ranks == 1 else self.case / "processor1"
                bad = part / "2/ha"
                bad.unlink()
                bad.mkdir()
                previous = (part / "1/ha").read_bytes()
                self.window._pause_state = "stopping"
                self.marker_line("2", ranks)
                MainWindow._on_queue_finished(self.window, True)
                self.timer.assert_not_called()
                self.assertIn(f"rank {ranks-1}", self.dialog.call_args.args[2])
                self.assertIn("2/ha", self.window.console.error.call_args.args[0])
                self.assertTrue(bad.is_dir())
                self.assertEqual((part / "1/ha").read_bytes(), previous)

    def test_replayed_pause_and_resume_do_not_reuse_previous_time(self):
        write_checkpoint(self.case, "1")
        self.window._pause_state = "running"
        self.window.runner.replaying = True
        self.marker_line("1", 1)
        self.assertEqual(self.window._pause_state, "paused")
        MainWindow._on_runner_line(self.window, f"OSCAR_RESUMED {self.marker.name}")
        self.assertIsNone(self.window._stop_target)
        self.window._pause_state = "stopping"
        MainWindow._on_queue_finished(self.window, True)
        self.timer.assert_not_called()
        self.dialog.assert_called_once()

    def test_mpi_binary_and_gzip_replayed_pause(self):
        write_checkpoint(self.case, "4", 2, binary=True, compressed=True)
        self.window._pause_state = "running"
        self.window.runner.replaying = True
        self.marker_line("4", 2)
        self.assertEqual(self.window._pause_state, "paused")
        self.window._pause_state = "stopping"
        MainWindow._on_queue_finished(self.window, True)
        self.timer.assert_called_once_with(0, self.window.close)
        self.dialog.assert_not_called()

    def test_invalid_marker_is_rejected_before_file_access(self):
        for label, count in (("../1", 1), (r"..\1", 1), ("1:ha", 1), ("nan", 1), ("1e999", 1),
                             ("2", -1), ("2", 0), ("2", 1025), ("2", "bad")):
            with self.subTest(label=label, count=count):
                self.marker_line(label, count)
                self.assertIsNone(self.window._stop_target)
        MainWindow._on_queue_finished(self.window, True)
        self.timer.assert_not_called()
        self.dialog.assert_called_once()

    def test_stale_header_and_truncated_compressed_file(self):
        write_checkpoint(self.case, "5", binary=True)
        target = memory_target(self.marker, ["OSCAR_MEMORY_PAUSED", self.marker.name, "5", "1"])
        check_stop(target)
        path = self.case / "5/ha"
        path.write_bytes(path.read_bytes().replace(b'location "5"', b'location "4"'))
        with self.assertRaisesRegex(ValueError, "location"):
            check_stop(target)
        path.unlink()
        path.with_suffix(".gz").write_bytes(b"\x1f\x8b")
        with self.assertRaisesRegex(ValueError, "5/ha"):
            check_stop(target)

    def test_regular_completion_skips_checkpoint_check(self):
        self.window._pause_state = "running"
        MainWindow._on_queue_finished(self.window, True)
        self.dialog.assert_not_called()
        self.timer.assert_not_called()

    def test_truncated_after_readable_prefix_is_rejected(self):
        write_checkpoint(self.case, "7")
        path = self.case / "7/ha"
        path.write_bytes(path.read_bytes().split(b"boundaryField")[0] + b" " * 16384)
        self.marker_line("7", 1)
        MainWindow._on_queue_finished(self.window, True)
        self.timer.assert_not_called()
        self.assertIn("end marker", self.dialog.call_args.args[2])

    def test_truncated_gzip_trailer_is_rejected_after_large_body(self):
        write_checkpoint(self.case, "8", compressed=True)
        path = self.case / "8/U.gz"
        body = gzip.decompress(path.read_bytes()).replace(b"boundaryField", b" " * 300000 + b"boundaryField")
        path.write_bytes(gzip.compress(body)[:-4])
        self.marker_line("8", 1)
        MainWindow._on_queue_finished(self.window, True)
        self.timer.assert_not_called()
        self.assertIn("8/U", self.dialog.call_args.args[2])

    def test_velocity_cannot_be_a_scalar(self):
        write_checkpoint(self.case, "9")
        path = self.case / "9/U"
        path.write_bytes(path.read_bytes().replace(b"(1 0 0)", b"1"))
        self.marker_line("9", 1)
        MainWindow._on_queue_finished(self.window, True)
        self.timer.assert_not_called()
        self.assertIn("vector", self.dialog.call_args.args[2])
