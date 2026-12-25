"""Proje Şeması (Project Schematic) — QGraphicsScene/QGraphicsView.

Sistem blokları, hücre satırları, bağlantılar (share/transfer/param/dx), Parametre Kümesi çubuğu,
araç kutusundan bırakma hedefleri (Paylaş / Veri aktar) ve hücreden hücreye bağlantı sürükleme.
"""
from __future__ import annotations

import math

import shiboken6

from PySide6.QtCore import QLineF, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QAction, QBrush, QColor, QCursor, QFont, QFontMetricsF, QKeySequence, QLinearGradient,
                           QPainter,
                           QPainterPath, QPainterPathStroker, QPen, QPolygonF, QTransform)
from PySide6.QtWidgets import (QApplication, QGraphicsItem, QGraphicsObject, QGraphicsPathItem, QGraphicsRectItem,
                               QGraphicsScene, QGraphicsSimpleTextItem, QGraphicsTextItem, QGraphicsView, QMenu,
                               QStyleOptionGraphicsItem)

from workbench.core import yerel_guncelleme as yg

from . import model
from .icons import (STATE_TEXT, norm_state, norm_type, paint_cell_type, paint_pack_icon, paint_state,
                    paint_template)

MIME_TEMPLATE = "application/x-mtag-template"

BLOCK_W = 196.0
HEADER_H = 24.0
ROW_H = 22.0
NUM_W = 22.0
GRID = 20.0
LINK_COLOR = QColor("#0b3d91")
SEL_COLOR = QColor("#e8590c")
OK_GREEN = QColor("#2e9d3a")
BAD_RED = QColor("#d93025")
REQ_ORANGE = QColor("#e8590c")        # İsterler → tasarım aracı bağlantısı (kesik turuncu)
PARAM_ROW = "__params__"


def ui_font(px=12, bold=False) -> QFont:
    f = QFont(QApplication.font())
    f.setPixelSize(px)
    f.setBold(bold)
    return f


# =========================================================================== hücre satırı
class CellItem(QGraphicsObject):
    """Sistem bloğundaki tek bir satır: numara | simge | ad | durum."""

    def __init__(self, sys_item: "SystemItem", uid: str, row: int):
        super().__init__(sys_item)
        self.uid = uid               # PARAM_ROW = sanal "Parametreler" satırı
        self.row = row
        self.highlight: str | None = None  # "ok" | "bad" | None
        self._press = None
        self._dragging = False
        self._hover = False
        self.setFlag(QGraphicsItem.ItemIsSelectable, True)
        self.setAcceptHoverEvents(True)
        self.setPos(0, HEADER_H + row * ROW_H)
        self.setZValue(1)

    @property
    def sys_item(self) -> "SystemItem":
        # Ebeveyne Python geri-referansı tutulmaz (döngü -> GC'nin öğeleri rastgele anda silmesi; bkz. rebuild)
        return self.parentItem()  # type: ignore[return-value]

    @property
    def virtual(self) -> bool:
        return self.uid == PARAM_ROW

    @property
    def scene_(self) -> "SchematicScene":
        return self.scene()  # type: ignore[return-value]

    def cell(self):
        return None if self.virtual else self.scene_.project.cells.get(self.uid)

    def boundingRect(self) -> QRectF:
        return QRectF(0, 0, BLOCK_W, ROW_H)

    def paint(self, p: QPainter, opt: QStyleOptionGraphicsItem, w=None):
        r = self.boundingRect()
        cell = self.cell()
        bg = QColor("white")
        if self.isSelected():
            bg = QColor("#cfe3ff")
        elif self._hover:
            bg = QColor("#eef5ff")
        p.fillRect(r, bg)
        # numara sütunu
        p.fillRect(QRectF(0, 0, NUM_W, ROW_H), QColor("#e3e6ea"))
        p.setPen(QPen(QColor("#c3c8cf"), 1))
        p.drawLine(QPointF(NUM_W, 0), QPointF(NUM_W, ROW_H))
        p.drawLine(QPointF(0, ROW_H), QPointF(BLOCK_W, ROW_H))
        p.setFont(ui_font(11))
        p.setPen(QColor("#333"))
        p.drawText(QRectF(0, 0, NUM_W, ROW_H), Qt.AlignCenter, str(self.row + 1))
        # simge
        ctype = "parameters" if self.virtual else (cell.type if cell else "")
        paint_cell_type(p, QRectF(NUM_W + 4, 3, 16, 16), ctype)
        # ad
        title = "Parametreler" if self.virtual else (model.cell_label(cell) if cell else self.uid)
        shared = (not self.virtual) and cell is not None and cell.system != self.sys_item.sid
        p.setFont(ui_font(12))
        p.setPen(QColor("#1a1a1a"))
        fm = QFontMetricsF(p.font())
        tx = NUM_W + 24
        avail = BLOCK_W - tx - 24
        p.drawText(QRectF(tx, 0, avail, ROW_H), Qt.AlignVCenter | Qt.AlignLeft,
                   fm.elidedText(title, Qt.ElideRight, avail))
        if shared:
            # paylaşılan hücre: sağ alt köşede küçük kare işareti
            p.setPen(QPen(LINK_COLOR, 1))
            p.setBrush(QColor("#d6e4ff"))
            p.drawRect(QRectF(BLOCK_W - 27, ROW_H - 8, 5, 5))
        # durum
        if not self.virtual and cell is not None:
            paint_state(p, QRectF(BLOCK_W - 20, 3, 16, 16), cell.state)
            self._paint_dx_badge(p, cell)
            self._paint_req_badge(p, cell)
            self._paint_local_badge(p, cell)
        elif self.virtual:
            p.setPen(QPen(QColor("#888"), 1))
            p.drawText(QRectF(BLOCK_W - 22, 0, 18, ROW_H), Qt.AlignCenter, "")
        if self.highlight:
            col = OK_GREEN if self.highlight == "ok" else BAD_RED
            p.setPen(QPen(col, 2.2))
            p.setBrush(Qt.NoBrush)
            p.drawRect(r.adjusted(1.1, 1.1, -1.1, -1.1))

    def _dx_run(self, cell):
        if norm_type(cell.type) not in ("doe", "optimization"):
            return None
        hub = getattr(self.scene_.controller, "dx_hub", None)
        st = hub.states.get(cell.uid) if hub is not None else None
        return st if st is not None and st.running else None

    def _paint_dx_badge(self, p: QPainter, cell):
        """Çalışan DX hücresi: yüzde rozeti + satır altında ince ilerleme çubuğu."""
        st = self._dx_run(cell)
        if st is None:
            return
        frac = st.fraction()
        txt = f"{int(round(frac * 100))}%"
        f = ui_font(10, True)
        p.setFont(f)
        w = QFontMetricsF(f).horizontalAdvance(txt) + 8
        r = QRectF(BLOCK_W - 24 - w, 4, w, 14)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#0b3d91"))
        p.drawRoundedRect(r, 7, 7)
        p.setPen(QColor("white"))
        p.drawText(r, Qt.AlignCenter, txt)
        p.fillRect(QRectF(NUM_W + 1, ROW_H - 3, BLOCK_W - NUM_W - 1, 2), QColor("#dbe7fb"))
        p.fillRect(QRectF(NUM_W + 1, ROW_H - 3, (BLOCK_W - NUM_W - 1) * frac, 2), QColor("#2f6fd0"))

    def _paint_local_badge(self, p: QPainter, cell):
        """Yerel Güncelleme kipindeki Ağ / Çözüm hücresi: durum simgesinin solunda küçük kip simgesi."""
        if not yg.cell_on(cell):
            return
        if not paint_pack_icon(p, QRectF(BLOCK_W - 40, 4, 14, 14), "local_update"):
            p.setPen(QPen(LINK_COLOR, 1.4))
            p.setBrush(QColor("#d6e4ff"))
            p.drawRoundedRect(QRectF(BLOCK_W - 39, 5, 12, 12), 2, 2)

    def _paint_req_badge(self, p: QPainter, cell):
        """İsterler hücresi: ihlal varsa turuncu '2/9 ✗' rozeti (hücre yine güncel ✓)."""
        if norm_type(cell.type) != "requirements":
            return
        st = (cell.outputs or {}).get("status") or {}
        nv, nt = int(st.get("n_viol") or 0), int(st.get("n_total") or 0)
        if not nv:
            return
        txt = f"{nv}/{nt} ✗"
        f = ui_font(10, True)
        p.setFont(f)
        w = QFontMetricsF(f).horizontalAdvance(txt) + 8
        r = QRectF(BLOCK_W - 24 - w, 4, w, 14)
        p.setPen(Qt.NoPen)
        p.setBrush(REQ_ORANGE)
        p.drawRoundedRect(r, 7, 7)
        p.setPen(QColor("white"))
        p.drawText(r, Qt.AlignCenter, txt)

    # ------------------------------------------------------------------ fare
    def hoverEnterEvent(self, e):
        self._hover = True
        cell = self.cell()
        if cell is not None:
            st = norm_state(cell.state)
            tip = f"{cell.uid} — {model.cell_label(cell)}\nDurum: {STATE_TEXT.get(st, st)}"
            run = self._dx_run(cell)
            if run is not None:
                tip += "\n" + run.summary()
            if cell.message:
                tip += f"\n{cell.message}"
            if cell.system != self.sys_item.sid:
                tip += f"\nPaylaşılan hücre (sahibi: {cell.system})"
            if yg.cell_on(cell):
                tip += ("\nYerel güncelleme: yalnız değişen bölge yeniden ağlanır" if cell.engine_id == yg.MESH_ENGINE
                        else "\nYerel güncelleme: önceki sonuçtan başlatılır")
            self.setToolTip(tip)
        else:
            self.setToolTip("Parametreler — çift tık: Parametre Kümesi görünümü")
        self.update()

    def hoverLeaveEvent(self, e):
        self._hover = False
        self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._press = e.scenePos()
            self._dragging = False
        super().mousePressEvent(e)
        e.accept()

    def mouseMoveEvent(self, e):
        if self._press is None or self.virtual:
            return
        if not self._dragging and (e.scenePos() - self._press).manhattanLength() >= QApplication.startDragDistance():
            self._dragging = True
            self.scene_.begin_link_drag(self.uid, self._press)
        if self._dragging:
            self.scene_.update_link_drag(e.scenePos())

    def mouseReleaseEvent(self, e):
        if self._dragging:
            self.scene_.end_link_drag(e.scenePos())
        self._dragging = False
        self._press = None
        super().mouseReleaseEvent(e)

    def mouseDoubleClickEvent(self, e):
        if self.virtual:
            self.scene_.openParameters.emit()
        else:
            self.scene_.cellActivated.emit(self.uid)
        e.accept()

    def contextMenuEvent(self, e):
        sc = self.scene_
        if not self.isSelected():
            sc.clearSelection()
            self.setSelected(True)
        menu = sc.param_row_menu() if self.virtual else sc.cell_menu(self.uid)
        menu.exec(e.screenPos())
        e.accept()

    # sahne koordinatlarında bağlantı uçları
    def right_anchor(self) -> QPointF:
        return self.mapToScene(QPointF(BLOCK_W, ROW_H / 2))

    def left_anchor(self) -> QPointF:
        return self.mapToScene(QPointF(0, ROW_H / 2))


# =========================================================================== sistem adı
class NameItem(QGraphicsTextItem):
    def __init__(self, sys_item: "SystemItem", title: str):
        super().__init__(title, sys_item)
        self.setFont(ui_font(12))
        self.setDefaultTextColor(QColor("#1a1a1a"))
        self.setTextInteractionFlags(Qt.NoTextInteraction)
        self._recenter()

    @property
    def sys_item(self) -> "SystemItem":
        return self.parentItem()  # type: ignore[return-value]

    def _recenter(self):
        self.setTextWidth(-1)
        w = self.boundingRect().width()
        if w > BLOCK_W + 40:
            self.setTextWidth(BLOCK_W + 40)
            w = BLOCK_W + 40
        self.setPos((BLOCK_W - w) / 2, self.sys_item.block_height() + 2)

    def start_edit(self):
        self.setTextInteractionFlags(Qt.TextEditorInteraction)
        self.setFocus(Qt.MouseFocusReason)
        cur = self.textCursor()
        cur.select(cur.SelectionType.Document)
        self.setTextCursor(cur)

    def mouseDoubleClickEvent(self, e):
        self.start_edit()
        e.accept()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.clearFocus()
            return
        if e.key() == Qt.Key_Escape:
            self.setPlainText(self.sys_item.title)
            self.clearFocus()
            return
        super().keyPressEvent(e)

    def focusOutEvent(self, e):
        super().focusOutEvent(e)
        self.setTextInteractionFlags(Qt.NoTextInteraction)
        cur = self.textCursor()
        cur.clearSelection()
        self.setTextCursor(cur)
        text = self.toPlainText().strip()
        sc = self.scene()
        if sc is not None and text and text != self.sys_item.title:
            sid = self.sys_item.sys_id
            ctl = sc.controller
            QTimer.singleShot(0, lambda: ctl.rename_system(sid, text))
        else:
            self.setPlainText(self.sys_item.title)
            self._recenter()


# =========================================================================== sistem bloğu
class SystemItem(QGraphicsObject):
    def __init__(self, scene: "SchematicScene", system):
        super().__init__()
        self.sys_id = system.id
        self.sid = system.id  # hücre sahipliği karşılaştırması için (Cell.system == System.id)
        self.template_id = system.template_id
        self.title = system.title
        self._moved_from = None
        self.setFlags(QGraphicsItem.ItemIsMovable | QGraphicsItem.ItemIsSelectable |
                      QGraphicsItem.ItemSendsGeometryChanges)
        self.setPos(QPointF(*system.pos))
        self.setZValue(2)
        project = scene.project
        self.cell_items: list[CellItem] = []
        for i, uid in enumerate(system.cells):
            self.cell_items.append(CellItem(self, uid, i))
        has_in, has_out = model.system_has_params(project, system)
        self.param_dirs = (has_in, has_out)
        self.param_row: CellItem | None = None
        if has_in or has_out:
            self.param_row = CellItem(self, PARAM_ROW, len(system.cells))
        self.name_item = NameItem(self, system.title)
        if model.is_retired_template(self.template_id):
            self.setToolTip(f"{model.template_title(self.template_id)}: emekli çözücü. Bu sistem çalışmaya devam eder; "
                            "yeni işlerde MiHAD (Corrected) kullanılır.")

    def n_rows(self):
        return len(self.cell_items) + (1 if self.param_row else 0)

    def block_height(self):
        return HEADER_H + self.n_rows() * ROW_H

    def boundingRect(self) -> QRectF:
        return QRectF(-2, -2, BLOCK_W + 4, self.block_height() + 4)

    def header_rect(self):
        return QRectF(0, 0, BLOCK_W, HEADER_H)

    def paint(self, p: QPainter, opt, w=None):
        h = self.block_height()
        # gölge
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 28))
        p.drawRect(QRectF(3, 3, BLOCK_W, h))
        # başlık
        g = QLinearGradient(0, 0, 0, HEADER_H)
        g.setColorAt(0, QColor("#f7f9fc"))
        g.setColorAt(1, QColor("#dfe5ee"))
        p.setBrush(QBrush(g))
        p.drawRect(self.header_rect())
        p.fillRect(QRectF(0, 0, NUM_W, HEADER_H), QColor("#c9ced6"))
        p.setFont(ui_font(12, bold=True))
        p.setPen(QColor("#1a1a1a"))
        p.drawText(QRectF(0, 0, NUM_W, HEADER_H), Qt.AlignCenter, self.sys_id)
        paint_template(p, QRectF(NUM_W + 4, 4, 16, 16), self.template_id)
        p.setFont(ui_font(12, bold=True))
        fm = QFontMetricsF(p.font())
        avail = BLOCK_W - NUM_W - 28
        p.drawText(QRectF(NUM_W + 24, 0, avail, HEADER_H), Qt.AlignVCenter | Qt.AlignLeft,
                   fm.elidedText(model.system_header(self.template_id), Qt.ElideRight, avail))
        # çerçeve
        sel = self.isSelected()
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(SEL_COLOR if sel else QColor("#7d8692"), 2.0 if sel else 1.0))
        p.drawRect(QRectF(0, 0, BLOCK_W, h))
        p.setPen(QPen(QColor("#9aa3ae"), 1))
        p.drawLine(QPointF(0, HEADER_H), QPointF(BLOCK_W, HEADER_H))

    def itemChange(self, change, value):
        if change == QGraphicsItem.ItemPositionChange and self.scene() is not None:
            sc: SchematicScene = self.scene()  # type: ignore[assignment]
            if sc.snap:
                v = QPointF(value)
                return QPointF(round(v.x() / 10) * 10, round(v.y() / 10) * 10)
        if change == QGraphicsItem.ItemPositionHasChanged and self.scene() is not None:
            self.scene().schedule_link_update()  # type: ignore[union-attr]
        return super().itemChange(change, value)

    def mousePressEvent(self, e):
        self._moved_from = QPointF(self.pos())
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        super().mouseReleaseEvent(e)
        if self._moved_from is not None and self.pos() != self._moved_from:
            sc: SchematicScene = self.scene()  # type: ignore[assignment]
            moved = {it.sys_id: (it.pos().x(), it.pos().y()) for it in sc.system_items.values()
                     if it.isSelected() or it is self}
            sc.commit_moves(moved)
        self._moved_from = None

    def mouseDoubleClickEvent(self, e):
        if e.pos().y() <= HEADER_H:
            self.name_item.start_edit()
        e.accept()

    def contextMenuEvent(self, e):
        sc: SchematicScene = self.scene()  # type: ignore[assignment]
        if not self.isSelected():
            sc.clearSelection()
            self.setSelected(True)
        sc.system_menu(self.sys_id).exec(e.screenPos())
        e.accept()

    def cell_items_uids(self) -> set:
        return {it.uid for it in self.cell_items}

    def row_item(self, uid) -> CellItem | None:
        for it in self.cell_items:
            if it.uid == uid:
                return it
        return None


# =========================================================================== bağlantılar
def ortho_path(a: QPointF, b: QPointF, stub=14.0, lane: float | None = None) -> QPainterPath:
    """Kaynağın sağ kenarından hedefin sol kenarına dirsekli yol."""
    path = QPainterPath(a)
    if b.x() - a.x() >= 2 * stub:
        xm = (a.x() + b.x()) / 2 if lane is None else lane
        xm = min(max(xm, a.x() + stub), b.x() - stub)
        path.lineTo(xm, a.y())
        path.lineTo(xm, b.y())
        path.lineTo(b)
    else:
        # hedef solda/üst üste: bloğun etrafından dolaş
        ymid = (a.y() + b.y()) / 2 if abs(a.y() - b.y()) > 2 * ROW_H else max(a.y(), b.y()) + 2 * ROW_H
        path.lineTo(a.x() + stub, a.y())
        path.lineTo(a.x() + stub, ymid)
        path.lineTo(b.x() - stub, ymid)
        path.lineTo(b.x() - stub, b.y())
        path.lineTo(b)
    return path


class LinkItem(QGraphicsPathItem):
    def __init__(self, link_id: str | None, kind: str, label: str = ""):
        super().__init__()
        self.link_id = link_id
        self.kind = kind
        self.label = label
        self.req = False             # İsterler → tasarım aracı (ister akışı): kesik turuncu çizgi
        self.start_marker = "none"   # "square" | "circle" | "arrow" | "none"
        self.end_marker = "none"
        self.end_dir = QPointF(1, 0)
        self.start_dir = QPointF(-1, 0)
        self.setZValue(0.5)
        self.setAcceptHoverEvents(True)
        if link_id:
            self.setFlag(QGraphicsItem.ItemIsSelectable, True)
        self._hover = False

    def set_geometry(self, path: QPainterPath, start_marker, end_marker):
        self.prepareGeometryChange()
        self.setPath(path)
        self.start_marker, self.end_marker = start_marker, end_marker
        n = path.elementCount()
        if n >= 2:
            e0, e1 = path.elementAt(0), path.elementAt(1)
            d = QPointF(e0.x - e1.x, e0.y - e1.y)
            self.start_dir = _unit(d)
            ea, eb = path.elementAt(n - 2), path.elementAt(n - 1)
            self.end_dir = _unit(QPointF(eb.x - ea.x, eb.y - ea.y))

    def shape(self):
        st = QPainterPathStroker()
        st.setWidth(9)
        return st.createStroke(self.path())

    def boundingRect(self):
        return super().boundingRect().adjusted(-8, -8, 8, 8)

    def paint(self, p: QPainter, opt, w=None):
        sel = self.isSelected()
        col = SEL_COLOR if sel else (QColor("#2457b8") if self._hover else LINK_COLOR)
        width = 2.4 if sel else 1.6
        p.setRenderHint(QPainter.Antialiasing, True)
        pen = QPen(col, width, Qt.SolidLine, Qt.FlatCap, Qt.MiterJoin)
        if self.kind == "param":
            pen.setColor(QColor("#4a3f9a") if not sel else SEL_COLOR)
        if self.req:
            pen.setColor(QColor("#b33c00") if (sel or self._hover) else REQ_ORANGE)
            pen.setStyle(Qt.DashLine)
            pen.setWidthF(2.4 if sel else 1.8)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawPath(self.path())
        n = self.path().elementCount()
        if n < 2:
            return
        e0 = self.path().elementAt(0)
        en = self.path().elementAt(n - 1)
        self._marker(p, QPointF(e0.x, e0.y), self.start_dir, self.start_marker, pen.color())
        self._marker(p, QPointF(en.x, en.y), self.end_dir, self.end_marker, pen.color())

    @staticmethod
    def _marker(p, pt: QPointF, direction: QPointF, kind: str, col: QColor):
        p.setPen(QPen(col, 1.2))
        if kind == "square":
            p.setBrush(QColor("white"))
            p.drawRect(QRectF(pt.x() - 4, pt.y() - 4, 8, 8))
            p.setBrush(col)
            p.drawRect(QRectF(pt.x() - 2, pt.y() - 2, 4, 4))
        elif kind == "circle":
            p.setBrush(col)
            p.drawEllipse(pt, 3.8, 3.8)
        elif kind == "arrow":
            d = direction
            nrm = QPointF(-d.y(), d.x())
            tip = pt
            base = tip - d * 9
            poly = QPolygonF([tip, base + nrm * 4.5, base - nrm * 4.5])
            p.setBrush(col)
            p.drawPolygon(poly)

    def hoverEnterEvent(self, e):
        self._hover = True
        self.setToolTip(self.label)
        self.update()

    def hoverLeaveEvent(self, e):
        self._hover = False
        self.update()

    def contextMenuEvent(self, e):
        if not self.link_id:
            return
        sc: SchematicScene = self.scene()  # type: ignore[assignment]
        sc.clearSelection()
        self.setSelected(True)
        sc.link_menu(self.link_id).exec(e.screenPos())
        e.accept()


def _unit(v: QPointF) -> QPointF:
    L = math.hypot(v.x(), v.y())
    return QPointF(1, 0) if L == 0 else QPointF(v.x() / L, v.y() / L)


# =========================================================================== Parametre Kümesi çubuğu
class ParamSetItem(QGraphicsObject):
    H = 26.0

    def __init__(self, scene: "SchematicScene"):
        super().__init__()
        self.width = 300.0
        self.setZValue(1.5)
        self.setFlag(QGraphicsItem.ItemIsSelectable, True)
        self.setAcceptHoverEvents(True)
        self.setToolTip("Parametre Kümesi — çift tık: Parametreler ve Tasarım Noktaları")

    def set_width(self, w):
        self.prepareGeometryChange()
        self.width = max(260.0, w)

    def boundingRect(self):
        return QRectF(-2, -2, self.width + 4, self.H + 4)

    def paint(self, p: QPainter, opt, w=None):
        r = QRectF(0, 0, self.width, self.H)
        g = QLinearGradient(0, 0, 0, self.H)
        g.setColorAt(0, QColor("#f3f1ff"))
        g.setColorAt(1, QColor("#d9d4f5"))
        p.setPen(QPen(SEL_COLOR if self.isSelected() else QColor("#5b52a3"), 2 if self.isSelected() else 1))
        p.setBrush(QBrush(g))
        p.drawRect(r)
        paint_cell_type(p, QRectF(6, 5, 16, 16), "parameters")
        p.setFont(ui_font(12, bold=True))
        p.setPen(QColor("#2b2466"))
        p.drawText(QRectF(28, 0, self.width - 32, self.H), Qt.AlignVCenter | Qt.AlignLeft, "Parametre Kümesi")

    def mouseDoubleClickEvent(self, e):
        self.scene().openParameters.emit()  # type: ignore[union-attr]
        e.accept()

    def contextMenuEvent(self, e):
        sc: SchematicScene = self.scene()  # type: ignore[assignment]
        sc.param_row_menu().exec(e.screenPos())
        e.accept()


# =========================================================================== bırakma hedefi
class DropTargetItem(QGraphicsRectItem):
    LABELS = {"share": "Paylaş", "transfer": "Veri aktar", "feed": "Buradan besle"}

    def __init__(self, kind: str, uid: str, rect: QRectF, label: str | None = None):
        super().__init__(rect)
        self.kind = kind
        self.uid = uid
        self.active = False
        self.setZValue(10)
        self.label = QGraphicsSimpleTextItem(label or self.LABELS.get(kind, kind), self)
        self.label.setFont(ui_font(10, bold=True))
        br = self.label.boundingRect()
        if kind in ("share", "feed"):
            self.label.setPos(rect.right() - br.width() - 24, rect.top() + (rect.height() - br.height()) / 2)
        else:
            self.label.setPos(rect.left() + (rect.width() - br.width()) / 2,
                              rect.top() + (rect.height() - br.height()) / 2)
        self.set_active(False)

    def set_active(self, on: bool):
        self.active = on
        col = OK_GREEN if on else BAD_RED
        fill = QColor(col)
        fill.setAlpha(70 if on else 38)
        self.setPen(QPen(col, 2.2 if on else 1.6))
        self.setBrush(fill)
        self.label.setBrush(QColor("#0d4d14") if on else QColor("#8b1a12"))


class DropTipItem(QGraphicsObject):
    """Bırakma ipucu: arka planlı etiket ("B2'yi A2 ile paylaş")."""

    def __init__(self):
        super().__init__()
        self.text = ""
        self.ok = False
        self.setZValue(30)

    def set_text(self, text, ok):
        self.prepareGeometryChange()
        self.text, self.ok = text, ok
        self.update()

    def _rect(self):
        fm = QFontMetricsF(ui_font(12, bold=True))
        return QRectF(0, 0, fm.horizontalAdvance(self.text) + 16, fm.height() + 8)

    def boundingRect(self):
        return self._rect().adjusted(-1, -1, 3, 3)

    def paint(self, p: QPainter, opt, w=None):
        r = self._rect()
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 40))
        p.drawRoundedRect(r.translated(2, 2), 4, 4)
        p.setPen(QPen(OK_GREEN if self.ok else QColor("#7d8692"), 1.2))
        p.setBrush(QColor("#f1fbf2") if self.ok else QColor("#fffef2"))
        p.drawRoundedRect(r, 4, 4)
        p.setFont(ui_font(12, bold=True))
        p.setPen(QColor("#0d4d14") if self.ok else QColor("#333"))
        p.drawText(r, Qt.AlignCenter, self.text)


# =========================================================================== sahne
class SchematicScene(QGraphicsScene):
    selectionInfo = Signal(str, str)     # ("cell"|"system"|"link"|"params"|"", anahtar)
    openParameters = Signal()
    cellActivated = Signal(str)          # çift tık -> ana pencere düzenleme akışı
    chooseExternal = Signal(str)         # Dış Veri: dosya seç
    statusMessage = Signal(str)
    actionRequested = Signal(str, str)   # (eylem, anahtar) -> ana pencere (diyalog gerektirenler)

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.snap = True
        self.system_items: dict[str, SystemItem] = {}
        self.link_items: list[LinkItem] = []
        self.param_bar = ParamSetItem(self)
        self.drop_items: list[DropTargetItem] = []
        self._drop_tip: DropTipItem | None = None
        self._drag_src: str | None = None
        self._drag_line: QGraphicsPathItem | None = None
        self._drag_hl: CellItem | None = None
        self._toolbox_drag = False
        self._in_rebuild = False
        self._rebuild_pending = False
        self._rebuild_timer = QTimer(self)
        self._rebuild_timer.setSingleShot(True)
        self._rebuild_timer.timeout.connect(self.rebuild)
        self._links_timer = QTimer(self)
        self._links_timer.setSingleShot(True)
        self._links_timer.timeout.connect(self.update_links)
        self.selectionChanged.connect(self._on_selection)
        controller.projectReplaced.connect(self.schedule_rebuild)
        controller.projectEvent.connect(self._on_event)
        hub = getattr(controller, "dx_hub", None)
        if hub is not None:
            hub.changed.connect(self._on_dx_changed)
            hub.runFinished.connect(self._on_dx_changed)
        self.setSceneRect(QRectF(-400, -300, 2400, 1600))
        self.rebuild()

    @property
    def project(self):
        return self.controller.project

    # ------------------------------------------------------------------ olaylar
    def _on_event(self, event, data):
        if event == "cell_state":
            uid = data.get("cell") if isinstance(data, dict) else None
            for it in self.system_items.values():
                for ci in it.cell_items:
                    if uid is None or ci.uid == uid:
                        ci.update()
            return
        if event in ("message",):
            return
        self.schedule_rebuild()

    def running_cells(self) -> list[str]:
        """Şu an koşan hücreler: güncellemesi süren (PENDING) hücreler ve çalışan DOE / optimizasyon hücreleri."""
        hub = getattr(self.controller, "dx_hub", None)
        dx = set(hub.active()) if hub is not None else set()
        return [uid for uid, c in list(self.project.cells.items()) if norm_state(c.state) == "pending" or uid in dx]

    def _on_dx_changed(self, uid):
        for it in self.system_items.values():
            for ci in it.cell_items:
                if ci.uid == uid:
                    ci.update()

    def schedule_rebuild(self):
        self._rebuild_timer.start(0)

    def schedule_link_update(self):
        self._links_timer.start(0)

    # ------------------------------------------------------------------ çizim
    def drawBackground(self, p: QPainter, rect: QRectF):
        p.fillRect(rect, QColor("#f5f7fa"))
        left = math.floor(rect.left() / GRID) * GRID
        top = math.floor(rect.top() / GRID) * GRID
        minor = QPen(QColor("#e6eaf0"), 0)
        major = QPen(QColor("#d8dee7"), 0)
        x = left
        while x < rect.right():
            p.setPen(major if int(round(x / GRID)) % 5 == 0 else minor)
            p.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))
            x += GRID
        y = top
        while y < rect.bottom():
            p.setPen(major if int(round(y / GRID)) % 5 == 0 else minor)
            p.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
            y += GRID

    # ------------------------------------------------------------------ yeniden kurma
    def _selection_keys(self):
        keys = set()
        for it in self.selectedItems():
            if isinstance(it, SystemItem):
                keys.add(("system", it.sys_id))
            elif isinstance(it, CellItem):
                keys.add(("cell", it.sys_item.sys_id, it.uid))
            elif isinstance(it, LinkItem) and it.link_id:
                keys.add(("link", it.link_id))
            elif isinstance(it, ParamSetItem):
                keys.add(("params",))
        return keys

    def _dispose(self, item):
        """Öğeyi sahneden çıkar ve C++ nesnesini HEMEN, deterministik olarak sil.

        Yalnız removeItem + Python referansını bırakmak, sahipliği Python'a verir; öğe ağacındaki referans
        döngüleri yüzünden C++ silmesi döngüsel GC'ye (rastgele bir bellek ayırma anına, ör. bir sonraki
        CellItem.__init__ içine) kalır ve shiboken'in adres->sarmalayıcı eşlemesi bayatlayarak çökme üretir.
        """
        if item is None:
            return
        try:
            if item.scene() is self:
                self.removeItem(item)
            shiboken6.delete(item)
        except RuntimeError:
            pass  # zaten silinmiş

    def _busy_interacting(self) -> bool:
        return self._drag_src is not None or self._toolbox_drag or self._in_rebuild

    def rebuild(self):
        """Şemayı modelden yeniden kur. Sürükleme/yeniden giriş sırasında çağrılırsa ertelenir."""
        self._rebuild_timer.stop()
        if self._busy_interacting():
            self._rebuild_pending = True
            if self._in_rebuild:
                self._rebuild_timer.start(0)
            return
        self._rebuild_pending = False
        self._in_rebuild = True
        keys = self._selection_keys()
        self.blockSignals(True)
        try:
            if self.param_bar.scene() is self:
                self.removeItem(self.param_bar)
            self.clear_drop_targets()
            self._links_timer.stop()
            old_sys = list(self.system_items.values())
            old_links = list(self.link_items)
            self.system_items.clear()
            self.link_items.clear()
            self._drag_hl = None
            for it in old_links + old_sys:
                self._dispose(it)
            for it in list(self.items()):      # beklenmeyen artık üst düzey öğeler
                if it.parentItem() is None:
                    self._dispose(it)
            p = self.project
            with p.lock:
                for s in model.ordered_systems(p):
                    item = SystemItem(self, s)
                    self.addItem(item)
                    self.system_items[s.id] = item
                self.addItem(self.param_bar)
                self._update_links_locked()
            for k in keys:
                if k[0] == "system" and k[1] in self.system_items:
                    self.system_items[k[1]].setSelected(True)
                elif k[0] == "cell" and k[1] in self.system_items:
                    ci = self.system_items[k[1]].row_item(k[2])
                    if ci:
                        ci.setSelected(True)
                elif k[0] == "link":
                    for li in self.link_items:
                        if li.link_id == k[1]:
                            li.setSelected(True)
                elif k[0] == "params":
                    self.param_bar.setSelected(True)
        finally:
            self.blockSignals(False)
            self._in_rebuild = False
        self._grow_scene_rect()
        self._on_selection()

    def _resume_pending(self):
        if self._rebuild_pending and not self._busy_interacting():
            self._rebuild_timer.start(0)

    def _grow_scene_rect(self):
        br = self.itemsBoundingRect().adjusted(-300, -200, 600, 400)
        self.setSceneRect(self.sceneRect().united(br))

    def has_param_bar(self) -> bool:
        p = self.project
        if p.parameters:
            return True
        return any(model.is_dx_template(s.template_id) for s in p.systems.values())

    def _layout_param_bar(self):
        normal = [it for it in self.system_items.values() if not model.is_dx_template(it.template_id)]
        show = self.has_param_bar()
        self.param_bar.setVisible(show)
        if not show:
            return
        if normal:
            rects = [it.sceneBoundingRect().united(it.name_item.sceneBoundingRect()) for it in normal]
            x0 = min(r.left() for r in rects) - 10
            x1 = max(r.right() for r in rects) + 40
            y = max(r.bottom() for r in rects) + 36
        else:
            x0, x1, y = 0.0, 300.0, 0.0
        dx_items = [it for it in self.system_items.values() if model.is_dx_template(it.template_id)]
        if dx_items:
            x1 = max(x1, max(it.sceneBoundingRect().right() for it in dx_items) + 10)
            x0 = min(x0, min(it.sceneBoundingRect().left() for it in dx_items) - 10)
            if not normal:
                y = min(it.pos().y() for it in dx_items) - 70
        self.param_bar.setPos(x0, y)
        self.param_bar.set_width(x1 - x0)

    def update_links(self):
        self._links_timer.stop()
        if self._in_rebuild:
            return
        with self.project.lock:
            self._update_links_locked()

    def _update_links_locked(self):
        old = self.link_items
        self.link_items = []
        for li in old:
            self._dispose(li)
        self._layout_param_bar()
        p = self.project
        lane_count: dict[tuple, int] = {}
        for link in p.links.values():
            if link.kind in ("share", "transfer"):
                ends = self._link_ends(link)
                if ends is None:
                    continue
                a_item, b_item = ends
                a, b = a_item.right_anchor(), b_item.left_anchor()
                key = (round(a.x()), round(b.x()))
                n = lane_count.get(key, 0)
                lane_count[key] = n + 1
                lane = None
                if b.x() - a.x() > 40:
                    lane = (a.x() + b.x()) / 2 + (n - 0) * 6 * (1 if n % 2 else -1)
                path = ortho_path(a, b, lane=lane)
                li = LinkItem(link.id, link.kind, self._link_label(link))
                li.req = link.kind == "transfer" and norm_type(getattr(a_item.cell(), "type", "")) == "requirements"
                if li.req:
                    li.label = f"İster akışı: {link.src} İsterler → {link.dst}"
                if link.kind == "share":
                    li.set_geometry(path, "square", "square")
                else:
                    li.set_geometry(path, "circle", "arrow")
                self.addItem(li)
                self.link_items.append(li)
            elif link.kind == "dx":
                dst = self._cell_item_for(link.dst)
                if dst is None or not self.param_bar.isVisible():
                    continue
                bar = self.param_bar.sceneBoundingRect()
                b = dst.left_anchor()
                x = min(max(b.x() - 24, bar.left() + 12), bar.right() - 12)
                a = QPointF(x, bar.bottom() - 2)
                path = QPainterPath(a)
                path.lineTo(x, b.y())
                path.lineTo(b)
                li = LinkItem(link.id, "dx", self._link_label(link))
                li.set_geometry(path, "circle", "arrow")
                self.addItem(li)
                self.link_items.append(li)
        # parametre bağlantıları: sistemin "Parametreler" satırı -> Parametre Kümesi çubuğu
        if self.param_bar.isVisible():
            bar = self.param_bar.sceneBoundingRect()
            param_links = {(l.src, l.dst): l.id for l in p.links.values() if l.kind == "param"}
            for it in self.system_items.values():
                if it.param_row is None:
                    continue
                a = it.param_row.right_anchor()
                xs = a.x() + 16
                path = QPainterPath(a)
                path.lineTo(xs, a.y())
                if bar.top() > a.y():
                    path.lineTo(xs, bar.top() + 2)
                else:
                    path.lineTo(xs, bar.bottom() - 2)
                has_in, has_out = it.param_dirs
                lid = None
                for (s, d), l_id in param_links.items():
                    if s in it.cell_items_uids() or d in it.cell_items_uids() or s == it.sys_id or d == it.sys_id:
                        lid = l_id
                        break
                li = LinkItem(lid, "param", f"Parametreler: {it.sys_id} ↔ Parametre Kümesi")
                li.set_geometry(path, "arrow" if has_in else "circle", "arrow" if has_out else "circle")
                self.addItem(li)
                self.link_items.append(li)

    def _cell_item_for(self, uid, system_id=None) -> CellItem | None:
        p = self.project
        sys_id = system_id
        if sys_id is None:
            c = p.cells.get(uid)
            if c is None:
                return None
            sys_id = c.system
        it = self.system_items.get(sys_id)
        return it.row_item(uid) if it else None

    def _link_ends(self, link) -> tuple[CellItem, CellItem] | None:
        p = self.project
        if link.kind == "share":
            # paylaşılan hücre: kaynak sistemdeki satırdan, onu paylaşan sistemdeki aynı satıra
            src_cell = p.cells.get(link.src)
            if src_cell is None:
                return None
            a = self._cell_item_for(link.src)
            target_sys = None
            if link.dst in p.systems:
                target_sys = link.dst
            elif link.dst in p.cells and p.cells[link.dst].system != src_cell.system:
                target_sys = p.cells[link.dst].system
                b = self._cell_item_for(link.dst)
                if a is not None and b is not None:
                    return a, b
            if target_sys is None:
                for sid in getattr(src_cell, "shared_by", []) or []:
                    target_sys = sid
            if target_sys is None or a is None:
                return None
            sit = self.system_items.get(target_sys)
            b = sit.row_item(link.src) if sit else None
            return (a, b) if b is not None else None
        a = self._cell_item_for(link.src)
        b = self._cell_item_for(link.dst)
        if a is None or b is None:
            return None
        return a, b

    def _link_label(self, link) -> str:
        names = {"share": "Paylaşım", "transfer": "Veri aktarımı", "dx": "Tasarım keşfi", "param": "Parametre"}
        return f"{names.get(link.kind, link.kind)}: {link.src} → {link.dst}"

    # ------------------------------------------------------------------ seçim
    def _on_selection(self):
        sel = self.selectedItems()
        if not sel:
            self.selectionInfo.emit("", "")
            return
        it = sel[-1] if len(sel) == 1 else sel[0]
        if isinstance(it, CellItem):
            if it.virtual:
                self.selectionInfo.emit("params", "")
            else:
                self.selectionInfo.emit("cell", it.uid)
        elif isinstance(it, SystemItem):
            self.selectionInfo.emit("system", it.sys_id)
        elif isinstance(it, LinkItem) and it.link_id:
            self.selectionInfo.emit("link", it.link_id)
        elif isinstance(it, ParamSetItem):
            self.selectionInfo.emit("params", "")

    def select_cell(self, uid):
        self.clearSelection()
        it = self._cell_item_for(uid)
        if it:
            it.setSelected(True)
        return it

    def select_system(self, sid):
        self.clearSelection()
        it = self.system_items.get(sid)
        if it:
            it.setSelected(True)
        return it

    def delete_selected(self):
        sys_ids, link_ids = [], []
        for it in self.selectedItems():
            if isinstance(it, SystemItem):
                sys_ids.append(it.sys_id)
            elif isinstance(it, LinkItem) and it.link_id and it.kind in ("share", "transfer", "dx", "param"):
                link_ids.append(it.link_id)
        if not sys_ids and not link_ids:
            return False
        return bool(self.controller.delete_many(sys_ids, link_ids))

    def commit_moves(self, moved: dict):
        if len(moved) == 1:
            sid, pos = next(iter(moved.items()))
            self.controller.move_system(sid, pos)
        else:
            self.controller.move_many(moved)

    # ------------------------------------------------------------------ otomatik yerleşim
    def auto_layout(self):
        p = self.project
        systems = model.ordered_systems(p)
        normal = [s for s in systems if not model.is_dx_template(s.template_id)]
        dx = [s for s in systems if model.is_dx_template(s.template_id)]
        # sütun = sistemler arası bağlantı derinliği
        deps: dict[str, set[str]] = {s.id: set() for s in normal}
        for l in p.links.values():
            if l.kind not in ("share", "transfer"):
                continue
            sc = p.cells.get(l.src)
            if sc is None:
                continue
            if l.dst in p.systems:
                dsys = l.dst
            elif l.dst in p.cells:
                dsys = p.cells[l.dst].system
            else:
                continue
            if sc.system != dsys and dsys in deps and sc.system in deps:
                deps[dsys].add(sc.system)
        for s in normal:
            for uid in s.cells:
                c = p.cells.get(uid)
                if c is not None and c.system != s.id and c.system in deps:
                    deps[s.id].add(c.system)
        depth: dict[str, int] = {}

        def d(sid, stack=()):
            if sid in depth:
                return depth[sid]
            if sid in stack:
                return 0
            v = 0 if not deps[sid] else 1 + max(d(x, stack + (sid,)) for x in deps[sid])
            depth[sid] = v
            return v
        for s in normal:
            d(s.id)
        cols: dict[int, list] = {}
        for s in normal:
            cols.setdefault(depth[s.id], []).append(s)
        positions = {}
        x0, y0, dxs, gap = 40.0, 40.0, BLOCK_W + 110, 56.0
        bottom = y0
        for c in sorted(cols):
            y = y0
            for s in cols[c]:
                positions[s.id] = (x0 + c * dxs, y)
                h = HEADER_H + (len(s.cells) + (1 if any(model.system_has_params(p, s)) else 0)) * ROW_H
                y += h + gap
                bottom = max(bottom, y)
        ydx = bottom + 40 + ParamSetItem.H + 30
        for i, s in enumerate(dx):
            positions[s.id] = (x0 + 30 + i * dxs, ydx)
        if positions:
            self.controller.move_many(positions)
        self.schedule_rebuild()

    # ------------------------------------------------------------------ araç kutusundan bırakma
    def show_drop_targets(self, template_id: str):
        self.clear_drop_targets()
        targets = self.controller.valid_drop_targets(template_id)
        for kind in ("share", "transfer", "feed"):
            for uid in targets.get(kind, []):
                ci = self._cell_item_for(uid)
                if ci is None:
                    continue
                r = ci.sceneBoundingRect()
                label = None
                if kind in ("share", "feed"):
                    # feed (Tasarım Araçları): hücrenin üzerine bırak -> yeni sistem bu hücreye veri verir
                    rect = r.adjusted(1, 1, -1, -1)
                    if kind == "feed":
                        cell = self.project.cells.get(uid)
                        ct = norm_type(cell.type) if cell is not None else ""
                        label = {"geometry": "Swirler'dan al", "swirler_design": "İsterleri bağla"}.get(ct)
                else:
                    rect = QRectF(r.right() + 6, r.top() + 1, 74, r.height() - 2)
                item = DropTargetItem(kind, uid, rect, label)
                self.addItem(item)
                self.drop_items.append(item)
        self._drop_template = template_id

    def clear_drop_targets(self):
        items, self.drop_items = self.drop_items, []
        for it in items:
            self._dispose(it)
        tip, self._drop_tip = self._drop_tip, None
        self._dispose(tip)

    def drop_target_at(self, pos: QPointF) -> DropTargetItem | None:
        for it in self.drop_items:
            if it.rect().contains(pos):
                return it
        return None

    def drop_tip_text(self, template_id: str, target: DropTargetItem | None) -> str:
        p = self.project
        letter = model.next_letter(p)
        title = model.template_title(template_id)
        if target is None:
            return f"Yeni bağımsız sistem: {letter} — {title}"
        src = p.cells.get(target.uid)
        src_t = norm_type(src.type) if src else ""
        cells = [norm_type(c) for c in model.template_cells(template_id)]
        if target.kind == "share":
            idx = cells.index(src_t) + 1 if src_t in cells else 1
            return f"{model.tr(letter + str(idx), 'acc')} {target.uid} ile paylaş"
        if target.kind == "feed":
            what = {"geometry": "geometri ve parametreler", "swirler_design": "isterler"}.get(src_t, "veri")
            return f"{letter} — {title}: {model.tr(target.uid, 'dat')} {what} buradan gelir"
        allowed = model.rules().get(src_t, set())
        cand = [i for i, t in enumerate(cells) if t in allowed and t != src_t] or \
               [i for i, t in enumerate(cells) if t in allowed]
        idx = (cand[0] + 1) if cand else 1
        return f"{model.tr(target.uid, 'abl')} {model.tr(letter + str(idx), 'dat')} veri aktar"

    def hover_drop(self, template_id: str, pos: QPointF) -> str:
        target = self.drop_target_at(pos)
        for it in self.drop_items:
            it.set_active(it is target)
        tip = self.drop_tip_text(template_id, target)
        if self._drop_tip is None:
            self._drop_tip = DropTipItem()
            self.addItem(self._drop_tip)
        self._drop_tip.set_text(tip, target is not None)
        self._drop_tip.setPos(pos + QPointF(16, 18))
        self.statusMessage.emit(tip)
        return tip

    def drop_template(self, template_id: str, pos: QPointF):
        """Araç kutusundan bırakma (SPEC §5 #1–#3, #11). Hedef yoksa bağımsız sistem."""
        if not self.drop_items:
            self.show_drop_targets(template_id)
        target = self.drop_target_at(pos)
        self.clear_drop_targets()
        x = round((pos.x() - BLOCK_W / 2) / 10) * 10
        y = round((pos.y() - HEADER_H / 2) / 10) * 10
        c = self.controller
        if target is None:
            return c.add_system(template_id, (x, y))
        sys_item = self._cell_item_for(target.uid).sys_item  # type: ignore[union-attr]
        sp = sys_item.pos()
        if target.kind == "feed":
            ci = self._cell_item_for(target.uid)
            npos = (sp.x() - BLOCK_W - 110, (ci.scenePos().y() - HEADER_H) if ci else sp.y())
            return c.transfer_from_new(target.uid, template_id, pos=self._free_pos(npos))
        if target.kind == "share":
            npos = (sp.x() + BLOCK_W + 110, sp.y())
            return c.add_system(template_id, self._free_pos(npos), share_from=target.uid)
        ci = self._cell_item_for(target.uid)
        npos = (sp.x() + BLOCK_W + 110, ci.scenePos().y() - HEADER_H) if ci else (x, y)
        return c.add_system(template_id, self._free_pos(npos), transfer_from=target.uid)

    def _free_pos(self, pos):
        x, y = pos
        for _ in range(40):
            r = QRectF(x, y, BLOCK_W, 160)
            if not any(it.sceneBoundingRect().adjusted(-10, -10, 10, 40).intersects(r)
                       for it in self.system_items.values()):
                break
            y += 40
        return (round(x / 10) * 10, round(y / 10) * 10)

    # ------------------------------------------------------------------ hücreden hücreye bağlantı
    def begin_link_drag(self, src_uid: str, start: QPointF):
        self._drag_src = src_uid
        self._drag_line = QGraphicsPathItem()
        self._drag_line.setZValue(15)
        pen = QPen(LINK_COLOR, 1.6, Qt.DashLine)
        self._drag_line.setPen(pen)
        self.addItem(self._drag_line)
        # tüm hücreleri geçerli (yeşil) / geçersiz (kırmızı) işaretle
        for it in self.system_items.values():
            for ci in it.cell_items:
                if ci.uid == src_uid:
                    continue
                ok, _ = self.controller.can_connect(src_uid, ci.uid)
                ci.highlight = "ok" if ok else None
                ci.update()

    def update_link_drag(self, pos: QPointF):
        if self._drag_src is None:
            return
        src = self._cell_item_for(self._drag_src)
        a = src.right_anchor() if src else pos
        path = QPainterPath(a)
        path.lineTo(pos)
        self._drag_line.setPath(path)  # type: ignore[union-attr]
        target = self._cell_at(pos)
        if self._drag_hl is not None and self._drag_hl is not target:
            ok, _ = self.controller.can_connect(self._drag_src, self._drag_hl.uid)
            self._drag_hl.highlight = "ok" if ok else None
            self._drag_hl.update()
        self._drag_hl = target
        if target is not None and target.uid != self._drag_src:
            ok, why = self.controller.can_connect(self._drag_src, target.uid)
            target.highlight = "ok" if ok else "bad"
            target.update()
            self.statusMessage.emit(f"{self._drag_src} → {target.uid}: " + ("bağlanabilir" if ok else
                                                                              (why or "geçersiz")))

    def end_link_drag(self, pos: QPointF):
        src = self._drag_src
        target = self._cell_at(pos)
        self.cancel_link_drag()
        if src and target is not None and target.uid != src:
            return self.controller.connect_cells(src, target.uid)
        return None

    def cancel_link_drag(self):
        line, self._drag_line = self._drag_line, None
        self._dispose(line)
        self._drag_src = None
        self._drag_hl = None
        for it in self.system_items.values():
            for ci in it.cell_items:
                if ci.highlight:
                    ci.highlight = None
                    ci.update()
        self._resume_pending()

    def _cell_at(self, pos: QPointF) -> CellItem | None:
        for it in self.items(pos):
            if isinstance(it, CellItem) and not it.virtual:
                return it
        return None

    # ------------------------------------------------------------------ menüler
    def _act(self, menu: QMenu, text: str, fn, name: str, enabled=True, icon=None) -> QAction:
        a = menu.addAction(text)
        a.setObjectName(name)
        a.setEnabled(enabled)
        if icon is not None:
            a.setIcon(icon)
        a.triggered.connect(fn)
        return a

    def cell_menu(self, uid: str) -> QMenu:
        from .icons import action_icon, template_icon
        c = self.controller
        p = self.project
        cell = p.cells[uid]
        t = norm_type(cell.type)
        busy = c.busy
        m = QMenu()
        m.setObjectName(f"cellMenu_{uid}")
        sw_up = c.swirler_upstream(uid) if t == "geometry" and hasattr(c, "swirler_upstream") else None
        gtool = c.geometry_tool_title(uid) if t == "geometry" and hasattr(c, "geometry_tool_title") else "MitCad"
        label = {"geometry": f"Düzenle ({gtool})…", "mesh": "Düzenle (MiHAD Mesher)…", "setup": "Düzenle (MiHAD CFD)…",
                 "solution": "MiHAD CFD'de Aç…", "results": "Sonuçları Aç…",
                 "external_data": "Uygulamada Aç…", "swirler_design": "Düzenle (Swirler Designer)…",
                 "requirements": "Düzenle (İsterler)…"}.get(t, "Düzenle…")
        if sw_up:
            label = f"Düzenle (Swirler Designer — {sw_up})…"
        self._act(m, label, lambda: self.cellActivated.emit(uid), "act_edit")
        if norm_state(cell.state) == "pending" and hasattr(c, "watch_cell"):
            # ayrık iş sürüyor: bileşen arayüzünü izleme kipinde aç (girdilere dokunmaz)
            has_job = bool(getattr(c, "active_cell_job", lambda _u: None)(uid))
            a = self._act(m, "Canlı İzle", lambda: c.watch_cell(uid), "act_watch", has_job)
            if not has_job:
                a.setToolTip("Bu hücrede arka planda süren bir iş yok")
        if t == "external_data":
            self._act(m, "Dosya Seç…", lambda: self.chooseExternal.emit(uid), "act_choose_external")
        if t == "swirler_design":
            from .icons import template_icon as _ti
            subp = m.addMenu("Ön Ayar Uygula")
            subp.setObjectName("menu_swirler_preset")
            for i, name in enumerate(c.swirler_presets(uid)):
                self._act(subp, f"{i}: {name}", lambda _=False, i=i: c.swirler_apply_preset(uid, i),
                          f"act_swirler_preset_{i}", not busy)
            subp.setEnabled(not subp.isEmpty() and not busy)
            self._act(m, "Varsayılan Parametreleri Yayınla", lambda: c.swirler_publish_defaults(uid),
                      "act_swirler_publish", not busy, _ti("swirler_designer"))
            cur = c.requirements_source(uid)
            subr = m.addMenu(_ti("requirements"), "İsterler Bağla")
            subr.setObjectName("menu_attach_requirements")
            self._act(subr, "Yeni İsterler", lambda: c.attach_requirements(uid), "act_req_new",
                      not busy and cur is None, _ti("requirements"))
            others = [x for x in p.cells.values() if norm_type(x.type) == "requirements"]
            if others:
                subr.addSeparator()
            for x in others:
                self._act(subr, f"{x.uid} {model.cell_label(x)}" + (" (bağlı)" if x.uid == cur else ""),
                          lambda _=False, r=x.uid: c.attach_requirements(uid, r), f"act_req_attach_{x.uid}",
                          not busy and cur is None)
            subr.setEnabled(not busy and cur is None)
            if cur:
                self._act(m, f"İsterleri Düzenle ({cur})…", lambda: self.cellActivated.emit(cur),
                          "act_req_open_source")
            self._act(m, "Dosya Konumunu Aç", lambda: self.actionRequested.emit("open_folder", uid), "act_open_folder")
        if t == "requirements":
            self._act(m, "Uygunluk Raporu…", lambda: c.requirements_report(uid), "act_req_report")
            self._act(m, "Dosya Konumunu Aç", lambda: self.actionRequested.emit("open_folder", uid), "act_open_folder")
        if t == "geometry" and sw_up:
            self._act(m, f"{gtool}'de Görüntüle", lambda: c.view_geometry_in_persistcad(uid),
                      "act_view_persistcad", norm_state(cell.state) == "uptodate" or bool((cell.outputs or {}).get("step")))
            self._act(m, "Swirler Designer'ı Aç", lambda: c.edit_cell(sw_up), "act_open_swirler_designer", not busy)
            self._act(m, f"STEP İçe Aktar ({gtool})…", lambda: self.actionRequested.emit("import_step", uid),
                      "act_import_step", False)   # geometri swirler'dan gelir
            self._act(m, "Dosya Konumunu Aç", lambda: self.actionRequested.emit("open_folder", uid), "act_open_folder")
        elif t == "geometry":
            tool = c.geometry_tool_title(uid)
            imp = "Geometri İçe Aktar (.mitcad / STEP / f3d …)…" if tool == "MitCad" else "Geometri İçe Aktar (.pcad)…"
            self._act(m, imp, lambda: self.actionRequested.emit("import_geometry", uid),
                      "act_import_geometry", not busy)
            self._act(m, f"STEP İçe Aktar ({tool})…", lambda: self.actionRequested.emit("import_step", uid),
                      "act_import_step", not busy)
            self._act(m, "Dosya Konumunu Aç", lambda: self.actionRequested.emit("open_folder", uid), "act_open_folder")
        if t in ("mesh", "solution"):
            self._act(m, "Çalıştırma Konumu…", lambda: self.actionRequested.emit("run_location", uid),
                      "act_run_location", not busy)
        if yg.eligible(cell):
            # Yerel Güncelleme kipi bu hücre için (ana araç çubuğundaki anahtar tüm hücreler için)
            on_now = bool(yg.cell_on(cell))
            a = self._act(m, yg.MESH_LABEL if cell.engine_id == yg.MESH_ENGINE else yg.SOLUTION_LABEL,
                          lambda _=False, v=not on_now: c.set_local_update(v, [uid]), "act_local_update", not busy,
                          action_icon("local_update"))
            a.setCheckable(True)
            a.setChecked(on_now)
        if t == "solution" and yg.is_solution(cell):
            # başlangıç alanı kaynağı (hücre ayarı init_source): önceki sonuçtan aktarım
            from workbench.engines.solution_oscar import (INIT_SOURCE_LABELS, INIT_SOURCES, init_geometry_follow_of,
                                                          init_source_of)
            cur_init = init_source_of(cell.settings)
            subi = m.addMenu("Başlangıç Alanı")
            subi.setObjectName("menu_init_source")
            for v in INIT_SOURCES:
                a = self._act(subi, INIT_SOURCE_LABELS[v],
                              lambda _=False, v=v: c.set_cell_settings(uid, {"init_source": v}),
                              f"act_init_source_{v}", not busy)
                a.setCheckable(True)
                a.setChecked(v == cur_init)
            # aktarımda geometri takibi (hücre ayarı init_geometry_follow = auto / off)
            subi.addSeparator()
            takip = init_geometry_follow_of(cell.settings) == "auto"
            a = self._act(subi, "Geometriyi Takip Et (taşınan delik / duvar)",
                          lambda _=False, v=("off" if takip else "auto"):
                          c.set_cell_settings(uid, {"init_geometry_follow": v}),
                          "act_init_geometry_follow", not busy)
            a.setCheckable(True)
            a.setChecked(takip)
        m.addSeparator()
        self._act(m, "Güncelle", lambda: c.update_cell(uid), "act_update", not busy, action_icon("update_project"))
        self._act(m, "Yenile", lambda: c.refresh_cell(uid), "act_refresh", not busy, action_icon("refresh_project"))
        self._act(m, "Sıfırla", lambda: c.reset_cell(uid), "act_reset", not busy)
        m.addSeparator()
        # Yeni Sisteme Veri Aktar ▸
        try:
            to_new = set(p.transfer_to_new_templates(uid))
        except Exception:  # noqa: BLE001
            to_new = set()
        try:
            from_new = set(p.transfer_from_new_templates(uid))
        except Exception:  # noqa: BLE001
            from_new = set()
        sub = m.addMenu("Yeni Sisteme Veri Aktar")
        sub.setObjectName("menu_transfer_to_new")
        for tmpl in model.all_templates():
            tid = model._tmpl_id(tmpl)
            if model.is_dx_template(tid):
                continue
            if tid in to_new:
                self._act(sub, model.template_title(tid), lambda _=False, tid=tid: c.transfer_to_new(uid, tid),
                          f"act_to_new_{tid}", not busy, template_icon(tid))
        sub.setEnabled(not sub.isEmpty() and not busy)
        # Yeniden Veri Al ▸
        sub2 = m.addMenu("Yeniden Veri Al")
        sub2.setObjectName("menu_transfer_from_new")
        for tmpl in model.all_templates():
            tid = model._tmpl_id(tmpl)
            if model.is_dx_template(tid):
                continue
            if tid in from_new:
                self._act(sub2, model.template_title(tid), lambda _=False, tid=tid: c.transfer_from_new(uid, tid),
                          f"act_from_new_{tid}", not busy, template_icon(tid))
        sub2.setEnabled(not sub2.isEmpty() and not busy)
        sub3 = m.addMenu("Değiştir")
        sub3.setObjectName("menu_replace")
        self._act(sub3, "Dış Veri", lambda: c.replace_cell_source(uid, "external_data"), "act_replace_external",
                  t in ("geometry", "mesh", "setup") and not busy, template_icon("external_data"))
        sub3.setEnabled(t in ("geometry", "mesh", "setup") and not busy)
        links = [l for l in c.links_of_cell(uid) if l.kind in ("share", "transfer", "dx")]
        if len(links) <= 1:
            lid = links[0].id if links else None
            self._act(m, "Bağlantıyı Sil", lambda: c.delete_link(lid), "act_delete_link", bool(links) and not busy)
        else:
            sub4 = m.addMenu("Bağlantıyı Sil")
            sub4.setObjectName("menu_delete_link")
            for l in links:
                self._act(sub4, self._link_label(l), lambda _=False, lid=l.id: c.delete_link(lid),
                          f"act_delete_link_{l.id}", not busy)
        m.addSeparator()
        self._act(m, "Parametreleri Yönet…", lambda: self.actionRequested.emit("manage_params", uid),
                  "act_manage_params", not busy, action_icon("params"))
        if t == "results":
            self._act(m, "Sonuçları Görüntüle", lambda: c.open_results(uid), "act_open_results")
        self._act(m, "Özellikler", lambda: self.actionRequested.emit("properties", uid), "act_properties")
        return m

    def system_menu(self, sid: str) -> QMenu:
        from .icons import action_icon
        c = self.controller
        busy = c.busy
        m = QMenu()
        m.setObjectName(f"systemMenu_{sid}")
        self._act(m, "Sistemi Güncelle", lambda: c.update_system(sid), "act_update_system", not busy,
                  action_icon("update_project"))
        m.addSeparator()
        self._act(m, "Çoğalt", lambda: c.duplicate_system(sid), "act_duplicate", not busy)
        self._act(m, "Yeniden Adlandır", lambda: self._rename(sid), "act_rename", not busy)
        self._act(m, "Sil", lambda: self.actionRequested.emit("delete_system", sid), "act_delete_system", not busy)
        m.addSeparator()
        self._act(m, "Özellikler", lambda: self.actionRequested.emit("system_properties", sid), "act_properties")
        return m

    def _rename(self, sid):
        it = self.system_items.get(sid)
        if it:
            it.name_item.start_edit()

    def link_menu(self, lid: str) -> QMenu:
        c = self.controller
        m = QMenu()
        m.setObjectName(f"linkMenu_{lid}")
        self._act(m, "Sil", lambda: c.delete_link(lid), "act_delete", not c.busy)
        return m

    def param_row_menu(self) -> QMenu:
        m = QMenu()
        self._act(m, "Parametre Kümesini Aç", lambda: self.openParameters.emit(), "act_open_params")
        self._act(m, "Tüm Tasarım Noktalarını Güncelle", lambda: self.controller.update_design_points(),
                  "act_update_dps", not self.controller.busy)
        return m

    def background_menu(self, scene_pos: QPointF) -> QMenu:
        from .icons import action_icon, template_icon
        m = QMenu()
        sub = m.addMenu("Sistem Ekle")
        for g, items in model.toolbox_groups():
            gm = sub.addMenu(g)
            for tmpl in items:
                tid = model._tmpl_id(tmpl)
                self._act(gm, model.template_title(tid),
                          lambda _=False, tid=tid: self.controller.add_system(
                              tid, (round(scene_pos.x() / 10) * 10, round(scene_pos.y() / 10) * 10)),
                          f"act_add_{tid}", not self.controller.busy, template_icon(tid))
        m.addSeparator()
        self._act(m, "Şemayı Düzenle", self.auto_layout, "act_layout", not self.controller.busy,
                  action_icon("layout"))
        self._act(m, "Proje Güncelle", self.controller.update_project, "act_update_project",
                  not self.controller.busy, action_icon("update_project"))
        self._act(m, "Projeyi Yenile", self.controller.refresh_project, "act_refresh_project",
                  not self.controller.busy, action_icon("refresh_project"))
        return m

    def contextMenuEvent(self, e):
        super().contextMenuEvent(e)
        if e.isAccepted():
            return
        self.background_menu(e.scenePos()).exec(e.screenPos())


# =========================================================================== görünüm
ZOOM_STEP = 1.15            # tekerlek çentiği (angleDelta 120) başına yakınlaştırma
ZOOM_MIN, ZOOM_MAX = 0.2, 4.0
ZOOM_RUNNING = 2.0           # "Koşan Hücre" en çok bu ölçeğe yaklaşır


class SchematicView(QGraphicsView):
    zoomChanged = Signal(float)

    def __init__(self, scene: SchematicScene, parent=None):
        super().__init__(scene, parent)
        self.setObjectName("schematicView")
        self.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        self.setDragMode(QGraphicsView.RubberBandDrag)
        self.setAcceptDrops(True)
        self.setViewportUpdateMode(QGraphicsView.SmartViewportUpdate)
        self.setTransformationAnchor(QGraphicsView.NoAnchor)    # odak noktasını zoom_at korur
        self.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self._pan = None
        self._zoom_anchor = None        # (imleç, görünüm dönüşümü, şema noktası): son yakınlaştırmanın odağı
        self._drag_tid: str | None = None
        scene.sceneRectChanged.connect(self._scene_rect_changed)

    @property
    def sc(self) -> SchematicScene:
        return self.scene()  # type: ignore[return-value]

    # yakınlaştırma
    def wheelEvent(self, e):
        """Tekerlek (Ctrl'li ya da Ctrl'siz) imlecin altındaki noktayı sabit tutarak yakınlaştırır;
        Shift+tekerlek yatay kaydırır."""
        d = e.angleDelta().y() or e.angleDelta().x()
        if e.modifiers() & Qt.ShiftModifier:
            bar = self.horizontalScrollBar()
            bar.setValue(bar.value() - round(d / 120.0 * 3 * bar.singleStep()))
        elif d:
            self.zoom_at(e.position(), ZOOM_STEP ** (d / 120.0))
        e.accept()

    def zoom(self, f):
        """İmleç şemanın üzerindeyse imleçte, değilse (şerit düğmesi) görünümün ortasında yakınlaştır."""
        vp = self.viewport()
        pos = vp.mapFromGlobal(QCursor.pos())
        inside = vp.underMouse() and vp.rect().contains(pos)
        self.zoom_at(QPointF(pos if inside else vp.rect().center()), f)

    def zoom_at(self, pos: QPointF, f: float):
        """Görünüm noktası pos'un altındaki şema noktası yerinde kalacak biçimde f kat yakınlaştır."""
        s0 = self.transform().m11()
        s = min(max(s0 * f, min(ZOOM_MIN, s0)), max(ZOOM_MAX, s0))
        if s == s0:
            return
        # Kaydırma çubukları tam piksellidir: imleç ve görünüm değişmediyse aynı odak kullanılır, yuvarlama birikmez.
        now = self.viewportTransform()
        last = self._zoom_anchor
        anchor = last[2] if last and last[0] == pos and last[1] == now else now.inverted()[0].map(pos)
        # Kaydırma çubukları şema alanıyla sınırlıdır; görünür alan dışarı taşıyorsa görünümün alanı büyütülür,
        # yoksa kenara yakın noktalar imlecin altından kayar.
        size = self.viewport().size()
        visible = QRectF(anchor.x() - pos.x() / s, anchor.y() - pos.y() / s, size.width() / s, size.height() / s)
        self.setSceneRect(self.sc.sceneRect().united(visible.adjusted(-2 / s, -2 / s, 2 / s, 2 / s)))
        self.setTransform(QTransform.fromScale(s, s))
        shift = self.viewportTransform().map(anchor) - pos
        for bar, d in ((self.horizontalScrollBar(), shift.x()), (self.verticalScrollBar(), shift.y())):
            bar.setValue(bar.value() + round(d))
        self._zoom_anchor = (QPointF(pos), self.viewportTransform(), anchor)
        self.zoomChanged.emit(s)

    def _scene_rect_changed(self, rect: QRectF):
        """zoom_at görünüme kendi alanını verir; şema büyüyünce o alan da büyümeli."""
        self.setSceneRect(self.sceneRect().united(rect))

    def reset_zoom(self):
        c = self.mapToScene(self.viewport().rect().center())
        self.setSceneRect(self.sc.sceneRect())
        self.setTransform(QTransform())
        self.centerOn(c)
        self.zoomChanged.emit(1.0)

    def zoom_fit(self):
        r = QRectF()
        for it in self.sc.system_items.values():
            r = r.united(it.sceneBoundingRect().united(it.name_item.sceneBoundingRect()))
        if self.sc.param_bar.isVisible():
            r = r.united(self.sc.param_bar.sceneBoundingRect())
        if r.isNull():
            self.reset_zoom()
            return
        self.setSceneRect(self.sc.sceneRect())
        self.fitInView(r.adjusted(-40, -40, 40, 40), Qt.KeepAspectRatio)
        if self.transform().m11() > 1.0:
            self.reset_zoom()
            self.centerOn(r.center())
        self.zoomChanged.emit(self.transform().m11())

    def zoom_running(self) -> list[str]:
        """Koşan hücrelerin sistemlerini ortala ve yakınlaştır (birden çoksa hepsini sığdır); koşan hücreleri döndür."""
        uids = self.sc.running_cells()
        r = QRectF()
        for it in self.sc.system_items.values():
            if any(ci.uid in uids and ci.cell().system == it.sid for ci in it.cell_items):
                r = r.united(it.sceneBoundingRect().united(it.name_item.sceneBoundingRect()))
        if r.isNull():
            return []
        r = r.adjusted(-40, -40, 40, 40)
        size = self.viewport().size()
        s = min(size.width() / r.width(), size.height() / r.height(), ZOOM_RUNNING)
        visible = QRectF(0, 0, size.width() / s, size.height() / s)
        visible.moveCenter(r.center())
        self.setSceneRect(self.sc.sceneRect().united(visible))      # kenardaki sistem de ortaya gelebilsin
        self.setTransform(QTransform.fromScale(s, s))
        self.centerOn(r.center())
        self.zoomChanged.emit(s)
        return uids

    # kaydırma (orta tuş)
    def mousePressEvent(self, e):
        if e.button() == Qt.MiddleButton:
            self._pan = e.position()
            self.setCursor(Qt.ClosedHandCursor)
            e.accept()
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._pan is not None:
            d = e.position() - self._pan
            self._pan = e.position()
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - int(d.x()))
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - int(d.y()))
            e.accept()
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MiddleButton and self._pan is not None:
            self._pan = None
            self.unsetCursor()
            e.accept()
            return
        super().mouseReleaseEvent(e)

    def keyPressEvent(self, e):
        if e.matches(QKeySequence.Delete) or e.key() == Qt.Key_Delete:
            if not isinstance(self.sc.focusItem(), QGraphicsTextItem):
                self.window().request_delete_selected() if hasattr(self.window(), "request_delete_selected") \
                    else self.sc.delete_selected()
                e.accept()
                return
        if e.key() == Qt.Key_Escape:
            self.sc.cancel_link_drag()
        super().keyPressEvent(e)

    # araç kutusundan sürükle-bırak
    def _tid(self, e) -> str | None:
        md = e.mimeData()
        if md.hasFormat(MIME_TEMPLATE):
            return bytes(md.data(MIME_TEMPLATE)).decode("utf-8")
        return None

    def dragEnterEvent(self, e):
        tid = self._tid(e)
        if tid and not self.sc.controller.busy:
            self._drag_tid = tid
            self.sc._toolbox_drag = True      # sürükleme boyunca yeniden kurma ertelenir
            self.sc.show_drop_targets(tid)
            e.acceptProposedAction()
        else:
            e.ignore()

    def dragMoveEvent(self, e):
        if self._drag_tid:
            self.sc.hover_drop(self._drag_tid, self.mapToScene(e.position().toPoint()))
            e.acceptProposedAction()
        else:
            e.ignore()

    def dragLeaveEvent(self, e):
        self.sc.clear_drop_targets()
        self._drag_tid = None
        self.sc._toolbox_drag = False
        self.sc._resume_pending()

    def dropEvent(self, e):
        tid = self._tid(e) or self._drag_tid
        self._drag_tid = None
        self.sc._toolbox_drag = False
        if not tid:
            self.sc.clear_drop_targets()
            self.sc._resume_pending()
            e.ignore()
            return
        self.sc.drop_template(tid, self.mapToScene(e.position().toPoint()))
        self.sc._resume_pending()
        e.acceptProposedAction()
