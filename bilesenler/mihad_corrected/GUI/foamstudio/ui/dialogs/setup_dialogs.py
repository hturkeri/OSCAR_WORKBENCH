"""Setup dialogs: Viscous model, Materials, Cell zone, Boundary conditions, ..."""
from __future__ import annotations

import copy

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QVBoxLayout, QHBoxLayout, QGridLayout, QFormLayout, QRadioButton,
                               QButtonGroup, QCheckBox, QLabel, QLineEdit, QComboBox, QTabWidget,
                               QWidget, QListWidget, QPushButton, QMessageBox, QGroupBox,
                               QStackedWidget, QSpinBox, QTableWidget, QTableWidgetItem)

from ...core import solidprops
from ...core.materials import FLUIDS, SOLIDS
from ...core.model import Material, BoundaryCondition, CellZone, Viscous
from ..widgets import FluentDialog, NumEdit, VecEdit, combo, set_combo, with_unit, group

# ====================================================================== #
# Viscous model
# ====================================================================== #
VISC_HELP = """MSH viscous model -> MiHAD CFD turbulence model (constant/turbulenceProperties)

  Laminar                    simulationType laminar
  Spalart-Allmaras           RAS SpalartAllmaras
  k-epsilon Standard/RNG/Realizable   kEpsilon / RNGkEpsilon / realizableKE
  k-omega Standard / SST     kOmega / kOmegaSST
  LES Smagorinsky/WALE/k-eq  LES Smagorinsky / WALE / kEqn (delta cubeRootVol)

Near-wall treatment -> wall functions written to 0/nut, k, epsilon, omega:
  Standard Wall Functions    nutkWallFunction (y+ 30..300)
  Spalding (all y+)          nutUSpaldingWallFunction
  Low-Re / resolved          nutLowReWallFunction (y+ ~ 1)
  Enhanced Wall Treatment    EWT two-layer model (k-epsilon standard / realizable,
                             with or without FGM): fgmEWTKEpsilon / fgmEWTRealizableKEpsilon,
                             nut fgmEWTNutWallFunction, alphat fgmEWTAlphatWallFunction"""


class ViscousDialog(FluentDialog):
    def __init__(self, visc: Viscous, energy: bool, parent=None, fgm: bool = False):
        super().__init__("Viscous Model", parent, help_text=VISC_HELP)
        self.v = copy.deepcopy(visc)
        self.fgm = fgm
        top = QHBoxLayout()
        self.body.addLayout(top)
        left = QVBoxLayout()
        top.addLayout(left)
        gm = QGroupBox("Model")
        gl = QVBoxLayout(gm)
        self.model_group = QButtonGroup(self)
        self.radios = {}
        for key, label, enabled in (("inviscid", "Inviscid", False),
                                    ("laminar", "Laminar", True),
                                    ("spalart-allmaras", "Spalart-Allmaras (1 eqn)", True),
                                    ("k-epsilon", "k-epsilon (2 eqn)", True),
                                    ("k-omega", "k-omega (2 eqn)", True),
                                    ("transition", "Transition SST (4 eqn)", False),
                                    ("rsm", "Reynolds Stress (7 eqn)", False),
                                    ("sas", "Scale-Adaptive Simulation (SAS)", False),
                                    ("des", "Detached Eddy Simulation (DES)", False),
                                    ("les", "Large Eddy Simulation (LES)", True)):
            r = QRadioButton(label)
            r.setEnabled(enabled)
            if not enabled:
                r.setToolTip("Not available in this version of MiHAD CFD")
            self.model_group.addButton(r)
            self.radios[key] = r
            gl.addWidget(r)
        left.addWidget(gm)
        left.addStretch(1)

        right = QVBoxLayout()
        top.addLayout(right)
        self.ke_box = QGroupBox("k-epsilon Model")
        kl = QVBoxLayout(self.ke_box)
        self.ke = {}
        for key, label in (("standard", "Standard"), ("rng", "RNG"), ("realizable", "Realizable")):
            self.ke[key] = QRadioButton(label)
            kl.addWidget(self.ke[key])
        right.addWidget(self.ke_box)
        self.kw_box = QGroupBox("k-omega Model")
        wl = QVBoxLayout(self.kw_box)
        self.kw = {}
        for key, label in (("standard", "Standard"), ("sst", "SST")):
            self.kw[key] = QRadioButton(label)
            wl.addWidget(self.kw[key])
        right.addWidget(self.kw_box)
        self.les_box = QGroupBox("Subgrid-Scale Model")
        ll = QVBoxLayout(self.les_box)
        self.les = {}
        for key, label in (("smagorinsky", "Smagorinsky-Lilly"), ("wale", "WALE"),
                           ("k-equation", "Kinetic-Energy Transport")):
            self.les[key] = QRadioButton(label)
            ll.addWidget(self.les[key])
        right.addWidget(self.les_box)
        self.nw_box = QGroupBox("Near-Wall Treatment")
        nl = QVBoxLayout(self.nw_box)
        self.nw = {}
        for key, label in (("standard", "Standard Wall Functions (nutkWallFunction)"),
                           ("spalding", "Spalding / All y+ Wall Function"),
                           ("low-re", "Low-Re / Resolved Boundary Layer (y+ ~ 1)"),
                           ("enhanced", "Enhanced Wall Treatment (two-layer)")):
            self.nw[key] = QRadioButton(label)
            nl.addWidget(self.nw[key])
        self.nw["enhanced"].setToolTip("Two-layer near-wall model for standard / realizable k-epsilon. "
                                       "Available with and without FGM, including incompressible flow.")
        right.addWidget(self.nw_box)
        self.pr_box = group("Prandtl Numbers")
        self.prt = NumEdit(self.v.prt)
        self.pr_box.layout().addRow("Energy Prandtl Number (Prt)", self.prt)
        self.pr_box.setVisible(energy)
        right.addWidget(self.pr_box)
        right.addStretch(1)

        self.radios.get(self.v.model, self.radios["laminar"]).setChecked(True)
        self.ke[self.v.ke_variant].setChecked(True)
        self.kw[self.v.kw_variant].setChecked(True)
        self.les[self.v.les_model].setChecked(True)
        self.nw[self.v.near_wall].setChecked(True)
        self.model_group.buttonToggled.connect(lambda *_: self._update())
        for r in self.ke.values():
            r.toggled.connect(lambda *_: self._update())
        self._update()

    def _model(self) -> str:
        for k, r in self.radios.items():
            if r.isChecked():
                return k
        return "laminar"

    def _update(self):
        m = self._model()
        self.ke_box.setVisible(m == "k-epsilon")
        self.kw_box.setVisible(m == "k-omega")
        self.les_box.setVisible(m == "les")
        self.nw_box.setVisible(m in ("k-epsilon", "k-omega", "spalart-allmaras"))
        ewt_ok = m == "k-epsilon" and not self.ke["rng"].isChecked()
        self.nw["enhanced"].setEnabled(ewt_ok)
        if not ewt_ok and self.nw["enhanced"].isChecked():
            self.nw["standard"].setChecked(True)
        self.pr_box.setEnabled(m != "laminar")
        self.adjustSize()

    def result(self) -> Viscous:
        v = self.v
        v.model = self._model()
        v.ke_variant = next(k for k, r in self.ke.items() if r.isChecked())
        v.kw_variant = next(k for k, r in self.kw.items() if r.isChecked())
        v.les_model = next(k for k, r in self.les.items() if r.isChecked())
        v.near_wall = next(k for k, r in self.nw.items() if r.isChecked())
        v.prt = self.prt.value()
        return v


# ====================================================================== #
# Materials
# ====================================================================== #
class PropertyDialog(FluentDialog):
    """Temperature profile of a solid property: piecewise-linear points or polynomial coefficients."""

    ROWS = 12

    def __init__(self, title: str, unit: str, method: str, values: list, parent=None):
        table = method == "piecewise-linear"
        super().__init__(f"{'Piecewise-Linear' if table else 'Polynomial'} Profile", parent,
                         buttons=("OK", "Cancel"))
        self.table = table
        text = (f"{title} [{unit}] at temperatures in K. The solver has no tables for solids: the "
                "points are written as a polynomial of degree 3 or less."
                if table else f"{title} [{unit}] = A1 + A2 T + A3 T^2 + ...  (T in K)")
        note = QLabel(text)
        note.setWordWrap(True)
        self.body.addWidget(note)
        rows = max(self.ROWS, len(values) + 4) if table else solidprops.N_COEFFS
        self.grid = QTableWidget(rows, 2 if table else 1)
        self.grid.setHorizontalHeaderLabels(["Temperature [K]", f"Value [{unit}]"] if table
                                            else ["Coefficient"])
        if not table:
            self.grid.setVerticalHeaderLabels([f"A{i + 1}" for i in range(rows)])
        for i, row in enumerate(values):
            for j, x in enumerate(row if table else [row]):
                self.grid.setItem(i, j, QTableWidgetItem(f"{x:.10g}"))
        self.grid.horizontalHeader().setStretchLastSection(True)
        self.body.addWidget(self.grid)
        self.btns["OK"].clicked.connect(self._accept)

    def _cell(self, i: int, j: int) -> float | None:
        it = self.grid.item(i, j)
        text = it.text().strip().replace(",", ".") if it else ""
        return float(text) if text else None

    def values(self) -> list:
        """[[T, value], ...] or [A1, A2, ...]; ValueError when a cell is not usable."""
        if self.table:
            rows = [[self._cell(i, 0), self._cell(i, 1)] for i in range(self.grid.rowCount())]
            rows = [x for x in rows if x != [None, None]]
            if any(None in x for x in rows):
                raise ValueError("Every point needs a temperature and a value.")
            return sorted(rows)
        coeffs = [self._cell(i, 0) or 0.0 for i in range(self.grid.rowCount())]
        while coeffs and coeffs[-1] == 0:
            coeffs.pop()
        return coeffs

    def _accept(self):
        try:
            self.values()
        except ValueError as exc:
            QMessageBox.warning(self, "Profile", str(exc))
            return
        self.accept()


class MaterialDialog(FluentDialog):
    def __init__(self, mat: Material, energy: bool, existing: list[str], parent=None):
        super().__init__("Create/Edit Materials", parent, buttons=("Change/Create", "Close"),
                         help_text="Material properties are written to constant/transportProperties "
                                   "(incompressible, nu = mu/rho) or constant/thermophysicalProperties "
                                   "(energy on: heRhoThermo, hConst, const/sutherland transport). "
                                   "Solid materials (heSolidThermo; Cp and conductivity constant or "
                                   "a polynomial of T) go to constant/<region>/thermophysicalProperties.")
        self.mat = copy.deepcopy(mat)
        self.energy = energy
        self.existing = existing
        top = QGridLayout()
        self.body.addLayout(top)
        self.name = QLineEdit(self.mat.name)
        top.addWidget(QLabel("Name"), 0, 0)
        top.addWidget(self.name, 1, 0)
        top.addWidget(QLabel("Material Type"), 0, 1)
        self.kind = combo([("fluid", "fluid"), ("solid", "solid")], self.mat.kind)
        # A zone keeps its material: an existing material does not change between fluid and solid.
        self.kind.setEnabled(self.mat.name not in existing)
        top.addWidget(self.kind, 1, 1)
        db = QPushButton("MiHAD CFD Database...")
        db.clicked.connect(self._database)
        top.addWidget(db, 1, 2)
        props = group("Properties", QGridLayout())
        g: QGridLayout = props.layout()
        self.body.addWidget(props)
        r = 0

        self._fluid_only = []

        def row(label, method_items, method, value, unit, solid=False):
            nonlocal r
            lb = QLabel(label)
            g.addWidget(lb, r, 0)
            cb = combo(method_items, method) if method_items else None
            if cb:
                g.addWidget(cb, r, 1)
            e = NumEdit(value)
            eu = with_unit(e, unit)
            g.addWidget(eu, r, 2)
            if not solid:
                self._fluid_only += [x for x in (lb, cb, eu) if x is not None]
            r += 1
            return cb, e

        self.dens_method, self.dens = row(
            "Density", [("constant", "constant"), ("ideal-gas", "ideal-gas"),
                        ("incompressible-ideal-gas", "incompressible-ideal-gas"),
                        ("boussinesq", "boussinesq")], self.mat.density_method,
            self.mat.density, "kg/m3", solid=True)
        self.cp_m, self.cp = row("Cp (Specific Heat)", solidprops.METHODS, self.mat.cp_method,
                                 self.mat.cp, "J/kg-K", solid=True)
        self.k_m, self.k = row("Thermal Conductivity", solidprops.METHODS, self.mat.k_method,
                               self.mat.k, "W/m-K", solid=True)
        self._profile_btns = {}
        for prop, title, unit, line in (("cp", "Cp", "J/kg-K", r - 2),
                                        ("k", "Thermal conductivity", "W/m-K", r - 1)):
            b = QPushButton("Edit...")
            b.clicked.connect(lambda *_, a=(prop, title, unit): self._edit_profile(*a))
            g.addWidget(b, line, 3)
            self._profile_btns[prop] = b
        self.mu_method, self.mu = row("Viscosity", [("constant", "constant"),
                                                    ("sutherland", "sutherland")],
                                      self.mat.viscosity_method, self.mat.mu, "kg/m-s")
        self.mw_m, self.mw = row("Molecular Weight", [("constant", "constant")], "constant",
                                 self.mat.molweight, "kg/kmol")
        self.beta_m, self.beta = row("Thermal Expansion Coefficient", None, None,
                                     self.mat.beta, "1/K")
        sl = QLabel("Sutherland  As / Ts")
        g.addWidget(sl, r, 0)
        sh = QHBoxLayout()
        self.s_as = NumEdit(self.mat.sutherland_as, width=90)
        self.s_ts = NumEdit(self.mat.sutherland_ts, width=70)
        sh.addWidget(self.s_as)
        sh.addWidget(self.s_ts)
        sh.addWidget(QLabel("kg/m-s-K^0.5 / K"))
        w = QWidget()
        w.setLayout(sh)
        g.addWidget(w, r, 1, 1, 2)
        self._fluid_only += [sl, w]
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setStyleSheet("color:#555;")
        self.body.addWidget(self.note)
        for cb in (self.dens_method, self.mu_method, self.kind, self.cp_m, self.k_m):
            cb.currentIndexChanged.connect(self._update)
        self.btns["Change/Create"].clicked.connect(self._accept)
        self._update()

    @property
    def _solid(self) -> bool:
        return self.kind.currentData() == "solid"

    def _edit_profile(self, prop: str, title: str, unit: str):
        method = self._method(prop)
        key = f"{prop}_{'points' if method == 'piecewise-linear' else 'coeffs'}"
        dlg = PropertyDialog(title, unit, method, getattr(self.mat, key), self)
        if dlg.exec():
            setattr(self.mat, key, dlg.values())
            self._update()

    def _method(self, prop: str) -> str:
        return {"cp": self.cp_m, "k": self.k_m}[prop].currentData() if self._solid else "constant"

    def _update(self):
        for prop, cb, value in (("cp", self.cp_m, self.cp), ("k", self.k_m, self.k)):
            for i in range(1, cb.count()):          # fluids: constant only
                cb.model().item(i).setEnabled(self._solid)
            if not self._solid and cb.currentIndex() != 0:
                cb.setCurrentIndex(0)
            constant = self._method(prop) == "constant"
            value.setEnabled(constant)
            self._profile_btns[prop].setVisible(self._solid)
            self._profile_btns[prop].setEnabled(not constant)
        for widget in self._fluid_only:
            widget.setVisible(not self._solid)
        self.dens_method.setEnabled(not self._solid)
        if self._solid:
            self.dens_method.setCurrentIndex(self.dens_method.findData("constant"))
            self.dens.setEnabled(True)
            self.note.setText(self._solid_note())
            return
        dm = self.dens_method.currentData()
        self.dens.setEnabled(dm in ("constant", "boussinesq"))
        self.beta.setEnabled(dm == "boussinesq")
        suth = self.mu_method.currentData() == "sutherland"
        self.mu.setEnabled(not suth)
        self.s_as.setEnabled(suth)
        self.s_ts.setEnabled(suth)
        self.mw.setEnabled(True)
        txt = []
        if dm != "constant" and not self.energy:
            txt.append("Note: this density method requires the Energy equation (Models > Energy).")
        if not self.energy:
            txt.append("Energy is off: only density and viscosity are used (nu = mu / rho).")
        self.note.setText("\n".join(txt))

    def _solid_note(self) -> str:
        trial = copy.deepcopy(self.mat)
        trial.cp_method, trial.k_method = self._method("cp"), self._method("k")
        if not solidprops.varies(trial):
            return "Constant values: enter them at the expected metal temperature."
        txt = []
        for prop, label in solidprops.LABELS.items():
            try:
                solidprops.coefficients(trial, prop)
                deviation = solidprops.fit_deviation(trial, prop)
            except ValueError as exc:
                txt.append(str(exc))
                continue
            if getattr(trial, f"{prop}_method") == "piecewise-linear":
                txt.append(f"{label}: the written polynomial differs from the points by at most "
                           f"{deviation:.2%}.")
        if trial.cp_method != "constant":
            txt.append("Steady cases use Cp at the initial temperature: their solution does not "
                       "depend on Cp.")
        return "\n".join(txt)

    def _database(self):
        dlg = FluentDialog("MSH Database Materials", self, buttons=("Copy", "Close"))
        lst = QListWidget()
        for n in SOLIDS if self._solid else FLUIDS:
            lst.addItem(n)
        dlg.body.addWidget(QLabel("Solid Materials" if self._solid else "Fluid Materials"))
        dlg.body.addWidget(lst)
        lst.setCurrentRow(0)
        dlg.btns["Copy"].clicked.connect(dlg.accept)
        if dlg.exec() and lst.currentItem():
            m = Material.from_db(lst.currentItem().text())
            m.density_method = self.dens_method.currentData()
            self.mat = m
            set_combo(self.cp_m, m.cp_method)
            set_combo(self.k_m, m.k_method)
            self.name.setText(m.name)
            self.dens.setValue(m.density)
            self.cp.setValue(m.cp)
            self.k.setValue(m.k)
            self.mu.setValue(m.mu)
            self.mw.setValue(m.molweight)
            self.beta.setValue(m.beta)
            self.s_as.setValue(m.sutherland_as)
            self.s_ts.setValue(m.sutherland_ts)

    def _accept(self):
        self.accept()

    def result(self) -> Material:
        m = self.mat
        m.kind = self.kind.currentData()
        m.name = self.name.text().strip() or f"{m.kind}-material"
        m.density_method = self.dens_method.currentData()
        m.density = self.dens.value()
        m.cp = self.cp.value()
        m.k = self.k.value()
        m.cp_method, m.k_method = self._method("cp"), self._method("k")
        m.viscosity_method = self.mu_method.currentData()
        m.mu = self.mu.value()
        m.molweight = self.mw.value()
        m.beta = self.beta.value()
        m.sutherland_as = self.s_as.value()
        m.sutherland_ts = self.s_ts.value()
        return m


# ====================================================================== #
# Cell zone
# ====================================================================== #
def _material_row(names: QComboBox, edit) -> QWidget:
    """Material drop-down with Fluent's 'Edit...' button. edit(name) returns the new name."""
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.addWidget(names, 1)
    if edit is None:
        return w
    b = QPushButton("Edit...")

    def run():
        name = names.currentData()
        new = edit(name) if name else None
        if new and new != name:
            if names.findData(new) < 0:
                names.addItem(new, new)
            names.removeItem(names.findData(name))
            set_combo(names, new)
        names.currentIndexChanged.emit(names.currentIndex())
    b.clicked.connect(run)
    names.currentIndexChanged.connect(lambda *_: b.setEnabled(bool(names.currentData())))
    b.setEnabled(bool(names.currentData()))
    h.addWidget(b)
    return w


class CellZoneDialog(FluentDialog):
    def __init__(self, zone: CellZone, materials: list[str], energy: bool, parent=None,
                 edit_solid=None):
        super().__init__("Solid" if zone.is_solid else "Fluid", parent, buttons=("Apply", "Close"),
                         help_text="Energy source terms are written as a scalarSemiImplicitSource "
                                   "fvOption (volumeMode specific, W/m3) on the cell zone "
                                   "(or all cells when the mesh has no cell zones).")
        self.z = copy.deepcopy(zone)
        f = QFormLayout()
        self.body.addLayout(f)
        self.name = QLineEdit(self.z.name)
        self.name.setReadOnly(True)
        f.addRow("Zone Name", self.name)
        self.mat = combo([(m, m) for m in materials], self.z.material)
        f.addRow("Material Name", _material_row(self.mat, edit_solid if self.z.is_solid else None))
        self.t0 = None
        if self.z.is_solid:
            if self.z.material_assumed:
                note = QLabel(f"'{self.z.material}' was assigned as an assumption. Apply confirms "
                              "the selected material.")
                note.setWordWrap(True)
                note.setStyleSheet("color:#9c5700;")
                f.addRow("", note)
            self.t0 = NumEdit(self.z.initial_temperature, minimum=0)
            f.addRow("Initial Temperature (0 = Initialization)", with_unit(self.t0, "K"))
        self.src = QCheckBox("Source Terms")
        self.src.setChecked(self.z.source_enabled)
        self.src.setEnabled(energy)
        f.addRow("", self.src)
        self.fixed = None
        if self.z.is_solid:
            self.fixed = QCheckBox("Fixed Values")
            self.fixed.setChecked(self.z.fixed_values)
            f.addRow("", self.fixed)
        tabs = QTabWidget()
        self.body.addWidget(tabs)
        st = QWidget()
        sl = QFormLayout(st)
        self.q = NumEdit(self.z.energy_source)
        sl.addRow("Energy source", with_unit(self.q, "W/m3"))
        tabs.addTab(st, "Source Terms")
        if self.z.is_solid:
            fixed = QWidget()
            fl = QFormLayout(fixed)
            self.fixed_t = NumEdit(self.z.fixed_temperature, minimum=0)
            fl.addRow("Temperature", with_unit(self.fixed_t, "K"))
            note = QLabel("Holds the whole zone at this temperature (fixedTemperatureConstraint).")
            note.setWordWrap(True)
            fl.addRow(note)
            tabs.addTab(fixed, "Fixed Values")
            fixed.setEnabled(self.z.fixed_values)
            self.fixed.toggled.connect(fixed.setEnabled)
        for t in ("Reference Frame", "Mesh Motion") if self.z.is_solid else \
                ("Porous Zone", "Reaction", "Fixed Values", "Multiphase"):
            w = QLabel("Not available in this version.")
            w.setAlignment(Qt.AlignCenter)
            tabs.addTab(w, t)
        st.setEnabled(energy)
        self.btns["Apply"].clicked.connect(self.accept)

    def result(self) -> CellZone:
        self.z.material = self.mat.currentData()
        self.z.source_enabled = self.src.isChecked()
        self.z.energy_source = self.q.value()
        if self.t0 is not None:
            self.z.initial_temperature = self.t0.value()
            self.z.fixed_values = self.fixed.isChecked()
            self.z.fixed_temperature = self.fixed_t.value()
        return self.z


# ====================================================================== #
# Boundary conditions
# ====================================================================== #
ZONE_TYPES = [("velocity-inlet", "velocity-inlet"), ("mass-flow-inlet", "mass-flow-inlet"),
              ("pressure-inlet", "pressure-inlet"), ("pressure-outlet", "pressure-outlet"),
              ("wall", "wall"), ("symmetry", "symmetry")]
CONSTRAINT_TYPES = [("empty", "empty (2D)"), ("cyclic", "periodic / cyclic"),
                    ("wedge", "wedge (axisymmetric)"), ("constraint", "constraint")]

BC_HELP = """velocity-inlet   U: surfaceNormalFixedValue (magnitude, normal) or fixedValue (components)
mass-flow-inlet  U: flowRateInletVelocity (massFlowRate)
pressure-inlet   p: totalPressure (gauge total pressure), U: pressureInletOutletVelocity
pressure-outlet  p: fixedValue (gauge), U/T/k/eps/omega: inletOutlet (backflow values)
wall             U: noSlip / fixedValue (moving) / slip (zero shear)
                 T: zeroGradient (q=0), externalWallHeatFluxTemperature (flux or
                    convection h, T_inf, external radiation), fixedValue (temperature)
                 Wall thickness, material and heat generation are reduced to an
                    equivalent coefficient and temperature
coupled wall     T: turbulentTemperatureCoupledBaffleMixed, or fgmCoupledTemperature and
                    fgmCoupledEnthalpy (ha) with the FGM solvers
Turbulence       Intensity + Length Scale / Hydraulic Diameter ->
                   turbulentIntensityKineticEnergyInlet + turbulentMixingLength...Inlet
                 Intensity + Viscosity Ratio -> fixedValue k, epsilon / omega computed
                   from the reference velocity (k = 1.5 (U I)^2, eps = Cmu k^2/(nu*ratio))
Pressures are gauge values relative to the operating pressure (as in MSH)."""


class BoundaryDialog(FluentDialog):
    def __init__(self, bc: BoundaryCondition, energy: bool, viscous: Viscous, parent=None,
                 fgm: bool = False, table=None, dpm=None, solid: bool = False,
                 adjacent: str = "", shadow: str = "", solids=None, edit_solid=None,
                 vof=None, radiation: bool = False):
        """`adjacent`: cell zone of the boundary; `shadow`: other side of a two-sided wall;
        `solids()`: {name: Material} for the wall material; `edit_solid(name)` edits one;
        `vof`: VOFModel when the multiphase model is on; `radiation`: the gas radiates."""
        super().__init__(_title(bc.zone_type), parent, buttons=("Apply", "Close"),
                         help_text=BC_HELP)
        self.bc = copy.deepcopy(bc)
        self.energy = energy
        self.visc = viscous
        self.fgm = fgm
        self.table = table
        self.dpm = dpm
        self.solid = solid
        self.vof = None if solid else vof
        self.radiation = radiation
        self.solids = solids or (lambda: {})
        self.edit_solid = edit_solid
        f = QFormLayout()
        self.body.addLayout(f)
        for label, text in (("Zone Name", bc.name), ("Adjacent Cell Zone", adjacent),
                            ("Shadow Face Zone", shadow)):
            if text:
                line = QLineEdit(text)
                line.setReadOnly(True)
                f.addRow(label, line)
        self.tabs = QTabWidget()
        self.body.addWidget(self.tabs)
        self._build_momentum()
        self.tabs.setTabEnabled(0, not solid)
        self._build_thermal()
        if solid:
            self.tabs.setCurrentIndex(1)
        tabs = ("Radiation", "Species", "DPM", "Multiphase", "UDS")
        for t in tabs:
            if t == "Radiation" and self.radiation:
                self._build_radiation()
                continue
            if t == "Species" and self.fgm:
                self._build_species()
                continue
            if t == "DPM" and not self.solid:
                self._build_dpm()
                continue
            if t == "Multiphase" and self.vof is not None:
                self._build_multiphase()
                continue
            w = QLabel("Not available in this version.")
            w.setAlignment(Qt.AlignCenter)
            idx = self.tabs.addTab(w, t)
            self.tabs.setTabEnabled(idx, False)
        self.btns["Apply"].clicked.connect(self.accept)
        self.setMinimumWidth(560)

    # ---------------------------------------------------------------- #
    def _build_momentum(self):
        b = self.bc
        w = QWidget()
        v = QVBoxLayout(w)
        z = b.zone_type
        f = QFormLayout()
        f.setLabelAlignment(Qt.AlignLeft)
        v.addLayout(f)
        if z == "velocity-inlet":
            self.vspec = combo([("magnitude-normal", "Magnitude, Normal to Boundary"),
                                ("components", "Components")], b.vel_spec)
            f.addRow("Velocity Specification Method", self.vspec)
            self.vmag = NumEdit(b.vel_mag)
            f.addRow("Velocity Magnitude", with_unit(self.vmag, "m/s"))
            self.vvec = VecEdit(b.vel_vec)
            f.addRow("Velocity Components", self.vvec)
            self.vramp = NumEdit(b.velocity_ramp_time, minimum=0)
            self.vstart = VecEdit(b.velocity_ramp_start)
            f.addRow("Startup Ramp Duration (components, 0 = off)", with_unit(self.vramp, "s"))
            f.addRow("Startup Velocity Components", self.vstart)
            self.vspec.currentIndexChanged.connect(self._vupdate)
            self._vupdate()
        elif z == "mass-flow-inlet":
            self.mdot = NumEdit(b.mass_flow)
            f.addRow("Mass Flow Rate", with_unit(self.mdot, "kg/s"))
            f.addRow("Direction Specification Method", QLabel("Normal to Boundary"))
        elif z == "pressure-inlet":
            self.p0 = NumEdit(b.gauge_pressure)
            f.addRow("Gauge Total Pressure", with_unit(self.p0, "Pa"))
        elif z == "pressure-outlet":
            self.ps = NumEdit(b.gauge_pressure)
            f.addRow("Gauge Pressure", with_unit(self.ps, "Pa"))
            f.addRow("Backflow Direction", QLabel("Normal to Boundary"))
        elif z == "wall":
            self.motion = combo([("stationary", "Stationary Wall"), ("moving", "Moving Wall")],
                                b.wall_motion)
            f.addRow("Wall Motion", self.motion)
            self.wvel = VecEdit(b.wall_velocity)
            f.addRow("Wall Velocity (Translational)", self.wvel)
            self.shear = combo([("no-slip", "No Slip"), ("zero-shear", "Specified Shear (zero)")],
                               b.shear)
            f.addRow("Shear Condition", self.shear)
            self.motion.currentIndexChanged.connect(
                lambda *_: self.wvel.setEnabled(self.motion.currentData() == "moving"))
            self.wvel.setEnabled(b.wall_motion == "moving")
        if (b.is_inlet or b.is_outlet) and self.visc.turbulent:
            tg = group("Turbulence" if b.is_inlet else "Backflow Turbulence")
            tf: QFormLayout = tg.layout()
            items = [("intensity-viscosity-ratio", "Intensity and Viscosity Ratio"),
                     ("intensity-length-scale", "Intensity and Length Scale"),
                     ("intensity-hydraulic-diameter", "Intensity and Hydraulic Diameter"),
                     ("values", self._values_label())]
            self.tspec = combo(items, b.turb_spec)
            tf.addRow("Specification Method", self.tspec)
            self._fieldw = {}

            def trow(label, edit, unit=None):
                fw = with_unit(edit, unit) if unit else edit
                tf.addRow(label, fw)
                self._fieldw[edit] = fw
                return edit

            self.ti = trow("Turbulent Intensity", NumEdit(b.turb_intensity), "%")
            self.tvr = trow("Turbulent Viscosity Ratio", NumEdit(b.turb_viscosity_ratio))
            self.tls = trow("Turbulent Length Scale", NumEdit(b.turb_length_scale), "m")
            self.dh = trow("Hydraulic Diameter", NumEdit(b.hydraulic_diameter), "m")
            self.kv = trow("Turbulent Kinetic Energy", NumEdit(b.k_value), "m2/s2")
            self.ev = trow("Turbulent Dissipation Rate", NumEdit(b.eps_value), "m2/s3")
            self.ov = trow("Specific Dissipation Rate", NumEdit(b.omega_value), "1/s")
            self.nv = trow("Modified Turbulent Viscosity", NumEdit(b.nutilda_value), "m2/s")
            self._trows = tf
            self.tspec.currentIndexChanged.connect(self._tupdate)
            self._tupdate()
            v.addWidget(tg)
        if z in ("symmetry",):
            v.addWidget(QLabel("No momentum inputs for symmetry boundaries."))
        v.addStretch(1)
        self.tabs.addTab(w, "Momentum")

    def _values_label(self):
        m = self.visc.model
        return {"k-epsilon": "K and Epsilon", "k-omega": "K and Omega",
                "spalart-allmaras": "Modified Turbulent Viscosity"}.get(m, "K")

    def _vupdate(self):
        comp = self.vspec.currentData() == "components"
        self.vmag.setEnabled(not comp)
        self.vvec.setEnabled(comp)

    def _tupdate(self):
        s = self.tspec.currentData()
        m = self.visc.model
        vis = {
            self.ti: s != "values",
            self.tvr: s == "intensity-viscosity-ratio",
            self.tls: s == "intensity-length-scale",
            self.dh: s == "intensity-hydraulic-diameter",
            self.kv: s == "values" and m in ("k-epsilon", "k-omega", "les"),
            self.ev: s == "values" and m == "k-epsilon",
            self.ov: s == "values" and m == "k-omega",
            self.nv: s == "values" and m == "spalart-allmaras",
        }
        for wdg, on in vis.items():
            self._trows.setRowVisible(self._fieldw[wdg], on)

    # ---------------------------------------------------------------- #
    def _build_thermal(self):
        b = self.bc
        w = QWidget()
        v = QVBoxLayout(w)
        f = QFormLayout()
        v.addLayout(f)
        if b.is_inlet:
            self.tin = NumEdit(b.temperature)
            f.addRow("Temperature", with_unit(self.tin, "K"))
        elif b.is_outlet:
            self.tin = NumEdit(b.temperature)
            f.addRow("Backflow Total Temperature", with_unit(self.tin, "K"))
        elif b.zone_type == "wall":
            tg = QGroupBox("Thermal Conditions")
            tl = QVBoxLayout(tg)
            self.tcond = QButtonGroup(self)
            self.tc_radios = {}
            allowed = self._thermal_conditions()
            for key, label in (("heat-flux", "Heat Flux"), ("temperature", "Temperature"),
                               ("convection", "Convection"), ("radiation", "Radiation"),
                               ("mixed", "Mixed"), ("coupled", "Coupled")):
                r = QRadioButton(label)
                r.setEnabled(key in allowed)
                if key not in allowed:
                    r.setToolTip(self._why_not(key))
                self.tcond.addButton(r)
                self.tc_radios[key] = r
                tl.addWidget(r)
            self.tc_radios[b.thermal_condition].setChecked(True)
            tl.addStretch(1)
            h = QHBoxLayout()
            h.addWidget(tg)
            vals = QFormLayout()
            self.q = NumEdit(b.heat_flux)
            vals.addRow("Heat Flux", with_unit(self.q, "W/m2"))
            self.tw = NumEdit(b.wall_temperature)
            vals.addRow("Temperature", with_unit(self.tw, "K"))
            self.htc = NumEdit(b.htc)
            vals.addRow("Heat Transfer Coefficient", with_unit(self.htc, "W/m2-K"))
            self.tinf = NumEdit(b.free_stream_temperature)
            vals.addRow("Free Stream Temperature", with_unit(self.tinf, "K"))
            self.emis = NumEdit(b.external_emissivity)
            vals.addRow("External Emissivity", self.emis)
            self.trad = NumEdit(b.external_radiation_temperature)
            vals.addRow("External Radiation Temperature", with_unit(self.trad, "K"))
            vw = QWidget()
            vw.setLayout(vals)
            h.addWidget(vw, 1)
            v.addLayout(h)

            layer = QFormLayout()
            self.wmat = combo([("", "(conductivity below)")] + [(n, n) for n in self.solids()],
                              b.wall_material)
            layer.addRow("Material Name", _material_row(self.wmat, self.edit_solid))
            self.wk = NumEdit(b.wall_conductivity)
            layer.addRow("Wall Conductivity", with_unit(self.wk, "W/m-K"))
            self.wthk = NumEdit(b.wall_thickness)
            layer.addRow("Wall Thickness", with_unit(self.wthk, "m"))
            self.wgen = NumEdit(b.wall_heat_generation)
            layer.addRow("Heat Generation Rate", with_unit(self.wgen, "W/m3"))
            v.addLayout(layer)
            shell = QCheckBox("Shell Conduction")
            shell.setEnabled(False)
            shell.setToolTip("Not available: the solver conducts heat through a thin wall, not along "
                             "it. Mesh the metal as a solid region instead.")
            v.addWidget(shell)
            self.thermal_note = QLabel()
            self.thermal_note.setWordWrap(True)
            v.addWidget(self.thermal_note)
            self.tcond.buttonToggled.connect(lambda *_: self._thupdate())
            self.wmat.currentIndexChanged.connect(lambda *_: self._thupdate())
            self._thupdate()
        else:
            v.addWidget(QLabel("No thermal inputs for this boundary type."))
        v.addStretch(1)
        idx = self.tabs.addTab(w, "Thermal")
        self.tabs.setTabEnabled(idx, self.energy)

    # ---------------------------------------------------------------- #
    def _build_dpm(self):
        """MSH 'DPM' tab: Discrete Phase Model Conditions of this zone."""
        b = self.bc
        w = QWidget()
        v = QVBoxLayout(w)
        from ...core.model import DPMModel, is_particle_constraint
        if is_particle_constraint(b):
            if b.zone_type == "symmetry" or b.mesh_type in ("symmetry", "symmetryPlane"):
                text = ("Particles reflect specularly at symmetry planes\n"
                        "(handled by the particle tracking; no input).")
            elif b.zone_type == "cyclic" or b.mesh_type.startswith("cyclic"):
                text = ("Particles that reach a periodic zone continue from the\n"
                        "neighbour periodic zone with their velocity transformed\n"
                        "(handled by the particle tracking; no input).")
            else:
                text = "Handled by the particle tracking; no input."
            v.addWidget(QLabel(text))
            v.addStretch(1)
            self.tabs.addTab(w, "DPM")
            return
        dpm = self.dpm if self.dpm is not None else DPMModel()
        cur = dpm.boundary_interaction(b)
        g = group("Discrete Phase Model Conditions")
        f = g.layout()
        self.dpm_type = QComboBox()
        for key, label in (("rebound", "reflect"), ("stick", "trap"), ("escape", "escape"),
                           ("wall-jet", "wall-jet"), ("wall-film", "wall-film")):
            self.dpm_type.addItem(label, key)
            if key == "wall-jet" or key == "wall-film" and not b.is_wall:
                item = self.dpm_type.model().item(self.dpm_type.count() - 1)
                item.setEnabled(False)
                item.setToolTip("Not available in the MiHAD CFD spray cloud." if key == "wall-jet"
                                else "Only for walls.")
        set_combo(self.dpm_type, cur["type"])
        f.addRow("Boundary Cond. Type", self.dpm_type)
        v.addWidget(g)
        self.dpm_coef_box = group("Discrete Phase Reflection Coefficients")
        cf = self.dpm_coef_box.layout()
        self.dpm_normal = NumEdit(cur["normal"])
        self.dpm_tangent = NumEdit(cur["tangent"])
        for label, edit in (("Normal", self.dpm_normal), ("Tangent", self.dpm_tangent)):
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 0, 0, 0)
            kind = QComboBox()
            kind.addItem("constant")
            kind.setEnabled(False)
            h.addWidget(kind)
            h.addWidget(edit)
            h.addStretch(1)
            cf.addRow(label, row)
        v.addWidget(self.dpm_coef_box)
        v.addWidget(QLabel("reflect: normal 0 = stop, 1 = elastic; tangent 0 = stop, 1 = preserve.\n"
                           "trap: the particle stops on the zone and stays there (OpenFOAM stick).\n"
                           "escape: the particle leaves the domain.\n"
                           "wall-film: droplets stick, spread, splash or rebound; the liquid on the\n"
                           "wall flows and evaporates (options: Models > Discrete Phase > Wall Film)."))
        if self.dpm is None or not self.dpm.enabled:
            note = QLabel("Discrete Phase model is off: these values are used once it is on "
                          "(Models > Discrete Phase).")
            note.setWordWrap(True)
            note.setStyleSheet("color:#8a6d1f;")
            v.addWidget(note)
        v.addStretch(1)
        self.dpm_type.currentIndexChanged.connect(self._dpm_update)
        self._dpm_update()
        self.tabs.addTab(w, "DPM")

    def _dpm_update(self):
        self.dpm_coef_box.setEnabled(self.dpm_type.currentData() == "rebound")

    def dpm_result(self) -> dict | None:
        """Particle condition of this zone, or None when the zone has none."""
        if self.solid or not hasattr(self, "dpm_type"):
            return None
        clip = lambda x: min(max(float(x), 0.0), 1.0)  # noqa: E731
        return {"type": self.dpm_type.currentData(), "normal": clip(self.dpm_normal.value()),
                "tangent": clip(self.dpm_tangent.value())}

    # ---------------------------------------------------------------- #
    def _build_multiphase(self):
        """Liquid volume fraction of an opening, contact angle of a wall (VOF)."""
        b = self.bc
        w = QWidget()
        v = QVBoxLayout(w)
        f = QFormLayout()
        f.setLabelAlignment(Qt.AlignLeft)
        v.addLayout(f)
        if b.is_inlet or b.is_outlet:
            self.vfrac = NumEdit(b.volume_fraction if b.is_inlet else b.backflow_volume_fraction)
            f.addRow(("" if b.is_inlet else "Backflow ") + "Liquid Volume Fraction", self.vfrac)
            v.addWidget(QLabel(f"1 = only liquid ({self.vof.liquid}), 0 = only gas "
                               f"({self.vof.gas})."))
        elif b.zone_type == "wall":
            self.angle = NumEdit(b.contact_angle)
            self.angle.setEnabled(self.vof.wall_adhesion)
            f.addRow("Contact Angle", with_unit(self.angle, "deg"))
            v.addWidget(QLabel("Measured inside the liquid: below 90 deg the liquid wets the wall."
                               if self.vof.wall_adhesion else
                               "Switch on Wall Adhesion in Models > Multiphase to use a contact "
                               "angle."))
        else:
            v.addWidget(QLabel("No multiphase inputs for this boundary type."))
        v.addStretch(1)
        self.tabs.addTab(w, "Multiphase")

    # ---------------------------------------------------------------- #
    def _build_radiation(self):
        """Emissivity of the zone and the temperature seen through an opening."""
        b = self.bc
        w = QWidget()
        v = QVBoxLayout(w)
        f = QFormLayout()
        f.setLabelAlignment(Qt.AlignLeft)
        v.addLayout(f)
        if b.is_constraint:
            v.addWidget(QLabel("No radiation inputs for this boundary type."))
        else:
            self.remis = NumEdit(b.internal_emissivity, minimum=0)
            f.addRow("Internal Emissivity", self.remis)
            if b.is_wall:
                text = ("1 = black, 0 = reflects everything. The wall emits at its own "
                        "temperature; a wall with zero heat flux emits at the temperature of the "
                        "gas next to it and keeps the net radiation.")
            else:
                self.rtemp = NumEdit(b.radiation_temperature, minimum=0)
                f.addRow("Radiation Temperature (0 = flow)", with_unit(self.rtemp, "K"))
                text = ("Temperature of the surroundings seen through the opening. 0 uses the "
                        "temperature of the Thermal tab.")
            note = QLabel(text)
            note.setWordWrap(True)
            v.addWidget(note)
        v.addStretch(1)
        self.tabs.addTab(w, "Radiation")

    # ---------------------------------------------------------------- #
    def _build_species(self):
        """MSH 'Species' tab of a partially premixed (FGM) case."""
        b = self.bc
        w = QWidget()
        v = QVBoxLayout(w)
        if b.is_inlet or b.is_outlet:
            g = group("Pdf / Premixed Combustion" if b.is_inlet else "Backflow (Pdf)")
            f = g.layout()
            self.fmean = NumEdit(b.mixture_fraction)
            self.fvar = NumEdit(b.mixture_variance)
            self.cprog = NumEdit(b.progress)
            pre = "" if b.is_inlet else "Backflow "
            f.addRow(pre + "Mean Mixture Fraction", self.fmean)
            f.addRow(pre + "Mixture Fraction Variance", self.fvar)
            f.addRow(pre + "Progress Variable", self.cprog)
            v.addWidget(g)
            self.sp_info = QLabel()
            self.sp_info.setWordWrap(True)
            self.sp_info.setStyleSheet("color:#2f5f8f;")
            v.addWidget(self.sp_info)
            for e in (self.fmean, self.fvar, self.cprog):
                e.valueChanged.connect(lambda *_: self._sp_update())
            if hasattr(self, "tin"):
                self.tin.valueChanged.connect(lambda *_: self._sp_update())
            self._sp_update()
            v.addWidget(QLabel("Mean mixture fraction 0 = oxidizer stream, 1 = fuel stream.\n"
                               "Progress variable: normalized c (0 = unburnt, 1 = burnt).\n"
                               "The transported physical C and the absolute enthalpy ha are\n"
                               "computed from the FGM table (temperature on the Thermal tab)."))
        else:
            v.addWidget(QLabel("Zero diffusive flux of mixture fraction and progress variable "
                               "(zeroGradient)."))
        v.addStretch(1)
        self.tabs.addTab(w, "Species")

    def _sp_update(self):
        t = self.table
        if t is None or not hasattr(self, "sp_info"):
            if hasattr(self, "sp_info"):
                self.sp_info.setText("No FGM table yet: values are converted when the table "
                                     "exists (Species > Calculate FGM / PDF).")
            return
        z, v, c = self.fmean.value(), self.fvar.value(), self.cprog.value()
        T = self.tin.value() if hasattr(self, "tin") else 300.0
        try:
            st = t.state(T, z, v, c, self.bc.name)
            self.sp_info.setText(f"C = {st['C']:.5g},  ha = {st['ha']:.6g} J/kg  "
                                 f"(T = {T:g} K)")
        except Exception as exc:  # noqa: BLE001
            self.sp_info.setText(f"<span style='color:#b00'>{exc}</span>")

    def _thermal_conditions(self) -> tuple[str, ...]:
        """Conditions the solver can apply to this wall."""
        if self.bc.is_interface:
            return "heat-flux", "temperature", "coupled"
        if self.fgm:
            return "heat-flux", "temperature"
        return "heat-flux", "temperature", "convection", "radiation", "mixed"

    def _why_not(self, key: str) -> str:
        if key == "coupled":
            return "Only for a wall between two cell zones."
        if self.bc.is_interface:
            return "Not available for a wall between two cell zones."
        return "Not available for gas walls with the FGM solvers."

    def _thupdate(self):
        c = next(k for k, r in self.tc_radios.items() if r.isChecked())
        radiating = c in ("radiation", "mixed")
        self.q.setEnabled(c == "heat-flux" and not self.fgm)
        self.tw.setEnabled(c == "temperature")
        self.htc.setEnabled(c in ("convection", "mixed"))
        self.tinf.setEnabled(c in ("convection", "mixed"))
        self.emis.setEnabled(radiating)
        self.trad.setEnabled(radiating)
        # the FGM enthalpy condition of a gas wall knows a layer on a coupled wall only
        layer = c == "coupled" or not (radiating or self.fgm)
        self.wthk.setEnabled(layer)
        self.wmat.setEnabled(layer)
        mat = self.solids().get(self.wmat.currentData())
        if mat is not None:
            self.wk.setValue(mat.k)
        self.wk.setEnabled(layer and mat is None)
        self.wgen.setEnabled(layer and c != "coupled")
        self.thermal_note.setText({
            "heat-flux": "0 W/m2 = adiabatic wall. Positive values heat the cell zone.",
            "coupled": "Temperature and heat flux are continuous between the two zones. A wall "
                       "thickness adds a thin layer (coating, deposit) to both sides.",
            "radiation": "Radiation from the outer surface to the surroundings. It is not combined "
                         "with a wall thickness.",
            "mixed": "Convection and radiation from the outer surface. They are not combined with a "
                     "wall thickness."}.get(c, "The condition is applied outside the wall thickness."))

    # ---------------------------------------------------------------- #
    def result(self) -> BoundaryCondition:
        b = self.bc
        z = b.zone_type
        if z == "velocity-inlet":
            b.vel_spec = self.vspec.currentData()
            b.vel_mag = self.vmag.value()
            b.vel_vec = self.vvec.value()
            b.velocity_ramp_time = self.vramp.value() if b.vel_spec == "components" else 0.0
            b.velocity_ramp_start = self.vstart.value()
        elif z == "mass-flow-inlet":
            b.mass_flow = self.mdot.value()
        elif z == "pressure-inlet":
            b.gauge_pressure = self.p0.value()
        elif z == "pressure-outlet":
            b.gauge_pressure = self.ps.value()
        elif z == "wall":
            b.wall_motion = self.motion.currentData()
            b.wall_velocity = self.wvel.value()
            b.shear = self.shear.currentData()
            b.thermal_condition = next(k for k, r in self.tc_radios.items() if r.isChecked())
            b.heat_flux = self.q.value()
            b.wall_temperature = self.tw.value()
            b.htc = self.htc.value()
            b.free_stream_temperature = self.tinf.value()
            b.wall_thickness = self.wthk.value()
            b.wall_material = self.wmat.currentData() or ""
            b.wall_conductivity = self.wk.value()
            b.wall_heat_generation = self.wgen.value()
            b.external_emissivity = self.emis.value()
            b.external_radiation_temperature = self.trad.value()
        if hasattr(self, "tspec"):
            b.turb_spec = self.tspec.currentData()
            b.turb_intensity = self.ti.value()
            b.turb_viscosity_ratio = self.tvr.value()
            b.turb_length_scale = self.tls.value()
            b.hydraulic_diameter = self.dh.value()
            b.k_value = self.kv.value()
            b.eps_value = self.ev.value()
            b.omega_value = self.ov.value()
            b.nutilda_value = self.nv.value()
        if hasattr(self, "tin"):
            b.temperature = self.tin.value()
        if hasattr(self, "remis"):
            b.internal_emissivity = min(max(self.remis.value(), 0.0), 1.0)
        if hasattr(self, "rtemp"):
            b.radiation_temperature = max(self.rtemp.value(), 0.0)
        if hasattr(self, "vfrac"):
            value = min(max(self.vfrac.value(), 0.0), 1.0)
            if b.is_inlet:
                b.volume_fraction = value
            else:
                b.backflow_volume_fraction = value
        if hasattr(self, "angle"):
            b.contact_angle = min(max(self.angle.value(), 0.0), 180.0)
        if hasattr(self, "fmean"):
            b.mixture_fraction = min(max(self.fmean.value(), 0.0), 1.0)
            b.mixture_variance = max(self.fvar.value(), 0.0)
            b.progress = min(max(self.cprog.value(), 0.0), 1.0)
        return b


def _title(z: str) -> str:
    return {"velocity-inlet": "Velocity Inlet", "mass-flow-inlet": "Mass-Flow Inlet",
            "pressure-inlet": "Pressure Inlet", "pressure-outlet": "Pressure Outlet",
            "wall": "Wall", "symmetry": "Symmetry"}.get(z, z)


# ====================================================================== #
# Operating conditions
# ====================================================================== #
class OperatingDialog(FluentDialog):
    def __init__(self, general, parent=None):
        super().__init__("Operating Conditions", parent,
                         help_text="Operating pressure: absolute p = operating + gauge "
                                   "(compressible / energy cases). Gravity enables the buoyant* "
                                   "solvers (p_rgh) when the energy equation is on.")
        self.g = copy.deepcopy(general)
        gp = group("Pressure")
        self.pop = NumEdit(self.g.operating_pressure)
        gp.layout().addRow("Operating Pressure", with_unit(self.pop, "Pa"))
        self.body.addWidget(gp)
        gg = group("Gravity")
        self.grav = QCheckBox("Gravity")
        self.grav.setChecked(self.g.gravity)
        gg.layout().addRow(self.grav)
        self.gvec = VecEdit(self.g.g)
        gg.layout().addRow("Gravitational Acceleration [m/s2]", self.gvec)
        self.top = NumEdit(self.g.operating_temperature)
        gg.layout().addRow("Operating Temperature (Boussinesq)", with_unit(self.top, "K"))
        self.body.addWidget(gg)

    def result(self):
        self.g.operating_pressure = self.pop.value()
        self.g.gravity = self.grav.isChecked()
        self.g.g = self.gvec.value()
        self.g.operating_temperature = self.top.value()
        return self.g


# ====================================================================== #
# Mesh: scale / transform / box mesh
# ====================================================================== #
UNITS = [("m", 1.0), ("cm", 0.01), ("mm", 0.001), ("um", 1e-6), ("in", 0.0254), ("ft", 0.3048)]


class ScaleDialog(FluentDialog):
    def __init__(self, bounds, parent=None):
        super().__init__("Scale Mesh", parent, buttons=("Scale", "Close"),
                         help_text="Runs transformPoints -scale. Pick the unit the mesh was "
                                   "created in (e.g. mm) to convert it to metres.")
        self.bounds = bounds
        g = group("Scaling")
        self.mode = combo([("convert", "Convert Units"), ("factor", "Specify Scaling Factors")],
                          "convert")
        g.layout().addRow("Scaling", self.mode)
        self.unit = combo([(str(f), u) for u, f in UNITS], "0.001")
        g.layout().addRow("Mesh Was Created In", self.unit)
        self.fac = VecEdit((1, 1, 1))
        g.layout().addRow("Scaling Factors", self.fac)
        self.body.addWidget(g)
        dom = group("Domain Extents")
        if bounds:
            for i, ax in enumerate("xyz"):
                dom.layout().addRow(f"{ax.upper()}min / {ax.upper()}max (m)",
                                    QLabel(f"{bounds[2 * i]:.6g}   /   {bounds[2 * i + 1]:.6g}"))
        else:
            dom.layout().addRow(QLabel("Mesh not displayed yet."))
        self.body.addWidget(dom)
        self.mode.currentIndexChanged.connect(self._upd)
        self._upd()
        self.btns["Scale"].clicked.connect(self.accept)

    def _upd(self):
        conv = self.mode.currentData() == "convert"
        self.unit.setEnabled(conv)
        self.fac.setEnabled(not conv)

    def factors(self):
        if self.mode.currentData() == "convert":
            f = float(self.unit.currentData())
            return [f, f, f]
        return self.fac.value()


class TransformDialog(FluentDialog):
    def __init__(self, parent=None):
        super().__init__("Transform Mesh", parent, buttons=("Apply", "Close"),
                         help_text="Runs transformPoints -translate or -rotate-angle.")
        t = group("Translation")
        self.tr = VecEdit((0, 0, 0))
        t.layout().addRow("Translate by [m]", self.tr)
        self.body.addWidget(t)
        r = group("Rotation")
        self.axis = VecEdit((0, 0, 1))
        r.layout().addRow("Rotation Axis", self.axis)
        self.angle = NumEdit(0.0)
        r.layout().addRow("Rotation Angle", with_unit(self.angle, "deg"))
        self.body.addWidget(r)
        self.btns["Apply"].clicked.connect(self.accept)


class BoxMeshDialog(FluentDialog):
    def __init__(self, parent=None):
        super().__init__("Generate Box / Channel Mesh (blockMesh)", parent,
                         buttons=("Generate", "Cancel"),
                         help_text="Creates system/blockMeshDict for a single hexahedral block "
                                   "and runs blockMesh. Use it for quick channel, duct or cavity "
                                   "studies; import a MSH/Gmsh mesh for real geometries.")
        g = group("Geometry")
        self.p0 = VecEdit((0, 0, 0))
        self.p1 = VecEdit((1.0, 0.1, 0.1))
        g.layout().addRow("Min corner [m]", self.p0)
        g.layout().addRow("Max corner [m]", self.p1)
        self.cells = VecEdit((50, 20, 20), labels=("nx", "ny", "nz"))
        g.layout().addRow("Cells", self.cells)
        self.grad = VecEdit((1, 1, 1), labels=("gx", "gy", "gz"))
        g.layout().addRow("Grading", self.grad)
        self.two_d = QCheckBox("2D (one cell in z, front/back = empty)")
        self.two_d.setChecked(True)
        g.layout().addRow(self.two_d)
        self.body.addWidget(g)
        pg = group("Boundary Names and Types", QGridLayout())
        lay: QGridLayout = pg.layout()
        self.sides = {}
        defaults = {"xmin": ("inlet", "patch"), "xmax": ("outlet", "patch"),
                    "ymin": ("bottom-wall", "wall"), "ymax": ("top-wall", "wall"),
                    "zmin": ("side-wall-1", "wall"), "zmax": ("side-wall-2", "wall")}
        for i, (side, (nm, tp)) in enumerate(defaults.items()):
            lay.addWidget(QLabel(side), i, 0)
            e = QLineEdit(nm)
            lay.addWidget(e, i, 1)
            c = combo([("patch", "patch"), ("wall", "wall"), ("symmetry", "symmetry")], tp)
            lay.addWidget(c, i, 2)
            self.sides[side] = (e, c)
        self.body.addWidget(pg)
        self.btns["Generate"].setDefault(True)
        self.btns["Generate"].clicked.connect(self._generate)

    def _generate(self):
        p0, p1 = self.p0.value(), self.p1.value()
        bad = [ax for ax, a, b in zip("XYZ", p0, p1) if b <= a]
        if bad:
            QMessageBox.warning(self, "Box Mesh", "Max corner must be larger than min corner "
                                                  f"in {', '.join(bad)}.")
            return
        self.accept()

    def values(self):
        names = {s: (e.text().strip() or s, c.currentData()) for s, (e, c) in self.sides.items()}
        cells = [max(1, int(round(x))) for x in self.cells.value()]
        return self.p0.value(), self.p1.value(), cells, names, self.two_d.isChecked(), \
            self.grad.value()
