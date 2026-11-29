"""Araç Kutusu (Toolbox): gruplu, sürüklenebilir sistem şablonları."""
from __future__ import annotations

from PySide6.QtCore import QMimeData, Qt, Signal
from PySide6.QtGui import QColor, QDrag, QFont, QPainter, QPixmap
from PySide6.QtWidgets import QAbstractItemView, QLineEdit, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget

from . import model
from .icons import template_icon
from .schematic import MIME_TEMPLATE

ROLE_TID = Qt.UserRole + 1


class ToolboxTree(QTreeWidget):
    templateActivated = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("toolboxTree")
        self.setHeaderHidden(True)
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragOnly)
        self.setRootIsDecorated(True)
        self.setIndentation(14)
        self.setUniformRowHeights(True)
        self.itemDoubleClicked.connect(self._dbl)
        self.populate()

    def populate(self):
        self.clear()
        bold = QFont(self.font())
        bold.setBold(True)
        for group, items in model.toolbox_groups():
            g = QTreeWidgetItem([group])
            g.setFont(0, bold)
            g.setFlags(Qt.ItemIsEnabled)
            g.setBackground(0, QColor("#e9edf3"))
            if group == model.TOOLS_GROUP:
                # Tasarım Araçları: bileşen tasarım yazılımları (geometri + isterler üretir); ayrı renkli başlık
                g.setBackground(0, QColor("#fbe9d6"))
                g.setForeground(0, QColor("#7a3d0a"))
                g.setToolTip(0, "Bileşen tasarım araçları: şemaya sürükleyip bir Akış Analizi sisteminin Geometri "
                                "hücresine bırakın — geometri ve parametreler (isterler dahil) araçtan gelir. "
                                "Sürüklenmezse Workbench her zamanki gibi çalışır.")
            self.addTopLevelItem(g)
            for tmpl in items:
                tid = model._tmpl_id(tmpl)
                it = QTreeWidgetItem([model.template_title(tid)])
                it.setIcon(0, template_icon(tid))
                it.setData(0, ROLE_TID, tid)
                desc = getattr(tmpl, "description", "") or ""
                cells = ", ".join(model.cell_title(c) for c in model.template_cells(tid))
                hint = ("Bir Swirler Tasarımı hücresinin üzerine bırakın (isterleri bağlanır) ya da boş alana "
                        "bırakın (bağımsız)." if tid == "requirements" else
                        "Bir Geometri hücresinin üzerine bırakın (bağlanır) ya da boş alana bırakın (bağımsız)."
                        if model.is_tool_template(tid) else "Sürükleyip şemaya bırakın ya da çift tıklayın.")
                it.setToolTip(0, f"{desc}\nHücreler: {cells}\n{hint}")
                it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsDragEnabled)
                g.addChild(it)
            g.setExpanded(True)

    def item_for(self, tid: str) -> QTreeWidgetItem | None:
        for i in range(self.topLevelItemCount()):
            g = self.topLevelItem(i)
            for j in range(g.childCount()):
                if g.child(j).data(0, ROLE_TID) == tid:
                    return g.child(j)
        return None

    def _dbl(self, item, _col):
        tid = item.data(0, ROLE_TID)
        if tid:
            self.templateActivated.emit(tid)

    def mimeData(self, items):
        md = QMimeData()
        for it in items:
            tid = it.data(0, ROLE_TID)
            if tid:
                md.setData(MIME_TEMPLATE, tid.encode("utf-8"))
                md.setText(tid)
                break
        return md

    def mimeTypes(self):
        return [MIME_TEMPLATE]

    def startDrag(self, actions):
        it = self.currentItem()
        tid = it.data(0, ROLE_TID) if it else None
        if not tid:
            return
        drag = QDrag(self)
        drag.setMimeData(self.mimeData([it]))
        pm = QPixmap(200, 24)
        pm.fill(QColor(255, 255, 255, 0))
        p = QPainter(pm)
        p.setPen(QColor("#7d8692"))
        p.setBrush(QColor(240, 244, 250, 230))
        p.drawRect(0, 0, 199, 23)
        template_icon(tid).paint(p, 4, 4, 16, 16)
        p.setPen(QColor("#1a1a1a"))
        p.drawText(26, 0, 170, 24, Qt.AlignVCenter, model.template_title(tid))
        p.end()
        drag.setPixmap(pm)
        drag.exec(Qt.CopyAction)


class ToolboxWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        lay.setSpacing(2)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Ara…")
        self.filter.setClearButtonEnabled(True)
        self.tree = ToolboxTree()
        lay.addWidget(self.filter)
        lay.addWidget(self.tree)
        self.filter.textChanged.connect(self._filter)

    def _filter(self, text):
        t = text.lower().strip()
        for i in range(self.tree.topLevelItemCount()):
            g = self.tree.topLevelItem(i)
            any_vis = False
            for j in range(g.childCount()):
                ch = g.child(j)
                vis = not t or t in ch.text(0).lower()
                ch.setHidden(not vis)
                any_vis |= vis
            g.setHidden(not any_vis)
