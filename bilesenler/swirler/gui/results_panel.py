"""Tasarım hesap sonuçları ve kontrol mesajları paneli."""
from __future__ import annotations

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QBrush, QColor, QFont
from PyQt5.QtWidgets import (QHeaderView, QLabel, QListWidget, QListWidgetItem, QSplitter, QTreeWidget,
                             QTreeWidgetItem, QVBoxLayout, QWidget)

OK_COLOR = QColor("#1e7b34")
OFF_COLOR = QColor("#8a8f98")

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

        mid = QWidget()
        ml = QVBoxLayout(mid)
        ml.setContentsMargins(0, 0, 0, 0)
        self.req_header = QLabel("<b>İsterler</b>")
        ml.addWidget(self.req_header)
        self.req_tree = QTreeWidget()
        self._req_ids = {}  # ister anahtarı → Workbench ister kimliği (boşsa Kimlik sütunu yok)
        self._setup_req_columns()
        self.req_tree.setRootIsDecorated(False)
        self.req_tree.setAlternatingRowColors(True)
        self.req_tree.setIndentation(0)
        ml.addWidget(self.req_tree)
        split.addWidget(mid)

        bot = QWidget()
        bl = QVBoxLayout(bot)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.addWidget(QLabel("<b>Kontroller</b>"))
        self.issues = QListWidget()
        self.issues.setWordWrap(True)
        bl.addWidget(self.issues)
        split.addWidget(bot)
        split.setSizes([400, 190, 180])
        self._expanded = {}

    def _setup_req_columns(self) -> None:
        heads = ["İster", "Değer", "Sınır", "Pay", ""]
        if self._req_ids:
            heads.insert(0, "Kimlik")
        self.req_tree.setColumnCount(len(heads))
        self.req_tree.setHeaderLabels(heads)
        hh = self.req_tree.header()
        name_col = 1 if self._req_ids else 0
        for c in range(len(heads)):
            hh.setSectionResizeMode(c, QHeaderView.Stretch if c == name_col else QHeaderView.ResizeToContents)
        hh.setStretchLastSection(False)

    def set_requirement_ids(self, ids) -> None:
        """Workbench ister kimlikleri (ister anahtarı → kimlik); verilince İsterler tablosuna Kimlik sütunu eklenir."""
        self._req_ids = {str(k): str(v) for k, v in (ids or {}).items() if v}
        self._setup_req_columns()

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

        self._update_requirements(rep)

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

    def _update_requirements(self, rep) -> None:
        """İsterler: değer / sınır / pay / ✓✗ (ihlal turuncu uyarı rengi, devre dışı gri)."""
        self.req_tree.clear()
        reqs = getattr(rep, "requirements", []) or []
        n_on = sum(1 for q in reqs if q.enabled)
        n_bad = sum(1 for q in reqs if q.enabled and not q.ok)
        if n_bad:
            self.req_header.setText(f"<b>İsterler</b> — <span style='color:#b06000'>{n_bad} / {n_on} "
                                    "sağlanmıyor</span>")
        else:
            self.req_header.setText(f"<b>İsterler</b> — <span style='color:#1e7b34'>{n_on} / {n_on} "
                                    "sağlanıyor</span>")
        for q in reqs:
            unit = f" {q.unit}" if q.unit else ""
            if not q.enabled:
                sym, col, state = "–", OFF_COLOR, "devre dışı"
            elif q.ok:
                sym, col, state = "✓", OK_COLOR, "sağlanıyor"
            else:
                sym, col, state = "✗", LEVEL_STYLE["warn"][1], "sağlanmıyor (uyarı)"
            ident = self._req_ids.get(q.key, "")
            cells = [q.label, q.value_text() + unit, q.limit_text() + unit, q.margin_text(), sym]
            if self._req_ids:
                cells.insert(0, ident)
            off = 1 if self._req_ids else 0
            ncol = len(cells)
            it = QTreeWidgetItem(cells)
            for c in (1 + off, 2 + off, 3 + off):
                it.setTextAlignment(c, Qt.AlignRight | Qt.AlignVCenter)
            it.setTextAlignment(4 + off, Qt.AlignCenter)
            it.setForeground(4 + off, QBrush(col))
            if not q.enabled:
                for c in range(ncol):
                    it.setForeground(c, QBrush(OFF_COLOR))
            elif not q.ok:
                it.setForeground(3 + off, QBrush(col))
            tip = f"{q.label}: {state}\nDeğer {q.value_text()}{unit}, sınır {q.limit_text()}{unit}, pay {q.margin_text()}{unit}"
            if ident:
                tip = f"İster kimliği: {ident}\n" + tip
            if q.note:
                tip += f"\n{q.note}"
            for c in range(ncol):
                it.setToolTip(c, tip)
            self.req_tree.addTopLevelItem(it)
