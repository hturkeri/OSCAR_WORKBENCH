"""Tasarım hesap sonuçları ve kontrol mesajları paneli."""
from __future__ import annotations

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QBrush, QColor, QFont
from PyQt5.QtWidgets import (QHeaderView, QLabel, QListWidget, QListWidgetItem, QSplitter, QTreeWidget,
                             QTreeWidgetItem, QVBoxLayout, QWidget)

LEVEL_STYLE = {
    "error": ("✖", QColor("#b3261e"), "Hata"),
    "warn": ("▲", QColor("#b06000"), "Uyarı"),
    "info": ("●", QColor("#2b5fa8"), "Bilgi"),
}


class ResultsPanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        split = QSplitter(Qt.Vertical)
        lay.addWidget(split)

        top = QWidget()
        tl = QVBoxLayout(top)
        tl.setContentsMargins(0, 0, 0, 0)
        hdr = QLabel("<b>Ön boyutlandırma sonuçları</b>")
        tl.addWidget(hdr)
        self.tree = QTreeWidget()
        self.tree.setColumnCount(3)
        self.tree.setHeaderLabels(["Büyüklük", "Değer", "Birim"])
        self.tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.tree.header().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.tree.header().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.tree.header().setStretchLastSection(False)
        self.tree.setAlternatingRowColors(True)
        self.tree.setUniformRowHeights(False)
        self.tree.setWordWrap(True)
        self.tree.setIndentation(12)
        self.tree.setTextElideMode(Qt.ElideNone)
        tl.addWidget(self.tree)
        split.addWidget(top)

        bot = QWidget()
        bl = QVBoxLayout(bot)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.addWidget(QLabel("<b>Kontroller</b>"))
        self.issues = QListWidget()
        self.issues.setWordWrap(True)
        bl.addWidget(self.issues)
        split.addWidget(bot)
        split.setSizes([520, 220])
        self._expanded = {}

    def update_report(self, rep, model_info=None) -> None:
        for i in range(self.tree.topLevelItemCount()):
            it = self.tree.topLevelItem(i)
            self._expanded[it.text(0)] = it.isExpanded()
        self.tree.clear()
        groups = {}
        bold = QFont()
        bold.setBold(True)
        for r in rep.results:
            g = groups.get(r.group)
            if g is None:
                g = QTreeWidgetItem([r.group, "", ""])
                g.setFont(0, bold)
                g.setFirstColumnSpanned(True)
                self.tree.addTopLevelItem(g)
                groups[r.group] = g
            it = QTreeWidgetItem([r.label, r.text(), r.unit])
            it.setTextAlignment(1, Qt.AlignRight | Qt.AlignVCenter)
            if r.note:
                tip = f"{r.label}\nReferans/not: {r.note}"
                for c in range(3):
                    it.setToolTip(c, tip)
                it.setForeground(0, QBrush(QColor("#1d2433")))
            g.addChild(it)
        if model_info:
            g = QTreeWidgetItem(["Katı model", "", ""])
            g.setFont(0, bold)
            self.tree.addTopLevelItem(g)
            for k, lbl, unit, fmt in model_info:
                g.addChild(QTreeWidgetItem([lbl, fmt, unit]))
        for i in range(self.tree.topLevelItemCount()):
            it = self.tree.topLevelItem(i)
            it.setExpanded(self._expanded.get(it.text(0), True))

        self.issues.clear()
        if not rep.issues:
            it = QListWidgetItem("✔  Geometrik kontroller geçti.")
            it.setForeground(QBrush(QColor("#1e7b34")))
            self.issues.addItem(it)
        order = {"error": 0, "warn": 1, "info": 2}
        for lv, msg in sorted(rep.issues, key=lambda x: order[x[0]]):
            sym, col, name = LEVEL_STYLE[lv]
            it = QListWidgetItem(f"{sym}  {name}: {msg}")
            it.setForeground(QBrush(col))
            self.issues.addItem(it)
