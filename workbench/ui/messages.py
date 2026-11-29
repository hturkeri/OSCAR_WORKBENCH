"""Mesajlar paneli: updater/motor günlük satırları (düzey, zaman, kaynak, metin)."""
from __future__ import annotations

import time

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QHBoxLayout, QHeaderView, QPushButton, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from .icons import state_icon

LEVEL_ICON = {"error": "failed", "warning": "attention", "info": "uptodate"}
LEVEL_TEXT = {"error": "Hata", "warning": "Uyarı", "info": "Bilgi"}


class MessagesPanel(QWidget):
    MAX_ROWS = 5000

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        lay.setSpacing(2)
        bar = QHBoxLayout()
        self.only_problems = QCheckBox("Yalnız uyarı/hata")
        self.only_problems.toggled.connect(self._apply_filter)
        clear = QPushButton("Temizle")
        clear.clicked.connect(self.clear)
        bar.addWidget(self.only_problems)
        bar.addStretch(1)
        bar.addWidget(clear)
        self.table = QTableWidget(0, 4)
        self.table.setObjectName("messagesTable")
        self.table.setHorizontalHeaderLabels(["Tür", "Zaman", "Kaynak", "Mesaj"])
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(20)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.Stretch)
        lay.addLayout(bar)
        lay.addWidget(self.table)

    def add(self, level: str, text: str):
        try:
            from workbench import crashlog
            crashlog.write(level, text)
        except Exception:  # noqa: BLE001
            pass
        """level: 'info'|'warning'|'error' ya da kaynak hücre uid'i (ör. 'A3')."""
        lv = level.lower()
        source = ""
        if lv not in LEVEL_TEXT:
            source = level
            low = text.lower()
            lv = "error" if ("hata" in low or "error" in low or "fail" in low) else \
                 ("warning" if ("uyarı" in low or "warn" in low) else "info")
        for line in (text.splitlines() or [""]):
            r = self.table.rowCount()
            if r >= self.MAX_ROWS:
                self.table.removeRow(0)
                r -= 1
            self.table.insertRow(r)
            it = QTableWidgetItem(LEVEL_TEXT[lv])
            it.setIcon(state_icon(LEVEL_ICON[lv]))
            it.setData(Qt.UserRole, lv)
            self.table.setItem(r, 0, it)
            self.table.setItem(r, 1, QTableWidgetItem(time.strftime("%H:%M:%S")))
            self.table.setItem(r, 2, QTableWidgetItem(source))
            m = QTableWidgetItem(line)
            if lv == "error":
                m.setForeground(QColor("#b00020"))
            elif lv == "warning":
                m.setForeground(QColor("#8a5a00"))
            self.table.setItem(r, 3, m)
            if self.only_problems.isChecked() and lv == "info":
                self.table.setRowHidden(r, True)
        self.table.scrollToBottom()

    def _apply_filter(self, on):
        for r in range(self.table.rowCount()):
            lv = self.table.item(r, 0).data(Qt.UserRole)
            self.table.setRowHidden(r, bool(on and lv == "info"))

    def clear(self):
        self.table.setRowCount(0)

    def text(self) -> str:
        rows = []
        for r in range(self.table.rowCount()):
            rows.append("\t".join(self.table.item(r, c).text() for c in range(4)))
        return "\n".join(rows)
