"""Fluent-like "Soot Model" dialog: Moss-Brookes (libfgmSoot)."""
from __future__ import annotations

from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QMessageBox, QRadioButton

from ...core import soot
from ...core.model import SootModel
from ..widgets import FluentDialog, NumEdit, group, with_unit

HELP = ("Moss-Brookes solves the soot mass fraction and the number of soot particles: inception and "
        "surface growth from acetylene, coagulation, oxidation by OH and O2. The rates are averaged "
        "with the mixture fraction PDF of the FGM table. The gas composition does not change. The "
        "constants were fitted to methane flames.")

CONSTANTS = (("inception_rate", "Inception Rate Constant", "1/s"),
             ("growth_rate", "Surface Growth Constant", "kg m/kmol-s"),
             ("growth_exponent", "Surface Growth C2H2 Exponent", ""),
             ("collision_efficiency", "OH Collision Efficiency", ""),
             ("oxidation_rate_o2", "O2 Oxidation Constant", "kg m/kmol-K^0.5-s"),
             ("oxidation_scale", "Oxidation Rate Scaling", ""))


class SootDialog(FluentDialog):
    def __init__(self, writer, parent=None):
        super().__init__("Soot Model", parent, help_text=HELP)
        self.writer = writer
        s = writer.m.models.soot

        g = group("Model", QHBoxLayout())
        self.off = QRadioButton("Off")
        self.on = QRadioButton("Moss-Brookes")
        (self.on if s.enabled else self.off).setChecked(True)
        g.layout().addWidget(self.off)
        g.layout().addWidget(self.on)
        g.layout().addStretch(1)
        self.body.addWidget(g)

        self.options = group("Options")
        f = self.options.layout()
        self.radiation = QCheckBox("Soot radiates (needs Radiation > WSGG)")
        self.radiation.setChecked(s.radiation)
        f.addRow(self.radiation)
        self.report = QCheckBox("Write the soot mass, maximum and outflow to the solver log")
        self.report.setChecked(s.report)
        f.addRow(self.report)
        self.sct = NumEdit(s.sct, minimum=0)
        f.addRow("Turbulent Schmidt Number", self.sct)
        self.relaxation = NumEdit(s.relaxation, minimum=0)
        f.addRow("Under-Relaxation Factor", self.relaxation)
        self.body.addWidget(self.options)

        self.constants = group("Model Constants")
        self.edits = {}
        for attribute, label, unit in CONSTANTS:
            edit = self.edits[attribute] = NumEdit(getattr(s, attribute), minimum=0)
            self.constants.layout().addRow(label, with_unit(edit, unit) if unit else edit)
        self.body.addWidget(self.constants)

        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setStyleSheet("color:#b00;")
        self.body.addWidget(self.note)
        self.setMinimumWidth(460)
        self.on.toggled.connect(self._update)
        for edit in (self.sct, self.relaxation, *self.edits.values()):
            edit.valueChanged.connect(self._update)
        self._update()

    def _update(self, *_):
        for box in (self.options, self.constants):
            box.setEnabled(self.on.isChecked())
        self.note.setText(self.problem())
        self.note.setVisible(bool(self.note.text()))

    def problem(self) -> str:
        """Why the current choice cannot be used ('' = it can)."""
        if not self.on.isChecked():
            return ""
        return next(iter(soot.blockers(self.writer)), "") or soot.value_problem(self.result())

    def accept(self):
        if self.problem():
            QMessageBox.warning(self, "Soot Model", self.problem())
            return
        super().accept()

    def result(self) -> SootModel:
        return SootModel(enabled=self.on.isChecked(), radiation=self.radiation.isChecked(),
                         report=self.report.isChecked(), sct=self.sct.value(),
                         relaxation=self.relaxation.value(),
                         **{a: e.value() for a, e in self.edits.items()})
