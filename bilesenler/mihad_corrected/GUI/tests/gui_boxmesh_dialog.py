"""Real click path: Generate Box Mesh dialog -> blockMesh -> mesh displayed."""
import os, sys, time, shutil
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("FOAMSTUDIO_WINE", "1")
from PySide6.QtWidgets import QApplication, QMessageBox
from PySide6.QtCore import QTimer, Qt
from PySide6.QtTest import QTest
app = QApplication(sys.argv)
from foamstudio.config import Settings
from foamstudio.core.foamenv import FoamInstallation
from foamstudio.ui.mainwindow import MainWindow
from foamstudio.ui.dialogs.setup_dialogs import BoxMeshDialog
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
w = MainWindow(Settings(), FoamInstallation.detect(os.environ.get("FOAM_ROOT") or Path(__file__).resolve().parents[2] / "openfoam")); w.show()
case = Path("/tmp/fs_gui/boxdlg"); shutil.rmtree(case, ignore_errors=True); case.mkdir(parents=True)
w.new_case(str(case))
def click_generate():
    for d in QApplication.topLevelWidgets():
        if isinstance(d, BoxMeshDialog) and d.isVisible():
            QTest.mouseClick(d.btns["Generate"], Qt.LeftButton); return
    QTimer.singleShot(100, click_generate)
QTimer.singleShot(300, click_generate)
w.generate_box_mesh()            # modal dialog; the timer clicks "Generate"
t = time.time()
while (w.runner.busy or w.mesh_info is None or (w.graphics._thread and w.graphics._thread.isRunning())) and time.time() - t < 120:
    app.processEvents(); time.sleep(0.02)
print("mesh cells:", w.mesh_info.n_cells if w.mesh_info else None,
      "patches:", [b.name for b in w.model.boundaries])
print("\n".join(w.console.text.toPlainText().splitlines()[-12:]))
w.dirty = False; w.close()
