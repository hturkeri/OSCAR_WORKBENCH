"""Mesajlar paneli: updater/motor günlük satırları (düzey, zaman, kaynak, metin)."""
from __future__ import annotations

import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QHBoxLayout, QHeaderView, QPushButton, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from .icons import state_icon

LEVEL_ICON = {"error": "failed", "warning": "attention", "info": "uptodate"}
LEVEL_TEXT = {"error": "Hata", "warning": "Uyarı", "info": "Bilgi"}
#: makine satırları (polyMesher yüz listesi vb.): panele ve çökme günlüğüne yazılmaz, binlercesi arayüzü tıkıyordu
MACHINE_PREFIXES = ("FACE ", "FACEVOL ", "MATCH ", "BBOX ", "VOLUME ")
FLUSH_MS = 150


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
        # sabit/elle genişlik: ResizeToContents her satırda tüm sütunu ölçüyordu (uzun koşularda arayüz tıkanması)
        hh.setSectionResizeMode(0, QHeaderView.Fixed)
        hh.resizeSection(0, 70)
        hh.setSectionResizeMode(1, QHeaderView.Fixed)
        hh.resizeSection(1, 70)
        hh.setSectionResizeMode(2, QHeaderView.Interactive)
        hh.resizeSection(2, 60)
        hh.setSectionResizeMode(3, QHeaderView.Stretch)
        lay.addLayout(bar)
        lay.addWidget(self.table)
        # satırlar biriktirilip FLUSH_MS'de bir toplu eklenir (satır başına ekleme + kaydırma arayüzü tıkıyordu)
        self._pending: list[tuple[str, str, str, str]] = []
        self._flush_timer = QTimer(self)
        self._flush_timer.setSingleShot(True)
        self._flush_timer.setInterval(FLUSH_MS)
        self._flush_timer.timeout.connect(self.flush)

    def add(self, level: str, text: str):
        """level: 'info'|'warning'|'error' ya da kaynak hücre uid'i (ör. 'A3')."""
        lines = [ln for ln in (text.splitlines() or [""]) if not ln.startswith(MACHINE_PREFIXES)]
        if not lines:
            return
        try:
            from workbench import crashlog
            crashlog.write(level, "\n".join(lines))
        except Exception:  # noqa: BLE001
            pass
        lv = level.lower()
        source = ""
        if lv not in LEVEL_TEXT:
            source = level
            low = text.lower()
            lv = "error" if ("hata" in low or "error" in low or "fail" in low) else \
                 ("warning" if ("uyarı" in low or "warn" in low) else "info")
        stamp = time.strftime("%H:%M:%S")
        for line in lines:
            self._pending.append((lv, stamp, source, line))
        if lv == "error":
            self.flush()            # hatalar hemen görünsün
        elif not self._flush_timer.isActive():
            self._flush_timer.start()

    def flush(self):
        """Biriken satırları tek seferde tabloya ekle (en çok MAX_ROWS satır tutulur)."""
        self._flush_timer.stop()
        if not self._pending:
            return
        batch, self._pending = self._pending[-self.MAX_ROWS:], []
        t = self.table
        t.setUpdatesEnabled(False)
        try:
            extra = t.rowCount() + len(batch) - self.MAX_ROWS
            if extra > 0:
                for _ in range(min(extra, t.rowCount())):
                    t.removeRow(0)
            r0 = t.rowCount()
            t.setRowCount(r0 + len(batch))
            hide = self.only_problems.isChecked()
            for k, (lv, stamp, source, line) in enumerate(batch):
                r = r0 + k
                it = QTableWidgetItem(LEVEL_TEXT[lv])
                it.setIcon(state_icon(LEVEL_ICON[lv]))
                it.setData(Qt.UserRole, lv)
                t.setItem(r, 0, it)
                t.setItem(r, 1, QTableWidgetItem(stamp))
                t.setItem(r, 2, QTableWidgetItem(source))
                m = QTableWidgetItem(line)
                if lv == "error":
                    m.setForeground(QColor("#b00020"))
                elif lv == "warning":
                    m.setForeground(QColor("#8a5a00"))
                t.setItem(r, 3, m)
                if hide and lv == "info":
                    t.setRowHidden(r, True)
        finally:
            t.setUpdatesEnabled(True)
        t.scrollToBottom()

    def _apply_filter(self, on):
        for r in range(self.table.rowCount()):
            lv = self.table.item(r, 0).data(Qt.UserRole)
            self.table.setRowHidden(r, bool(on and lv == "info"))

    def clear(self):
        self._pending.clear()
        self.table.setRowCount(0)

    def text(self) -> str:
        self.flush()
        rows = []
        for r in range(self.table.rowCount()):
            rows.append("\t".join(self.table.item(r, c).text() for c in range(4)))
        return "\n".join(rows)
