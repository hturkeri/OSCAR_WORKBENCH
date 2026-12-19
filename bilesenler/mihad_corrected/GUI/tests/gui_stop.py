import os, sys, time, shutil
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("FOAMSTUDIO_WINE", "1")
from PySide6.QtWidgets import QApplication, QMessageBox
from PySide6.QtCore import QTimer
app = QApplication(sys.argv)
from foamstudio.config import Settings
from foamstudio.core.foamenv import FoamInstallation
from foamstudio.ui.mainwindow import MainWindow
from foamstudio.core.runner import FoamJob
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
inst = FoamInstallation.detect(os.environ.get("FOAM_ROOT") or Path(__file__).resolve().parents[2] / "openfoam")
w = MainWindow(Settings(), inst); w.show()
def wait_idle(timeout=400):
    t=time.time()
    while (w.runner.busy or (w.graphics._thread and w.graphics._thread.isRunning())) and time.time()-t<timeout:
        app.processEvents(); time.sleep(0.02)
case = Path("/tmp/fs_gui/stop"); shutil.rmtree(case, ignore_errors=True); case.mkdir(parents=True)
w.new_case(str(case))
wr = w.writer(); wr.write_block_mesh((0,0,0),(1,0.1,0.01),(40,10,1),{"xmin":("inlet","patch"),"xmax":("outlet","patch")}, two_d=True)
w.runner.submit(FoamJob("blockMesh", [], log_name="log.blockMesh", on_done=lambda c: w.after_mesh_read({}, display=False)))
wait_idle()
m = w.model
m.models.viscous.model = "laminar"; m.run.iterations = 100000; m.residuals.check_convergence = False; m.run.autosave_every = 100000
w.set_dirty(); w.initialize(); wait_idle()
t0 = [None]
def stopper():
    if w.parser and w.parser.iteration >= int(sys.argv[1]) and not w._stop_requested:
        t0[0] = time.time(); w.stop_calculation(); print("stop requested at it", w.parser.iteration)
    elif w.runner.busy:
        QTimer.singleShot(20, stopper)
w.calculate(); QTimer.singleShot(100, stopper); wait_idle(170)
print("stopped after %.1fs, iteration %d" % (time.time()-t0[0], w.model.iteration_count), "busy:", w.runner.busy)
print([d for d in os.listdir(case) if d[0].isdigit()])
if w.runner.busy: w.runner.kill()
w.dirty=False; w.close()
