"""Fluent mesh import, hybrid init, transient run + interrupt, patch, dialogs screenshots."""
import os, sys, time, shutil
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("FOAMSTUDIO_WINE", "1")
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox, QInputDialog, QDialog
from PySide6.QtCore import QTimer
app = QApplication(sys.argv); app.setStyle("Fusion")
from foamstudio.ui.theme import QSS; app.setStyleSheet(QSS)
from foamstudio.config import Settings
from foamstudio.core.foamenv import FoamInstallation
from foamstudio.ui.mainwindow import MainWindow
OUT = Path("/tmp/shots2"); OUT.mkdir(exist_ok=True)
inst = FoamInstallation.detect(os.environ.get("FOAM_ROOT") or Path(__file__).resolve().parents[2] / "openfoam")
w = MainWindow(Settings(), inst); w.resize(1600, 960); w.show()
def pump(sec=0.5):
    t=time.time()
    while time.time()-t<sec: app.processEvents(); time.sleep(0.01)
def wait_idle(timeout=400):
    t=time.time()
    while (w.runner.busy or (w.graphics._thread and w.graphics._thread.isRunning())) and time.time()-t<timeout:
        app.processEvents(); time.sleep(0.02)
    pump(1)
def shot(name, widget=None):
    pump(0.4); (widget or w).grab().save(str(OUT/f"{name}.png")); print("shot", name)
# auto-answer dialogs
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
QMessageBox.warning = staticmethod(lambda *a, **k: print("WARNING:", a[2] if len(a)>2 else a))
QMessageBox.critical = staticmethod(lambda *a, **k: print("CRITICAL:", a[2] if len(a)>2 else a))
QMessageBox.information = staticmethod(lambda *a, **k: print("INFO:", a[2] if len(a)>2 else a))

case = Path("/tmp/fs_gui/fluentimport"); shutil.rmtree(case, ignore_errors=True); case.mkdir(parents=True)
w.new_case(str(case))
QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: ("/tmp/test_fluent.msh", ""))
w.import_mesh("fluent"); wait_idle()
print("BCs:", [(b.name, b.zone_type, b.mesh_type) for b in w.model.boundaries])
shot("10_fluent_import")
m = w.model
m.general.time = "transient"; w.solver_family_changed("simpleFoam")
m.models.viscous.model = "laminar"
m.methods.p_v_coupling = "PISO"
m.run.time_step = 0.002; m.run.n_time_steps = 40
m.init.method = "hybrid"
for b in m.boundaries:
    if b.name == "inlet": b.vel_mag = 0.05
w.set_dirty(); w.refresh_all()
w.initialize(); wait_idle()
print("after hybrid init: files in 0:", sorted(os.listdir(case/"0")))
# transient run, interrupt after ~12 time steps
def stopper():
    if w.parser and w.parser.iteration >= 12 and not w._stop_requested:
        w.stop_calculation()
    elif w.runner.busy:
        QTimer.singleShot(50, stopper)
w.calculate(); QTimer.singleShot(200, stopper); wait_idle(600)
print("time dirs:", sorted([d for d in os.listdir(case) if d.replace('.','',1).isdigit()], key=float))
print("iteration_count:", m.iteration_count)
shot("11_transient_stopped")
# continue (another 5 steps)
m.run.n_time_steps = 5
w.calculate(); wait_idle(600)
print("time dirs after continue:", sorted([d for d in os.listdir(case) if d.replace('.','',1).isdigit()], key=float))
# patch U region
from foamstudio.ui.dialogs.results_dialogs import PatchDialog
orig_exec = PatchDialog.exec
def fake_exec(self):
    self.var.setCurrentRow(1); self.vval.setValue((0.2, 0, 0)); return True
PatchDialog.exec = fake_exec
w.dlg_patch(); wait_idle()
PatchDialog.exec = orig_exec
w.graphics.show_contours(key="velocity-magnitude", surfaces=["bottom", "side-1", "outlet"], levels=16)
shot("12_patched_contours")
# --- dialogs ---
from foamstudio.ui.dialogs.setup_dialogs import ViscousDialog, BoundaryDialog, MaterialDialog
from foamstudio.ui.dialogs.results_dialogs import ContoursDialog, ReportDefDialog, ResidualDialog
from foamstudio.ui.dialogs.misc_dialogs import LauncherDialog, CasePreviewDialog
from foamstudio.core.model import BoundaryCondition, ReportDefinition
m.models.energy = True; m.models.viscous.model = "k-omega"
d = ViscousDialog(m.models.viscous, True, w); d.show(); shot("20_viscous", d); d.close()
bc = BoundaryCondition("inlet", "velocity-inlet"); bc.turb_spec = "intensity-hydraulic-diameter"
d = BoundaryDialog(bc, True, m.models.viscous, w); d.show(); shot("21_bc_inlet", d)
d.tabs.setCurrentIndex(1); shot("22_bc_inlet_thermal", d); d.close()
bw = BoundaryCondition("bottom", "wall"); bw.thermal_condition = "convection"
d = BoundaryDialog(bw, True, m.models.viscous, w); d.show(); d.tabs.setCurrentIndex(1); shot("23_bc_wall_thermal", d); d.close()
d = MaterialDialog(m.fluid, True, ["air"], w); d.show(); shot("24_material", d); d.close()
w.reload_graphics(); wait_idle()
d = ContoursDialog(w.graphics.data.fields, w.graphics.surface_names(), {}, w.graphics.global_range, w); d.show(); shot("25_contours_dlg", d); d.close()
d = ReportDefDialog(ReportDefinition("report-def-1","surface","area-weighted-average","p"), ["inlet","outlet","bottom"], ["bottom"], [], w); d.show(); shot("26_reportdef", d); d.close()
d = ResidualDialog(m.residuals, w.residual_equations(), w); d.show(); shot("27_residuals_dlg", d); d.close()
d = LauncherDialog(Settings(), inst, w); d.show(); shot("28_launcher", d); d.close()
w.show_page("methods"); shot("29_methods_page")
w.show_page("initialization"); shot("30_init_page")
w.show_page("run-calculation"); shot("31_run_page")
print("CONSOLE TAIL:"); print("\n".join(w.console.text.toPlainText().splitlines()[-25:]))
w.dirty=False; w.close()
