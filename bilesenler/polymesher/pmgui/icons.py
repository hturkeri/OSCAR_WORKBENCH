"""Original product icons, drawn with QPainter (no image files, no third-party artwork).

icon(name, size) returns a QIcon rendered at the screen's device pixel ratio; status icons are used together
with a status text everywhere (state is never shown by colour alone)."""
import math
import os

from PyQt5 import QtCore, QtGui, QtWidgets
from PyQt5.QtCore import QPointF, QRectF, Qt

from .theme import TOKENS

_cache = {}
C = TOKENS.colors

INK = "#34414F"  # outline colour of the line icons
MESH = "#D9A21B"  # small golden mesh accents (as observed in the reference: yellow only on small mesh icons)
BLUE = "#3C6EAE"


def _dpr():
    app = QtWidgets.QApplication.instance()
    try:
        return max(1.0, float(app.devicePixelRatio())) if app else 1.0
    except Exception:  # noqa: BLE001
        return 1.0


def _pen(col, w=1.0):
    p = QtGui.QPen(QtGui.QColor(col), w)
    p.setCapStyle(Qt.RoundCap)
    p.setJoinStyle(Qt.RoundJoin)
    return p


def _poly(*pts):
    return QtGui.QPolygonF([QPointF(x, y) for x, y in pts])


# every painter function draws into a 16 x 16 unit box
def _status_done(p):
    p.setPen(_pen(C.ok, 2.4))
    p.drawPolyline(_poly((3, 8.5), (6.5, 12), (13, 4)))


def _status_pending(p):  # lightning bolt
    p.setPen(_pen("#8A6300", 0.8))
    p.setBrush(QtGui.QColor(C.pending))
    p.drawPolygon(_poly((9.5, 1), (3.5, 9), (7.5, 9), (6, 15), (12.5, 6.5), (8.5, 6.5), (10.5, 1)))


def _status_running(p):  # two circular arrows
    p.setPen(_pen(C.running, 1.8))
    p.setBrush(Qt.NoBrush)
    r = QRectF(3, 3, 10, 10)
    p.drawArc(r, 30 * 16, 140 * 16)
    p.drawArc(r, 210 * 16, 140 * 16)
    p.setBrush(QtGui.QColor(C.running))
    p.setPen(Qt.NoPen)
    p.drawPolygon(_poly((2.2, 6.5), (4.8, 9.6), (6.0, 5.6)))
    p.drawPolygon(_poly((13.8, 9.5), (11.2, 6.4), (10.0, 10.4)))


def _status_stale(p):  # warning triangle with "!"
    p.setPen(_pen("#7A4600", 0.9))
    p.setBrush(QtGui.QColor("#F2A23A"))
    p.drawPolygon(_poly((8, 1.5), (15, 14), (1, 14)))
    p.setPen(_pen("#2B1A00", 1.8))
    p.drawLine(QPointF(8, 5.8), QPointF(8, 9.8))
    p.drawPoint(QPointF(8, 12.2))


def _status_failed(p):  # red disc with a white cross
    p.setPen(Qt.NoPen)
    p.setBrush(QtGui.QColor(C.failed))
    p.drawEllipse(QRectF(1.5, 1.5, 13, 13))
    p.setPen(_pen("#FFFFFF", 2.0))
    p.drawLine(QPointF(5.3, 5.3), QPointF(10.7, 10.7))
    p.drawLine(QPointF(10.7, 5.3), QPointF(5.3, 10.7))


def _status_blocked(p):  # padlock
    p.setPen(_pen(C.blocked, 1.6))
    p.setBrush(Qt.NoBrush)
    p.drawArc(QRectF(5, 2, 6, 8), 0, 180 * 16)
    p.drawLine(QPointF(5, 6), QPointF(5, 8))
    p.drawLine(QPointF(11, 6), QPointF(11, 8))
    p.setPen(_pen("#4F565F", 0.8))
    p.setBrush(QtGui.QColor("#A4ABB4"))
    p.drawRoundedRect(QRectF(3, 7.5, 10, 7), 1.2, 1.2)


def _status_none(p):
    pass


def _status_waiting(p):  # hollow circle: not started yet
    p.setPen(_pen(C.blocked, 1.4))
    p.setBrush(Qt.NoBrush)
    p.drawEllipse(QRectF(3.5, 3.5, 9, 9))


def _status_unused(p):  # short grey dash: optional step that is not used (nothing to do, no fault)
    p.setPen(_pen(C.blocked, 1.8))
    p.drawLine(QPointF(4.5, 8), QPointF(11.5, 8))


def _status_skipped(p):  # arrow jumping over a bar: stage skipped
    p.setPen(_pen(C.blocked, 1.6))
    p.setBrush(Qt.NoBrush)
    path = QtGui.QPainterPath(QPointF(2, 11))
    path.cubicTo(QPointF(4, 3), QPointF(11, 3), QPointF(13, 9))
    p.drawPath(path)
    p.drawPolyline(_poly((10.2, 8.4), (13, 9.6), (14, 6.6)))
    p.drawLine(QPointF(7.5, 9.5), QPointF(7.5, 14.5))


def _cube(p, x=2.5, y=3.5, s=8.5, d=3.5, fill="#E6EBF2"):
    p.setPen(_pen(INK, 1.0))
    p.setBrush(QtGui.QColor(fill))
    p.drawPolygon(_poly((x, y + d), (x + s, y + d), (x + s, y + d + s), (x, y + d + s)))
    p.setBrush(QtGui.QColor("#CBD4E0"))
    p.drawPolygon(_poly((x, y + d), (x + d, y), (x + s + d, y), (x + s, y + d)))
    p.setBrush(QtGui.QColor("#B4C0CF"))
    p.drawPolygon(_poly((x + s, y + d), (x + s + d, y), (x + s + d, y + s), (x + s, y + d + s)))


def _task_import(p):
    _cube(p, 1.5, 5, 8, 3)
    p.setPen(_pen(BLUE, 1.8))
    p.drawLine(QPointF(12.5, 1), QPointF(12.5, 7.5))
    p.drawPolyline(_poly((10, 5.2), (12.5, 7.8), (15, 5.2)))


def _task_zones(p):
    p.setPen(_pen(INK, 1.0))
    for (x, y, col) in ((1.5, 1.5, "#5E9CD6"), (8.5, 1.5, "#EC974E"), (1.5, 8.5, "#78BE6E"), (8.5, 8.5, "#C0C0C0")):
        p.setBrush(QtGui.QColor(col))
        p.drawRect(QRectF(x, y, 6, 6))


def _task_periodic(p):
    p.setPen(_pen(INK, 1.0))
    p.setBrush(QtGui.QColor("#2173E6"))
    p.drawPolygon(_poly((1.5, 13), (5, 3), (7, 3), (3.5, 13)))
    p.setBrush(QtGui.QColor("#D6288C"))
    p.drawPolygon(_poly((9, 13), (12.5, 3), (14.5, 3), (11, 13)))
    p.setPen(_pen(INK, 1.2))
    p.setBrush(Qt.NoBrush)
    p.drawArc(QRectF(4, 0.5, 9, 7), 20 * 16, 140 * 16)


def _task_local(p):  # fine grid inside a coarse one
    p.setPen(_pen(INK, 1.0))
    p.setBrush(QtGui.QColor("#F4F6F9"))
    p.drawRect(QRectF(1.5, 1.5, 13, 13))
    p.drawLine(QPointF(8, 1.5), QPointF(8, 14.5))
    p.drawLine(QPointF(1.5, 8), QPointF(14.5, 8))
    p.setPen(_pen(MESH, 0.9))
    for k in (9.6, 11.2, 12.9):
        p.drawLine(QPointF(k, 8), QPointF(k, 14.5))
        p.drawLine(QPointF(8, k), QPointF(14.5, k))


def _tri_mesh(p, col=MESH):
    p.setPen(_pen(INK, 0.9))
    p.setBrush(QtGui.QColor("#FBEBC2"))
    p.drawPolygon(_poly((1.5, 13.5), (8, 2), (14.5, 13.5)))
    p.setPen(_pen(col, 0.9))
    p.drawLine(QPointF(4.75, 7.75), QPointF(11.25, 7.75))
    p.drawLine(QPointF(4.75, 7.75), QPointF(8, 13.5))
    p.drawLine(QPointF(11.25, 7.75), QPointF(8, 13.5))


def _task_surface(p):  # triangulated square patch
    p.setPen(_pen(INK, 0.9))
    p.setBrush(QtGui.QColor("#FBEBC2"))
    p.drawRect(QRectF(1.5, 2.5, 13, 11))
    p.setPen(_pen(MESH, 0.9))
    p.drawLine(QPointF(8, 2.5), QPointF(8, 13.5))
    p.drawLine(QPointF(1.5, 8), QPointF(14.5, 8))
    p.drawLine(QPointF(1.5, 2.5), QPointF(14.5, 13.5))
    p.drawLine(QPointF(1.5, 13.5), QPointF(14.5, 2.5))


def _task_layers(p):
    p.setPen(_pen(INK, 1.0))
    p.setBrush(QtGui.QColor("#C0C0C0"))
    p.drawRect(QRectF(1.5, 12, 13, 2.5))
    p.setPen(_pen(MESH, 1.1))
    for k, y in enumerate((10.3, 8.4, 6.2, 3.6)):
        p.drawLine(QPointF(1.5, y), QPointF(14.5, y))
    p.setPen(_pen(INK, 0.8))
    for x in (4.5, 8, 11.5):
        p.drawLine(QPointF(x, 3.6), QPointF(x, 12))


def _hexagon(p, cx, cy, r, fill):
    pts = [(cx + r * math.cos(math.radians(60 * k + 30)), cy + r * math.sin(math.radians(60 * k + 30))) for k in range(6)]
    p.setBrush(QtGui.QColor(fill))
    p.drawPolygon(_poly(*pts))


def _task_volume(p):
    p.setPen(_pen(INK, 0.9))
    _hexagon(p, 5, 5, 3.6, "#FBEBC2")
    _hexagon(p, 11.2, 5, 3.6, "#F5D98A")
    _hexagon(p, 8.1, 10.4, 3.6, "#EBC25A")


def _folder(p):
    p.setPen(_pen("#7A5A12", 1.0))
    p.setBrush(QtGui.QColor("#F2CE6B"))
    p.drawPolygon(_poly((1.5, 4), (6, 4), (7.5, 5.5), (14.5, 5.5), (14.5, 13.5), (1.5, 13.5)))


def _save(p):
    p.setPen(_pen(INK, 1.0))
    p.setBrush(QtGui.QColor("#5B7AA6"))
    p.drawRoundedRect(QRectF(1.5, 1.5, 13, 13), 1.5, 1.5)
    p.setBrush(QtGui.QColor("#FFFFFF"))
    p.drawRect(QRectF(4, 1.5, 8, 5))
    p.setBrush(QtGui.QColor("#DDE3EC"))
    p.drawRect(QRectF(3.5, 9, 9, 5.5))


def _fit(p):
    p.setPen(_pen(INK, 1.4))
    for (x, y, dx, dy) in ((1.5, 1.5, 1, 1), (14.5, 1.5, -1, 1), (1.5, 14.5, 1, -1), (14.5, 14.5, -1, -1)):
        p.drawLine(QPointF(x, y), QPointF(x + 4 * dx, y))
        p.drawLine(QPointF(x, y), QPointF(x, y + 4 * dy))
    _cube(p, 4.5, 5.0, 5, 2)


def _iso(p):
    _cube(p, 2, 4, 9, 4)


def _arrow(p, left):
    p.setPen(_pen(INK, 1.8))
    if left:
        p.drawLine(QPointF(14, 8), QPointF(3, 8))
        p.drawPolyline(_poly((7, 3.5), (2.5, 8), (7, 12.5)))
    else:
        p.drawLine(QPointF(2, 8), QPointF(13, 8))
        p.drawPolyline(_poly((9, 3.5), (13.5, 8), (9, 12.5)))


def _perspective(p):
    p.setPen(_pen(INK, 1.0))
    p.setBrush(QtGui.QColor("#E6EBF2"))
    p.drawPolygon(_poly((1.5, 13.5), (5, 3), (11, 3), (14.5, 13.5)))
    p.setPen(_pen("#8C97A6", 0.8))
    p.drawLine(QPointF(8, 3), QPointF(8, 13.5))
    p.drawLine(QPointF(3.2, 8.2), QPointF(12.8, 8.2))


def _camera(p):
    p.setPen(_pen(INK, 1.0))
    p.setBrush(QtGui.QColor("#9AA8BC"))
    p.drawRoundedRect(QRectF(1.5, 4.5, 13, 9), 1.5, 1.5)
    p.drawRect(QRectF(5, 2.5, 4, 2))
    p.setBrush(QtGui.QColor("#FFFFFF"))
    p.drawEllipse(QRectF(5, 6, 6, 6))


def _edges(p):
    _tri_mesh(p, INK)


def _surface(p):
    p.setPen(_pen(INK, 1.0))
    p.setBrush(QtGui.QColor("#9FB4D0"))
    p.drawPolygon(_poly((1.5, 13.5), (8, 2), (14.5, 13.5)))


def _wire(p):
    p.setPen(_pen(INK, 1.0))
    p.setBrush(Qt.NoBrush)
    p.drawPolygon(_poly((1.5, 13.5), (8, 2), (14.5, 13.5)))
    p.drawLine(QPointF(4.75, 7.75), QPointF(11.25, 7.75))
    p.drawLine(QPointF(4.75, 7.75), QPointF(8, 13.5))
    p.drawLine(QPointF(11.25, 7.75), QPointF(8, 13.5))


def _transparent(p):
    p.setPen(_pen(INK, 1.0))
    p.setBrush(QtGui.QColor(95, 140, 200, 90))
    p.drawRect(QRectF(1.5, 4.5, 9, 9))
    p.setBrush(QtGui.QColor(230, 150, 80, 110))
    p.drawRect(QRectF(5.5, 1.5, 9, 9))


def _eye(p, slash=False, box=False):
    p.setPen(_pen(INK, 1.1))
    p.setBrush(QtGui.QColor("#FFFFFF"))
    path = QtGui.QPainterPath()
    path.moveTo(1, 8)
    path.quadTo(8, 1, 15, 8)
    path.quadTo(8, 15, 1, 8)
    p.drawPath(path)
    p.setBrush(QtGui.QColor(BLUE))
    p.drawEllipse(QRectF(5.5, 5.5, 5, 5))
    if slash:
        p.setPen(_pen(C.failed, 1.8))
        p.drawLine(QPointF(2.5, 14), QPointF(13.5, 2))
    if box:
        p.setPen(_pen(MESH, 1.2))
        p.setBrush(Qt.NoBrush)
        p.drawRect(QRectF(0.8, 0.8, 14.4, 14.4))


def _select(p):  # mouse pointer
    p.setPen(_pen(INK, 1.0))
    p.setBrush(QtGui.QColor("#FFFFFF"))
    p.drawPolygon(_poly((4, 1.5), (4, 13), (6.8, 10.4), (9, 15), (10.8, 14.1), (8.6, 9.6), (12.4, 9.6)))


def _boxzoom(p):
    pen = _pen(INK, 1.0)
    pen.setStyle(Qt.DashLine)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    p.drawRect(QRectF(1.5, 1.5, 9, 7))
    p.setPen(_pen(INK, 1.3))
    p.drawEllipse(QRectF(6.5, 6.5, 5.5, 5.5))
    p.drawLine(QPointF(11.3, 11.3), QPointF(14.5, 14.5))


def _clip(p):
    _cube(p, 2, 4, 9, 4, "#FFFFFF")
    p.setPen(_pen(C.per_b, 1.2))
    p.setBrush(QtGui.QColor(214, 40, 140, 70))
    p.drawPolygon(_poly((6.5, 5), (10.5, 1), (10.5, 12), (6.5, 16)))


def _flip(p):
    p.setPen(_pen(INK, 1.4))
    p.drawLine(QPointF(8, 1.5), QPointF(8, 14.5))
    p.drawPolyline(_poly((5.5, 4), (2, 8), (5.5, 12)))
    p.drawPolyline(_poly((10.5, 4), (14, 8), (10.5, 12)))


def _quality(p):  # gauge with a star
    p.setPen(_pen(INK, 1.0))
    p.setBrush(QtGui.QColor("#FBEBC2"))
    p.drawEllipse(QRectF(1.5, 1.5, 13, 13))
    p.setBrush(QtGui.QColor(MESH))
    pts = []
    for k in range(10):
        r = 5.0 if k % 2 == 0 else 2.2
        a = math.radians(-90 + 36 * k)
        pts.append((8 + r * math.cos(a), 8.3 + r * math.sin(a)))
    p.drawPolygon(_poly(*pts))


def _check(p):
    p.setPen(_pen(INK, 1.0))
    p.setBrush(QtGui.QColor("#FBEBC2"))
    p.drawEllipse(QRectF(1.5, 1.5, 13, 13))
    p.setPen(_pen(INK, 1.8))
    p.drawPolyline(_poly((4.5, 8.3), (7, 10.8), (11.5, 5.5)))


def _undo(p):
    p.setPen(_pen(INK, 1.6))
    p.setBrush(Qt.NoBrush)
    p.drawArc(QRectF(3, 4, 11, 10), 90 * 16, -200 * 16)
    p.drawPolyline(_poly((5.5, 1.5), (3, 4.4), (6.2, 6.6)))


def _history(p):
    p.setPen(_pen(INK, 1.2))
    p.setBrush(QtGui.QColor("#FFFFFF"))
    p.drawEllipse(QRectF(1.5, 1.5, 13, 13))
    p.drawLine(QPointF(8, 8), QPointF(8, 4))
    p.drawLine(QPointF(8, 8), QPointF(11, 9.5))


def _stop(p):
    p.setPen(_pen("#7A1A1A", 1.0))
    p.setBrush(QtGui.QColor(C.failed))
    p.drawRoundedRect(QRectF(3, 3, 10, 10), 1.5, 1.5)


def _bounds(p):
    p.setPen(_pen(INK, 1.0))
    p.setBrush(Qt.NoBrush)
    p.drawRect(QRectF(1.5, 4, 13, 8))
    p.setPen(_pen(BLUE, 1.4))
    p.drawLine(QPointF(5, 2), QPointF(5, 14))
    p.drawLine(QPointF(11, 2), QPointF(11, 14))


def _prefs(p):
    p.setPen(_pen(INK, 1.0))
    p.setBrush(QtGui.QColor("#CBD4E0"))
    for k in range(8):
        a = math.radians(22.5 + 45 * k)
        p.drawRect(QRectF(8 + 5.4 * math.cos(a) - 1.3, 8 + 5.4 * math.sin(a) - 1.3, 2.6, 2.6))
    p.drawEllipse(QRectF(3.2, 3.2, 9.6, 9.6))
    p.setBrush(QtGui.QColor("#FFFFFF"))
    p.drawEllipse(QRectF(6, 6, 4, 4))


def _help(p):
    p.setPen(_pen(INK, 1.0))
    p.setBrush(QtGui.QColor("#FFFFFF"))
    p.drawEllipse(QRectF(1.5, 1.5, 13, 13))
    f = p.font()
    f.setPixelSize(10)
    f.setBold(True)
    p.setFont(f)
    p.drawText(QRectF(1.5, 1.5, 13, 13), Qt.AlignCenter, "?")


_PAINTERS = {
    "done": _status_done, "pending": _status_pending, "running": _status_running, "stale": _status_stale,
    "failed": _status_failed, "blocked": _status_blocked, "none": _status_none,
    "waiting": _status_waiting, "skipped": _status_skipped, "unused": _status_unused,
    "task_import": _task_import, "task_zones": _task_zones, "task_periodic": _task_periodic, "task_local": _task_local,
    "task_surface": _task_surface, "task_layers": _task_layers, "task_volume": _task_volume,
    "open": _folder, "save": _save, "import": _task_import, "fit": _fit, "iso": _iso,
    "back": lambda p: _arrow(p, True), "forward": lambda p: _arrow(p, False), "perspective": _perspective,
    "camera": _camera, "edges": _edges, "surface": _surface, "wire": _wire, "transparent": _transparent,
    "hide": lambda p: _eye(p, slash=True), "isolate": lambda p: _eye(p, box=True), "show": _eye,
    "select": _select, "boxzoom": _boxzoom, "clip": _clip, "flip": _flip, "quality": _quality, "check": _check,
    "undo": _undo, "history": _history, "stop": _stop, "bounds": _bounds, "prefs": _prefs, "help": _help,
    "surface_mesh": _task_surface, "volume_mesh": _task_volume,
}


# MiHAD simge paketi (pmgui/resources/mihad_icons/<tema>/<ad>.svg, 24x24 çizgi simgeler).
# Eşleşen adlar paketten çizilir; durum simgeleri ve paketteki karşılığı olmayanlar yukarıdaki çizimleri kullanır.
PACK_THEME = "light"
_PACK_MAP = {"open": "open", "save": "save", "import": "import", "task_import": "import", "undo": "undo",
             "stop": "stop", "prefs": "settings", "iso": "geometry", "clip": "section", "select": "select_face",
             "task_surface": "mesh", "surface_mesh": "mesh", "task_local": "refine", "boxzoom": "search",
             "volume_mesh": "task_volume", "help": "shortcuts", "workflow": "flow", "grp_geometry": "geometry",
             "grp_zones": "boundary", "grp_mesh": "mesh"}
COLOR_PACK = "renkli"
_RES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "resources")
_svg_cache = {}


def _pack_renderer(name):
    """Pack SVG of an icon key. The filled colour pack (mihad_icons/renkli, see renkli_simgeler_uret.py) comes first,
    then the line pack (serit_simgeleri_uret.py); in each the file named like the key, else the file the key is
    mapped to."""
    if name not in _svg_cache:
        r = None
        for theme, pack in ((COLOR_PACK, name), (COLOR_PACK, _PACK_MAP.get(name)), (PACK_THEME, name),
                            (PACK_THEME, _PACK_MAP.get(name))):
            path = os.path.join(_RES, "mihad_icons", theme, pack + ".svg") if pack else ""
            if path and os.path.isfile(path):
                try:
                    from PyQt5.QtSvg import QSvgRenderer
                    r = QSvgRenderer(path)
                    r = r if r.isValid() else None
                except ImportError:
                    r = None
                if r is not None:
                    break
        _svg_cache[name] = r
    return _svg_cache[name]


def pixmap(name, size=16, dpr=None):
    dpr = dpr or _dpr()
    key = ("pm", name, size, dpr)
    if key in _cache:
        return _cache[key]
    pm = QtGui.QPixmap(int(math.ceil(size * dpr)), int(math.ceil(size * dpr)))
    pm.fill(Qt.transparent)
    pm.setDevicePixelRatio(dpr)
    p = QtGui.QPainter(pm)
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    p.scale(size / 16.0, size / 16.0)
    r = _pack_renderer(name)
    if r is not None:
        r.render(p, QRectF(0, 0, 16, 16))
    else:
        _PAINTERS.get(name, _status_none)(p)
    p.end()
    _cache[key] = pm
    return pm


def icon(name, size=16):
    key = ("icon", name, size)
    if key not in _cache:
        ic = QtGui.QIcon()
        for s in sorted({size, 16, 24, 32}):
            ic.addPixmap(pixmap(name, s))
        _cache[key] = ic
    return _cache[key]


def combined(names, size=16, gap=3):
    """Icons side by side in one pixmap (status icon + task icon in the workflow tree)."""
    dpr = _dpr()
    key = ("combo", tuple(names), size, gap, dpr)
    if key in _cache:
        return _cache[key]
    w = size * len(names) + gap * (len(names) - 1)
    pm = QtGui.QPixmap(int(math.ceil(w * dpr)), int(math.ceil(size * dpr)))
    pm.fill(Qt.transparent)
    pm.setDevicePixelRatio(dpr)
    p = QtGui.QPainter(pm)
    for k, n in enumerate(names):
        p.drawPixmap(QtCore.QPointF(k * (size + gap), 0), pixmap(n, size, dpr))
    p.end()
    ic = QtGui.QIcon(pm)
    _cache[key] = ic
    return ic


def app_icon():
    """polyMesher logosu: MiHAD logosu + yeşil ağ rozeti (resources/polymesher_<boyut>.png)."""
    ic = QtGui.QIcon()
    for s in (16, 20, 24, 32, 40, 48, 64, 128, 256):
        f = os.path.join(_RES, "polymesher_%d.png" % s)
        if os.path.isfile(f):
            ic.addFile(f, QtCore.QSize(s, s))
    if not ic.isNull():
        return ic
    for s in (16, 24, 32, 48, 64):
        ic.addPixmap(pixmap("task_volume", s, 1.0))
    return ic
