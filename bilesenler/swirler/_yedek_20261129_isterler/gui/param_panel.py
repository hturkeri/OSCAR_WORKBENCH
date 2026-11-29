"""Parametre tanımlarından (swirler.params.SPECS) otomatik üretilen giriş paneli."""
from __future__ import annotations

from typing import Dict

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QLabel, QScrollArea,
                             QSpinBox, QToolBox, QVBoxLayout, QWidget)

from swirler.params import GROUPS, REQ_FLAGS, SPECS, Params, default_params


class ParamPanel(QWidget):
    paramsChanged = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._widgets: Dict[str, QWidget] = {}
        self._labels: Dict[str, QLabel] = {}
        self._block = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        self.toolbox = QToolBox(self)
        lay.addWidget(self.toolbox)
        for grp in GROUPS:
            page = QWidget()
            form = QFormLayout(page)
            form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
            form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
            form.setContentsMargins(6, 6, 6, 6)
            form.setVerticalSpacing(5)
            for spec in [s for s in SPECS if s.group == grp]:
                w = self._make_widget(spec)
                lbl = QLabel(spec.label)
                lbl.setWordWrap(True)
                tip = spec.tip
                if spec.minimum is not None and spec.kind in ("int", "float"):
                    tip = (tip + "\n" if tip else "") + f"Aralık: {spec.minimum} – {spec.maximum} {spec.unit}"
                if tip:
                    w.setToolTip(tip)
                    lbl.setToolTip(tip)
                form.addRow(lbl, w)
                self._widgets[spec.key] = w
                self._labels[spec.key] = lbl
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QScrollArea.NoFrame)
            scroll.setWidget(page)
            self.toolbox.addItem(scroll, grp)
        self.set_params(default_params())

    # ------------------------------------------------------------------------------
    def _make_widget(self, spec):
        if spec.kind == "bool":
            w = QCheckBox()
            w.toggled.connect(self._changed)
        elif spec.kind == "choice":
            w = QComboBox()
            for val, txt in spec.choices:
                w.addItem(txt, val)
            w.currentIndexChanged.connect(self._changed)
        elif spec.kind == "int":
            w = QSpinBox()
            w.setRange(int(spec.minimum), int(spec.maximum))
            w.setSingleStep(int(spec.step or 1))
            if spec.unit:
                w.setSuffix(f" {spec.unit}")
            w.setKeyboardTracking(False)
            w.valueChanged.connect(self._changed)
        else:
            w = QDoubleSpinBox()
            w.setDecimals(spec.decimals)
            w.setRange(spec.minimum if spec.minimum is not None else -1e9,
                       spec.maximum if spec.maximum is not None else 1e9)
            w.setSingleStep(spec.step or 0.1)
            if spec.unit:
                w.setSuffix(f" {spec.unit}")
            w.setKeyboardTracking(False)
            w.valueChanged.connect(self._changed)
        return w

    def _changed(self, *_):
        if self._block:
            return
        self._update_enabled()
        self.paramsChanged.emit()

    def _update_enabled(self):
        p = self.params()
        for pre in ("prim", "sec"):
            t = p[f"{pre}_type"]
            self._enable(f"{pre}_t", t in ("flat", "curved"))
            self._enable(f"{pre}_inlet_angle", t == "curved")
            self._enable(f"{pre}_w", t == "slot")
            self._enable(f"{pre}_d", t == "hole")
        mode = p.get("inj_mode", "open")
        self._enable("noz_include", mode != "closed")
        self._enable("ferrule_r", mode == "open")
        self._enable("inlet_equal_mode", bool(p.get("inlet_equal", False)))
        for k in ("noz_r", "noz_l_tip"):
            self._enable(k, mode != "closed" and p.noz_include)
        for k in ("cfd_plenum_r", "cfd_plenum_l"):
            self._enable(k, p.cfd_plenum)
        for k in ("cfd_chamber_shape", "cfd_chamber_size", "cfd_chamber_l"):
            self._enable(k, p.cfd_chamber)
        self._enable("ven_lip_t", p.ven_lip_taper > 0)
        jet = bool(p.jet_enable)
        for k in ("jet_feed", "liner_t", "jet_cd", "jet_tg", "jet1_on", "jet2_on"):
            self._enable(k, jet)
        self._enable("jet_stub_l", jet and p.jet_feed == "stub")
        for r in (1, 2):
            on = jet and bool(p[f"jet{r}_on"])
            for k in ("n", "d", "x", "angle"):
                self._enable(f"jet{r}_{k}", on)
            self._enable(f"jet{r}_phase", on and p.cfd_chamber_shape == "round")
        for flag, keys in REQ_FLAGS.items():  # isterler: sınır alanları yalnız ister etkinken düzenlenir
            for k in keys:
                self._enable(k, bool(p[flag]))

    def _enable(self, key, on):
        self._widgets[key].setEnabled(on)
        self._labels[key].setEnabled(on)

    # ------------------------------------------------------------------------------
    def params(self) -> Params:
        p = default_params()
        for spec in SPECS:
            w = self._widgets[spec.key]
            if spec.kind == "bool":
                p[spec.key] = w.isChecked()
            elif spec.kind == "choice":
                p[spec.key] = w.currentData()
            elif spec.kind == "int":
                p[spec.key] = int(w.value())
            else:
                p[spec.key] = float(w.value())
        return p

    def set_value(self, key: str, value) -> None:
        """Tek bir parametreyi değiştirir (paramsChanged yayılır)."""
        w = self._widgets[key]
        spec = next(sp for sp in SPECS if sp.key == key)
        if spec.kind == "bool":
            w.setChecked(bool(value))
        elif spec.kind == "choice":
            w.setCurrentIndex(max(w.findData(value), 0))
        else:
            w.setValue(value)

    def set_params(self, p: Params) -> None:
        self._block = True
        try:
            for spec in SPECS:
                w = self._widgets[spec.key]
                v = p.get(spec.key, spec.default)
                if spec.kind == "bool":
                    w.setChecked(bool(v))
                elif spec.kind == "choice":
                    idx = w.findData(v)
                    w.setCurrentIndex(max(idx, 0))
                elif spec.kind == "int":
                    w.setValue(int(v))
                else:
                    w.setValue(float(v))
        finally:
            self._block = False
        self._update_enabled()
        self.paramsChanged.emit()
