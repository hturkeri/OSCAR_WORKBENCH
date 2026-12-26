"""Species (FGM), Discrete Phase, Injections, Spark Ignition and table display dialogs.

The layout follows the corresponding MSH dialogs:

* Species Model > Partially Premixed Combustion > Flamelet Generated Manifold
  with the Chemistry / Boundary / Flamelet / Table / Premix / Properties tabs,
  "Calculate FGM", "Calculate PDF Table" and "Display ..." buttons.
* Discrete Phase Model (interaction, unsteady tracking, physical models) and
  Set Injection Properties.
* Spark Ignition.
"""
from __future__ import annotations

import copy
import math
import re
from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QVBoxLayout, QHBoxLayout, QGridLayout, QFormLayout, QRadioButton,
                               QButtonGroup, QCheckBox, QLabel, QLineEdit, QComboBox, QTabWidget,
                               QWidget, QListWidget, QListWidgetItem, QPushButton, QMessageBox,
                               QGroupBox, QSpinBox, QTableWidget, QTableWidgetItem, QHeaderView,
                               QFileDialog, QSlider, QDialog, QDialogButtonBox, QApplication,
                               QCompleter, QDoubleSpinBox)

from ...core.model import (FGMModel, DPMModel, Injection, IgnitionModel, FGM_SOLVERS,
                           FGM_SOLVER_INFO, STRAINED_FLAME, DIFFUSION_FLAME)
from ...core.casewriter import (OPENFOAM_LIQUIDS, BREAKUP_COEFFS, BREAKUP_PRESETS,
                                breakup_coefficients)
from ...fgmengine.liquid_names import clean_liquid_name
from ...core import fgmlink
from ..widgets import FluentDialog, NumEdit, VecEdit, combo, set_combo, with_unit, group

SPECIES_HELP = """Partially Premixed Combustion - Flamelet Generated Manifold (FGM)

Chemistry: Cantera mechanism (YAML; gri30.yaml is built in), fuel and oxidizer
stream compositions (mole fractions, SPECIES:value,...) and temperatures. The
table is generated at the operating pressure (Operating Conditions).

Flamelet: two flamelet types, both solved with MiChem, the built-in flame
solver that holds total enthalpy exactly (Cantera only supplies thermodynamic,
transport and reaction-rate data; unity Lewis number).
  Premixed: strained premixed flamelets (fresh mixture against its own
  equilibrium products), one per mixture fraction point. Every flamelet
  between pure oxidizer and pure fuel is solved; none is interpolated from its
  neighbours, and the table is not written if one fails.
  Diffusion: fuel and oxidizer meet by diffusion (flamelet equations in
  mixture-fraction space). Steady flamelets are solved from the lowest scalar
  dissipation rate (closest to equilibrium) up to extinction; from there the
  extinguishing flamelet supplies the partially burnt states down to the
  unburnt mixture. Use it when fuel and air enter separately (jet and spray
  flames); premixed flamelets overpredict CO and H2 on the rich side there.
Heat
loss / gain levels extend the manifold in normalized enthalpy eta in [-1, 1].
The progress variable is defined here as C = sum(w_i Y_i).
"Calculate FGM" runs fgm.py.

Table: Favre beta or three-delta PDF for Z x delta(c) x delta(eta) PDF integration (pdf_table.py) on
the mean mixture fraction and normalized variance grid. "Calculate PDF Table"
runs pdf_table.py; the table is copied to constant/fgmTable for the solver.

Premix: turbulent Schmidt number and the
mixture fraction variance dissipation constant (Zvar sink Cvar rho eps/k Zvar).

MiHAD CFD FGM solvers
  reactingFGMFoam            transient gas (PIMPLE)
  simpleSprayFGMFOAM         steady SIMPLE (+ DPM spray, spark ignition)
  rhoSimpleSprayFGMFOAM      the same equations, density kept in rhoThermo
  sprayFGMFoam               transient PIMPLE + DPM spray
  chtMultiRegion*FGMFoam     conjugate heat transfer, mesh with fluid + solid regions
                             (spark ignition)
"Auto" selects the solver from Time (steady / transient) and Discrete Phase."""


def _num_list(text: str) -> list[float]:
    return [float(x) for x in text.replace(";", ",").split(",") if x.strip()]


class SpeciesModelDialog(FluentDialog):
    """MSH 'Species Model' dialog (non-modal; Calculate buttons run in the background)."""
    calculate = Signal(str)          # "fgm" | "pdf" | "both" | "import"
    display = Signal(str)            # "fgm" | "pdf"
    applied = Signal()

    def __init__(self, mw, parent=None):
        super().__init__("Species Model", parent, buttons=("OK", "Apply", "Cancel"),
                         help_text=SPECIES_HELP)
        self.mw = mw
        m = mw.model
        self.f = copy.deepcopy(m.models.fgm)
        self.species_cache: list[str] = []
        top = QHBoxLayout()
        self.body.addLayout(top)

        left = QVBoxLayout()
        top.addLayout(left)
        gm = QGroupBox("Model")
        gl = QVBoxLayout(gm)
        self.mg = QButtonGroup(self)
        self.r_off = QRadioButton("Off")
        self.r_pp = QRadioButton("Partially Premixed Combustion")
        for txt in ("Off", "Species Transport", "Non-Premixed Combustion", "Premixed Combustion",
                    "Partially Premixed Combustion", "Composition PDF Transport"):
            if txt == "Off":
                r = self.r_off
            elif txt.startswith("Partially"):
                r = self.r_pp
            else:
                r = QRadioButton(txt)
                r.setEnabled(False)
                r.setToolTip("Not available - FGM is used for partially premixed combustion")
            self.mg.addButton(r)
            gl.addWidget(r)
        left.addWidget(gm)
        go = QGroupBox("PDF Options")
        ol = QFormLayout(go)
        self.pdf_mode = QComboBox()
        self.pdf_mode.addItem("Flamelet Generated Manifold (FGM)")
        ol.addRow(self.pdf_mode)
        cb = QCheckBox("Inlet Diffusion")
        cb.setChecked(True)
        cb.setEnabled(False)
        ol.addRow(cb)
        left.addWidget(go)
        gs = QGroupBox("MiHAD CFD FGM Solver")
        sl = QVBoxLayout(gs)
        self.solver = QComboBox()
        self.solver.addItem("Auto (from Time and Discrete Phase)", "auto")
        avail = set(mw.inst.fgm_solvers()) if mw.inst else set(FGM_SOLVERS)
        for s in FGM_SOLVERS:
            self.solver.addItem(f"{s}", s)
            i = self.solver.count() - 1
            self.solver.setItemData(i, FGM_SOLVER_INFO[s][3], Qt.ToolTipRole)
            if s not in avail:
                self.solver.setItemData(i, 0, Qt.UserRole - 1)   # disabled item
        set_combo(self.solver, m.general.fgm_solver)
        sl.addWidget(self.solver)
        self.solver_info = QLabel()
        self.solver_info.setWordWrap(True)
        self.solver_info.setStyleSheet("color:#2f5f8f;")
        sl.addWidget(self.solver_info)
        self.solver.currentIndexChanged.connect(self._solver_info)
        left.addWidget(gs)
        left.addStretch(1)

        self.tabs = QTabWidget()
        top.addWidget(self.tabs, 1)
        self._build_chemistry()
        self._build_flamelet()
        self._build_table()
        self._build_premix()
        self._build_properties()

        (self.r_pp if m.models.fgm_on else self.r_off).setChecked(True)
        self.mg.buttonToggled.connect(lambda *_: self._enable())
        self._enable()
        self._solver_info()
        self.btns["Apply"].clicked.connect(self.apply)
        self.btns["OK"].clicked.disconnect()
        self.btns["OK"].clicked.connect(self._ok)
        self.resize(940, 640)

    # ---------------------------------------------------------------- #
    def _build_chemistry(self):
        f = self.f
        w = QWidget()
        v = QVBoxLayout(w)
        g = group("Chemistry")
        fl = g.layout()
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        self.mech = QLineEdit(f.mechanism)
        self.mech.textChanged.connect(lambda: self.species_cache.clear())
        h.addWidget(self.mech, 1)
        b = QPushButton("Browse...")
        b.clicked.connect(self._browse_mech)
        h.addWidget(b)
        b2 = QPushButton("Load Species")
        b2.clicked.connect(self._load_species)
        h.addWidget(b2)
        fl.addRow("Mechanism (Cantera YAML)", row)
        import_button = QPushButton("Import CHEMKIN...")
        import_button.clicked.connect(self._import_chemkin)
        fl.addRow("", import_button)
        self.mech_info = QLabel("Select a Cantera YAML file or import CHEMKIN data to create one.")
        self.mech_info.setWordWrap(True)
        self.mech_info.setStyleSheet("color:#555;")
        fl.addRow("", self.mech_info)
        self.flame_type = combo([(STRAINED_FLAME, "Premixed (MiChem strained premixed flamelets)"),
                                 (DIFFUSION_FLAME, "Diffusion (MiChem diffusion flamelets)")],
                                f.flame_type)
        self.flame_type.setToolTip(
            "Both types are solved with MiChem, the built-in enthalpy-conserving flame solver.\n"
            "Premixed: fresh mixture against its own equilibrium products, one flame per "
            "mixture fraction point.\n"
            "Diffusion: fuel and oxidizer meet by diffusion; steady flamelets up to extinction, "
            "then the extinguishing flamelet down to the unburnt mixture.\n"
            "Changing the type changes the table: run Calculate FGM and Calculate PDF Table again.")
        self.flame_type.currentIndexChanged.connect(self._flame_type_changed)
        fl.addRow("Flamelet Type", self.flame_type)
        self.table_note = QLabel(fgmlink.existing_table_note(*self.mw.fgm_paths(f)))
        self.table_note.setWordWrap(True)
        self.table_note.setStyleSheet("color:#555;")
        fl.addRow("", self.table_note)
        p = self.mw.model.general.operating_pressure
        self.p_lab = QLabel(f"{p:g} Pa  (Operating Conditions)")
        fl.addRow("Operating Pressure", self.p_lab)
        v.addWidget(g)

        gb = group("Boundary (stream compositions, mole fractions)")
        bl = gb.layout()
        self.fuel = QLineEdit(f.fuel)
        self.oxid = QLineEdit(f.oxidizer)
        bl.addRow("Fuel", self.fuel)
        bl.addRow("Oxidizer", self.oxid)
        self.tf = NumEdit(f.fuel_temperature)
        self.to = NumEdit(f.oxidizer_temperature)
        bl.addRow("Fuel Temperature", with_unit(self.tf, "K"))
        bl.addRow("Oxidizer Temperature", with_unit(self.to, "K"))
        be = QPushButton("Edit Stream Compositions...")
        be.clicked.connect(self._edit_streams)
        bl.addRow("", be)
        self.zst = QLabel()
        bl.addRow("Stoichiometric Mixture Fraction", self.zst)
        for e in (self.fuel, self.oxid):
            e.editingFinished.connect(self._update_zst)
        v.addWidget(gb)
        v.addStretch(1)
        self._update_zst()
        self.tabs.addTab(w, "Chemistry")

    def _build_flamelet(self):
        f = self.f
        w = QWidget()
        v = QVBoxLayout(w)
        g = group("Progress Variable")
        fl = g.layout()
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        self.prog = QLineEdit(f.progress)
        h.addWidget(self.prog, 1)
        b = QPushButton("Define...")
        b.clicked.connect(self._edit_progress)
        h.addWidget(b)
        fl.addRow("C = sum(w_i Y_i)", row)
        v.addWidget(g)
        g = group("Flamelet Parameters")
        fl = g.layout()
        self.zc = NumEdit(f.z_count, integer=True)
        fl.addRow("Number of Mixture Fraction Points", self.zc)
        self.zp = NumEdit(f.z_cluster_power)
        fl.addRow("Mixture Fraction Clustering about Zst (power)", self.zp)
        self.cc = NumEdit(f.c_count, integer=True)
        fl.addRow("Number of Progress Variable Points", self.cc)
        self.dn = NumEdit(f.defect_number, integer=True)
        fl.addRow("Number of Heat Loss/Gain Levels (eta)", self.dn)
        self.trise = NumEdit(f.temperature_rise)
        fl.addRow("Maximum Temperature Rise (heat gain)", with_unit(self.trise, "K"))
        self.tmin = NumEdit(f.minimum_temperature)
        fl.addRow("Minimum Temperature (0 = auto)", with_unit(self.tmin, "K"))
        self.strain = NumEdit(f.counterflow_k)
        self.strain.setToolTip("K = -du/dx on the fresh-mixture side (axisymmetric stagnation "
                               "flow).\nThe flame domain is sized by the solver.")
        fl.addRow("Strain Rate (premixed)", with_unit(self.strain, "1/s"))
        self.chi_min = NumEdit(f.diffusion_chi_min)
        self.chi_min.setToolTip("Scalar dissipation rate at Zst of the first steady diffusion "
                                "flamelet: the state closest to equilibrium, c = 1 of the table.\n"
                                "Flamelets follow from here up to extinction. If no steady flamelet "
                                "exists this low, the lowest one found is used and reported in the log.")
        fl.addRow("Lowest Scalar Dissipation Rate (diffusion)", with_unit(self.chi_min, "1/s"))
        self.heat_loss = QCheckBox("Slow the reaction down with heat loss (premixed)")
        self.heat_loss.setChecked(f.heat_loss_source)
        self.heat_loss.setToolTip(
            "Off: cooled gas keeps the reaction rate of the adiabatic flame.\n"
            "On: every flamelet is also solved with more and more heat loss until it goes out, and "
            "the table takes the rate from there.\nNeeds at least 8 heat loss/gain levels "
            "(16 recommended). Takes longer. Calculate FGM and Calculate PDF Table again.")
        fl.addRow(self.heat_loss)
        self.slope = NumEdit(f.slope)
        self.curve = NumEdit(f.curve)
        fl.addRow("Grid Refinement Slope (premixed)", self.slope)
        fl.addRow("Grid Refinement Curvature (premixed)", self.curve)
        self.tout = NumEdit(f.flame_timeout)
        self.tout.setToolTip("Premixed: per flamelet. Diffusion: the whole flamelet family may take "
                             "10 times this limit.")
        fl.addRow("Time Limit per Flamelet", with_unit(self.tout, "s"))
        self.cpu = NumEdit(f.max_cpu, integer=True)
        self.cpu.setToolTip("Flamelets are solved in parallel. Processes beyond the number of "
                            "flamelets speed up each flame;\nresults do not depend on this number.")
        fl.addRow("Number of CPU Processes", self.cpu)
        self.mdir = QLineEdit(f.manifold_dir)
        fl.addRow("Manifold Folder (relative to case)", self.mdir)
        v.addWidget(g)
        h = QHBoxLayout()
        b = QPushButton("Calculate FGM")
        b.setObjectName("Primary")
        b.clicked.connect(lambda: self._calc("fgm"))
        h.addWidget(b)
        b = QPushButton("Calculate FGM && PDF Table")
        b.clicked.connect(lambda: self._calc("both"))
        h.addWidget(b)
        b = QPushButton("Display FGM...")
        b.clicked.connect(lambda: self._disp("fgm"))
        h.addWidget(b)
        h.addStretch(1)
        v.addLayout(h)
        v.addStretch(1)
        self.tabs.addTab(w, "Flamelet")
        self._flame_type_changed()

    def _flame_type_changed(self, *_):
        """Only the parameters of the selected flamelet type can be edited."""
        if not hasattr(self, "chi_min"):
            return
        diffusion = self.flame_type.currentData() == DIFFUSION_FLAME
        self.chi_min.setEnabled(diffusion)
        for widget in (self.strain, self.slope, self.curve):
            widget.setEnabled(not diffusion)

    def _build_table(self):
        f = self.f
        w = QWidget()
        v = QVBoxLayout(w)
        g = group("PDF Table Parameters")
        fl = g.layout()
        self.pdf_model = combo([("beta", "Beta"),
                                ("three-delta", "Three delta (pure streams and mean)")], f.pdf_model)
        self.pdf_model.setToolTip("Changing the PDF changes the combustion closure. Recalculate the table before solving.")
        fl.addRow("Mixture Fraction PDF", self.pdf_model)
        self.mc = NumEdit(f.mean_count, integer=True)
        fl.addRow("Number of Mean Mixture Fraction Points", self.mc)
        self.segs = QLineEdit(f.segregations)
        fl.addRow("Normalized Variance Points", self.segs)
        self.extra = QLineEdit(f.extra_means)
        self.extra.setPlaceholderText("e.g. 0.0427, 0.156 (exact inlet mixture fractions)")
        fl.addRow("Additional Mean Mixture Fraction Points", self.extra)
        self.gmode = combo([("augmented", "Base count + flame / extra nodes"),
                            ("exact", "Exact number of points")], f.mean_grid_mode)
        fl.addRow("Mean Mixture Fraction Grid", self.gmode)
        self.pdir = QLineEdit(f.pdf_dir)
        fl.addRow("PDF Table Folder (relative to case)", self.pdir)
        v.addWidget(g)
        v.addWidget(QLabel("Normalized variance g = Zvar / (Z (1-Z)); progress variable and "
                           "heat-loss axes are taken from the manifold."))
        h = QHBoxLayout()
        b = QPushButton("Calculate PDF Table")
        b.setObjectName("Primary")
        b.clicked.connect(lambda: self._calc("pdf"))
        h.addWidget(b)
        b = QPushButton("Display PDF Table...")
        b.clicked.connect(lambda: self._disp("pdf"))
        h.addWidget(b)
        b = QPushButton("Import PDF Table...")
        b.clicked.connect(lambda: self._calc("import"))
        h.addWidget(b)
        h.addStretch(1)
        v.addLayout(h)
        v.addStretch(1)
        self.tabs.addTab(w, "Table")

    def _build_premix(self):
        f = self.f
        w = QWidget()
        v = QVBoxLayout(w)
        g2 = group("Turbulence-Chemistry Closure")
        f2 = g2.layout()
        self.sct = NumEdit(f.sct)
        f2.addRow("Turbulent Schmidt Number", self.sct)
        self.match_diff = QCheckBox("Match turbulent Prandtl and Schmidt numbers")
        self.match_diff.setChecked(f.match_scalar_diffusion)
        self.match_diff.setToolTip("Use Sct as Prt in the fluid and at the walls. Gas FGM, standard k-epsilon only.")
        f2.addRow(self.match_diff)
        self.coupled_source = QCheckBox("Evaluate progress source from one PIMPLE state")
        self.coupled_source.setChecked(f.coupled_progress_source)
        self.coupled_source.setToolTip("Requires the updated v2106 reactingFGMFoam. Use Z, variance, C and ha from the same outer iteration.")
        f2.addRow(self.coupled_source)
        self.cvar = NumEdit(f.variance_dissipation)
        f2.addRow("Variance Dissipation Constant (Cg)", self.cvar)
        self.cvariance = QCheckBox("Allow burnt and unburnt gas in one cell (progress variable PDF)")
        self.cvariance.setChecked(f.progress_variance)
        self.cvariance.setToolTip(
            "Off: all gas of a cell is equally burnt.\n"
            "On: the variance of the progress variable is solved and the reaction rate is averaged over it.\n"
            "No new table is needed. Cannot be combined with the mixing-limited burning constant.")
        f2.addRow(self.cvariance)
        self.cmix = NumEdit(f.mixing_rate_constant)
        self.cmix.setToolTip(
            "Upper limit of the burning rate: A*epsilon/k applied to the unburnt remainder. 0 = no limit.\n"
            "The table assumes that all gas in a cell is equally burnt, so without a limit the fuel "
            "always burns completely.\nStandard eddy-dissipation value: 4. Needs a solver built "
            "with this option; older ones ignore it.")
        f2.addRow("Mixing-Limited Burning Constant (0 = off)", self.cmix)
        self.levap = NumEdit(f.evaporation_enthalpy)
        self.levap.setToolTip(
            "Spray only, for tables with heat-loss dependent reaction. Heat taken from the gas to "
            "evaporate 1 kg of fuel;\nit is not counted as heat loss when the reaction rate is read. "
            "Methanol: about 1.17e6 J/kg. 0 = off.")
        f2.addRow("Heat of Evaporation left out of the Reaction Rate", with_unit(self.levap, "J/kg"))
        self.ptol = NumEdit(f.pressure_tolerance)
        f2.addRow("Relative Pressure Tolerance of the Table", self.ptol)
        self.enforce_ptol = QCheckBox("Stop solver outside table pressure tolerance")
        self.enforce_ptol.setChecked(f.enforce_pressure_tolerance)
        self.enforce_ptol.setToolTip(
            "Uses absolute pressure in cells and on boundary faces. "
            "The chemistry table remains at its reference pressure."
        )
        f2.addRow(self.enforce_ptol)
        v.addWidget(g2)
        v.addWidget(QLabel("Spark ignition: Models > Species > Spark Ignition... "
                           "(simpleSprayFGMFOAM)."))
        v.addStretch(1)
        self.tabs.addTab(w, "Premix")

    def _build_properties(self):
        w = QWidget()
        v = QVBoxLayout(w)
        self.props = QLabel()
        self.props.setWordWrap(True)
        self.props.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.props.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        v.addWidget(self.props, 1)
        h = QHBoxLayout()
        b = QPushButton("Check FGM Engine")
        b.clicked.connect(self._check_engine)
        h.addWidget(b)
        h.addStretch(1)
        v.addLayout(h)
        self.tabs.addTab(w, "Properties")
        self.refresh_properties()

    # ---------------------------------------------------------------- #
    def refresh_properties(self):
        mw = self.mw
        self.table_note.setText(fgmlink.existing_table_note(*mw.fgm_paths(self._values())))
        lines = []
        t = mw.fgm_table()
        if t is None:
            lines.append("<b>FGM table</b>: none in constant/ of this case.")
        else:
            s = t.summary()
            lines.append("<b>FGM table (constant/fgmTable)</b>")
            lines.append(f"Axes Zmean x Zseg x c x eta: {' x '.join(map(str, s.shape))}, "
                         f"{s.columns} fields, {len(s.species)} species")
            lines.append(f"Pressure: {s.pressure:g} Pa;  T range: {s.t_min:.1f} ... "
                         f"{s.t_max:.1f} K")
            lines.append(f"Fuel: {s.fuel};  Oxidizer: {s.oxidizer}")
            lines.append(f"Progress variable: {s.progress};  Mechanism: {s.mechanism}")
            if s.z_st is not None:
                lines.append(f"Stoichiometric mixture fraction: {s.z_st:.6g}")
        md, pd = mw.fgm_paths(self._values())
        lines.append("")
        lines.append(f"<b>Manifold</b>: {md}  ({'ready' if (md / 'manifold.npz').is_file() else 'not calculated'})")
        lines.append(f"<b>PDF table</b>: {pd}  ({'ready' if (pd / 'table.npz').is_file() else 'not calculated'})")
        lines.append("")
        lines.append("<b>Transported</b>: Zmean, Zvar, physical C, absolute ha (+ U, p, "
                     "turbulence). T, rho, cp, mu, lambda, Y_i and the C source come from the "
                     "table.")
        self.props.setText("<br>".join(lines))

    def _check_engine(self):
        info = self.mw.fgm_engine_info(force=True)
        if info:
            QMessageBox.information(self, "FGM Engine",
                                    f"Python: {info['python']}\nCantera {info['cantera']}, "
                                    f"NumPy {info['numpy']}, SciPy {info['scipy']}\n"
                                    f"Engine: {info['engine']}")

    def _solver_info(self):
        s = self.solver.currentData()
        if s == "auto":
            g = self.mw.model.general
            dpm = self.mw.model.models.dpm.enabled
            if self.mw.model.multi_region:
                s2 = "chtMultiRegionSimpleSprayFGMFoam" if g.time == "steady" else \
                    "chtMultiRegionReactingFGMFoam"
            elif g.time == "steady":
                s2 = "simpleSprayFGMFOAM"
            else:
                s2 = "sprayFGMFoam" if dpm else "reactingFGMFoam"
            self.solver_info.setText(f"-> {s2} ({FGM_SOLVER_INFO[s2][3]})")
        else:
            mode, spray, cht, txt = FGM_SOLVER_INFO[s]
            self.solver_info.setText(f"{txt}. Time = {mode}"
                                     + ("; needs a multi-region case" if cht else ""))

    def _enable(self):
        on = self.r_pp.isChecked()
        self.tabs.setEnabled(on)
        self.solver.setEnabled(on)
        self.pdf_mode.setEnabled(on)

    def _browse_mech(self):
        d = str(self.mw.case_dir) if self.mw.case_dir else ""
        fn, _ = QFileDialog.getOpenFileName(self, "Cantera mechanism", d,
                                            "Cantera YAML (*.yaml *.yml);;All files (*)")
        if fn:
            self.mech.setText(fn)
            self._load_species()

    def _import_chemkin(self):
        if not self.mw.fgm_engine_info():
            return
        folder = Path(self.mw.case_dir or Path.cwd())
        dialog = QDialog(self)
        dialog.setWindowTitle("Import CHEMKIN")
        form = QFormLayout(dialog)
        inputs = {}
        last_input_dir = folder

        def browse(key, label):
            nonlocal last_input_dir
            path, _ = QFileDialog.getOpenFileName(
                dialog, label, str(last_input_dir), "All files (*)")
            if path:
                inputs[key].setText(path)
                last_input_dir = Path(path).resolve().parent

        for key, label in (("chemistry", "Mechanism"), ("thermo", "Thermo (optional)"),
                           ("transport", "Transport (optional)")):
            field = QLineEdit()
            inputs[key] = field
            row = QHBoxLayout()
            row.addWidget(field, 1)
            button = QPushButton("Browse...")
            button.clicked.connect(lambda checked=False, k=key, title=label: browse(k, title))
            row.addWidget(button)
            form.addRow(label, row)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Save).setText("Create YAML...")
        form.addRow(buttons)
        buttons.rejected.connect(dialog.reject)

        def convert():
            args = ["convert-chemkin"]
            for key, field in inputs.items():
                path = field.text().strip()
                if path:
                    args.extend(("--" + key, str(Path(path).resolve())))
                elif key == "chemistry":
                    QMessageBox.warning(dialog, "Import CHEMKIN", "Select a mechanism file.")
                    return
            output, _ = QFileDialog.getSaveFileName(
                dialog, "Save Cantera YAML", str(folder / "mechanism.yaml"),
                "Cantera YAML (*.yaml *.yml)", options=QFileDialog.DontConfirmOverwrite)
            if not output:
                return
            path = Path(output).resolve()
            if path.suffix.lower() not in (".yaml", ".yml"):
                path = path.with_name(path.name + ".yaml")
            args.extend(("--output", str(path)))
            if path.exists():
                if QMessageBox.question(dialog, "Replace YAML", f"Replace {path}?") != QMessageBox.Yes:
                    return
                args.append("--overwrite")

            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                result = fgmlink.run_helper(self.mw._fgm_python, args, self.mw.fgm_engine_dir())
            except Exception as exc:
                QMessageBox.warning(dialog, "Import CHEMKIN", str(exc))
                return
            finally:
                QApplication.restoreOverrideCursor()
            self.mech.setText(result["path"])
            self.species_cache = []
            dialog.accept()
            self._load_species()

        buttons.accepted.connect(convert)
        dialog.resize(640, dialog.sizeHint().height())
        dialog.exec()

    def _load_species(self) -> list[str]:
        sp = self.mw.fgm_species(self.mech.text().strip())
        if sp:
            self.species_cache = sp["species"]
            self.mech_info.setText(f"{len(sp['species'])} species, {sp['reactions']} reactions, "
                                   f"elements {' '.join(sp['elements'])}")
        return self.species_cache

    def _update_zst(self):
        from ...core.fgmtable import stoichiometric_z
        z = stoichiometric_z(self.fuel.text(), self.oxid.text())
        self.zst.setText(f"{z:.6g}" if z is not None else "(computed during flamelet generation)")

    def _edit_streams(self):
        sp = self.species_cache or self._load_species()
        if not sp:
            return
        dlg = StreamDialog(sp, self.fuel.text(), self.oxid.text(), self)
        if dlg.exec():
            fu, ox = dlg.result()
            self.fuel.setText(fu)
            self.oxid.setText(ox)
            self._update_zst()

    def _edit_progress(self):
        sp = self.species_cache or self._load_species()
        if not sp:
            return
        dlg = ProgressDialog(sp, self.prog.text(), self)
        if dlg.exec():
            self.prog.setText(dlg.value())

    # ---------------------------------------------------------------- #
    def _values(self) -> FGMModel:
        f = copy.deepcopy(self.f)
        f.mechanism = self.mech.text().strip() or "gri30.yaml"
        f.fuel = self.fuel.text().replace(" ", "")
        f.oxidizer = self.oxid.text().replace(" ", "")
        f.fuel_temperature = self.tf.value()
        f.oxidizer_temperature = self.to.value()
        f.z_count = int(self.zc.value())
        f.z_cluster_power = self.zp.value()
        f.c_count = int(self.cc.value())
        f.defect_number = int(self.dn.value())
        f.temperature_rise = self.trise.value()
        f.minimum_temperature = self.tmin.value()
        f.flame_type = self.flame_type.currentData()
        f.counterflow_k = self.strain.value()
        f.diffusion_chi_min = self.chi_min.value()
        f.heat_loss_source = self.heat_loss.isChecked()
        f.slope = self.slope.value()
        f.curve = self.curve.value()
        f.flame_timeout = self.tout.value()
        f.max_cpu = max(1, int(self.cpu.value()))
        f.manifold_dir = self.mdir.text().strip() or "fgm/manifold"
        f.pdf_model = self.pdf_model.currentData()
        f.match_scalar_diffusion = self.match_diff.isChecked()
        f.coupled_progress_source = self.coupled_source.isChecked()
        f.mean_count = int(self.mc.value())
        f.segregations = self.segs.text().replace(" ", "")
        f.extra_means = self.extra.text().replace(" ", "")
        f.mean_grid_mode = self.gmode.currentData()
        f.pdf_dir = self.pdir.text().strip() or "fgm/pdf"
        f.progress = self.prog.text().replace(" ", "")
        f.sct = self.sct.value()
        f.progress_variance = self.cvariance.isChecked()
        f.mixing_rate_constant = self.cmix.value()
        f.evaporation_enthalpy = self.levap.value()
        f.variance_dissipation = self.cvar.value()
        f.pressure_tolerance = self.ptol.value()
        f.enforce_pressure_tolerance = self.enforce_ptol.isChecked()
        return f

    def apply(self) -> bool:
        mw = self.mw
        on = self.r_pp.isChecked()
        f = self._values()
        if on:
            from ...core.fgmlink import validate
            errs = validate(f, mw.model.general.operating_pressure)
            if errs:
                QMessageBox.warning(self, "Species Model", "\n".join(errs))
                return False
        mw.apply_species_model(on, f, self.solver.currentData())
        self.f = f
        self._solver_info()
        self.refresh_properties()
        self.applied.emit()
        return True

    def _ok(self):
        if self.apply():
            self.accept()

    def _calc(self, kind: str):
        if not self.r_pp.isChecked():
            self.r_pp.setChecked(True)
        if self.apply():
            self.calculate.emit(kind)

    def _disp(self, kind: str):
        self.apply()
        self.display.emit(kind)


# ====================================================================== #
class StreamDialog(FluentDialog):
    """Select mechanism species and edit each stream independently."""

    def __init__(self, species: list[str], fuel: str, oxid: str, parent=None):
        super().__init__("Stream Compositions (mole fractions)", parent)
        self.species = set(species)
        self.tables = []
        tabs = QTabWidget()
        self.body.addWidget(tabs)
        for label, composition in (("Fuel", fuel), ("Oxidizer", oxid)):
            page = QWidget()
            layout = QVBoxLayout(page)
            tabs.addTab(page, label)
            picker = QComboBox()
            picker.setEditable(True)
            picker.setInsertPolicy(QComboBox.NoInsert)
            picker.addItems(sorted(species, key=str.casefold))
            picker.completer().setCompletionMode(QCompleter.PopupCompletion)
            picker.completer().setFilterMode(Qt.MatchContains)
            picker.setCurrentIndex(-1)
            picker.lineEdit().setPlaceholderText("Search or select a mechanism species")
            controls = QHBoxLayout()
            controls.addWidget(picker, 1)
            add = QPushButton("Add Species")
            controls.addWidget(add)
            layout.addLayout(controls)

            table = QTableWidget(0, 2)
            table.setHorizontalHeaderLabels(["Species", "Mole Fraction"])
            table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
            layout.addWidget(table)
            self.tables.append(table)
            for entry in composition.split(","):
                name, sep, value = entry.rpartition(":")
                if sep and name.strip():
                    self._add_species(table, name.strip(), value.strip())

            actions = QHBoxLayout()
            remove = QPushButton("Remove Selected")
            normalize = QPushButton("Normalize")
            total = QLabel()
            actions.addWidget(remove)
            actions.addWidget(normalize)
            actions.addStretch(1)
            actions.addWidget(total)
            layout.addLayout(actions)
            add.clicked.connect(lambda _, t=table, p=picker: self._pick(t, p))
            remove.clicked.connect(lambda _, t=table, l=total: self._remove(t, l))
            normalize.clicked.connect(lambda _, t=table: self._normalize(t))
            table.itemChanged.connect(lambda _, t=table, l=total: self._update_total(t, l))
            self._update_total(table, total)
        self.resize(620, 420)

    def _pick(self, table, picker):
        name = picker.currentText().strip()
        if name not in self.species:
            QMessageBox.warning(self, "Stream Composition", "Select a species from the mechanism.")
            return
        self._add_species(table, name, "1" if table.rowCount() == 0 else "0")

    def _add_species(self, table, name, value):
        for row in range(table.rowCount()):
            if table.item(row, 0).text() == name:
                table.setCurrentCell(row, 1)
                return
        row = table.rowCount()
        table.insertRow(row)
        item = QTableWidgetItem(name)
        item.setFlags(item.flags() & ~Qt.ItemIsEditable)
        if name not in self.species:
            item.setToolTip("This species is absent from the selected mechanism.")
        table.setItem(row, 0, item)
        table.setItem(row, 1, QTableWidgetItem(value))
        table.setCurrentCell(row, 1)

    def _remove(self, table, total):
        for row in sorted({index.row() for index in table.selectedIndexes()}, reverse=True):
            table.removeRow(row)
        self._update_total(table, total)

    def _values(self, table):
        values = []
        for row in range(table.rowCount()):
            name = table.item(row, 0).text()
            item = table.item(row, 1)
            try:
                value = float(item.text()) if item is not None else float("nan")
            except ValueError:
                value = float("nan")
            if not math.isfinite(value) or value < 0:
                raise ValueError(f"Enter a finite, nonnegative mole fraction for {name}.")
            values.append((name, value))
        return values

    def _update_total(self, table, label):
        try:
            total = sum(value for _, value in self._values(table))
            label.setText(f"Total: {total:.8g}")
        except ValueError:
            label.setText("Total: invalid fraction")

    def _normalize(self, table):
        try:
            values = self._values(table)
            total = sum(value for _, value in values)
            if not math.isfinite(total) or total <= 0:
                raise ValueError("Enter at least one positive fraction before normalizing.")
        except ValueError as exc:
            QMessageBox.warning(self, "Stream Composition", str(exc))
            return
        for row, (_, value) in enumerate(values):
            table.item(row, 1).setText(f"{value / total:.12g}")

    def result(self) -> tuple[str, str]:
        fuel, oxid = [
            ",".join(f"{name}:{value:.12g}" for name, value in self._values(table) if value > 0)
            for table in self.tables
        ]
        return fuel, oxid

    def accept(self):
        try:
            for label, table in zip(("Fuel", "Oxidizer"), self.tables):
                values = self._values(table)
                unknown = [name for name, value in values if value > 0 and name not in self.species]
                if unknown:
                    raise ValueError(f"{label}: species absent from the mechanism: {', '.join(unknown)}.")
                total = sum(value for _, value in values)
                if not math.isfinite(total) or total <= 0:
                    raise ValueError(f"{label} needs at least one positive mole fraction.")
        except ValueError as exc:
            QMessageBox.warning(self, "Stream Composition", str(exc))
            return
        super().accept()


class ProgressDialog(FluentDialog):
    """Progress variable definition C = sum(w_i Y_i)."""

    def __init__(self, species: list[str], value: str, parent=None):
        super().__init__("Progress Variable Definition", parent)
        self.species = species
        self.body.addWidget(QLabel("C = sum (weight x species mass fraction)"))
        self.t = QTableWidget(0, 2)
        self.t.setHorizontalHeaderLabels(["Species", "Weight"])
        self.t.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.body.addWidget(self.t)
        for it in value.split(","):
            if ":" in it:
                n, w = it.rsplit(":", 1)
                self._add(n.strip(), w)
        h = QHBoxLayout()
        self.sp = QComboBox()
        self.sp.addItems(species)
        h.addWidget(self.sp, 1)
        b = QPushButton("Add")
        b.clicked.connect(lambda: self._add(self.sp.currentText(), "1"))
        h.addWidget(b)
        b = QPushButton("Remove")
        b.clicked.connect(lambda: self.t.removeRow(self.t.currentRow()))
        h.addWidget(b)
        b = QPushButton("CO + CO2")
        b.clicked.connect(self._default)
        h.addWidget(b)
        self.body.addLayout(h)
        self.resize(420, 380)

    def _add(self, name, w):
        for i in range(self.t.rowCount()):
            if self.t.item(i, 0).text() == name:
                return
        i = self.t.rowCount()
        self.t.insertRow(i)
        it = QTableWidgetItem(name)
        it.setFlags(it.flags() & ~Qt.ItemIsEditable)
        self.t.setItem(i, 0, it)
        self.t.setItem(i, 1, QTableWidgetItem(str(w)))

    def _default(self):
        self.t.setRowCount(0)
        for n in ("CO", "CO2"):
            if n in self.species:
                self._add(n, "1")

    def value(self) -> str:
        out = []
        for i in range(self.t.rowCount()):
            n = self.t.item(i, 0).text()
            try:
                w = float(self.t.item(i, 1).text())
            except ValueError:
                w = 0.0
            if w > 0 and math.isfinite(w):
                out.append(f"{n}:{w:g}")
        return ",".join(out)

    def accept(self):
        if not self.value():
            QMessageBox.warning(self, "Progress Variable", "At least one positive weight.")
            return
        super().accept()


# ====================================================================== #
DPM_HELP = """Discrete Phase Model -> MiHAD CFD sprayCloud of the FGM spray solvers
(constant/sprayCloudProperties, libfgmLagrangian).

Interaction with Continuous Phase   coupled true (two-way mass, momentum, energy,
                                    mixture fraction, progress and variance sources)
Unsteady Particle Tracking          transient particles; with the steady solver
                                    (simpleSprayFGMFOAM) the hybrid mode
                                    allowSteadyCarrierTransient is used and every SIMPLE
                                    iteration advances the spray by the particle time step
Drag                                sphereDrag;  Heat transfer RanzMarshall
Evaporation                         liquidEvaporation / liquidEvaporationBoil
Breakup                             ReitzDiwakar, ReitzKHRT, TAB, PilchErdman,
                                    Madabhushi (liquid jet in crossflow: the injection
                                    diameter must be the hole diameter; sets the drag)
Breakup Coefficients                constants of the chosen model; pick a set or type
                                    values (Coefficient Set then shows Custom)

Injections...   opens the Injections list (Create / Copy / Delete / Set...).
Particle boundary conditions are set per zone, as in MSH:
Boundary Conditions > zone > DPM tab (reflect / trap / escape, reflection
coefficients). Walls reflect and openings escape by default.
wall-film (walls only) keeps the liquid as a film that flows and evaporates.

The injected liquid must be compatible with the FGM table: its vapour must lie on
the fuel/oxidizer line (e.g. a CH3OH-air table for methanol). Liquid properties
come from the MiHAD CFD liquidProperties library (name = material)."""


def _disabled_tab(tabs: QTabWidget, title: str, text: str = "Not available in this version."):
    lab = QLabel(text)
    lab.setAlignment(Qt.AlignCenter)
    idx = tabs.addTab(lab, title)
    tabs.setTabEnabled(idx, False)


class DiscretePhaseDialog(FluentDialog):
    """MSH 'Discrete Phase Model': Interaction, Particle Treatment, Tracking /
    Physical Models tabs and the Injections... button."""

    def __init__(self, dpm: DPMModel, mw, parent=None):
        super().__init__("Discrete Phase Model", parent, buttons=("OK", "Injections...", "Cancel"),
                         help_text=DPM_HELP)
        self.d = copy.deepcopy(dpm)
        self.mw = mw
        self._injections_dlg = None
        top = QHBoxLayout()
        self.body.addLayout(top)
        gi = QGroupBox("Interaction")
        il = QVBoxLayout(gi)
        self.on = QCheckBox("Discrete Phase Model (spray) On")
        self.on.setChecked(self.d.enabled)
        il.addWidget(self.on)
        self.inter = QCheckBox("Interaction with Continuous Phase")
        self.inter.setChecked(self.d.interaction)
        il.addWidget(self.inter)
        il.addStretch(1)
        top.addWidget(gi)
        gpt = QGroupBox("Particle Treatment")
        pl = QVBoxLayout(gpt)
        self.unst = QCheckBox("Unsteady Particle Tracking")
        self.unst.setChecked(mw.writer().unsteady_particles if self.d.unsteady_tracking is None
                             else self.d.unsteady_tracking)
        pl.addWidget(self.unst)
        f = QFormLayout()
        self.pdt = NumEdit(self.d.particle_time_step)
        f.addRow("Particle Time Step Size", with_unit(self.pdt, "s"))
        pl.addLayout(f)
        pl.addStretch(1)
        top.addWidget(gpt)

        self.tabs = QTabWidget()
        self.body.addWidget(self.tabs)
        tw = QWidget()
        tf = QFormLayout(tw)
        tf.setLabelAlignment(Qt.AlignLeft)
        gt = group("Tracking Parameters")
        self.mtt = NumEdit(self.d.max_track_time)
        gt.layout().addRow("Max. Tracking Time (steady)", with_unit(self.mtt, "s"))
        self.mco = NumEdit(self.d.max_courant)
        gt.layout().addRow("Max. Particle Courant Number", self.mco)
        tf.addRow(gt)
        self.tabs.addTab(tw, "Tracking")

        pw = QWidget()
        pv = QVBoxLayout(pw)
        gm = group("Options")
        ml = gm.layout()
        self.drag = combo([("sphereDrag", "Spherical")], self.d.drag)
        ml.addRow("Drag Law", self.drag)
        self.breakup_on = QCheckBox("Breakup")
        self.breakup_on.setChecked(self.d.breakup != "none")
        ml.addRow(self.breakup_on)
        self.breakup = combo([("ReitzDiwakar", "Reitz-Diwakar"),
                              ("ReitzKHRT", "KHRT (Kelvin-Helmholtz / Rayleigh-Taylor)"),
                              ("TAB", "TAB"), ("PilchErdman", "Pilch-Erdman"),
                              ("Madabhushi", "Madabhushi (liquid jet in crossflow)")],
                             self.d.breakup if self.d.breakup != "none" else "TAB")
        ml.addRow("Breakup Model", self.breakup)
        self.evap = combo([("liquidEvaporation", "Evaporation (liquidEvaporation)"),
                           ("liquidEvaporationBoil", "Evaporation + Boiling")], self.d.evaporation)
        ml.addRow("Phase Change", self.evap)
        pv.addWidget(gm)
        self.coeff_group = group("Breakup Coefficients")
        self.coeff_set = combo([])
        self.coeff_group.layout().addRow("Coefficient Set", self.coeff_set)
        self.coeff_edits = {}
        self._coeff_model = None
        self._coeff_values = copy.deepcopy(self.d.breakup_coeffs)
        pv.addWidget(self.coeff_group)
        note = QLabel("Drag, breakup and phase change apply to all injections (one spray cloud).")
        note.setWordWrap(True)
        note.setStyleSheet("color:#62748a;")
        pv.addWidget(note)
        pv.addStretch(1)
        self.tabs.addTab(pw, "Physical Models")
        fw = QWidget()
        fv = QVBoxLayout(fw)
        gf = group("Wall Film")
        self.film_splash = QCheckBox("Splashing")
        self.film_splash.setChecked(self.d.film_splash)
        gf.layout().addRow(self.film_splash)
        self.film_damping = QCheckBox("Film Thickness Hinders Splashing")
        self.film_damping.setChecked(self.d.film_damping)
        self.film_damping.setToolTip("Off: only the droplet decides (Mundo's K = 57.7). Use it for "
                                     "high-pressure sprays on nearly dry walls.")
        gf.layout().addRow(self.film_damping)
        self.film_max = NumEdit(self.d.film_max_splash)
        for widget in (self.film_damping, self.film_max):
            self.film_splash.toggled.connect(widget.setEnabled)
            widget.setEnabled(self.d.film_splash)
        gf.layout().addRow("Max. Splashed Fraction", self.film_max)
        self.film_scale = NumEdit(self.d.film_time_scale)
        gf.layout().addRow("Film Time Scale (steady)", self.film_scale)
        fv.addWidget(gf)
        note = QLabel("Applies to walls with the DPM condition wall-film. A film time scale above 1 "
                      "brings the film of a steady calculation to its final state in fewer "
                      "iterations. Transient calculations use 1.")
        note.setWordWrap(True)
        note.setStyleSheet("color:#62748a;")
        fv.addWidget(note)
        fv.addStretch(1)
        self.tabs.addTab(fw, "Wall Film")
        for t in ("UDF", "Numerics", "Parallel"):
            _disabled_tab(self.tabs, t)

        hint = QLabel("Particle boundary conditions: Boundary Conditions > zone > DPM tab "
                      "(walls reflect, openings escape by default).")
        hint.setWordWrap(True)
        hint.setStyleSheet("color:#2f5f8f;")
        self.body.addWidget(hint)
        self.summary = QLabel()
        self.body.addWidget(self.summary)

        self.btns["Injections..."].clicked.connect(self.open_injections)
        self.unst.toggled.connect(self._upd)
        self.on.toggled.connect(self._upd)
        self.breakup_on.toggled.connect(self._upd)
        self.breakup.currentIndexChanged.connect(self._show_breakup_coeffs)
        self.coeff_set.activated.connect(self._apply_coeff_set)
        self._show_breakup_coeffs()
        self.finished.connect(self._close_injections)
        self._fill()
        self._upd()
        self.resize(640, 460)

    def _upd(self):
        on = self.on.isChecked()
        steady = self.mw.writer().steady
        for w in (self.inter, self.unst, self.tabs):
            w.setEnabled(on)
        self.pdt.setEnabled(on and self.unst.isChecked() and steady)
        self.mtt.setEnabled(on and not self.unst.isChecked() and steady)
        self.breakup.setEnabled(on and self.breakup_on.isChecked())
        self.coeff_group.setEnabled(on and self.breakup_on.isChecked())

    # -- breakup coefficients ------------------------------------------ #
    def _read_breakup_coeffs(self):
        """Keep the shown values; only those that differ from the defaults are stored."""
        if self._coeff_model is None:
            return
        defaults = BREAKUP_COEFFS[self._coeff_model]
        changed = {k: e.value() for k, e in self.coeff_edits.items() if e.value() != defaults[k]}
        if changed:
            self._coeff_values[self._coeff_model] = changed
        else:
            self._coeff_values.pop(self._coeff_model, None)

    def _show_breakup_coeffs(self, *_):
        self._read_breakup_coeffs()             # values of the model shown until now
        model = self._coeff_model = self.breakup.currentData()
        form = self.coeff_group.layout()
        for e in self.coeff_edits.values():
            form.removeRow(e)
        self.coeff_edits = {}
        values = {**BREAKUP_COEFFS[model], **self._coeff_values.get(model, {})}
        for key, value in values.items():
            if isinstance(value, str):          # switches, not numbers
                continue
            e = self.coeff_edits[key] = NumEdit(value)
            e.textChanged.connect(self._match_coeff_set)
            form.addRow(key, e)
        self.coeff_set.clear()
        for label in ("Default", *BREAKUP_PRESETS.get(model, {}), "Custom"):
            self.coeff_set.addItem(label, label)
        self._match_coeff_set()

    def _coeff_set_values(self, label) -> dict:
        changes = BREAKUP_PRESETS.get(self._coeff_model, {}).get(label, {})
        return {k: float({**BREAKUP_COEFFS[self._coeff_model], **changes}[k])
                for k in self.coeff_edits}

    def _match_coeff_set(self, *_):
        shown = {k: e.value() for k, e in self.coeff_edits.items()}
        labels = ("Default", *BREAKUP_PRESETS.get(self._coeff_model, {}))
        self.coeff_set.setCurrentIndex(self.coeff_set.findData(
            next((x for x in labels if self._coeff_set_values(x) == shown), "Custom")))

    def _apply_coeff_set(self, *_):
        label = self.coeff_set.currentData()
        if label != "Custom":
            for k, v in self._coeff_set_values(label).items():
                self.coeff_edits[k].blockSignals(True)
                self.coeff_edits[k].setValue(v)
                self.coeff_edits[k].blockSignals(False)
        self._match_coeff_set()

    def accept(self):
        self._read_breakup_coeffs()
        if self.on.isChecked() and self.breakup_on.isChecked():
            try:
                breakup_coefficients(self._coeff_model, self._coeff_values.get(self._coeff_model))
            except ValueError as exc:
                self.tabs.setCurrentIndex(1)
                QMessageBox.warning(self, "Breakup Coefficients", str(exc))
                return
        super().accept()

    def _fill(self):
        n = len(self.d.injections)
        self.summary.setText(f"Injections: {n}" + ("" if n else "  (use Injections... to create one)"))

    def open_injections(self, select: str | None = None):
        dlg = self._injections_dlg
        if dlg is None:
            dlg = InjectionsDialog(self.d.injections, self.mw, self, on_change=self._fill)
            dlg.setAttribute(Qt.WA_DeleteOnClose)
            dlg.destroyed.connect(lambda *_: setattr(self, "_injections_dlg", None))
            self._injections_dlg = dlg
            dlg.show()
        dlg.raise_()
        dlg.activateWindow()
        if select:
            dlg.select(select)
        return dlg

    def _close_injections(self, *_):
        if self._injections_dlg is not None:
            self._injections_dlg.close()

    def result(self) -> DPMModel:
        d = self.d
        d.enabled = self.on.isChecked()
        d.interaction = self.inter.isChecked()
        d.unsteady_tracking = self.unst.isChecked()
        d.particle_time_step = max(self.pdt.value(), 1e-12)
        d.max_track_time = max(self.mtt.value(), 1e-12)
        d.max_courant = max(self.mco.value(), 1e-6)
        d.film_splash = self.film_splash.isChecked()
        d.film_damping = self.film_damping.isChecked()
        d.film_max_splash = min(max(self.film_max.value(), 0.0), 1.0)
        d.film_time_scale = max(self.film_scale.value(), 1.0)
        d.drag = self.drag.currentData()
        d.breakup = self.breakup.currentData() if self.breakup_on.isChecked() else "none"
        self._read_breakup_coeffs()
        d.breakup_coeffs = copy.deepcopy(self._coeff_values)
        d.evaporation = self.evap.currentData()
        return d


INJECTIONS_HELP = """Injections (MSH Discrete Phase > Injections)

Create     new cone injection, opens Set Injection Properties
Copy       duplicate the selected injections
Delete     remove the selected injections
Set...     edit the selected injection (double-click works too)
Display    draw position, axis and cone of the selected (or all) injections
List Properties   print the properties of the selected injections
Read / Write      injections as a JSON file (*.inj.json)

All injections must use the same liquid (one spray cloud). The spray is
written to constant/sprayCloudProperties > injectionModels."""


def unique_injection_name(base: str, names) -> str:
    names = set(names)
    if base not in names:
        return base
    stem = re.sub(r"-\d+$", "", base)
    n = 0
    while f"{stem}-{n}" in names:
        n += 1
    return f"{stem}-{n}"


class InjectionsDialog(FluentDialog):
    """MSH 'Injections' list: filter, Create / Copy / Delete / Set..."""

    def __init__(self, injections: list, mw, parent=None, on_change=None):
        super().__init__("Injections", parent, buttons=("Set...", "Close"),
                         help_text=INJECTIONS_HELP)
        self.injections = injections          # edited in place
        self.mw = mw
        self.on_change = on_change
        self._injection_editor = None
        h = QHBoxLayout()
        self.body.addLayout(h)
        left = QVBoxLayout()
        h.addLayout(left, 1)
        fl = QHBoxLayout()
        fl.addWidget(QLabel("Injections"))
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Filter Text")
        self.filter.textChanged.connect(lambda *_: self._fill())
        fl.addWidget(self.filter, 1)
        left.addLayout(fl)
        self.lst = QListWidget()
        self.lst.setSelectionMode(QListWidget.ExtendedSelection)
        self.lst.itemDoubleClicked.connect(lambda *_: self._edit())
        left.addWidget(self.lst)
        right = QVBoxLayout()
        h.addLayout(right)
        self.buttons = {}
        for t, fn in (("Create", self._create), ("Copy", self._copy), ("Delete", self._delete),
                      ("Display", self._display), ("List Properties", self._list_properties),
                      ("Read...", self._read), ("Write...", self._write)):
            b = QPushButton(t)
            b.clicked.connect(fn)
            right.addWidget(b)
            self.buttons[t] = b
        right.addStretch(1)
        self.btns["Set..."].clicked.connect(self._edit)
        self.finished.connect(self._close_editor)
        self._fill()
        self.resize(520, 360)

    # ------------------------------------------------------------------ #
    def _fill(self):
        sel = set(self.selected_names())
        text = self.filter.text().strip().lower()
        self.lst.clear()
        for j in self.injections:
            if text and text not in j.name.lower():
                continue
            d = j.d_mean if j.diameter_dist == "rosin-rammler" else j.diameter
            it = QListWidgetItem(j.name)
            it.setData(Qt.UserRole, j.name)
            it.setToolTip(f"{j.material}, {j.mass_flow:g} kg/s, d {d * 1e6:g} um, {j.velocity:g} m/s")
            self.lst.addItem(it)
            it.setSelected(j.name in sel)
        has = bool(self.injections)
        for t in ("Copy", "Delete", "List Properties", "Write..."):
            self.buttons[t].setEnabled(has)
        self.btns["Set..."].setEnabled(has)

    def _changed(self):
        self._fill()
        if self.on_change is not None:
            self.on_change()

    def selected_names(self) -> list[str]:
        if not hasattr(self, "lst"):
            return []
        return [it.data(Qt.UserRole) for it in self.lst.selectedItems()]

    def _selected(self) -> list[Injection]:
        names = set(self.selected_names())
        return [j for j in self.injections if j.name in names]

    def _current(self) -> Injection | None:
        it = self.lst.currentItem()
        sel = self._selected()
        if it is not None and it.isSelected():
            name = it.data(Qt.UserRole)
            return next((j for j in self.injections if j.name == name), None)
        return sel[0] if sel else None

    def select(self, name: str):
        self.lst.clearSelection()
        for i in range(self.lst.count()):
            it = self.lst.item(i)
            if it.data(Qt.UserRole) == name:
                self.lst.setCurrentItem(it)
                it.setSelected(True)
                return True
        return False

    def liquids(self) -> list[str]:
        vap = list(dict.fromkeys(clean_liquid_name(v)
                                 for v in self.mw.writer().compatible_vapors()))
        return vap + [x for x in OPENFOAM_LIQUIDS if x not in vap]

    # ------------------------------------------------------------------ #
    def _show_editor(self, dlg, apply):
        if self._injection_editor is not None:
            dlg.deleteLater()
            self._injection_editor.raise_()
            return
        self._injection_editor = dlg
        dlg.setAttribute(Qt.WA_DeleteOnClose)
        dlg.accepted.connect(apply)
        dlg.destroyed.connect(lambda *_: setattr(self, "_injection_editor", None))
        dlg.show()

    def _close_editor(self, *_):
        if self._injection_editor is not None:
            self._injection_editor.reject()

    def _create(self):
        names = [j.name for j in self.injections]
        j = Injection(unique_injection_name("injection-0", names))
        if self.injections:
            j.material = self.injections[0].material
        else:
            vap = [clean_liquid_name(v) for v in self.mw.writer().compatible_vapors()]
            j.material = next((v for v in vap if v in OPENFOAM_LIQUIDS), j.material)
        dlg = InjectionDialog(j, self.liquids(), self, dpm=self._dpm(),
                              taken=names)
        def apply():
            new = dlg.result()
            self.injections.append(new)
            self._changed()
            self.select(new.name)
        self._show_editor(dlg, apply)

    def _copy(self):
        for j in self._selected():
            c = copy.deepcopy(j)
            c.name = unique_injection_name(j.name + "-copy", [x.name for x in self.injections])
            self.injections.append(c)
        self._changed()

    def _delete(self):
        names = set(self.selected_names())
        if not names:
            return
        self.injections[:] = [j for j in self.injections if j.name not in names]
        self._changed()

    def _edit(self):
        original = self._current()
        if original is None:
            return
        others = [j.name for j in self.injections if j is not original]
        dlg = InjectionDialog(original, self.liquids(), self, dpm=self._dpm(), taken=others)
        def apply():
            new = dlg.result()
            for index, injection in enumerate(self.injections):
                if injection is original:
                    self.injections[index] = new
                    break
            self._changed()
            self.select(new.name)
        self._show_editor(dlg, apply)

    def _dpm(self):
        p = self.parent()
        if isinstance(p, DiscretePhaseDialog):
            return p.d
        model = getattr(self.mw, "model", None)
        return model.models.dpm if model is not None else None

    def _display(self):
        sel = self._selected()
        self.mw.display_injections(sel or list(self.injections))

    def _list_properties(self):
        from dataclasses import asdict
        lines = []
        for j in self._selected() or list(self.injections):
            lines.append(f"[{j.name}]")
            for k, v in asdict(j).items():
                if k != "name":
                    lines.append(f"  {k} = {v}")
        text = "\n".join(lines)
        console = getattr(self.mw, "console", None)
        if console is not None:
            console.write(text)
        QMessageBox.information(self, "Injection Properties", text or "No injections.")

    def _read(self):
        import json
        path, _ = QFileDialog.getOpenFileName(self, "Read Injections", "",
                                              "Injections (*.inj.json *.json)")
        if not path:
            return
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            if isinstance(data, dict):
                data = data.get("injections", [data])
            fields = set(Injection.__dataclass_fields__)
            new = [Injection(**{k: v for k, v in x.items() if k in fields}) for x in data]
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Read Injections", f"Cannot read {path}:\n{exc}")
            return
        for j in new:
            j.name = unique_injection_name(j.name, [x.name for x in self.injections])
            self.injections.append(j)
        self._changed()

    def _write(self):
        import json
        from dataclasses import asdict
        items = self._selected() or list(self.injections)
        if not items:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Write Injections", "injections.inj.json",
                                              "Injections (*.inj.json *.json)")
        if not path:
            return
        Path(path).write_text(json.dumps({"injections": [asdict(j) for j in items]}, indent=2),
                              encoding="utf-8")


class InjectionDialog(FluentDialog):
    """MSH 'Set Injection Properties' (cone injection, droplet particles)."""

    def __init__(self, inj: Injection, liquids: list[str], parent=None, dpm: DPMModel | None = None,
                 taken=()):
        super().__init__("Set Injection Properties", parent)
        self.j = copy.deepcopy(inj)
        self.taken = set(taken)
        j = self.j
        top = QGridLayout()
        self.body.addLayout(top)
        top.addWidget(QLabel("Injection Name"), 0, 0)
        self.name = QLineEdit(j.name)
        top.addWidget(self.name, 1, 0)
        top.addWidget(QLabel("Injection Type"), 0, 1)
        self.typ = combo([("cone", "cone")], j.injection_type)
        top.addWidget(self.typ, 1, 1)
        top.addWidget(QLabel("Reference Frame"), 2, 0)
        frame = combo([("global", "global")], "global")
        frame.setEnabled(False)
        top.addWidget(frame, 3, 0)

        gpt = QGroupBox("Particle Type")
        ph = QHBoxLayout(gpt)
        self.ptype = QButtonGroup(self)
        for key, label in (("massless", "Massless"), ("inert", "Inert"), ("droplet", "Droplet"),
                           ("combusting", "Combusting"), ("multicomponent", "Multicomponent")):
            r = QRadioButton(label)
            r.setEnabled(key == "droplet")
            r.setChecked(key == "droplet")
            if key != "droplet":
                r.setToolTip("The FGM spray solvers inject evaporating droplets only.")
            self.ptype.addButton(r)
            ph.addWidget(r)
        top.addWidget(gpt, 4, 0, 1, 2)

        mat = QGridLayout()
        self.body.addLayout(mat)
        mat.addWidget(QLabel("Material"), 0, 0)
        self.mat = QComboBox()
        self.mat.setEditable(True)
        self.mat.addItems(liquids)
        self.mat.setCurrentText(j.material)
        mat.addWidget(self.mat, 1, 0)
        mat.addWidget(QLabel("Diameter Distribution"), 0, 1)
        self.dist = combo([("uniform", "uniform"), ("rosin-rammler", "rosin-rammler")],
                          j.diameter_dist)
        mat.addWidget(self.dist, 1, 1)
        mat.addWidget(QLabel("Evaporating Species"), 0, 2)
        self.evap_species = QLineEdit()
        self.evap_species.setReadOnly(True)
        self.evap_species.setToolTip("Vapour of the liquid material (must lie on the FGM fuel stream).")
        mat.addWidget(self.evap_species, 1, 2)
        self.mat.currentTextChanged.connect(
            lambda t: self.evap_species.setText(clean_liquid_name(t)))
        self.evap_species.setText(clean_liquid_name(j.material))

        self.tabs = QTabWidget()
        self.body.addWidget(self.tabs)
        pw = QWidget()
        pv = QVBoxLayout(pw)
        pf = QFormLayout()
        pf.setLabelAlignment(Qt.AlignLeft)
        pv.addLayout(pf)
        self.pos = VecEdit(j.position)
        pf.addRow("Position [m]", self.pos)
        self.axis = VecEdit(j.direction)
        pf.addRow("Axis", self.axis)
        self.vel = NumEdit(j.velocity)
        pf.addRow("Velocity Magnitude", with_unit(self.vel, "m/s"))
        self.th_o = NumEdit(j.outer_angle)
        pf.addRow("Cone (Outer) Half Angle", with_unit(self.th_o, "deg"))
        self.th_i = NumEdit(j.inner_angle)
        pf.addRow("Inner Half Angle (hollow cone)", with_unit(self.th_i, "deg"))
        self.temp = NumEdit(j.temperature)
        pf.addRow("Temperature", with_unit(self.temp, "K"))
        self.mdot = NumEdit(j.mass_flow)
        pf.addRow("Total Flow Rate", with_unit(self.mdot, "kg/s"))
        self.t0 = NumEdit(j.start_time)
        pf.addRow("Start Time", with_unit(self.t0, "s"))
        self.t1 = NumEdit(j.start_time + j.duration)
        pf.addRow("Stop Time", with_unit(self.t1, "s"))
        self.d = NumEdit(j.diameter)
        pf.addRow("Diameter", with_unit(self.d, "m"))
        self.dmin = NumEdit(j.d_min)
        pf.addRow("Min. Diameter", with_unit(self.dmin, "m"))
        self.dmax = NumEdit(j.d_max)
        pf.addRow("Max. Diameter", with_unit(self.dmax, "m"))
        self.dmean = NumEdit(j.d_mean)
        pf.addRow("Mean Diameter", with_unit(self.dmean, "m"))
        self.spread = NumEdit(j.spread)
        pf.addRow("Spread Parameter", with_unit(self.spread, ""))
        self.display_button = QPushButton("Update Injection Display")
        self.display_button.setToolTip("Preview the current position, axis and cone half angles without saving.")
        self.display_button.clicked.connect(self._display_injection)
        pv.addWidget(self.display_button, 0, Qt.AlignLeft)
        pv.addStretch(1)
        self.tabs.addTab(pw, "Point Properties")

        mw_ = QWidget()
        mv = QVBoxLayout(mw_)
        if dpm is not None:
            breakup = dpm.breakup if dpm.breakup != "none" else "off"
            txt = (f"Drag Law: {dpm.drag}\nBreakup: {breakup}\nPhase Change: {dpm.evaporation}\n\n"
                   "These apply to all injections (one spray cloud). "
                   "Change them in Discrete Phase Model > Physical Models.")
        else:
            txt = "Drag, breakup and phase change: Discrete Phase Model > Physical Models."
        lab = QLabel(txt)
        lab.setWordWrap(True)
        mv.addWidget(lab)
        mv.addStretch(1)
        self.tabs.addTab(mw_, "Physical Models")
        _disabled_tab(self.tabs, "Turbulent Dispersion")
        cw = QWidget()
        cf = QFormLayout(cw)
        self.np = NumEdit(j.parcels, integer=True)
        cf.addRow("Number of Parcels (per injector)", self.np)
        cf.addRow(QLabel("Parcel basis: mass (constant mass per parcel)."))
        self.tabs.addTab(cw, "Parcel")
        for t in ("Wet Combustion", "Components", "UDF", "Multiple Reactions"):
            _disabled_tab(self.tabs, t)

        self._pf = pf
        self.dist.currentIndexChanged.connect(self._upd)
        self._upd()
        self.resize(720, 640)

    def _display_injection(self):
        parent = self.parent()
        if parent is not None and hasattr(parent, "mw"):
            parent.mw.display_injections([copy.deepcopy(self.result())])

    def _upd(self):
        rr = self.dist.currentData() == "rosin-rammler"
        for w, on in ((self.d, not rr), (self.dmin, rr), (self.dmax, rr), (self.dmean, rr),
                      (self.spread, rr)):
            self._pf.setRowVisible(w.parentWidget(), on)

    def accept(self):
        name = self.name.text().strip()
        if name and name in self.taken:
            QMessageBox.warning(self, "Injection", f"An injection named '{name}' already exists.")
            return
        if self.mdot.value() <= 0 or self.vel.value() < 0 or self.temp.value() <= 0:
            QMessageBox.warning(self, "Injection", "Flow rate and temperature must be positive.")
            return
        if self.t1.value() <= self.t0.value():
            QMessageBox.warning(self, "Injection", "Stop time must be after the start time.")
            return
        if not all(x == x for x in self.axis.value()) or not any(self.axis.value()):
            QMessageBox.warning(self, "Injection", "The injection axis cannot be zero.")
            return
        if self.th_i.value() > self.th_o.value():
            QMessageBox.warning(self, "Injection", "Inner angle must not exceed the outer angle.")
            return
        super().accept()

    def result(self) -> Injection:
        j = self.j
        j.name = self.name.text().strip() or j.name
        j.injection_type = self.typ.currentData()
        j.material = clean_liquid_name(self.mat.currentText()) or j.material
        j.diameter_dist = self.dist.currentData()
        j.position = self.pos.value()
        j.direction = self.axis.value()
        j.velocity = self.vel.value()
        j.outer_angle = self.th_o.value()
        j.inner_angle = self.th_i.value()
        j.temperature = self.temp.value()
        j.mass_flow = self.mdot.value()
        j.start_time = self.t0.value()
        j.duration = self.t1.value() - self.t0.value()
        j.diameter = self.d.value()
        j.d_min = self.dmin.value()
        j.d_max = self.dmax.value()
        j.d_mean = self.dmean.value()
        j.spread = self.spread.value()
        j.parcels = max(1, int(self.np.value()))
        return j


# ====================================================================== #
IGN_HELP = """Spark Ignition (timed FGM ignition, constant/fgmIgnitionProperties)

Solvers: simpleSprayFGMFOAM, rhoSimpleSprayFGMFOAM and, for meshes with fluid + solid
regions, the steady and the transient chtMultiRegion*FGMFoam. In a multi-region case the
kernel acts in the fluid region only (constant/<region>/fgmIgnitionProperties).

During [start, start + duration) the cells of the kernel are held at a table-consistent
burnt state: Zmean is raised to at least the given mixture fraction, Zvar and the
normalized progress variable are imposed, and ha is set to the adiabatic (eta = 0)
state or to the given temperature. It is an imposed ignition kernel, not an
energy-deposition spark model. The steady solvers need transient particle tracking
(the MiHAD CFD writer switches it on) and no residual-based stopping; there the start
time and duration count particle time steps, one per iteration. In the transient solver
they are physical times and the kernel state rises over the rise time."""


class SparkIgnitionDialog(FluentDialog):
    preview = Signal(object)

    def __init__(self, ig: IgnitionModel, parent=None):
        super().__init__("Spark Ignition", parent, help_text=IGN_HELP)
        self.ig = copy.deepcopy(ig)
        ig = self.ig
        self.on = QCheckBox("Spark Ignition On")
        self.on.setChecked(ig.enabled)
        self.body.addWidget(self.on)
        g = group("Spark Parameters")
        f = g.layout()
        self.t0 = NumEdit(ig.start_time)
        f.addRow("Start Time", with_unit(self.t0, "s"))
        self.dt = NumEdit(ig.duration)
        f.addRow("Duration", with_unit(self.dt, "s"))
        self.ramp = NumEdit(ig.ramp_time)
        self.ramp.setToolTip("Transient solvers only: time in which the kernel goes from unburnt to the state\n"
                             "below, so that the heated gas can expand. 0 = half of the duration.")
        f.addRow("Rise Time (transient, 0 = auto)", with_unit(self.ramp, "s"))
        self.shape = combo([("sphere", "Sphere"), ("box", "Box"), ("cylinder", "Cylinder")],
                           ig.shape)
        f.addRow("Shape", self.shape)
        self.c = VecEdit(ig.centre)
        f.addRow("Center [m]", self.c)
        self.r = NumEdit(ig.radius)
        f.addRow("Radius", with_unit(self.r, "m"))
        self.bmin = VecEdit(ig.box_min)
        f.addRow("Box Min [m]", self.bmin)
        self.bmax = VecEdit(ig.box_max)
        f.addRow("Box Max [m]", self.bmax)
        self.p1 = VecEdit(ig.point1)
        f.addRow("Axis Point 1 [m]", self.p1)
        self.p2 = VecEdit(ig.point2)
        f.addRow("Axis Point 2 [m]", self.p2)
        self.body.addWidget(g)
        display = QPushButton("Display Ignition Region")
        display.setToolTip("Preview the current region without applying changes.")
        display.clicked.connect(self._preview)
        self.body.addWidget(display)
        self._f = f
        g2 = group("Kernel State")
        f2 = g2.layout()
        self.z = NumEdit(ig.mixture_fraction)
        f2.addRow("Minimum Mean Mixture Fraction", self.z)
        self.v = NumEdit(ig.variance)
        f2.addRow("Mixture Fraction Variance", self.v)
        self.c_n = NumEdit(ig.progress)
        f2.addRow("Progress Variable", self.c_n)
        self.emode = combo([("adiabatic", "Adiabatic (table eta = 0)"),
                            ("temperature", "Temperature")], ig.energy_mode)
        f2.addRow("Energy", self.emode)
        self.T = NumEdit(ig.temperature)
        f2.addRow("Temperature", with_unit(self.T, "K"))
        self.body.addWidget(g2)
        self.shape.currentIndexChanged.connect(self._upd)
        self.emode.currentIndexChanged.connect(self._upd)
        self._upd()

    def _preview(self):
        from ..ignition_display import ignition_surface
        ig = copy.deepcopy(self.result())
        try:
            ignition_surface(ig)
        except ValueError as exc:
            QMessageBox.warning(self, "Ignition Region", str(exc))
            return
        self.preview.emit(ig)

    def _upd(self):
        s = self.shape.currentData()
        rows = ((self.c, s == "sphere"), (self.r, s in ("sphere", "cylinder")),
                (self.bmin, s == "box"), (self.bmax, s == "box"),
                (self.p1, s == "cylinder"), (self.p2, s == "cylinder"))
        for w, on in rows:
            fw = w.parentWidget() if isinstance(w, NumEdit) else w
            self._f.setRowVisible(fw, on)
        self.T.setEnabled(self.emode.currentData() == "temperature")

    def accept(self):
        z, v = self.z.value(), self.v.value()
        if self.on.isChecked():
            if not 0 <= self.ramp.value() <= max(self.dt.value(), 0):
                QMessageBox.warning(self, "Spark Ignition",
                                    "The rise time must be between 0 and the duration.")
                return
            if self.dt.value() <= 0 or not 0 <= z <= 1 or v < 0 or v > z * (1 - z) or \
                    not 0 <= self.c_n.value() <= 1:
                QMessageBox.warning(self, "Spark Ignition",
                                    "Duration > 0, 0 <= Z <= 1, 0 <= variance <= Z(1-Z) and "
                                    "0 <= progress <= 1 are required.")
                return
        super().accept()

    def result(self) -> IgnitionModel:
        ig = self.ig
        ig.enabled = self.on.isChecked()
        ig.start_time = self.t0.value()
        ig.duration = self.dt.value()
        ig.ramp_time = self.ramp.value()
        ig.shape = self.shape.currentData()
        ig.centre = self.c.value()
        ig.radius = self.r.value()
        ig.box_min = self.bmin.value()
        ig.box_max = self.bmax.value()
        ig.point1 = self.p1.value()
        ig.point2 = self.p2.value()
        ig.mixture_fraction = self.z.value()
        ig.variance = self.v.value()
        ig.progress = self.c_n.value()
        ig.energy_mode = self.emode.currentData()
        ig.temperature = self.T.value()
        return ig


# ====================================================================== #
class TableViewer(QWidget):
    """Display FGM manifold (manifold.npz) or PDF table (table.npz) as XY curves."""

    def __init__(self, path: Path, parent=None):
        super().__init__(parent)
        import pyqtgraph as pg
        self.path = Path(path)
        with np.load(self.path, allow_pickle=False) as a:
            if "Zmean" in a.files:
                self.kind = "pdf"
                self.axes = {"Mean Mixture Fraction": a["Zmean"], "Normalized Variance": a["Zseg"],
                             "Progress Variable": a["c"], "Heat Loss/Gain (eta)": a["eta"]}
            else:
                self.kind = "fgm"
                self.axes = {"Mixture Fraction": a["Z"], "Progress Variable": a["c"],
                             "Heat Loss/Gain (eta)": a["eta"]}
            self.values = np.asarray(a["values"], dtype=float)
            self.names = [str(x) for x in a["columns"]]
        v = QVBoxLayout(self)
        g = QGridLayout()
        v.addLayout(g)
        g.addWidget(QLabel("Plot of"), 0, 0)
        self.var = QComboBox()
        pretty = {"T_K": "Temperature [K]", "rho_kg_m3": "Density [kg/m3]",
                  "cp_J_kg_K": "Specific Heat [J/kg-K]", "mu_Pa_s": "Viscosity [kg/m-s]",
                  "lambda_W_m_K": "Thermal Conductivity [W/m-K]",
                  "omega_c_kg_m3_s": "Normalized Progress Source [kg/m3-s]",
                  "omega_C_kg_m3_s": "Progress Source omega_C [kg/m3-s]",
                  "h_J_kg": "Enthalpy [J/kg]", "C": "Unnormalized Progress Variable C"}
        for n in self.names:
            self.var.addItem(pretty.get(n, n.replace("Y_", "Mass fraction of ")), n)
        g.addWidget(self.var, 0, 1, 1, 3)
        names = list(self.axes)
        g.addWidget(QLabel("X axis"), 1, 0)
        self.xax = QComboBox()
        self.xax.addItems(names)
        g.addWidget(self.xax, 1, 1)
        g.addWidget(QLabel("Curves of"), 1, 2)
        self.cax = QComboBox()
        self.cax.addItems(names)
        self.cax.setCurrentIndex(1 if self.kind == "fgm" else 2)
        g.addWidget(self.cax, 1, 3)
        self.sliders: dict[str, QSlider] = {}
        self.slabels: dict[str, QLabel] = {}
        r = 2
        for n, ax in self.axes.items():
            g.addWidget(QLabel(n), r, 0)
            s = QSlider(Qt.Horizontal)
            s.setRange(0, len(ax) - 1)
            if "eta" in n:
                s.setValue(int(np.argmin(abs(ax))))
            elif "Variance" in n:
                s.setValue(0)
            else:
                s.setValue(len(ax) // 2)
            s.valueChanged.connect(self.draw)
            g.addWidget(s, r, 1, 1, 2)
            lab = QLabel()
            g.addWidget(lab, r, 3)
            self.sliders[n] = s
            self.slabels[n] = lab
            r += 1
        self.plot = pg.PlotWidget(background="w")
        self.plot.showGrid(x=True, y=True, alpha=0.3)
        self.plot.addLegend(offset=(10, 10))
        v.addWidget(self.plot, 1)
        for w in (self.var, self.xax, self.cax):
            w.currentIndexChanged.connect(self.draw)
        if "T_K" in self.names:
            self.var.setCurrentIndex(self.names.index("T_K"))
        self.draw()

    def draw(self):
        import pyqtgraph as pg
        names = list(self.axes)
        xi = self.xax.currentIndex()
        ci = self.cax.currentIndex()
        if ci == xi:
            ci = (xi + 1) % len(names)
        col = self.names.index(self.var.currentData())
        for n, s in self.sliders.items():
            self.slabels[n].setText(f"{self.axes[n][s.value()]:.4g}")
            k = names.index(n)
            s.setEnabled(k not in (xi, ci))
        self.plot.clear()
        self.plot.setLabel("bottom", names[xi])
        self.plot.setLabel("left", self.var.currentText())
        xc = self.axes[names[xi]]
        cvals = self.axes[names[ci]]
        idx = np.linspace(0, len(cvals) - 1, min(len(cvals), 7)).round().astype(int)
        idx = sorted(set(idx.tolist()))
        for j, k in enumerate(idx):
            sl = []
            for d, n in enumerate(names):
                if d == xi:
                    sl.append(slice(None))
                elif d == ci:
                    sl.append(k)
                else:
                    sl.append(self.sliders[n].value())
            y = self.values[tuple(sl) + (col,)]
            pen = pg.mkPen(pg.intColor(j, hues=max(len(idx), 2)), width=2)
            self.plot.plot(xc, y, pen=pen, name=f"{names[ci]} = {cvals[k]:.3g}")


class TableViewerDialog(QDialog):
    def __init__(self, path: Path, title: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        v = QVBoxLayout(self)
        v.addWidget(QLabel(str(path)))
        v.addWidget(TableViewer(path, self), 1)
        b = QPushButton("Close")
        b.clicked.connect(self.close)
        v.addWidget(b, 0, Qt.AlignRight)
        self.resize(900, 640)
