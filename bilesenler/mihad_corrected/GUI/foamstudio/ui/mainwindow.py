"""FoamStudio main window - ribbon, outline view, task pages, graphics and console."""
from __future__ import annotations

import json
import math
import dataclasses
import os
import re
import shutil
import tempfile
import time
from collections import deque
from uuid import uuid4
from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt, QTimer, QProcess, QUrl
from PySide6.QtGui import QAction, QKeySequence, QDesktopServices
from PySide6.QtWidgets import (QMainWindow, QWidget, QSplitter, QStackedWidget, QTabWidget,
                               QVBoxLayout, QLabel, QFileDialog, QMessageBox, QMenu,
                               QInputDialog, QCheckBox, QApplication, QStatusBar)

from .. import __version__, APP_TITLE
from ..core import polymesh
from ..core.casewriter import CaseWriter, STOP_FILE
from ..core.decomposition import transfer_environment
from ..core.meshreplace import install_mesh, result_paths
from ..core.dictio import set_entry_in_file, foam_file
from ..core.fluentmsh import scan_fluent_mesh, boundary_types_from_fluent, copy_through_tgrid
from ..core.foamenv import FoamInstallation, to_native_path, find_paraview
from ..core.integrals import (surface_report, volume_report, mesh_statistics, fluent_table,
                              SURFACE_REPORTS, VOLUME_REPORTS)
from ..core.logparse import SolverLogParser, ordered_labels, table_header, table_row
from ..core.model import (CaseModel, BoundaryCondition, CellZone, Material, ReportDefinition,
                          PROJECT_FILE, guess_zone_type)
from ..core.postfields import PostContext, compute, quantity
from ..core.runner import FoamRunner, FoamJob
from ..core.stopcheck import check_before_close, check_stop, memory_target
from .console import Console
from .graphics import CaseData, GraphicsView
from ..core.live_fields import LIVE_ALL
from .icons import icon, app_icon
from .outline import OutlineView
from .plots import ResidualPlot, ReportPlot, XYPlot
from .ribbon import Ribbon
from . import pages as P
from .dialogs.setup_dialogs import (ViscousDialog, MaterialDialog, CellZoneDialog, BoundaryDialog,
                                    OperatingDialog, ScaleDialog, TransformDialog, BoxMeshDialog)
from .dialogs.results_dialogs import (ParticlesDialog, ContoursDialog, VectorsDialog, PathlinesDialog,
                                      MeshDisplayDialog, XYPlotDialog, SurfaceDialog,
                                      IntegralsDialog, FluxesDialog, ForcesDialog,
                                      ReportDefDialog, ResidualDialog)
from .dialogs.patch_dialogs import PatchDialog
from .dialogs.misc_dialogs import PreferencesDialog, CasePreviewDialog, ABOUT, show_about
from .widgets import FluentDialog
from .fgm_actions import FGMActions
from .live_view import LiveFieldDialog, LiveFieldMonitor

RES_FILE = "foamstudio_residuals.json"
# Console lines, report plots, graphics and dialog state of the case: a reopened window
# (also after a MiHAD Workbench restart) continues where the last one stopped.
SESSION_FILE = "foamstudio_session.json"
LIVE_FRAME_FILE = "foamstudio_live.npz"     # last live field frame, shown again on reopen
SESSION_GRAPHICS = ("contour", "vector", "pathline")


def _float_or_none(name: str):
    """Time folder name -> its value when it is a time after 0, else None."""
    try:
        t = float(name)
    except ValueError:
        return None
    return t if t > 0 else None
CONSTRAINT_MESH_TYPES = {"empty": "empty", "cyclic": "cyclic", "cyclicAMI": "cyclic",
                         "cyclicACMI": "cyclic", "cyclicSlip": "cyclic", "wedge": "wedge",
                         "processor": "constraint", "processorCyclic": "constraint"}

MESH_FORMATS = [
    ("fluent-h5", "Read Fluent .msh.h5 (*.msh.h5 *.cas.h5)", None),
    ("fluent", "MSH Mesh (*.msh *.msh.gz *.cas)", None),
    ("gmsh", "Gmsh Mesh (*.msh)", "gmshToFoam"),
    ("ideas", "I-DEAS Universal (*.unv)", "ideasUnvToFoam"),
    ("ansys", "ANSYS / Mechanical (*.ans)", "ansysToFoam"),
    ("cfx4", "CFX-4 (*.geo)", "cfx4ToFoam"),
    ("star", "STAR-CD prefix (*.vrt)", "star4ToFoam"),
    ("plot3d", "Plot3D (*.xyz *.p3d)", "plot3dToFoam"),
    ("netgen", "Netgen neutral (*.mesh)", "netgenNeutralToFoam"),
    ("vtk", "VTK unstructured (*.vtk)", "vtkUnstructuredToFoam"),
    ("blockmesh", "blockMeshDict", "blockMesh"),
    ("openfoam", "MiHAD CFD case / polyMesh folder", None),
]


def _transfer_job(writer: CaseWriter, app: str, args: list[str], **kwargs) -> FoamJob:
    """Keep full DP precision during FGM partitioning and optional reordering."""
    if getattr(writer, "fgm", False):
        kwargs["env"] = transfer_environment(kwargs.get("env"))
        args = [*args, *writer.transfer_libraries()]
    return FoamJob(app, args, **kwargs)


def _designloop_target() -> str:
    """Set by the designLoop workbench when it opens this GUI for its solver settings."""
    import os
    return os.environ.get("DESIGNLOOP_SAVE_TO", "")


def _workbench_cores() -> int | None:
    """MiHAD Workbench'in geçirdiği işlemci sayısı (MIHAD_CFD_CORES, hücrenin Çalıştırma Konumu) ya da None.

    Verildiğinde vakanın çekirdek sayısı odur: GUI tercihi (solver_processes) kullanılmaz, kullanıcıya sorulmaz."""
    import os
    try:
        n = int(os.environ.get("MIHAD_CFD_CORES", "") or 0)
    except ValueError:
        return None
    return n if n > 0 else None


def _workbench_setup_case() -> bool:
    """MiHAD Workbench Kurulum vakası: çözüm hücresi kendi kopyasını ayrıştırır; burada decomposePar gereksiz."""
    import os
    return os.environ.get("MIHAD_CFD_WB_KURULUM", "") == "1"


def _is_time_name(name: str) -> bool:
    try:
        float(name)
        return True
    except ValueError:
        return False


def _signature_changes(old, new, prefix: str = "", depth: int = 3) -> list[str]:
    """Dotted names of the restart-signature entries that differ (for the Calculate message)."""
    if isinstance(old, dict) and isinstance(new, dict) and depth > 0:
        out = []
        for k in sorted(set(old) | set(new), key=str):
            out += _signature_changes(old.get(k), new.get(k), f"{prefix}{k}.", depth - 1)
        return out
    if isinstance(old, list) and isinstance(new, list) and depth > 0 and len(old) == len(new):
        out = []
        for i, (a, b) in enumerate(zip(old, new)):
            name = (a.get("name") if isinstance(a, dict) else None) or str(i)
            out += _signature_changes(a, b, f"{prefix}{name}.", depth - 1)
        return out
    return [] if old == new else [prefix.rstrip(".") or "settings"]


class MainWindow(FGMActions, QMainWindow):
    def __init__(self, settings, inst: FoamInstallation | None):
        super().__init__()
        self.settings = settings
        self.inst = inst
        self.model = CaseModel()
        self.model.run.cores = _workbench_cores() or max(1, self.settings.get("solver_processes", 1, int))
        self.case_dir: Path | None = None
        self.mesh_info: polymesh.MeshInfo | None = None
        self.patch_areas: dict[str, float] = {}
        self._patch_areas_loaded = False
        self.dirty = False
        self.bc_changed_since_run = False
        self.runner = FoamRunner(self)
        self.runner.line.connect(self._on_runner_line)
        self.runner.busy_changed.connect(self._busy_changed)
        self.runner.note.connect(self._on_runner_note)
        self.runner.watch_changed.connect(self._on_watch_changed)
        self.runner.replay_finished.connect(self._on_replay_finished)
        self.runner.queue_finished.connect(self._on_queue_finished)
        self._watch_external = False        # attached to a job of MiHAD / MCP (watch only)
        self._watch_phase = None
        self._watch_title = ""
        self._replay_tail: deque = deque(maxlen=200)
        self._job_scan = QTimer(self)       # picks up background jobs started for this case
        self._job_scan.setInterval(1500)
        self._job_scan.timeout.connect(self._scan_jobs)
        self._job_scan.start()
        self.parser: SolverLogParser | None = None
        self.solver_running = False
        self.residual_history: list[dict] = []
        self.report_plots: dict[str, ReportPlot] = {}
        self.report_values: dict[str, dict[int, dict]] = {}
        self.report_points: dict[str, list[list]] = {}     # plotted report points (session file)
        self._session_mark = None
        self._session_timer = QTimer(self)
        self._session_timer.setInterval(20000)
        self._session_timer.timeout.connect(lambda: self._save_session(only_if_changed=True))
        self._session_timer.start()
        self.fo_map: dict[str, tuple[str, str | None]] = {}
        self.dialog_state: dict[str, dict] = {}
        self._stop_requested = False
        self._pause_file: Path | None = None
        self._stop_target = None
        self._pause_state = "running"
        self._memory_pause = False
        self._live_snapshot = None
        self._paused_time: str | None = None
        self._after_solver_exit = None      # Patch while paused: runs once the solver has exited
        self._patch_resume: dict | None = None   # Resume after such a patch: the end of the paused run
        self._discard_confirmed = False     # Reset / Initialize on a paused run: asked once, before the stop
        self._live_write_timer = QTimer(self)
        self._live_write_timer.setSingleShot(True)
        self._live_write_timer.setInterval(800)
        self._live_write_timer.timeout.connect(self._live_write)
        self.setWindowIcon(app_icon())
        from .icons import apply_taskbar
        apply_taskbar(self)
        self._build_ui()
        self._update_title()
        self.refresh_all()
        self.show_page("general")
        self.console.write(f"{APP_TITLE} {__version__}")
        if inst:
            self.console.write(inst.describe())
            if not inst.parallel_available:
                self.console.write("Parallel: this MiHAD CFD build uses the serial dummy Pstream "
                                   "library - calculations run on one process.")
            if inst.fgm_available:
                self.console.write("Partially premixed combustion (FGM) and FGM spray are "
                                   "available: Physics > Models > Species / Discrete Phase.")
        else:
            self.console.warn("No MiHAD CFD installation selected (File > Preferences).")
        self.console.write("Start with File > New Case / Import Mesh, or File > Open Case.")

    # ================================================================== #
    # UI construction
    # ================================================================== #
    def _build_ui(self):
        self.resize(1600, 960)
        central = QWidget()
        v = QVBoxLayout(central)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.ribbon = Ribbon()
        v.addWidget(self.ribbon)
        self._build_ribbon()

        self.hsplit = QSplitter(Qt.Horizontal)
        self.outline = OutlineView()
        self.outline.activated.connect(self._outline_clicked)
        self.outline.edit_requested.connect(self._outline_double)
        self.hsplit.addWidget(self.outline)

        self.pages_stack = QStackedWidget()
        self.pages = {
            "general": P.GeneralPage(self), "models": P.ModelsPage(self),
            "materials": P.MaterialsPage(self), "cellzones": P.CellZonesPage(self),
            "boundaries": P.BoundariesPage(self), "reference": P.ReferencePage(self),
            "methods": P.MethodsPage(self), "controls": P.ControlsPage(self),
            "report-defs": P.ReportDefsPage(self), "monitors": P.MonitorsPage(self),
            "initialization": P.InitializationPage(self), "activities": P.ActivitiesPage(self),
            "run-calculation": P.RunPage(self), "graphics": P.GraphicsPage(self),
            "plots": P.PlotsPage(self), "reports": P.ReportsPage(self),
            "surfaces": P.SurfacesPage(self),
        }
        for pg in self.pages.values():
            self.pages_stack.addWidget(pg)
        self.pages_stack.setMinimumWidth(380)
        self.hsplit.addWidget(self.pages_stack)

        self.vsplit = QSplitter(Qt.Vertical)
        self.gtabs = QTabWidget()
        self.gtabs.setObjectName("GraphicsTabs")
        self.gtabs.setTabsClosable(True)
        self.gtabs.tabCloseRequested.connect(self._close_tab)
        self.gtabs.currentChanged.connect(self._live_tab_shown)
        self.graphics = GraphicsView()
        self.graphics.message.connect(lambda m: self.console.write(m))
        self.graphics.data_loaded.connect(self._graphics_loaded)
        self.gtabs.addTab(self.graphics, icon("display"), "Graphics")
        # Live field: contours refreshed from the running solver's memory (no result files)
        self._livefield_arm = False
        self._livefield_run = None
        # One tab per published live field ("Live T", "Live p" ...): drawn when shown, from the last frame.
        self.live_tabs: dict[str, GraphicsView] = {}
        self._live_tabs_closed: set[str] = set()
        self._live_last = None                      # (frame, draw) last received
        self._live_geom_seq = 0                     # bumped on every new live geometry
        self._live_saved = None                     # frame last written to LIVE_FRAME_FILE
        self.live_monitor = LiveFieldMonitor(self._livefield_token, self)
        self.live_monitor.frame.connect(self._livefield_frame)
        self.live_monitor.status.connect(self._livefield_status)
        self.live_monitor.start()
        self.residual_plot = ResidualPlot()
        self.gtabs.addTab(self.residual_plot, icon("residual"), "Scaled Residuals")
        self.vsplit.addWidget(self.gtabs)
        self.console = Console()
        self.console.command.connect(self.on_command)
        self.console.raw_toggle.setChecked(self.settings.get("raw_console", False, bool))
        self.vsplit.addWidget(self.console)
        self.vsplit.setSizes([640, 260])
        self.hsplit.addWidget(self.vsplit)
        self.hsplit.setSizes([245, 420, 935])
        self.hsplit.setStretchFactor(2, 1)
        v.addWidget(self.hsplit, 1)
        self.setCentralWidget(central)

        sb = QStatusBar()
        self.setStatusBar(sb)
        self.sb_foam = QLabel()
        self.sb_solver = QLabel()
        self.sb_case = QLabel()
        for w in (self.sb_solver, self.sb_foam, self.sb_case):
            w.setStyleSheet("padding: 0 8px; color:#333;")
            sb.addPermanentWidget(w)
        self._update_status()

    def _build_ribbon(self):
        rb = self.ribbon
        fm = QMenu(self)
        self.file_menu = fm
        fm.addAction(icon("new"), "New Case...", self.new_case, QKeySequence.New)
        fm.addAction(icon("open"), "Open Case...", self.open_case_dialog, QKeySequence.Open)
        self.recent_menu = fm.addMenu("Recent Cases")
        self.recent_menu.aboutToShow.connect(self._fill_recent)
        fm.addSeparator()
        im = fm.addMenu(icon("import"), "Import")
        mm = im.addMenu("Mesh")
        self.import_menu = im
        self.mesh_import_menu = mm
        for key, label, _ in MESH_FORMATS:
            mm.addAction(label, lambda k=key: self.import_mesh(k))
        fm.addAction(icon("box"), "Generate Box / Channel Mesh...", self.generate_box_mesh)
        fm.addSeparator()
        fm.addAction(icon("save"), "Write Case", self.write_case, QKeySequence.Save)
        fm.addAction(icon("save"), "Write Data", self.write_data, QKeySequence("Ctrl+Alt+S"))
        fm.addAction(icon("save"), "Write Case && Data", self.write_case_data, QKeySequence("Ctrl+Shift+S"))
        if _designloop_target():
            fm.addAction(icon("save"), "Save for designLoop", self.save_for_designloop)
        fm.addAction(icon("files"), "Preview Case Files...", self.preview_case)
        em = fm.addMenu(icon("export"), "Export")
        em.addAction(icon("paraview"), "Open in ParaView (.foam)", self.export_paraview)
        em.addAction("VTK (foamToVTK)", self.export_vtk)
        em.addAction("MSH mesh", lambda: self.run_utility(
            "foamMeshToFluent", []))
        fm.addAction(icon("picture"), "Save Picture...", self.save_picture)
        fm.addSeparator()
        fm.addAction(icon("settings"), "Preferences...", self.preferences)
        fm.addAction(icon("folder"), "Open Case Folder", self.open_case_folder)
        fm.addSeparator()
        fm.addAction("Exit", self.close)
        rb.set_file_menu(fm)

        t = rb.add_tab("Domain")
        if _designloop_target():
            g = t.add_group("designLoop")
            g.add_button("Save for designLoop", "save", self.save_for_designloop, large=True,
                         tooltip="Save the solver settings of this case for the designLoop workbench")
        g = t.add_group("Mesh")
        g.add_button("Import", "import", menu=mm, large=True)
        g.add_button("Display...", "display", self.dlg_mesh_display)
        g.add_button("Info", "info", self.mesh_info_report)
        g.add_button("Units...", "scale", lambda: QMessageBox.information(
            self, "Units", "All inputs and results use SI units (m, kg, s, K, Pa).\n"
                           "Use Scale... to convert a mesh created in mm or inches."))
        g.add_button("Check", "check", self.check_mesh)
        g.add_button("Quality", "quality", self.mesh_quality)
        g.add_button("Scale...", "scale", self.scale_mesh)
        g.add_button("Transform...", "transform", self.transform_mesh)
        g.add_button("Renumber", "refresh", lambda: self.run_utility(
            "renumberMesh", ["-overwrite"], reload=True))
        g = t.add_group("Generate")
        g.add_button("Box Mesh...", "box", self.generate_box_mesh, large=True)
        g = t.add_group("Surface")
        g.add_button("Plane...", "plane", lambda: self.new_surface("plane"))
        g.add_button("Line...", "line", lambda: self.new_surface("line"))
        g.add_button("Point...", "probe", lambda: self.new_surface("point"))

        t = rb.add_tab("Physics")
        g = t.add_group("Solver")
        g.add_button("General", "general", lambda: self.show_page("general"), large=True)
        g.add_button("Operating Conditions...", "gravity", self.dlg_operating)
        g.add_button("Reference Values", "info", lambda: self.show_page("reference"))
        g = t.add_group("Models")
        g.add_button("Energy...", "energy", lambda: self.edit_model("energy"))
        g.add_button("Viscous...", "viscous", lambda: self.edit_model("viscous"))
        g.add_button("Radiation...", "light", lambda: self.edit_model("radiation"))
        g.add_button("Multiphase...", "models", lambda: self.edit_model("multiphase"))
        g.add_button("Species...", "flame", lambda: self.edit_model("species"))
        g.add_button("Discrete Phase...", "spray", lambda: self.edit_model("dpm"))
        g.add_button("More...", "models", lambda: self.show_page("models"))
        g = t.add_group("Combustion (FGM)")
        g.add_button("FGM...", "flame", lambda: self.edit_model("species"), large=True)
        g.add_button("Calculate FGM", "calc", lambda: self._fgm_ribbon("fgm"))
        g.add_button("Calculate PDF Table", "table", lambda: self._fgm_ribbon("pdf"))
        g.add_button("FGM + PDF", "run", lambda: self._fgm_ribbon("both"))
        g.add_button("Import PDF Table...", "import", lambda: self._fgm_ribbon("import"))
        g.add_button("Display FGM...", "xyplot", lambda: self.fgm_display("fgm"))
        g.add_button("Display PDF Table...", "xyplot", lambda: self.fgm_display("pdf"))
        g.add_button("Spark Ignition...", "light", lambda: self.edit_model("ignition"))
        g.add_button("Injections...", "spray", self.edit_injections)
        g.add_button("Display Injection", "spray", self.display_injections)
        g = t.add_group("Materials")
        g.add_button("Create/Edit...", "materials", lambda: self.edit_material(None), large=True)
        g = t.add_group("Zones")
        g.add_button("Cell Zones", "cellzone", lambda: self.show_page("cellzones"))
        g.add_button("Boundaries", "boundary", lambda: self.show_page("boundaries"))

        t = rb.add_tab("Solution")
        g = t.add_group("Solution")
        g.add_button("Methods...", "methods", lambda: self.show_page("methods"))
        g.add_button("Controls...", "controls", lambda: self.show_page("controls"))
        g.add_button("Preview Files...", "files", self.preview_case)
        g = t.add_group("Reports")
        g.add_button("Definitions...", "report", lambda: self.show_page("report-defs"))
        g.add_button("Residuals...", "residual", self.dlg_residuals)
        g = t.add_group("Initialization")
        self.btn_hybrid = g.add_button("Hybrid", "init", lambda: self._set_init("hybrid"))
        self.btn_std = g.add_button("Standard", "init", lambda: self._set_init("standard"))
        g.add_button("Initialize", "init", self.initialize, large=True)
        g.add_button("Patch...", "patch", self.dlg_patch)
        g = t.add_group("Activities")
        g.add_button("Autosave...", "save", lambda: self.show_page("activities"))
        g.add_button("Check Case", "check", self.check_case)
        g = t.add_group("Run Calculation")
        self.rb_calc = g.add_button("Calculate", "run", self.calculate, large=True)
        self.rb_stop = g.add_button("Interrupt", "stop", self.stop_calculation, large=True)
        self.rb_calc.setObjectName("CalculateAction")
        self.rb_stop.setObjectName("InterruptAction")
        self.rb_stop.setEnabled(False)
        g.add_button("Settings...", "calc", lambda: self.show_page("run-calculation"))

        t = rb.add_tab("Results")
        g = t.add_group("Surface")
        g.add_button("Create Plane...", "plane", lambda: self.new_surface("plane"))
        g.add_button("Create Line...", "line", lambda: self.new_surface("line"))
        g.add_button("Manage...", "surface", lambda: self.show_page("surfaces"))
        g = t.add_group("Graphics")
        g.add_button("Mesh...", "mesh", lambda: self.graphics_setup("mesh"))
        g.add_button("Contours...", "contour", lambda: self.graphics_setup("contours"))
        g.add_button("Live Field...", "contour", self.live_field_setup)
        g.add_button("Particles...", "spray", self.particles_setup)
        g.add_button("Vectors...", "vector", lambda: self.graphics_setup("vectors"))
        g.add_button("Pathlines...", "pathline", lambda: self.graphics_setup("pathlines"))
        g.add_button("Reload Data", "refresh", lambda: self.reload_graphics())
        g = t.add_group("Case Data")
        g.add_button("Reconstruct Case", "parallel", self.reconstruct_case)
        g = t.add_group("Plots")
        g.add_button("XY Plot...", "xyplot", lambda: self.plots_setup("xy"))
        g.add_button("Residuals", "residual", lambda: self.plots_setup("residuals"))
        g = t.add_group("Reports")
        g.add_button("Fluxes...", "flux", lambda: self.reports_setup("fluxes"))
        g.add_button("Forces...", "force", lambda: self.reports_setup("forces"))
        g.add_button("Surface Integrals...", "integral", lambda: self.reports_setup("surface"))
        g.add_button("Volume Integrals...", "integral", lambda: self.reports_setup("volume"))
        g = t.add_group("Export")
        g.add_button("ParaView", "paraview", self.export_paraview, large=True)
        g.add_button("Save Picture...", "picture", self.save_picture)
        g.add_button("VTK", "export", self.export_vtk)

        t = rb.add_tab("View")
        g = t.add_group("Display")
        g.add_button("Fit", "fit", lambda: self.graphics.fit())
        g.add_button("Isometric", "iso", lambda: self.graphics.view("iso"))
        g.add_button("Front (+Z)", "axes", lambda: self.graphics.view("+z"))
        g = t.add_group("Graphics Window")
        g.add_button("Gradient Background", "light", lambda: self.graphics.set_background("gradient"))
        g.add_button("White Background", "light", lambda: self.graphics.set_background("white"))
        g.add_button("Black Background", "light", lambda: self.graphics.set_background("black"))
        g = t.add_group("Layout")
        g.add_button("Outline View", "general", lambda: self.outline.setVisible(
            not self.outline.isVisible()))
        g.add_button("Task Page", "report", lambda: self.pages_stack.setVisible(
            not self.pages_stack.isVisible()))
        g.add_button("Console", "monitor", lambda: self.console.setVisible(
            not self.console.isVisible()))

        t = rb.add_tab("Parallel")
        g = t.add_group("Parallel Settings")
        g.add_button("Info", "parallel", self._parallel_info, large=True)
        g = t.add_group("Partition")
        g.add_button("decomposePar", "parallel", lambda: self.run_utility("decomposePar", []))

        t = rb.add_tab("Help")
        g = t.add_group("Help")
        g.add_button("Workflow", "help", self._workflow_help, large=True)
        g.add_button("About...", "info", lambda: show_about(self))
        g.add_button("MiHAD CFD Apps", "files", self._list_apps)

    # ================================================================== #
    # helpers
    # ================================================================== #
    def writer(self) -> CaseWriter:
        w = CaseWriter(self.model, self.case_dir or Path.cwd() / "_nocase", self.mesh_info,
                       self.inst.version if self.inst else "v2106", self.patch_areas,
                       windows=self.inst.windows_binaries if self.inst else True,
                       patch_area=self._patch_area)
        w.live_lib = bool(self.inst and self.inst.has_lib("oscarLive"))
        return w

    def _patch_area(self, name):
        # Mass-flow turbulence initialization also works before opening graphics.
        if not self._patch_areas_loaded and self.case_dir and polymesh.has_mesh(self.case_dir):
            self._patch_areas_loaded = True
            try:
                data = CaseData(self.case_dir).read(surface_only=True)
                self.patch_areas.update(data.patch_areas())
            except (OSError, RuntimeError, ValueError) as exc:
                self.console.warn(f"Could not read patch areas: {exc}")
        return self.patch_areas.get(name)

    def _fgm_ribbon(self, kind: str):
        if not self.model.models.fgm_on:
            QMessageBox.information(self, "FGM", "Switch on Species > Partially Premixed "
                                    "Combustion (FGM) first - the Species dialog opens now.")
            self.edit_model("species")
            return
        self.fgm_calculate(kind)

    def _mark_dirty(self):
        """Unsaved change that must not touch the files of a running solver."""
        self.dirty = True
        self._update_title()

    def set_dirty(self, *_):
        self._mark_dirty()
        self.bc_changed_since_run = True
        self.outline.refresh(self.model, self.mesh_info)
        self._update_status()
        if self.solver_running:
            self._live_write_timer.start()

    def _live_write(self):
        """Apply method/control changes to a running solver (runTimeModifiable)."""
        if not self.solver_running or self.case_dir is None:
            return
        w = self.writer()
        from ..core.dictio import write_foam_file
        s = self.case_dir / "system"
        write_foam_file(s / "fvSchemes", "fvSchemes", body=w.fv_schemes(), location="system",
                        version=w.version)
        write_foam_file(s / "fvSolution", "fvSolution", body=w.fv_solution(), location="system",
                        version=w.version)
        self.console.write("Solution methods/controls updated - applied by the running solver "
                           "at the next iteration (boundary conditions apply at the next "
                           "Calculate).", "#2f5f8f")

    def _update_title(self):
        name = self.case_dir.name if self.case_dir else "(no case)"
        self.setWindowTitle(f"{name}{' *' if self.dirty else ''} - {APP_TITLE} "
                            f"[{'2d' if self.mesh_info and self.mesh_info.is_2d else '3d'}, dp, "
                            f"{'pbns' if self.model.general.solver_type == 'pressure-based' else 'dbns'}, "
                            f"{self.model.models.viscous.label()}, "
                            f"{'transient' if self.model.transient else 'steady'}]")

    def _update_status(self):
        if self.inst:
            self.sb_foam.setText(f"MiHAD CFD {self.inst.version} ({self.inst.wm_options})")
        else:
            self.sb_foam.setText("MiHAD CFD: not configured")
        self.sb_solver.setText(f"Application: {self.writer().solver}")
        self.sb_case.setText(str(self.case_dir) if self.case_dir else "No case")

    def refresh_all(self, keep_page: bool = False):
        self.outline.refresh(self.model, self.mesh_info)
        for p in self.pages.values():
            p.refresh()
        self.graphics.zone_types = self._zone_types()
        self.graphics.user_surfaces = {s.name: s for s in self.model.surfaces}
        self._update_title()
        self._update_status()

    def _zone_types(self) -> dict[str, str]:
        zt = {b.name: b.zone_type for b in self.model.boundaries}
        if self.mesh_info:
            for p in self.mesh_info.patches:
                zt.setdefault(p.name, CONSTRAINT_MESH_TYPES.get(p.type, "wall"))
        return zt

    def show_page(self, key: str):
        if key in self.pages:
            self.pages[key].refresh()
            self.pages_stack.setCurrentWidget(self.pages[key])
            self.outline.select(key)

    def _outline_clicked(self, key: str):
        mapping = {"setup": "general", "solution": "methods", "results": "graphics",
                   "energy": "models", "viscous": "models", "multiphase": "models",
                   "radiation": "models", "species": "models", "dpm": "models",
                   "injections": "models",
                   "ignition": "models",
                   "materials-fluid": "materials", "materials-solid": "materials",
                   "operating": "cellzones", "residuals": "monitors",
                   "report-plots": "monitors", "graphics-mesh": "graphics",
                   "graphics-contours": "graphics", "graphics-particles": "graphics", "graphics-vectors": "graphics",
                   "graphics-pathlines": "graphics", "plots-xy": "plots",
                   "plots-residuals": "plots", "reports-fluxes": "reports",
                   "reports-forces": "reports", "reports-surface": "reports",
                   "reports-volume": "reports"}
        if key.startswith("injection:"):
            self.show_page("models")
            return
        if key.startswith("bc:"):
            self.show_page("boundaries")
            self.pages["boundaries"].select(key[3:])
            return
        if key.startswith("material:"):
            self.show_page("materials")
            return
        if key.startswith("cellzone:"):
            self.show_page("cellzones")
            return
        if key.startswith("report:"):
            self.show_page("report-defs")
            return
        if key.startswith("surface:"):
            self.show_page("surfaces")
            return
        self.show_page(mapping.get(key, key))

    def _outline_double(self, key: str):
        if key in ("energy", "viscous", "multiphase", "radiation", "species", "dpm", "ignition"):
            self.edit_model(key)
        elif key == "injections":
            self.edit_injections()
        elif key.startswith("injection:"):
            self.edit_injections(select=key[10:], edit=True)
        elif key.startswith("bc:"):
            self.edit_boundary(key[3:])
        elif key.startswith("material:"):
            self.edit_material(key[9:])
        elif key.startswith("cellzone:"):
            self.edit_cell_zone(key[9:])
        elif key.startswith("report:"):
            self.edit_report(key[7:])
        elif key == "operating":
            self.dlg_operating()
        elif key == "residuals":
            self.dlg_residuals()
        elif key == "graphics-mesh":
            self.graphics_setup("mesh")
        elif key == "graphics-particles":
            self.particles_setup()
        elif key == "graphics-contours":
            self.graphics_setup("contours")
        elif key == "graphics-vectors":
            self.graphics_setup("vectors")
        elif key == "graphics-pathlines":
            self.graphics_setup("pathlines")
        elif key == "plots-xy":
            self.plots_setup("xy")
        elif key == "plots-residuals":
            self.plots_setup("residuals")
        elif key.startswith("reports-"):
            self.reports_setup(key[8:])
        else:
            self._outline_clicked(key)

    def _close_tab(self, idx: int):
        w = self.gtabs.widget(idx)
        if w in (self.graphics, self.residual_plot):
            return
        for k, v in list(self.live_tabs.items()):
            if v is w:
                self._live_tabs_closed.add(k)       # stays closed until Display is pressed again
                self._remove_live_tab(k)
                return
        for k, v in list(self.report_plots.items()):
            if v is w:
                del self.report_plots[k]
        self.gtabs.removeTab(idx)

    def _warn_path(self, p: Path):
        if any(ord(ch) > 127 for ch in str(p)) or " " in str(p):
            self.console.warn("Note: the case path contains spaces or non-ASCII characters "
                              "(e.g. 'MasaÃƒÆ’Ã†â€™Ãƒâ€ Ã¢â‚¬â„¢ÃƒÆ’Ã¢â‚¬Â ÃƒÂ¢Ã¢â€šÂ¬Ã¢â€žÂ¢ÃƒÆ’Ã†â€™ÃƒÂ¢Ã¢â€šÂ¬Ã‚Â ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬ÃƒÂ¢Ã¢â‚¬Å¾Ã‚Â¢ÃƒÆ’Ã†â€™Ãƒâ€ Ã¢â‚¬â„¢ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬Ãƒâ€šÃ‚Â ÃƒÆ’Ã†â€™Ãƒâ€šÃ‚Â¢ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â€šÂ¬Ã…Â¡Ãƒâ€šÃ‚Â¬ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â€šÂ¬Ã…Â¾Ãƒâ€šÃ‚Â¢ÃƒÆ’Ã†â€™Ãƒâ€ Ã¢â‚¬â„¢ÃƒÆ’Ã¢â‚¬Â ÃƒÂ¢Ã¢â€šÂ¬Ã¢â€žÂ¢ÃƒÆ’Ã†â€™Ãƒâ€šÃ‚Â¢ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â€šÂ¬Ã…Â¡Ãƒâ€šÃ‚Â¬ÃƒÆ’Ã¢â‚¬Å¡Ãƒâ€šÃ‚Â ÃƒÆ’Ã†â€™Ãƒâ€ Ã¢â‚¬â„¢ÃƒÆ’Ã¢â‚¬Å¡Ãƒâ€šÃ‚Â¢ÃƒÆ’Ã†â€™Ãƒâ€šÃ‚Â¢ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬Ãƒâ€¦Ã‚Â¡ÃƒÆ’Ã¢â‚¬Å¡Ãƒâ€šÃ‚Â¬ÃƒÆ’Ã†â€™Ãƒâ€šÃ‚Â¢ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬Ãƒâ€¦Ã‚Â¾ÃƒÆ’Ã¢â‚¬Å¡Ãƒâ€šÃ‚Â¢ÃƒÆ’Ã†â€™Ãƒâ€ Ã¢â‚¬â„¢ÃƒÆ’Ã¢â‚¬Â ÃƒÂ¢Ã¢â€šÂ¬Ã¢â€žÂ¢ÃƒÆ’Ã†â€™ÃƒÂ¢Ã¢â€šÂ¬Ã‚Â ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬ÃƒÂ¢Ã¢â‚¬Å¾Ã‚Â¢ÃƒÆ’Ã†â€™Ãƒâ€ Ã¢â‚¬â„¢ÃƒÆ’Ã¢â‚¬Å¡Ãƒâ€šÃ‚Â¢ÃƒÆ’Ã†â€™Ãƒâ€šÃ‚Â¢ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬Ãƒâ€¦Ã‚Â¡ÃƒÆ’Ã¢â‚¬Å¡Ãƒâ€šÃ‚Â¬ÃƒÆ’Ã†â€™ÃƒÂ¢Ã¢â€šÂ¬Ã‚Â¦ÃƒÆ’Ã¢â‚¬Å¡Ãƒâ€šÃ‚Â¡ÃƒÆ’Ã†â€™Ãƒâ€ Ã¢â‚¬â„¢ÃƒÆ’Ã¢â‚¬Â ÃƒÂ¢Ã¢â€šÂ¬Ã¢â€žÂ¢ÃƒÆ’Ã†â€™Ãƒâ€šÃ‚Â¢ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â€šÂ¬Ã…Â¡Ãƒâ€šÃ‚Â¬ÃƒÆ’Ã¢â‚¬Â¦Ãƒâ€šÃ‚Â¡ÃƒÆ’Ã†â€™Ãƒâ€ Ã¢â‚¬â„¢ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬Ãƒâ€¦Ã‚Â¡ÃƒÆ’Ã†â€™ÃƒÂ¢Ã¢â€šÂ¬Ã…Â¡ÃƒÆ’Ã¢â‚¬Å¡Ãƒâ€šÃ‚Â¼stÃƒÆ’Ã†â€™Ãƒâ€ Ã¢â‚¬â„¢ÃƒÆ’Ã¢â‚¬Â ÃƒÂ¢Ã¢â€šÂ¬Ã¢â€žÂ¢ÃƒÆ’Ã†â€™ÃƒÂ¢Ã¢â€šÂ¬Ã‚Â ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬ÃƒÂ¢Ã¢â‚¬Å¾Ã‚Â¢ÃƒÆ’Ã†â€™Ãƒâ€ Ã¢â‚¬â„¢ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬Ãƒâ€šÃ‚Â ÃƒÆ’Ã†â€™Ãƒâ€šÃ‚Â¢ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â€šÂ¬Ã…Â¡Ãƒâ€šÃ‚Â¬ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â€šÂ¬Ã…Â¾Ãƒâ€šÃ‚Â¢ÃƒÆ’Ã†â€™Ãƒâ€ Ã¢â‚¬â„¢ÃƒÆ’Ã¢â‚¬Â ÃƒÂ¢Ã¢â€šÂ¬Ã¢â€žÂ¢ÃƒÆ’Ã†â€™Ãƒâ€šÃ‚Â¢ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â€šÂ¬Ã…Â¡Ãƒâ€šÃ‚Â¬ÃƒÆ’Ã¢â‚¬Å¡Ãƒâ€šÃ‚Â ÃƒÆ’Ã†â€™Ãƒâ€ Ã¢â‚¬â„¢ÃƒÆ’Ã¢â‚¬Å¡Ãƒâ€šÃ‚Â¢ÃƒÆ’Ã†â€™Ãƒâ€šÃ‚Â¢ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬Ãƒâ€¦Ã‚Â¡ÃƒÆ’Ã¢â‚¬Å¡Ãƒâ€šÃ‚Â¬ÃƒÆ’Ã†â€™Ãƒâ€šÃ‚Â¢ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬Ãƒâ€¦Ã‚Â¾ÃƒÆ’Ã¢â‚¬Å¡Ãƒâ€šÃ‚Â¢ÃƒÆ’Ã†â€™Ãƒâ€ Ã¢â‚¬â„¢ÃƒÆ’Ã¢â‚¬Â ÃƒÂ¢Ã¢â€šÂ¬Ã¢â€žÂ¢ÃƒÆ’Ã†â€™ÃƒÂ¢Ã¢â€šÂ¬Ã‚Â ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬ÃƒÂ¢Ã¢â‚¬Å¾Ã‚Â¢ÃƒÆ’Ã†â€™Ãƒâ€ Ã¢â‚¬â„¢ÃƒÆ’Ã¢â‚¬Å¡Ãƒâ€šÃ‚Â¢ÃƒÆ’Ã†â€™Ãƒâ€šÃ‚Â¢ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬Ãƒâ€¦Ã‚Â¡ÃƒÆ’Ã¢â‚¬Å¡Ãƒâ€šÃ‚Â¬ÃƒÆ’Ã†â€™ÃƒÂ¢Ã¢â€šÂ¬Ã‚Â¦ÃƒÆ’Ã¢â‚¬Å¡Ãƒâ€šÃ‚Â¡ÃƒÆ’Ã†â€™Ãƒâ€ Ã¢â‚¬â„¢ÃƒÆ’Ã¢â‚¬Â ÃƒÂ¢Ã¢â€šÂ¬Ã¢â€žÂ¢ÃƒÆ’Ã†â€™Ãƒâ€šÃ‚Â¢ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â€šÂ¬Ã…Â¡Ãƒâ€šÃ‚Â¬ÃƒÆ’Ã¢â‚¬Â¦Ãƒâ€šÃ‚Â¡ÃƒÆ’Ã†â€™Ãƒâ€ Ã¢â‚¬â„¢ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬Ãƒâ€¦Ã‚Â¡ÃƒÆ’Ã†â€™ÃƒÂ¢Ã¢â€šÂ¬Ã…Â¡ÃƒÆ’Ã¢â‚¬Å¡Ãƒâ€šÃ‚Â¼'). MiHAD CFD on Windows is most reliable with "
                              "plain ASCII paths without spaces, e.g. C:\\CFD\\cases\\my-case.")

    def require_case(self) -> bool:
        if self.case_dir is None:
            QMessageBox.information(self, APP_TITLE, "Create or open a case first "
                                                     "(File > New Case / Open Case).")
            return False
        return True

    def require_mesh(self) -> bool:
        if not self.require_case():
            return False
        if not polymesh.has_mesh(self.case_dir):
            QMessageBox.information(self, APP_TITLE, "No mesh in this case yet. Use "
                                                     "File > Import > Mesh or Generate Box Mesh.")
            return False
        return True

    def require_foam(self) -> bool:
        if self.inst is None:
            QMessageBox.warning(self, APP_TITLE, "No MiHAD CFD installation configured "
                                                 "(File > Preferences).")
            return False
        return True

    def _busy_changed(self, busy: bool):
        paused = busy and self._pause_state == "paused"
        resume = paused or (not busy and getattr(self, "_patch_resume", None) is not None)
        self.rb_calc.setEnabled(not busy or paused)
        self.rb_calc.setText("Resume" if resume else "Calculate")
        self.rb_stop.setEnabled(busy and self.solver_running and self._pause_state == "running")
        self.pages["run-calculation"].set_running(busy and self.solver_running)
        if busy:
            QApplication.setOverrideCursor(Qt.BusyCursor) if not self.solver_running else None
        else:
            while QApplication.overrideCursor() is not None:
                QApplication.restoreOverrideCursor()

    # ================================================================== #
    # File operations
    # ================================================================== #
    def _fill_recent(self):
        self.recent_menu.clear()
        for r in self.settings.recent:
            self.recent_menu.addAction(r, lambda p=r: self.open_case(Path(p)))

    def maybe_save(self) -> bool:
        if not self.dirty or self.case_dir is None:
            return True
        r = QMessageBox.question(self, APP_TITLE, "The case has unsaved changes. Write the case "
                                                  "before continuing?",
                                 QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel)
        if r == QMessageBox.Cancel:
            return False
        if r == QMessageBox.Yes:
            return self.write_case()
        return r == QMessageBox.No

    def new_case(self, folder: str | None = None):
        if self.runner.busy:
            return
        if not self.maybe_save():
            return
        if folder is None:
            base = self.settings.get("last_dir", str(Path.home()))
            folder = QFileDialog.getExistingDirectory(
                self, "New case - select an EMPTY folder (or create one)", base)
            if not folder:
                return
        p = Path(folder)
        if any(p.iterdir()) if p.exists() else False:
            if (p / PROJECT_FILE).exists() or polymesh.has_mesh(p):
                r = QMessageBox.question(self, "New Case", f"{p} already contains a case.\n"
                                                           "Open it instead?")
                if r == QMessageBox.Yes:
                    self.open_case(p)
                return
        p.mkdir(parents=True, exist_ok=True)
        self._reset_session()
        self.case_dir = p
        self.model = CaseModel(title=p.name)
        if self.inst and self.inst.parallel_available:
            self.model.run.cores = _workbench_cores() or self.settings.get("solver_processes", 1, int)
        self.runner.configure(self.inst, p)
        self.writer().write_minimal_controldict()
        self.model.save(p)
        self.settings.add_recent(str(p))
        self.settings.set("last_dir", str(p.parent))
        self.dirty = False
        self.refresh_all()
        self.graphics.data = None
        self.graphics.show_mesh()
        self.console.write(f"New case: {p}")
        self._warn_path(p)
        self.console.write("Next step: File > Import > Mesh (MSH .msh, Gmsh, ...) or "
                           "Domain > Box Mesh.")

    def _reset_session(self):
        for dialog in list(getattr(self, "_result_dialogs", {}).values()):
            dialog.close()
        self._result_dialogs = {}
        self._restart_field_baseline = None
        self.graphics.particle_options = {"enabled": False}
        self.residual_plot.clear()
        self.residual_history = []
        for k in list(self.report_plots):
            w = self.report_plots.pop(k)
            i = self.gtabs.indexOf(w)
            if i >= 0:
                self.gtabs.removeTab(i)
        for k in list(getattr(self, "live_tabs", {})):
            self._remove_live_tab(k)
        self._live_last = None
        self.report_values = {}
        self.report_points = {}
        self.mesh_info = None
        self.graphics.clear_case()
        self.dialog_state.get("mesh", {}).pop("surfaces", None)
        self.patch_areas = {}
        self._patch_areas_loaded = False

    def open_case_dialog(self):
        base = self.settings.get("last_dir", str(Path.home()))
        d = QFileDialog.getExistingDirectory(self, "Open Case (folder with system/ constant/)",
                                             base)
        if d:
            self.open_case(Path(d))

    def open_case(self, path: Path):
        if self.runner.busy or not self.maybe_save():
            return
        path = Path(path)
        if not path.is_dir():
            QMessageBox.warning(self, APP_TITLE, f"Folder not found: {path}")
            return
        # Validate before leaving the current session. In particular, do not
        # replace an unreadable project with defaults during mesh discovery.
        if (path / PROJECT_FILE).exists():
            try:
                candidate = CaseModel.load(path)
            except Exception as exc:  # noqa: BLE001
                QMessageBox.warning(self, APP_TITLE, f"Could not read {path / PROJECT_FILE}: {exc}\n"
                                    "The selected case was not opened or overwritten.")
                return
        else:
            candidate = CaseModel(title=path.name, managed=False)
        selected_cores = self.model.run.cores
        self._save_session()
        self._reset_session()
        self.case_dir = path
        self.runner.configure(self.inst, path)
        session = self._read_session()
        self._restore_console(session)
        self.model = candidate
        if not candidate.managed:
            self.console.warn("This case was not created with MiHAD CFD: the mesh and zones "
                              "are read, the physics set-up starts from defaults. Existing "
                              "dictionaries are only overwritten when you write the case.")
        core_count_changed = self._confirm_case_processor_count(selected_cores, forced=_workbench_cores())
        self.settings.add_recent(str(path))
        self.settings.set("last_dir", str(path.parent))
        self.console.write(f"Reading case {path} ...")
        self._warn_path(path)
        if polymesh.has_mesh(path):
            preview = self.settings.get("preview_boundary_on_open", False, bool)
            self.after_mesh_read(display=preview, announce=True)
        self._load_residual_history()
        self._restore_session(session)
        self.dirty = core_count_changed
        self.refresh_all()
        page = session.get("page") if session else None
        self.show_page(page if page in self.pages else "general")
        self._restart_field_baseline = self.writer().restart_field_signature()
        self._adopt_case_job()

    def _confirm_case_processor_count(self, selected_cores: int, forced: int | None = None) -> bool:
        """Keep the selected count unless the user accepts the case partition count.

        `forced` (MiHAD Workbench: the cell's run location) wins and is applied without asking."""
        processors = [p for p in self.case_dir.iterdir()
                      if p.is_dir() and re.fullmatch(r"processor\d+", p.name)]
        if forced:
            old_saved_count = self.model.run.cores
            count = len(processors)
            if (count > 1 and count != forced and count == old_saved_count
                    and {p.name for p in processors} == {f"processor{i}" for i in range(count)}):
                # The last calculation of this case ran on `count` cores and its results are in these
                # processor folders: reopening keeps that count (it can still be changed under Run Calculation).
                self.console.write(f"CPU cores: {count}, as in the last calculation of this case (processor "
                                   f"folders). The MiHAD Workbench run location is {forced}.")
                return False
            self.model.run.cores = forced
            if processors and len(processors) != forced:
                self.console.warn(f"The case has {len(processors)} processor folders; MiHAD Workbench runs it on "
                                  f"{forced} CPU cores (the Workbench update redistributes the latest result).")
            return old_saved_count != forced
        if not processors:
            return False
        count = len(processors)
        if {p.name for p in processors} != {f"processor{i}" for i in range(count)}:
            QMessageBox.warning(self, "Processor folders",
                "Processor folders are incomplete or not consecutively numbered from processor0. "
                "The CPU count has not been changed. Check the case before restarting.")
            self.model.run.cores = selected_cores
            return False
        old_saved_count = self.model.run.cores
        self.model.run.cores = selected_cores
        if count != selected_cores:
            answer = QMessageBox.question(self, "Parallel case processor count",
                f"This case contains {count} processor folders, but the GUI currently has "
                f"{selected_cores} CPU cores selected.\n\n"
                f"Change the GUI CPU count to {count} to continue from these processor folders?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if answer != QMessageBox.Yes:
                self.console.warn(f"CPU count remains {selected_cores}; this case requires {count} for parallel restart.")
                return old_saved_count != selected_cores
        self.model.run.cores = count
        self.settings.set("solver_processes", count)
        self.console.write(f"Parallel case CPU count: {count}. Run Calculation and startup preferences synchronized.")
        return old_saved_count != count

    def write_case(self, quiet: bool = False) -> bool:
        if not self.require_case():
            return False
        if not self.model.managed:
            r = QMessageBox.question(self, "Write Case",
                                     "Writing will overwrite system/, constant/ dictionaries "
                                     "(and 0/ when not initialized) of this case. Continue?")
            if r != QMessageBox.Yes:
                return False
            self.model.managed = True
        w = self.writer()
        try:
            initialized = w.latest_time_dir() is not None
            w.apply_patch_types()
            w.write_constant()
            w.write_system()
            if not initialized and polymesh.has_mesh(self.case_dir):
                w.write_fields("0")
            self.model.save(self.case_dir)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Write Case", f"Writing failed:\n{exc}")
            return False
        self.dirty = False
        self._update_title()
        if not quiet:
            self.console.write(f"Writing \"{self.case_dir}\" ... Done.")
        return True

    def _latest_result_time(self) -> tuple[float, str]:
        """Latest solution time on disk and where it is (case folder or processor folders)."""
        best, where = 0.0, ""
        for folder, label in ((self.case_dir, "case folder"),
                              (self.case_dir / "processor0", "processor folders")):
            try:
                for d in folder.iterdir():
                    t = _float_or_none(d.name)
                    if d.is_dir() and t is not None and t > best and ((d / "U").exists() or (d / "p").exists()):
                        best, where = t, label
            except OSError:
                pass
        return best, where

    def write_data(self, quiet: bool = False) -> bool:
        """Write Data: the solution and everything the window shows (console, residual and report
        plots, graphics and live views, open tabs), so closing and reopening the case - also from
        MiHAD Workbench - continues exactly from this moment."""
        if not self.require_case():
            return False
        if self.solver_running:
            self.console.warn("Write Data: the solver writes its fields at the write interval; the "
                              "window state is saved now. Stop the calculation for the final fields.")
        self._save_residual_history()            # also writes the session file and the live frame
        t, where = self._latest_result_time()
        try:
            state = self._read_session()
            state["data"] = {"time": t, "where": where, "saved": time.strftime("%Y-%m-%d %H:%M:%S")}
            (self.case_dir / SESSION_FILE).write_text(json.dumps(state), encoding="utf-8")
        except OSError as exc:
            QMessageBox.critical(self, "Write Data", f"Writing failed:\n{exc}")
            return False
        if not quiet:
            what = f"solution time {t:g} ({where})" if where else "no solution yet"
            self.console.write(f"Writing data \"{self.case_dir}\": {what}, console, plots and "
                               "displays ... Done.")
        return True

    def write_case_data(self) -> bool:
        return self.write_case() and self.write_data()

    def save_for_designloop(self):
        """designLoop: write the case and hand its set-up (foamstudio.json model) to the workbench."""
        target = _designloop_target()
        if not target:
            return
        if not self.write_case(quiet=True):
            return
        try:
            solver = self.writer().solver
        except Exception as exc:  # noqa: BLE001
            solver = f"? ({exc})"
        data = {"format": "oscar-case-model/1", "saved": time.strftime("%Y-%m-%d %H:%M:%S"),
                "case_dir": str(self.case_dir), "solver": solver, "model": json.loads(self.model.to_json())}
        try:
            tmp = Path(target).with_suffix(".tmp")
            tmp.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
            tmp.replace(target)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "designLoop", f"Saving failed:\n{exc}")
            return
        self.console.write(f"designLoop: solver settings saved ({solver}) -> {target}")
        note = ""
        if solver not in ("simpleFoam", "rhoSimpleFoam"):
            note = ("\n\nNote: designLoop currently evaluates steady cold-flow cases only "
                    "(simpleFoam / rhoSimpleFoam). Select General: steady, Species: off, gravity off.")
        QMessageBox.information(self, "designLoop", f"Solver settings saved for designLoop.\n\nSolver: {solver}\n"
                                "designLoop writes every design's case from these settings." + note)

    def preview_case(self):
        w = self.writer()
        files = []

        def add(path, obj, body, cls="dictionary", loc=None):
            files.append((path, foam_file(obj, cls, body, loc, w.version)))

        add("system/controlDict", "controlDict", w.control_dict(), loc="system")
        add("system/fvSchemes", "fvSchemes", w.fv_schemes(), loc="system")
        add("system/fvSolution", "fvSolution", w.fv_solution(), loc="system")
        add("constant/turbulenceProperties", "turbulenceProperties", w.turbulence_properties(),
            loc="constant")
        if w.fgm:
            from ..core.dictio import Raw
            add("constant/thermophysicalProperties", "thermophysicalProperties",
                w.fgm_thermophysical_properties(), loc="constant")
            f = self.model.models.fgm
            add("constant/fgmProperties", "fgmProperties",
                {"table": Raw('"constant/fgmTable"'), "Sct": f.sct,
                 "varianceDissipation": f.variance_dissipation}, loc="constant")
            if w.spray:
                add("constant/sprayCloudProperties", "sprayCloudProperties",
                    w.spray_cloud_properties(), loc="constant")
            if w.solver == "simpleSprayFGMFOAM":
                add("constant/fgmIgnitionProperties", "fgmIgnitionProperties",
                    w.ignition_properties(), loc="constant")
        elif w.incompressible:
            add("constant/transportProperties", "transportProperties",
                {"transportModel": "Newtonian", "nu": f"{self.model.fluid.nu:.10g}"},
                loc="constant")
        else:
            add("constant/thermophysicalProperties", "thermophysicalProperties",
                w.thermophysical_properties(), loc="constant")
        if w.fv_options():
            add("constant/fvOptions", "fvOptions", w.fv_options(), loc="constant")
        if polymesh.has_mesh(self.case_dir) if self.case_dir else False:
            for f in w.field_names():
                try:
                    files.append((f"0/{f}", w.field_text(f)))
                except Exception as exc:  # noqa: BLE001
                    files.append((f"0/{f}", f"// cannot be written yet:\n// {exc}\n"))
        CasePreviewDialog(files, self).exec()

    def open_case_folder(self):
        if self.case_dir:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.case_dir)))

    def preferences(self):
        dlg = PreferencesDialog(self.settings, self)
        if dlg.exec():
            dlg.save()
            if dlg.fgm_python_changed:
                self._fgm_python = self._fgm_info = None
            if dlg.inst is not None:
                self.inst = dlg.inst
                self.runner.configure(self.inst, self.case_dir)
                self.console.write(self.inst.describe())
            self.console.raw_toggle.setChecked(self.settings.get("raw_console", False, bool))
            self._update_status()

    # ================================================================== #
    # Mesh
    # ================================================================== #
    def import_mesh(self, kind: str):
        if not self.require_foam():
            return
        if self.case_dir is None:
            self.new_case()
            if self.case_dir is None:
                return
        if self.runner.busy:
            return
        fmt = next(f for f in MESH_FORMATS if f[0] == kind)
        if kind == "openfoam":
            src = QFileDialog.getExistingDirectory(self, "Select a MiHAD CFD case or polyMesh folder",
                                                   self.settings.get("last_dir", str(Path.home())))
            if not src:
                return
            srcp = Path(src)
            cand = [srcp / "constant" / "polyMesh", srcp / "polyMesh", srcp]
            pm = next((c for c in cand if (c / "boundary").exists()), None)
            if pm is None:
                QMessageBox.warning(self, "Import", "No polyMesh (boundary, faces, owner, ...) found.")
                return
            dst = self.case_dir / "constant" / "polyMesh"
            if pm.resolve() == dst.resolve() or dst.resolve() in pm.resolve().parents:
                QMessageBox.warning(self, "Import", "Select a mesh outside the destination mesh folder.")
                return
            if pm.resolve() in self.case_dir.resolve().parents or pm.resolve() == self.case_dir.resolve():
                QMessageBox.warning(self, "Import", "The source mesh must not contain the case.")
                return
            case = self.case_dir
            try:
                with tempfile.TemporaryDirectory(prefix=".polymesh-", dir=case) as folder:
                    stage = Path(folder)
                    shutil.copytree(pm, stage / "constant/polyMesh")
                    if not polymesh.has_mesh(stage):
                        raise ValueError("Missing boundary or owner in source mesh.")
                    polymesh.read_mesh_info(stage)
                    if not self._confirm_replace_mesh(staged=True):
                        return
                    install_mesh(stage, case, reset_results=True, after_install=lambda:
                                 self.after_mesh_read(display=True, announce=True, new_mesh=True))
                    self.console.write(f"Copied mesh from {pm}")
            except (OSError, ValueError) as exc:
                QMessageBox.warning(self, "Import", str(exc))
            return
        path, _ = QFileDialog.getOpenFileName(self, f"Import {fmt[1]}",
                                              self.settings.get("last_dir", str(Path.home())),
                                              f"{fmt[1]};;All files (*)")
        if not path:
            return
        if kind == "fluent-h5":
            from .fluent_h5_import import start_import
            start_import(self, path)
            return
        if kind != "fluent" and not self._confirm_replace_mesh():
            return
        fluent_types = {}
        fluent_copy = None
        args = [to_native_path(path)]
        app = fmt[2]
        if kind == "fluent":
            try:
                fluent_copy = tempfile.TemporaryDirectory(prefix="foamstudio-fluent-")
                prepared = Path(fluent_copy.name) / Path(path).name
                trimmed = copy_through_tgrid(path, prepared)
                info = scan_fluent_mesh(prepared)
                if trimmed and (info["dimension"] not in (2, 3) or not info["zones"]):
                    raise ValueError("The first TGrid line precedes the mesh data. "
                                     "Truncating here would leave an incomplete mesh.")
                fluent_types = boundary_types_from_fluent(prepared)
                args = [to_native_path(prepared)]
            except (OSError, ValueError) as exc:
                if fluent_copy is not None:
                    fluent_copy.cleanup()
                QMessageBox.warning(self, "Import", str(exc))
                return
            if info["dimension"] == 2:
                app = "fluentMeshToFoam"
                thick, ok = QInputDialog.getDouble(
                    self, "2D MSH mesh", "2D mesh: extrusion thickness [mesh units]",
                    0.01, 1e-9, 1e9, 6)
                if not ok:
                    fluent_copy.cleanup()
                    return
                args = ["-2D", f"{thick:g}"] + args
            else:
                app = "fluent3DMeshToFoam"
            if trimmed:
                self.console.write("MSH mesh: removed content after the first TGrid line.")
            self.console.write(f"MSH mesh: dimension {info['dimension'] or '?'}, "
                               f"{len(info['zones'])} zones "
                               f"({', '.join(f'{n}:{t}' for n, t in list(info['zones'].items())[:12])}"
                               f"{' ...' if len(info['zones']) > 12 else ''})")
        elif kind == "blockmesh":
            dst = self.case_dir / "system" / "blockMeshDict"
            if Path(path).resolve() != dst.resolve():
                shutil.copy(path, dst)
            args = []
        elif kind == "star":
            args = [to_native_path(str(Path(path).with_suffix("")))]
        if kind == "fluent":
            required = (app, "transformPoints", "renumberMesh")
            missing = [tool for tool in required if not self.inst.has_app(tool)]
            if missing:
                fluent_copy.cleanup()
                QMessageBox.warning(self, "Import", "Missing mesh import tools: " + ", ".join(missing))
                return
        if fluent_copy is not None and not self._confirm_replace_mesh():
            fluent_copy.cleanup()
            return
        self.writer().write_minimal_controldict()
        shutil.rmtree(self.case_dir / "constant" / "polyMesh", ignore_errors=True)
        self.console.write(f"Reading \"{path}\" ...")

        import_case = self.case_dir

        def stage_done(tool, code, final=False):
            if tool == app and fluent_copy is not None:
                fluent_copy.cleanup()
            if self.case_dir != import_case:
                return
            if code != 0:
                self.console.error(f"Mesh import failed ({tool} exit code {code}). See "
                                   f"log.{tool} in the case folder.")
            elif final:
                if polymesh.has_mesh(self.case_dir):
                    self.after_mesh_read(fluent_types, display=True, announce=True, new_mesh=True)
                else:
                    self.console.error("Mesh import finished without a usable polyMesh.")

        jobs = [FoamJob(app, args, log_name=f"log.{app}",
                        on_done=lambda code: stage_done(app, code, final=kind != "fluent"))]
        if kind == "fluent":
            self.console.write("Fluent import: automatic scale 0.001 (mm to m), then renumber.")
            jobs += [
                FoamJob("transformPoints", ["-scale", "(0.001 0.001 0.001)"],
                        log_name="log.transformPoints",
                        on_done=lambda code: stage_done("transformPoints", code)),
                FoamJob("renumberMesh", ["-overwrite"], log_name="log.renumberMesh",
                        on_done=lambda code: stage_done("renumberMesh", code, final=True)),
            ]
        self.runner.submit(jobs)

    def _confirm_replace_mesh(self, *, staged: bool = False) -> bool:
        if self.runner.busy:
            return False
        case = self.case_dir
        try:
            has_data = polymesh.has_mesh(case) or bool(result_paths(case, include_zero=True))
        except (OSError, ValueError) as exc:
            QMessageBox.critical(self, "Import Mesh", f"Could not inspect old results: {exc}")
            return False
        if has_data:
            r = QMessageBox.question(self, "Import Mesh", "Replace the current mesh? All old "
                "time directories (including 0), processor folders and results will be removed.")
            if r != QMessageBox.Yes:
                return False
        if self.case_dir != case or self.runner.busy:
            return False
        try:
            self.graphics.wait()
            # wait() pumps Qt events. A different case or job can now be active.
            if self.case_dir != case or self.runner.busy:
                return False
            if not staged:
                self.writer().remove_results(include_zero=True)
        except (OSError, ValueError) as exc:
            QMessageBox.critical(self, "Import Mesh", f"Could not clear old results: {exc}")
            return False
        return True

    def _reset_mesh_results(self):
        self.model.iteration_count = 0
        self.model.last_solver = ""
        self.residual_history = []
        self.residual_plot.clear()
        self.report_values = {}
        self.report_points = {}
        for plot in self.report_plots.values():
            plot.clear()
        self.graphics.data = None
        self.bc_changed_since_run = False

    def generate_box_mesh(self):
        if not self.require_foam():
            return
        if self.case_dir is None:
            self.new_case()
            if self.case_dir is None:
                return
        dlg = BoxMeshDialog(self)
        if not dlg.exec():
            return
        if not self._confirm_replace_mesh():
            return
        p0, p1, cells, names, two_d, grading = dlg.values()
        w = self.writer()
        w.write_minimal_controldict()
        w.write_block_mesh(p0, p1, cells, names, two_d=two_d, grading=grading)
        self.console.write("Generating block mesh ...")
        mesh_case = self.case_dir

        def done(code):
            if self.case_dir != mesh_case:
                return
            if code == 0:
                self.after_mesh_read({}, display=True, announce=True, new_mesh=True)
            else:
                self.console.error("blockMesh failed - see log.blockMesh")
        self.runner.submit(FoamJob("blockMesh", [], log_name="log.blockMesh", on_done=done))

    def after_mesh_read(self, fluent_types: dict | None = None, display: bool = True,
                        announce: bool = True, *, new_mesh: bool = False):
        fluent_types = fluent_types or {}
        info = polymesh.read_mesh_info(self.case_dir)
        self.mesh_info = info
        self.patch_areas.clear()
        self._patch_areas_loaded = False
        old = {b.name: b for b in self.model.boundaries}
        new = []
        for p in info.patches:
            b = old.get(p.name)
            if b is None:
                zt = fluent_types.get(p.name) or guess_zone_type(p.name, p.type)
                b = BoundaryCondition(p.name, zt, p.type)
            b.mesh_type = p.type
            if p.type in CONSTRAINT_MESH_TYPES:
                b.zone_type = CONSTRAINT_MESH_TYPES[p.type]
            elif b.zone_type in ("empty", "cyclic", "wedge", "constraint"):
                b.zone_type = guess_zone_type(p.name, p.type)
            new.append(b)
        self.model.boundaries = new
        # patch_ignition is the Patch's fgmIgnition cell set, not a material zone
        zones = [z for z in info.cell_zones if z != self.AUTO_ZONE] or ["fluid"]
        oldz = {z.name: z for z in self.model.cell_zones}
        mat = self.model.materials[0].name
        self.model.cell_zones = [oldz.get(z) or CellZone(z, mat) for z in zones]
        if announce:
            c = self.console
            c.write("Reading mesh ... Done.")
            c.write(f"Mesh Size\n{'Level':>8}{'Cells':>12}{'Faces':>12}{'Nodes':>12}"
                    f"{'Partitions':>12}\n{0:>8}{info.n_cells:>12}{info.n_faces:>12}"
                    f"{info.n_points:>12}{1:>12}")
            c.write(f"{len(zones)} cell zone(s), {len(info.patches)} boundary zone(s)"
                    f"{', 2D (empty patches)' if info.is_2d else ''}:")
            for b in new:
                p = info.patch(b.name)
                c.write(f"    {b.name:<28} {b.zone_type:<18} (patch type {b.mesh_type}, "
                        f"{p.n_faces if p else 0} faces)")
            if fluent_types:
                c.write("Boundary types were taken from the MSH mesh zone types.")
            c.write("Check the boundary types under Setup > Boundary Conditions; use "
                    "Domain > Scale if the mesh is not in metres.")
        ready = False
        initialization_failed = False
        if new_mesh:
            self._reset_mesh_results()
            w = self.writer()
            try:
                w.initialize_properties_from_inlet()
                if w.fgm and w.table is None:
                    self.console.warn("New mesh loaded. Prepare the PDF table and initialize before running.")
                else:
                    w.write_all(write_fields=True)
                    self.model.last_solver = w.solver
                    ready = True
                    self.console.write("Old solution cleared; new mesh initialized at time 0.")
            except Exception as exc:
                initialization_failed = True
                self.console.error(f"New mesh initialization failed: {exc}. Initialize before running.")
                # Incomplete initial fields must not be treated as a restart checkpoint.
                w.remove_results(include_zero=True)
        if new_mesh:
            self.model.save(self.case_dir)
        self.dirty = True
        self.refresh_all()
        if new_mesh and self.model.run.cores > 1 and ready and _workbench_setup_case():
            self.console.write("MiHAD Workbench set-up case: the Solution cell decomposes its own copy; "
                               "no decomposition here.")
        elif new_mesh and self.model.run.cores > 1 and ready:
            if not self.inst or not self.inst.has_app("decomposePar"):
                self.console.error("decomposePar is unavailable; the new mesh has not been decomposed.")
            else:
                def decomposed(code):
                    if code == 0:
                        self.console.write("New mesh decomposed at time 0; Run starts from zero.")
                    else:
                        self.console.error("Time-zero decomposition failed. See log.decomposePar.")
                    if display:
                        self.graphics.reset_view_on_next_draw()
                        self.reload_graphics(mesh_view=True)
                self.runner.submit(_transfer_job(w, "decomposePar", ["-force", "-time", "0"],
                    log_name="log.decomposePar", on_done=decomposed))
                return
        if display:
            self.graphics.reset_view_on_next_draw()
            self.reload_graphics(mesh_view=True)
        if initialization_failed:
            return False

    def reload_graphics(self, time=None, mesh_view: bool = False, then=None, on_error=None,
                        mesh_surfaces: list[str] | None = None, live_snapshot=None):
        if self.case_dir is None or not polymesh.has_mesh(self.case_dir):
            if on_error:
                on_error()
            return
        self.graphics.zone_types = self._zone_types()
        self.graphics.user_surfaces = {s.name: s for s in self.model.surfaces}
        self._set_post_context()

        def after():
            if mesh_view:
                self.graphics.show_mesh(surfaces=mesh_surfaces, **{k: v for k, v in self.dialog_state.get(
                    "mesh", {}).items() if k in ("edges", "faces")})
            else:
                self.graphics.redraw()
            self.gtabs.setCurrentWidget(self.graphics)
            if then:
                then()
        snapshot = getattr(self, "_live_snapshot", None)
        if live_snapshot is None and snapshot is not None and self._pause_state in {"loading", "paused"}:
            token, ranks, snapshot_time = snapshot
            if time is None or time == snapshot_time:
                live_snapshot = (token, ranks)
                time = snapshot_time
        self.graphics.load(self.case_dir, time=time, then=after, on_error=on_error,
                           surface_only=mesh_view, live_snapshot=live_snapshot)

    def _set_post_context(self):
        w = self.writer()
        mat = self.model.fluid
        if w.fgm:
            # No constant-material fallback for PDF-mixture post-processing.
            rho = w.fgm_property("rho_kg_m3")
            mu = w.fgm_property("mu_Pa_s")
            cp = w.fgm_property("cp_J_kg_K")
            self.graphics.ctx = PostContext(incompressible=False, fgm=True,
                rho=rho if rho is not None else float("nan"),
                nu=mu / rho if mu is not None and rho else float("nan"),
                cp=cp if cp is not None else float("nan"),
                operating_pressure=self.model.general.operating_pressure)
        else:
            self.graphics.ctx = PostContext(incompressible=w.incompressible, rho=mat.density,
                nu=w.nu_ref(), operating_pressure=self.model.general.operating_pressure, cp=mat.cp)

    def _graphics_loaded(self, data):
        self.patch_areas = data.patch_areas()
        self._patch_areas_loaded = True
        if self.mesh_info is not None:
            self.mesh_info.bounds = data.bounds()
        self.pages["graphics"].refresh()

    def check_mesh(self):
        if not self.require_mesh() or not self.require_foam():
            return
        self.console.write("Domain Extents / mesh check (checkMesh -allGeometry -allTopology):")
        out = []

        def collect(line):
            out.append(line)
        self._collector = collect

        def done(code):
            self._collector = None
            self._summarise_checkmesh(out, code)
        self.runner.submit(FoamJob("checkMesh", ["-allGeometry", "-allTopology"],
                                   log_name="log.checkMesh", on_done=done, allow_fail=True))

    _collector = None

    def _summarise_checkmesh(self, lines, code):
        text = "\n".join(lines)
        fails = re.findall(r"\*\*\*(.*)", text)
        def grab(pat):
            m = re.search(pat, text)
            return m.group(1) if m else "?"
        nonorth = grab(r"Mesh non-orthogonality Max: ([\d.eE+-]+)")
        skew = grab(r"Max skewness = ([\d.eE+-]+)")
        ar = grab(r"Max aspect ratio = ([\d.eE+-]+)")
        vmin = grab(r"Min volume = ([\d.eE+-]+)")
        self.console.write("Mesh Quality summary:", "#1a4f8b")
        try:
            oq = math.cos(math.radians(float(nonorth)))
            self.console.write(f"  Maximum non-orthogonality = {nonorth} deg  "
                               f"(~ minimum orthogonal quality {oq:.4f})")
        except ValueError:
            self.console.write(f"  Maximum non-orthogonality = {nonorth}")
        self.console.write(f"  Maximum skewness (MiHAD CFD) = {skew}")
        self.console.write(f"  Maximum aspect ratio = {ar}")
        self.console.write(f"  Minimum cell volume = {vmin} m3")
        if "Mesh OK." in text:
            self.console.write("  Mesh OK. (no failed checks)", "#2e7d32")
        else:
            for f in fails:
                self.console.warn(f"  *** {f.strip()}")
            if code != 0:
                self.console.error("  checkMesh reported errors.")

    def mesh_quality(self):
        self.check_mesh()

    def mesh_info_report(self):
        if not self.require_mesh():
            return
        d = self.graphics.data
        info = self.mesh_info
        self.console.write("Mesh Info:", "#1a4f8b")
        if info:
            self.console.write(f"  Cells {info.n_cells}, faces {info.n_faces} "
                               f"(internal {info.n_internal_faces}), nodes {info.n_points}")
        if d is not None and d.internal is not None:
            st = mesh_statistics(d.internal)
            b = st["bounds"]
            self.console.write("  Domain Extents:")
            for i, ax in enumerate("xyz"):
                self.console.write(f"    {ax}-coordinate: min (m) = {b[2 * i]:.6e}, "
                                   f"max (m) = {b[2 * i + 1]:.6e}")
            self.console.write(f"  Volume statistics:\n    minimum volume (m3): {st['vmin']:.6e}"
                               f"\n    maximum volume (m3): {st['vmax']:.6e}"
                               f"\n      total volume (m3): {st['vtot']:.6e}")
            for n, a in sorted(self.patch_areas.items()):
                self.console.write(f"    area of {n:<26} {a:.6e} m2")

    def scale_mesh(self):
        if not self.require_mesh() or not self.require_foam():
            return
        b = self.graphics.data.bounds() if self.graphics.data else None
        dlg = ScaleDialog(b, self)
        if not dlg.exec():
            return
        f = dlg.factors()
        self.run_utility("transformPoints", ["-scale", f"({f[0]:g} {f[1]:g} {f[2]:g})"],
                         reload=True, title="Scaling mesh")

    def transform_mesh(self):
        if not self.require_mesh() or not self.require_foam():
            return
        dlg = TransformDialog(self)
        if not dlg.exec():
            return
        tr = dlg.tr.value()
        jobs = []
        if any(abs(x) > 0 for x in tr):
            jobs.append(["-translate", f"({tr[0]:g} {tr[1]:g} {tr[2]:g})"])
        if abs(dlg.angle.value()) > 0:
            ax = dlg.axis.value()
            jobs.append(["-rotate-angle", f"(({ax[0]:g} {ax[1]:g} {ax[2]:g}) {dlg.angle.value():g})"])
        for j in jobs:
            self.run_utility("transformPoints", j, reload=True)

    def run_utility(self, app: str, args: list[str], reload: bool = False, title: str = ""):
        if not self.require_case() or not self.require_foam():
            return
        if title:
            self.console.write(title + " ...")

        def done(code):
            if code == 0:
                self.console.write(f"{app}: done.")
                if reload and polymesh.has_mesh(self.case_dir):
                    self.mesh_info = polymesh.read_mesh_info(self.case_dir)
                    self.graphics.reset_view_on_next_draw()
                    self.reload_graphics()
            else:
                self.console.error(f"{app} failed (exit code {code}), see log.{app}")
        if app in ("decomposePar", "renumberMesh"):
            self.runner.submit(_transfer_job(self.writer(), app, args, log_name=f"log.{app}", on_done=done))
        else:
            self.runner.submit(FoamJob(app, args, log_name=f"log.{app}", on_done=done))

    def dlg_mesh_display(self):
        if not self.require_mesh():
            return
        names = self.graphics.surface_names() if self.graphics.data is not None else [
            patch.name for patch in self.mesh_info.patches if patch.type != "empty"]
        dlg = MeshDisplayDialog(names, self.dialog_state.get("mesh"), self)

        def disp(p):
            self.dialog_state["mesh"] = p
            if self.graphics.data is None:
                self.reload_graphics(mesh_view=True, mesh_surfaces=p["surfaces"])
            else:
                self.graphics.show_mesh(**p)
            self.gtabs.setCurrentWidget(self.graphics)
        dlg.display.connect(disp)
        dlg.exec()

    def highlight_zones(self, names: set[str]):
        if self.graphics.data is not None:
            self.graphics.highlight(names)

    # ================================================================== #
    # Setup editing
    # ================================================================== #
    def edit_model(self, key: str):
        if key == "energy":
            dlg = FluentDialog("Energy", self, help_text=
                               "Energy on selects a heRhoThermo solver (rhoSimpleFoam / "
                               "rhoPimpleFoam, or buoyant* with gravity). Temperature boundary "
                               "conditions become available on the Thermal tabs.")
            cb = QCheckBox("Energy Equation")
            cb.setChecked(self.model.models.energy)
            dlg.body.addWidget(cb)
            if dlg.exec():
                old = self.writer().solver
                if not cb.isChecked() and self.model.models.fgm_on:
                    QMessageBox.information(self, "Energy", "The FGM species model needs the "
                                            "energy equation (absolute enthalpy ha). Switch the "
                                            "species model off first.")
                    return
                self.model.models.energy = cb.isChecked()
                if not cb.isChecked() and self.model.general.solver_type == "density-based":
                    self.model.general.solver_type = "pressure-based"
                    self.console.write("Density-based solver needs energy - switched to "
                                       "pressure-based.")
                if not cb.isChecked() and self.model.fluid.density_method != "constant":
                    self.model.fluid.density_method = "constant"
                    self.console.write("Material density set to constant (energy off).")
                self.solver_family_changed(old)
                self.set_dirty()
                self.refresh_all()
        elif key == "species":
            self.edit_species()
        elif key == "dpm":
            self.edit_dpm()
        elif key == "ignition":
            self.edit_ignition()
        elif key == "viscous":
            dlg = ViscousDialog(self.model.models.viscous, self.model.models.energy, self,
                                fgm=self.model.models.fgm_on)
            if dlg.exec():
                self.model.models.viscous = dlg.result()
                self.console.write(f"Viscous model: {self.model.models.viscous.label()} -> "
                                   f"{self.writer().turbulence_properties()}")
                self.set_dirty()
                self.refresh_all()
        else:
            QMessageBox.information(self, "Models", f"The {key} model is not available in this "
                                                    "version of FoamStudio.\nRadiation and "
                                                    "multiphase (VOF) are planned.")

    def solver_family_changed(self, old: str):
        new = self.writer().solver
        if new != old:
            self.console.write(f"MiHAD CFD application: {old} -> {new}", "#2f5f8f")
            fam = lambda s: "buoyant" if s.startswith("buoyant") else (
                "rho" if s.startswith("rho") else "inc")
            if fam(new) != fam(old):
                self.apply_recommended_controls(announce=True)
        self.refresh_all()

    def apply_recommended_controls(self, announce: bool = False):
        w = self.writer()
        w.apply_recommended_controls()
        if announce:
            c = self.model.controls
            self.console.write(f"Under-relaxation factors set for {w.solver} "
                               f"({self.model.methods.p_v_coupling}): pressure {c.urf_pressure}, "
                               f"momentum {c.urf_momentum}, turbulence {c.urf_turbulence}, "
                               f"energy {c.urf_energy}")
        self.set_dirty()
        self.pages["controls"].refresh()

    def show_pdf_material(self):
        dlg = FluentDialog("PDF Mixture Properties", self, buttons=("Close",))
        note = QLabel("Partially Premixed Combustion: gas-mixture thermophysical properties "
                      "are obtained from the PDF table at the local mixture fraction, variance, "
                      "progress and enthalpy. Constant material properties are not used.\n"
                      "The ranges below cover the table; they are not editable constants.")
        note.setWordWrap(True)
        dlg.body.addWidget(note)
        table = self.writer().table
        if table is None:
            dlg.body.addWidget(QLabel("PDF table not available. Generate or import it in Species before initialization."))
        else:
            source = QLabel(f"PDF table: {table.path}")
            source.setWordWrap(True)
            dlg.body.addWidget(source)
            for label, column, unit in (
                ("Temperature", "T_K", "K"), ("Density", "rho_kg_m3", "kg/m3"),
                ("Specific heat Cp", "cp_J_kg_K", "J/kg/K"),
                ("Specific heat Cv", "cv_J_kg_K", "J/kg/K"),
                ("Dynamic viscosity", "mu_Pa_s", "Pa s"),
                ("Thermal conductivity", "lambda_W_m_K", "W/m/K"),
                ("Enthalpy", "h_J_kg", "J/kg")):
                if column in table.names:
                    values = table.values[..., table.col(column)]
                    text = f"{float(np.min(values)):.6g} ... {float(np.max(values)):.6g} {unit}"
                elif column == "cv_J_kg_K":
                    text = "Derived during table preparation: Cv = Cp - R (R from PDF species)"
                else:
                    text = "Not present in this PDF table"
                dlg.body.addWidget(QLabel(f"{label}: {text}"))
        dlg.resize(650, 400)
        dlg.exec()

    def edit_material(self, name: str | None):
        if self.model.models.fgm_on:
            self.show_pdf_material()
            return
        mat = self.model.material(name) if name else self.model.fluid
        dlg = MaterialDialog(mat, self.model.models.energy,
                             [m.name for m in self.model.materials], self)
        if not dlg.exec():
            return
        new = dlg.result()
        if new.density_method != "constant" and not self.model.models.energy:
            r = QMessageBox.question(self, "Materials", f"Density method '{new.density_method}' "
                                                        "requires the Energy equation. Enable "
                                                        "Energy now?")
            if r == QMessageBox.Yes:
                old = self.writer().solver
                self.model.models.energy = True
                self.solver_family_changed(old)
            else:
                new.density_method = "constant"
        idx = next((i for i, m in enumerate(self.model.materials) if m.name == mat.name), None)
        if new.name != mat.name and any(m.name == new.name for m in self.model.materials):
            # changing to a material that already exists: overwrite it
            self.model.materials = [m for m in self.model.materials if m.name != new.name]
            idx = next((i for i, m in enumerate(self.model.materials) if m.name == mat.name),
                       None)
        if idx is None:
            self.model.materials.append(new)
        else:
            old_name = self.model.materials[idx].name
            self.model.materials[idx] = new
            for z in self.model.cell_zones:
                if z.material == old_name:
                    z.material = new.name
        self.console.write(f"Material {new.name}: density {new.density_method} "
                           f"{new.density:g} kg/m3, mu {new.mu:g} kg/m-s, cp {new.cp:g}, "
                           f"k {new.k:g}")
        self.set_dirty()
        self.refresh_all()

    def edit_cell_zone(self, name: str):
        z = next((z for z in self.model.cell_zones if z.name == name), None)
        if z is None:
            return
        dlg = CellZoneDialog(z, [m.name for m in self.model.materials],
                             self.model.models.energy, self)
        if dlg.exec():
            idx = self.model.cell_zones.index(z)
            self.model.cell_zones[idx] = dlg.result()
            self.set_dirty()
            self.refresh_all()

    def edit_boundary(self, name: str):
        b = self.model.boundary(name)
        if b is None:
            return
        if b.mesh_type == "cyclic":
            self.edit_cyclic(name)
            return
        if b.is_constraint and b.zone_type != "symmetry":
            QMessageBox.information(self, "Boundary Conditions",
                                    f"{name} is a '{b.mesh_type}' patch - its conditions follow "
                                    "the mesh patch type and need no input. Particles cross it "
                                    "as the patch type dictates.")
            return
        dlg = BoundaryDialog(b, self.model.models.energy, self.model.models.viscous, self,
                             fgm=self.model.models.fgm_on, table=self.fgm_table(),
                             dpm=self.model.models.dpm)
        if dlg.exec():
            idx = self.model.boundaries.index(b)
            self.model.boundaries[idx] = dlg.result()
            particle = dlg.dpm_result()
            if particle is not None:
                self.model.models.dpm.wall_interactions[name] = particle
            self.set_dirty()
            self.refresh_all()
            self.pages["boundaries"].select(name)

    def edit_cyclic(self, name: str):
        from .dialogs.cyclic_dialog import edit_cyclic
        edit_cyclic(self, name)

    def dlg_operating(self):
        dlg = OperatingDialog(self.model.general, self)
        if dlg.exec():
            old = self.writer().solver
            self.model.general = dlg.result()
            self.solver_family_changed(old)
            self.set_dirty()
            self.refresh_all()

    # ================================================================== #
    # Solution set-up
    # ================================================================== #
    def _surface_choices(self) -> tuple[list[str], list[str]]:
        surfs = [b.name for b in self.model.boundaries if b.zone_type not in ("empty",)]
        walls = [b.name for b in self.model.boundaries if b.zone_type == "wall"]
        return surfs, walls

    def new_report(self, kind: str, op: str):
        n = 1
        names = [r.name for r in self.model.reports]
        while f"report-def-{n}" in names:
            n += 1
        default_field = "T" if self.model.models.energy else "p"
        rep = ReportDefinition(f"report-def-{n}", kind, op, default_field)
        if kind == "force":
            rep.quantity = "F"
        surfs, walls = self._surface_choices()
        dlg = ReportDefDialog(rep, surfs, walls, names, self)
        if dlg.exec():
            self.model.reports.append(dlg.result())
            self.set_dirty()
            self.refresh_all()

    def edit_report(self, name: str):
        rep = next((r for r in self.model.reports if r.name == name), None)
        if rep is None:
            return
        surfs, walls = self._surface_choices()
        others = [r.name for r in self.model.reports if r.name != name]
        dlg = ReportDefDialog(rep, surfs, walls, others, self)
        if dlg.exec():
            idx = self.model.reports.index(rep)
            self.model.reports[idx] = dlg.result()
            self.set_dirty()
            self.refresh_all()

    def residual_equations(self) -> list[str]:
        eqs = ["continuity", "x-velocity", "y-velocity"]
        if not (self.mesh_info and self.mesh_info.is_2d):
            eqs.append("z-velocity")
        if self.model.models.energy:
            eqs.append("energy")
        v = self.model.models.viscous
        if v.model in ("k-epsilon", "k-omega"):
            eqs.append("k")
        if v.model == "k-epsilon":
            eqs.append("epsilon")
        if v.model == "k-omega":
            eqs.append("omega")
        if v.model == "spalart-allmaras":
            eqs.append("nut")
        if self.model.models.fgm_on:
            eqs += ["fmean", "fvar", "premixc"]
        return eqs

    def dlg_residuals(self):
        dlg = ResidualDialog(self.model.residuals, self.residual_equations(), self)
        if dlg.exec():
            self.model.residuals = dlg.result()
            self.set_dirty()
            self.refresh_all()

    def _set_init(self, method: str):
        self.model.init.method = method
        self.set_dirty()
        self.show_page("initialization")

    def init_from_zone(self, name: str):
        b = self.model.boundary(name)
        if b is None:
            return
        w = self.writer()
        i = self.model.init
        if b.zone_type == "velocity-inlet":
            if b.vel_spec == "components":
                i.velocity = list(b.vel_vec)
            else:
                i.velocity = self._inlet_direction(name, b.vel_mag)
        elif b.zone_type == "mass-flow-inlet":
            i.velocity = self._inlet_direction(name, w.ref_velocity(b))
        if b.zone_type in ("pressure-outlet", "pressure-inlet"):
            i.gauge_pressure = b.gauge_pressure
        else:
            i.gauge_pressure = 0.0
        if b.is_inlet or b.is_outlet:
            tv = w.turbulence_values(b)
            i.epsilon, i.nutilda = tv["epsilon"], tv["nuTilda"]
            i.temperature = b.temperature
            i.mixture_fraction = b.mixture_fraction
            i.mixture_variance = b.mixture_variance
            i.progress = b.progress
        self.console.write(f"Initial values computed from zone {name}: U = {i.velocity}, "
                           f"T = {i.temperature:g}")
        self.set_dirty()

    def _inlet_direction(self, name: str, mag: float) -> list[float]:
        d = self.graphics.data
        if d is not None and name in d.patches:
            try:
                from ..core.integrals import _areas_normals
                a, n = _areas_normals(d.patches[name])
                nn = -(n * a[:, None]).sum(axis=0)
                nn /= max(np.linalg.norm(nn), 1e-30)
                return [float(mag * c) for c in nn]
            except Exception:  # noqa: BLE001
                pass
        return [mag, 0.0, 0.0]

    def check_case(self):
        msgs = self.writer().check()
        dlg = FluentDialog("Case Check", self, buttons=("Close",))
        from PySide6.QtWidgets import QListWidget, QListWidgetItem
        lst = QListWidget()
        if not msgs:
            lst.addItem(QListWidgetItem(icon("check"), "No problems found."))
        for lv, t in msgs:
            ico = {"error": "stop", "warning": "light", "info": "info"}[lv]
            lst.addItem(QListWidgetItem(icon(ico), f"{lv.upper()}: {t}"))
            (self.console.error if lv == "error" else
             self.console.warn if lv == "warning" else self.console.write)(f"{lv}: {t}")
        dlg.body.addWidget(QLabel(f"MiHAD CFD application: <b>{self.writer().solver}</b>"))
        dlg.body.addWidget(lst)
        dlg.resize(620, 300)
        dlg.exec()

    def initialize(self):
        if self._stop_paused_then_discard("Initialize", self.initialize):
            return
        if self.runner.busy:
            QMessageBox.warning(self, "Initialize", "A calculation is running. Interrupt it first: a paused "
                                                    "calculation is stopped and initialized here.")
            return
        if not self.require_mesh() or not self.require_foam():
            return
        if self.fgm_prepare_then(self.initialize):
            return
        w = self.writer()
        w.initialize_properties_from_inlet()
        errs = [t for lv, t in w.check() if lv == "error"]
        if errs:
            QMessageBox.warning(self, "Initialize", "\n".join(errs))
            return
        for warning in w.fgm_pressure_warnings():
            self.console.warn(warning)
        if not self.confirm_discard_results("Initialize"):
            return
        page = self.pages["initialization"]
        hybrid = self.model.init.method == "hybrid" and w.incompressible
        if hybrid and not self.inst.has_app("potentialFoam"):
            page.set_initialization_status("Hybrid initialization requires potentialFoam.")
            return
        page.set_initialization_status("Writing initial solution fields...", running=True)
        if not self.model.managed:
            self.model.managed = True
        try:
            initial = self.model.init
            inlet_name = w.initialize_properties_from_inlet()
            if inlet_name:
                self.console.write(f"Initial properties from {inlet_name}: T = {initial.temperature:.6g} K, "
                                   f"k = {initial.k:.6g}, epsilon = {initial.epsilon:.6g}, "
                                   f"omega = {initial.omega:.6g}")
            w.remove_results()
            self._clear_run_state()
            w.write_all(write_fields=True)
        except Exception as exc:  # noqa: BLE001
            page.set_initialization_status("Initialization failed while writing the case.")
            QMessageBox.critical(self, "Initialize", f"Could not write the case:\n{exc}")
            return
        self.model.iteration_count = 0
        self.model.last_solver = w.solver
        self.residual_plot.clear()
        self.residual_history = []
        for p in self.report_plots.values():
            p.clear()
        self.report_values = {}
        self.report_points = {}
        self.bc_changed_since_run = False
        self._restart_field_baseline = w.restart_field_signature()
        self.model.save(self.case_dir)
        self.dirty = False
        self._update_title()
        if hybrid:
            page.set_initialization_status("Running hybrid initialization...", running=True)
            self.console.write("Initialize using the hybrid initialization method "
                               "(potentialFoam) ...")

            def done(code):
                if code == 0:
                    page.set_initialization_status("Hybrid initialization complete. Ready to calculate.", success=True)
                    self.console.write("Hybrid initialization complete.", "#176447")
                else:
                    page.set_initialization_status("Hybrid initialization failed. Standard fields are available.")
                    self.console.error("potentialFoam failed - standard initialization kept.")
                self.reload_graphics()
            self.runner.submit(FoamJob("potentialFoam", ["-writep"], log_name="log.potentialFoam",
                                       on_done=done, allow_fail=True))
        else:
            page.set_initialization_status("Standard initialization complete. Ready to calculate.", success=True)
            self.console.write("Initialization complete (uniform fields written to 0/).", "#176447")
            self.reload_graphics()
        self.pages["run-calculation"].refresh()

    # ---- discarding the results (Initialize / Reset) ------------------------
    RUN_FILES = (SESSION_FILE, LIVE_FRAME_FILE, RES_FILE)

    def _has_run_results(self) -> bool:
        return bool(self.case_dir is not None and (self._results_exist() or self.model.iteration_count > 0
                                                   or self.residual_history))

    def _set_write_interval(self, value: int):
        """Change writeInterval of the running case (runTimeModifiable: read at the next step)."""
        p = self.case_dir / "system" / "controlDict" if self.case_dir is not None else None
        try:
            text = p.read_text(encoding="utf-8")
            new, n = re.subn(r"^(\s*writeInterval\s+)[^;]*;", lambda m: f"{m.group(1)}{int(value)};",
                             text, count=1, flags=re.M)
            if n:
                tmp = p.with_name(p.name + ".tmp")
                tmp.write_text(new, encoding="utf-8")
                os.replace(tmp, p)
        except (OSError, AttributeError) as exc:
            self.console.warn(f"Spray: could not schedule the final write ({exc}).")

    def confirm_discard_results(self, title: str) -> bool:
        """Ask before the results are deleted. True when there is nothing to delete or the user agrees."""
        if self.solver_running or self.runner.busy:
            QMessageBox.warning(self, title, "A calculation is running. Interrupt it first: a paused calculation "
                                             "is stopped and reset here.")
            return False
        if not self._has_run_results() or self._discard_confirmed:
            return True
        it = self.model.iteration_count
        r = QMessageBox.question(
            self, title,
            "The current results will be deleted:\n\n"
            "  \u2022 solution data (time folders > 0 and processor folders)\n"
            f"  \u2022 iteration count ({it}), residual and report plots, live view\n"
            "  \u2022 solver logs (log.*) and the console\n\n"
            "This cannot be undone. Continue?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        return r == QMessageBox.Yes

    def _clear_run_state(self):
        """Everything of the previous runs except the case setup and 0/: counters, plots, live view,
        saved session, solver logs and the console."""
        ig = self.model.models.ignition
        auto_off = ig.enabled and ig.shape == "cellZone"   # its start time belongs to the discarded run
        if auto_off:
            ig.enabled = False
        self.model.iteration_count = 0
        self.residual_history = []
        self.residual_plot.clear()
        for p in self.report_plots.values():
            p.clear()
        self.report_values = {}
        self.report_points = {}
        for k in list(getattr(self, "live_tabs", {})):
            self._remove_live_tab(k)
        self._live_tabs_closed = set()
        self._live_last = None
        self._live_saved = None
        self._livefield_arm = False
        # Graphics tab: drop the old (live) display; the next reload draws the mesh.
        g = self.graphics
        g._live_frame = None
        g._live_items = {}
        g._live_droplets = None
        self._live_drop_key = None
        if self.case_dir is not None:
            for f in (self.case_dir / "postProcessing" / "liveDroplets").glob("*"):
                try:
                    f.unlink()
                except OSError:
                    pass
        g.current = ("mesh", {})
        try:
            g._reset_scene()
            g.plotter.render()
        except Exception:  # noqa: BLE001 - a display problem must never stop the reset
            pass
        g.reset_view_on_next_draw()
        if self.case_dir is not None:
            files = [self.case_dir / n for n in self.RUN_FILES] + list(self.case_dir.glob("log.*"))
            for f in files:
                try:
                    if f.is_file() and not f.is_symlink():
                        f.unlink()
                except OSError as exc:
                    self.console.warn(f"Could not delete {f.name}: {exc}")
        self.console.clear()
        if auto_off:
            self.console.write("Automatic patch switched off (results reset); apply it again from Patch.")

    def reset_solution(self):
        """Solution > Initialization > Reset: initial values back to their defaults and, after
        confirmation, the results of the previous runs deleted."""
        if self._stop_paused_then_discard("Reset", self.pages["initialization"].reset):
            return False
        if not self.confirm_discard_results("Reset"):
            return False
        had = self._has_run_results()
        if had:
            try:
                self.writer().remove_results()
            except Exception as exc:  # noqa: BLE001
                QMessageBox.critical(self, "Reset", f"Could not delete the results:\n{exc}")
                return False
            self._clear_run_state()
            self.model.save(self.case_dir)
            self.console.write("Solution reset: results, iteration count, plots and logs deleted.")
            self.reload_graphics(mesh_view=True)
            self.pages["run-calculation"].refresh()
        return True

    def dlg_patch(self):
        if not self.require_mesh() or not self.require_foam():
            return
        w = self.writer()
        if w.latest_time_dir() is None:
            QMessageBox.information(self, "Patch", "Initialize the solution first.")
            return
        fields = [("p", "Pressure (gauge) [Pa]"), ("U", "Velocity [m/s]")]
        if self.model.models.fgm_on:
            fields[:0] = [("C", "Progress Variable (c = 1 burnt, ignition)"),
                          ("Zmean", "Mean Mixture Fraction"),
                          ("Zvar", "Mixture Fraction Variance")]
        elif self.model.models.energy:
            fields.insert(0, ("T", "Temperature [K]"))
        for f in w.turbulence_fields():
            if f != "nut":
                fields.append((f, f))
        b = self.graphics.data.bounds() if self.graphics.data else None
        state = self.dialog_state.setdefault("patch", {})
        try:
            dt = w.spray_time_step() if w.spray else float(self.model.run.time_step)
        except Exception:
            dt = None
        dlg = PatchDialog(fields, self.model.regions, values=state.get("values"),
                          selected=state.get("selected"), bounds=b, parent=self, time_step=dt,
                          iterations=state.get("iterations", 50), auto_status=self._auto_patch_status())

        def remember():
            state["values"] = dict(dlg.values)
            state["selected"] = [r.name for r in dlg.selected_regions()]
            state["iterations"] = dlg.auto_n.value()

        def regions_changed(regions):
            self.model.regions = list(regions)
            self._set_dirty_keep_fields()
            remember()

        def busy():
            if self.runner.busy or self.solver_running:
                QMessageBox.warning(dlg, "Patch", "A job is running. Patch after it finishes "
                                                  "(or Interrupt it: a paused calculation can be patched).")
                return True
            return False

        def run_patch(spec):
            remember()
            if self._can_patch_paused():
                self._stop_paused_for_patch(lambda: run_patch(spec))
                return
            if busy():
                return
            self._run_patch(spec, dlg)

        def stop_auto():
            ig = self.model.models.ignition
            if ig.enabled and ig.shape == "cellZone":
                ig.enabled = False
                self._set_dirty_keep_fields()
                self.console.write("Automatic patch switched off.")
            dlg.set_auto_status(self._auto_patch_status())

        dlg.patch.connect(run_patch)
        dlg.stop_auto.connect(stop_auto)
        dlg.regions_changed.connect(regions_changed)
        dlg.finished.connect(lambda *_: remember())
        dlg.exec()

    AUTO_ZONE = "patch_ignition"

    # ---- Patch while the calculation is paused ------------------------------
    # The paused solver keeps its fields in memory and reads fgmIgnitionProperties and the cell zones
    # only at start-up, so a patch cannot reach it. Patch therefore asks the paused solver to write its
    # fields and exit (the same checkpoint as closing a paused calculation), applies the patch to that
    # time, and Resume starts the solver again from the patched fields up to the end of the paused run.
    def _can_patch_paused(self) -> bool:
        return (self._pause_state == "paused" and self._pause_file is not None
                and self.runner.busy and not self._watch_external)

    def _paused_run_end(self) -> dict | None:
        """endTime / deltaT of the paused run (controlDict), so Resume runs only what was left."""
        try:
            text = (self.case_dir / "system" / "controlDict").read_text(encoding="utf-8")
            end = float(re.search(r"(?m)^\s*endTime\s+([^;\s]+)\s*;", text).group(1))
            dt = float(re.search(r"(?m)^\s*deltaT\s+([^;\s]+)\s*;", text).group(1))
        except (OSError, AttributeError, ValueError):
            return None
        return {"end": end, "dt": dt} if dt > 0 else None

    def _stop_paused_then(self, then, resume: bool, note: str) -> bool:
        """Ask the paused solver to write its fields and exit; *then* runs once it has exited. *resume*:
        Resume afterwards continues the paused run (Patch); otherwise the run ends (Reset / Initialize)."""
        pause = self._pause_file
        try:
            pause.with_name(pause.name + "-stop").touch()
        except OSError as exc:
            self.console.error(f"Could not stop the paused solver: {exc}")
            return False
        self._patch_resume = self._paused_run_end() if resume else None
        self._after_solver_exit = then
        self._after_exit_resume = resume
        self._pause_state = "patching"
        self._busy_changed(True)
        self.console.write(note)
        return True

    def _stop_paused_for_patch(self, then) -> bool:
        at = f" at time {self._paused_time}" if self._paused_time else ""
        return self._stop_paused_then(then, True, f"Patch: the paused solver writes its fields{at} and exits; "
                                      "the patch is applied to them and Resume continues from the patched fields.")

    def _stop_paused_then_discard(self, title: str, then) -> bool:
        """Reset / Initialize while the calculation is paused: after confirmation the paused solver is stopped
        and *then* (Reset / Initialize) runs without asking again. True when the call was handled here."""
        if not self._can_patch_paused():
            return False
        r = QMessageBox.question(
            self, title,
            "The calculation is paused. The paused solver will be stopped and the current results deleted:\n\n"
            "  \u2022 solution data (time folders > 0 and processor folders)\n"
            f"  \u2022 iteration count ({self.model.iteration_count}), residual and report plots, live view\n"
            "  \u2022 solver logs (log.*) and the console\n\n"
            "This cannot be undone. Continue?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if r != QMessageBox.Yes:
            return True

        def go():
            self._discard_confirmed = True
            try:
                then()
            finally:
                self._discard_confirmed = False

        self._stop_paused_then(go, False, f"{title}: stopping the paused solver first ...")
        return True

    def _run_after_solver_exit(self):
        if self.runner.busy:                 # remaining steps of the job chain
            QTimer.singleShot(200, self._run_after_solver_exit)
            return
        then, self._after_solver_exit = self._after_solver_exit, None
        target, self._stop_target = self._stop_target, None
        if then is None:
            return
        if self._memory_pause and target is not None and getattr(self, "_after_exit_resume", True):
            try:
                if isinstance(self, QMainWindow):
                    check_before_close(self, target)
                else:
                    check_stop(target)
            except (OSError, RuntimeError, ValueError) as exc:
                self._patch_resume = None
                self._busy_changed(False)
                message = (f"The solver exited, but its checkpoint could not be verified, so the patch was "
                           f"not applied.\n{exc}")
                self.console.error(message)
                QMessageBox.critical(self, "Patch", message)
                return
        then()
        self._busy_changed(self.runner.busy)

    def _auto_patch_status(self) -> str:
        ig = self.model.models.ignition
        if not (ig.enabled and ig.shape == "cellZone"):
            return ""
        regs = ", ".join(ig.regions) or ig.zone
        return (f"On: {regs}; C (normalized) = {ig.progress:g}, Zmean = {ig.mixture_fraction:g}, every iteration "
                f"from t = {ig.start_time:g} s to {ig.start_time + ig.duration:g} s.")

    def _patch_time_dirs(self) -> tuple[list[Path], str | None]:
        """Time folders a patch must change: the latest time of every processor folder of a decomposed run
        (the next Calculate continues from them), else the latest serial time."""
        procs = sorted(self.case_dir.glob("processor[0-9]*"))
        ptimes = [d.name for d in procs[0].iterdir() if d.is_dir() and _is_time_name(d.name)] if procs else []
        if ptimes:
            latest = max(ptimes, key=float)
            try:                                # spray: a time without injection history is not used
                restart = self.writer().parallel_restart_time(len(procs))
            except (ValueError, OSError):
                restart = None
            if restart is not None and restart in ptimes:
                latest = restart
            return [p / latest for p in procs], latest
        t = self.writer().latest_time_dir()
        return ([self.case_dir / t] if t is not None else []), t

    def _submit_set_fields(self, dict_path: Path, on_done):
        """setFields on the latest time (controlDict startFrom latestTime for the job, then restored); in
        parallel on the processor folders of a decomposed run."""
        dirs, latest = self._patch_time_dirs()
        cdict = self.case_dir / "system" / "controlDict"
        saved = cdict.read_text(encoding="utf-8") if cdict.exists() else None
        if saved is not None:
            text = re.sub(r"(?m)^(\s*startFrom\s+)[^;]*;", r"\1latestTime;", saved, count=1)
            if latest is not None and any(d.parent.name.startswith("processor") for d in dirs):
                # the checkpoint the next Calculate continues from (can be older than the newest folder)
                text = re.sub(r"(?m)^(\s*startFrom\s+)[^;]*;", r"\1startTime;", text, count=1)
                text, n = re.subn(r"(?m)^(\s*startTime\s+)[^;]*;", lambda m: f"{m.group(1)}{latest};",
                                  text, count=1)
                if not n:
                    text = re.sub(r"(?m)^(\s*startFrom\s+startTime;)", lambda m: f"{m.group(1)}\nstartTime       "
                                  f"{latest};", text, count=1)
            cdict.write_text(text, encoding="utf-8")

        def done(code):
            if saved is not None:
                cdict.write_text(saved, encoding="utf-8")
            on_done(code)

        args = ["-dict", to_native_path(dict_path)]
        procs = [d.parent for d in dirs if d.parent.name.startswith("processor")]
        if not procs:
            self.runner.submit(FoamJob("setFields", args, log_name="log.setFields", on_done=done))
            return
        self.console.write(f"Patch: decomposed case, patching the processor folders at time {latest} "
                           f"({len(procs)} processes).")
        inst, case = self.inst, to_native_path(self.case_dir)
        self.runner.submit(FoamJob("setFields", ["-n", str(len(procs)), to_native_path(inst.exe("setFields")),
                                                 "-parallel", *args, "-case", case],
                                   program=str(inst.mpi_bin / "mpiexec.exe"), env=inst.environment(),
                                   add_case_arg=False, log_name="log.setFields", on_done=done,
                                   **({"inherit_environment": False}
                                      if "inherit_environment" in getattr(FoamJob, "__dataclass_fields__", {})
                                      else {})))

    def _set_dirty_keep_fields(self):
        """Patch / region edits: unsaved, but no boundary or field-defining setting changed, so the next
        Calculate must not rebuild the processor folders from the (unpatched) root case."""
        bc = self.bc_changed_since_run
        self.set_dirty()
        self.bc_changed_since_run = bc

    def _auto_patch_check(self, spec: dict, parent) -> dict | None:
        """Automatic patch (fgmIgnition) settings of a Patch, None (after a message) when not possible."""
        w = self.writer()
        vals = spec["values"]
        if w.solver != "simpleSprayFGMFOAM":
            QMessageBox.warning(parent, "Patch", "Automatic patch is applied by simpleSprayFGMFOAM (FGM with "
                                                 "spray, steady carrier) only.")
            return None
        z, zv, c = float(vals["Zmean"]), float(vals.get("Zvar", 0.0)), float(vals["C"])
        try:
            t = w.require_table()
            cu, cb = t.progress_bounds(z, zv)
            st = w.patch_state(vals)
        except Exception as exc:
            QMessageBox.warning(parent, "Patch", str(exc))
            return None
        if not (0 <= z <= 1 and 0 <= c <= 1 and 0 <= zv <= z * (1 - z)):
            QMessageBox.warning(parent, "Patch", "0 <= Zmean <= 1, 0 <= C <= 1 and 0 <= Zvar <= Zmean(1-Zmean) "
                                                 "are required.")
            return None
        if cb - cu <= 1e-12:
            QMessageBox.warning(parent, "Patch", f"Zmean = {z:g} is not combustible in the FGM table "
                                                 "(burnt and unburnt progress are equal): choose another value.")
            return None
        return {"z": z, "zv": zv, "c": c, "st": st, "n": int(spec["iterations"]), "dt": w.spray_time_step()}

    def _remove_markers(self, dirs):
        from ..core import patchzone as pz
        for d in dirs:
            try:
                pz.remove_marker(d)
            except OSError as exc:
                self.console.warn(f"Patch: could not delete the temporary {pz.MARKER} in {d}: {exc} "
                                  "(harmless, the solver does not read it).")

    def _mark_patch_cells(self, spec: dict, then, extra: dict | None = None, parent=None) -> bool:
        """setFields marks the cells of the Patch regions (the solver's cell-centre test) in a copy of a
        scalar field, also setting the *extra* values (U) there. then(dirs, cells, sizes, global_cells,
        latest): marked cells per patched time folder, their cell counts and, for a decomposed case, the
        global cell labels."""
        from ..core import patchzone as pz
        w = self.writer()
        parent = parent or self
        dirs, latest = self._patch_time_dirs()
        if not dirs:
            QMessageBox.information(parent, "Patch", "Initialize the solution first.")
            return False
        try:
            for d in dirs:
                pz.make_marker(d, pz.marker_template(d))
            regs = [dict(dataclasses.asdict(r), values={pz.MARKER: pz.MARK, **(extra or {})})
                    for r in spec["regions"]]
            path = w.write_set_fields_dict(regs, name="setFieldsDict.patchZone")
        except Exception as exc:
            self._remove_markers(dirs)
            QMessageBox.warning(parent, "Patch", f"Could not prepare the patch:\n{exc}")
            return False

        def done(code):
            try:
                if code:
                    raise RuntimeError("setFields failed (see log.setFields).")
                cells = [pz.marked_cells(d) for d in dirs]
                sizes = [pz.marker_size(d) for d in dirs]
                glob = None
                if any(d.parent.name.startswith("processor") for d in dirs):
                    glob = [pz.proc_addressing(d.parent / "constant" / "polyMesh")[c] for d, c in zip(dirs, cells)]
            except Exception as exc:  # noqa: BLE001
                self._remove_markers(dirs)
                self.console.error(f"Patch: {exc}")
                return
            self._remove_markers(dirs)
            try:
                then(dirs, cells, sizes, glob, latest)
            except Exception as exc:  # noqa: BLE001 - report, never leave the dialog in a half state
                self.console.error(f"Patch: {exc}")

        self._submit_set_fields(path, done)
        return True

    def _run_patch(self, spec: dict, dlg=None):
        """Patch: the larger value wins in the selected regions (C as normalized progress), in every
        patched time folder and, for a decomposed case, also in the root case's copy of that time (a later
        decomposePar keeps the patch). With "Patch every iteration" the same cells become the fgmIgnition
        cell zone."""
        import numpy as np
        w = self.writer()
        parent = dlg or self
        values = dict(spec["values"])
        auto = None
        if spec.get("auto"):
            auto = self._auto_patch_check(dict(spec, iterations=spec["auto"]), parent)
            if auto is None:
                return
        vals = ", ".join(f"{k} = {v}" for k, v in values.items())
        names = [r.name for r in spec["regions"]]
        self.console.write(f"Patching {vals} in {', '.join(names)} (a cell keeps a larger value) ...")
        extra = {"U": values["U"]} if "U" in values else None

        def then(dirs, cells, sizes, glob, latest):
            scal = {k: v for k, v in values.items() if k != "U"}
            changed = sum(w.apply_patch_max(d, c, n, scal) for d, c, n in zip(dirs, cells, sizes))
            root = self.case_dir / str(latest) if latest is not None else None
            if glob is not None and root is not None and root.is_dir() and any(root.glob("*")):
                gcells = np.unique(np.concatenate(glob)) if glob else np.zeros(0, np.int64)
                try:
                    w.apply_patch_max(root, gcells, int(sum(sizes)), scal)
                except Exception as exc:  # noqa: BLE001
                    self.console.warn(f"Patch: the root case copy of time {latest} was not patched ({exc}); "
                                      "use Results > Reconstruct Case before changing boundary conditions.")
            total = int(sum(len(c) for c in cells))
            self.console.write(f"Patch done: {total} cells in the regions, {changed} changed "
                               f"(the others already had larger values).")
            if auto is not None:
                self._enable_auto_patch(spec, auto, dirs, cells, glob, latest, dlg)
            self.reload_graphics()

        self._mark_patch_cells(spec, then, extra=extra, parent=parent)

    def _start_auto_patch(self, spec: dict, dlg=None):
        """Automatic patch only (no field change now): the selected regions become a cellZone and the
        solver's fgmIgnition raises C and Zmean there every iteration for the given duration."""
        parent = dlg or self
        auto = self._auto_patch_check(spec, parent)
        if auto is None:
            return
        names = [r.name for r in spec["regions"]]
        self.console.write(f"Automatic patch: building cell zone '{self.AUTO_ZONE}' from {', '.join(names)} ...")
        self._mark_patch_cells(
            spec, lambda dirs, cells, sizes, glob, latest:
            self._enable_auto_patch(spec, auto, dirs, cells, glob, latest, dlg), parent=parent)

    def _enable_auto_patch(self, spec, auto, dirs, cells, glob, latest, dlg=None):
        from ..core import patchzone as pz
        import numpy as np
        try:
            if glob is not None:
                for d, c in zip(dirs, cells):
                    pz.retry_io(pz.write_cell_zone, d.parent / "constant" / "polyMesh", self.AUTO_ZONE, c)
                total = np.sort(np.concatenate(glob)) if glob else np.zeros(0, np.int64)
            else:
                total = np.sort(np.concatenate(cells)) if cells else np.zeros(0, np.int64)
            if len(total) == 0:
                raise RuntimeError("the selected regions contain no cell centres.")
            pz.retry_io(pz.write_cell_zone, self.case_dir / "constant" / "polyMesh", self.AUTO_ZONE, total)
        except Exception as exc:  # noqa: BLE001
            self.console.error(f"Automatic patch: {exc}")
            return
        names = [r.name for r in spec["regions"]]
        z, zv, c, st, n, dt = auto["z"], auto["zv"], auto["c"], auto["st"], auto["n"], auto["dt"]
        ig = self.model.models.ignition
        ig.enabled, ig.shape, ig.zone, ig.regions = True, "cellZone", self.AUTO_ZONE, names
        ig.start_time, ig.duration = float(latest), n * dt
        ig.mixture_fraction, ig.variance, ig.progress = z, zv, c
        ig.energy_mode = "adiabatic"
        self._set_dirty_keep_fields()
        temp = "" if st is None else f" (FGM table: T = {st['T']:.1f} K)"
        self.console.write(f"Automatic patch on: {len(total)} cells; every iteration from t = {latest} s for "
                           f"{n} iterations (to t = {ig.start_time + ig.duration:g} s) C and Zmean are raised "
                           f"to C = {c:g} (normalized), Zmean = {z:g}{temp}; larger cell values are kept. "
                           "Press Calculate.")
        if dlg is not None:
            try:
                dlg.set_auto_status(self._auto_patch_status())
            except RuntimeError:
                pass

    # ================================================================== #
    # Run calculation
    # ================================================================== #
    def calculate(self):
        if self._pause_state == "paused" and self._pause_file is not None:
            try:
                if getattr(self, "_memory_pause", False):
                    from ..core.live_snapshot import send_command
                    send_command(self._pause_file.name, 1)
                else:
                    self._pause_file.unlink()
            except OSError as exc:
                self.console.error(f"Could not resume the solver: {exc}")
                return
            self._pause_state = "resuming"
            self._stop_target = None
            self._live_snapshot = None
            self._busy_changed(True)
            return
        if self._patch_resume is not None and not self.runner.busy:
            self._resume_after_patch()
            return
        if not self.require_mesh() or not self.require_foam() or self.runner.busy:
            return
        cores = self.model.run.cores
        if cores > 1 and not self.inst.parallel_available:
            QMessageBox.warning(self, "Calculate", "Multiple cores require an MS-MPI MiHAD CFD installation.")
            return
        if self.fgm_prepare_then(self.calculate):
            return
        w = self.writer()
        required = (w.solver,) if any(self.case_dir.glob("processor[0-9]*")) or cores == 1 else (w.solver, "decomposePar")
        if w.solver == "reactingFGMFoam" and self.model.models.fgm.coupled_progress_source:
            from ..core.fgmlink import supports_coupled_source
            if not supports_coupled_source(self.inst.exe(w.solver)):
                QMessageBox.warning(self, "Calculate",
                                    "The selected executable does not advertise coupledProgressSource. "
                                    "Select the updated v2106 reactingFGMFoam before running.")
                return
        missing = [name for name in required if not self.inst.has_app(name)]
        if missing:
            QMessageBox.warning(self, "Calculate", f"Missing MiHAD CFD tools: {', '.join(missing)}")
            return
        errs = [t for lv, t in w.check() if lv == "error"]
        if errs:
            QMessageBox.warning(self, "Calculate", "\n".join(errs))
            return
        try:
            w.restart_time = w.parallel_restart_time(cores)
        except ValueError as exc:
            QMessageBox.warning(self, "Calculate", str(exc))
            return
        skipped = getattr(w, "restart_skipped", None)
        if w.restart_time is not None and skipped:
            self.console.warn(
                f"Time {skipped[-1]:g} has no spray injection history (it was not an autosave step); "
                f"continuing from the last complete checkpoint, time {w.restart_time}. "
                "The iterations after it are computed again.")
        baseline = getattr(self, "_restart_field_baseline", None)
        boundary_changed = self.bc_changed_since_run
        if baseline is not None:
            boundary_changed = w.restart_field_signature() != baseline
        if w.restart_time is not None and boundary_changed:
            root_writer = self.writer()
            if root_writer.latest_time() >= float(w.restart_time):
                # A manual reconstruction already preserved this checkpoint.
                w.restart_time = None
            else:
                changed = _signature_changes(baseline, w.restart_field_signature()) if baseline else []
                what = f" ({', '.join(changed[:6])}{', ...' if len(changed) > 6 else ''})" if changed else ""
                if changed:
                    self.console.write(f"Changed since the case was opened / last run: {', '.join(changed)}")
                r = QMessageBox.question(
                    self, "Calculate",
                    f"Boundary or field-defining model settings changed{what}.\n\n"
                    f"The processor results of time {w.restart_time} (with any patch) are reconstructed into the "
                    "case folder once, then the calculation continues from them with the changed settings.\n\n"
                    "Reconstruct now and continue?",
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
                if r != QMessageBox.Yes:
                    self.console.write("Calculate cancelled; processor results were preserved "
                                       "(Results > Reconstruct Case, then Calculate).")
                    return
                if not self.inst.has_app("reconstructPar"):
                    QMessageBox.warning(self, "Calculate", "reconstructPar is missing from the selected "
                                                           "OpenFOAM installation.")
                    return
                t = str(w.restart_time)
                self.console.write(f"Reconstructing time {t} into the case folder before the calculation ...")

                def rebuilt(code):
                    if code == 0 and self.writer().latest_time() >= float(t):
                        QTimer.singleShot(0, self.calculate)
                    else:
                        self.console.error(f"reconstructPar failed (exit code {code}), see log.reconstructPar; "
                                           "the calculation was not started.")

                self.runner.submit(FoamJob("reconstructPar", ["-time", t], log_name="log.reconstructPar",
                                           on_done=rebuilt))
                return
        tdir = w.latest_time_dir()
        if tdir is None:
            r = QMessageBox.question(self, "Calculate", "The solution has not been initialized. "
                                                        "Initialize now?")
            if r != QMessageBox.Yes:
                return
            self.initialize()
            if self.runner.busy:      # hybrid init running -> queue the solver afterwards
                QTimer.singleShot(200, self._wait_then_calc)
                return
            tdir = w.latest_time_dir()
            if tdir is None:
                return
        if self.model.last_solver and self.model.last_solver != w.solver:
            QMessageBox.warning(self, "Calculate",
                                f"The MiHAD CFD application changed ({self.model.last_solver} -> "
                                f"{w.solver}). The solution must be initialized again with the "
                                "new models.")
            return
        for warning in w.fgm_pressure_warnings(include_initial=False):
            self.console.warn(warning)
        try:
            if w.restart_time is None and self.bc_changed_since_run and float(tdir) > 0:
                w.apply_patch_types()
                changed = w.update_boundary_conditions(tdir)
                self.console.write(f"Boundary conditions updated in time {tdir}: "
                                   f"{', '.join(changed)}")
            elif w.restart_time is None and self.bc_changed_since_run:
                w.apply_patch_types()
                w.update_boundary_conditions(tdir)
            restored = w.ensure_carrier_restart_templates()
            if restored:
                self.console.write(f"Restored {len(restored)} missing carrier initialization templates; restart fields preserved.")
            w.write_constant()
            w.write_system()
            self.model.save(self.case_dir)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Calculate", f"Could not write the case:\n{exc}")
            return
        self.dirty = False
        self.bc_changed_since_run = False
        self._restart_field_baseline = w.restart_field_signature()
        self._update_title()
        self._start_solver(w)

    def _resume_after_patch(self):
        """Resume after Patch on a paused calculation: a new solver run from the patched checkpoint up to
        the end time of the paused run."""
        plan, self._patch_resume = self._patch_resume, None
        run, w = self.model.run, self.writer()
        attr = "iterations" if w.steady else "n_time_steps"
        try:
            t0 = w.parallel_restart_time(run.cores) if run.cores > 1 else None
            t0 = float(t0) if t0 is not None else w.latest_time()
            n = int(round((plan["end"] - t0) / plan["dt"]))
        except (ValueError, OSError, TypeError, KeyError, ZeroDivisionError):
            n = 0
        if n < 1 or (not w.steady and run.adaptive):
            self.calculate()
            return
        old = getattr(run, attr)
        setattr(run, attr, n)
        self.console.write(f"Resume: {n} {'iterations' if w.steady else 'time steps'} left of the paused run.")
        try:
            self.calculate()
        finally:
            setattr(run, attr, old)
            try:
                self.model.save(self.case_dir)
            except OSError:
                pass

    def _wait_then_calc(self):
        if self.runner.busy:
            QTimer.singleShot(300, self._wait_then_calc)
        else:
            self.calculate()

    def _start_solver(self, w: CaseWriter):
        try:
            (self.case_dir / STOP_FILE).unlink(missing_ok=True)
        except OSError:
            pass
        self._pause_state = "running"
        self._pause_file = None
        self._stop_target = None
        self._memory_pause = False
        self._live_snapshot = None
        self._paused_time = None
        self._patch_resume = None
        # Detect support in the selected native binary so older installations
        # retain their existing write-and-stop behavior.
        if self.inst.windows_binaries and w.solver in {"simpleSprayFGMFOAM", "sprayFGMFoam"}:
            try:
                binary = self.inst.exe(w.solver).read_bytes()
                self._memory_pause = b"oscarMemoryPause" in binary
                if b"oscarPauseFile" in binary:
                    self._pause_file = self.case_dir / f"oscar-pause-{uuid4().hex}"
            except OSError:
                pass
        self.parser = SolverLogParser(start_iteration=self.model.iteration_count,
                                      transient=not w.steady)
        self.solver_running = True
        self._stop_requested = False
        extra = 0
        plan = w.spray_write_plan() if hasattr(w, "spray_write_plan") else None
        self._spray_switch = None
        if plan:
            base = self.model.iteration_count - plan["start_index"]     # GUI iteration = index + base
            note = ("" if plan["skipped"] is None else
                    f" The autosave at iteration {plan['skipped'] + base} is skipped for it.")
            self.console.write("Spray: the last iteration is written with its injection history, so the "
                               "next Calculate continues from it." + note)
            if plan["switch_after"] is not None:
                self._spray_switch = (plan["switch_after"] + base, plan["final"])
        self._run_target = (self.model.iteration_count + self.model.run.iterations + extra) if w.steady \
            else None
        self._end_time = w.latest_time() + (self.model.run.time_step * (self.model.run.n_time_steps + extra))
        self._labels: list[str] = []
        self._rows = 0
        self._t_last = None
        self._t_avg = None
        self._pending_rec = None
        self._prepare_report_plots(w)
        self.gtabs.setCurrentWidget(self.residual_plot)
        self.console.write("")
        self.console.write(f"Calculating with {w.solver} "
                           f"({'steady, ' + str(self.model.run.iterations + extra) + ' iterations' if w.steady else 'transient, ' + str(self.model.run.n_time_steps + extra) + ' time steps of ' + str(self.model.run.time_step) + ' s'}) ...")
        cores = self.model.run.cores
        if cores == 1:
            jobs = [FoamJob(w.solver, self._pause_args(), log_name=f"log.{w.solver}",
                            on_done=self._solver_done, allow_fail=True)]
        else:
            jobs = self._parallel_solver_jobs(w, cores, self._pause_args())
        from ..core import debugmode
        dbg_env = debugmode.env_for(getattr(self.model.run, "debug_level", "off"))
        if dbg_env:
            self.console.write(f"Debug mode: {debugmode.normalise(self.model.run.debug_level)} "
                               "(report: OSCAR_debug.md in the case folder after the run).")
            for job in jobs:
                job.env = {**(job.env or {}), **dbg_env}
        if not self._submit_solver_jobs(jobs, w):
            return
        self.rb_stop.setEnabled(True)
        self.pages["run-calculation"].set_running(True)

    # ================================================================== #
    # Background (detached) calculations: submit, attach, watch
    # ================================================================== #
    def _detach_enabled(self) -> bool:
        if os.environ.get("FOAMSTUDIO_DETACH", "1") == "0":
            return False
        try:
            from ..core import detjob  # noqa: F401
        except Exception:  # noqa: BLE001 - detjob missing: QProcess mode
            return False
        return True

    def _submit_solver_jobs(self, jobs, w) -> bool:
        """Start the solver chain as a background job (QProcess queue as fallback)."""
        if self._detach_enabled():
            from ..core import detjob
            meta = {"solver": w.solver, "start_iteration": self.model.iteration_count,
                    "transient": not w.steady, "cores": self.model.run.cores,
                    "run_target": self._run_target, "end_time": self._end_time,
                    "pause_file": self._pause_file.name if self._pause_file else None,
                    "memory_pause": bool(self._memory_pause)}
            try:
                job = self.runner.submit_detached(jobs, meta=meta)
            except detjob.JobBusy:
                self.console.error("Another calculation is already running in this case; "
                                   "MiHAD CFD watches it instead.")
                self.solver_running = False
                self.pages["run-calculation"].set_running(False)
                QTimer.singleShot(0, self._scan_jobs)
                return False
            except Exception as exc:  # noqa: BLE001
                self.console.warn(f"Could not start a background job ({exc}); the calculation "
                                  "runs inside MiHAD CFD.")
            else:
                if job is not None:
                    self._watch_external = False
                    self._watch_title = job.title
                    if job.survives_parent_exit is False:
                        self.console.warn("This system does not let the job outlive MiHAD CFD: "
                                          "keep MiHAD CFD open until the calculation ends.")
                return True
        self.runner.submit(jobs)
        return True

    def _job_is_own(self, job) -> bool:
        owner = job.owner or {}
        try:
            same = Path(job.anchor).resolve() == Path(self.case_dir).resolve()
        except (OSError, TypeError):
            same = False
        return owner.get("app") == "foamstudio" and same

    def _adopt_case_job(self):
        """open_case: watch a running job of this case; collect a finished own one once."""
        if self.case_dir is None or self.runner.busy or not self._detach_enabled():
            return
        from ..core import detjob
        try:
            job = detjob.find_active(self.case_dir, parents=1, include_uncollected=True)
        except Exception:  # noqa: BLE001
            return
        if job is None:
            return
        own = self._job_is_own(job)
        if job.active() or (own and not job.collected):
            self._attach_job(job, own)

    def _scan_jobs(self):
        if self.case_dir is None or self.runner.busy or not self._detach_enabled():
            return
        from ..core import detjob
        try:
            job = detjob.find_active(self.case_dir, parents=1)
        except Exception:  # noqa: BLE001
            return
        if job is not None and job.active():
            self._attach_job(job, self._job_is_own(job))

    def watch_job_dir(self, job_dir) -> bool:
        """DETJOB_WATCH: watch the given job (after the case has been opened)."""
        from ..core import detjob
        try:
            job = detjob.get(job_dir)
        except Exception as exc:  # noqa: BLE001
            self.console.error(f"Cannot watch job {job_dir}: {exc}")
            return False
        cur = self.runner.det_job
        if cur is not None and cur.job_id == job.job_id:
            return True
        if self.case_dir is None:
            case = (job.watch or {}).get("case_dir") or (job.meta or {}).get("case_dir")
            if case and Path(case).is_dir():
                self.open_case(Path(case))
                cur = self.runner.det_job
                if cur is not None and cur.job_id == job.job_id:
                    return True
        if self.runner.busy:
            return False
        return self._attach_job(job, self._job_is_own(job) if self.case_dir else False)

    def _attach_job(self, job, own: bool) -> bool:
        """Watch a background job: replay its log into the plots, then follow it live.

        own: started by this FoamStudio for this case -> its completion runs
        _solver_done once. External (MiHAD / MCP): watch only, nothing is written
        except the residual history.
        """
        if job is None or self.case_dir is None or self.runner.busy:
            return False
        meta, watch = dict(job.meta or {}), dict(job.watch or {})
        if not own:
            self._reload_watched_model()
        w = self.writer()
        start_it = int(meta.get("start_iteration", watch.get("start_iteration",
                                                               self.model.iteration_count)) or 0)
        transient = bool(meta.get("transient", watch.get("transient", not w.steady)))
        self._watch_external = not own
        self._watch_title = job.title or job.job_id
        self._watch_phase = watch.get("phase")
        self._reset_run_plots(start_it)
        self._prepare_report_plots(w)
        self.parser = SolverLogParser(start_iteration=start_it, transient=transient)
        self.solver_running = True
        self._stop_requested = bool(job.cancel_requested) or job.state == "cancelled"
        self._run_target = meta.get("run_target")
        self._end_time = float(meta.get("end_time") or 0.0)
        self._labels, self._rows = [], 0
        self._t_last = self._t_avg = self._pending_rec = None
        self._last_fatal = None
        pf = meta.get("pause_file") if own else None
        if pf and (not isinstance(pf, str) or Path(pf).name != pf or not pf.startswith("oscar-pause-")):
            pf = None                           # job record is a file on disk: accept a plain marker name only
        self._pause_file = self.case_dir / pf if pf else None
        self._stop_target = None
        self._live_snapshot = None
        self._memory_pause = bool(meta.get("memory_pause")) if own else False
        self._pause_state = "running"
        self._replay_tail.clear()
        r = self.runner
        for key in list(r._step_handlers):
            r.set_step_handler(key, None)
        if own:
            solver = meta.get("solver") or w.solver
            r.set_step_handler("main", lambda code, s=solver: self._solver_done(code, s))
            for name in meta.get("steps", []):
                if name != solver:
                    r.set_step_handler(name, lambda code, n=name: self._solver_done(code, n)
                                       if code else None)
        try:
            r.attach(job, from_start=True, collect_by="foamstudio" if own else None)
        except Exception as exc:  # noqa: BLE001
            self.console.error(f"Cannot watch the job: {exc}")
            self.solver_running = False
            self._watch_external = False
            return False
        if own:
            self.console.write(f"Background calculation ({job.state}): {self._watch_title}")
        else:
            self.console.write(f"Watching: {self._watch_title} (job of {(job.owner or {}).get('app', '?')}, "
                               f"{job.state}) - results are not written by MiHAD CFD.")
            if self._watch_phase and self._watch_phase != "solver":
                self.console.write(f"Preparing: {self._watch_phase}")
        self.gtabs.setCurrentWidget(self.residual_plot)
        self.pages["run-calculation"].set_running(True)
        self._busy_changed(True)
        return True

    def _reload_watched_model(self):
        """The case was (re)written outside this window (MiHAD / MCP): take its set-up from disk.

        A window left open across runs would otherwise watch the new run with the previous set-up,
        e.g. a cold run's "droplets off" would hide the spray of the reacting run that follows."""
        self._live_drop_key = None
        self._set_live_droplets(None)               # parcels of the previous run
        if self.case_dir is None or not (self.case_dir / PROJECT_FILE).exists():
            return
        try:
            disk = CaseModel.load(self.case_dir)
        except Exception as exc:  # noqa: BLE001 - being written: read again when the solver phase starts
            self.console.warn(f"Could not re-read {PROJECT_FILE}: {exc}")
            return
        if self.dirty:
            # Keep the user's unsaved edits; only the live display follows the run being watched.
            if disk.live != self.model.live:
                self.model.live = disk.live
                self.console.warn("This window has unsaved changes: the set-up of the watched run was not "
                                  "loaded (only its Live Field settings).")
            return
        disk.run.cores = self.model.run.cores       # chosen by the run location when the case was opened
        self.model = disk
        self.refresh_all()

    def _reset_run_plots(self, start_it: int):
        from ..core.replay import trim_history
        self.residual_history = trim_history(self.residual_history, start_it)
        self.residual_plot.clear()
        for rec in self.residual_history:
            for lab, val in rec["r"].items():
                self.residual_plot.add_point(lab, rec["i"], val)
        self.report_values = {}
        self.report_points = {}
        for rp in self.report_plots.values():
            rp.clear()

    def _restore_pause_marker(self, line: str) -> bool:
        """Replayed pause/resume markers restore the pause state (no snapshot is loaded)."""
        mk = line.split()
        name = self._pause_file.name
        if len(mk) >= 2 and mk[0] in ("OSCAR_PAUSED", "OSCAR_MEMORY_PAUSED") and mk[1] == name:
            self._stop_target = memory_target(self._pause_file, mk)
            self._paused_time = mk[2] if len(mk) >= 3 else None
            if self._pause_state != "stopping":
                self._pause_state = "paused"
            return True
        if mk == ["OSCAR_RESUMED", name]:
            self._stop_target = None
            if self._pause_state != "stopping":
                self._pause_state = "running"
            return True
        return False

    def _on_replay_finished(self):
        tail = list(self._replay_tail)
        self._replay_tail.clear()
        if tail:
            self.console.write(f"... earlier output replayed into the plots; last {len(tail)} lines:",
                               "#666")
            for ln in tail:
                self.console.write(ln)
        self._t_last = None
        if self.runner.busy:
            self._busy_changed(True)

    def _on_runner_note(self, text: str):
        if self.runner.replaying:
            self._replay_tail.append(text)
        else:
            self.console.write(text)

    def _on_watch_changed(self, watch: dict):
        if not self._watch_external:
            return
        phase = watch.get("phase")
        if phase == self._watch_phase:
            return
        self._watch_phase = phase
        if phase == "solver":
            self._reload_watched_model()        # the case may have been written after the job was found
            start_it = int(watch.get("start_iteration") or 0)
            self._reset_run_plots(start_it)
            self.parser = SolverLogParser(start_iteration=start_it,
                                          transient=bool(watch.get("transient", False)))
            self.console.write(f"Solver running: {watch.get('solver', '')}")
        elif phase:
            self.console.write(("Finishing: " if phase == "post" else "Preparing: ") + phase)

    def _on_queue_finished(self, ok: bool):
        if self._pause_state == "stopping" and not self.runner.busy:
            self._stop_requested = False
            if ok and getattr(self, "_memory_pause", False):
                try:
                    target = getattr(self, "_stop_target", None)
                    if isinstance(self, QMainWindow):
                        check_before_close(self, target)
                    else:
                        check_stop(target)
                except (OSError, RuntimeError, ValueError) as exc:
                    message = (f"The solver exited, but the checkpoint could not be verified.\n{exc}\n"
                               "Check the solver log and use a complete checkpoint before restarting.")
                    self.console.error(message)
                    QMessageBox.critical(self, "Checkpoint error", message)
                    return
                finally:
                    self._stop_target = None
                    self._pause_state = "running"
            else:
                self._pause_state = "running"
            if ok:
                QTimer.singleShot(0, self.close)
            else:
                self.console.error("Solver stop failed. Check the log and checkpoint before exiting.")
            return
        if not self._watch_external or self.runner.busy:
            return
        info = self.runner.last_detached
        self._watch_external = False
        if self.parser is not None:
            for ev in self.parser.close():
                self._handle_event(ev, self.console.raw_toggle.isChecked())
        self._flush_row(False)
        self.solver_running = False
        self._stop_requested = False
        self.rb_stop.setEnabled(False)
        self.pages["run-calculation"].set_running(False)
        state = info.state if info is not None else ("done" if ok else "error")
        self.console.write(f"Watched job finished ({state}): {self._watch_title}",
                           "#2e7d32" if ok else None)
        self._save_residual_history()
        self.reload_graphics(then=lambda: self.gtabs.setCurrentWidget(self.residual_plot))

    def _pause_args(self):
        return (["-oscarPauseFile", self._pause_file.name] +
                (["-oscarMemoryPause"] if self._memory_pause else [])) if self._pause_file else []

    def _parallel_solver_jobs(self, w: CaseWriter, cores: int, pause_args=()) -> list[FoamJob]:
        inst = self.inst
        case = to_native_path(self.case_dir)
        self.console.write(f"Parallel calculation: {cores} MPI processes.")

        def stage_done(stage, code):
            if code:
                self._solver_done(code, stage)

        jobs = [
            _transfer_job(w, "decomposePar", ["-force", "-latestTime"],
                    log_name="log.decomposePar",
                    on_done=lambda code: stage_done("decomposePar", code)),
            FoamJob(w.solver, ["-n", str(cores), to_native_path(inst.exe(w.solver)),
                              "-parallel", "-case", case, *pause_args],
                    program=str(inst.mpi_bin / "mpiexec.exe"),
                    env=inst.environment(), inherit_environment=False, log_name=f"log.{w.solver}",
                    on_done=lambda code: self._solver_done(code, w.solver)),
        ]
        if w.restart_time is not None:
            self.console.write(f"Continuing processor folders from time {w.restart_time}; no decomposition.")
            return jobs[1:]
        renumber = getattr(w, "renumber_after_decompose", None)
        if renumber is not None and renumber() and inst.has_app("renumberMesh"):
            # Per-processor renumbering (processor patches unchanged); same MPI launch as the solver.
            self.console.write(f"Decomposition: {w.m.run.decomposition_method}; "
                               f"per-processor renumbering: {w.m.run.renumber_method}.")
            jobs.insert(1, _transfer_job(w, "renumberMesh", ["-n", str(cores), to_native_path(inst.exe("renumberMesh")),
                                                    "-parallel", "-overwrite", "-latestTime",
                                                    "-dict", f"{case}/system/renumberMeshDict",
                                                    "-case", case],
                                   program=str(inst.mpi_bin / "mpiexec.exe"),
                                   env=inst.environment(), inherit_environment=False, log_name="log.renumberMesh",
                                   on_done=lambda code: stage_done("renumberMesh", code)))
        return jobs

    def _prepare_report_plots(self, w: CaseWriter):
        self.fo_map = {}
        for rep in self.model.reports:
            for fo, surf in w.fo_names(rep):
                self.fo_map[fo] = (rep.name, surf)
            if rep.plot and rep.name not in self.report_plots:
                unit = self._report_unit(rep)
                rp = ReportPlot(f"{rep.name}-rplot", unit)
                self.report_plots[rep.name] = rp
                self.gtabs.addTab(rp, icon("monitor"), f"{rep.name}-rplot")

    def _report_unit(self, rep) -> str:
        if rep.kind == "force":
            return "Force [N]"
        if rep.operation == "mass-flow-rate":
            return "Mass Flow Rate [kg/s]"
        return {"p": "Static Pressure (gauge) [Pa]", "T": "Temperature [K]",
                "U": "Velocity Magnitude [m/s]", "k": "k [m2/s2]", "rho": "Density [kg/m3]",
                "p_rgh": "p_rgh [Pa]"}.get(rep.quantity, rep.quantity)

    def _report_display_value(self, rep, vals: list[float]) -> float:
        w = self.writer()
        if rep.kind == "force":
            d = np.asarray(rep.direction, dtype=float)
            nrm = np.linalg.norm(d)
            d = d / nrm if nrm > 0 else d
            return float(np.dot(np.asarray(vals[:3]), d))
        v = float(np.linalg.norm(vals)) if len(vals) > 1 else float(vals[0])
        if rep.operation == "mass-flow-rate":
            # Fluent convention: positive into the domain (OpenFOAM phi is outward)
            return -v * (self.model.fluid.density if w.incompressible else 1.0)
        if rep.quantity == "p" and rep.operation not in ("integral",):
            return v * self.model.fluid.density if w.incompressible else \
                v - self.model.general.operating_pressure
        return v

    def stop_calculation(self):
        if not self.runner.busy:
            return
        if self._watch_external:
            if self._stop_requested:
                self.console.warn("Killing the job's process tree ...")
                self.runner.kill()
                return
            r = QMessageBox.question(self, APP_TITLE, f"This calculation was started by another "
                                     f"application ({self._watch_title}). Interrupt it?")
            if r != QMessageBox.Yes:
                return
            self._stop_requested = True
            self.runner.request_stop()
            self.console.warn("Interrupt requested - the solver writes the current data and stops "
                              "(press Interrupt again to kill).")
            return
        if self._pause_file is not None:
            if self._pause_state != "running":
                return
            try:
                self._pause_file.touch(exist_ok=False)
            except OSError as exc:
                self.console.error(f"Could not request a pause: {exc}")
                return
            self._pause_state = "requested"
            self._stop_target = None
            self._live_snapshot = None
            self._busy_changed(True)
            self.console.write("Pausing after the current solver step; transferring results through memory..." if getattr(self, "_memory_pause", False) else "Pausing after the current solver step and checkpoint write...")
            return
        if self._stop_requested:
            self.console.warn("Killing the solver process ...")
            self.runner.kill()
            return
        self._stop_requested = True
        try:
            (self.case_dir / STOP_FILE).write_text("stop\n")     # abort function object
        except OSError:
            pass
        cd = self.case_dir / "system" / "controlDict"
        set_entry_in_file(cd, "stopAt", "writeNow")
        self.runner.request_stop()          # detached job: graceful cancel (no-op for QProcess)
        self.console.warn("Calculation interrupted - the solver writes the current data and "
                          "stops at the end of this iteration (press Interrupt again to kill).")

    def _on_runner_line(self, line: str):
        replaying = self.runner.replaying
        if replaying and self._pause_file is not None and self._restore_pause_marker(line):
            return
        if self._pause_file is not None:
            marker = line.split()
            memory_marker = marker[:2] == ["OSCAR_MEMORY_PAUSED", self._pause_file.name]
            if memory_marker:
                self._stop_target = memory_target(self._pause_file, marker)
                # Closing while the request is pending can precede this log line.
                if self._pause_state == "stopping":
                    return
                if self._stop_target is None:
                    self.console.error("Invalid memory pause time or rank count. Snapshot not loaded.")
                    self._pause_state = "paused"
                    self._busy_changed(True)
                    return
            if marker == ["OSCAR_MEMORY_ERROR", self._pause_file.name]:
                self._stop_target = None
                if self._pause_state == "stopping":
                    # A failed snapshot resumes the solver. Cancel the pending exit
                    # and do not leave a stop request for the next pause.
                    self._stop_requested = False
                    try:
                        self._pause_file.with_name(self._pause_file.name + "-stop").unlink(missing_ok=True)
                    except OSError as exc:
                        self.console.error(f"Could not remove the pending stop request: {exc}")
                self._pause_state = "running"
                self._busy_changed(True)
                self.console.error("Memory snapshot failed; solver continues. See solver output.")
                return
            if ((memory_marker or (len(marker) == 3 and marker[:2] == ["OSCAR_PAUSED", self._pause_file.name]))
                    and self._pause_state == "requested"):
                self._pause_state = "loading"
                if self.parser is not None:
                    for event in self.parser.close():
                        self._handle_event(event, self.console.raw_toggle.isChecked())
                self._flush_row(self.console.raw_toggle.isChecked())
                self._paused_time = marker[2]
                self.console.write(f"Paused at time {marker[2]}. Resume continues the same solver.")
                def snapshot_ready():
                    if self._pause_state == "loading":
                        self._pause_state = "paused"
                        self._busy_changed(True)

                if memory_marker:
                    _, label, ranks = self._stop_target
                    self._live_snapshot = (self._pause_file.name, ranks, float(label))
                    self.reload_graphics(time=float(label), then=snapshot_ready, on_error=snapshot_ready,
                                         live_snapshot=(self._pause_file.name, ranks))
                else:
                    self.reload_graphics(time=float(marker[2]), then=snapshot_ready, on_error=snapshot_ready)
                return
            if marker == ["OSCAR_RESUMED", self._pause_file.name] and self._pause_state == "resuming":
                self._pause_state = "running"
                self._busy_changed(True)
                self._t_last = None
                self.console.write("Solver resumed.")
                return
        if self._collector is not None:
            self._collector(line)
        job = self.runner.current
        if (not self.solver_running or self.parser is None
                or (job and job.app in ("decomposePar", "reconstructPar"))
                or (self._watch_external and self._watch_phase != "solver")):
            self._replay_tail.append(line) if replaying else self.console.write(line)
            return
        raw = self.console.raw_toggle.isChecked()
        if replaying:                       # backlog: plots in bulk, console gets the tail
            self._replay_tail.append(line)
            raw = True
        elif raw:
            self.console.write(line)
        for ev in self.parser.feed(line):
            self._handle_event(ev, raw)

    def _handle_event(self, ev, raw):
        kind = ev[0]
        if kind == "iteration":
            rec = ev[1]
            now = time.time()
            if self._t_last is not None:
                dt = now - self._t_last
                self._t_avg = dt if self._t_avg is None else 0.8 * self._t_avg + 0.2 * dt
            self._t_last = now
            self._flush_row(raw)
            self._pending_rec = rec
            self.residual_history.append({"i": rec.iteration, "t": rec.time,
                                          "r": rec.residuals})
            if self.model.residuals.plot:
                for lab, val in rec.residuals.items():
                    self.residual_plot.add_point(lab, rec.iteration, val)
            self.model.iteration_count = rec.iteration
            sw = getattr(self, "_spray_switch", None)
            if sw is not None and rec.iteration > sw[0]:
                self._spray_switch = None
                self._set_write_interval(sw[1])
        elif kind == "report":
            rv = ev[1]
            if rv.name not in self.fo_map:
                return
            rep_name, surf = self.fo_map[rv.name]
            rep = next((r for r in self.model.reports if r.name == rep_name), None)
            if rep is None:
                return
            it = self.parser.iteration
            val = self._report_display_value(rep, rv.value)
            per = self.report_values.setdefault(rep_name, {}).setdefault(it, {})
            per[surf or "_"] = val
            surfaces = [s for _, s in self.writer().fo_names(rep)]
            if all((s or "_") in per for s in surfaces):
                rp = self.report_plots.get(rep_name)
                sum_type = rep.operation in ("mass-flow-rate", "integral") or rep.kind == "force"
                if len(per) == 1:
                    if rp:
                        self._report_point(rp, rep_name, rep_name, it, val)
                elif sum_type:
                    if rp:
                        self._report_point(rp, rep_name, rep_name, it, sum(per.values()))
                else:
                    if rp:
                        for s, v in per.items():
                            self._report_point(rp, rep_name, f"{rep_name}:{s}", it, v)
        elif kind == "converged":
            self._flush_row(raw)
            self.console.write(f"\n  ! {ev[1]} solution is converged", "#2e7d32")
        elif kind == "fatal":
            self._flush_row(raw)
            self.console.error("Error: " + ev[1])
            self._last_fatal = ev[1]
        elif kind == "end":
            self._flush_row(raw)

    def _report_columns(self):
        return [r for r in self.model.reports if r.print_console]

    def _flush_row(self, raw):
        rec = self._pending_rec
        if rec is None:
            return
        self._pending_rec = None
        if raw or not self.model.residuals.print_console:
            return
        interval = max(1, self.model.run.reporting_interval)
        if rec.iteration % interval and not self.parser.finished:
            return
        labels = ordered_labels(set(self._labels) | set(rec.residuals))
        reps = self._report_columns()
        if labels != self._labels or self._rows % 30 == 0:
            self._labels = labels
            hdr = table_header(labels)
            if reps:
                hdr = hdr.replace("     time/iter", "") + "".join(
                    f"{r.name[:14]:>15}" for r in reps) + "     time/iter"
            self.console.write(hdr, "#1a4f8b")
        remaining = None
        if self._run_target is not None:
            remaining = self._run_target - rec.iteration
        elif self.model.run.time_step > 0 and not self.model.run.adaptive:
            remaining = int(round((self._end_time - rec.time) / self.model.run.time_step))
        row = table_row(rec, labels, self._t_avg, remaining)
        if reps:
            cols = ""
            for r in reps:
                per = self.report_values.get(r.name, {}).get(rec.iteration, {})
                if not per:
                    cols += f"{'':>15}"
                    continue
                sum_type = r.operation in ("mass-flow-rate", "integral") or r.kind == "force"
                v = sum(per.values()) if sum_type else list(per.values())[0]
                cols += f"{v:15.6g}"
            base = f"{rec.iteration:6d}" + row[6:6 + 12 * len(labels)]
            row = base + cols + row[6 + 12 * len(labels):]
        self.console.write(row)
        self._rows += 1

    def _solver_done(self, code: int, stage: str | None = None):
        stage = stage or self.writer().solver
        patching = self._pause_state == "patching"
        for ev in (self.parser.close() if self.parser else []):
            self._handle_event(ev, self.console.raw_toggle.isChecked())
        self._flush_row(False)
        self.solver_running = False
        pause_file = self.__dict__.get("_pause_file")
        if pause_file is not None:
            try:
                pause_file.unlink(missing_ok=True)
                pause_file.with_name(pause_file.name + "-stop").unlink(missing_ok=True)
            except OSError:
                pass
        self._pause_file = None
        # A serial job can allow failure even when the queue reports success.
        if self._pause_state == "stopping" and code:
            self._stop_requested = False
        if self._pause_state != "stopping" or code:
            self._pause_state = "running"
        self.rb_calc.setText("Calculate")
        self.rb_stop.setEnabled(False)
        self.pages["run-calculation"].set_running(False)
        fatal = getattr(self, "_last_fatal", None)
        self._last_fatal = None
        completed = code == 0 and not self._stop_requested and not patching
        if patching:
            resume = getattr(self, "_after_exit_resume", True)
            if self._after_solver_exit is not None and (code == 0 or not resume):
                # Reset / Initialize delete the results: a failed stop checkpoint does not matter there
                self.console.write("Paused solver stopped." if code == 0 else
                                   f"Paused solver stopped (exit code {code}; its checkpoint is discarded).")
                QTimer.singleShot(0, self._run_after_solver_exit)
            else:
                self._after_solver_exit = None
                self._patch_resume = None
                self.console.error(f"The paused solver did not stop cleanly (exit code {code}); "
                                   f"nothing was changed. See log.{stage}.")
        elif self._stop_requested:
            self.console.warn("Calculation stopped by the user.")
        elif code == 0:
            self.console.write("Calculation complete.", "#2e7d32")
        else:
            self.console.error(f"The solver stopped with an error (exit code {code}). "
                               f"See log.{stage}.")
            QMessageBox.critical(self, "Solver error",
                                 (fatal or f"{stage} exited with code {code}.") +
                                 "\n\nCheck boundary conditions, material properties, mesh quality"
                                 " and under-relaxation factors.")
        self._stop_requested = False
        self._save_residual_history()
        try:
            self.model.save(self.case_dir)
        except OSError:
            pass
        self._write_debug_report()
        self.pages["run-calculation"].refresh()
        if not patching and (self._pause_state != "stopping" or not self._memory_pause) and (
                self.graphics.data is not None or self.settings.get("display_mesh", True, bool)):
            self.reload_graphics(then=lambda: self.gtabs.setCurrentWidget(self.residual_plot))
        if completed:
            notice = QMessageBox(QMessageBox.Information, "MiHAD CFD",
                                 "Calculation completed.", QMessageBox.Ok, self)
            notice.setAttribute(Qt.WA_DeleteOnClose)
            notice.open()
            self._completion_notice = notice

    def _write_debug_report(self):
        """Debug mode: OSCAR_debug.json / .md in the case folder (core/debugreport)."""
        from ..core import debugmode
        if self.case_dir is None or not debugmode.enabled(getattr(self.model.run, "debug_level", "off")):
            return
        try:
            from ..core import debugreport
            rep = debugreport.write_report(self.case_dir)
            self.console.write(f"Debug report: {rep['files']['md']} - {rep['ozet']}")
        except Exception as exc:  # noqa: BLE001 - a report failure must not break the run
            self.console.warn(f"Debug report could not be written: {exc}")

    def _save_residual_history(self):
        if self.case_dir is None:
            return
        try:
            (self.case_dir / RES_FILE).write_text(json.dumps(self.residual_history[-200000:]),
                                                  encoding="utf-8")
        except OSError:
            pass
        self._save_session()

    # ------------------------------------------------------------------ #
    # Session file: what the window showed, so close / reopen continues as it was.
    # ------------------------------------------------------------------ #
    def _report_point(self, rp, rep_name: str, label: str, it, val):
        self.report_points.setdefault(rep_name, []).append([label, it, float(val)])
        rp.add_point(label, it, val)

    def _session_state(self) -> dict:
        def jsonable(value):
            try:
                json.dumps(value)
                return True
            except (TypeError, ValueError):
                return False
        state = {"version": 1, "saved": time.strftime("%Y-%m-%d %H:%M:%S"),
                 "console": self.console.session_lines(),
                 "reports": self.report_points,
                 "dialogs": {k: v for k, v in self.dialog_state.items() if jsonable(v)}}
        page = self.pages_stack.currentWidget()
        state["page"] = next((k for k, w in self.pages.items() if w is page), None)
        tab = self.gtabs.currentWidget()
        state["tab"] = ("graphics" if tab is self.graphics else "residuals" if tab is self.residual_plot
                        else next((f"report:{k}" for k, w in self.report_plots.items() if w is tab),
                                  next((f"live:{k}" for k, w in self.live_tabs.items() if w is tab), None)))
        if (self.graphics.live_active or self.live_tabs) and self._live_last is not None:
            state["live"] = {"graphics": self.graphics.live_active, "tabs": list(self.live_tabs),
                             "closed": sorted(self._live_tabs_closed)}
        kind, params = self.graphics.current
        if kind in SESSION_GRAPHICS and self.graphics.data is not None and jsonable(params):
            state["graphics"] = [kind, params]
            try:
                state["camera"] = [list(map(float, c)) for c in self.graphics.plotter.camera_position]
            except Exception:  # noqa: BLE001 - no camera yet
                pass
        return state

    def _save_session(self, only_if_changed: bool = False):
        if self.case_dir is None or not self.case_dir.is_dir():
            return
        mark = (self.console.written, len(self.residual_history),
                sum(len(v) for v in self.report_points.values()), id(self.case_dir),
                id(self._live_last[0]) if self._live_last is not None else None)
        if only_if_changed and mark == self._session_mark:
            return
        live = self._live_last[0] if self._live_last is not None else None
        if live is not None and live is not self._live_saved:
            try:
                from ..core import live_fields
                live_fields.save_frame(live, self.case_dir / LIVE_FRAME_FILE)
                self._live_saved = live
            except Exception:  # noqa: BLE001 - the session file is still written
                pass
        try:
            state = self._session_state()
            target = self.case_dir / SESSION_FILE
            tmp = target.with_name(target.name + ".tmp")
            tmp.write_text(json.dumps(state), encoding="utf-8")
            os.replace(tmp, target)
            self._session_mark = mark
        except Exception:  # noqa: BLE001 - never break the GUI for the session file
            pass

    def _read_session(self) -> dict:
        try:
            data = json.loads((self.case_dir / SESSION_FILE).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _restore_console(self, session: dict):
        self.console.begin_session()
        if self.console.restore_lines(session.get("console")):
            self.console.write(f"---- previous session (saved {session.get('saved', '?')}) ----",
                               "#7a7a7a")

    def _results_exist(self) -> bool:
        def has_time(folder: Path) -> bool:
            try:
                return any(d.is_dir() and _float_or_none(d.name) is not None
                           and ((d / "U").exists() or (d / "p").exists())
                           for d in folder.iterdir())
            except OSError:
                return False
        return self.case_dir is not None and (has_time(self.case_dir) or
                                              (self.case_dir / "processor0").is_dir()
                                              and has_time(self.case_dir / "processor0"))

    def _restore_session(self, session: dict):
        session = session or {}
        dialogs = session.get("dialogs")
        if isinstance(dialogs, dict):
            for k, v in dialogs.items():
                if isinstance(v, dict):
                    self.dialog_state[k] = v
        reports = session.get("reports")
        if isinstance(reports, dict) and reports and self.model.reports:
            try:
                self._prepare_report_plots(self.writer())
            except Exception:  # noqa: BLE001
                pass
            for name, points in reports.items():
                rp = self.report_plots.get(name)
                if rp is None or not isinstance(points, list):
                    continue
                for pt in points:
                    if isinstance(pt, list) and len(pt) == 3:
                        self._report_point(rp, name, str(pt[0]), pt[1], pt[2])
        live = session.get("live")
        live_shown = False
        if isinstance(live, dict) and (self.case_dir / LIVE_FRAME_FILE).is_file():
            from ..core import live_fields
            frame = live_fields.load_frame(self.case_dir / LIVE_FRAME_FILE)
            if frame is not None:
                self._live_tabs_closed = set(live.get("closed") or [])
                self._livefield_arm = bool(live.get("graphics", True))
                if not live.get("graphics", True) and live.get("tabs"):
                    self._live_last = (frame, dict(self.dialog_state.get("live") or {}))
                    self._update_live_tabs(frame)
                else:
                    self._livefield_frame(frame)
                self._live_saved = frame
                live_shown = True
                self.console.write(f"Live field of the previous session shown (iteration {frame.time_index}).")
        tab = session.get("tab")
        if isinstance(tab, str) and tab.startswith("live:") and tab[5:] in self.live_tabs:
            self.gtabs.setCurrentWidget(self.live_tabs[tab[5:]])
        target = (self.residual_plot if tab == "residuals" else
                  self.report_plots.get(tab[7:]) if isinstance(tab, str) and tab.startswith("report:")
                  else None)
        if target is not None:
            self.gtabs.setCurrentWidget(target)
        graphics = session.get("graphics")
        if (isinstance(graphics, list) and len(graphics) == 2 and graphics[0] in SESSION_GRAPHICS
                and isinstance(graphics[1], dict) and self._results_exist()):
            camera = session.get("camera")

            def shown():
                if isinstance(camera, list) and len(camera) == 3:
                    try:
                        self.graphics.plotter.camera_position = [tuple(c) for c in camera]
                        self.graphics.plotter.render()
                    except Exception:  # noqa: BLE001
                        pass
                if target is not None:
                    self.gtabs.setCurrentWidget(target)

            self.graphics.current = (graphics[0], graphics[1])
            self.console.write(f"Restoring the {graphics[0]} display of the previous session ...")
            self.reload_graphics(then=shown, on_error=lambda: setattr(
                self.graphics, "current", ("mesh", {})))
        elif not live_shown and self._results_exist():
            self.console.write("Loading the latest results for graphics ...")
            self.reload_graphics(then=self._default_result_view)

    def _default_result_view(self):
        """Reopened case with results but no saved display: contours on the boundary zones."""
        d = self.graphics.data
        if d is None:
            return
        zt = self._zone_types()
        names = [n for n in d.patches if zt.get(n, "wall") not in ("cyclic", "empty", "constraint", "wedge")]
        key = "temperature" if "T" in d.fields else "velocity-magnitude"
        try:
            self.graphics.show_contours(key=key, surfaces=names or list(d.patches))
        except Exception:  # noqa: BLE001 - the mesh view stays
            pass

    def _load_residual_history(self):
        self.residual_history = []
        p = self.case_dir / RES_FILE
        if not p.exists():
            return
        try:
            self.residual_history = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        for rec in self.residual_history:
            for lab, val in rec["r"].items():
                self.residual_plot.add_point(lab, rec["i"], val)

    # ================================================================== #
    # Results
    # ================================================================== #
    def display_injections(self, injections=None):
        from ..core.injection_display import injection_vectors
        selected = self.model.models.dpm.injections if injections is None or isinstance(injections, bool) else injections
        if not selected:
            QMessageBox.information(self, "Display Injection", "Create an injection first.")
            return
        try:
            for injection in selected:
                injection_vectors(injection)
        except ValueError as exc:
            QMessageBox.warning(self, "Display Injection", str(exc))
            return
        def display():
            self.graphics.show_injections(selected)
            self.gtabs.setCurrentWidget(self.graphics)
        if self.graphics.data is None and self.case_dir and polymesh.has_mesh(self.case_dir):
            self.reload_graphics(then=display)
        else:
            display()

    def reconstruct_case(self):
        if not self.require_case() or not self.require_foam():
            return
        if self.runner.busy or self.solver_running:
            QMessageBox.information(self, "Reconstruct Case", "Wait for the current operation to finish or stop the calculation first.")
            return
        if not any(p.is_dir() and re.fullmatch(r"processor\d+", p.name)
                   for p in self.case_dir.iterdir()):
            QMessageBox.information(self, "Reconstruct Case", "No processor folders were found in this case.")
            return
        if not self.inst.has_app("reconstructPar"):
            QMessageBox.warning(self, "Reconstruct Case", "reconstructPar is missing from the selected OpenFOAM installation.")
            return
        self.run_utility("reconstructPar", ["-newTimes"], reload=True,
                         title="Reconstructing processor results into the case folder")

    def _need_data(self, fields: bool = True) -> bool:
        if not self.require_mesh():
            return False
        data = self.graphics.data
        if data is None or data.internal is None or (fields and data.mesh_only):
            self.reload_graphics()
            self.graphics.wait()
            QApplication.processEvents()
        d = self.graphics.data
        if d is None:
            return False
        if fields and not d.fields:
            QMessageBox.information(self, APP_TITLE, "No field data yet - initialize or "
                                                     "calculate first.")
            return False
        return True

    def _raise_result_dialog(self, key: str) -> bool:
        dialog = getattr(self, "_result_dialogs", {}).get(key)
        if dialog is None:
            return False
        if dialog.isMinimized():
            dialog.showNormal()
        else:
            dialog.show()
        dialog.raise_()
        dialog.activateWindow()
        return True

    def _show_result_dialog(self, key: str, dialog):
        if not hasattr(self, "_result_dialogs"):
            self._result_dialogs = {}
        self._result_dialogs[key] = dialog

        def release(_result):
            if self._result_dialogs.get(key) is dialog:
                self._result_dialogs.pop(key)
            dialog.deleteLater()

        dialog.finished.connect(release)
        dialog.setModal(False)
        dialog.show()

    def particles_setup(self):
        if self._raise_result_dialog("particles"):
            return
        if not self._need_data():
            return
        dlg = ParticlesDialog(self.graphics.data.clouds,
                              self.dialog_state.get("particles"), self)
        def display(options):
            self.dialog_state["particles"] = options
            self.graphics.set_particles(options)
            self.gtabs.setCurrentWidget(self.graphics)
        dlg.display.connect(display)
        self._show_result_dialog("particles", dlg)

    # ---- live field (solver memory -> graphics, no files) ----------------
    def _livefield_token(self) -> str:
        live = self.model.live
        return live.token if (live.enabled and self.case_dir is not None) else ""

    def live_field_setup(self):
        if self._raise_result_dialog("live"):
            return
        if not self.require_mesh():
            return
        w = self.writer()
        if not w.live_lib:
            self.console.warn("Live Field: liboscarLive is not part of this OpenFOAM installation; "
                              "the solver cannot publish fields to memory.")
        data = self.graphics.data
        bounds = data.bounds() if data is not None else None
        centre = [(bounds[0] + bounds[1]) / 2, (bounds[2] + bounds[3]) / 2,
                  (bounds[4] + bounds[5]) / 2] if bounds else None
        zones = [b.name for b in self.model.boundaries]
        dlg = LiveFieldDialog(self.model.live, w.field_names(), zones, self.dialog_state.get("live"),
                              centre, self)
        dlg.set_status(self.live_monitor.current_status())
        self.live_monitor.status.connect(dlg.set_status)
        dlg.display.connect(self._livefield_apply)
        dlg.redraw.connect(self._livefield_redraw)
        self._show_result_dialog("live", dlg)

    def _livefield_apply(self, p: dict):
        live = self.model.live
        drops = bool(p.get("droplets", getattr(live, "droplets", True)))
        changed = (live.enabled, live.interval, live.fields, live.surfaces, live.show, live.droplets) != \
                  (p["enabled"], p["interval"], p["fields"], p["surfaces"], p["show"], drops)
        live.enabled, live.interval, live.show, live.droplets = p["enabled"], p["interval"], p["show"], drops
        if not drops:
            self._set_live_droplets(None)
        live.fields, live.surfaces = list(p["fields"]), list(p["surfaces"])
        live.display = p["draw"].get("key", "") if p["draw"].get("picked") else ""
        self.dialog_state["live"] = dict(p["draw"])
        if changed:
            self._mark_dirty()                   # display only: no solver file changes
        if not live.enabled:
            self.console.write("Live Field: publishing is off (applies at the next Calculate).")
            return
        if not live.surfaces:
            self.console.warn("Live Field: select a plane or at least one boundary zone.")
            return
        self._livefield_arm = True
        self._live_tabs_closed.clear()
        self.gtabs.setCurrentWidget(self.graphics)
        self.live_monitor.refresh()              # new quantity at once from the last frame, then live updates
        surfaces = {s["name"]: s for s in live.surfaces}
        if self.live_monitor.request(interval=live.interval, fields=live.fields, surfaces=surfaces,
                                     publish_now=True):
            self.console.write("Live Field: request sent to the running solver; the display updates at "
                               "the next iteration.")
        elif self.live_monitor.current_status().attached:
            self.live_monitor.refresh()          # solver finished: redraw its last published values
        else:
            self.console.write("Live Field: no solver is publishing now; the display starts with the "
                               f"next Calculate (every {live.interval} iterations).")

    def _livefield_redraw(self, draw: dict):
        """Display quantity / colormap changed in the dialog: redraw from the last published frame now
        (the solver publishes every checked field; waiting for its next update is not needed)."""
        self.dialog_state["live"] = dict(draw)
        self.model.live.display = draw.get("key", "") if draw.get("picked") else ""
        if self.graphics.live_active and self.live_monitor.current_status().attached:
            self._livefield_arm = True
            self.live_monitor.refresh()

    def _livefield_status(self, st):
        if st.attached and st.running and self._livefield_run != st.run_id:
            self._livefield_run = st.run_id
            if self.model.live.show and self.model.live.surfaces:
                self._livefield_arm = True       # a new run started (here, in MiHAD or by MCP)
        if st.message and st.message != getattr(self, "_livefield_msg", ""):
            self.console.warn(f"Live Field: {st.message}")
        self._livefield_msg = st.message

    def _livefield_frame(self, frame):
        self._update_live_droplets()
        if frame.geometry_changed:
            self._live_geom_seq += 1
        if self.live_tabs or self.graphics.live_active:
            self._live_last = (frame, dict(self.dialog_state.get("live") or {}))
        if self.live_tabs:
            self._update_live_tabs(frame)
        if not (self._livefield_arm or self.graphics.live_active):
            return
        draw = dict(self.dialog_state.get("live") or {})
        # A single quantity only when the user picked one; otherwise every published field.
        if not draw.pop("picked", False):
            draw["key"] = LIVE_ALL
        draw.setdefault("key", self.model.live.display or LIVE_ALL)
        try:
            shown = self.graphics.show_live(frame, **draw)
        except Exception as exc:  # noqa: BLE001 - a display problem must never disturb the run
            self.console.error(f"Live Field display failed: {exc}")
            self._livefield_arm = False
            return
        if shown:
            self._livefield_arm = False
            self._live_last = (frame, dict(self.dialog_state.get("live") or {}))
            self._update_live_tabs(frame)

    # ---- spray droplets in the live view -----------------------------------
    _live_drop_key = None

    def _update_live_droplets(self):
        """Newest vtkCloud file of the running spray case -> parcel points over the live contours."""
        if self.case_dir is None or not getattr(self.model.live, "droplets", True):
            return
        d = self.case_dir / "postProcessing" / "liveDroplets"
        try:
            files = sorted(d.glob("*.vtp"), key=lambda f: f.stat().st_mtime)
        except OSError:
            return
        if not files:
            return
        newest = files[-1]
        try:
            key = (newest.name, newest.stat().st_mtime_ns)
        except OSError:
            return
        if key == self._live_drop_key:
            return
        try:
            import pyvista as pv
            cloud = pv.read(str(newest))
            pts = np.asarray(cloud.points, dtype=float).reshape(-1, 3)
        except Exception:  # noqa: BLE001 - being written: the next frame reads it
            return
        self._live_drop_key = key
        for old in files[:-3]:                     # keep the folder small (the solver adds one per update)
            try:
                old.unlink()
            except OSError:
                pass
        self._set_live_droplets(pts)

    def _set_live_droplets(self, pts):
        for view in [self.graphics, *getattr(self, "live_tabs", {}).values()]:
            try:
                view.set_live_droplets(pts)
            except Exception as exc:  # noqa: BLE001 - a display problem must never disturb the run
                self.console.error(f"Live droplets display failed: {exc}")
                return

    # ---- one tab per live field ------------------------------------------
    def _update_live_tabs(self, frame):
        """Keep a "Live <field>" tab for every published field; redraw only the one on screen."""
        from ..core import live_fields
        keys = [k for k, _ in live_fields.display_keys(frame) if ":" not in k]
        for k in list(self.live_tabs):
            if k not in keys:
                self._remove_live_tab(k)
        for k in keys:
            if k in self.live_tabs or k in self._live_tabs_closed:
                continue
            view = GraphicsView()
            view.message.connect(lambda m: self.console.write(m))
            view._live_seq = None
            self.live_tabs[k] = view
            self.gtabs.addTab(view, icon("display"), f"Live {k}")
        cur = self.gtabs.currentWidget()
        for k, view in self.live_tabs.items():
            if view is cur:
                self._draw_live_tab(k)

    def _draw_live_tab(self, key: str):
        view = self.live_tabs.get(key)
        if view is None or self._live_last is None:
            return
        frame, draw = self._live_last
        if view._live_seq != self._live_geom_seq:
            view._live_items = {}                   # missed a geometry change while hidden: rebuild
        d = {k: v for k, v in draw.items() if k not in ("picked", "vmin", "vmax")}
        d["key"], d["auto_range"] = key, True
        try:
            view.show_live(frame, **d)
            view._live_seq = self._live_geom_seq
        except Exception as exc:  # noqa: BLE001 - a display problem must never disturb the run
            self.console.error(f"Live Field display ({key}) failed: {exc}")

    def _live_tab_shown(self, idx: int):
        w = self.gtabs.widget(idx)
        for k, view in getattr(self, "live_tabs", {}).items():
            if view is w:
                self._draw_live_tab(k)

    def _remove_live_tab(self, key: str):
        view = self.live_tabs.pop(key, None)
        if view is None:
            return
        i = self.gtabs.indexOf(view)
        if i >= 0:
            self.gtabs.removeTab(i)
        try:
            view.plotter.close()
        except Exception:  # noqa: BLE001
            pass
        view.deleteLater()

    def graphics_setup(self, kind: str):
        if kind == "particles":
            return self.particles_setup()
        if kind == "live":
            return self.live_field_setup()
        if kind == "mesh":
            return self.dlg_mesh_display()
        if self._raise_result_dialog(kind):
            return
        if not self._need_data():
            return
        d = self.graphics.data
        surfaces = self.graphics.surface_names()
        if kind == "contours":
            dlg = ContoursDialog(d.fields, surfaces, self.dialog_state.get("contours"),
                                 self.graphics.global_range, self)

            def disp(p):
                self.dialog_state["contours"] = p
                params = {k: v for k, v in p.items() if k != "name"}
                self.graphics.show_contours(**params)
                self.gtabs.setCurrentWidget(self.graphics)
            dlg.display.connect(disp)
        elif kind == "vectors":
            dlg = VectorsDialog(d.fields, surfaces, self.dialog_state.get("vectors"), self)

            def disp(p):
                self.dialog_state["vectors"] = p
                self.graphics.show_vectors(**p)
                self.gtabs.setCurrentWidget(self.graphics)
            dlg.display.connect(disp)
        else:
            dlg = PathlinesDialog(d.fields, surfaces, self.dialog_state.get("pathlines"), self)

            def disp(p):
                self.dialog_state["pathlines"] = p
                self.graphics.show_pathlines(**p)
                self.gtabs.setCurrentWidget(self.graphics)
            dlg.display.connect(disp)
        self._show_result_dialog(kind, dlg)

    def plots_setup(self, kind: str):
        if kind == "residuals":
            self.gtabs.setCurrentWidget(self.residual_plot)
            return
        if self._raise_result_dialog("xy"):
            return
        if not self._need_data():
            return
        d = self.graphics.data
        dlg = XYPlotDialog(d.fields, self.graphics.surface_names(),
                           self.dialog_state.get("xy"), self)
        dlg.plot.connect(self._xy_plot)
        self._show_result_dialog("xy", dlg)

    def _xy_plot(self, p: dict):
        self.dialog_state["xy"] = p
        q = quantity(p["key"])
        label = f"{q[2]} [{q[3]}]" if q[3] else q[2]
        direction = np.asarray(p["direction"], dtype=float)
        direction /= max(np.linalg.norm(direction), 1e-30)
        series = []
        for name in p["surfaces"]:
            ds = self.graphics.get_surface(name)
            if ds is None:
                continue
            is_line = self.graphics.surface_kind(name) == "line"
            arr, is_point = compute(ds, p["key"], self.graphics.ctx,
                                    point_data=p["node_values"] or is_line)
            if arr is None:
                continue
            pts = ds.points if is_point else ds.cell_centers().points
            if p["x_function"] == "length" and is_line and "Distance" in ds.point_data:
                x = np.asarray(ds.point_data["Distance"])
            elif p["x_function"] == "length":
                x = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))])
            else:
                x = pts @ direction
            mask = np.isfinite(arr)
            if is_line and "vtkValidPointMask" in ds.point_data:
                mask &= np.asarray(ds.point_data["vtkValidPointMask"]).astype(bool)
            order = np.argsort(x[mask])
            series.append((name, x[mask][order], arr[mask][order]))
        if not series:
            self.console.warn("XY plot: no data on the selected surfaces.")
            return
        if p.get("write"):
            path, _ = QFileDialog.getSaveFileName(self, "Write XY data", "xy-plot.csv", "CSV (*.csv)")
            if path:
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(f"surface,position,{label}\n")
                    for n, x, y in series:
                        for a, b in zip(x, y):
                            fh.write(f"{n},{a:.8g},{b:.8g}\n")
                self.console.write(f"XY data written to {path}")
            return
        xlabel = "Curve Length [m]" if p["x_function"] == "length" else \
            f"Position along ({direction[0]:.3g}, {direction[1]:.3g}, {direction[2]:.3g}) [m]"
        title = f"{label}"
        plot = XYPlot(title, xlabel, label)
        for n, x, y in series:
            plot.set_series(n, x, y)
        idx = self.gtabs.addTab(plot, icon("xyplot"), f"XY: {q[2]}")
        self.gtabs.setCurrentIndex(idx)

    def reports_setup(self, kind: str):
        if kind == "mesh-info":
            return self.mesh_info_report()
        if self._raise_result_dialog("report:" + kind):
            return
        if not self._need_data(fields=kind != "volume"):
            return
        d = self.graphics.data
        if kind == "surface":
            dlg = IntegralsDialog(False, d.fields, self.graphics.surface_names(), self)
            dlg.compute.connect(lambda p: dlg.show_result(self._surface_integrals(p)))
        elif kind == "volume":
            dlg = IntegralsDialog(True, d.fields, [z.name for z in self.model.cell_zones], self)
            dlg.compute.connect(lambda p: dlg.show_result(self._volume_integrals(p)))
        elif kind == "fluxes":
            names = [n for n in self.graphics.surface_names(include_interior=False)
                     if n in d.patches]
            dlg = FluxesDialog(names, self.model.models.energy, self)
            dlg.compute.connect(lambda p: dlg.show_result(self._fluxes(p)))
        else:
            walls = [b.name for b in self.model.boundaries if b.zone_type == "wall"]
            dlg = ForcesDialog(walls, self)
            dlg.compute.connect(lambda p: dlg.show_result(self._forces(p)))
        self._show_result_dialog("report:" + kind, dlg)

    def _surface_integrals(self, p) -> str:
        rows = []
        unit = ""
        q = quantity(p["key"]) if p["key"] else None
        for n in p["surfaces"]:
            ds = self.graphics.get_surface(n)
            hint = None
            s = self.graphics.user_surfaces.get(n)
            if s is not None and s.kind == "plane":
                hint = s.normal
            rows.append((n, surface_report(ds, p["report"], p["key"], self.graphics.ctx, hint)))
        rep = p["report"]
        if rep == "area":
            unit, ql = "m2", "Area"
        elif rep == "mass-flow-rate":
            unit, ql = "kg/s", "Mass Flow Rate"
        elif rep == "volume-flow-rate":
            unit, ql = "m3/s", "Volume Flow Rate"
        else:
            ql = q[2] if q else ""
            unit = q[3] if q else ""
            if rep == "integral" and unit:
                unit += "-m2"
            if rep == "uniformity-index":
                unit = ""
        net = None
        if rep in ("area", "mass-flow-rate", "volume-flow-rate", "integral"):
            net = sum(v for _, v in rows if math.isfinite(v))
        elif rep in ("max", "min"):
            vals = [v for _, v in rows if math.isfinite(v)]
            net = (max(vals) if rep == "max" else min(vals)) if vals else None
        elif len(rows) > 1 and rep == "area-weighted-average":
            areas = [surface_report(self.graphics.get_surface(n), "area", None,
                                    self.graphics.ctx) for n, _ in rows]
            net = sum(a * v for a, (_, v) in zip(areas, rows)) / max(sum(areas), 1e-300)
        txt = fluent_table(p["label"], ql, unit, rows, net)
        self.console.write(txt)
        return txt

    def _volume_integrals(self, p) -> str:
        d = self.graphics.data
        val = volume_report(d.internal, p["report"], p["key"], self.graphics.ctx)
        q = quantity(p["key"]) if p["key"] else None
        unit = {"volume": "m3", "mass": "kg"}.get(p["report"], q[3] if q else "")
        ql = {"volume": "Volume", "mass": "Mass"}.get(p["report"], q[2] if q else "")
        txt = fluent_table(p["label"], ql, unit, [(z, val) for z in p["surfaces"][:1]])
        self.console.write(txt)
        return txt

    def _fluxes(self, p) -> str:
        d = self.graphics.data
        rows = []
        ctx = self.graphics.ctx
        if p["option"] == "mass-flow-rate":
            for n in p["surfaces"]:
                rows.append((n, surface_report(d.patches.get(n), "mass-flow-rate", None, ctx)))
            txt = fluent_table("Mass Flow Rate", "", "kg/s", rows,
                               sum(v for _, v in rows if math.isfinite(v)))
        else:
            from ..core.integrals import _areas_normals, _rho_cells
            t_ref = 298.15
            for n in p["surfaces"]:
                ds = d.patches.get(n)
                b = self.model.boundary(n)
                if ds is None or b is None:
                    continue
                area, nrm = _areas_normals(ds)
                if b.zone_type == "wall":
                    if "wallHeatFlux" in ds.cell_data:
                        q = float((np.asarray(ds.cell_data["wallHeatFlux"]) * area).sum())
                    else:
                        q = float("nan")
                else:
                    if "U" in ds.cell_data and "T" in ds.cell_data:
                        un = np.einsum("ij,ij->i", np.asarray(ds.cell_data["U"]), nrm)
                        rho = _rho_cells(ds, ctx)
                        q = float((-rho * ctx.cp * (np.asarray(ds.cell_data["T"]) - t_ref) *
                                   un * area).sum())
                    else:
                        q = float("nan")
                rows.append((n, q))
            txt = fluent_table("Total Heat Transfer Rate", "", "W", rows,
                               sum(v for _, v in rows if math.isfinite(v)))
            txt += ("\n(walls: integral of wallHeatFlux; inlets/outlets: enthalpy flux "
                    "rho*cp*(T-298.15 K) with positive values entering the domain)")
        self.console.write(txt)
        return txt

    def _forces(self, p) -> str:
        from ..core.integrals import _areas_normals
        d = self.graphics.data
        direction = np.asarray(p["direction"], dtype=float)
        direction /= max(np.linalg.norm(direction), 1e-30)
        rows = []
        for n in p["surfaces"]:
            ds = d.patches.get(n)
            if ds is None:
                continue
            area, nrm = _areas_normals(ds)
            ps, _ = compute(ds, "static-pressure", self.graphics.ctx, point_data=False)
            if ps is None:
                rows.append((n, float("nan")))
                continue
            f = (ps[:, None] * nrm * area[:, None]).sum(axis=0)
            rows.append((n, float(f @ direction)))
        txt = fluent_table("Forces - Direction Vector "
                           f"({direction[0]:.3g} {direction[1]:.3g} {direction[2]:.3g})",
                           "Pressure Force (gauge)", "N", rows,
                           sum(v for _, v in rows if math.isfinite(v)))
        txt += "\n(viscous forces: use a Force report definition - forces function object)"
        self.console.write(txt)
        return txt

    def new_surface(self, kind: str):
        if not self.require_mesh():
            return
        if self.graphics.data is None:
            self.reload_graphics()
            self.graphics.wait()
        b = self.graphics.data.bounds() if self.graphics.data else None
        existing = [s.name for s in self.model.surfaces] + [x.name for x in self.model.boundaries]
        dlg = SurfaceDialog(kind, b, existing, self)
        if dlg.exec():
            s = dlg.result()
            self.model.surfaces.append(s)
            self.set_dirty()
            self.surfaces_changed()
            self.console.write(f"Surface {s.name} created ({kind}).")
            if self.graphics.current[0] == "mesh":
                self.graphics.show_mesh(surfaces=None)

    def surfaces_changed(self):
        self.graphics.user_surfaces = {s.name: s for s in self.model.surfaces}
        self.refresh_all()

    def save_picture(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save Picture", str((self.case_dir or Path.home())
                                                                        / "picture.png"),
                                              "PNG (*.png);;JPEG (*.jpg)")
        if path:
            self.graphics.save_picture(path)
            self.console.write(f"Picture saved: {path}")

    def export_paraview(self):
        if not self.require_case():
            return
        foam = self.case_dir / f"{self.case_dir.name}.foam"
        foam.touch()
        pv = find_paraview()
        if pv:
            QProcess.startDetached(pv, [str(foam)])
            self.console.write(f"Opening {foam} in ParaView ...")
        else:
            QMessageBox.information(self, "ParaView", f"ParaView was not found. Open this file "
                                                      f"in ParaView:\n{foam}")

    def export_vtk(self):
        self.run_utility("foamToVTK", ["-latestTime"], title="Exporting VTK (foamToVTK)")

    # ================================================================== #
    # Console commands
    # ================================================================== #
    def on_command(self, cmd: str):
        parts = cmd.split()
        head = parts[0].lower().strip("/")
        args = parts[1:]
        c = self.console
        if head in ("help", "?"):
            c.write("Commands:\n"
                    "  it N | solve/iterate N   run N iterations (time steps when transient)\n"
                    "  init | solve/initialize  initialize the solution\n"
                    "  stop                      interrupt the calculation\n"
                    "  check | mesh/check        run checkMesh\n"
                    "  info | mesh/info          mesh size, extents, volumes\n"
                    "  write                     write the case\n"
                    "  case                      check case set-up\n"
                    "  apps                      list MiHAD CFD applications\n"
                    "  clear                     clear the console\n"
                    "  <MiHAD CFD utility> [args] run a utility on this case, e.g.\n"
                    "                            checkMesh -allGeometry, foamToVTK -latestTime")
            return
        if head in ("it", "iterate", "solve/iterate", "solve/it"):
            try:
                n = int(args[0])
            except (IndexError, ValueError):
                c.error("usage: it <number>")
                return
            if self.model.transient:
                self.model.run.n_time_steps = n
            else:
                self.model.run.iterations = n
            self.pages["run-calculation"].refresh()
            self.calculate()
            return
        if head in ("init", "solve/initialize", "initialize"):
            return self.initialize()
        if head == "stop":
            return self.stop_calculation()
        if head in ("check", "mesh/check"):
            return self.check_mesh()
        if head in ("info", "mesh/info"):
            return self.mesh_info_report()
        if head == "write":
            return self.write_case()
        if head in ("write-data", "wd"):
            return self.write_data()
        if head in ("write-case-data", "wcd"):
            return self.write_case_data()
        if head == "case":
            return self.check_case()
        if head == "clear":
            return c.clear()
        if head == "apps":
            return self._list_apps()
        if self.inst and self.inst.has_app(parts[0]):
            if not self.require_case():
                return
            self.runner.submit(FoamJob(parts[0], args, log_name=f"log.{parts[0]}",
                                       allow_fail=True))
            return
        c.error(f"Unknown command '{parts[0]}' (type help).")

    def _list_apps(self):
        if self.inst:
            apps = self.inst.list_apps()
            self.console.write(f"{len(apps)} MiHAD CFD applications in {self.inst.bin_dir}:")
            for i in range(0, len(apps), 6):
                self.console.write("  " + "".join(f"{a:<32}" for a in apps[i:i + 6]))

    def _parallel_info(self):
        msg = ("This MiHAD CFD build uses the serial dummy Pstream library: solvers run on one "
               "process and '-parallel' is not available.\n\ndecomposePar can still prepare "
               "processor directories, but a compatible MS-MPI Pstream build is needed to run "
               "them in parallel.")
        if self.inst and self.inst.parallel_available:
            msg = ("MS-MPI support detected. Set CPU Cores in Run Calculation and click "
                   "Calculate. MiHAD CFD decomposes the mesh, runs the solver with MPI, "
                   "keeps results in processor folders. Use Results > Reconstruct Case when needed.")
        QMessageBox.information(self, "Parallel", msg)

    def _workflow_help(self):
        QMessageBox.information(self, "MiHAD CFD workflow", (
            "1. File > New Case (empty folder), then File > Import > Mesh\n"
            "   (MSH .msh: zone types are kept) or Domain > Box Mesh.\n"
            "2. Domain > Check / Scale (mesh in metres).\n"
            "3. Setup > General: pressure/density based, steady/transient, gravity.\n"
            "4. Setup > Models: Energy, Viscous (k-epsilon, SST k-omega, SA, LES).\n"
            "5. Setup > Materials, Cell Zone Conditions (heat sources), Boundary Conditions.\n"
            "6. Solution > Methods, Controls, Report Definitions, Monitors.\n"
            "7. Solution > Initialization > Initialize, then Run Calculation > Calculate.\n"
            "   Combustion: Physics > Species > Partially Premixed (FGM): Chemistry,\n"
            "   Calculate FGM / PDF Table, then Discrete Phase (injections) and the\n"
            "   FGM solver on the General page (reactingFGMFoam, simpleSprayFGMFOAM,\n"
            "   sprayFGMFoam).\n"
            "8. Results > Contours / Vectors / Pathlines / XY Plot / Reports.\n\n"
            "Generated MiHAD CFD files: Solution > Preview Files. Raw solver output: "
            "'Solver output' toggle on the console."))

    # ================================================================== #
    def closeEvent(self, ev):
        if self._pause_state == "stopping":
            ev.ignore()
            return
        # Detaching first would leave a paused solver waiting for a command.
        pause = self._pause_file
        pending = {"requested", "loading", "paused"}
        if (self.runner.busy and not self._watch_external and pause is not None
                and self._pause_state in pending):
            ev.ignore()
            choice = QMessageBox.question(
                self, APP_TITLE,
                "Request a checkpoint, stop the solver and exit?\n"
                "The solver cannot confirm that the checkpoint was saved. "
                "Cancel keeps this window open.",
                QMessageBox.Save | QMessageBox.Cancel, QMessageBox.Cancel)
            # The modal dialog processes events, including solver completion.
            if (choice != QMessageBox.Save or not self.runner.busy or self._watch_external
                    or self._pause_file != pause or self._pause_state not in pending):
                return
            try:
                pause.with_name(pause.name + "-stop").touch()
            except OSError as exc:
                self.console.error(f"Could not stop the paused solver: {exc}")
                return
            self._stop_requested = True
            self._pause_state = "stopping"
            self._busy_changed(True)
            return
        if self.runner.detached:            # background job: keeps running, watch again later
            self.runner.detach()
            self.solver_running = False
            self._watch_external = False
        if self.runner.busy:
            r = QMessageBox.question(self, APP_TITLE, "A calculation is running. Stop it and "
                                                      "exit?")
            if r != QMessageBox.Yes:
                ev.ignore()
                return
            self.runner.kill()
        if not self.maybe_save():
            ev.ignore()
            return
        self._save_session()
        self._session_timer.stop()
        self._job_scan.stop()
        for k in list(self.live_tabs):
            self._remove_live_tab(k)
        try:
            self.graphics.plotter.close()
        except Exception:  # noqa: BLE001
            pass
        ev.accept()
