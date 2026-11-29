"""İzleme grafikleri (yalnız QPainter): yakınsama, tarama (değişken–amaç / değişken düzlemi / paralel koordinatlar),
çözücü kalıntıları (log ölçek). Fare ile noktanın üzerine gelince ipucu (QToolTip)."""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QToolTip, QWidget

BG = QColor("white")
FRAME = QColor("#c9ced6")
GRIDC = QColor("#eef1f5")
AXIS_TXT = QColor("#555b66")
TITLE = QColor("#1a1a1a")
BEST = QColor("#2e9d3a")
OKC = QColor("#2f6fd0")
BADC = QColor("#d93025")
INFC = QColor("#e8890c")
FIELD_COLORS = ["#2f6fd0", "#d93025", "#2e9d3a", "#8e44ad", "#e8890c", "#00838f", "#6d4c41", "#c2185b", "#455a64"]


def _finite(v):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def ramp(t: float) -> QColor:
    """Sıralı renk rampası (koyu mavi → camgöbeği → sarı), t∈[0,1]."""
    t = max(0.0, min(1.0, float(t)))
    stops = [(0.0, (38, 52, 140)), (0.35, (33, 130, 170)), (0.65, (58, 178, 120)), (1.0, (240, 200, 40))]
    for (t0, c0), (t1, c1) in zip(stops, stops[1:]):
        if t <= t1:
            u = (t - t0) / (t1 - t0) if t1 > t0 else 0
            return QColor(*[int(a + (b - a) * u) for a, b in zip(c0, c1)])
    return QColor(*stops[-1][1])


def nice_ticks(lo: float, hi: float, n: int = 5) -> list[float]:
    if not (math.isfinite(lo) and math.isfinite(hi)) or hi <= lo:
        return [lo]
    raw = (hi - lo) / max(1, n)
    mag = 10 ** math.floor(math.log10(raw))
    step = min((m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw), default=raw)
    t = math.ceil(lo / step) * step
    out = []
    while t <= hi + step * 1e-6:
        out.append(0.0 if abs(t) < step * 1e-9 else t)
        t += step
    return out


def tick_text(v: float) -> str:
    if v == 0:
        return "0"
    a = abs(v)
    if a >= 1e5 or a < 1e-3:
        return f"{v:.1e}"
    return f"{v:.4g}"


def star(c: QPointF, r: float) -> QPolygonF:
    pts = []
    for k in range(10):
        a = -math.pi / 2 + k * math.pi / 5
        rr = r if k % 2 == 0 else r * 0.45
        pts.append(QPointF(c.x() + rr * math.cos(a), c.y() + rr * math.sin(a)))
    return QPolygonF(pts)


class _Chart(QWidget):
    """Ortak: başlık, çizim alanı, ipucu için nokta listesi (x, y, metin)."""

    L, R, T, B = 60, 14, 26, 34

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setMinimumHeight(170)
        self.title = ""
        self.subtitle = ""
        self._hits: list[tuple[QPointF, str]] = []

    def plot_rect(self) -> QRectF:
        return QRectF(self.L, self.T, max(10, self.width() - self.L - self.R), max(10, self.height() - self.T - self.B))

    def _frame(self, p: QPainter):
        p.setRenderHint(QPainter.Antialiasing, True)
        p.fillRect(self.rect(), BG)
        f = QFont(self.font())
        f.setBold(True)
        p.setFont(f)
        p.setPen(TITLE)
        fm = QFontMetricsF(f)
        sub_w = QFontMetricsF(self.font()).horizontalAdvance(self.subtitle) + 16 if self.subtitle else 0
        p.drawText(QRectF(8, 3, self.width() - 16, self.T - 6), Qt.AlignVCenter | Qt.AlignLeft,
                   fm.elidedText(self.title, Qt.ElideRight, max(40.0, self.width() - 16 - sub_w)))
        p.setFont(self.font())
        if self.subtitle:
            p.setPen(AXIS_TXT)
            p.drawText(QRectF(8, 3, self.width() - 16, self.T - 6), Qt.AlignVCenter | Qt.AlignRight, self.subtitle)
        pr = self.plot_rect()
        p.setPen(QPen(FRAME, 1))
        p.setBrush(Qt.NoBrush)
        p.drawRect(pr)
        return pr

    def _empty(self, p, pr, text="Henüz değerlendirme yok"):
        p.setPen(QColor("#8a9099"))
        p.drawText(pr, Qt.AlignCenter, text)

    def _yaxis(self, p, pr, y0, y1, Y, label=""):
        for t in nice_ticks(y0, y1, 5):
            yy = Y(t)
            if pr.top() - 1 <= yy <= pr.bottom() + 1:
                p.setPen(QPen(GRIDC, 1))
                p.drawLine(QPointF(pr.left() + 1, yy), QPointF(pr.right() - 1, yy))
                p.setPen(AXIS_TXT)
                p.drawText(QRectF(0, yy - 8, self.L - 6, 16), Qt.AlignRight | Qt.AlignVCenter, tick_text(t))
        if label:
            p.save()
            p.translate(11, pr.center().y())
            p.rotate(-90)
            p.setPen(AXIS_TXT)
            label = QFontMetricsF(self.font()).elidedText(label, Qt.ElideMiddle, pr.height() - 4)
            p.drawText(QRectF(-pr.height() / 2, -8, pr.height(), 16), Qt.AlignCenter, label)
            p.restore()

    def _xaxis(self, p, pr, x0, x1, X, label="", ints=False):
        ticks = nice_ticks(x0, x1, max(4, int(pr.width() / 70)))
        if ints:
            ticks = sorted({int(round(t)) for t in ticks if abs(t - round(t)) < 1e-9})
        for t in ticks:
            xx = X(t)
            if pr.left() - 1 <= xx <= pr.right() + 1:
                p.setPen(QPen(GRIDC, 1))
                p.drawLine(QPointF(xx, pr.top() + 1), QPointF(xx, pr.bottom() - 1))
                p.setPen(AXIS_TXT)
                p.drawText(QRectF(xx - 30, pr.bottom() + 2, 60, 14), Qt.AlignCenter,
                           str(t) if ints else tick_text(t))
        if label:
            p.setPen(AXIS_TXT)
            p.drawText(QRectF(pr.left(), pr.bottom() + 16, pr.width(), 16), Qt.AlignCenter, label)

    # ---- ipucu
    def hit(self, pos: QPointF, radius=7.0) -> str | None:
        best, bd = None, radius * radius
        for pt, txt in self._hits:
            d = (pt.x() - pos.x()) ** 2 + (pt.y() - pos.y()) ** 2
            if d <= bd:
                best, bd = txt, d
        return best

    def mouseMoveEvent(self, e):
        txt = self.hit(e.position())
        if txt:
            QToolTip.showText(e.globalPosition().toPoint(), txt, self)
        else:
            QToolTip.hideText()
        super().mouseMoveEvent(e)


# =========================================================================== yakınsama
class ConvergenceChart(_Chart):
    """Değerlendirme no — amaç (noktalar) ve şimdiye kadarki en iyi (basamak çizgi); en iyi yıldızla."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("convergenceChart")
        self.values: list[float | None] = []
        self.feasible: list[bool] = []
        self.tips: list[str] = []
        self.goal = "min"
        self.title = "Yakınsama"
        self.ylabel = ""
        self.max_evals = 0
        self.best_index: int | None = None

    def set_data(self, values, feasible, goal="min", title="Yakınsama", tips=None, ylabel="", max_evals=0):
        self.values = list(values)
        self.feasible = list(feasible)
        self.goal = goal
        self.title = title
        self.tips = list(tips or [])
        self.ylabel = ylabel
        self.max_evals = int(max_evals or 0)
        self.best_index = None
        best = None
        for i, v in enumerate(self.values):
            v = _finite(v)
            ok = self.feasible[i] if i < len(self.feasible) else True
            if v is not None and ok and (best is None or (v < best if goal != "max" else v > best)):
                best, self.best_index = v, i
        self.subtitle = (f"en iyi: #{self.best_index + 1} = {tick_text(best)}" if best is not None else "")
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        pr = self._frame(p)
        self._hits = []
        vals = [(i + 1, _finite(v)) for i, v in enumerate(self.values)]
        vals = [(x, y) for x, y in vals if y is not None]
        if not vals:
            self._empty(p, pr)
            return
        ys = [y for _, y in vals]
        x0, x1 = 0.5, max(2, len(self.values), self.max_evals) + 0.5
        y0, y1 = min(ys), max(ys)
        if y1 - y0 < 1e-12 * max(1.0, abs(y1)):
            y0, y1 = y0 - max(1e-9, abs(y0) * 0.1 or 1), y1 + max(1e-9, abs(y1) * 0.1 or 1)
        pad = (y1 - y0) * 0.08
        y0, y1 = y0 - pad, y1 + pad

        def X(x):
            return pr.left() + (x - x0) / (x1 - x0) * pr.width()

        def Y(y):
            return pr.bottom() - (y - y0) / (y1 - y0) * pr.height()
        self._yaxis(p, pr, y0, y1, Y, self.ylabel)
        self._xaxis(p, pr, 1, x1 - 0.5, X, "Değerlendirme", ints=True)
        # en iyi basamak çizgisi
        best = None
        path = QPainterPath()
        for x, y in vals:
            ok = self.feasible[x - 1] if x - 1 < len(self.feasible) else True
            if ok and (best is None or (y < best if self.goal != "max" else y > best)):
                best = y
            if best is None:
                continue
            if path.elementCount() == 0:
                path.moveTo(X(x), Y(best))
            else:
                path.lineTo(X(x), path.currentPosition().y())
                path.lineTo(X(x), Y(best))
        if path.elementCount():
            path.lineTo(X(vals[-1][0]) + 0.0, path.currentPosition().y())
        p.setPen(QPen(BEST, 2))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
        # ince bağlantı (sıra)
        p.setPen(QPen(QColor(47, 111, 208, 60), 1))
        for (xa, ya), (xb, yb) in zip(vals, vals[1:]):
            p.drawLine(QPointF(X(xa), Y(ya)), QPointF(X(xb), Y(yb)))
        for x, y in vals:
            ok = self.feasible[x - 1] if x - 1 < len(self.feasible) else True
            c = QPointF(X(x), Y(y))
            if self.best_index == x - 1:
                continue
            p.setPen(QPen(QColor("#0b3d91") if ok else BADC, 1))
            p.setBrush(QColor("#7fa6e6") if ok else QColor("#f4a29c"))
            p.drawEllipse(c, 3.6, 3.6)
            tip = self.tips[x - 1] if x - 1 < len(self.tips) else f"#{x}: {tick_text(y)}"
            self._hits.append((c, tip))
        if self.best_index is not None:
            x, y = self.best_index + 1, _finite(self.values[self.best_index])
            c = QPointF(X(x), Y(y))
            p.setPen(QPen(QColor("#1b6e26"), 1))
            p.setBrush(QColor("#f5c518"))
            p.drawPolygon(star(c, 8))
            tip = self.tips[x - 1] if x - 1 < len(self.tips) else f"#{x}: {tick_text(y)}"
            self._hits.append((c, "★ EN İYİ\n" + tip))
        # açıklama
        fm = QFontMetricsF(self.font())
        t1, t2 = "şimdiye kadarki en iyi", "en iyi nokta"
        lw = 20 + fm.horizontalAdvance(t1) + 16 + 14 + fm.horizontalAdvance(t2) + 8
        lx, ly = pr.right() - lw - 4, pr.top() + 12
        if lx > pr.left() + 30:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 225))
            p.drawRoundedRect(QRectF(lx - 4, ly - 9, lw, 18), 3, 3)
            p.setPen(QPen(BEST, 2))
            p.drawLine(QPointF(lx, ly), QPointF(lx + 16, ly))
            p.setPen(QColor("#333"))
            p.drawText(QPointF(lx + 20, ly + 4), t1)
            sx = lx + 20 + fm.horizontalAdvance(t1) + 16
            p.setPen(QPen(QColor("#1b6e26"), 1))
            p.setBrush(QColor("#f5c518"))
            p.drawPolygon(star(QPointF(sx, ly), 6))
            p.setPen(QColor("#333"))
            p.drawText(QPointF(sx + 10, ly + 4), t2)


# =========================================================================== tarama
class ExplorationChart(_Chart):
    """"Neleri taradı": 1 değişken → değişken–amaç saçılımı (renk = sıra), 2 değişken → değişken düzlemi (renk =
    amaç), >2 → paralel koordinatlar (çizgi rengi = amaç). En iyi nokta yıldız / kalın yeşil."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("explorationChart")
        self.rows: list[dict] = []
        self.vars: list[tuple[str, str, float | None, float | None]] = []   # (pid, etiket, alt, üst)
        self.obj: tuple[str, str] = ("", "")
        self.goal = "min"
        self.best_eval: int | None = None
        self.tipfn = None
        self.title = "Taranan noktalar"

    @property
    def mode(self) -> str:
        n = len(self.vars)
        return "none" if n == 0 else ("scatter" if n == 1 else ("plane" if n == 2 else "parallel"))

    def set_data(self, rows, variables, objective, goal="min", best_eval=None, tipfn=None):
        self.rows = list(rows)
        self.vars = list(variables)
        self.obj = tuple(objective) if objective else ("", "")
        self.goal = goal
        self.best_eval = best_eval
        self.tipfn = tipfn
        m = self.mode
        if m == "scatter":
            self.title = f"Taranan noktalar — {self.vars[0][1]} ↔ {self.obj[1] or 'amaç'}"
        elif m == "plane":
            self.title = f"Taranan noktalar — {self.vars[0][1]} × {self.vars[1][1]}"
        elif m == "parallel":
            self.title = "Taranan noktalar — paralel koordinatlar"
        else:
            self.title = "Taranan noktalar"
        self.subtitle = {"scatter": "renk: değerlendirme sırası", "plane": "renk: amaç değeri",
                         "parallel": "renk: amaç değeri"}.get(m, "")
        self.update()

    def _tip(self, r):
        if self.tipfn:
            return self.tipfn(r)
        return f"#{r.get('eval')}"

    def _ok(self, r):
        return bool(r.get("ok", True)) and bool(r.get("feasible", True))

    def _objv(self, r):
        return _finite(r.get("objective") if _finite(r.get("objective")) is not None else r.get(self.obj[0]))

    @staticmethod
    def _span(vals, lo=None, hi=None):
        vs = [v for v in vals if v is not None]
        a = _finite(lo) if lo is not None else (min(vs) if vs else 0.0)
        b = _finite(hi) if hi is not None else (max(vs) if vs else 1.0)
        if vs:
            a, b = min(a, min(vs)), max(b, max(vs))
        if b - a < 1e-12 * max(1.0, abs(b)):
            a, b = a - (abs(a) * 0.1 or 1), b + (abs(b) * 0.1 or 1)
        return a, b

    def _colorbar(self, p, pr, lo, hi, label):
        w = 10
        x = pr.right() + 6
        h = pr.height()
        for k in range(int(h)):
            p.setPen(ramp(1 - k / max(1, h - 1)))
            p.drawLine(QPointF(x, pr.top() + k), QPointF(x + w, pr.top() + k))
        p.setPen(QPen(FRAME, 1))
        p.setBrush(Qt.NoBrush)
        p.drawRect(QRectF(x, pr.top(), w, h))
        p.setPen(AXIS_TXT)
        p.drawText(QRectF(x + w + 3, pr.top() - 2, 60, 14), Qt.AlignLeft, tick_text(hi))
        p.drawText(QRectF(x + w + 3, pr.bottom() - 12, 60, 14), Qt.AlignLeft, tick_text(lo))
        if label:
            p.save()
            p.translate(x + w + 14, pr.center().y())
            p.rotate(90)
            p.drawText(QRectF(-h / 2, -8, h, 16), Qt.AlignCenter, label)
            p.restore()

    def paintEvent(self, e):
        m = self.mode
        self.R = 74 if m in ("plane", "parallel") else 14
        self.L = 30 if m == "parallel" else 60
        p = QPainter(self)
        pr = self._frame(p)
        self._hits = []
        if not self.rows or m == "none":
            self._empty(p, pr, "Henüz değerlendirme yok" if m != "none" else "Tasarım değişkeni yok")
            return
        getattr(self, "_paint_" + m)(p, pr)

    def _paint_scatter(self, p, pr):
        pid, lab, lo, hi = self.vars[0]
        pts = [(_finite(r.get(pid)), self._objv(r), r) for r in self.rows]
        pts = [t for t in pts if t[0] is not None and t[1] is not None]
        if not pts:
            self._empty(p, pr)
            return
        x0, x1 = self._span([t[0] for t in pts], lo, hi)
        y0, y1 = self._span([t[1] for t in pts])
        pad = (y1 - y0) * 0.08
        y0, y1 = y0 - pad, y1 + pad

        def X(x):
            return pr.left() + (x - x0) / (x1 - x0) * pr.width()

        def Y(y):
            return pr.bottom() - (y - y0) / (y1 - y0) * pr.height()
        self._yaxis(p, pr, y0, y1, Y, self.obj[1])
        self._xaxis(p, pr, x0, x1, X, lab)
        n = max(1, len(self.rows) - 1)
        best = None
        for i, (x, y, r) in enumerate(pts):
            c = QPointF(X(x), Y(y))
            if self.best_eval is not None and r.get("eval") == self.best_eval:
                best = (c, r)
                continue
            col = ramp(i / n)
            ok = self._ok(r)
            p.setPen(QPen(BADC if not ok else col.darker(140), 1.4 if not ok else 1))
            p.setBrush(col if ok else QColor("#fbd3cf"))
            p.drawEllipse(c, 4.5, 4.5)
            self._hits.append((c, self._tip(r)))
        if best:
            c, r = best
            p.setPen(QPen(QColor("#1b6e26"), 1))
            p.setBrush(QColor("#f5c518"))
            p.drawPolygon(star(c, 9))
            self._hits.append((c, "★ EN İYİ\n" + self._tip(r)))
        # sıra rampası açıklaması
        lx, ly = pr.right() - 128, pr.top() + 8
        if lx > pr.left() + 30:
            for k in range(80):
                p.setPen(ramp(k / 79))
                p.drawLine(QPointF(lx + k, ly), QPointF(lx + k, ly + 7))
            p.setPen(AXIS_TXT)
            p.drawText(QRectF(lx - 30, ly - 3, 28, 14), Qt.AlignRight, "ilk")
            p.drawText(QRectF(lx + 84, ly - 3, 40, 14), Qt.AlignLeft, "son")

    def _paint_plane(self, p, pr):
        (pa, la, loa, hia), (pb, lb, lob, hib) = self.vars[:2]
        pts = [(_finite(r.get(pa)), _finite(r.get(pb)), self._objv(r), r) for r in self.rows]
        pts = [t for t in pts if t[0] is not None and t[1] is not None]
        if not pts:
            self._empty(p, pr)
            return
        x0, x1 = self._span([t[0] for t in pts], loa, hia)
        y0, y1 = self._span([t[1] for t in pts], lob, hib)
        ov = [t[2] for t in pts if t[2] is not None and self._ok(t[3])]
        o0, o1 = (min(ov), max(ov)) if ov else (0.0, 1.0)

        def X(x):
            return pr.left() + (x - x0) / (x1 - x0) * pr.width()

        def Y(y):
            return pr.bottom() - (y - y0) / (y1 - y0) * pr.height()
        self._yaxis(p, pr, y0, y1, Y, lb)
        self._xaxis(p, pr, x0, x1, X, la)
        # arama yolu
        p.setPen(QPen(QColor(90, 100, 120, 70), 1, Qt.DashLine))
        for a, b in zip(pts, pts[1:]):
            p.drawLine(QPointF(X(a[0]), Y(a[1])), QPointF(X(b[0]), Y(b[1])))
        best = None
        for x, y, o, r in pts:
            c = QPointF(X(x), Y(y))
            if self.best_eval is not None and r.get("eval") == self.best_eval:
                best = (c, r)
                continue
            ok = self._ok(r) and o is not None
            t = (o - o0) / (o1 - o0) if ok and o1 > o0 else 0.5
            if self.goal == "max":
                t = 1 - t
            col = ramp(1 - t)   # iyi (küçük) = sarı
            p.setPen(QPen(BADC if not ok else col.darker(150), 1.4 if not ok else 1))
            p.setBrush(col if ok else QColor("#fbd3cf"))
            p.drawEllipse(c, 5, 5)
            self._hits.append((c, self._tip(r)))
        if best:
            c, r = best
            p.setPen(QPen(QColor("#1b6e26"), 1.2))
            p.setBrush(QColor("#f5c518"))
            p.drawPolygon(star(c, 10))
            self._hits.append((c, "★ EN İYİ\n" + self._tip(r)))
        self._colorbar(p, pr, o0, o1, self.obj[1])

    def _paint_parallel(self, p, pr):
        axes = [(pid, lab, *self._span([_finite(r.get(pid)) for r in self.rows], lo, hi))
                for pid, lab, lo, hi in self.vars]
        ov = [self._objv(r) for r in self.rows]
        ovg = [o for o, r in zip(ov, self.rows) if o is not None and self._ok(r)]
        o0, o1 = (min(ovg), max(ovg)) if ovg else (0.0, 1.0)
        if o1 - o0 < 1e-12:
            o1 = o0 + 1
        axes.append((self.obj[0], self.obj[1] or "amaç", o0 - (o1 - o0) * 0.05, o1 + (o1 - o0) * 0.05))
        n = len(axes)
        inner = pr.adjusted(18, 22, -18, -4)
        xs = [inner.left() + k * inner.width() / (n - 1) for k in range(n)]

        def Y(k, v):
            a, b = axes[k][2], axes[k][3]
            return inner.bottom() - (v - a) / (b - a) * inner.height()
        p.setPen(AXIS_TXT)
        fm = QFontMetricsF(self.font())
        for k, (pid, lab, a, b) in enumerate(axes):
            p.setPen(QPen(QColor("#9aa2ad"), 1))
            p.drawLine(QPointF(xs[k], inner.top()), QPointF(xs[k], inner.bottom()))
            p.setPen(AXIS_TXT)
            w = inner.width() / max(1, n - 1)
            p.drawText(QRectF(xs[k] - w / 2, pr.top() + 2, w, 16), Qt.AlignCenter,
                       fm.elidedText(lab, Qt.ElideRight, w - 4))
            p.drawText(QRectF(xs[k] - 40, inner.bottom() + 2, 80, 14), Qt.AlignCenter, tick_text(a))
            p.drawText(QRectF(xs[k] - 40, pr.bottom() + 16, 80, 14), Qt.AlignCenter, "")
            p.drawText(QRectF(xs[k] + 3, inner.top() - 1, 80, 14), Qt.AlignLeft, tick_text(b))
        best_line = None
        for r, o in zip(self.rows, ov):
            vals = [_finite(r.get(pid)) for pid, *_ in axes[:-1]] + [o]
            if any(v is None for v in vals[:-1]):
                continue
            ok = self._ok(r) and o is not None
            if o is None:
                vals[-1] = axes[-1][2]
            pts = [QPointF(xs[k], Y(k, v)) for k, v in enumerate(vals)]
            if self.best_eval is not None and r.get("eval") == self.best_eval:
                best_line = (pts, r)
                continue
            t = (o - o0) / (o1 - o0) if ok else 0.5
            if self.goal == "max":
                t = 1 - t
            col = ramp(1 - t) if ok else QColor(217, 48, 37, 150)
            col.setAlpha(190)
            p.setPen(QPen(col, 1.4, Qt.SolidLine if ok else Qt.DashLine))
            p.drawPolyline(QPolygonF(pts))
            for q in pts:
                self._hits.append((q, self._tip(r)))
        if best_line:
            pts, r = best_line
            p.setPen(QPen(QColor("#1b6e26"), 3.2))
            p.drawPolyline(QPolygonF(pts))
            p.setPen(QPen(QColor("#1b6e26"), 1))
            p.setBrush(QColor("#f5c518"))
            for q in pts:
                p.drawPolygon(star(q, 6))
                self._hits.append((q, "★ EN İYİ\n" + self._tip(r)))
        self._colorbar(p, pr, o0, o1, self.obj[1])


# =========================================================================== kalıntılar
class ResidualChart(_Chart):
    """Çözücü ilk kalıntıları — iterasyon (doğrusal) / kalıntı (log10), alan başına renk."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("residualChart")
        self.setMinimumHeight(150)
        self.fields: dict[str, list[tuple[int, float]]] = {}
        self.iteration = 0
        self.title = "Çözücü kalıntıları"
        self.note = "Çözüm adımı başladığında canlı kalıntılar burada çizilir"

    def set_fields(self, fields, iteration=0, note=""):
        self.fields = {k: list(v) for k, v in (fields or {}).items()}
        self.iteration = int(iteration or 0)
        if note:
            self.note = note
        self.subtitle = f"iterasyon {self.iteration}" if self.iteration else ""
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        self.R = 70
        pr = self._frame(p)
        self._hits = []
        allp = [(i, r) for v in self.fields.values() for i, r in v if r > 0]
        if not allp:
            full = QRectF(8, self.T, self.width() - 16, self.height() - self.T - 8)
            p.fillRect(full.adjusted(-1, -1, 1, 1), BG)
            p.setPen(QPen(FRAME, 1, Qt.DashLine))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(full, 4, 4)
            p.setPen(QColor("#8a9099"))
            p.drawText(full.adjusted(10, 0, -10, 0), Qt.AlignCenter | Qt.TextWordWrap, self.note)
            return
        x0, x1 = 1, max(2, max(i for i, _ in allp))
        lo = math.floor(math.log10(min(r for _, r in allp)))
        hi = math.ceil(math.log10(max(r for _, r in allp)))
        if hi <= lo:
            hi = lo + 1

        def X(x):
            return pr.left() + (x - x0) / (x1 - x0) * pr.width()

        def Y(r):
            return pr.bottom() - (math.log10(max(r, 10.0 ** lo)) - lo) / (hi - lo) * pr.height()
        for k in range(lo, hi + 1):
            yy = Y(10.0 ** k)
            p.setPen(QPen(GRIDC, 1))
            p.drawLine(QPointF(pr.left() + 1, yy), QPointF(pr.right() - 1, yy))
            p.setPen(AXIS_TXT)
            p.drawText(QRectF(0, yy - 8, self.L - 6, 16), Qt.AlignRight | Qt.AlignVCenter, f"1e{k}")
        self._xaxis(p, pr, x0, x1, X, "İterasyon", ints=True)
        p.save()
        p.setClipRect(pr)
        for n, (name, pts) in enumerate(sorted(self.fields.items())):
            col = QColor(FIELD_COLORS[n % len(FIELD_COLORS)])
            p.setPen(QPen(col, 1.5))
            poly = QPolygonF([QPointF(X(i), Y(r)) for i, r in pts if r > 0])
            p.drawPolyline(poly)
            if pts:
                i, r = pts[-1]
                self._hits.append((QPointF(X(i), Y(r)), f"{name}: {r:.3e} (iterasyon {i})"))
        p.restore()
        # açıklama (sağda)
        y = pr.top() + 4
        for n, name in enumerate(sorted(self.fields)):
            col = QColor(FIELD_COLORS[n % len(FIELD_COLORS)])
            p.setPen(QPen(col, 2.5))
            p.drawLine(QPointF(pr.right() + 6, y + 6), QPointF(pr.right() + 20, y + 6))
            p.setPen(QColor("#333"))
            p.drawText(QRectF(pr.right() + 23, y - 1, self.R - 24, 14), Qt.AlignLeft | Qt.AlignVCenter, name)
            y += 15
            if y > pr.bottom() - 10:
                break
