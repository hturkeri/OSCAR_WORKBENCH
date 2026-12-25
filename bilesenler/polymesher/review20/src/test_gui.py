"""Run with the GUI Python. Set REVIEW20_FULL_TEST=1 for the 7.37M-cell case."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch, Mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["POLYMESHER_NO_MCP"] = "1"
from PyQt5 import QtCore as C, QtWidgets as W
from review20.src import gui, preview
import numpy as np
import vtk

class TestCanvas(W.QWidget):
    """No GPU or visible native window needed for testing the geometry and VTK scene."""
    def __init__(self, parent):
        super().__init__(parent)
        self.window = Mock()
    def GetRenderWindow(self):
        return self.window
    def SetInteractorStyle(self, _style):
        pass
    def Initialize(self):
        pass
    def Finalize(self):
        self.window.Finalize()

class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = W.QApplication.instance() or W.QApplication([])

    def wait(self, dlg):
        timer = C.QElapsedTimer()
        timer.start()
        while dlg.job is not None and timer.elapsed() < 180000:
            self.app.processEvents()
            C.QThread.msleep(10)
        self.assertIsNone(dlg.job)

    def test_bad_source(self):
        with tempfile.TemporaryDirectory() as t:
            dlg = gui.ReviewDialog()
            dlg.source.setText(t)
            dlg.start()
            self.assertFalse(dlg.close_btn.isEnabled())
            self.wait(dlg)
            self.assertIsNone(dlg.result)
            self.assertIn("Review19", dlg.status.text())
            self.assertFalse(dlg.save.isEnabled())
            self.assertTrue(dlg.build.isEnabled())
            self.assertEqual(list(Path(t).iterdir()), [])
            dlg.reject()

    def test_save_checks(self):
        with tempfile.TemporaryDirectory() as t:
            with patch.object(gui.shutil, "disk_usage") as space:
                space.return_value.free = 200000000
                with self.assertRaisesRegex(ValueError, "2 GB"):
                    gui.output_path(t)
                space.return_value.free = 3000000000
                out = gui.output_path(t)
                out.mkdir()
                with self.assertRaisesRegex(ValueError, "zaten var"):
                    gui.output_path(t)

    def test_small_export(self):
        replay = gui.replay20
        mesh = dict(points=np.eye(3), offsets=np.array([0, 3], dtype=np.int32),
                    conn=np.arange(3, dtype=np.int32), owner=np.array([0], dtype=np.int32),
                    neighbour=np.array([], dtype=np.int32), patches=[dict(startFace=0)])
        raw = b"wall { startFace 1; }"
        sha = replay.signature(replay.chunks(mesh, raw))
        with tempfile.TemporaryDirectory() as t, patch.object(replay, "data", Path(t)):
            root = Path(t)
            (root / "after.json").write_text(json.dumps(dict(sha256=sha)))
            (root / "change.json").write_text("{}")
            (root / "targets.csv").write_text("cell")
            dest = root / "sonuc20"
            task = gui.Worker(root, {}, (mesh, raw, sha), dest)
            task.run()
            self.assertIsNone(task.error)
            case = dest / "diagnostic"
            self.assertEqual(replay.digest(case / "constant/polyMesh"), sha)
            self.assertTrue((case / "system/controlDict").is_file())
            with self.assertRaisesRegex(ValueError, "Destination must be new"):
                replay.write_verified(root, dest, (mesh, raw, sha))

    def test_render_coordinates(self):
        mesh = dict(points=np.eye(3), offsets=np.array([0,3]), conn=np.array([1,0,2]))
        obj = gui.polydata(preview.surface(mesh, [0]))
        self.assertEqual(obj.GetNumberOfCells(), 1)
        self.assertEqual(obj.GetPoint(1), (0.,1000.,0.))
        np.testing.assert_array_equal(mesh["points"], np.eye(3))

    @unittest.skipUnless(os.environ.get("REVIEW20_FULL_TEST") == "1", "full replay opt-in")
    def test_real_replay(self):
        with patch.object(gui, "QVTKRenderWindowInteractor", TestCanvas):
            dlg = gui.ReviewDialog()
            dlg.build.click()
            self.wait(dlg)
            self.assertTrue(dlg.save.isEnabled(), dlg.status.text())
            self.assertEqual(dlg.result[2], dlg.digest)
            self.assertEqual(len(dlg.incident), 1681)
            self.assertEqual(len(dlg.actors), 3, dlg.status.text())
            self.assertEqual(dlg.actors[0].GetMapper().GetInput().GetNumberOfCells(), 267851)
            dlg.filters[0].click()
            self.assertFalse(dlg.actors[0].GetVisibility())
            dlg.table.setCurrentCell(0,0)
            self.assertIsNotNone(dlg.selected)
            self.assertFalse(any(a.GetVisibility() for a in dlg.actors))
            self.assertFalse(dlg.filters[1].isEnabled())
            self.assertIn(str(dlg.order[0]), dlg.detail.text())
            dlg.reset.click()
            self.assertIsNone(dlg.selected)
            self.assertTrue(dlg.filters[1].isEnabled())
            self.assertEqual([a.GetVisibility() for a in dlg.actors], [0, 1, 1])
            with tempfile.TemporaryDirectory() as folder, patch.object(gui.shutil, "disk_usage") as space:
                space.return_value.free = 50000000
                dlg.start_save(folder)
                self.assertIn("2 GB", dlg.status.text())
                self.assertFalse((Path(folder) / "sonuc20").exists())
            dlg.reject()
            self.assertIsNone(dlg.result)

if __name__ == "__main__":
    unittest.main(verbosity=2)

