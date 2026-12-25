"""Results & solution dialogs: contours, vectors, pathlines, XY plot, reports, ..."""
from __future__ import annotations

import copy

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QVBoxLayout, QHBoxLayout, QGridLayout, QFormLayout, QCheckBox,
                               QLabel, QLineEdit, QComboBox, QListWidget, QListWidgetItem,
                               QPushButton, QWidget, QSpinBox, QAbstractItemView, QGroupBox,
                               QTableWidget, QTableWidgetItem, QHeaderView, QPlainTextEdit,
                               QRadioButton, QButtonGroup, QMessageBox)

from ...core.postfields import categories, quantity
from ...core.integrals import SURFACE_REPORTS, VOLUME_REPORTS, NEEDS_FIELD_S, NEEDS_FIELD_V
from ...core.model import ReportDefinition, Surface
from ..widgets import FluentDialog, NumEdit, VecEdit, combo, set_combo, with_unit, group
from ..graphics import CMAPS


class FieldSelector(QWidget):
    changed = Signal()

    def __init__(self, fields: set[str], current: str | None = None, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(3)
        self.cats = categories(fields)
        self.cat = QComboBox()
        self.qty = QComboBox()
        v.addWidget(self.cat)
        v.addWidget(self.qty)
        for c in self.cats:
            self.cat.addItem(c)
        self.cat.currentIndexChanged.connect(self._fill)
        self.qty.currentIndexChanged.connect(lambda *_: self.changed.emit())
        self._fill()
        if current:
            self.set(current)

    def _fill(self):
        self.qty.blockSignals(True)
        self.qty.clear()
        for q in self.cats.get(self.cat.currentText(), []):
            self.qty.addItem(q[2], q[1])
        self.qty.blockSignals(False)
        self.changed.emit()

    def set(self, key: str):
        q = quantity(key)
        if not q or q[0] not in self.cats:
            return
        self.cat.setCurrentText(q[0])
        i = self.qty.findData(key)
        if i >= 0:
            self.qty.setCurrentIndex(i)

    def key(self) -> str | None:
        return self.qty.currentData()

    def label(self) -> str:
        return self.qty.currentText()


class SurfaceList(QWidget):
    def __init__(self, names: list[str], selected: list[str] | None = None, title="Surfaces",
                 parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(2)
        h = QHBoxLayout()
        h.addWidget(QLabel(f"<b>{title}</b>"))
        h.addStretch(1)
        for txt, fn in (("All", self.select_all), ("None", self.select_none)):
            b = QPushButton(txt)
            b.setMaximumWidth(60)
            b.clicked.connect(fn)
            h.addWidget(b)
        v.addLayout(h)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Filter Text")
        self.filter.textChanged.connect(self._filter)
        v.addWidget(self.filter)
        self.list = QListWidget()
        self.list.setSelectionMode(QAbstractItemView.MultiSelection)
        for n in names:
            it = QListWidgetItem(n)
            self.list.addItem(it)
            if selected and n in selected:
                it.setSelected(True)
        v.addWidget(self.list, 1)

    def _filter(self, t):
        t = t.lower()
        for i in range(self.list.count()):
            it = self.list.item(i)
            it.setHidden(bool(t) and t not in it.text().lower())

    def select_all(self):
        for i in range(self.list.count()):
            if not self.list.item(i).isHidden():
                self.list.item(i).setSelected(True)

    def select_none(self):
        self.list.clearSelection()

    def selected(self) -> list[str]:
        return [self.list.item(i).text() for i in range(self.list.count())
                if self.list.item(i).isSelected()]


# ====================================================================== #
class ContoursDialog(FluentDialog):
    display = Signal(dict)

    def __init__(self, fields, surfaces, state: dict, range_fn, parent=None):
        super().__init__("Contours", parent, buttons=("Save/Display", "Compute", "Close"),
                         help_text="Contours are drawn on boundary zones, the 2D interior or "
                                   "user surfaces (Results > Surfaces). 'Node Values' uses "
                                   "values interpolated to the mesh nodes (smooth); unchecked "
                                   "shows cell values. Right-click in the graphics window to "
                                   "probe values.")
        st = state or {}
        self.range_fn = range_fn
        top = QHBoxLayout()
        self.body.addLayout(top)
        left = QVBoxLayout()
        top.addLayout(left)
        f = QFormLayout()
        self.name = QLineEdit(st.get("name", "contour-1"))
        f.addRow("Contour Name", self.name)
        left.addLayout(f)
        og = QGroupBox("Options")
        ol = QVBoxLayout(og)
        self.filled = QCheckBox("Filled")
        self.filled.setChecked(st.get("filled", True))
        self.node = QCheckBox("Node Values")
        self.node.setChecked(st.get("node_values", True))
        self.glob = QCheckBox("Global Range")
        self.glob.setChecked(st.get("global_range", True))
        self.auto = QCheckBox("Auto Range")
        self.auto.setChecked(st.get("auto_range", True))
        self.mesh = QCheckBox("Draw Mesh")
        self.mesh.setChecked(st.get("draw_mesh", False))
        self.lic = QCheckBox("Surface LIC (velocity U)")
        self.lic.setChecked(st.get("surface_lic", False) and "U" in fields)
        self.lic.setEnabled("U" in fields)
        self.lic.setToolTip("Overlay surface-projected velocity texture on filled contours. Requires U and OpenGL support.")
        self.lic.toggled.connect(self._lic_changed)
        for w in (self.filled, self.node, self.glob, self.auto, self.mesh, self.lic):
            ol.addWidget(w)
        left.addWidget(og)
        cg = QGroupBox("Coloring")
        cl = QFormLayout(cg)
        self.banded = combo([("banded", "Banded"), ("smooth", "Smooth")],
                            "banded" if st.get("banded", True) else "smooth")
        cl.addRow(self.banded)
        self.cmap = combo([(c, c) for c in CMAPS], st.get("cmap", "jet"))
        cl.addRow("Colormap", self.cmap)
        self.levels = QSpinBox()
        self.levels.setRange(2, 100)
        self.levels.setValue(st.get("levels", 20))
        cl.addRow("Levels", self.levels)
        left.addWidget(cg)
        left.addStretch(1)

        right = QVBoxLayout()
        top.addLayout(right, 1)
        right.addWidget(QLabel("<b>Contours of</b>"))
        self.field = FieldSelector(fields, st.get("key", "static-pressure"))
        right.addWidget(self.field)
        mm = QHBoxLayout()
        self.vmin = NumEdit(st.get("vmin", 0.0))
        self.vmax = NumEdit(st.get("vmax", 1.0))
        mm.addWidget(QLabel("Min"))
        mm.addWidget(self.vmin)
        mm.addWidget(QLabel("Max"))
        mm.addWidget(self.vmax)
        right.addLayout(mm)
        default_sel = st.get("surfaces") or ([s for s in surfaces if s == "interior"] or
                                             surfaces[:])
        self.surf = SurfaceList(surfaces, default_sel)
        right.addWidget(self.surf, 1)
        self.auto.toggled.connect(self._upd)
        self.btns["Save/Display"].clicked.connect(self._display)
        self.btns["Compute"].clicked.connect(self._compute)
        self._upd()
        self._lic_changed(self.lic.isChecked())
        self.resize(560, 500)

    def _upd(self):
        self.vmin.setEnabled(not self.auto.isChecked())
        self.vmax.setEnabled(not self.auto.isChecked())

    def _lic_changed(self, enabled):
        if enabled:
            self.filled.setChecked(True)
            self.mesh.setChecked(False)
        self.filled.setEnabled(not enabled)
        self.mesh.setEnabled(not enabled)

    def _compute(self):
        k = self.field.key()
        if k:
            lo, hi = self.range_fn(k)
            self.vmin.setValue(lo)
            self.vmax.setValue(hi)

    def params(self) -> dict:
        return dict(key=self.field.key(), surfaces=self.surf.selected(),
                    levels=self.levels.value(), filled=self.filled.isChecked(),
                    node_values=self.node.isChecked(), auto_range=self.auto.isChecked(),
                    vmin=self.vmin.value(), vmax=self.vmax.value(),
                    cmap=self.cmap.currentData(), global_range=self.glob.isChecked(),
                    draw_mesh=self.mesh.isChecked(), surface_lic=self.lic.isChecked(),
                    banded=self.banded.currentData() == "banded")

    def _display(self):
        p = self.params()
        if not p["surfaces"]:
            QMessageBox.warning(self, "Contours", "Select at least one surface.")
            return
        if not p["key"]:
            QMessageBox.warning(self, "Contours", "No field data available. Initialize or "
                                                  "calculate first.")
            return
        st = dict(p)
        st["name"] = self.name.text()
        self.display.emit(st)


class VectorsDialog(FluentDialog):
    display = Signal(dict)

    def __init__(self, fields, surfaces, state: dict, parent=None):
        super().__init__("Vectors", parent, buttons=("Save/Display", "Close"))
        st = state or {}
        top = QHBoxLayout()
        self.body.addLayout(top)
        left = QFormLayout()
        lw = QWidget()
        lw.setLayout(left)
        top.addWidget(lw)
        left.addRow("Vectors of", QLabel("Velocity"))
        self.scale = NumEdit(st.get("scale", 1.0))
        left.addRow("Scale", self.scale)
        self.skip = QSpinBox()
        self.skip.setRange(0, 1000)
        self.skip.setValue(st.get("skip", 0))
        left.addRow("Skip", self.skip)
        self.cmap = combo([(c, c) for c in CMAPS], st.get("cmap", "jet"))
        left.addRow("Colormap", self.cmap)
        self.levels = QSpinBox()
        self.levels.setRange(2, 100)
        self.levels.setValue(st.get("levels", 20))
        left.addRow("Levels", self.levels)
        right = QVBoxLayout()
        top.addLayout(right, 1)
        right.addWidget(QLabel("<b>Color by</b>"))
        self.field = FieldSelector(fields, st.get("color_key", "velocity-magnitude"))
        right.addWidget(self.field)
        sel = st.get("surfaces") or [s for s in surfaces if s == "interior"]
        self.surf = SurfaceList(surfaces, sel)
        right.addWidget(self.surf, 1)
        self.btns["Save/Display"].clicked.connect(self._display)
        self.resize(540, 420)

    def _display(self):
        p = dict(surfaces=self.surf.selected(), scale=self.scale.value(),
                 skip=self.skip.value(), color_key=self.field.key() or "velocity-magnitude",
                 cmap=self.cmap.currentData(), levels=self.levels.value())
        if not p["surfaces"]:
            QMessageBox.warning(self, "Vectors", "Select at least one surface.")
            return
        self.display.emit(p)


class PathlinesDialog(FluentDialog):
    display = Signal(dict)

    def __init__(self, fields, surfaces, state: dict, parent=None):
        super().__init__("Pathlines", parent, buttons=("Save/Display", "Close"),
                         help_text="Streamlines of the (steady) velocity field traced from the "
                                   "release surfaces (VTK stream tracer).")
        st = state or {}
        top = QHBoxLayout()
        self.body.addLayout(top)
        left = QFormLayout()
        lw = QWidget()
        lw.setLayout(left)
        top.addWidget(lw)
        self.npts = QSpinBox()
        self.npts.setRange(1, 20000)
        self.npts.setValue(st.get("n_points", 150))
        left.addRow("Number of Pathlines", self.npts)
        self.steps = QSpinBox()
        self.steps.setRange(10, 100000)
        self.steps.setValue(st.get("max_steps", 2000))
        left.addRow("Steps", self.steps)
        self.width = NumEdit(st.get("line_width", 2.0))
        left.addRow("Line Width", self.width)
        self.cmap = combo([(c, c) for c in CMAPS], st.get("cmap", "jet"))
        left.addRow("Colormap", self.cmap)
        right = QVBoxLayout()
        top.addLayout(right, 1)
        right.addWidget(QLabel("<b>Color by</b>"))
        self.field = FieldSelector(fields, st.get("color_key", "velocity-magnitude"))
        right.addWidget(self.field)
        inl = [s for s in surfaces if "inlet" in s.lower()]
        self.surf = SurfaceList(surfaces, st.get("release") or inl, title="Release from Surfaces")
        right.addWidget(self.surf, 1)
        self.btns["Save/Display"].clicked.connect(self._display)
        self.resize(540, 420)

    def _display(self):
        p = dict(release=self.surf.selected(), n_points=self.npts.value(),
                 color_key=self.field.key() or "velocity-magnitude",
                 cmap=self.cmap.currentData(), max_steps=self.steps.value(),
                 line_width=self.width.value())
        if not p["release"]:
            QMessageBox.warning(self, "Pathlines", "Select at least one release surface.")
            return
        self.display.emit(p)


class MeshDisplayDialog(FluentDialog):
    display = Signal(dict)

    def __init__(self, surfaces, state: dict, parent=None):
        super().__init__("Mesh Display", parent, buttons=("Display", "Close"))
        st = state or {}
        h = QHBoxLayout()
        self.body.addLayout(h)
        og = QGroupBox("Options")
        ol = QVBoxLayout(og)
        self.edges = QCheckBox("Edges")
        self.edges.setChecked(st.get("edges", True))
        self.faces = QCheckBox("Faces")
        self.faces.setChecked(st.get("faces", True))
        ol.addWidget(self.edges)
        ol.addWidget(self.faces)
        ol.addStretch(1)
        h.addWidget(og)
        self.surf = SurfaceList(surfaces, st.get("surfaces") or surfaces)
        h.addWidget(self.surf, 1)
        self.btns["Display"].clicked.connect(
            lambda: self.display.emit(dict(surfaces=self.surf.selected(),
                                           edges=self.edges.isChecked(),
                                           faces=self.faces.isChecked())))
        self.resize(420, 380)


class XYPlotDialog(FluentDialog):
    plot = Signal(dict)

    def __init__(self, fields, surfaces, state: dict, parent=None):
        super().__init__("Solution XY Plot", parent, buttons=("Plot", "Write...", "Close"),
                         help_text="Plots a quantity against position along a direction (or "
                                   "against curve length for line surfaces) on the selected "
                                   "surfaces - e.g. wall temperature along x.")
        st = state or {}
        top = QHBoxLayout()
        self.body.addLayout(top)
        left = QVBoxLayout()
        top.addLayout(left)
        og = QGroupBox("Options")
        ol = QVBoxLayout(og)
        self.node = QCheckBox("Node Values")
        self.node.setChecked(st.get("node_values", False))
        self.posx = QCheckBox("Position on X Axis")
        self.posx.setChecked(True)
        self.posx.setEnabled(False)
        ol.addWidget(self.node)
        ol.addWidget(self.posx)
        left.addWidget(og)
        dg = group("Plot Direction")
        self.dir = VecEdit(st.get("direction", (1, 0, 0)))
        dg.layout().addRow(self.dir)
        self.xfun = combo([("direction", "Direction Vector"), ("length", "Curve Length")],
                          st.get("x_function", "direction"))
        dg.layout().addRow("X Axis Function", self.xfun)
        left.addWidget(dg)
        left.addStretch(1)
        right = QVBoxLayout()
        top.addLayout(right, 1)
        right.addWidget(QLabel("<b>Y Axis Function</b>"))
        self.field = FieldSelector(fields, st.get("key", "static-pressure"))
        right.addWidget(self.field)
        self.surf = SurfaceList(surfaces, st.get("surfaces"))
        right.addWidget(self.surf, 1)
        self.btns["Plot"].clicked.connect(lambda: self._emit(False))
        self.btns["Write..."].clicked.connect(lambda: self._emit(True))
        self.resize(560, 440)

    def _emit(self, write):
        p = dict(key=self.field.key(), surfaces=self.surf.selected(),
                 direction=self.dir.value(), x_function=self.xfun.currentData(),
                 node_values=self.node.isChecked(), write=write)
        if not p["surfaces"] or not p["key"]:
            QMessageBox.warning(self, "XY Plot", "Select a quantity and at least one surface.")
            return
        self.plot.emit(p)


class SurfaceDialog(FluentDialog):
    def __init__(self, kind: str, bounds, existing: list[str], parent=None):
        title = {"plane": "Plane Surface", "line": "Line/Rake Surface",
                 "point": "Point Surface"}[kind]
        super().__init__(title, parent, buttons=("Create", "Close"))
        self.kind = kind
        self.existing = existing
        c = [0.0, 0.0, 0.0]
        if bounds:
            c = [0.5 * (bounds[0] + bounds[1]), 0.5 * (bounds[2] + bounds[3]),
                 0.5 * (bounds[4] + bounds[5])]
        f = QFormLayout()
        self.body.addLayout(f)
        i = 1
        while f"{kind}-{i}" in existing:
            i += 1
        self.name = QLineEdit(f"{kind}-{i}")
        f.addRow("New Surface Name", self.name)
        if kind == "plane":
            f.addRow("Method", QLabel("Point and Normal"))
            self.p = VecEdit(c)
            f.addRow("Point [m]", self.p)
            self.n = VecEdit((0, 0, 1) if not bounds or (bounds[5] - bounds[4]) >
                             1e-9 else (1, 0, 0))
            f.addRow("Normal", self.n)
            if bounds:
                f.addRow("", QLabel(f"Domain: x [{bounds[0]:.4g}, {bounds[1]:.4g}]  "
                                    f"y [{bounds[2]:.4g}, {bounds[3]:.4g}]  "
                                    f"z [{bounds[4]:.4g}, {bounds[5]:.4g}]"))
        elif kind == "line":
            p0 = [bounds[0], c[1], c[2]] if bounds else [0, 0, 0]
            p1 = [bounds[1], c[1], c[2]] if bounds else [1, 0, 0]
            self.p = VecEdit(p0)
            self.p2 = VecEdit(p1)
            f.addRow("End Point 1 [m]", self.p)
            f.addRow("End Point 2 [m]", self.p2)
            self.res = QSpinBox()
            self.res.setRange(2, 100000)
            self.res.setValue(200)
            f.addRow("Number of Points", self.res)
        else:
            self.p = VecEdit(c)
            f.addRow("Coordinates [m]", self.p)
        self.btns["Create"].clicked.connect(self._ok)

    def _ok(self):
        if self.name.text().strip() in self.existing:
            QMessageBox.warning(self, "Surface", "A surface with this name already exists.")
            return
        self.accept()

    def result(self) -> Surface:
        s = Surface(self.name.text().strip(), self.kind, point=self.p.value())
        if self.kind == "plane":
            s.normal = self.n.value()
        elif self.kind == "line":
            s.point2 = self.p2.value()
            s.resolution = self.res.value()
        return s


class IntegralsDialog(FluentDialog):
    compute = Signal(dict)

    def __init__(self, volume: bool, fields, names: list[str], parent=None):
        super().__init__("Volume Integrals" if volume else "Surface Integrals", parent,
                         buttons=("Compute", "Close"),
                         help_text="Values are computed from the data currently loaded in the "
                                   "graphics window (latest time by default) and printed to "
                                   "the console in MSH format.")
        self.volume = volume
        h = QHBoxLayout()
        self.body.addLayout(h)
        left = QVBoxLayout()
        h.addLayout(left)
        left.addWidget(QLabel("<b>Report Type</b>"))
        self.rtype = combo(VOLUME_REPORTS if volume else SURFACE_REPORTS,
                           "volume-average" if volume else "area-weighted-average")
        left.addWidget(self.rtype)
        left.addWidget(QLabel("<b>Field Variable</b>"))
        self.field = FieldSelector(fields, "temperature" if "T" in fields else "static-pressure")
        left.addWidget(self.field)
        self.result = QPlainTextEdit()
        self.result.setReadOnly(True)
        self.result.setStyleSheet("font-family: Consolas, 'DejaVu Sans Mono', monospace;")
        left.addWidget(self.result, 1)
        self.surf = SurfaceList(names, names if volume else None,
                                title="Cell Zones" if volume else "Surfaces")
        h.addWidget(self.surf, 1)
        self.rtype.currentIndexChanged.connect(self._upd)
        self.btns["Compute"].clicked.connect(self._go)
        self._upd()
        self.resize(640, 420)

    def _upd(self):
        need = NEEDS_FIELD_V if self.volume else NEEDS_FIELD_S
        self.field.setEnabled(self.rtype.currentData() in need)

    def _go(self):
        sel = self.surf.selected()
        if not sel:
            QMessageBox.warning(self, self.windowTitle(), "Select at least one item.")
            return
        self.compute.emit(dict(report=self.rtype.currentData(), label=self.rtype.currentText(),
                               key=self.field.key(), qlabel=self.field.label(), surfaces=sel))

    def show_result(self, text: str):
        self.result.setPlainText(text)


class FluxesDialog(FluentDialog):
    compute = Signal(dict)

    def __init__(self, names: list[str], energy: bool, parent=None):
        super().__init__("Flux Reports", parent, buttons=("Compute", "Close"))
        h = QHBoxLayout()
        self.body.addLayout(h)
        left = QVBoxLayout()
        h.addLayout(left)
        og = QGroupBox("Options")
        ol = QVBoxLayout(og)
        self.grp = QButtonGroup(self)
        self.opts = {}
        for key, label, en in (("mass-flow-rate", "Mass Flow Rate", True),
                               ("heat-transfer", "Total Heat Transfer Rate", energy)):
            r = QRadioButton(label)
            r.setEnabled(en)
            self.grp.addButton(r)
            ol.addWidget(r)
            self.opts[key] = r
        self.opts["mass-flow-rate"].setChecked(True)
        left.addWidget(og)
        self.result = QPlainTextEdit()
        self.result.setReadOnly(True)
        self.result.setStyleSheet("font-family: Consolas, 'DejaVu Sans Mono', monospace;")
        left.addWidget(self.result, 1)
        self.surf = SurfaceList(names, names, title="Boundaries")
        h.addWidget(self.surf, 1)
        self.btns["Compute"].clicked.connect(self._go)
        self.resize(620, 400)

    def _go(self):
        opt = next(k for k, r in self.opts.items() if r.isChecked())
        self.compute.emit(dict(option=opt, surfaces=self.surf.selected()))

    def show_result(self, text):
        self.result.setPlainText(text)


class ForcesDialog(FluentDialog):
    compute = Signal(dict)

    def __init__(self, walls: list[str], parent=None):
        super().__init__("Force Reports", parent, buttons=("Compute", "Close"),
                         help_text="Pressure force = sum(p_static * n * A) on the selected walls "
                                   "(n = outward normal of the fluid domain). Viscous forces "
                                   "need a Force report definition (forces function object) "
                                   "and are printed during the run.")
        h = QHBoxLayout()
        self.body.addLayout(h)
        left = QVBoxLayout()
        h.addLayout(left)
        g = group("Force Vector")
        self.dir = VecEdit((1, 0, 0))
        g.layout().addRow(self.dir)
        left.addWidget(g)
        self.result = QPlainTextEdit()
        self.result.setReadOnly(True)
        self.result.setStyleSheet("font-family: Consolas, 'DejaVu Sans Mono', monospace;")
        left.addWidget(self.result, 1)
        self.surf = SurfaceList(walls, walls, title="Wall Zones")
        h.addWidget(self.surf, 1)
        self.btns["Compute"].clicked.connect(
            lambda: self.compute.emit(dict(direction=self.dir.value(),
                                           surfaces=self.surf.selected())))
        self.resize(600, 380)

    def show_result(self, text):
        self.result.setPlainText(text)


# ====================================================================== #
# Solution: report definitions, residual monitor, patch
# ====================================================================== #
SURF_DEF_OPS = [("area-weighted-average", "Area-Weighted Average"),
                ("mass-weighted-average", "Mass-Weighted Average"),
                ("mass-flow-rate", "Mass Flow Rate"), ("integral", "Integral"),
                ("max", "Facet Maximum"), ("min", "Facet Minimum"),
                ("uniformity-index", "Uniformity Index - Area Weighted")]
VOL_DEF_OPS = [("volume-average", "Volume-Average"), ("volume-integral", "Volume Integral"),
               ("mass-weighted-average", "Mass-Weighted Average"), ("max", "Maximum"),
               ("min", "Minimum")]
DEF_FIELDS = [("p", "Static Pressure (MiHAD CFD p)"), ("T", "Static Temperature"),
              ("U", "Velocity"), ("k", "Turbulent Kinetic Energy"),
              ("epsilon", "Turbulent Dissipation Rate"), ("omega", "Specific Dissipation Rate"),
              ("nut", "Turbulent Viscosity (nut)"), ("rho", "Density"), ("p_rgh", "p_rgh"),
              ("alpha.liquid", "Volume Fraction (liquid, VOF)"),
              ("wallHeatFlux", "Wall Heat Flux")]


class ReportDefDialog(FluentDialog):
    def __init__(self, rep: ReportDefinition, surfaces: list[str], walls: list[str],
                 existing: list[str], parent=None, zones: list[str] = ()):
        title = {"surface": "Surface Report Definition", "volume": "Volume Report Definition",
                 "force": "Force Report Definition"}[rep.kind]
        super().__init__(title, parent,
                         help_text="Surface reports -> surfaceFieldValue, volume reports -> "
                                   "volFieldValue, force reports -> forces function objects in "
                                   "system/controlDict. Values are plotted live in a Report "
                                   "Plot window and printed in the solver log. For the "
                                   "incompressible solvers 'p' is kinematic (p/rho) and the "
                                   "mass flow rate is converted to kg/s by FoamStudio.")
        self.rep = copy.deepcopy(rep)
        self.existing = existing
        h = QHBoxLayout()
        self.body.addLayout(h)
        left = QFormLayout()
        lw = QWidget()
        lw.setLayout(left)
        h.addWidget(lw)
        self.name = QLineEdit(rep.name)
        left.addRow("Name", self.name)
        if rep.kind == "force":
            self.dir = VecEdit(rep.direction)
            left.addRow("Force Vector", self.dir)
            names = walls
        else:
            ops = VOL_DEF_OPS if rep.kind == "volume" else SURF_DEF_OPS
            self.op = combo(ops, rep.operation)
            left.addRow("Report Type", self.op)
            self.fld = combo(DEF_FIELDS, rep.quantity)
            left.addRow("Field Variable", self.fld)
            self.op.currentIndexChanged.connect(self._upd)
            names = surfaces
        cg = QGroupBox("Create")
        cl = QVBoxLayout(cg)
        self.plot = QCheckBox("Report Plot")
        self.plot.setChecked(rep.plot)
        self.prn = QCheckBox("Print to Console")
        self.prn.setChecked(rep.print_console)
        cl.addWidget(QLabel("Report File (postProcessing/)"))
        cl.addWidget(self.plot)
        cl.addWidget(self.prn)
        left.addRow(cg)
        if rep.kind != "volume":
            self.surf = SurfaceList(names, rep.surfaces,
                                    title="Wall Zones" if rep.kind == "force" else "Surfaces")
            h.addWidget(self.surf, 1)
        else:
            self.surf = None
        self.zone = None
        if rep.kind == "volume" and zones:       # one mesh per region: a report covers one of them
            self.zone = combo([(z, z) for z in zones], rep.region or zones[0])
            left.addRow("Cell Zone", self.zone)
        self.btns["OK"].clicked.disconnect()
        self.btns["OK"].clicked.connect(self._ok)
        self._upd()
        self.resize(600, 380)

    def _upd(self):
        if hasattr(self, "op"):
            self.fld.setEnabled(self.op.currentData() != "mass-flow-rate")

    def _ok(self):
        nm = self.name.text().strip()
        if not nm or nm in self.existing:
            QMessageBox.warning(self, "Report Definition", "Enter a unique name.")
            return
        if self.surf is not None and not self.surf.selected():
            QMessageBox.warning(self, "Report Definition", "Select at least one zone.")
            return
        self.accept()

    def result(self) -> ReportDefinition:
        r = self.rep
        r.name = self.name.text().strip()
        if r.kind == "force":
            r.direction = self.dir.value()
            r.operation = "force"
        else:
            r.operation = self.op.currentData()
            r.quantity = "phi" if r.operation == "mass-flow-rate" else self.fld.currentData()
        r.surfaces = self.surf.selected() if self.surf else []
        r.region = self.zone.currentData() if self.zone else ""
        r.plot = self.plot.isChecked()
        r.print_console = self.prn.isChecked()
        return r


class ResidualDialog(FluentDialog):
    def __init__(self, mon, equations: list[str], parent=None):
        super().__init__("Residual Monitors", parent,
                         help_text="MiHAD CFD reports the initial residual of each linear solve "
                                   "(normalised); MiHAD CFD plots the first one of every "
                                   "iteration. With 'Check Convergence' the absolute criteria "
                                   "are written as SIMPLE/PIMPLE residualControl and the solver "
                                   "stops when all are met (continuity = p or p_rgh, velocity = "
                                   "max of the components). With fgmEWT, epsilon is left out "
                                   "of the check (its residual has a constant floor). "
                                   "'Average after convergence' keeps a steady run going for N "
                                   "more iterations and averages the fields over them.")
        self.mon = copy.deepcopy(mon)
        h = QHBoxLayout()
        self.body.addLayout(h)
        og = QGroupBox("Options")
        ol = QVBoxLayout(og)
        self.prn = QCheckBox("Print to Console")
        self.prn.setChecked(mon.print_console)
        self.plot = QCheckBox("Plot")
        self.plot.setChecked(mon.plot)
        ol.addWidget(self.prn)
        ol.addWidget(self.plot)
        ol.addStretch(1)
        h.addWidget(og)
        eg = QGroupBox("Equations")
        el = QGridLayout(eg)
        el.addWidget(QLabel("<b>Residual</b>"), 0, 0)
        el.addWidget(QLabel("<b>Check Convergence</b>"), 0, 1)
        el.addWidget(QLabel("<b>Absolute Criteria</b>"), 0, 2)
        self.rows = {}
        self.check = QCheckBox()
        for i, eq in enumerate(equations, start=1):
            el.addWidget(QLabel(eq), i, 0)
            cb = QCheckBox()
            cb.setChecked(mon.check_convergence)
            el.addWidget(cb, i, 1, Qt.AlignCenter)
            e = NumEdit(mon.criteria.get(eq, 1e-3), width=90)
            el.addWidget(e, i, 2)
            self.rows[eq] = (cb, e)
        h.addWidget(eg, 1)
        cg = group("Convergence Criterion")
        self.crit = combo([("absolute", "absolute"), ("none", "none")],
                          "absolute" if mon.check_convergence else "none")
        cg.layout().addRow(self.crit)
        self.avg_it = QSpinBox()
        self.avg_it.setRange(0, 100000)
        self.avg_it.setSingleStep(50)
        self.avg_it.setValue(int(getattr(mon, "average_iterations", 0)))
        self.avg_it.setToolTip("0: stop as soon as all criteria are met. N > 0: continue N more "
                               "iterations after that, average U, p, phi (T, rho) over them "
                               "and stop (steady cases).")
        cg.layout().addRow("Average after convergence [iterations]", self.avg_it)
        self.body.addWidget(cg)

    def result(self):
        m = self.mon
        m.average_iterations = self.avg_it.value()
        m.print_console = self.prn.isChecked()
        m.plot = self.plot.isChecked()
        any_check = any(cb.isChecked() for cb, _ in self.rows.values())
        m.check_convergence = self.crit.currentData() == "absolute" and any_check
        for eq, (cb, e) in self.rows.items():
            m.criteria[eq] = e.value() if cb.isChecked() else 1e-30
        return m


class PatchDialog(FluentDialog):
    def __init__(self, fields: list[tuple[str, str]], bounds, parent=None,
                 zones: list[str] = ()):
        super().__init__("Patch", parent, buttons=("Patch", "Close"),
                         help_text="Writes system/setFieldsDict and runs setFields on the "
                                   "current solution (like MSH 'Patch' with a region "
                                   "register). Pressure values are gauge [Pa].")
        h = QHBoxLayout()
        self.body.addLayout(h)
        left = QVBoxLayout()
        h.addLayout(left)
        self.zone = combo([(z, z) for z in zones], zones[0]) if zones else None
        if self.zone:
            left.addWidget(QLabel("<b>Zone</b>"))
            left.addWidget(self.zone)
        left.addWidget(QLabel("<b>Variable</b>"))
        self.var = QListWidget()
        for k, lab in fields:
            it = QListWidgetItem(lab)
            it.setData(Qt.UserRole, k)
            self.var.addItem(it)
        self.var.setCurrentRow(0)
        left.addWidget(self.var)
        f = QFormLayout()
        self.val = NumEdit(0.0)
        f.addRow("Value", self.val)
        self.vval = VecEdit((0, 0, 0))
        f.addRow("Velocity (if U)", self.vval)
        left.addLayout(f)
        right = QVBoxLayout()
        h.addLayout(right, 1)
        right.addWidget(QLabel("<b>Registers to Patch (region)</b>"))
        self.shape = combo([("box", "Hexahedron (box)"), ("sphere", "Sphere"),
                            ("cylinder", "Cylinder")], "box")
        right.addWidget(self.shape)
        g = QFormLayout()
        b = bounds or (0, 1, 0, 1, 0, 1)
        self.bmin = VecEdit((b[0], b[2], b[4]))
        self.bmax = VecEdit((0.5 * (b[0] + b[1]), b[3], b[5]))
        g.addRow("Box min", self.bmin)
        g.addRow("Box max", self.bmax)
        c = (0.5 * (b[0] + b[1]), 0.5 * (b[2] + b[3]), 0.5 * (b[4] + b[5]))
        self.centre = VecEdit(c)
        g.addRow("Centre / Axis point 1", self.centre)
        self.p2 = VecEdit((c[0], c[1], b[5]))
        g.addRow("Axis point 2", self.p2)
        self.rad = NumEdit(0.25 * max(b[1] - b[0], b[3] - b[2]))
        g.addRow("Radius", self.rad)
        right.addLayout(g)
        self.btns["Patch"].clicked.connect(self.accept)

    def region(self) -> dict:
        it = self.var.currentItem()
        fld = it.data(Qt.UserRole) if it else "T"
        r = {"field": fld, "value": self.vval.value() if fld == "U" else self.val.value(),
             "shape": self.shape.currentData(), "min": self.bmin.value(),
             "max": self.bmax.value(), "centre": self.centre.value(),
             "p1": self.centre.value(), "p2": self.p2.value(), "radius": self.rad.value()}
        if self.zone:
            r["zone"] = self.zone.currentData()
        return r


class ParticlesDialog(FluentDialog):
    display = Signal(dict)

    def __init__(self, clouds, state=None, parent=None):
        super().__init__("Particle Display", parent, buttons=("Display", "Close"))
        from ..particle_display import PARTICLE_FIELDS
        state = state or {}
        self.enabled = QCheckBox("Show particles")
        self.enabled.setChecked(state.get("enabled", True))
        self.body.addWidget(self.enabled)
        self.overlay = QCheckBox("Overlay on current contours / graphics")
        self.overlay.setChecked(state.get("overlay", True))
        self.body.addWidget(self.overlay)
        form = QFormLayout()
        self.body.addLayout(form)
        self.cloud = QComboBox();self.cloud.addItems(["All clouds"] + list(clouds))
        self.cloud.setCurrentText(state.get("cloud", "All clouds"))
        form.addRow("Cloud", self.cloud)
        self.color = QComboBox();self.color.addItem("Solid color")
        fields = set.intersection(*(set(c.point_data.keys()) for c in clouds.values())) if clouds else set()
        self.color.addItems([label for label, field in PARTICLE_FIELDS.items() if field in fields])
        self.color.setCurrentText(state.get("color", "Solid color"))
        form.addRow("Color by", self.color)
        self.size = QSpinBox();self.size.setRange(1,50);self.size.setValue(state.get("size",6))
        form.addRow("Point size [pixels]", self.size)
        self.stride = QSpinBox();self.stride.setRange(1,1000000);self.stride.setValue(state.get("stride",1))
        form.addRow("Show every Nth parcel", self.stride)
        self.body.addWidget(QLabel("One point represents a computational parcel, not one physical droplet.\n"
                                  "Choose a contour slice to see particles inside the chamber."))
        if not clouds:
            self.body.addWidget(QLabel("No particle positions were written at the selected result time."))
        self.btns["Display"].clicked.connect(lambda: self.display.emit(self.params()))

    def params(self):
        return dict(enabled=self.enabled.isChecked(), overlay=self.overlay.isChecked(),
                    cloud=self.cloud.currentText(), color=self.color.currentText(),
                    size=self.size.value(), stride=self.stride.value())
