"""Parametre Kümesi görünümü: parametre anahattı (girdi/çıktı/türetilmiş) + Tasarım Noktaları tablosu,
ve hücre "Parametreleri Yönet" diyaloğu."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QMessageBox, QPushButton, QSplitter, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from . import model
from .design_points import DesignPointsWidget
from .icons import cell_type_icon, norm_type

ROLE_PID = Qt.UserRole + 1
COLS = ["ID", "Ad", "Değer", "Birim", "Kaynak", "İfade"]
SECTIONS = [("input", "Girdi Parametreleri"), ("output", "Çıktı Parametreleri"),
            ("derived", "Türetilmiş Parametreler")]


class DerivedDialog(QDialog):
    def __init__(self, project, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Türetilmiş Parametre Ekle")
        lay = QFormLayout(self)
        self.name = QLineEdit()
        self.name.setObjectName("derivedName")
        self.expr = QLineEdit()
        self.expr.setObjectName("derivedExpr")
        self.expr.setPlaceholderText("ör. P1*2 + P3")
        self.unit = QLineEdit()
        refs = ", ".join(f"{p.id}={p.name}" for p in project.parameters.values())
        lay.addRow("Ad:", self.name)
        lay.addRow("İfade:", self.expr)
        lay.addRow("Birim:", self.unit)
        hint = QLabel(f"Kullanılabilir: {refs or '—'}\nİşleçler: + - * / ** ( ), sqrt, sin, cos, exp, log, pi")
        hint.setWordWrap(True)
        hint.setStyleSheet("color:#555")
        lay.addRow(hint)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addRow(bb)


class ParametersView(QWidget):
    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.setObjectName("parametersView")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        split = QSplitter(Qt.Vertical)
        top = QWidget()
        tl = QVBoxLayout(top)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setSpacing(3)
        head = QLabel("Parametre Kümesi — Tüm Parametreler")
        f = QFont(head.font())
        f.setBold(True)
        head.setFont(f)
        head.setStyleSheet("padding:3px; background:#e9edf3; border:1px solid #c9ced6;")
        tl.addWidget(head)
        bar = QHBoxLayout()
        self.btn_derived = QPushButton("Türetilmiş Parametre Ekle…")
        self.btn_derived.setObjectName("addDerived")
        self.btn_remove = QPushButton("Parametreyi Kaldır")
        self.btn_remove.setObjectName("removeParam")
        bar.addWidget(self.btn_derived)
        bar.addWidget(self.btn_remove)
        bar.addStretch(1)
        tl.addLayout(bar)
        self.table = QTableWidget(0, len(COLS))
        self.table.setObjectName("parametersTable")
        self.table.setHorizontalHeaderLabels(COLS)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(22)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        hh = self.table.horizontalHeader()
        for i in range(len(COLS)):
            hh.setSectionResizeMode(i, QHeaderView.ResizeToContents)
        hh.setStretchLastSection(True)
        self.table.itemChanged.connect(self._changed)
        tl.addWidget(self.table)
        self.dp = DesignPointsWidget(controller)
        split.addWidget(top)
        split.addWidget(self.dp)
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 1)
        lay.addWidget(split)
        self.btn_derived.clicked.connect(self.add_derived)
        self.btn_remove.clicked.connect(self.remove_selected)
        self._loading = False
        controller.projectEvent.connect(self._event)
        controller.projectReplaced.connect(self.reload)
        self.reload()

    def _event(self, ev, data):
        if ev in ("parameters", "project_loaded", "renamed", "system_removed", "design_points"):
            self.reload()

    def reload(self):
        if self.table.state() == QAbstractItemView.EditingState:
            return
        self._loading = True
        try:
            p = self.controller.project
            self.table.setRowCount(0)
            bold = QFont(self.table.font())
            bold.setBold(True)
            for direction, title in SECTIONS:
                pars = [x for x in p.parameters.values() if x.direction == direction]
                r = self.table.rowCount()
                self.table.insertRow(r)
                h = QTableWidgetItem(title)
                h.setFont(bold)
                h.setFlags(Qt.ItemIsEnabled)
                h.setBackground(QColor("#eef1f6"))
                self.table.setItem(r, 0, h)
                self.table.setSpan(r, 0, 1, len(COLS))
                for par in sorted(pars, key=lambda x: int(x.id[1:]) if x.id[1:].isdigit() else 0):
                    r = self.table.rowCount()
                    self.table.insertRow(r)
                    owner = p.cells.get(par.owner) if par.owner else None
                    vals = [par.id, par.name, model.fmt_value(par.value), par.unit,
                            f"{par.owner} {model.cell_label(owner)}" if owner else ("kullanıcı" if not par.owner
                                                                                    else par.owner),
                            par.expression]
                    for c, v in enumerate(vals):
                        it = QTableWidgetItem(v)
                        it.setData(ROLE_PID, par.id)
                        editable = (c == 1) or (c == 3) or (c == 2 and direction == "input") or \
                                   (c == 5 and direction == "derived")
                        flags = Qt.ItemIsEnabled | Qt.ItemIsSelectable
                        if editable:
                            flags |= Qt.ItemIsEditable
                        it.setFlags(flags)
                        if c == 2:
                            it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                            if direction != "input":
                                it.setBackground(QColor("#f1f0fa"))
                        if c == 4 and owner is not None:
                            it.setIcon(cell_type_icon(norm_type(owner.type)))
                        self.table.setItem(r, c, it)
                if not pars:
                    r = self.table.rowCount()
                    self.table.insertRow(r)
                    e = QTableWidgetItem("   (yok)" if direction != "input" else
                                         "   (yok — hücreye sağ tık → Parametreleri Yönet…)")
                    e.setFlags(Qt.ItemIsEnabled)
                    e.setForeground(QColor("#888"))
                    self.table.setItem(r, 0, e)
                    self.table.setSpan(r, 0, 1, len(COLS))
        finally:
            self._loading = False

    def _changed(self, item):
        if self._loading:
            return
        pid = item.data(ROLE_PID)
        if not pid:
            return
        c = item.column()
        ctl = self.controller
        p = ctl.project
        text = item.text()
        if c == 2:
            ctl.set_parameter(pid, model.parse_value(text))
        elif c == 1:
            fn = getattr(p, "rename_parameter", None)
            if fn:
                ctl._op("Parametre adı", fn, pid, text)
            else:
                ctl.update_parameter_meta(pid, name=text)
        elif c == 3:
            ctl.update_parameter_meta(pid, unit=text)
        elif c == 5:
            fn = getattr(p, "set_parameter_expression", None)
            if fn:
                ctl._op("İfade", fn, pid, text)
        self.reload()

    def selected_pids(self):
        return sorted({it.data(ROLE_PID) for it in self.table.selectedItems() if it.data(ROLE_PID)})

    def add_derived(self):
        d = DerivedDialog(self.controller.project, self)
        if d.exec() == QDialog.Accepted and d.name.text().strip() and d.expr.text().strip():
            self.controller.add_derived_parameter(d.name.text().strip(), d.expr.text().strip(), d.unit.text().strip())

    def remove_selected(self):
        for pid in self.selected_pids():
            self.controller.unexpose_parameter(pid)


class ManageParametersDialog(QDialog):
    """Hücre ▸ Parametreleri Yönet: engine.available_parameters listesinden onay kutularıyla açığa çıkar."""

    def __init__(self, controller, uid, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.uid = uid
        p = controller.project
        cell = p.cells[uid]
        self.setWindowTitle(f"Parametreleri Yönet — {uid} {model.cell_label(cell)}")
        self.setObjectName("manageParamsDialog")
        self.resize(620, 380)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Parametre Kümesi'ne açığa çıkarılacak parametreleri işaretleyin:"))
        self.table = QTableWidget(0, 6)
        self.table.setObjectName("availableParamsTable")
        self.table.setHorizontalHeaderLabels(["Aç", "Anahtar", "Ad", "Değer", "Birim", "Yön"])
        self.table.verticalHeader().setVisible(False)
        hh = self.table.horizontalHeader()
        for i in range(6):
            hh.setSectionResizeMode(i, QHeaderView.ResizeToContents)
        hh.setStretchLastSection(True)
        lay.addWidget(self.table)
        self.items = controller.available_parameters(uid)
        exposed = {par.key: par for par in p.parameters.values() if par.owner == uid}
        self.exposed = exposed
        for d in self.items:
            r = self.table.rowCount()
            self.table.insertRow(r)
            chk = QTableWidgetItem("")
            chk.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
            chk.setCheckState(Qt.Checked if d.get("key") in exposed else Qt.Unchecked)
            self.table.setItem(r, 0, chk)
            for c, k in enumerate(("key", "name", "value", "unit", "direction"), start=1):
                v = d.get(k, "")
                if k == "direction":
                    v = {"input": "Girdi", "output": "Çıktı"}.get(v or "input", v)
                it = QTableWidgetItem(model.fmt_value(v))
                it.setFlags(Qt.ItemIsEnabled | (Qt.ItemIsEditable if k == "name" else Qt.NoItemFlags))
                self.table.setItem(r, c, it)
        if not self.items:
            lay.addWidget(QLabel("Bu hücrenin motoru açığa çıkarılabilir parametre bildirmedi."))
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Uygula")
        bb.button(QDialogButtonBox.Cancel).setText("İptal")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def set_checked(self, key: str, on: bool = True):
        for r, d in enumerate(self.items):
            if d.get("key") == key:
                self.table.item(r, 0).setCheckState(Qt.Checked if on else Qt.Unchecked)

    def apply(self):
        ctl = self.controller
        for r, d in enumerate(self.items):
            want = self.table.item(r, 0).checkState() == Qt.Checked
            key = d.get("key")
            have = self.exposed.get(key)
            if want and have is None:
                ctl.expose_parameter(self.uid, key, self.table.item(r, 2).text() or d.get("name", key),
                                     d.get("value"), d.get("unit", ""), d.get("direction", "input") or "input")
            elif not want and have is not None:
                ctl.unexpose_parameter(have.id)

    def accept(self):
        self.apply()
        super().accept()
