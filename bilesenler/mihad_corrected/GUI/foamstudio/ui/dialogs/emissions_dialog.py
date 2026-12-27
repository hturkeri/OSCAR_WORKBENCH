"""Fluent-like "Emissions" dialog: NO and CO of an FGM solution (libfgmEmissions)."""
from __future__ import annotations

from PySide6.QtWidgets import QCheckBox, QComboBox, QLabel, QMessageBox, QTableWidget, QTableWidgetItem

from ...core import emissions
from ...core.model import EmissionsModel
from ..widgets import FluentDialog, group

HELP = ("NO and CO are solved as separate transport equations on the finished flow; the flame does "
        "not change. NO: thermal, prompt, N2O and NNH routes and reburning. CO: made with the "
        "progress variable and oxidised at a finite rate, which replaces the CO of the FGM table "
        "(too high on the fuel-rich side). Steady cases solve them at every save and at the end "
        "of the calculation, transient cases at every time step.")
RATES = (("GRI211", "GRI-Mech 2.11 (recommended)"), ("GRI30", "GRI-Mech 3.0 (about twice as fast)"))
HEADERS = (("patch", "Outlet"), ("einox", "EINOx [g/kg fuel]"), ("eico", "EICO [g/kg fuel]"),
           ("ppm_no", "NO [ppm]"), ("ppm_co", "CO [ppm]"))


class EmissionsDialog(FluentDialog):
    def __init__(self, writer, parent=None, case_dir=None):
        super().__init__("Emissions", parent, help_text=HELP)
        self.writer = writer
        e = writer.m.models.emissions

        g = group("Species")
        f = g.layout()
        self.no = QCheckBox("NOx (transport equations of NO and HCN)")
        self.no.setChecked(e.no)
        f.addRow(self.no)
        self.co = QCheckBox("CO (transport equation)")
        self.co.setChecked(e.co)
        f.addRow(self.co)
        self.rate = QComboBox()
        for key, label in RATES:
            self.rate.addItem(label, key)
        self.rate.setCurrentIndex(max(self.rate.findData(e.prompt_rate), 0))
        self.rate.setToolTip("Rate of CH + N2 = HCN + N. The GRI-Mech 3.0 rate overpredicts NO of "
                             "the Sandia piloted flames by about a factor of 2.")
        f.addRow("Prompt NO Rate", self.rate)
        self.body.addWidget(g)

        rows = emissions.read_report(case_dir) if case_dir else []
        if rows:
            g = group(f"Last Result (iteration/time {rows[0]['time']})")
            table = QTableWidget(len(rows), len(HEADERS))
            table.setHorizontalHeaderLabels([h for _, h in HEADERS])
            table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
            table.verticalHeader().hide()
            for i, row in enumerate(rows):
                for j, (key, _) in enumerate(HEADERS):
                    value = row[key]
                    table.setItem(i, j, QTableWidgetItem(value if key == "patch" else f"{value:.4g}"))
            table.resizeColumnsToContents()
            table.setFixedHeight(table.horizontalHeader().sizeHint().height()
                                 + 4 + sum(table.rowHeight(i) for i in range(len(rows))))
            self.table = table
            g.layout().addRow(table)
            g.layout().addRow(QLabel("EINOx as NO2. ppm: dry gas, corrected to 15 % O2."))
            self.body.addWidget(g)

        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setStyleSheet("color:#b00;")
        self.body.addWidget(self.note)
        self.setMinimumWidth(520)
        for box in (self.no, self.co):
            box.toggled.connect(self._update)
        self._update()

    def _update(self, *_):
        self.rate.setEnabled(self.no.isChecked())
        self.note.setText(self.problem())
        self.note.setVisible(bool(self.note.text()))

    def problem(self) -> str:
        """Why the current choice cannot be used ('' = it can)."""
        wanted = self.result()
        if not wanted.enabled:
            return ""
        models = self.writer.m.models
        before, models.emissions = models.emissions, wanted
        try:
            blockers = emissions.blockers(self.writer)
        finally:
            models.emissions = before
        return blockers[0] if blockers else ""

    def accept(self):
        if self.problem():
            QMessageBox.warning(self, "Emissions", self.problem())
            return
        super().accept()

    def result(self) -> EmissionsModel:
        return EmissionsModel(no=self.no.isChecked(), co=self.co.isChecked(),
                              prompt_rate=self.rate.currentData())
