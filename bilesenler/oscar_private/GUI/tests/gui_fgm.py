"""GUI scenario: FGM generation from the Species dialog, reacting + spray runs, screenshots.

FOAMSTUDIO_WINE=1 FOAM_ROOT=<OpenFOAM-v2412-FGM package> xvfb-run -a python tests/gui_fgm.py
Optional FGM_PDF_SPRAY=<existing CH3OH-air PDF table folder> (import test).
"""
import os
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("FOAMSTUDIO_WINE", "1")
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox  # noqa: E402
app = QApplication(sys.argv)
app.setStyle("Fusion")
from foamstudio.ui.theme import QSS  # noqa: E402
app.setStyleSheet(QSS)
from foamstudio.config import Settings  # noqa: E402
from foamstudio.core.foamenv import FoamInstallation  # noqa: E402
from foamstudio.core.model import Injection  # noqa: E402
from foamstudio.core.runner import FoamJob  # noqa: E402
from foamstudio.ui.mainwindow import MainWindow  # noqa: E402

OUT = Path(os.environ.get("SHOTS", "/tmp/shots_fgm"))
OUT.mkdir(exist_ok=True)
inst = FoamInstallation.detect(os.environ.get("FOAM_ROOT", ""))   # elle çalıştırılan betik: FOAM_ROOT verilmeli
s = Settings()
s.set("fgm_python", sys.executable)
s.set("fgm_engine", "")
w = MainWindow(s, inst)
w.resize(1600, 960)
w.show()
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
QMessageBox.warning = staticmethod(lambda *a, **k: print("WARNING:", a[2] if len(a) > 2 else a))
QMessageBox.critical = staticmethod(lambda *a, **k: print("CRITICAL:", a[2] if len(a) > 2 else a))
QMessageBox.information = staticmethod(lambda *a, **k: print("INFO:", a[2] if len(a) > 2 else a))


def pump(sec=0.5):
    t = time.time()
    while time.time() - t < sec:
        app.processEvents()
        time.sleep(0.01)


def wait_idle(timeout=900):
    t = time.time()
    while (w.runner.busy or (w.graphics._thread and w.graphics._thread.isRunning())) and \
            time.time() - t < timeout:
        app.processEvents()
        time.sleep(0.02)
    pump(1.0)


def shot(name, widget=None):
    pump(0.5)
    (widget or w).grab().save(str(OUT / f"{name}.png"))
    print("shot", name)


case = Path("/tmp/fs_gui/fgm_channel")
shutil.rmtree(case, ignore_errors=True)
case.mkdir(parents=True)
w.new_case(str(case))
pump()
wr = w.writer()
wr.write_minimal_controldict()
wr.write_block_mesh((0, 0, 0), (0.1, 0.01, 0.001), (60, 12, 1),
                    {"xmin": ("inlet", "patch"), "xmax": ("outlet", "patch"),
                     "ymin": ("wall-bottom", "wall"), "ymax": ("wall-top", "wall"),
                     "zmin": ("a", "wall"), "zmax": ("b", "wall")}, two_d=True)
w.runner.submit(FoamJob("blockMesh", [], log_name="log.blockMesh",
                        on_done=lambda c: w.after_mesh_read()))
wait_idle()
print("BCs:", [(b.name, b.zone_type) for b in w.model.boundaries])

# ---- Species dialog: FGM generation --------------------------------------
w.edit_model("species")
pump(1)
d = w._species_dlg
d.r_pp.setChecked(True)
d.zc.setValue(5)
d.cc.setValue(21)
d.dn.setValue(5)
d.tout.setValue(60)
d.cpu.setValue(2)
d.width.setValue(0.03)
d.slope.setValue(0.15)
d.curve.setValue(0.25)
d.prog.setText("CO2:1,H2O:1,CO:1")
d.mc.setValue(11)
d.segs.setText("0,0.01,0.1,0.5,1")
for i, n in enumerate(("chem", "flamelet", "table", "premix", "props")):
    d.tabs.setCurrentIndex(i)
    shot(f"01_species_{i}_{n}", d)
d.tabs.setCurrentIndex(1)
t0 = time.time()
d._calc("both")
pump(1)
shot("02_fgm_running")
wait_idle()
print(f"FGM + PDF generation: {time.time() - t0:.0f} s; fgmTable:",
      (case / "constant/fgmTable").is_file())
d.refresh_properties()
d.tabs.setCurrentIndex(4)
shot("03_species_props_after", d)
d._ok()
pump()
w.fgm_display("fgm")
pump(1)
for tl in app.topLevelWidgets():
    if tl.windowTitle().startswith("FGM Manifold") and tl.isVisible():
        shot("04_display_fgm", tl)
        tl.close()
w.fgm_display("pdf")
pump(1)
for tl in app.topLevelWidgets():
    if tl.windowTitle().startswith("FGM PDF") and tl.isVisible():
        shot("05_display_pdf", tl)
        tl.close()

# ---- boundary conditions / initialization: transient reacting ----------
m = w.model
m.general.time = "transient"
m.models.viscous.model = "laminar"
for b in m.boundaries:
    if b.name == "inlet":
        b.vel_mag = 2.0
        b.temperature = 300.0
        b.mixture_fraction = 0.04
        b.progress = 0.0
    if b.name == "outlet":
        b.temperature = 1800.0
        b.mixture_fraction = 0.04
        b.progress = 1.0
m.init.velocity = [2.0, 0, 0]
m.init.temperature = 1800.0
m.init.mixture_fraction = 0.04
m.init.progress = 1.0
m.run.time_step = 2e-6
m.run.n_time_steps = 10
m.run.max_iter_per_step = 3
m.methods.p_v_coupling = "PIMPLE"
w.solver_family_changed("simpleFoam")
w.set_dirty()
w.refresh_all()
print("solver:", w.writer().solver)
w.show_page("general")
shot("06_general_fgm")
w.show_page("models")
shot("07_models_page")
w.show_page("initialization")
shot("08_init_page")
from foamstudio.ui.dialogs.setup_dialogs import BoundaryDialog  # noqa: E402
bd = BoundaryDialog(m.boundary("inlet"), True, m.models.viscous, w, fgm=True, table=w.fgm_table())
bd.tabs.setCurrentIndex(2)
bd.show()
shot("09_inlet_species_tab", bd)
bd.close()
for lv, t in w.writer().check():
    print("check:", lv, t)
w.initialize()
wait_idle()
w.calculate()
wait_idle()
print("reacting run iterations:", m.iteration_count, "times:",
      sorted(p.name for p in case.iterdir() if p.name[0].isdigit()))
w.reload_graphics()
wait_idle()
flds = set()
if w.graphics.data is not None:
    try:
        flds = set(w.graphics.data.fields)
    except Exception:  # noqa: BLE001
        pass
print("fields loaded (sample):", sorted(f for f in flds if f in ("Zmean", "C", "ha", "T",
                                                                 "cNorm", "fgm_Y_CO2")))
w.gtabs.setCurrentWidget(w.residual_plot)
shot("10_residuals_reacting")
from foamstudio.core.postfields import categories  # noqa: E402
print("contour categories:", {k: len(v) for k, v in categories(flds).items()})
w.gtabs.setCurrentWidget(w.graphics)
w.graphics.show_contours("temperature", ["interior"])
shot("11_contour_T")
w.graphics.show_contours("species:fgm_Y_CO2", ["interior"])
shot("11b_contour_CO2")
w.graphics.show_contours("fmean", ["interior"])
shot("11c_contour_fmean")

# ---- spray: import a CH3OH-air table, steady simpleSprayFGMFOAM ----------
spray_pdf = os.environ.get("FGM_PDF_SPRAY", "/tmp/fgmtest/meoh_pdf")
if Path(spray_pdf, "table.npz").is_file():
    QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: spray_pdf)
    w.fgm_calculate("import")
    wait_idle()
    m.general.time = "steady"
    m.models.viscous.model = "k-epsilon"
    for b in m.boundaries:
        if b.is_inlet:
            b.temperature, b.mixture_fraction, b.progress, b.vel_mag = 600.0, 0.0, 0.0, 10.0
        if b.is_outlet:
            b.temperature, b.mixture_fraction, b.progress = 600.0, 0.0, 0.0
    m.init.temperature, m.init.mixture_fraction, m.init.progress = 600.0, 0.0, 0.0
    m.init.velocity = [10.0, 0, 0]
    m.models.dpm.enabled = True
    m.models.dpm.injections = [Injection("injection-0", material="CH3OH",
                                         position=[0.002, 0.005, 0.0005], direction=[1, 0, 0],
                                         velocity=10, mass_flow=1e-7, diameter=2e-5,
                                         outer_angle=3, parcels=20)]
    m.run.iterations = 8
    w.solver_family_changed("reactingFGMFoam")
    w.set_dirty()
    w.refresh_all()
    from foamstudio.ui.dialogs.fgm_dialogs import (DiscretePhaseDialog, InjectionDialog,  # noqa
                                                   SparkIgnitionDialog)
    dd = DiscretePhaseDialog(m.models.dpm, w, w)
    dd.show()
    shot("12_dpm_dialog", dd)
    dd.close()
    idlg = InjectionDialog(m.models.dpm.injections[0], ["CH3OH", "C7H16"], w)
    idlg.show()
    shot("13_injection_dialog", idlg)
    idlg.close()
    sd = SparkIgnitionDialog(m.models.ignition, w)
    sd.show()
    shot("14_spark_dialog", sd)
    sd.close()
    print("spray solver:", w.writer().solver)
    for lv, t in w.writer().check():
        print("check:", lv, t)
    w.initialize()
    wait_idle()
    w.calculate()
    wait_idle()
    log = (case / "log.simpleSprayFGMFOAM")
    txt = log.read_text() if log.exists() else ""
    print("spray run: parcels added lines:", txt.count("parcels added"), "End:" ,
          txt.rstrip().endswith("End"))
    shot("15_after_spray")
print("DONE")
