"""Results task pages (Surfaces, Graphics, Plots, Reports)."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QHBoxLayout, QPushButton, QListWidget, QListWidgetItem, QLabel,
                               QComboBox, QToolButton, QMenu)

from ..widgets import group
from ..icons import icon
from .base import TaskPage


def _list_page(page, entries, handler, button="Set Up..."):
    lst = QListWidget()
    for key, label, ico in entries:
        it = QListWidgetItem(icon(ico), label)
        it.setData(Qt.UserRole, key)
        lst.addItem(it)
    lst.setCurrentRow(0)
    lst.itemDoubleClicked.connect(lambda it: handler(it.data(Qt.UserRole)))
    page.lay.addWidget(lst)
    b = QPushButton(button)
    b.clicked.connect(lambda: lst.currentItem() and handler(lst.currentItem().data(Qt.UserRole)))
    page.lay.addWidget(b, 0, Qt.AlignLeft)
    return lst


class GraphicsPage(TaskPage):
    title = "Graphics and Animations"
    help_text = ("Graphics use the MiHAD CFD results read directly with VTK. Choose the data "
                 "time below (latest by default). Right-click in the graphics window to probe.")

    def build(self):
        g = group("Data")
        row = QHBoxLayout()
        self.times = QComboBox()
        self.times.setMinimumWidth(120)
        row.addWidget(self.times, 1)
        b = QPushButton("Load")
        b.setIcon(icon("refresh"))
        b.clicked.connect(self._load)
        row.addWidget(b)
        g.layout().addRow("Time / Iteration", row)
        self.lay.addWidget(g)
        _list_page(self, [("mesh", "Mesh", "mesh"), ("contours", "Contours", "contour"),
                          ("live", "Live Field (solver memory)", "contour"),
                          ("particles", "Particles", "spray"),
                          ("vectors", "Vectors", "vector"),
                          ("pathlines", "Pathlines", "pathline")], self.mw.graphics_setup)
        b2 = QPushButton("Save Picture...")
        b2.setIcon(icon("picture"))
        b2.clicked.connect(self.mw.save_picture)
        self.lay.addWidget(b2, 0, Qt.AlignLeft)

    def load(self):
        self.times.clear()
        d = self.mw.graphics.data
        if d is not None:
            for t in d.times:
                self.times.addItem(f"{t:g}", t)
            if d.time is not None:
                i = self.times.findData(d.time)
                self.times.setCurrentIndex(i)

    def _load(self):
        t = self.times.currentData()
        self.mw.reload_graphics(time=t)


class PlotsPage(TaskPage):
    title = "Plots"

    def build(self):
        _list_page(self, [("xy", "XY Plot", "xyplot"), ("residuals", "Residuals", "residual")],
                   self.mw.plots_setup)


class ReportsPage(TaskPage):
    title = "Reports"
    help_text = "Reports are computed from the data loaded in the graphics window."

    def build(self):
        _list_page(self, [("fluxes", "Fluxes", "flux"), ("forces", "Forces", "force"),
                          ("surface", "Surface Integrals", "integral"),
                          ("volume", "Volume Integrals", "integral"),
                          ("mesh-info", "Mesh Info", "info")], self.mw.reports_setup)


class SurfacesPage(TaskPage):
    title = "Surfaces"

    def build(self):
        self.list = QListWidget()
        self.lay.addWidget(self.list)
        row = QHBoxLayout()
        new = QToolButton()
        new.setText("Create")
        new.setPopupMode(QToolButton.InstantPopup)
        m = QMenu(new)
        m.addAction(icon("plane"), "Plane...", lambda: self.mw.new_surface("plane"))
        m.addAction(icon("line"), "Line...", lambda: self.mw.new_surface("line"))
        m.addAction(icon("probe"), "Point...", lambda: self.mw.new_surface("point"))
        new.setMenu(m)
        row.addWidget(new)
        b = QPushButton("Delete")
        b.clicked.connect(self.delete)
        row.addWidget(b)
        row.addStretch(1)
        self.lay.addLayout(row)
        lab = QLabel("Boundary zones are available as surfaces automatically. "
                     "For 2D cases the surface 'interior' is the 2D domain.")
        lab.setWordWrap(True)
        lab.setStyleSheet("color:#555;")
        self.lay.addWidget(lab)

    def load(self):
        self.list.clear()
        if self.mw.mesh_info and self.mw.mesh_info.is_2d:
            self.list.addItem(QListWidgetItem(icon("surface"), "interior  (2D domain)"))
        for b in self.m.boundaries:
            if b.zone_type == "empty":
                continue
            self.list.addItem(QListWidgetItem(icon("boundary"), f"{b.name}  (zone)"))
        for s in self.m.surfaces:
            it = QListWidgetItem(icon("plane" if s.kind == "plane" else "line"),
                                 f"{s.name}  ({s.kind})")
            it.setData(Qt.UserRole, s.name)
            self.list.addItem(it)

    def delete(self):
        it = self.list.currentItem()
        if it is None or not it.data(Qt.UserRole):
            return
        name = it.data(Qt.UserRole)
        self.m.surfaces = [s for s in self.m.surfaces if s.name != name]
        self.mw.set_dirty()
        self.mw.surfaces_changed()
