"""Check the real Mesh menu and ribbon without a graphics device."""
import sys
from pathlib import Path
import os
from unittest.mock import patch

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["POLYMESHER_NO_MCP"] = "1"
os.environ["POLYMESHER_OPEN_REVIEW20"] = "1"

from review20.src import gui
from PyQt5 import QtWidgets as W
import vtk

class Widget(W.QWidget):
    def __init__(self, viewer, parent):
        super().__init__(parent)
        self.window = vtk.vtkGenericOpenGLRenderWindow()
        self.window.SetReadyForRendering(False)
        self.interactor = vtk.vtkGenericRenderWindowInteractor()
        self.interactor.EnableRenderOff()
        self.interactor.Initialize = lambda: None
        self.interactor.SetRenderWindow(self.window)
        self.window.Render = lambda: None

    def GetRenderWindow(self):
        return self.window

app = W.QApplication([])
if "--review15" in sys.argv:
    sys.path.insert(0, str(root / "review15"))
os.environ["POLYMESHER"] = str(root / "polyMesher.exe")
import polymesher_gui as host
with patch.object(host, "_VTKWidget", Widget), patch.object(gui.ReviewDialog, "exec_", return_value=0) as opened:
    window = host.MainWindow()
    app.processEvents()
    assert opened.call_count == 1
    action = window.act["review20"]
    assert action.isEnabled()
    assert any(a.menu() and action in a.menu().actions() for a in window.menuBar().actions())
    buttons = [b for b in window.ribbon.findChildren(W.QToolButton) if b.defaultAction() is action]
    assert len(buttons) == 1
    buttons[0].click()
    assert opened.call_count == 2
    expected = Path(os.environ["POLYMESHER"])
    assert Path(window.backend) == expected
    if "--generate" in sys.argv:
        import shutil
        import tempfile
        from PyQt5 import QtCore
        with tempfile.TemporaryDirectory() as folder, patch.object(window,"workdir",return_value=folder):
            wd=Path(folder)
            shutil.copyfile(root/"review15/run/kutu.step",wd/"kutu.step")
            cfg=(root/"review15/run/box.cfg").read_text(encoding="ascii")
            (wd/"mesh.cfg").write_text(cfg+"\ntetThreads 1\nthreads 2\n",encoding="ascii")
            loop=QtCore.QEventLoop()
            outcome=[]
            def finish(ok, output):
                outcome.append((ok,output))
                loop.quit()
            window.run_backend(["mesh.cfg"],finish,"STEP")
            timer=QtCore.QTimer()
            timer.setSingleShot(True)
            timer.timeout.connect(loop.quit)
            timer.start(45000)
            if not outcome:
                loop.exec_()
            timer.stop()
            assert outcome, "generation timeout"
            ok,log=outcome[0]
            assert ok and "RESULT: mesh valid" in log,log[-500:]
            case=wd/"boxCase"
            assert (case/"constant/polyMesh/faces").is_file()
            if "--review15" in sys.argv:
                report=host.gate_view.validate(window,str(case),generated=True)
                assert report["status"]=="PASS",report
                assert report["sha256"]==host.pm_gate.digest(case/"constant/polyMesh")
            print("PASS Qt STEP ->",expected.name,"-> OpenFOAM")
    print("PASS", host.__file__, window.backend, action.text())

