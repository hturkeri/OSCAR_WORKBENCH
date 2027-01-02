"""Solution task pages."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QHBoxLayout, QVBoxLayout, QGridLayout, QFormLayout, QPushButton,
                               QRadioButton, QButtonGroup, QCheckBox, QLabel, QListWidget,
                               QListWidgetItem, QComboBox, QSpinBox, QMenu, QMessageBox, QWidget,
                               QToolButton)

from ...core.model import ReportDefinition
from ..widgets import NumEdit, VecEdit, group, combo, set_combo, with_unit
from ..icons import icon
from .base import TaskPage

SPATIAL = [("first-order-upwind", "First Order Upwind"),
           ("second-order-upwind", "Second Order Upwind"),
           ("quick", "QUICK"), ("bounded-central", "Bounded Central Differencing"),
           ("central", "Central Differencing")]


class MethodsPage(TaskPage):
    title = "Solution Methods"
    help_text = ("Pressure-velocity coupling -> SIMPLE (consistent no) / SIMPLEC (consistent "
                 "yes) for steady runs; PISO (nOuterCorrectors 1) or PIMPLE (= MSH transient "
                 "SIMPLE, nOuterCorrectors = Max Iterations/Time Step) for transient runs.\n\n"
                 "Spatial discretization -> divSchemes in system/fvSchemes:\n"
                 "  First Order Upwind   bounded Gauss upwind\n"
                 "  Second Order Upwind  bounded Gauss linearUpwind grad(X)\n"
                 "  QUICK                bounded Gauss QUICK\n"
                 "  Bounded Central      bounded Gauss limitedLinear 1\n"
                 "Gradient: default Gauss linear for all fields, including pressure. "
                 "Alternatives: leastSquares and Gauss pointLinear.\n"
                 "Transient formulation: First Order -> Euler, Second Order -> backward.")

    def build(self):
        pg = group("Pressure-Velocity Coupling")
        self.scheme = QComboBox()
        pg.layout().addRow("Scheme", self.scheme)
        self.flux = combo([("Kurganov", "Kurganov"), ("Tadmor", "Tadmor")])
        pg.layout().addRow("Flux Type (density-based)", self.flux)
        self.lay.addWidget(pg)
        sg = group("Spatial Discretization")
        f: QFormLayout = sg.layout()
        self.grad = combo([("green-gauss-cell", "Gauss linear"),
                           ("least-squares", "leastSquares"),
                           ("green-gauss-node", "Gauss pointLinear")])
        f.addRow("Gradient", self.grad)
        self.pres = combo([("linear", "Second Order (linear interpolation)")])
        f.addRow("Pressure", self.pres)
        self.mom = combo(SPATIAL)
        f.addRow("Momentum", self.mom)
        self.turb_lbl = QLabel("Turbulence (k, epsilon/omega)")
        self.turb = combo(SPATIAL)
        f.addRow(self.turb_lbl, self.turb)
        self.en_lbl = QLabel("Energy")
        self.en = combo(SPATIAL)
        f.addRow(self.en_lbl, self.en)
        self.lay.addWidget(sg)
        tg = group("Transient Formulation")
        self.tf = combo([("first-order-implicit", "First Order Implicit (Euler)"),
                         ("second-order-implicit", "Bounded Second Order Implicit (backward)")])
        tg.layout().addRow(self.tf)
        self.tgroup = tg
        self.lay.addWidget(tg)
        ag = group("Advanced (MiHAD CFD)")
        self.lim = combo([("none", "None"), ("cell-limited", "cellLimited 1"),
                          ("cell-md-limited", "cellMDLimited 1")])
        ag.layout().addRow("Gradient Limiter", self.lim)
        self.pressure_grad = combo([("default", "Use gradient and limiter above"),
                                    ("gauss-linear", "Gauss linear (unlimited)")])
        self.pressure_grad.setToolTip("Overrides only the pressure field gradient in fvSchemes.")
        ag.layout().addRow("Pressure Gradient", self.pressure_grad)
        self.nonorth = combo([("corrected", "corrected"), ("limited-0.5", "limited corrected 0.5"),
                              ("limited-0.33", "limited corrected 0.33"),
                              ("uncorrected", "uncorrected")])
        ag.layout().addRow("Non-Orthogonal Correction", self.nonorth)
        self.nnoc = QSpinBox()
        self.nnoc.setRange(0, 10)
        ag.layout().addRow("Non-Orthogonal Correctors", self.nnoc)
        self.lay.addWidget(ag)
        b = QPushButton("Default")
        b.clicked.connect(self.default)
        self.lay.addWidget(b, 0, Qt.AlignLeft)
        for c in (self.scheme, self.flux, self.grad, self.mom, self.turb, self.en, self.tf,
                  self.lim, self.nonorth):
            c.currentIndexChanged.connect(self.changed)
        self.nnoc.valueChanged.connect(self.changed)

    def load(self):
        me = self.m.methods
        tr = self.m.transient
        self.scheme.blockSignals(True)
        self.scheme.clear()
        items = [("PISO", "PISO"), ("PIMPLE", "SIMPLE / PIMPLE (outer iterations)")] if tr \
            else [("SIMPLE", "SIMPLE"), ("SIMPLEC", "SIMPLEC")]
        for k, lab in items:
            self.scheme.addItem(lab, k)
        if me.p_v_coupling not in [k for k, _ in items]:
            me.p_v_coupling = items[0][0] if not tr else "PIMPLE"
        set_combo(self.scheme, me.p_v_coupling)
        self.scheme.blockSignals(False)
        density = self.m.general.solver_type == "density-based"
        self.scheme.setEnabled(not density)
        self.flux.setEnabled(density)
        set_combo(self.flux, me.flux_scheme)
        set_combo(self.grad, me.gradient)
        set_combo(self.mom, me.momentum)
        set_combo(self.turb, me.turbulence)
        set_combo(self.en, me.energy)
        set_combo(self.tf, me.transient_formulation)
        set_combo(self.lim, me.gradient_limiter)
        set_combo(self.pressure_grad, me.pressure_gradient)
        set_combo(self.nonorth, me.non_orthogonal)
        self.nnoc.setValue(me.n_non_orth_correctors)
        turb = self.m.models.viscous.turbulent
        self.turb.setEnabled(turb)
        self.en.setEnabled(self.m.models.energy)
        self.tgroup.setVisible(tr)

    def apply(self):
        me = self.m.methods
        old = me.p_v_coupling
        me.p_v_coupling = self.scheme.currentData() or me.p_v_coupling
        me.flux_scheme = self.flux.currentData()
        me.gradient = self.grad.currentData()
        me.momentum = self.mom.currentData()
        me.turbulence = self.turb.currentData()
        me.energy = self.en.currentData()
        me.transient_formulation = self.tf.currentData()
        me.gradient_limiter = self.lim.currentData()
        me.pressure_gradient = self.pressure_grad.currentData()
        me.non_orthogonal = self.nonorth.currentData()
        me.n_non_orth_correctors = self.nnoc.value()
        if old != me.p_v_coupling and "SIMPLEC" in (old, me.p_v_coupling):
            self.mw.apply_recommended_controls(announce=True)

    def default(self):
        from ...core.model import Methods
        keep = self.m.methods.p_v_coupling
        self.m.methods = Methods(p_v_coupling=keep)
        self.mw.set_dirty()
        self.refresh()


class ControlsPage(TaskPage):
    title = "Solution Controls"
    help_text = ("Under-relaxation factors -> relaxationFactors in system/fvSolution "
                 "(fields: p / p_rgh, rho; equations: U, k|epsilon|omega, h). They are not used "
                 "with PISO (no outer iterations). Recommended values are set automatically when "
                 "the solver family changes (e.g. when gravity + energy select buoyantSimpleFoam).")

    def build(self):
        g = group("Under-Relaxation Factors")
        f: QFormLayout = g.layout()
        self.p = NumEdit(0.3)
        self.rho = NumEdit(1.0)
        self.u = NumEdit(0.7)
        self.t = NumEdit(0.8)
        self.e = NumEdit(0.9)
        self.p_lbl = QLabel("Pressure")
        f.addRow(self.p_lbl, self.p)
        self.rho_lbl = QLabel("Density")
        f.addRow(self.rho_lbl, self.rho)
        f.addRow("Momentum", self.u)
        self.t_lbl = QLabel("Turbulence (k, epsilon, omega, nuTilda)")
        f.addRow(self.t_lbl, self.t)
        self.e_lbl = QLabel("Energy")
        f.addRow(self.e_lbl, self.e)
        self.sp = NumEdit(0.9)
        self.sp_lbl = QLabel("Pdf / Progress (Zmean, Zvar, C)")
        f.addRow(self.sp_lbl, self.sp)
        self.cht = QSpinBox()
        self.cht.setRange(1, 100)
        self.cht.setToolTip("Fluid and solid energy sweeps per iteration or time step until the "
                            "shared walls agree.")
        f.addRow("CHT Coupling Sweeps", self.cht)
        self.form = f
        self.lay.addWidget(g)
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setStyleSheet("color:#7a4b00;")
        self.lay.addWidget(self.note)
        row = QHBoxLayout()
        b = QPushButton("Default")
        b.clicked.connect(lambda: (self.mw.apply_recommended_controls(announce=True),
                                   self.refresh()))
        row.addWidget(b)
        b2 = QPushButton("Equations...")
        b2.setEnabled(False)
        row.addWidget(b2)
        b3 = QPushButton("Limits...")
        b3.setEnabled(False)
        row.addWidget(b3)
        b4 = QPushButton("Advanced...")
        b4.clicked.connect(self.advanced)
        row.addWidget(b4)
        row.addStretch(1)
        self.lay.addLayout(row)
        for w in (self.p, self.rho, self.u, self.t, self.e, self.sp):
            w.valueChanged.connect(self.changed)
        self.cht.valueChanged.connect(self.changed)

    def load(self):
        c = self.m.controls
        self.cht.setValue(c.cht_iterations)
        self.form.setRowVisible(self.cht, self.m.multi_region)
        self.sp.setValue(c.urf_species)
        self.form.setRowVisible(self.sp, self.m.models.fgm_on)
        self.p.setValue(c.urf_pressure)
        self.rho.setValue(c.urf_density)
        self.u.setValue(c.urf_momentum)
        self.t.setValue(c.urf_turbulence)
        self.e.setValue(c.urf_energy)
        w = self.mw.writer()
        self.p_lbl.setText("Pressure (p_rgh)" if w.buoyant else "Pressure")
        comp = not w.incompressible
        self.rho.setEnabled(comp)
        self.t.setEnabled(self.m.models.viscous.turbulent)
        self.e.setEnabled(self.m.models.energy)
        piso = self.m.transient and self.m.methods.p_v_coupling == "PISO"
        self.note.setText("PISO: under-relaxation is not applied (single outer iteration)."
                          if piso else "")

    def apply(self):
        c = self.m.controls
        c.urf_pressure = self.p.value()
        c.urf_density = self.rho.value()
        c.urf_momentum = self.u.value()
        c.urf_turbulence = self.t.value()
        c.urf_energy = self.e.value()
        c.urf_species = self.sp.value()
        c.cht_iterations = self.cht.value()

    def advanced(self):
        from ..widgets import FluentDialog
        c = self.m.controls
        dlg = FluentDialog("Advanced Solution Controls", self,
                           help_text="Linear solver settings in system/fvSolution.")
        g = group("Pressure equation (p / p_rgh)")
        ps = combo([("GAMG", "GAMG (algebraic multigrid)"), ("PCG", "PCG + DIC")], c.p_solver)
        g.layout().addRow("Solver", ps)
        pt = NumEdit(c.p_tolerance)
        g.layout().addRow("Tolerance", pt)
        pr = NumEdit(c.p_rel_tol)
        g.layout().addRow("Relative Tolerance", pr)
        dlg.body.addWidget(g)
        g2 = group("Other equations (U, k, epsilon, omega, h)")
        g2.layout().addRow("Solver", QLabel("smoothSolver / symGaussSeidel"))
        ot = NumEdit(c.other_tolerance)
        g2.layout().addRow("Tolerance", ot)
        orl = NumEdit(c.other_rel_tol)
        g2.layout().addRow("Relative Tolerance", orl)
        dlg.body.addWidget(g2)
        g3 = group("Pressure-velocity algorithm")
        nc = QSpinBox()
        nc.setRange(1, 10)
        nc.setValue(c.n_correctors)
        g3.layout().addRow("Pressure Correctors (PISO/PIMPLE nCorrectors)", nc)
        mp = QCheckBox("Momentum Predictor")
        mp.setChecked(c.momentum_predictor)
        g3.layout().addRow(mp)
        dlg.body.addWidget(g3)
        if dlg.exec():
            c.p_solver = ps.currentData()
            c.p_tolerance = pt.value()
            c.p_rel_tol = pr.value()
            c.other_tolerance = ot.value()
            c.other_rel_tol = orl.value()
            c.n_correctors = nc.value()
            c.momentum_predictor = mp.isChecked()
            self.mw.set_dirty()


class ReportDefsPage(TaskPage):
    title = "Report Definitions"
    help_text = ("Report definitions become MiHAD CFD function objects in system/controlDict and "
                 "are plotted live during the calculation (Report Plot tabs).")

    def build(self):
        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(lambda *_: self.edit())
        self.lay.addWidget(self.list)
        row = QHBoxLayout()
        new = QToolButton()
        new.setText("New")
        new.setPopupMode(QToolButton.InstantPopup)
        menu = QMenu(new)
        sm = menu.addMenu("Surface Report")
        from ..dialogs.results_dialogs import SURF_DEF_OPS, VOL_DEF_OPS
        for k, lab in SURF_DEF_OPS:
            sm.addAction(lab, lambda k=k: self.mw.new_report("surface", k))
        vm = menu.addMenu("Volume Report")
        for k, lab in VOL_DEF_OPS:
            vm.addAction(lab, lambda k=k: self.mw.new_report("volume", k))
        fm = menu.addMenu("Force Report")
        fm.addAction("Force...", lambda: self.mw.new_report("force", "force"))
        new.setMenu(menu)
        row.addWidget(new)
        for txt, fn in (("Edit...", self.edit), ("Delete", self.delete)):
            b = QPushButton(txt)
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch(1)
        self.lay.addLayout(row)

    def load(self):
        self.list.clear()
        for r in self.m.reports:
            desc = r.operation.replace("-", " ")
            where = ", ".join(r.surfaces) if r.surfaces else "all"
            it = QListWidgetItem(icon("report"), f"{r.name}   [{r.kind}: {desc} of "
                                                 f"{r.quantity} on {where}]")
            it.setData(Qt.UserRole, r.name)
            self.list.addItem(it)

    def edit(self):
        it = self.list.currentItem()
        if it:
            self.mw.edit_report(it.data(Qt.UserRole))

    def delete(self):
        it = self.list.currentItem()
        if it:
            name = it.data(Qt.UserRole)
            self.m.reports = [r for r in self.m.reports if r.name != name]
            self.mw.set_dirty()
            self.mw.refresh_all(keep_page=True)


class MonitorsPage(TaskPage):
    title = "Monitors"

    def build(self):
        g = group("Residuals, Statistic and Force Monitors", QVBoxLayout())
        self.res = QListWidget()
        self.res.setMaximumHeight(60)
        self.res.itemDoubleClicked.connect(lambda *_: self.mw.dlg_residuals())
        g.layout().addWidget(self.res)
        b = QPushButton("Edit...")
        b.clicked.connect(self.mw.dlg_residuals)
        g.layout().addWidget(b, 0, Qt.AlignLeft)
        self.lay.addWidget(g)
        g2 = group("Report Plots", QVBoxLayout())
        self.rep = QListWidget()
        g2.layout().addWidget(self.rep)
        self.lay.addWidget(g2)

    def load(self):
        self.res.clear()
        r = self.m.residuals
        self.res.addItem(f"Residuals - {'Print, ' if r.print_console else ''}"
                         f"{'Plot' if r.plot else ''}")
        self.rep.clear()
        for rep in self.m.reports:
            if rep.plot:
                self.rep.addItem(QListWidgetItem(icon("monitor"), f"{rep.name}-rplot"))


class InitializationPage(TaskPage):
    title = "Solution Initialization"
    help_text = ("Standard initialization writes uniform internal fields to 0/ (and removes "
                 "previous results). Hybrid initialization additionally runs potentialFoam to "
                 "get a potential-flow velocity / pressure field (incompressible only). "
                 "Patch... runs setFields on a box, sphere or cylinder region.")

    def build(self):
        g = group("Initialization Methods", QVBoxLayout())
        self.hyb = QRadioButton("Hybrid Initialization (potentialFoam)")
        self.std = QRadioButton("Standard Initialization")
        self.grp = QButtonGroup(self)
        self.grp.addButton(self.hyb)
        self.grp.addButton(self.std)
        g.layout().addWidget(self.hyb)
        g.layout().addWidget(self.std)
        self.lay.addWidget(g)
        cg = group("Compute from")
        self.cfrom = QComboBox()
        cg.layout().addRow(self.cfrom)
        self.lay.addWidget(cg)
        iv = group("Initial Values")
        f: QFormLayout = iv.layout()
        self.pg = NumEdit(0.0)
        f.addRow("Gauge Pressure [Pa]", self.pg)
        self.ux = NumEdit(0.0)
        self.uy = NumEdit(0.0)
        self.uz = NumEdit(0.0)
        f.addRow("X Velocity [m/s]", self.ux)
        f.addRow("Y Velocity [m/s]", self.uy)
        self.uz_lbl = QLabel("Z Velocity [m/s]")
        f.addRow(self.uz_lbl, self.uz)
        self.vf = NumEdit(0.0)
        f.addRow("Liquid Volume Fraction", self.vf)
        self.fm = NumEdit(0.0)
        f.addRow("Mean Mixture Fraction", self.fm)
        self.fv = NumEdit(0.0)
        f.addRow("Mixture Fraction Variance", self.fv)
        self.pc = NumEdit(0.0)
        f.addRow("Progress Variable", self.pc)
        self.fgm_note = QLabel()
        self.fgm_note.setWordWrap(True)
        self.fgm_note.setStyleSheet("color:#2f5f8f;")
        f.addRow(self.fgm_note)
        self.form = f
        self.lay.addWidget(iv)
        row = QHBoxLayout()
        self.initialize_button = QPushButton("Initialize")
        self.initialize_button.setObjectName("InitializeAction")
        self.initialize_button.clicked.connect(self.mw.initialize)
        row.addWidget(self.initialize_button)
        b2 = QPushButton("Reset")
        b2.clicked.connect(self.reset)
        row.addWidget(b2)
        b3 = QPushButton("Patch...")
        b3.clicked.connect(self.mw.dlg_patch)
        row.addWidget(b3)
        row.addStretch(1)
        self.lay.addLayout(row)
        self.init_status = QLabel()
        self.init_status.setWordWrap(True)
        self.lay.addWidget(self.init_status)
        self.init_status.hide()
        self.status_case = None
        self.cfrom.activated.connect(self.compute_from)
        for w in (self.pg, self.ux, self.uy, self.uz,
                  self.vf, self.fm, self.fv, self.pc):
            w.valueChanged.connect(self.changed)
        self.hyb.toggled.connect(self.changed)

    def set_initialization_status(self, message="", *, running=False, success=False):
        self.status_case = self.mw.case_dir
        self.initialize_button.setEnabled(not running)
        self.initialize_button.setText("Initializing..." if running else "Initialize")
        self.init_status.setText(message)
        color = "#176447" if success else "#334e68" if running else "#a12622"
        self.init_status.setStyleSheet(f"color:{color}; font-weight:600; padding:6px;")
        self.init_status.setVisible(bool(message))

    def load(self):
        if self.status_case != self.mw.case_dir:
            self.set_initialization_status()
        self.mw.writer().initialize_properties_from_inlet()
        i = self.m.init
        (self.hyb if i.method == "hybrid" else self.std).setChecked(True)
        self.hyb.setEnabled(self.mw.writer().incompressible)
        self.cfrom.clear()
        self.cfrom.addItem("all-zones", "all-zones")
        for b in self.m.boundaries:
            if b.is_inlet or b.is_outlet:
                self.cfrom.addItem(b.name, b.name)
        set_combo(self.cfrom, i.compute_from)
        self.pg.setValue(i.gauge_pressure)
        self.ux.setValue(i.velocity[0])
        self.uy.setValue(i.velocity[1])
        self.uz.setValue(i.velocity[2])
        self.vf.setValue(i.volume_fraction)
        self.form.setRowVisible(self.vf, self.m.models.vof_on)
        self.fm.setValue(i.mixture_fraction)
        self.fv.setValue(i.mixture_variance)
        self.pc.setValue(i.progress)
        fgm = self.m.models.fgm_on
        for w in (self.fm, self.fv, self.pc):
            self.form.setRowVisible(w, fgm)
        self.form.setRowVisible(self.fgm_note, fgm)
        if fgm:
            t = self.mw.fgm_table()
            if t is None:
                self.fgm_note.setText("No FGM table yet - Species > Calculate FGM / PDF.")
            else:
                try:
                    st = t.state(i.temperature, i.mixture_fraction, i.mixture_variance,
                                 i.progress, "Initialization")
                    self.fgm_note.setText(f"Transported initial state: C = {st['C']:.5g}, "
                                          f"ha = {st['ha']:.6g} J/kg")
                except Exception as exc:  # noqa: BLE001
                    self.fgm_note.setText(f"<span style='color:#b00'>{exc}</span>")
        self.form.setRowVisible(self.uz, not (self.mw.mesh_info and self.mw.mesh_info.is_2d))

    def apply(self):
        i = self.m.init
        i.method = "hybrid" if self.hyb.isChecked() else "standard"
        i.compute_from = self.cfrom.currentData() or "all-zones"
        i.gauge_pressure = self.pg.value()
        i.velocity = [self.ux.value(), self.uy.value(), self.uz.value()]
        i.volume_fraction = min(max(self.vf.value(), 0.0), 1.0)
        i.mixture_fraction = min(max(self.fm.value(), 0.0), 1.0)
        i.mixture_variance = max(self.fv.value(), 0.0)
        i.progress = min(max(self.pc.value(), 0.0), 1.0)
        self.mw.writer().initialize_properties_from_inlet()

    def compute_from(self, *_):
        name = self.cfrom.currentData()
        self.m.init.compute_from = name
        if name and name != "all-zones":
            self.mw.init_from_zone(name)
        self.refresh()

    def reset(self):
        from ...core.model import Initialization
        self.m.init = Initialization()
        self.set_initialization_status()
        self.mw.set_dirty()
        self.refresh()


class ResultFilesGroup:
    """When, how many and in which format results are written (controlDict writeInterval, purgeWrite, writeFormat).

    Shown on Calculation Activities and Run Calculation; both edit the same RunSettings."""

    def __init__(self, page: TaskPage, title: str):
        self.page = page
        self.box = group(title)
        f = self.box.layout()
        self.every = QSpinBox()
        self.every.setRange(1, 10 ** 7)
        self.every.setToolTip("writeInterval: results are written once per this many iterations / time steps.")
        self.every_lbl = QLabel("Autosave Every (Iterations)")
        f.addRow(self.every_lbl, self.every)
        self.fmt = combo([("binary", "Binary"), ("ascii", "ASCII")])
        self.fmt.setToolTip("writeFormat: Binary is smaller, faster and keeps full precision; "
                            "ASCII can be read in a text editor.")
        f.addRow("Data File Format", self.fmt)
        self.keep = QSpinBox()
        self.keep.setRange(0, 10000)
        self.keep.setSpecialValueText("keep all")
        self.keep.setToolTip("purgeWrite: older results are deleted. 0 = keep all results.")
        f.addRow("Retain Only the Most Recent Files", self.keep)
        page.lay.addWidget(self.box)
        self.every.valueChanged.connect(page.changed)
        self.keep.valueChanged.connect(page.changed)
        self.fmt.currentIndexChanged.connect(page.changed)

    def load(self):
        r = self.page.m.run
        self.every.setValue(r.autosave_every)
        self.keep.setValue(r.retain_files)
        set_combo(self.fmt, r.write_format)
        self.every_lbl.setText("Autosave Every (Time Steps)" if self.page.m.transient
                               else "Autosave Every (Iterations)")

    def apply(self):
        r = self.page.m.run
        r.autosave_every = self.every.value()
        r.retain_files = self.keep.value()
        r.write_format = self.fmt.currentData()


class ActivitiesPage(TaskPage):
    title = "Calculation Activities"

    def build(self):
        self.files = ResultFilesGroup(self, "Autosave")
        lab = QLabel("Autosave -> writeInterval, Format -> writeFormat, Retain -> purgeWrite in "
                     "system/controlDict; also available under Run Calculation. "
                     "The data at the end of every calculation is always written. Older results are "
                     "deleted; choose 'keep all' before a run whose iterations will be averaged.")
        lab.setWordWrap(True)
        lab.setStyleSheet("color:#555;")
        self.lay.addWidget(lab)
        # Debug mode (core/debugmode.py): solver diagnostics + OSCAR_debug.md report after the run
        dg = group("Debug")
        self.debug = combo([("off", "Off"), ("on", "On (min/max, FPE stack trace, report)"),
                            ("full", "Full (+ NaN fill, FGMThermo debug, snapshot ring)")])
        dg.layout().addRow("Debug Mode", self.debug)
        self.snap = QSpinBox()
        self.snap.setRange(0, 10 ** 6)
        self.snap.setSpecialValueText("off")
        dg.layout().addRow("Full: Snapshot Every (Iterations)", self.snap)
        self.snap_keep = QSpinBox()
        self.snap_keep.setRange(1, 100)
        dg.layout().addRow("Full: Snapshots Kept", self.snap_keep)
        self.lay.addWidget(dg)
        self.debug.currentIndexChanged.connect(self.changed)
        self.snap.valueChanged.connect(self.changed)
        self.snap_keep.valueChanged.connect(self.changed)

    def load(self):
        r = self.m.run
        self.files.load()
        set_combo(self.debug, getattr(r, "debug_level", "off"))
        self.snap.setValue(int(getattr(r, "debug_snapshot_every", 0)))
        self.snap_keep.setValue(int(getattr(r, "debug_snapshot_keep", 3)))

    def apply(self):
        r = self.m.run
        self.files.apply()
        r.debug_level = self.debug.currentData()
        r.debug_snapshot_every = self.snap.value()
        r.debug_snapshot_keep = self.snap_keep.value()


class RunPage(TaskPage):
    title = "Run Calculation"

    def build(self):
        row = QHBoxLayout()
        b = QPushButton("Check Case...")
        b.clicked.connect(self.mw.check_case)
        row.addWidget(b)
        b2 = QPushButton("Preview Case Files...")
        b2.clicked.connect(self.mw.preview_case)
        row.addWidget(b2)
        row.addStretch(1)
        self.lay.addLayout(row)

        parallel = group("Execution")
        self.cores = QSpinBox()
        self.cores.setRange(1, 1024)
        self.cores.setToolTip("1 runs in serial. Multiple cores require an MS-MPI MiHAD CFD installation.")
        parallel.layout().addRow("CPU Cores", self.cores)
        self.lay.addWidget(parallel)

        self.steady = group("Iterations")
        self.n_iter = QSpinBox()
        self.n_iter.setRange(1, 10 ** 7)
        self.steady.layout().addRow("Number of Iterations", self.n_iter)
        self.rep_s = QSpinBox()
        self.rep_s.setRange(1, 10000)
        self.steady.layout().addRow("Reporting Interval", self.rep_s)
        self.lay.addWidget(self.steady)

        self.trans = group("Time Advancement")
        f: QFormLayout = self.trans.layout()
        self.method = combo([("fixed", "Fixed"), ("adaptive", "Adaptive (Courant number)")])
        f.addRow("Time Stepping Method", self.method)
        self.dt = NumEdit(1e-3)
        f.addRow("Time Step Size [s]", self.dt)
        self.nts = QSpinBox()
        self.nts.setRange(1, 10 ** 8)
        f.addRow("Number of Time Steps", self.nts)
        self.maxit = QSpinBox()
        self.maxit.setRange(1, 1000)
        f.addRow("Max Iterations/Time Step", self.maxit)
        self.maxco = NumEdit(1.0)
        f.addRow("Max Courant Number", self.maxco)
        self.maxalpha = NumEdit(1.0)
        self.maxalpha.setToolTip("maxAlphaCo: Courant number limit in the interface cells")
        f.addRow("Max Interface Courant Number", self.maxalpha)
        self.maxdt = NumEdit(1.0)
        f.addRow("Max Time Step Size [s]", self.maxdt)
        self.rep_t = QSpinBox()
        self.rep_t.setRange(1, 10000)
        f.addRow("Reporting Interval", self.rep_t)
        self.lay.addWidget(self.trans)

        self.files = ResultFilesGroup(self, "Result Files")

        self.info = QLabel()
        self.info.setWordWrap(True)
        self.info.setStyleSheet("color:#2f5f8f; padding:6px; background:#eef4fa; "
                                "border:1px solid #c5d8ec;")
        self.lay.addWidget(self.info)
        row = QHBoxLayout()
        self.calc = QPushButton("  Calculate  ")
        self.calc.setObjectName("CalculateAction")
        self.calc.setIcon(icon("run"))
        self.calc.clicked.connect(self.mw.calculate)
        row.addWidget(self.calc)
        self.stop = QPushButton("  Interrupt  ")
        self.stop.setObjectName("InterruptAction")
        self.stop.setIcon(icon("stop"))
        self.stop.clicked.connect(self.mw.stop_calculation)
        self.stop.setEnabled(False)
        row.addWidget(self.stop)
        row.addStretch(1)
        self.lay.addLayout(row)
        for w in (self.cores, self.n_iter, self.rep_s, self.nts, self.maxit, self.rep_t):
            w.valueChanged.connect(self.changed)
        for w in (self.dt, self.maxco, self.maxalpha, self.maxdt):
            w.valueChanged.connect(self.changed)
        self.method.currentIndexChanged.connect(self.changed)

    def load(self):
        r = self.m.run
        tr = self.m.transient
        self.steady.setVisible(not tr)
        self.trans.setVisible(tr)
        self.cores.setValue(r.cores)
        self.n_iter.setValue(r.iterations)
        self.rep_s.setValue(r.reporting_interval)
        self.rep_t.setValue(r.reporting_interval)
        self.files.load()
        set_combo(self.method, "adaptive" if r.adaptive else "fixed")
        self.dt.setValue(r.time_step)
        self.nts.setValue(r.n_time_steps)
        self.maxit.setValue(r.max_iter_per_step)
        self.maxit.setEnabled(self.m.methods.p_v_coupling != "PISO")
        ad = r.adaptive
        self.trans.layout().setRowVisible(self.maxco, ad)
        self.trans.layout().setRowVisible(self.maxdt, ad)
        self.trans.layout().setRowVisible(self.maxalpha, ad and self.m.models.vof_on)
        self.maxalpha.setValue(self.m.models.vof.max_alpha_courant)
        self.maxco.setValue(r.max_courant)
        self.maxdt.setValue(r.max_delta_t)
        w = self.mw.writer()
        t0 = w.latest_time() if self.mw.case_dir else 0
        self.info.setText(f"MiHAD CFD application: <b>{w.solver}</b><br>"
                          f"Current data: time/iteration {t0:g}   "
                          f"(iterations so far: {self.m.iteration_count})")
        self.set_running(self.mw.runner.busy)

    def apply(self):
        r = self.m.run
        r.cores = self.cores.value()
        r.iterations = self.n_iter.value()
        r.reporting_interval = self.rep_t.value() if self.m.transient else self.rep_s.value()
        self.files.apply()
        r.adaptive = self.method.currentData() == "adaptive"
        r.time_step = self.dt.value()
        r.n_time_steps = self.nts.value()
        r.max_iter_per_step = self.maxit.value()
        r.max_courant = self.maxco.value()
        r.max_delta_t = self.maxdt.value()
        self.m.models.vof.max_alpha_courant = self.maxalpha.value()
        ad = r.adaptive
        self.trans.layout().setRowVisible(self.maxco, ad)
        self.trans.layout().setRowVisible(self.maxdt, ad)
        self.trans.layout().setRowVisible(self.maxalpha, ad and self.m.models.vof_on)

    def set_running(self, running: bool):
        self.cores.setEnabled(not running)
        state = self.mw._pause_state
        paused = running and state == "paused"
        self.calc.setText("  Resume  " if paused else "  Calculate  ")
        self.calc.setEnabled(not running or paused)
        self.stop.setEnabled(running and state == "running")
