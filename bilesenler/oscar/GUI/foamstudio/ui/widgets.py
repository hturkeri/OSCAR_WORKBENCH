"""Reusable input widgets."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QDoubleValidator, QIntValidator
from PySide6.QtWidgets import (QLineEdit, QWidget, QHBoxLayout, QLabel, QComboBox, QFormLayout,
                               QGroupBox, QVBoxLayout, QSizePolicy, QFrame, QDialog,
                               QDialogButtonBox, QPushButton)


def fmt(v: float) -> str:
    if v == 0:
        return "0"
    a = abs(v)
    if 1e-3 <= a < 1e6:
        s = f"{v:.6g}"
    else:
        s = f"{v:.6e}"
        mant, exp = s.split("e")
        mant = mant.rstrip("0").rstrip(".")
        s = f"{mant}e{int(exp)}"
    return s


class NumEdit(QLineEdit):
    """Numeric entry (accepts 1e-5 etc.); emits valueChanged on edit."""
    valueChanged = Signal(float)

    def __init__(self, value: float = 0.0, parent=None, minimum: float | None = None,
                 integer: bool = False, width: int = 110):
        super().__init__(parent)
        self.integer = integer
        self.minimum = minimum
        if integer:
            self.setValidator(QIntValidator(-10 ** 9, 10 ** 9, self))
        else:
            v = QDoubleValidator(self)
            v.setNotation(QDoubleValidator.ScientificNotation)
            self.setValidator(v)
        self.setAlignment(Qt.AlignRight)
        self.setMaximumWidth(width)
        self.setMinimumWidth(min(width, 80))
        self.setValue(value)
        self.editingFinished.connect(self._emit)

    def value(self) -> float:
        t = self.text().strip().replace(",", ".")
        try:
            v = int(float(t)) if self.integer else float(t)
        except ValueError:
            v = 0
        if self.minimum is not None and v < self.minimum:
            v = self.minimum
        return v

    def setValue(self, v):
        self.blockSignals(True)
        self.setText(str(int(v)) if self.integer else repr(float(v)))
        self.blockSignals(False)

    def _emit(self):
        self.valueChanged.emit(self.value())


class VecEdit(QWidget):
    valueChanged = Signal(list)

    def __init__(self, value=(0, 0, 0), labels=("X", "Y", "Z"), parent=None):
        super().__init__(parent)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(4)
        self.edits = []
        for lab, v in zip(labels, value):
            if lab:
                h.addWidget(QLabel(lab))
            e = NumEdit(v, width=72)
            e.valueChanged.connect(lambda *_: self.valueChanged.emit(self.value()))
            h.addWidget(e)
            self.edits.append(e)
        h.addStretch(1)

    def value(self) -> list[float]:
        return [e.value() for e in self.edits]

    def setValue(self, v):
        for e, x in zip(self.edits, v):
            e.setValue(x)


def combo(items: list[tuple[str, str]], current: str | None = None, parent=None) -> QComboBox:
    """items: [(key, label)]; key stored as item data."""
    c = QComboBox(parent)
    for key, label in items:
        c.addItem(label, key)
    if current is not None:
        set_combo(c, current)
    c.setSizeAdjustPolicy(QComboBox.AdjustToContents)
    return c


def set_combo(c: QComboBox, key):
    i = c.findData(key)
    if i >= 0:
        c.blockSignals(True)
        c.setCurrentIndex(i)
        c.blockSignals(False)


def with_unit(w: QWidget, unit: str) -> QWidget:
    box = QWidget()
    h = QHBoxLayout(box)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(4)
    h.addWidget(w)
    lab = QLabel(unit)
    lab.setStyleSheet("color:#555;")
    h.addWidget(lab)
    h.addStretch(1)
    return box


def group(title: str, layout=None) -> QGroupBox:
    g = QGroupBox(title)
    if layout is None:
        layout = QFormLayout()
    if isinstance(layout, QFormLayout):
        layout.setLabelAlignment(Qt.AlignLeft)
        layout.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        layout.setRowWrapPolicy(QFormLayout.WrapLongRows)
        layout.setHorizontalSpacing(10)
        layout.setVerticalSpacing(5)
    g.setLayout(layout)
    return g


class PanelHeader(QLabel):
    def __init__(self, text: str, parent=None):
        super().__init__(text, parent)
        self.setObjectName("PanelHeader")


def hline() -> QFrame:
    f = QFrame()
    f.setFrameShape(QFrame.HLine)
    f.setStyleSheet("color:#cccccc;")
    return f


class FluentDialog(QDialog):
    """Dialog with MSH style OK/Apply - Cancel/Close - Help buttons."""

    def __init__(self, title: str, parent=None, buttons=("OK", "Cancel"), help_text: str = ""):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.body = QVBoxLayout()
        lay = QVBoxLayout(self)
        lay.addLayout(self.body)
        lay.addWidget(hline())
        bb = QHBoxLayout()
        bb.addStretch(1)
        self.btns = {}
        for name in buttons:
            b = QPushButton(name)
            bb.addWidget(b)
            self.btns[name] = b
        if help_text:
            hb = QPushButton("Help")
            hb.clicked.connect(lambda: _show_help(self, title, help_text))
            bb.addWidget(hb)
        bb.addStretch(1)
        lay.addLayout(bb)
        if "OK" in self.btns:
            self.btns["OK"].clicked.connect(self.accept)
            self.btns["OK"].setDefault(True)
        if "Cancel" in self.btns:
            self.btns["Cancel"].clicked.connect(self.reject)
        if "Close" in self.btns:
            self.btns["Close"].clicked.connect(self.reject)


def _show_help(parent, title, text):
    from PySide6.QtWidgets import QMessageBox
    QMessageBox.information(parent, f"Help - {title}", text)
