import os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("FOAMSTUDIO_WINE", "1")
from PySide6.QtWidgets import QApplication, QMessageBox
app = QApplication(sys.argv)
from foamstudio.ui.theme import QSS; app.setStyleSheet(QSS)
from foamstudio.config import Settings
from foamstudio.core.foamenv import FoamInstallation
from foamstudio.ui.mainwindow import MainWindow
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
w = MainWindow(Settings(), FoamInstallation.detect(os.environ.get("FOAM_ROOT") or Path(__file__).resolve().parents[2] / "openfoam")); w.resize(1600, 960); w.show()
def wait_idle(timeout=400):
    t=time.time()
    while (w.runner.busy or (w.graphics._thread and w.graphics._thread.isRunning())) and time.time()-t<timeout:
        app.processEvents(); time.sleep(0.02)
    t=time.time()
    while time.time()-t<1: app.processEvents(); time.sleep(0.02)
w.open_case(Path("/tmp/fs_gui/channel")); wait_idle()
print("reopened: iterations", w.model.iteration_count, "residual points", len(w.residual_history), "solver", w.writer().solver)
# change BC (inlet velocity) and continue 20 iterations
b = w.model.boundary("inlet"); b.vel_mag = 3.0; w.set_dirty()
w.model.run.iterations = 20
w.calculate(); wait_idle(600)
print("after continue: iterations", w.model.iteration_count)
import re
txt = Path("/tmp/fs_gui/channel/80/U").read_text()
m = re.search(r"inlet\s*\{[^}]*\}", txt); print(m.group(0) if m else "no inlet entry")
w.graphics.show_contours(key="velocity-magnitude", surfaces=["interior"], levels=20)
w.gtabs.setCurrentWidget(w.graphics); wait_idle()
w.grab().save("/tmp/shots/40_reopen_continue.png")
print("\n".join(w.console.text.toPlainText().splitlines()[-8:]))
w.dirty=False; w.close()
