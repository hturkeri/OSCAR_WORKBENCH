"""Setup task pages (General, Models, Materials, Cell Zones, Boundary Conditions)."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QHBoxLayout, QVBoxLayout, QGridLayout, QPushButton, QRadioButton,
                               QButtonGroup, QCheckBox, QLabel, QListWidget, QListWidgetItem,
                               QComboBox, QLineEdit, QTreeWidget, QTreeWidgetItem, QMessageBox,
                               QWidget, QGroupBox, QHeaderView, QInputDialog)

from ...core import cht
from ...core.model import Material, CellZone, BoundaryCondition
from ..widgets import NumEdit, VecEdit, group, combo, set_combo, with_unit
from ..icons import icon
from .base import TaskPage


class GeneralPage(TaskPage):
    title = "General"
    help_text = ("Solver type and time map to the MiHAD CFD application:\n\n"
                 "  Pressure-Based + Steady    -> simpleFoam / rhoSimpleFoam / buoyantSimpleFoam\n"
                 "  Pressure-Based + Transient -> pimpleFoam / rhoPimpleFoam / buoyantPimpleFoam\n"
                 "  Density-Based             -> rhoCentralFoam\n"
                 "  Multiphase (VOF)          -> interFoam (transient)\n\n"
                 "rho* solvers are used when the Energy equation is on, buoyant* when gravity "
                 "is also enabled.")

    def build(self):
        mg = group("Mesh", QGridLayout())
        g: QGridLayout = mg.layout()
        for i, (txt, fn) in enumerate((("Scale...", self.mw.scale_mesh),
                                       ("Check", self.mw.check_mesh),
                                       ("Report Quality", self.mw.mesh_quality),
                                       ("Display...", self.mw.dlg_mesh_display))):
            b = QPushButton(txt)
            b.clicked.connect(lambda *_, f=fn: f())
            g.addWidget(b, i // 2, i % 2)
        self.lay.addWidget(mg)

        sg = group("Solver", QGridLayout())
        g = sg.layout()
        g.addWidget(QLabel("Type"), 0, 0)
        g.addWidget(QLabel("Velocity Formulation"), 0, 1)
        self.t_pb = QRadioButton("Pressure-Based")
        self.t_db = QRadioButton("Density-Based")
        self.tg = QButtonGroup(self)
        self.tg.addButton(self.t_pb)
        self.tg.addButton(self.t_db)
        g.addWidget(self.t_pb, 1, 0)
        g.addWidget(self.t_db, 2, 0)
        va = QRadioButton("Absolute")
        va.setChecked(True)
        vr = QRadioButton("Relative")
        vr.setEnabled(False)
        vgrp = QButtonGroup(self)
        vgrp.addButton(va)
        vgrp.addButton(vr)
        g.addWidget(va, 1, 1)
        g.addWidget(vr, 2, 1)
        g.addWidget(QLabel("Time"), 3, 0)
        self.time_s = QRadioButton("Steady")
        self.time_t = QRadioButton("Transient")
        self.timeg = QButtonGroup(self)
        self.timeg.addButton(self.time_s)
        self.timeg.addButton(self.time_t)
        g.addWidget(self.time_s, 4, 0)
        g.addWidget(self.time_t, 5, 0)
        self.space_lbl = QLabel("2D Space")
        g.addWidget(self.space_lbl, 3, 1)
        self.space = QRadioButton("Planar")
        self.space.setChecked(True)
        g.addWidget(self.space, 4, 1)
        self.lay.addWidget(sg)

        gg = group("Gravity")
        self.grav = QCheckBox("Gravity")
        gg.layout().addRow(self.grav)
        self.gvec = VecEdit((0, -9.81, 0))
        gg.layout().addRow("Gravitational Acceleration [m/s2]", self.gvec)
        self.lay.addWidget(gg)

        row = QHBoxLayout()
        ub = QPushButton("Units...")
        ub.clicked.connect(lambda: QMessageBox.information(
            self, "Units", "All inputs and results use SI units (m, kg, s, K, Pa).\n"
                           "Use Domain > Scale to convert a mesh created in mm or inches."))
        row.addWidget(ub)
        ob = QPushButton("Operating Conditions...")
        ob.clicked.connect(self.mw.dlg_operating)
        row.addWidget(ob)
        row.addStretch(1)
        self.lay.addLayout(row)
        self.fgm_box = group("FGM Solver (Partially Premixed Combustion)")
        from ...core.model import FGM_SOLVERS, FGM_SOLVER_INFO
        self.fgm_solver = QComboBox()
        self.fgm_solver.addItem("Auto (from Time and Discrete Phase)", "auto")
        for name in FGM_SOLVERS:
            self.fgm_solver.addItem(name, name)
            self.fgm_solver.setItemData(self.fgm_solver.count() - 1, FGM_SOLVER_INFO[name][3],
                                        Qt.ToolTipRole)
        self.fgm_box.layout().addRow("MiHAD CFD Application", self.fgm_solver)
        self.lay.addWidget(self.fgm_box)
        self.fgm_solver.activated.connect(self._fgm_solver)
        self.app_lbl = QLabel()
        self.app_lbl.setStyleSheet("color:#2f5f8f; padding:6px; background:#eef4fa; "
                                   "border:1px solid #c5d8ec;")
        self.app_lbl.setWordWrap(True)
        self.lay.addWidget(self.app_lbl)

        for w in (self.t_pb, self.t_db, self.time_s, self.time_t):
            w.toggled.connect(self.changed)
        self.grav.toggled.connect(self.changed)
        self.gvec.valueChanged.connect(self.changed)

    def load(self):
        g = self.m.general
        (self.t_db if g.solver_type == "density-based" else self.t_pb).setChecked(True)
        (self.time_t if g.time == "transient" else self.time_s).setChecked(True)
        self.grav.setChecked(g.gravity)
        self.gvec.setValue(g.g)
        self.gvec.setEnabled(g.gravity)
        is2d = self.mw.mesh_info is not None and self.mw.mesh_info.is_2d
        self.space_lbl.setVisible(is2d)
        self.space.setVisible(is2d)
        self.time_s.setEnabled(g.solver_type != "density-based")
        w = self.mw.writer()
        self.fgm_box.setVisible(self.m.models.fgm_on)
        set_combo(self.fgm_solver, g.fgm_solver)
        if self.m.models.fgm_on:
            self.app_lbl.setText(f"MiHAD CFD application: <b>{w.solver}</b>  (FGM thermo: "
                                 "properties from the flamelet table)")
            return
        self.app_lbl.setText(f"MiHAD CFD application: <b>{w.solver}</b>"
                             f"  ({'incompressible' if w.incompressible else 'incompressible, liquid + gas' if w.vof_on else 'compressible, heRhoThermo' if w.solver != 'rhoCentralFoam' else 'hePsiThermo'})")

    def _fgm_solver(self, *_):
        self.mw.set_fgm_solver(self.fgm_solver.currentData())
        self.refresh()

    def apply(self):
        g = self.m.general
        old = self.mw.writer().solver
        g.solver_type = "density-based" if self.t_db.isChecked() else "pressure-based"
        if g.solver_type == "density-based":
            g.time = "transient"
            if not self.m.models.energy:
                self.m.models.energy = True
                self.mw.console.write("Note: the density-based solver needs the energy equation "
                                      "- Energy has been enabled.")
            if self.m.fluid.density_method != "ideal-gas":
                self.m.fluid.density_method = "ideal-gas"
                self.mw.console.write("Note: material density set to ideal-gas for the "
                                      "density-based solver.")
        else:
            g.time = "transient" if self.time_t.isChecked() else "steady"
        g.gravity = self.grav.isChecked()
        g.g = self.gvec.value()
        self.mw.solver_family_changed(old)
        self.refresh()


class ModelsPage(TaskPage):
    title = "Models"
    help_text = "Double-click a model or use Edit... to change its settings."

    def build(self):
        g = group("Models", QVBoxLayout())
        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(lambda *_: self.edit())
        g.layout().addWidget(self.list)
        b = QPushButton("Edit...")
        b.clicked.connect(self.edit)
        g.layout().addWidget(b, 0, Qt.AlignLeft)
        self.lay.addWidget(g)

    def load(self):
        self.list.clear()
        m = self.m.models
        sp = "Partially Premixed Combustion (FGM)" if m.fgm_on else "Off"
        dpm = (f"On ({len(m.dpm.injections)} injection(s))" if m.dpm.enabled else "Off")
        ign = "On" if m.ignition.enabled else "Off"
        emis = " and ".join(n for on, n in ((m.emissions.no, "NOx"), (m.emissions.co, "CO")) if on)
        for key, label in (("multiphase", f"Multiphase - {'Volume of Fluid' if m.vof_on else 'Off'}"),
                           ("energy", f"Energy - {'On' if m.energy else 'Off'}"),
                           ("viscous", f"Viscous - {m.viscous.label()}"),
                           ("radiation", f"Radiation - {'WSGG (P1)' if m.radiation_on else 'Off'}"),
                           ("soot", f"Soot - {'Moss-Brookes' if m.soot.enabled else 'Off'}"),
                           ("heat-exchanger", "Heat Exchanger - Off"),
                           ("species", f"Species - {sp}"),
                           ("ignition", f"Spark Ignition - {ign}"),
                           ("emissions", f"Emissions - {emis or 'Off'}"),
                           ("dpm", f"Discrete Phase - {dpm}"),
                           ("solidification", "Solidification & Melting - Off"),
                           ("acoustics", "Acoustics - Off"),
                           ("structure", "Structure - Off"),
                           ("potential", "Electric Potential - Off")):
            it = QListWidgetItem(label)
            it.setData(Qt.UserRole, key)
            if key not in ("multiphase", "energy", "viscous", "radiation", "soot", "species",
                           "dpm", "ignition", "emissions"):
                it.setForeground(Qt.gray)
                it.setToolTip("Not available in this version")
            if key in ("radiation", "soot", "dpm", "ignition", "emissions") and not m.fgm_on:
                it.setForeground(Qt.gray)
                it.setToolTip("Needs Species > Partially Premixed Combustion (FGM)")
            self.list.addItem(it)

    def edit(self):
        it = self.list.currentItem()
        if it is None:
            return
        self.mw.edit_model(it.data(Qt.UserRole))


def _heading(text: str) -> QListWidgetItem:
    """Group title in a zone / material list; it cannot be selected."""
    it = QListWidgetItem(text)
    it.setFlags(Qt.NoItemFlags)
    font = it.font()
    font.setBold(True)
    it.setFont(font)
    return it


class MaterialsPage(TaskPage):
    title = "Materials"

    def build(self):
        g = group("Materials", QVBoxLayout())
        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(lambda *_: self.edit())
        g.layout().addWidget(QLabel("Fluid and solid"))
        g.layout().addWidget(self.list)
        row = QHBoxLayout()
        for txt, fn in (("Create/Edit...", self.edit), ("Delete", self.delete)):
            b = QPushButton(txt)
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch(1)
        g.layout().addLayout(row)
        self.lay.addWidget(g)
        self.info = QLabel()
        self.info.setWordWrap(True)
        self.info.setStyleSheet("color:#555;")
        self.lay.addWidget(self.info)

    def load(self):
        self.list.clear()
        fgm = self.m.models.fgm_on
        if fgm:
            it = QListWidgetItem(icon("materials"), "pdf-mixture (FGM table)")
            it.setForeground(Qt.darkBlue)
            self.list.addItem(it)
        solids = [m for m in self.m.materials if m.kind == "solid"]
        fluids = [] if fgm else [m for m in self.m.materials if m.kind != "solid"]
        for m in fluids:
            self.list.addItem(QListWidgetItem(icon("materials"), m.name))
        self.list.setCurrentRow(0)
        if solids:
            self.list.insertItem(0, _heading("Fluid"))
            self.list.addItem(_heading("Solid"))
        for m in solids:
            self.list.addItem(QListWidgetItem(icon("materials"), m.name))
        f = self.m.fluid
        if fgm:
            self.info.setText("Partially premixed combustion: density, cp, viscosity, thermal "
                              "conductivity, temperature and species of the mixture come from "
                              "the PDF table (pdf-mixture). Properties are read-only; Create/Edit shows table ranges.")
            return
        if self.m.models.vof_on:
            v = self.m.models.vof
            self.info.setText(f"Multiphase (VOF): liquid = {v.liquid}, gas = {v.gas}, surface "
                              f"tension {v.surface_tension:g} N/m. The cell zone material is not "
                              "used. Choose the phases in Models > Multiphase.")
            return
        self.info.setText(f"Cell zone material: {f.name}  (rho = {f.density:g} kg/m3, "
                          f"mu = {f.mu:g} kg/m-s, nu = {f.nu:.4g} m2/s, Pr = {f.prandtl:.3g})")

    def edit(self):
        it = self.list.currentItem()
        name = it.text() if it else None
        if name and name.startswith("pdf-mixture"):
            self.mw.show_pdf_material()
            return
        self.mw.edit_material(name)

    def delete(self):
        it = self.list.currentItem()
        if it is not None and it.text().startswith("pdf-mixture"):
            return
        fluids = [m.name for m in self.m.materials if m.kind != "solid"]
        if it is None or fluids == [it.text()]:
            QMessageBox.information(self, "Materials", "At least one fluid material is required.")
            return
        used = {z.material for z in self.m.cell_zones} | {b.wall_material for b in self.m.boundaries}
        if self.m.models.vof_on:
            used |= {self.m.models.vof.liquid, self.m.models.vof.gas}
        if it.text() in used:
            QMessageBox.warning(self, "Materials", "Material is used by a cell zone, a wall or a "
                                                   "phase.")
            return
        self.m.materials = [m for m in self.m.materials if m.name != it.text()]
        self.mw.set_dirty()
        self.mw.refresh_all()


class CellZonesPage(TaskPage):
    title = "Cell Zone Conditions"

    def build(self):
        g = group("Zone", QVBoxLayout())
        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(lambda *_: self.edit())
        g.layout().addWidget(self.list)
        f = QHBoxLayout()
        f.addWidget(QLabel("Type"))
        self.kind = QLabel()              # fluid / solid comes from the mesh regions
        f.addWidget(self.kind)
        self.list.currentTextChanged.connect(self._show_kind)
        f.addStretch(1)
        g.layout().addLayout(f)
        row = QHBoxLayout()
        b = QPushButton("Edit...")
        b.clicked.connect(self.edit)
        row.addWidget(b)
        b2 = QPushButton("Operating Conditions...")
        b2.clicked.connect(self.mw.dlg_operating)
        row.addWidget(b2)
        row.addStretch(1)
        g.layout().addLayout(row)
        self.lay.addWidget(g)

    def load(self):
        self.list.clear()
        solids = [z for z in self.m.cell_zones if z.is_solid]
        for z in self.m.cell_zones:
            if not z.is_solid:
                self.list.addItem(QListWidgetItem(icon("cellzone"), z.name))
        self.list.setCurrentRow(0)
        if solids:
            self.list.insertItem(0, _heading("Fluid"))
            self.list.addItem(_heading("Solid"))
        for z in solids:
            self.list.addItem(QListWidgetItem(icon("cellzone"), z.name))

    def _show_kind(self, name: str):
        z = self.m.cell_zone(name)
        text = z.kind if z else ""
        if z and z.is_solid:
            text += f", {z.material}" + (" (assumed)" if z.material_assumed else "")
        self.kind.setText(text)

    def edit(self):
        it = self.list.currentItem()
        if it:
            self.mw.edit_cell_zone(it.text())


class BoundariesPage(TaskPage):
    title = "Boundary Conditions"
    help_text = ("Select a zone, choose its Type and press Edit... to set values.\n"
                 "Changing a zone between patch / wall / symmetry also updates the patch type in "
                 "constant/polyMesh/boundary when the case is written.")

    def build(self):
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Filter Text")
        self.filter.textChanged.connect(self.load_list)
        self.lay.addWidget(self.filter)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Zone", "Type"])
        self.tree.setRootIsDecorated(False)
        self.tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.tree.setMinimumHeight(180)
        self.tree.itemSelectionChanged.connect(self._sel)
        self.tree.itemDoubleClicked.connect(lambda *_: self.edit())
        self.lay.addWidget(self.tree)
        row = QGridLayout()
        row.addWidget(QLabel("Phase"), 0, 0)
        ph = QComboBox()
        ph.addItem("mixture")
        ph.setEnabled(False)
        row.addWidget(ph, 1, 0)
        row.addWidget(QLabel("Type"), 0, 1)
        from ..dialogs.setup_dialogs import ZONE_TYPES, CONSTRAINT_TYPES
        self.type = combo(ZONE_TYPES + CONSTRAINT_TYPES)
        self.type.currentIndexChanged.connect(self._type_changed)
        row.addWidget(self.type, 1, 1)
        row.addWidget(QLabel("Mesh patch type"), 0, 2)
        self.mtype = QLabel("-")
        row.addWidget(self.mtype, 1, 2)
        self.lay.addLayout(row)
        g = QGridLayout()
        for i, (txt, fn) in enumerate((("Edit...", self.edit), ("Copy...", self.copy),
                                       ("Operating Conditions...", self.mw.dlg_operating),
                                       ("Display Mesh...", self.mw.dlg_mesh_display))):
            b = QPushButton(txt)
            b.clicked.connect(lambda *_, f=fn: f())
            g.addWidget(b, i // 2, i % 2)
        self.lay.addLayout(g)
        self.hl = QCheckBox("Highlight Zone")
        self.hl.setChecked(True)
        self.hl.toggled.connect(self._sel)
        self.lay.addWidget(self.hl)

    def load(self):
        self.load_list()

    def load_list(self, *_):
        sel = self.current_names()
        self.tree.blockSignals(True)
        self.tree.clear()
        t = self.filter.text().lower()
        for b in self.m.boundaries:
            if t and t not in b.name.lower() and t not in b.zone_type:
                continue
            shadow = cht.shadow(self.m, self.mw.mesh_info, b) if b.is_interface else None
            it = QTreeWidgetItem([b.name, b.zone_type])
            if b.region:
                it.setToolTip(0, f"Adjacent cell zone: {b.region}"
                              + (f"\nShadow face zone: {shadow.name}" if shadow else ""))
            ico = {"wall": "wall", "symmetry": "symmetry", "pressure-outlet": "outlet"}.get(
                b.zone_type, "inlet" if b.is_inlet else "boundary")
            it.setIcon(0, icon(ico))
            self.tree.addTopLevelItem(it)
            if b.name in sel:
                it.setSelected(True)
        self.tree.blockSignals(False)
        if not self.tree.selectedItems() and self.tree.topLevelItemCount():
            self.tree.topLevelItem(0).setSelected(True)
        self._sel()

    def current_names(self) -> list[str]:
        return [it.text(0) for it in self.tree.selectedItems()]

    def select(self, name: str):
        for i in range(self.tree.topLevelItemCount()):
            it = self.tree.topLevelItem(i)
            it.setSelected(it.text(0) == name)
            if it.text(0) == name:
                self.tree.scrollToItem(it)

    def _sel(self):
        names = self.current_names()
        b = self.m.boundary(names[0]) if names else None
        self.type.blockSignals(True)
        if b:
            set_combo(self.type, b.zone_type)
            constraint = b.mesh_type in ("empty", "cyclic", "cyclicAMI", "wedge", "processor")
            self.type.setEnabled(not constraint and not b.is_interface
                                 and not self._in_solid(b))
            self.mtype.setText(b.mesh_type)
        self.type.blockSignals(False)
        self.mw.highlight_zones(set(names) if self.hl.isChecked() else set())

    def _in_solid(self, b) -> bool:
        return any(z.is_solid and z.region == b.region for z in self.m.mesh_regions)

    def _type_changed(self):
        new = self.type.currentData()
        if new == "cyclic":
            names = self.current_names()
            if names:
                self.mw.edit_cyclic(names[0])
            self.load_list()
            return
        changed = False
        for n in self.current_names():
            b = self.m.boundary(n)
            if b and (b.is_interface or self._in_solid(b)):
                continue
            if b and b.zone_type != new and new not in ("empty", "cyclic", "wedge", "constraint"):
                b.zone_type = new
                changed = True
        if changed:
            self.mw.set_dirty()
            self.mw.refresh_all(keep_page=True)

    def edit(self):
        names = self.current_names()
        if names:
            self.mw.edit_boundary(names[0])

    def copy(self):
        names = self.current_names()
        if not names:
            return
        src = self.m.boundary(names[0])
        others = [b.name for b in self.m.boundaries if b.name != src.name and
                  b.zone_type == src.zone_type and b.is_interface == src.is_interface and
                  self._in_solid(b) == self._in_solid(src)]
        if not others:
            QMessageBox.information(self, "Copy Conditions",
                                    "No other zones of the same type to copy to.")
            return
        from ..dialogs.results_dialogs import SurfaceList
        from ..widgets import FluentDialog
        dlg = FluentDialog("Copy Conditions", self, buttons=("Copy", "Close"))
        dlg.body.addWidget(QLabel(f"From zone: <b>{src.name}</b>"))
        lst = SurfaceList(others, title="To Boundary Zones")
        dlg.body.addWidget(lst)
        dlg.btns["Copy"].clicked.connect(dlg.accept)
        if dlg.exec():
            import copy as _c
            for n in lst.selected():
                tgt = self.m.boundary(n)
                new = _c.deepcopy(src)
                new.name = tgt.name
                new.mesh_type = tgt.mesh_type
                new.region, new.patch = tgt.region, tgt.patch
                idx = self.m.boundaries.index(tgt)
                self.m.boundaries[idx] = new
                self.mw._wall_edited(new)
            self.mw.set_dirty()
            self.mw.console.write(f"Copied boundary conditions of {src.name} to "
                                  f"{', '.join(lst.selected())}")


class ReferencePage(TaskPage):
    title = "Reference Values"

    def build(self):
        lab = QLabel("Reference values are only used for coefficient reports. Force reports in "
                     "this version are given in Newtons (forces function object), so no "
                     "reference values are required.")
        lab.setWordWrap(True)
        self.lay.addWidget(lab)
