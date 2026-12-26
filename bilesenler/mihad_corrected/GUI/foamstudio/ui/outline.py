"""Outline View (tree) - Setup / Solution / Results like MSH."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QTreeWidget, QTreeWidgetItem, QWidget, QVBoxLayout, QLineEdit

from .icons import icon
from .widgets import PanelHeader

BC_GROUPS = [("Inlet", ("velocity-inlet", "mass-flow-inlet", "pressure-inlet"), "inlet"),
             ("Outlet", ("pressure-outlet",), "outlet"),
             ("Wall", ("wall",), "wall"),
             ("Symmetry", ("symmetry",), "symmetry"),
             ("Internal / Constraint", ("empty", "cyclic", "wedge", "constraint"), "boundary")]


class OutlineView(QWidget):
    activated = Signal(str)        # page key (single click)
    edit_requested = Signal(str)   # double click

    def __init__(self, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.addWidget(PanelHeader("Outline View"))
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Filter Text")
        self.filter.textChanged.connect(self._apply_filter)
        v.addWidget(self.filter)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(14)
        self.tree.itemClicked.connect(lambda it, c: self._emit(it, self.activated))
        self.tree.itemDoubleClicked.connect(lambda it, c: self._emit(it, self.edit_requested))
        v.addWidget(self.tree, 1)
        self.items: dict[str, QTreeWidgetItem] = {}
        self._build()

    def _emit(self, item, sig):
        key = item.data(0, Qt.UserRole)
        if key:
            sig.emit(key)

    def _add(self, parent, key: str, text: str, ico: str | None = None,
             expanded: bool = False) -> QTreeWidgetItem:
        it = QTreeWidgetItem([text])
        it.setData(0, Qt.UserRole, key)
        if ico:
            it.setIcon(0, icon(ico))
        if parent is None:
            self.tree.addTopLevelItem(it)
            f = it.font(0)
            f.setBold(True)
            it.setFont(0, f)
        else:
            parent.addChild(it)
        it.setExpanded(expanded)
        self.items[key] = it
        return it

    def _build(self):
        t = self.tree
        t.clear()
        self.items.clear()
        setup = self._add(None, "setup", "Setup", "general", True)
        self._add(setup, "general", "General", "general")
        models = self._add(setup, "models", "Models", "models", True)
        for key, label, ico in (("multiphase", "Multiphase (Off)", "models"),
                                ("energy", "Energy (Off)", "energy"),
                                ("viscous", "Viscous (Laminar)", "viscous"),
                                ("radiation", "Radiation (Off)", "light"),
                                ("soot", "Soot (Off)", "models"),
                                ("species", "Species (Off)", "materials"),
                                ("dpm", "Discrete Phase (Off)", "models"),
                                ("ignition", "Spark Ignition (Off)", "light"),
                                ("emissions", "Emissions (Off)", "flame")):
            self._add(models, key, label, ico)
        mats = self._add(setup, "materials", "Materials", "materials", True)
        self._add(mats, "materials-fluid", "Fluid", "materials", True)
        self._add(mats, "materials-solid", "Solid", "materials")
        self._add(setup, "cellzones", "Cell Zone Conditions", "cellzone", True)
        self._add(setup, "boundaries", "Boundary Conditions", "boundary", True)
        self._add(setup, "operating", "Operating Conditions", "gravity")
        self._add(setup, "reference", "Reference Values", "info")

        sol = self._add(None, "solution", "Solution", "run", True)
        self._add(sol, "methods", "Methods", "methods")
        self._add(sol, "controls", "Controls", "controls")
        self._add(sol, "report-defs", "Report Definitions", "report")
        mon = self._add(sol, "monitors", "Monitors", "monitor", True)
        self._add(mon, "residuals", "Residual", "residual")
        self._add(mon, "report-plots", "Report Plots", "monitor")
        self._add(sol, "initialization", "Initialization", "init")
        self._add(sol, "activities", "Calculation Activities", "save")
        self._add(sol, "run-calculation", "Run Calculation", "calc")

        res = self._add(None, "results", "Results", "contour", True)
        self._add(res, "surfaces", "Surfaces", "surface")
        gr = self._add(res, "graphics", "Graphics", "display", True)
        self._add(gr, "graphics-mesh", "Mesh", "mesh")
        self._add(gr, "graphics-contours", "Contours", "contour")
        self._add(gr, "graphics-particles", "Particles", "spray")
        self._add(gr, "graphics-vectors", "Vectors", "vector")
        self._add(gr, "graphics-pathlines", "Pathlines", "pathline")
        pl = self._add(res, "plots", "Plots", "xyplot", True)
        self._add(pl, "plots-xy", "XY Plot", "xyplot")
        self._add(pl, "plots-residuals", "Residuals", "residual")
        rp = self._add(res, "reports", "Reports", "report", True)
        self._add(rp, "reports-fluxes", "Fluxes", "flux")
        self._add(rp, "reports-forces", "Forces", "force")
        self._add(rp, "reports-surface", "Surface Integrals", "integral")
        self._add(rp, "reports-volume", "Volume Integrals", "integral")

    # ------------------------------------------------------------------ #
    def refresh(self, model, mesh_info=None):
        m = model
        e = self.items
        e["energy"].setText(0, f"Energy ({'On' if m.models.energy else 'Off'})")
        e["viscous"].setText(0, f"Viscous ({m.models.viscous.label()})")
        e["multiphase"].setText(0, "Multiphase (Volume of Fluid)" if m.models.vof_on
                                else "Multiphase (Off)")
        e["radiation"].setText(0, "Radiation (WSGG, P1)" if m.models.radiation_on
                               else "Radiation (Off)")
        e["soot"].setText(0, "Soot (Moss-Brookes)" if m.models.soot.enabled else "Soot (Off)")
        e["soot"].setHidden(not (m.models.fgm_on or m.models.soot.enabled))
        mm = m.models
        e["species"].setText(0, "Species (Partially Premixed - FGM)" if mm.fgm_on
                             else "Species (Off)")
        e["dpm"].setText(0, f"Discrete Phase ({'On' if mm.dpm.enabled else 'Off'})")
        e["ignition"].setText(0, f"Spark Ignition ({'On' if mm.ignition.enabled else 'Off'})")
        e["ignition"].setHidden(not mm.fgm_on)
        species = [name for on, name in ((mm.emissions.no, "NOx"), (mm.emissions.co, "CO")) if on]
        e["emissions"].setText(0, f"Emissions ({', '.join(species) or 'Off'})")
        e["emissions"].setHidden(not mm.fgm_on)
        dpm = e["dpm"]
        dpm.takeChildren()
        e.pop("injections", None)
        if mm.fgm_on:
            # MSH: Models > Discrete Phase > Injections > <injection>
            inj = QTreeWidgetItem(["Injections"])
            inj.setData(0, Qt.UserRole, "injections")
            inj.setIcon(0, icon("spray"))
            dpm.addChild(inj)
            e["injections"] = inj
            for j in mm.dpm.injections:
                it = QTreeWidgetItem([f"{j.name} ({j.material})"])
                it.setData(0, Qt.UserRole, f"injection:{j.name}")
                it.setIcon(0, icon("inlet"))
                inj.addChild(it)
            inj.setExpanded(True)
            dpm.setExpanded(True)
        # materials
        fl, solid = e["materials-fluid"], e["materials-solid"]
        fl.takeChildren()
        solid.takeChildren()
        for mat in m.materials:
            it = QTreeWidgetItem([mat.name])
            it.setData(0, Qt.UserRole, f"material:{mat.name}")
            it.setIcon(0, icon("materials"))
            (solid if mat.kind == "solid" else fl).addChild(it)
        fl.setExpanded(True)
        solid.setExpanded(True)
        cz = e["cellzones"]
        cz.takeChildren()
        for title, kind in (("Fluid", "fluid"), ("Solid", "solid")):
            members = [z for z in m.cell_zones if z.kind == kind]
            if not members:
                continue
            g = QTreeWidgetItem([title])
            g.setData(0, Qt.UserRole, "cellzones")
            g.setIcon(0, icon("cellzone"))
            cz.addChild(g)
            for z in members:
                text = f"{z.name} ({z.kind}, {z.material})" if z.is_solid else f"{z.name} ({z.kind})"
                it = QTreeWidgetItem([text])
                it.setData(0, Qt.UserRole, f"cellzone:{z.name}")
                it.setIcon(0, icon("cellzone"))
                g.addChild(it)
            g.setExpanded(True)
        cz.setExpanded(True)
        bc = e["boundaries"]
        bc.takeChildren()
        for title, types, ico in BC_GROUPS:
            members = [b for b in m.boundaries if b.zone_type in types]
            if not members:
                continue
            g = QTreeWidgetItem([title])
            g.setData(0, Qt.UserRole, "boundaries")
            g.setIcon(0, icon(ico))
            bc.addChild(g)
            for b in members:
                it = QTreeWidgetItem([f"{b.name} ({b.zone_type})"])
                it.setData(0, Qt.UserRole, f"bc:{b.name}")
                it.setIcon(0, icon(ico))
                g.addChild(it)
            g.setExpanded(True)
        bc.setExpanded(True)
        rd = e["report-defs"]
        rd.takeChildren()
        for r in m.reports:
            it = QTreeWidgetItem([r.name])
            it.setData(0, Qt.UserRole, f"report:{r.name}")
            it.setIcon(0, icon("report"))
            rd.addChild(it)
        rd.setExpanded(bool(m.reports))
        sf = e["surfaces"]
        sf.takeChildren()
        for s in m.surfaces:
            it = QTreeWidgetItem([f"{s.name} ({s.kind})"])
            it.setData(0, Qt.UserRole, f"surface:{s.name}")
            it.setIcon(0, icon("plane" if s.kind == "plane" else "line"))
            sf.addChild(it)
        sf.setExpanded(bool(m.surfaces))
        self._apply_filter(self.filter.text())

    def select(self, key: str):
        it = self.items.get(key)
        if it:
            self.tree.setCurrentItem(it)

    def _apply_filter(self, text: str):
        text = text.strip().lower()

        def visit(item) -> bool:
            match = not text or text in item.text(0).lower()
            child_match = False
            for i in range(item.childCount()):
                child_match |= visit(item.child(i))
            item.setHidden(not (match or child_match))
            return match or child_match

        for i in range(self.tree.topLevelItemCount()):
            visit(self.tree.topLevelItem(i))
