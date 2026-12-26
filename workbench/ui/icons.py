"""QPainter ile çizilen simgeler (harici resim dosyası yok).

- Hücre tipi simgeleri: paint_cell_type(p, rect, cell_type)
- Hücre durum simgeleri (SPEC §3): paint_state(p, rect, state)
- Sistem şablonu simgesi: template_icon(template_id)
- Eylem simgeleri: action_icon(name)
"""
from __future__ import annotations

import math
import os
from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import (QBrush, QColor, QFont, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap,
                           QPolygonF, QRadialGradient)


# --------------------------------------------------------------------------- normalizasyon
def norm_state(state) -> str:
    s = getattr(state, "value", state)
    return str(s or "").lower()


def norm_type(t) -> str:
    """CellType (enum/str) -> 'geometry' | 'mesh' | 'setup' | 'solution' | 'results' | 'external_data' |
    'parameters' | 'doe' | 'optimization'."""
    raw = str(getattr(t, "value", t) or "").lower().replace(" ", "_").replace("-", "_")
    name = str(getattr(t, "name", "") or "").lower()
    for cand in (raw, name):
        for key in ("external_data", "geometry", "mesh", "setup", "solution", "results", "parameters", "doe",
                    "optimization", "swirler_design", "requirements"):
            if cand == key:
                return key
    for cand in (raw, name):
        if "swirl" in cand:
            return "swirler_design"
        if "requirement" in cand or "ister" in cand:
            return "requirements"
        if "extern" in cand:
            return "external_data"
        if "geom" in cand:
            return "geometry"
        if "mesh" in cand:
            return "mesh"
        if "setup" in cand:
            return "setup"
        if "solu" in cand:
            return "solution"
        if "result" in cand:
            return "results"
        if "param" in cand or cand == "dx":
            return "parameters"
        if "doe" in cand:
            return "doe"
        if "opt" in cand:
            return "optimization"
    return raw


CELL_TITLES = {
    "geometry": "Geometri",
    "mesh": "Ağ",
    "setup": "Kurulum",
    "solution": "Çözüm",
    "results": "Sonuçlar",
    "external_data": "Dış Veri",
    "parameters": "Parametreler",
    "doe": "Deney Tasarımı",
    "optimization": "Optimizasyon",
    "swirler_design": "Swirler Tasarımı",
    "requirements": "İsterler",
}

STATE_TEXT = {
    "unfulfilled": "Giriş verisi yok",
    "attention": "Dikkat gerekiyor",
    "refresh": "Yenileme gerekiyor",
    "update": "Güncelleme gerekiyor",
    "uptodate": "Güncel",
    "failed": "Güncelleme başarısız",
    "interrupted": "Kesildi",
    "pending": "Kuyrukta / çalışıyor",
}


def cell_title(t) -> str:
    return CELL_TITLES.get(norm_type(t), str(getattr(t, "value", t)))


# --------------------------------------------------------------------------- yardımcılar
def _pen(color, w=1.0, cap=Qt.RoundCap, join=Qt.RoundJoin):
    return QPen(QColor(color), w, Qt.SolidLine, cap, join)


def _poly(*pts):
    return QPolygonF([QPointF(x, y) for x, y in pts])


# --------------------------------------------------------------------------- durum simgeleri
def paint_state(p: QPainter, rect: QRectF, state) -> None:
    s = norm_state(state)
    p.save()
    p.setRenderHint(QPainter.Antialiasing, True)
    r = QRectF(rect)
    side = min(r.width(), r.height())
    r = QRectF(r.center().x() - side / 2, r.center().y() - side / 2, side, side)
    p.translate(r.topLeft())
    k = side / 16.0
    p.scale(k, k)
    if s == "uptodate":
        p.setPen(_pen("#1f7a1f", 2.6))
        path = QPainterPath(QPointF(2.5, 8.5))
        path.lineTo(6.3, 12.3)
        path.lineTo(13.5, 3.5)
        p.drawPath(path)
        p.setPen(_pen("#5bd35b", 1.2))
        p.drawPath(path)
    elif s == "update":
        # sarı şimşek
        p.setPen(_pen("#8a6d00", 0.9))
        p.setBrush(QColor("#ffd21f"))
        p.drawPolygon(_poly((9.5, 0.8), (3.0, 9.2), (7.4, 9.2), (5.8, 15.2), (13.0, 6.2), (8.6, 6.2), (10.8, 0.8)))
    elif s == "refresh":
        # mavi dairesel oklar
        p.setPen(_pen("#1565c0", 2.0))
        p.setBrush(Qt.NoBrush)
        p.drawArc(QRectF(2.5, 2.5, 11, 11), 40 * 16, 150 * 16)
        p.drawArc(QRectF(2.5, 2.5, 11, 11), 220 * 16, 150 * 16)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#1565c0"))
        p.drawPolygon(_poly((1.0, 6.5), (6.0, 6.2), (2.6, 2.4)))
        p.drawPolygon(_poly((15.0, 9.5), (10.0, 9.8), (13.4, 13.6)))
    elif s == "unfulfilled":
        p.setPen(_pen("#1565c0", 2.0))
        p.setBrush(Qt.NoBrush)
        path = QPainterPath(QPointF(4.8, 5.4))
        path.cubicTo(4.8, 1.0, 11.6, 1.0, 11.4, 5.2)
        path.cubicTo(11.2, 8.0, 8.0, 7.8, 8.0, 10.6)
        p.drawPath(path)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#1565c0"))
        p.drawEllipse(QRectF(6.7, 12.3, 2.6, 2.6))
    elif s == "attention":
        p.setPen(_pen("#9a6a00", 0.9))
        p.setBrush(QColor("#ffcc33"))
        p.drawPolygon(_poly((8, 1.0), (15.2, 14.6), (0.8, 14.6)))
        p.setPen(_pen("#202020", 1.8))
        p.drawLine(QPointF(8, 5.2), QPointF(8, 10.0))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#202020"))
        p.drawEllipse(QRectF(7.0, 11.4, 2.0, 2.0))
    elif s == "failed":
        p.setPen(_pen("#8b0000", 0.8))
        p.setBrush(QColor("#d93025"))
        p.drawEllipse(QRectF(1, 1, 14, 14))
        p.setPen(_pen("white", 2.0))
        p.drawLine(QPointF(5, 5), QPointF(11, 11))
        p.drawLine(QPointF(11, 5), QPointF(5, 11))
    elif s == "interrupted":
        p.setPen(_pen("#555", 0.8))
        p.setBrush(QColor("#e0e0e0"))
        p.drawEllipse(QRectF(1, 1, 14, 14))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#c77700"))
        p.drawRect(QRectF(5, 4.5, 2.2, 7))
        p.drawRect(QRectF(8.8, 4.5, 2.2, 7))
    elif s == "pending":
        p.setPen(_pen("#444", 1.1))
        p.setBrush(QColor("#fff2c4"))
        p.drawPolygon(_poly((3.5, 1.5), (12.5, 1.5), (8, 8), (12.5, 14.5), (3.5, 14.5), (8, 8)))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#d4a017"))
        p.drawPolygon(_poly((5.5, 13.5), (10.5, 13.5), (8, 10.5)))
        p.setPen(_pen("#444", 1.6))
        p.drawLine(QPointF(2.5, 1.2), QPointF(13.5, 1.2))
        p.drawLine(QPointF(2.5, 14.8), QPointF(13.5, 14.8))
    p.restore()


# --------------------------------------------------------------------------- MiHAD simge paketi
# resources/icons/light/<ad>.svg (MiHAD_Icon_Pack v1, 24x24 çizgi simgeler). Dosya yoksa kodla çizilen simge kullanılır.
PACK_THEME = "light"
CELL_PACK_ICONS = {"geometry": "geometry", "mesh": "mesh", "setup": "boundary", "solution": "residuals",
                   "results": "contour", "external_data": "import"}
ACTION_PACK_ICONS = {"new": "new", "open": "open", "save": "save", "undo": "undo", "redo": "redo",
                     "stop": "stop", "options": "settings",
                     # şerit simgeleri (resources/icons/serit_simgeleri_uret.py üretir)
                     **{n: n for n in (
                         "save_as", "archive", "archive_open", "recent", "quit", "delete", "update_project",
                         "refresh_project", "update_dps", "layout", "zoom_fit", "zoom_in", "zoom_out", "zoom_100",
                         "zoom_running",
                         "params", "panel_toolbox", "panel_props", "panel_messages", "panel_progress",
                         "ribbon_collapse", "ribbon_expand", "sync", "script", "journal", "save_msgs", "units",
                         "show_units", "conn_help", "about", "local_update")}}
#: Şeritteki "Sistemler" sayfasında şablon simgeleri: paket v1'de olmayan hücre tiplerinin çizgi simgeleri
RIBBON_CELL_PACK_ICONS = {"parameters": "parameters", "doe": "doe", "optimization": "optimization",
                          "swirler_design": "swirler_design", "requirements": "requirements"}
TEMPLATE_PACK_ICONS = {"fluid_flow": "flow"}


@lru_cache(maxsize=None)
def _pack_renderer(name: str):
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "resources", "icons", PACK_THEME, f"{name}.svg")
    if not os.path.isfile(path):
        return None
    try:
        from PySide6.QtSvg import QSvgRenderer
    except ImportError:
        return None
    r = QSvgRenderer(path)
    return r if r.isValid() else None


def paint_pack_icon(p: QPainter, rect: QRectF, name: str) -> bool:
    """Paketteki simgeyi rect'e çizer; paket simgesi yoksa False döner (çağıran kendi çizimine düşer)."""
    r = _pack_renderer(name)
    if r is None:
        return False
    p.save()
    p.setRenderHint(QPainter.Antialiasing, True)
    side = min(rect.width(), rect.height())
    r.render(p, QRectF(rect.center().x() - side / 2, rect.center().y() - side / 2, side, side))
    p.restore()
    return True


# --------------------------------------------------------------------------- hücre tipi simgeleri
def paint_cell_type(p: QPainter, rect: QRectF, cell_type) -> None:
    t = norm_type(cell_type)
    if t in CELL_PACK_ICONS and paint_pack_icon(p, rect, CELL_PACK_ICONS[t]):
        return
    p.save()
    p.setRenderHint(QPainter.Antialiasing, True)
    side = min(rect.width(), rect.height())
    p.translate(rect.center().x() - side / 2, rect.center().y() - side / 2)
    p.scale(side / 16.0, side / 16.0)
    if t == "geometry":
        # yeşil küp
        p.setPen(_pen("#205a20", 0.8))
        p.setBrush(QColor("#7fcf5f"))
        p.drawPolygon(_poly((2, 5), (8, 2), (14, 5), (8, 8)))
        p.setBrush(QColor("#3e9a2e"))
        p.drawPolygon(_poly((2, 5), (8, 8), (8, 15), (2, 12)))
        p.setBrush(QColor("#2b7420"))
        p.drawPolygon(_poly((14, 5), (8, 8), (8, 15), (14, 12)))
    elif t == "mesh":
        p.setPen(_pen("#1d4f91", 0.8))
        p.setBrush(QColor("#d8e8fb"))
        p.drawPolygon(_poly((1.5, 14.5), (8, 1.5), (14.5, 14.5)))
        p.setPen(_pen("#1d4f91", 0.7))
        for a, b in (((4.75, 8), (11.25, 8)), ((4.75, 8), (8, 14.5)), ((11.25, 8), (8, 14.5)),
                     ((3.1, 11.25), (6.4, 11.25)), ((9.6, 11.25), (12.9, 11.25)), ((6.4, 4.75), (9.6, 4.75))):
            p.drawLine(QPointF(*a), QPointF(*b))
    elif t == "setup":
        # dişli
        p.setPen(_pen("#5b3c00", 0.7))
        p.setBrush(QColor("#f0a030"))
        path = QPainterPath()
        n = 8
        for i in range(n * 2):
            ang = math.pi * i / n
            rr = 7.0 if i % 2 == 0 else 5.2
            for da in (-0.17, 0.17):
                x = 8 + rr * math.cos(ang + da)
                y = 8 + rr * math.sin(ang + da)
                if path.elementCount() == 0:
                    path.moveTo(x, y)
                else:
                    path.lineTo(x, y)
        path.closeSubpath()
        hole = QPainterPath()
        hole.addEllipse(QRectF(5.6, 5.6, 4.8, 4.8))
        p.drawPath(path.subtracted(hole))
    elif t == "solution":
        # yakınsama eğrisi (kalıntılar)
        p.setPen(_pen("#555", 0.8))
        p.setBrush(QColor("white"))
        p.drawRect(QRectF(1, 1, 14, 14))
        p.setBrush(Qt.NoBrush)
        p.setPen(_pen("#d93025", 1.3))
        path = QPainterPath(QPointF(2, 3))
        path.cubicTo(5, 10, 8, 11, 14, 12)
        p.drawPath(path)
        p.setPen(_pen("#1565c0", 1.3))
        path = QPainterPath(QPointF(2, 6))
        path.cubicTo(5, 12, 9, 13, 14, 14)
        p.drawPath(path)
    elif t == "results":
        g = QLinearGradient(0, 1, 0, 15)
        for pos, c in ((0, "#d7191c"), (0.3, "#fdae61"), (0.5, "#ffffbf"), (0.7, "#abd9e9"), (1, "#2c7bb6")):
            g.setColorAt(pos, QColor(c))
        p.setPen(_pen("#333", 0.8))
        p.setBrush(QBrush(g))
        p.drawRoundedRect(QRectF(1, 1, 14, 14), 2, 2)
    elif t == "external_data":
        p.setPen(_pen("#5d4a00", 0.8))
        p.setBrush(QColor("#ffd666"))
        p.drawPolygon(_poly((1, 4), (6, 4), (7.5, 2.5), (15, 2.5), (15, 14), (1, 14)))
        p.setBrush(QColor("#ffe599"))
        p.drawPolygon(_poly((1, 14), (3, 7), (15.5, 7), (15, 14)))
    elif t == "parameters":
        p.setPen(_pen("#3a2f7a", 0.8))
        p.setBrush(QColor("#e6e1ff"))
        p.drawRoundedRect(QRectF(1, 1, 14, 14), 2, 2)
        f = QFont("Arial")
        f.setPixelSize(11)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor("#3a2f7a"))
        p.drawText(QRectF(1, 1, 14, 14), Qt.AlignCenter, "P")
    elif t == "doe":
        p.setPen(_pen("#555", 0.8))
        p.setBrush(QColor("white"))
        p.drawRect(QRectF(1, 1, 14, 14))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#7b1fa2"))
        for x in (4, 8, 12):
            for y in (4, 8, 12):
                p.drawEllipse(QPointF(x, y), 1.3, 1.3)
    elif t == "optimization":
        p.setPen(_pen("#555", 0.8))
        p.setBrush(QColor("white"))
        p.drawRect(QRectF(1, 1, 14, 14))
        p.setBrush(Qt.NoBrush)
        p.setPen(_pen("#00796b", 1.4))
        path = QPainterPath(QPointF(2, 3))
        path.quadTo(8, 22, 14, 3)
        p.drawPath(path)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#d93025"))
        p.drawEllipse(QPointF(8, 12.4), 1.8, 1.8)
    elif t == "swirler_design":
        paint_swirler(p)
    elif t == "requirements":
        paint_requirements(p)
    else:
        p.setPen(_pen("#555", 0.8))
        p.setBrush(QColor("#ddd"))
        p.drawRect(QRectF(2, 2, 12, 12))
    p.restore()


def paint_swirler(p: QPainter) -> None:
    """Swirler simgesi (16x16 birim): aşağı akımdan bakışta radyal–radyal swirler — bakır renkli dış halka
    (sekonder kanat kademesi), eğik kanatlar arasında teğetsel giriş okları, mavi venturi boğazı ve dönen akışı
    gösteren sarmal."""
    # dış gövde halkası
    g = QRadialGradient(QPointF(6.5, 6.0), 9.5)
    g.setColorAt(0.0, QColor("#ffd9a8"))
    g.setColorAt(0.7, QColor("#d9822b"))
    g.setColorAt(1.0, QColor("#8a4a12"))
    p.setPen(_pen("#5a2e08", 0.7))
    p.setBrush(QBrush(g))
    p.drawEllipse(QRectF(0.6, 0.6, 14.8, 14.8))
    # kanat aralıkları (teğetsel kanallar): halkadan merkeze eğik açıklıklar
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#fff4e0"))
    n = 8
    for i in range(n):
        a0 = 2 * math.pi * i / n
        pts = []
        for r, da in ((7.1, 0.0), (7.1, 0.28), (4.1, 0.95), (4.1, 0.72)):
            pts.append((8 + r * math.cos(a0 + da), 8 + r * math.sin(a0 + da)))
        p.drawPolygon(_poly(*pts))
    # venturi boğazı (iç delik)
    gi = QRadialGradient(QPointF(7.2, 7.2), 4.2)
    gi.setColorAt(0.0, QColor("#bfe6ff"))
    gi.setColorAt(1.0, QColor("#1565c0"))
    p.setPen(_pen("#0b3d6e", 0.6))
    p.setBrush(QBrush(gi))
    p.drawEllipse(QRectF(4.6, 4.6, 6.8, 6.8))
    # dönen akış: merkezde sarmal
    p.setPen(_pen("white", 0.95))
    p.setBrush(Qt.NoBrush)
    path = QPainterPath()
    for k in range(41):
        th = 0.30 * k
        r = 0.25 + 0.075 * k
        x, y = 8 + r * math.cos(th), 8 + r * math.sin(th)
        if k == 0:
            path.moveTo(x, y)
        else:
            path.lineTo(x, y)
    p.drawPath(path)


def paint_requirements(p: QPainter) -> None:
    """İsterler simgesi (16x16): turuncu çerçeveli pano üzerinde ister listesi — iki onay (✓) bir sınır işareti
    (≤) satırı; üstte pano kıskacı. Swirler'ın bakır tonuyla aynı aileden (Tasarım Araçları)."""
    p.setPen(_pen("#7a3d0a", 0.8))
    p.setBrush(QColor("#e8913a"))
    p.drawRoundedRect(QRectF(2.0, 1.6, 12.0, 13.8), 1.6, 1.6)
    p.setPen(_pen("#9a5a1e", 0.5))
    p.setBrush(QColor("#fffaf2"))
    p.drawRect(QRectF(3.4, 3.4, 9.2, 10.8))
    # kıskaç
    p.setPen(_pen("#4a4a4a", 0.6))
    p.setBrush(QColor("#9aa3ad"))
    p.drawRoundedRect(QRectF(5.6, 0.8, 4.8, 2.8), 0.9, 0.9)
    # satırlar: ✓ ✓ ≤
    for i, y in enumerate((6.0, 9.0, 12.0)):
        if i < 2:
            p.setPen(_pen("#2e9d3a", 1.25))
            p.drawPolyline(_poly((4.2, y), (5.2, y + 1.0), (6.9, y - 1.1)))
        else:
            p.setPen(_pen("#c0392b", 1.1))
            p.drawLine(QPointF(6.6, y - 1.2), QPointF(4.4, y - 0.2))
            p.drawLine(QPointF(4.4, y - 0.2), QPointF(6.6, y + 0.8))
            p.drawLine(QPointF(4.4, y + 1.4), QPointF(6.6, y + 1.4))
        p.setPen(_pen("#555", 0.9))
        p.drawLine(QPointF(8.0, y), QPointF(11.8, y))


# --------------------------------------------------------------------------- şablon simgeleri
TEMPLATE_MAIN_TYPE = {
    "fluid_flow": "fluid_flow",
    "geometry": "geometry",
    "mesh": "mesh",
    "oscar": "setup",
    "mihad_corrected": "setup",
    "fluid_flow_corrected": "fluid_flow",
    "oscar_private": "setup",
    "fluid_flow_private": "fluid_flow",
    "results": "results",
    "external_data": "external_data",
    "doe": "doe",
    "direct_opt": "optimization",
    "swirler_designer": "swirler_design",
    "requirements": "requirements",
}


#: OSCAR Private şablonları: OpenFOAM'lu eşleniğinin simgesi + sağ altta "P" rozeti
PRIVATE_TEMPLATES = ("oscar_private", "fluid_flow_private")


def _paint_private_badge(p: QPainter, rect: QRectF) -> None:
    p.save()
    p.setRenderHint(QPainter.Antialiasing, True)
    side = min(rect.width(), rect.height())
    p.translate(rect.center().x() - side / 2, rect.center().y() - side / 2)
    p.scale(side / 16.0, side / 16.0)
    p.setPen(_pen("#4a0d67", 0.7))
    p.setBrush(QColor("#8e24aa"))
    p.drawEllipse(QRectF(8.2, 8.2, 7.6, 7.6))
    f = QFont("Arial")
    f.setPixelSize(6)
    f.setBold(True)
    p.setFont(f)
    p.setPen(QColor("white"))
    p.drawText(QRectF(8.2, 8.2, 7.6, 7.6), Qt.AlignCenter, "P")
    p.restore()


def paint_template(p: QPainter, rect: QRectF, template_id: str) -> None:
    _paint_template_base(p, rect, template_id)
    if template_id in PRIVATE_TEMPLATES:
        _paint_private_badge(p, rect)


def _paint_template_base(p: QPainter, rect: QRectF, template_id: str) -> None:
    key = TEMPLATE_MAIN_TYPE.get(template_id, template_id)
    if key in TEMPLATE_PACK_ICONS and paint_pack_icon(p, rect, TEMPLATE_PACK_ICONS[key]):
        return
    if key == "fluid_flow":
        p.save()
        p.setRenderHint(QPainter.Antialiasing, True)
        side = min(rect.width(), rect.height())
        p.translate(rect.center().x() - side / 2, rect.center().y() - side / 2)
        p.scale(side / 16.0, side / 16.0)
        g = QRadialGradient(QPointF(6, 6), 9)
        g.setColorAt(0, QColor("#7ec8ff"))
        g.setColorAt(1, QColor("#0b5fa5"))
        p.setPen(_pen("#08457a", 0.8))
        p.setBrush(QBrush(g))
        p.drawRoundedRect(QRectF(1, 1, 14, 14), 3, 3)
        p.setPen(_pen("white", 1.3))
        p.setBrush(Qt.NoBrush)
        for y in (5.0, 8.0, 11.0):
            path = QPainterPath(QPointF(3, y))
            path.cubicTo(6, y - 2.5, 9, y + 2.5, 13, y)
            p.drawPath(path)
        p.restore()
    else:
        paint_cell_type(p, rect, key)


# --------------------------------------------------------------------------- QIcon üreticileri
def _icon_from(painter_fn, size=16) -> QIcon:
    icon = QIcon()
    for s in (size, 24, 32, 48, 64):
        pm = QPixmap(s, s)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        painter_fn(p, QRectF(0, 0, s, s))
        p.end()
        icon.addPixmap(pm)
    return icon


@lru_cache(maxsize=None)
def state_icon(state: str) -> QIcon:
    return _icon_from(lambda p, r: paint_state(p, r, state))


@lru_cache(maxsize=None)
def cell_type_icon(cell_type: str) -> QIcon:
    return _icon_from(lambda p, r: paint_cell_type(p, r, cell_type))


@lru_cache(maxsize=None)
def template_icon(template_id: str) -> QIcon:
    return _icon_from(lambda p, r: paint_template(p, r, template_id))


def _paint_ribbon_template(p: QPainter, rect: QRectF, template_id: str) -> None:
    key = TEMPLATE_MAIN_TYPE.get(template_id, template_id)
    name = RIBBON_CELL_PACK_ICONS.get(norm_type(key))
    if name and paint_pack_icon(p, rect, name):
        if template_id in PRIVATE_TEMPLATES:
            _paint_private_badge(p, rect)
        return
    paint_template(p, rect, template_id)


@lru_cache(maxsize=None)
def ribbon_template_icon(template_id: str) -> QIcon:
    """Şerit düğmesi için şablon simgesi: tüm şablonlar aynı çizgi diliyle (32 px'te de keskin)."""
    return _icon_from(lambda p, r: _paint_ribbon_template(p, r, template_id))


def _paint_action(p: QPainter, r: QRectF, name: str) -> None:
    if name in ACTION_PACK_ICONS and paint_pack_icon(p, r, ACTION_PACK_ICONS[name]):
        return
    p.save()
    p.setRenderHint(QPainter.Antialiasing, True)
    side = min(r.width(), r.height())
    p.scale(side / 16.0, side / 16.0)
    if name == "update_project":
        paint_state(p, QRectF(0, 0, 16, 16), "update")
    elif name == "refresh_project":
        paint_state(p, QRectF(0, 0, 16, 16), "refresh")
    elif name == "update_dps":
        paint_state(p, QRectF(0, 0, 13, 13), "update")
        p.setPen(_pen("#3a2f7a", 0.6))
        p.setBrush(QColor("#e6e1ff"))
        p.drawRect(QRectF(8, 8, 7.5, 7.5))
        f = QFont("Arial")
        f.setPixelSize(6)
        f.setBold(True)
        p.setFont(f)
        p.drawText(QRectF(8, 8, 7.5, 7.5), Qt.AlignCenter, "DP")
    elif name == "stop":
        p.setPen(_pen("#7a0000", 0.8))
        p.setBrush(QColor("#d93025"))
        p.drawRoundedRect(QRectF(2.5, 2.5, 11, 11), 1.5, 1.5)
    elif name == "save":
        p.setPen(_pen("#0d3c74", 0.8))
        p.setBrush(QColor("#2b6cb0"))
        p.drawRoundedRect(QRectF(1.5, 1.5, 13, 13), 1.5, 1.5)
        p.setBrush(QColor("white"))
        p.drawRect(QRectF(4, 2, 8, 5))
        p.setBrush(QColor("#cfd8e3"))
        p.drawRect(QRectF(4, 9.5, 8, 5))
    elif name == "open":
        paint_cell_type(p, QRectF(0, 0, 16, 16), "external_data")
    elif name == "new":
        p.setPen(_pen("#555", 0.8))
        p.setBrush(QColor("white"))
        p.drawPolygon(_poly((3, 1), (10, 1), (13, 4), (13, 15), (3, 15)))
        p.setPen(_pen("#1f7a1f", 1.8))
        p.drawLine(QPointF(8, 6), QPointF(8, 12))
        p.drawLine(QPointF(5, 9), QPointF(11, 9))
    elif name == "undo" or name == "redo":
        p.setPen(_pen("#1565c0", 1.8))
        p.setBrush(Qt.NoBrush)
        if name == "redo":
            p.translate(16, 0)
            p.scale(-1, 1)
        path = QPainterPath(QPointF(4, 6))
        path.cubicTo(9, 2, 15, 6, 13, 12)
        p.drawPath(path)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#1565c0"))
        p.drawPolygon(_poly((1.5, 6.5), (6.5, 2.5), (6.5, 9)))
    elif name == "layout":
        p.setPen(_pen("#555", 0.8))
        p.setBrush(QColor("#d8e8fb"))
        for x, y in ((1, 1), (9, 1), (1, 9), (9, 9)):
            p.drawRect(QRectF(x, y, 6, 6))
    elif name == "zoom_fit":
        p.setPen(_pen("#333", 1.4))
        p.setBrush(QColor("#eef6ff"))
        p.drawEllipse(QRectF(1.5, 1.5, 9, 9))
        p.drawLine(QPointF(9.5, 9.5), QPointF(14.5, 14.5))
    elif name == "script":
        p.setPen(_pen("#555", 0.8))
        p.setBrush(QColor("#fffbe6"))
        p.drawRect(QRectF(2, 1, 12, 14))
        p.setPen(_pen("#1565c0", 1.0))
        for y in (4, 7, 10, 13):
            p.drawLine(QPointF(4, y), QPointF(12 - (y % 3), y))
    elif name == "archive":
        p.setPen(_pen("#5d4a00", 0.8))
        p.setBrush(QColor("#e8c47a"))
        p.drawRect(QRectF(1.5, 4, 13, 10.5))
        p.setBrush(QColor("#f5dca3"))
        p.drawRect(QRectF(0.8, 1.5, 14.4, 3))
        p.setPen(_pen("#5d4a00", 1.2))
        p.drawLine(QPointF(6, 7.5), QPointF(10, 7.5))
    elif name == "params":
        paint_cell_type(p, QRectF(0, 0, 16, 16), "parameters")
    elif name == "options":
        paint_cell_type(p, QRectF(0, 0, 16, 16), "setup")
    else:
        paint_cell_type(p, QRectF(0, 0, 16, 16), name)
    p.restore()


@lru_cache(maxsize=None)
def action_icon(name: str) -> QIcon:
    return _icon_from(lambda p, r: _paint_action(p, r, name))


_RES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "resources")
_APP_ICON_SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def _painted_app_icon() -> QIcon:
    """Kaynak dosyalar yoksa yedek: kodla çizilen basit ikon."""
    def fn(p: QPainter, r: QRectF):
        p.save()
        p.setRenderHint(QPainter.Antialiasing, True)
        s = min(r.width(), r.height())
        p.scale(s / 16.0, s / 16.0)
        p.setPen(_pen("#0b3d6e", 0.8))
        p.setBrush(QColor("#1565c0"))
        p.drawRoundedRect(QRectF(0.5, 0.5, 15, 15), 3, 3)
        p.setBrush(QColor("white"))
        p.setPen(Qt.NoPen)
        p.drawRect(QRectF(3, 3, 4, 10))
        p.drawRect(QRectF(9, 3, 4, 10))
        p.setBrush(QColor("#ffd21f"))
        p.drawRect(QRectF(7, 7, 2, 2))
        p.restore()
    return _icon_from(fn, 16)


@lru_cache(maxsize=None)
def app_icon() -> QIcon:
    """MiHAD logosu (resources/wb_<boyut>.png, 16–256 px)."""
    icon = QIcon()
    for size in _APP_ICON_SIZES:
        path = os.path.join(_RES_DIR, f"wb_{size}.png")
        if os.path.isfile(path):
            icon.addFile(path, QSize(size, size))
    return icon if not icon.isNull() else _painted_app_icon()
