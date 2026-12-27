"""Fluent-like "Radiation Model" dialog: WSGG gas radiation with P1 (libfgmRadiation)."""
from __future__ import annotations

from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QMessageBox, QRadioButton

from ...core import radiation
from ...core.model import WSGGModel
from ..widgets import FluentDialog, NumEdit, group, with_unit

HELP = ("WSGG (P1) solves the radiation of CO2 and H2O with three gray gases and a clear window "
        "(Smith et al. 1982), one P1 equation each. It needs the FGM species model and a steady "
        "or transient spray solver. Set the internal emissivity of the walls and the temperature "
        "seen through the openings on the Radiation tab of each boundary. Soot takes part "
        "when the soot model is on. CO, fuel vapour and droplets do not.")


class RadiationDialog(FluentDialog):
    def __init__(self, writer, parent=None):
        super().__init__("Radiation Model", parent, help_text=HELP)
        self.writer = writer
        m = writer.m.models

        g = group("Model", QHBoxLayout())
        self.off = QRadioButton("Off")
        self.on = QRadioButton("WSGG, CO2 + H2O (P1)")
        (self.on if m.radiation == radiation.WSGG else self.off).setChecked(True)
        g.layout().addWidget(self.off)
        g.layout().addWidget(self.on)
        g.layout().addStretch(1)
        self.body.addWidget(g)

        self.options = group("Options")
        f = self.options.layout()
        self.min_absorption = NumEdit(m.wsgg.min_absorption, minimum=0)
        self.min_absorption.setToolTip("Lower limit of the absorption coefficient of every gas. It "
                                       "keeps P1 solvable in air without CO2 and H2O.")
        f.addRow("Minimum Absorption Coefficient", with_unit(self.min_absorption, "1/m"))
        self.report = QCheckBox("Write the net radiative loss of the gas to the solver log")
        self.report.setChecked(m.wsgg.report)
        f.addRow(self.report)
        self.body.addWidget(self.options)

        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setStyleSheet("color:#b00;")
        self.body.addWidget(self.note)
        self.setMinimumWidth(460)
        self.on.toggled.connect(self._update)
        self.min_absorption.valueChanged.connect(self._update)
        self._update()

    def _update(self, *_):
        self.options.setEnabled(self.on.isChecked())
        self.note.setText(self.problem())
        self.note.setVisible(bool(self.note.text()))

    def problem(self) -> str:
        """Why the current choice cannot be used ('' = it can)."""
        if not self.on.isChecked():
            return ""
        blockers = radiation.blockers(self.writer)
        if blockers:
            return blockers[0]
        if not self.min_absorption.value() > 0:
            return "The minimum absorption coefficient must be positive."
        return ""

    def accept(self):
        if self.problem():
            QMessageBox.warning(self, "Radiation Model", self.problem())
            return
        super().accept()

    def result(self) -> tuple[str, WSGGModel]:
        return (radiation.WSGG if self.on.isChecked() else "off",
                WSGGModel(min_absorption=self.min_absorption.value(),
                          report=self.report.isChecked()))
