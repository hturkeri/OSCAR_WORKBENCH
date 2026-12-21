"""Patch (MSH Solution Initialization > Patch) with named regions (MSH Adapt > Region).

RegionDialog defines named cell registers (box, sphere, cylinder; sphere and cylinder with an inner
radius for shells and annuli). PatchDialog lists them, keeps one patch value per variable (the
variables that have a value are shown green) and patches every value into the selected registers.
"""
from __future__ import annotations

import copy

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont
from PySide6.QtWidgets import (QAbstractItemView, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMessageBox, QPushButton, QSpinBox,
                               QStackedWidget, QVBoxLayout, QWidget)

from ...core.model import PatchRegion
from ..widgets import FluentDialog, NumEdit, VecEdit, combo, set_combo

SHAPES = [("box", "Hexahedron (box)"), ("sphere", "Sphere"), ("cylinder", "Cylinder")]
GREEN = QColor("#1b7f3b")


def region_summary(r: PatchRegion) -> str:
    def v(p):
        return "(" + ", ".join(f"{x:g}" for x in p) + ")"
    if r.shape == "box":
        return f"box {v(r.min)} - {v(r.max)}"
    inner = f", inner {r.inner_radius:g}" if r.inner_radius > 0 else ""
    if r.shape == "sphere":
        return f"sphere centre {v(r.centre)}, radius {r.radius:g}{inner}"
    return f"cylinder {v(r.p1)} - {v(r.p2)}, radius {r.radius:g}{inner}"


class RegionDialog(FluentDialog):
    """Create, modify and delete named regions (registers) for Patch."""

    def __init__(self, regions: list[PatchRegion], bounds=None, parent=None):
        super().__init__("Region", parent, buttons=("OK", "Cancel"),
                         help_text="Named cell registers for Patch. Cells whose centres lie inside the "
                                   "shape are selected. A sphere or cylinder with an inner radius selects "
                                   "a shell or an annulus (e.g. the flame tube between two liners).")
        self.regions = copy.deepcopy(list(regions))
        b = bounds or (0, 1, 0, 1, 0, 1)
        self._bounds = b
        h = QHBoxLayout()
        self.body.addLayout(h)
        left = QVBoxLayout()
        h.addLayout(left)
        left.addWidget(QLabel("<b>Regions</b>"))
        self.list = QListWidget()
        self.list.setMinimumWidth(180)
        left.addWidget(self.list, 1)
        right = QVBoxLayout()
        h.addLayout(right, 1)
        f = QFormLayout()
        self.name = QLineEdit()
        f.addRow("Name", self.name)
        self.shape = combo(SHAPES, "box")
        f.addRow("Shape", self.shape)
        right.addLayout(f)
        self.stack = QStackedWidget()
        right.addWidget(self.stack)
        c = (0.5 * (b[0] + b[1]), 0.5 * (b[2] + b[3]), 0.5 * (b[4] + b[5]))
        # box
        w = QWidget(); g = QFormLayout(w)
        self.bmin = VecEdit((b[0], b[2], b[4])); g.addRow("Min [m]", self.bmin)
        self.bmax = VecEdit((b[1], b[3], b[5])); g.addRow("Max [m]", self.bmax)
        self.stack.addWidget(w)
        # sphere
        w = QWidget(); g = QFormLayout(w)
        self.centre = VecEdit(c); g.addRow("Centre [m]", self.centre)
        self.s_rad = NumEdit(0.25 * max(b[1] - b[0], b[3] - b[2])); g.addRow("Radius [m]", self.s_rad)
        self.s_inner = NumEdit(0.0, minimum=0.0); g.addRow("Inner Radius [m]", self.s_inner)
        self.stack.addWidget(w)
        # cylinder: axis direction, length range along it, radii (axis through the origin by default)
        w = QWidget(); g = QFormLayout(w)
        self.c_axis = combo([("x", "X"), ("y", "Y"), ("z", "Z"), ("custom", "Custom (two points)")], "x")
        g.addRow("Axis", self.c_axis)
        self.c_from = NumEdit(b[0], width=90); self.c_to = NumEdit(b[1], width=90)
        self.c_range_lab = QLabel("From X")
        rng = QWidget(); hr = QHBoxLayout(rng); hr.setContentsMargins(0, 0, 0, 0)
        hr.addWidget(self.c_from); hr.addWidget(QLabel("to")); hr.addWidget(self.c_to); hr.addStretch(1)
        self.c_range_row = (self.c_range_lab, rng)
        g.addRow(self.c_range_lab, rng)
        self.c_inner = NumEdit(0.0, minimum=0.0, width=90)
        self.c_rad = NumEdit(0.25 * max(b[3] - b[2], b[5] - b[4]), width=90)
        rad = QWidget(); hr = QHBoxLayout(rad); hr.setContentsMargins(0, 0, 0, 0)
        hr.addWidget(QLabel("Inner")); hr.addWidget(self.c_inner)
        hr.addWidget(QLabel("Outer")); hr.addWidget(self.c_rad); hr.addStretch(1)
        g.addRow("Radius [m]", rad)
        self.c_centre = VecEdit((0.0, 0.0), labels=("Y", "Z"))
        self.c_centre_lab = QLabel("Axis Through [m]")
        g.addRow(self.c_centre_lab, self.c_centre)
        self.p1 = VecEdit((b[0], c[1], c[2])); self.p1_lab = QLabel("Axis Point 1 [m]")
        self.p2 = VecEdit((b[1], c[1], c[2])); self.p2_lab = QLabel("Axis Point 2 [m]")
        g.addRow(self.p1_lab, self.p1)
        g.addRow(self.p2_lab, self.p2)
        hint = QLabel("Inner 0: solid cylinder. Inner > 0: annulus (e.g. flame tube between two liners).")
        hint.setWordWrap(True)
        g.addRow(hint)
        self.stack.addWidget(w)
        self.c_axis.currentIndexChanged.connect(self._axis_changed)
        self._axis_changed()
        self.shape.currentIndexChanged.connect(lambda i: self.stack.setCurrentIndex(i))
        row = QHBoxLayout()
        for txt, fn in (("Create", self._create), ("Modify", self._modify), ("Delete", self._delete)):
            bt = QPushButton(txt)
            bt.clicked.connect(fn)
            row.addWidget(bt)
            setattr(self, f"btn_{txt.lower()}", bt)
        row.addStretch(1)
        right.addLayout(row)
        right.addStretch(1)
        self.list.currentRowChanged.connect(self._load)
        self._fill()
        if self.regions:
            self.list.setCurrentRow(0)
        else:
            self.name.setText("region-1")

    AXES = {"x": (0, 1, 2), "y": (1, 2, 0), "z": (2, 0, 1)}

    def _axis_changed(self, *_):
        ax = self.c_axis.currentData()
        custom = ax == "custom"
        for wdg in (self.c_range_lab, self.c_range_row[1], self.c_centre_lab, self.c_centre):
            wdg.setVisible(not custom)
        for wdg in (self.p1_lab, self.p1, self.p2_lab, self.p2):
            wdg.setVisible(custom)
        if not custom:
            i, j, k = self.AXES[ax]
            n = "XYZ"
            self.c_range_lab.setText(f"From {n[i]} [m]")
            for lab, t in zip([x for x in self.c_centre.findChildren(QLabel)], (n[j], n[k])):
                lab.setText(t)

    def _cyl_points(self):
        ax = self.c_axis.currentData()
        if ax == "custom":
            return self.p1.value(), self.p2.value()
        i, j, k = self.AXES[ax]
        cj, ck = self.c_centre.value()
        p1, p2 = [0.0] * 3, [0.0] * 3
        p1[i], p2[i] = self.c_from.value(), self.c_to.value()
        p1[j] = p2[j] = cj
        p1[k] = p2[k] = ck
        return p1, p2

    def _set_cyl(self, p1, p2):
        d = [b - a for a, b in zip(p1, p2)]
        for ax, (i, j, k) in self.AXES.items():
            if d[j] == 0 and d[k] == 0 and d[i] != 0:
                set_combo(self.c_axis, ax)
                self.c_from.setValue(p1[i]); self.c_to.setValue(p2[i])
                self.c_centre.setValue((p1[j], p1[k]))
                break
        else:
            set_combo(self.c_axis, "custom")
        self.p1.setValue(p1); self.p2.setValue(p2)
        self._axis_changed()

    def _fill(self, select: str | None = None):
        self.list.blockSignals(True)
        self.list.clear()
        for r in self.regions:
            it = QListWidgetItem(r.name)
            it.setToolTip(region_summary(r))
            self.list.addItem(it)
        self.list.blockSignals(False)
        if select is not None:
            names = [r.name for r in self.regions]
            if select in names:
                self.list.setCurrentRow(names.index(select))

    def _load(self, row: int):
        if not 0 <= row < len(self.regions):
            return
        r = self.regions[row]
        self.name.setText(r.name)
        set_combo(self.shape, r.shape)
        self.stack.setCurrentIndex(self.shape.currentIndex())
        self.bmin.setValue(r.min); self.bmax.setValue(r.max)
        self.centre.setValue(r.centre); self.s_rad.setValue(r.radius); self.s_inner.setValue(r.inner_radius)
        self._set_cyl(r.p1, r.p2)
        self.c_rad.setValue(r.radius); self.c_inner.setValue(r.inner_radius)

    def _current(self) -> PatchRegion | None:
        name = self.name.text().strip()
        if not name:
            QMessageBox.warning(self, "Region", "Enter a region name.")
            return None
        shape = self.shape.currentData()
        r = PatchRegion(name, shape=shape)
        if shape == "box":
            r.min, r.max = self.bmin.value(), self.bmax.value()
            if any(a >= b for a, b in zip(r.min, r.max)):
                QMessageBox.warning(self, "Region", "Box: every Min value must be smaller than Max.")
                return None
        elif shape == "sphere":
            r.centre, r.radius, r.inner_radius = self.centre.value(), self.s_rad.value(), self.s_inner.value()
        else:
            r.p1, r.p2 = self._cyl_points()
            r.radius, r.inner_radius = self.c_rad.value(), self.c_inner.value()
            if r.p1 == r.p2:
                QMessageBox.warning(self, "Region", "Cylinder: From and To (or the two axis points) must differ.")
                return None
        if shape != "box":
            if r.radius <= 0 or r.inner_radius >= r.radius:
                QMessageBox.warning(self, "Region", "Outer radius must be > 0 and larger than the inner radius.")
                return None
        return r

    def _create(self):
        r = self._current()
        if r is None:
            return
        if any(x.name == r.name for x in self.regions):
            QMessageBox.warning(self, "Region", f"A region named '{r.name}' exists; use Modify.")
            return
        self.regions.append(r)
        self._fill(select=r.name)
        self.name.setText(f"region-{len(self.regions) + 1}")

    def _modify(self):
        row = self.list.currentRow()
        if not 0 <= row < len(self.regions):
            return
        r = self._current()
        if r is None:
            return
        if any(x.name == r.name for i, x in enumerate(self.regions) if i != row):
            QMessageBox.warning(self, "Region", f"A region named '{r.name}' exists.")
            return
        self.regions[row] = r
        self._fill(select=r.name)

    def _delete(self):
        row = self.list.currentRow()
        if 0 <= row < len(self.regions):
            del self.regions[row]
            self._fill()
            if self.regions:
                self.list.setCurrentRow(min(row, len(self.regions) - 1))


class PatchDialog(FluentDialog):
    """Variables with a remembered patch value each (green when set) and the registers to patch."""
    patch = Signal(dict)            # {"values": {field: value}, "regions": [PatchRegion]}
    auto_patch = Signal(dict)       # same + {"iterations": n}: applied by the solver every iteration
    stop_auto = Signal()
    regions_changed = Signal(list)

    def __init__(self, fields: list[tuple[str, str]], regions: list[PatchRegion], values: dict | None = None,
                 selected: list[str] | None = None, bounds=None, parent=None, time_step: float | None = None,
                 iterations: int = 50, auto_status: str = ""):
        super().__init__("Patch", parent, buttons=("Patch", "Close"),
                         help_text="Enter a value for every variable to patch (the variables with a value "
                                   "are green), select the registers and press Patch. MiHAD writes "
                                   "system/setFieldsDict and runs setFields on the current solution. "
                                   "Pressure values are gauge [Pa].")
        self.fields = list(fields)
        self.regions = list(regions)
        self.values: dict = {k: v for k, v in (values or {}).items() if k in dict(fields)}
        self._bounds = bounds
        h = QHBoxLayout()
        self.body.addLayout(h)
        left = QVBoxLayout()
        h.addLayout(left)
        left.addWidget(QLabel("<b>Variable</b>"))
        self.var = QListWidget()
        self.var.setMinimumWidth(240)
        for k, lab in self.fields:
            it = QListWidgetItem(lab)
            it.setData(Qt.UserRole, k)
            self.var.addItem(it)
        left.addWidget(self.var, 1)
        f = QFormLayout()
        self.val = NumEdit(0.0)
        self.val_row = QLabel("Value")
        f.addRow(self.val_row, self.val)
        self.vval = VecEdit((0, 0, 0))
        f.addRow("Velocity [m/s]", self.vval)
        left.addLayout(f)
        self.clear_btn = QPushButton("Clear Value")
        self.clear_btn.clicked.connect(self._clear_value)
        left.addWidget(self.clear_btn)
        right = QVBoxLayout()
        h.addLayout(right, 1)
        right.addWidget(QLabel("<b>Registers to Patch</b>"))
        self.reg = QListWidget()
        self.reg.setSelectionMode(QAbstractItemView.MultiSelection)
        self.reg.setMinimumWidth(220)
        right.addWidget(self.reg, 1)
        self.reg_info = QLabel()
        self.reg_info.setWordWrap(True)
        right.addWidget(self.reg_info)
        self.create_btn = QPushButton("Create Region...")
        self.create_btn.clicked.connect(self._edit_regions)
        right.addWidget(self.create_btn)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.body.addWidget(self.summary)
        # ---- automatic patch: fgmIgnition, every iteration for the given duration
        self._dt = time_step
        ag = QGroupBox("Apply Automatically During Calculation")
        av = QVBoxLayout(ag)
        row = QHBoxLayout()
        row.addWidget(QLabel("Duration"))
        self.auto_n = QSpinBox()
        self.auto_n.setRange(1, 10 ** 7)
        self.auto_n.setValue(max(1, int(iterations)))
        self.auto_n.setSuffix(" iterations")
        row.addWidget(self.auto_n)
        self.auto_time = QLabel()
        row.addWidget(self.auto_time)
        row.addStretch(1)
        self.auto_btn = QPushButton("Apply Automatically")
        self.auto_btn.setToolTip("Every iteration of the next Calculate, for the given duration: in the selected "
                                 "registers Progress Variable and Mean Mixture Fraction are raised to the patch "
                                 "values (larger cell values are kept) and the energy is set from the FGM table.")
        self.auto_btn.clicked.connect(self._auto)
        row.addWidget(self.auto_btn)
        self.auto_stop = QPushButton("Stop")
        self.auto_stop.clicked.connect(self.stop_auto.emit)
        row.addWidget(self.auto_stop)
        av.addLayout(row)
        self.auto_info = QLabel()
        self.auto_info.setWordWrap(True)
        av.addWidget(self.auto_info)
        self.body.addWidget(ag)
        self.auto_n.valueChanged.connect(self._auto_time)
        self._auto_time()
        self.set_auto_status(auto_status)
        self.btns["Patch"].clicked.connect(self._patch)
        self.var.currentRowChanged.connect(self._show_value)
        self.val.textEdited.connect(self._store_scalar)
        self.vval.valueChanged.connect(self._store_vector)
        for e in self.vval.edits:
            e.textEdited.connect(lambda *_: self._store_vector(self.vval.value()))
        self.reg.itemSelectionChanged.connect(self._update_summary)
        self._fill_regions(selected or [])
        self.var.setCurrentRow(0)
        self._paint()

    # ---- variables ------------------------------------------------------
    def _field(self) -> str:
        it = self.var.currentItem()
        return it.data(Qt.UserRole) if it else ""

    def _show_value(self, *_):
        fld = self._field()
        vec = fld == "U"
        self.val.setEnabled(not vec)
        self.vval.setEnabled(vec)
        v = self.values.get(fld)
        if vec:
            self.vval.setValue(v if isinstance(v, (list, tuple)) else (0, 0, 0))
            self.val.setText("")
        else:
            self.val.setText("" if v is None else repr(float(v)))
        self.clear_btn.setEnabled(fld in self.values)

    def _store_scalar(self, text: str):
        fld = self._field()
        if not fld or fld == "U":
            return
        if text.strip():
            self.values[fld] = self.val.value()
        else:
            self.values.pop(fld, None)
        self._paint()

    def _store_vector(self, value):
        fld = self._field()
        if fld == "U":
            self.values["U"] = list(value)
            self._paint()

    def _clear_value(self):
        self.values.pop(self._field(), None)
        self._show_value()
        self._paint()

    def _paint(self):
        """Variables that have a patch value: green and bold, with the value in the label."""
        labels = dict(self.fields)
        for i in range(self.var.count()):
            it = self.var.item(i)
            k = it.data(Qt.UserRole)
            font = QFont(it.font())
            if k in self.values:
                v = self.values[k]
                txt = "(" + ", ".join(f"{x:g}" for x in v) + ")" if isinstance(v, (list, tuple)) else f"{v:g}"
                it.setText(f"{labels[k]}  =  {txt}")
                it.setForeground(QBrush(GREEN))
                font.setBold(True)
            else:
                it.setText(labels[k])
                it.setForeground(QBrush())
                font.setBold(False)
            it.setFont(font)
        self.clear_btn.setEnabled(self._field() in self.values)
        self._update_summary()

    # ---- registers ------------------------------------------------------
    def _fill_regions(self, selected: list[str]):
        self.reg.blockSignals(True)
        self.reg.clear()
        for r in self.regions:
            it = QListWidgetItem(r.name)
            it.setToolTip(region_summary(r))
            self.reg.addItem(it)
            it.setSelected(r.name in selected)
        self.reg.blockSignals(False)
        self.reg_info.setText("" if self.regions else "No regions yet: press Create Region...")
        self._update_summary()

    def selected_regions(self) -> list[PatchRegion]:
        names = {it.text() for it in self.reg.selectedItems()}
        return [r for r in self.regions if r.name in names]

    def _edit_regions(self):
        keep = [r.name for r in self.selected_regions()]
        old = {r.name for r in self.regions}
        dlg = RegionDialog(self.regions, self._bounds, self)
        if dlg.exec():
            self.regions = dlg.regions
            new = [r.name for r in self.regions if r.name not in old]
            self._fill_regions(keep + new)          # newly created regions come selected
            self.regions_changed.emit(self.regions)

    def _update_summary(self):
        regs = [r.name for r in self.selected_regions()]
        vals = [k for k, _ in self.fields if k in self.values]
        self.summary.setText(f"Patch: {', '.join(vals) or 'no value entered'}  \u2192  "
                             f"{', '.join(regs) or 'no register selected'}")

    def _auto_time(self, *_):
        self.auto_time.setText(f"= {self.auto_n.value() * self._dt:.4g} s" if self._dt else "")

    def set_auto_status(self, text: str):
        self.auto_info.setText(text or "Off. Needs Progress Variable and Mean Mixture Fraction values; a cell "
                                       "keeps its C or Zmean when it is larger than the patch value.")
        self.auto_stop.setEnabled(bool(text))

    def _auto(self):
        regs = self.selected_regions()
        if "C" not in self.values or "Zmean" not in self.values:
            QMessageBox.warning(self, "Patch", "Automatic patch needs values for Progress Variable and "
                                               "Mean Mixture Fraction.")
            return
        if not regs:
            QMessageBox.warning(self, "Patch", "Select at least one register (Create Region... defines them).")
            return
        self.auto_patch.emit({"values": dict(self.values), "regions": regs, "iterations": self.auto_n.value()})

    def _patch(self):
        regs = self.selected_regions()
        if not self.values:
            QMessageBox.warning(self, "Patch", "Enter a value for at least one variable.")
            return
        if not regs:
            QMessageBox.warning(self, "Patch", "Select at least one register (Create Region... defines them).")
            return
        self.patch.emit({"values": dict(self.values), "regions": regs})
