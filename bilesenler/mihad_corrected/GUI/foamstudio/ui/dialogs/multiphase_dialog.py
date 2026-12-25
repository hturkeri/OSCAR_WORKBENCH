"""Fluent-like "Multiphase Model" dialog: Volume of Fluid (liquid + gas, interFoam)."""
from __future__ import annotations

from PySide6.QtWidgets import (QCheckBox, QHBoxLayout, QLabel, QMessageBox, QRadioButton, QSpinBox)

from ...core import vof
from ...core.model import CaseModel, Material, VOFModel
from ..widgets import FluentDialog, NumEdit, combo, group, with_unit

HELP = ("Volume of Fluid selects the transient solver interFoam: two immiscible, incompressible, "
        "isothermal phases with a sharp interface. The phases use materials with constant density "
        "and viscosity (Setup > Materials). Set the liquid volume fraction of every inlet on the "
        "Multiphase tab of its boundary dialog and the initial value on the Initialization page; "
        "Patch... fills part of the domain with liquid.")


class MultiphaseDialog(FluentDialog):
    def __init__(self, model: CaseModel, parent=None):
        super().__init__("Multiphase Model", parent, help_text=HELP)
        self.model = model
        v = model.models.vof
        self.was_on = model.models.vof_on

        g = group("Model", QHBoxLayout())
        self.off = QRadioButton("Off")
        self.on = QRadioButton("Volume of Fluid")
        (self.on if self.was_on else self.off).setChecked(True)
        g.layout().addWidget(self.off)
        g.layout().addWidget(self.on)
        g.layout().addStretch(1)
        self.body.addWidget(g)

        self.phases = group("Phases")
        f = self.phases.layout()
        names = vof.material_names(model)
        self.liquid = combo([(n, n) for n in names], v.liquid)
        self.gas = combo([(n, n) for n in names], v.gas)
        self.liquid_info, self.gas_info = QLabel(), QLabel()
        f.addRow("Liquid", self.liquid)
        f.addRow("", self.liquid_info)
        f.addRow("Gas", self.gas)
        f.addRow("", self.gas_info)
        self.body.addWidget(self.phases)

        self.interaction = group("Phase Interaction")
        f = self.interaction.layout()
        self.sigma = NumEdit(v.surface_tension, minimum=0)
        f.addRow("Surface Tension Coefficient", with_unit(self.sigma, "N/m"))
        self.adhesion = QCheckBox("Wall Adhesion (contact angle on the wall boundaries)")
        self.adhesion.setChecked(v.wall_adhesion)
        f.addRow(self.adhesion)
        self.body.addWidget(self.interaction)

        self.numerics = group("Volume Fraction Parameters")
        f = self.numerics.layout()
        self.compression = NumEdit(v.compression, minimum=0)
        self.compression.setToolTip("cAlpha: 0 = no interface compression, 1 = recommended")
        f.addRow("Interface Compression Factor", self.compression)
        self.correctors = self._spin(v.alpha_correctors)
        f.addRow("Volume Fraction Correctors", self.correctors)
        self.subcycles = self._spin(v.alpha_subcycles)
        f.addRow("Volume Fraction Sub-Cycles", self.subcycles)
        self.body.addWidget(self.numerics)

        self.recommended = QCheckBox("Apply the recommended transient solution settings")
        self.recommended.setToolTip("PISO with 3 pressure corrections, second-order momentum, "
                                    "limited non-orthogonal correction, adaptive time step with "
                                    "Courant number 1 (validated on a simplex injector)")
        self.recommended.setChecked(True)
        self.recommended.setVisible(not self.was_on)
        self.body.addWidget(self.recommended)
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setStyleSheet("color:#b00;")
        self.body.addWidget(self.note)
        self.setMinimumWidth(460)

        self.on.toggled.connect(self._update)
        for c in (self.liquid, self.gas):
            c.currentIndexChanged.connect(self._update)
        self._update()

    @staticmethod
    def _spin(value: int) -> QSpinBox:
        s = QSpinBox()
        s.setRange(1, 20)
        s.setValue(value)
        return s

    @property
    def vof_on(self) -> bool:
        return self.on.isChecked()

    def _material(self, name: str) -> Material:
        own = next((x for x in self.model.materials if x.name == name), None)
        return own or Material.from_db(name)

    def _update(self, *_):
        for w in (self.phases, self.interaction, self.numerics, self.recommended):
            w.setEnabled(self.vof_on)
        for box, info in ((self.liquid, self.liquid_info), (self.gas, self.gas_info)):
            if box.currentData():
                mat = self._material(box.currentData())
                info.setText(f"density {mat.density:g} kg/m3, viscosity {mat.mu:g} kg/m-s")
        self.note.setText(self.problem())
        self.note.setVisible(bool(self.note.text()))

    def problem(self) -> str:
        """Why the current choice cannot be used ('' = it can)."""
        if not self.vof_on:
            return ""
        blockers = vof.blockers(self.model)
        if blockers:
            return "Volume of Fluid cannot be combined with " + ", ".join(blockers) + \
                ". Switch it off first."
        if self.liquid.currentData() == self.gas.currentData():
            return "The liquid and the gas need different materials."
        return ""

    def accept(self):
        if self.problem():
            QMessageBox.warning(self, "Multiphase Model", self.problem())
            return
        super().accept()

    def result(self) -> VOFModel:
        return VOFModel(liquid=self.liquid.currentData() or "", gas=self.gas.currentData() or "",
                        surface_tension=self.sigma.value(),
                        wall_adhesion=self.adhesion.isChecked(),
                        compression=self.compression.value(),
                        alpha_correctors=self.correctors.value(),
                        alpha_subcycles=self.subcycles.value(),
                        max_alpha_courant=self.model.models.vof.max_alpha_courant)
