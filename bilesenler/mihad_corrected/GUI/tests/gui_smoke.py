"""Drive the GUI headlessly: new case -> box mesh -> setup -> init -> calculate -> contours."""
import os, sys, time, shutil
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("FOAMSTUDIO_WINE", "1")
os.environ.setdefault("QT_API", "pyside6")
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer
app = QApplication(sys.argv)
app.setStyle("Fusion")
from foamstudio.ui.theme import QSS
app.setStyleSheet(QSS)
from foamstudio.config import Settings
from foamstudio.core.foamenv import FoamInstallation
from foamstudio.ui.mainwindow import MainWindow
from foamstudio.core.runner import FoamJob

OUT = Path(os.environ.get("SHOTS", "/tmp/shots")); OUT.mkdir(exist_ok=True)
inst = FoamInstallation.detect(os.environ.get("FOAM_ROOT") or Path(__file__).resolve().parents[2] / "openfoam")
s = Settings()
w = MainWindow(s, inst)
w.resize(1600, 960)
w.show()

def pump(sec=0.5):
    t = time.time()
    while time.time() - t < sec:
        app.processEvents(); time.sleep(0.01)

def wait_idle(timeout=300):
    t = time.time()
    while (w.runner.busy or (w.graphics._thread and w.graphics._thread.isRunning())) and time.time() - t < timeout:
        app.processEvents(); time.sleep(0.02)
    pump(1.0)

def shot(name):
    pump(0.5)
    w.grab().save(str(OUT / f"{name}.png"))
    print("shot", name)

scenario = sys.argv[1] if len(sys.argv) > 1 else "channel"
case = Path(f"/tmp/fs_gui/{scenario}")
shutil.rmtree(case, ignore_errors=True)
case.mkdir(parents=True)
shot("00_empty")
w.new_case(str(case))
pump()
# box mesh (bypass dialog)
wr = w.writer()
wr.write_minimal_controldict()
if scenario == "channel":
    wr.write_block_mesh((0,0,0), (0.5,0.05,0.01), (100,25,1),
        {"xmin":("inlet","patch"),"xmax":("outlet","patch"),"ymin":("heated-wall","wall"),
         "ymax":("top-wall","wall"),"zmin":("a","wall"),"zmax":("b","wall")}, two_d=True,
        grading=(1, 1, 1))
else:
    wr.write_block_mesh((0,0,0), (0.3,0.05,0.05), (60,12,12),
        {"xmin":("inlet","patch"),"xmax":("outlet","patch"),"ymin":("bottom","wall"),
         "ymax":("top","wall"),"zmin":("side-1","symmetry"),"zmax":("side-2","wall")}, two_d=False)
w.runner.submit(FoamJob("blockMesh", [], log_name="log.blockMesh",
                        on_done=lambda c: w.after_mesh_read({}, display=True, announce=True)))
wait_idle()
shot("01_mesh")
m = w.model
# physics: energy on, SST, inlet velocity, heated wall
m.models.energy = True
m.models.viscous.model = "k-omega"
w.solver_family_changed("simpleFoam")
for b in m.boundaries:
    if b.name == "inlet": b.vel_mag = 2.0; b.temperature = 300; b.turb_spec = "intensity-hydraulic-diameter"; b.hydraulic_diameter = 0.1
    if b.name in ("heated-wall", "bottom"): b.thermal_condition = "heat-flux"; b.heat_flux = 2000
m.init.velocity = [2.0, 0, 0]; m.init.temperature = 300
from foamstudio.core.model import ReportDefinition
m.reports = [ReportDefinition("outlet-temp", "surface", "mass-weighted-average", "T", ["outlet"]),
             ReportDefinition("mdot", "surface", "mass-flow-rate", "phi", ["inlet", "outlet"])]
m.run.iterations = 60
m.run.autosave_every = 50
w.set_dirty(); w.refresh_all()
w.show_page("boundaries")
shot("02_bc_page")
w.show_page("general")
w.initialize()
wait_idle()
w.calculate()
wait_idle(600)
shot("03_after_run_residuals")
# contours of temperature
surf = "interior" if scenario == "channel" else "heated-wall"
w.graphics.show_contours(key="temperature", surfaces=[surf] if scenario=="channel" else ["bottom","side-2","outlet"], levels=20)
w.gtabs.setCurrentWidget(w.graphics)
shot("04_contours_T")
w.graphics.show_vectors(surfaces=[surf] if scenario=="channel" else ["outlet"], skip=3)
shot("05_vectors")
# reports
print(w._surface_integrals(dict(report="mass-flow-rate", label="Mass Flow Rate", key=None, qlabel="", surfaces=["inlet","outlet"])))
print(w._fluxes(dict(option="heat-transfer", surfaces=[b.name for b in m.boundaries if b.zone_type!="empty"])))
w.show_page("run-calculation")
shot("06_run_page")
w.gtabs.setCurrentWidget(w.residual_plot)
shot("07_residuals")
for i, name in enumerate(w.report_plots):
    w.gtabs.setCurrentWidget(w.report_plots[name]); shot(f"08_report_{i}")
print("CONSOLE TAIL:")
print("\n".join(w.console.text.toPlainText().splitlines()[-45:]))
w.dirty = False
w.close()
