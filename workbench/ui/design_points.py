"""Tasarım Noktaları tablosu (DP0 = geçerli; DP1..n). Satırlar DP, sütunlar parametreler."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont
from PySide6.QtWidgets import (QAbstractItemView, QHBoxLayout, QHeaderView, QLabel, QPushButton, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from . import model
from .icons import action_icon, state_icon

DP_STATE_TEXT = {"uptodate": "Güncel", "update": "Güncellenmeli", "failed": "Başarısız",
                 "pending": "Çalışıyor", "interrupted": "Kesildi"}
DP_STATE_ICON = {"uptodate": "uptodate", "update": "update", "failed": "failed", "pending": "pending",
                 "interrupted": "interrupted"}
ROLE_DP = Qt.UserRole + 1
ROLE_PID = Qt.UserRole + 2


class DesignPointsWidget(QWidget):
    statusMessage = Signal(str)

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.controller = controller
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(3)
        head = QLabel("Tasarım Noktaları Tablosu")
        f = QFont(head.font())
        f.setBold(True)
        head.setFont(f)
        head.setStyleSheet("padding:3px; background:#e9edf3; border:1px solid #c9ced6;")
        lay.addWidget(head)
        bar = QHBoxLayout()
        self.btn_add = QPushButton("Ekle")
        self.btn_dup = QPushButton("Çoğalt")
        self.btn_del = QPushButton("Sil")
        self.btn_cur = QPushButton("Geçerli Yap")
        self.btn_upd_sel = QPushButton(action_icon("update_project"), "Seçili DP'leri Güncelle")
        self.btn_upd_all = QPushButton(action_icon("update_dps"), "Tümünü Güncelle")
        for b, name in ((self.btn_add, "dpAdd"), (self.btn_dup, "dpDuplicate"), (self.btn_del, "dpDelete"),
                        (self.btn_cur, "dpMakeCurrent"), (self.btn_upd_sel, "dpUpdateSelected"),
                        (self.btn_upd_all, "dpUpdateAll")):
            b.setObjectName(name)
            bar.addWidget(b)
        bar.addStretch(1)
        lay.addLayout(bar)
        self.table = QTableWidget()
        self.table.setObjectName("designPointsTable")
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(22)
        self.table.setAlternatingRowColors(True)
        self.table.itemChanged.connect(self._changed)
        lay.addWidget(self.table)
        self.btn_add.clicked.connect(self.add_dp)
        self.btn_dup.clicked.connect(self.duplicate_selected)
        self.btn_del.clicked.connect(self.delete_selected)
        self.btn_cur.clicked.connect(self.make_current)
        self.btn_upd_sel.clicked.connect(self.update_selected)
        self.btn_upd_all.clicked.connect(lambda: controller.update_design_points(None))
        self._loading = False
        self.columns: list[tuple[str, str]] = []
        controller.projectEvent.connect(self._event)
        controller.projectReplaced.connect(self.reload)
        controller.busyChanged.connect(self._busy)
        self.reload()

    def _busy(self, on):
        for b in (self.btn_add, self.btn_dup, self.btn_del, self.btn_cur, self.btn_upd_sel, self.btn_upd_all):
            b.setEnabled(not on)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers if on else
                                   QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed |
                                   QAbstractItemView.AnyKeyPressed)
        self.reload()

    def _event(self, ev, data):
        if ev in ("parameters", "design_points", "project_loaded", "renamed", "system_removed"):
            self.reload()

    def reload(self):
        if self.table.state() == QAbstractItemView.EditingState:
            return
        self._loading = True
        try:
            p = self.controller.project
            pars = list(p.parameters.values())
            order = {"input": 0, "output": 1, "derived": 2}
            pars.sort(key=lambda x: (order.get(x.direction, 3), int(x.id[1:]) if x.id[1:].isdigit() else 0))
            self.columns = [("name", "Ad")] + [(x.id, x) for x in pars] + [("state", "Durum"),
                                                                            ("retain", "Veriyi sakla"),
                                                                            ("note", "Not")]
            sel = {it.row() for it in self.table.selectedItems()}
            self.table.clear()
            self.table.setColumnCount(len(self.columns))
            self.table.setRowCount(len(p.design_points))
            for c, (key, meta) in enumerate(self.columns):
                if isinstance(meta, str):
                    hi = QTableWidgetItem(meta)
                else:
                    unit = f" [{meta.unit}]" if meta.unit else ""
                    hi = QTableWidgetItem(f"{meta.id} - {meta.name}{unit}")
                    hi.setToolTip({"input": "Girdi", "output": "Çıktı", "derived": "Türetilmiş"}.get(meta.direction,
                                                                                                     ""))
                    if meta.direction != "input":
                        hi.setForeground(QColor("#2b2466"))
                self.table.setHorizontalHeaderItem(c, hi)
            out_bg = QBrush(QColor("#f1f0fa"))
            for r, dp in enumerate(p.design_points):
                for c, (key, meta) in enumerate(self.columns):
                    if key == "name":
                        it = QTableWidgetItem(dp.name + ("  (geçerli)" if r == 0 else ""))
                        it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                        if r == 0:
                            f = QFont(it.font())
                            f.setBold(True)
                            it.setFont(f)
                    elif key == "state":
                        st = str(getattr(dp.state, "value", dp.state))
                        it = QTableWidgetItem(DP_STATE_TEXT.get(st, st))
                        it.setIcon(state_icon(DP_STATE_ICON.get(st, "update")))
                        it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                        if getattr(dp, "message", ""):
                            it.setToolTip(dp.message)
                    elif key == "retain":
                        it = QTableWidgetItem("")
                        it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsUserCheckable)
                        it.setCheckState(Qt.Checked if dp.retain else Qt.Unchecked)
                    elif key == "note":
                        it = QTableWidgetItem(getattr(dp, "message", "") or getattr(dp, "source", "") or "")
                        it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                    else:
                        v = dp.values.get(key)
                        if r == 0 and meta.direction == "input" and v is None:
                            v = meta.value
                        it = QTableWidgetItem(model.fmt_value(v))
                        it.setData(ROLE_PID, key)
                        if meta.direction == "input":
                            it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsEditable)
                        else:
                            it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                            it.setBackground(out_bg)
                        it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                    it.setData(ROLE_DP, dp.name)
                    self.table.setItem(r, c, it)
            hh = self.table.horizontalHeader()
            hh.setSectionResizeMode(QHeaderView.ResizeToContents)
            hh.setStretchLastSection(True)
            for r in sel:
                if r < self.table.rowCount():
                    self.table.selectRow(r)
        finally:
            self._loading = False

    def _changed(self, item: QTableWidgetItem):
        if self._loading:
            return
        dp = item.data(ROLE_DP)
        c = item.column()
        key = self.columns[c][0] if c < len(self.columns) else None
        if key == "retain":
            self.controller.dp_op("Veriyi sakla", "set_dp_retain", dp, item.checkState() == Qt.Checked)
        elif key and key.startswith("P"):
            self.controller.dp_op("DP değeri", "set_dp_value", dp, key, model.parse_value(item.text()))
            self.reload()

    def selected_names(self) -> list[str]:
        rows = sorted({it.row() for it in self.table.selectedItems()})
        p = self.controller.project
        return [p.design_points[r].name for r in rows if r < len(p.design_points)]

    def add_dp(self):
        return self.controller.dp_op("DP eklenemedi", "add_design_point")

    def duplicate_selected(self):
        for n in self.selected_names() or ["DP0"]:
            self.controller.dp_op("DP çoğaltılamadı", "duplicate_design_point", n)

    def delete_selected(self):
        for n in self.selected_names():
            if n != "DP0":
                self.controller.dp_op("DP silinemedi", "remove_design_point", n)

    def make_current(self):
        names = self.selected_names()
        if names:
            self.controller.dp_op("Geçerli yapılamadı", "set_current_design_point", names[0])

    def update_selected(self):
        names = self.selected_names()
        if names:
            self.controller.update_design_points(names)
        else:
            self.statusMessage.emit("Önce tasarım noktası seçin")
