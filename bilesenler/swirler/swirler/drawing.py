"""
İmalat teknik resmi (3 sayfa A3): OpenCASCADE modelinden kesitler ve görünüşler, tasarım
parametrelerinden ölçüler, ISO 2768 / ISO 286 / ISO 1101 toleransları, notlar ve antet.

Görünüşler kesin B-rep'ten üretilir:
  - Kesit A–A: eksenden geçen z = 0 düzlemiyle tam kesit (z > 0 yarısı kaldırılır; gizli çizgi
    kaldırma (HLR) ile kesit düzleminin arkasındaki görünür kenarlar da çizilir).
  - Detay D: venturi (A–A'nın büyütülmüş, dairesel kırpılmış kopyası).
  - Kesit B–B / C–C: primer / sekonder kanat ortasından eksene dik kesit, aşağı akımdan bakış.
  - İzometrik görünüş (başvuru).

Çizim kağıt (mm) koordinatlarında basit ilkellerden oluşur (çizgi, dolgu, metin); aynı veri
matplotlib (ekran, PDF/SVG/PNG) ve DXF (R12) çıktısına çevrilir. Qt'ye bağlı değildir.

Birimler: mm, derece. Ondalık ayırıcı virgüldür (ISO 129-1). Yazı ISO 3098 oranlarına yakın
dar (genişlik çarpanı 0,8) DejaVu Sans ile çizilir.
"""
from __future__ import annotations

import datetime as _dt
import math
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

from .design import DEG, compute, injector, stage, stations
from .params import Params

# --------------------------------------------------------------------------------------
# Seçenekler
# --------------------------------------------------------------------------------------
MATERIALS = {
    # ad: (yoğunluk g/cm³, şartname)
    "Hastelloy X": (8.22, "UNS N06002 · AMS 5754 (çubuk) / AMS 5536 (sac)"),
    "Inconel 625": (8.44, "UNS N06625 · AMS 5666 (çubuk) / AMS 5599 (sac)"),
    "Haynes 188": (8.98, "UNS R30188 · AMS 5772 (çubuk) / AMS 5608 (sac)"),
    "AISI 316L": (7.99, "UNS S31603 · ASTM A276 (laboratuvar / soğuk akış deneyi)"),
}
METHODS = {
    "machined": "Talaşlı imalat + tel erozyon",
    "am": "Eklemeli imalat (L-PBF) + son talaşlı işlem",
}
GENERAL_CLASSES = ("f", "m")
NPAGES = 3


@dataclass
class DrawingOptions:
    title: str = "RADİAL-RADİAL SWIRLER GÖVDESİ"
    drawing_no: str = "SW-001"
    revision: str = "A"
    material: str = "Hastelloy X"
    method: str = "machined"
    general_class: str = "m"          # ISO 2768-1 sınıfı (f / m); geometrik sınıf K
    drawn_by: str = ""
    checked_by: str = ""
    approved_by: str = ""
    organisation: str = ""
    date: str = ""

    def date_text(self) -> str:
        return self.date or _dt.date.today().strftime("%d.%m.%Y")


# --------------------------------------------------------------------------------------
# Biçimlendirme ve toleranslar
# --------------------------------------------------------------------------------------
def fmt(v: float, nd: int = 2) -> str:
    """Sondaki sıfırlar atılmış, virgüllü sayı: 23 → '23', 3.500 → '3,5'."""
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return "—"
    s = f"{v:.{nd}f}".rstrip("0").rstrip(".")
    if s in ("-0", ""):
        s = "0"
    return s.replace(".", ",")


def fmt_tol(t: float) -> str:
    return fmt(t, 3)


def fmt_angle_tol(deg: float) -> str:
    """0.5 → 0°30'"""
    d = int(deg)
    mnt = int(round((deg - d) * 60))
    return f"{d}°{mnt:02d}'"


def fmt_ref(v: float) -> str:
    """Türetilmiş (bilgi) ölçü: parantez içinde, 2 ondalık."""
    return f"({fmt(v, 2)})"


# ISO 286-1 temel tolerans değerleri (µm), anma ölçüsü aralıkları (mm)
_IT_RANGES = [3, 6, 10, 18, 30, 50, 80, 120, 180, 250]
_IT = {
    6: [6, 8, 9, 11, 13, 16, 19, 22, 25, 29],
    7: [10, 12, 15, 18, 21, 25, 30, 35, 40, 46],
    8: [14, 18, 22, 27, 33, 39, 46, 54, 63, 72],
    9: [25, 30, 36, 43, 52, 62, 74, 87, 100, 115],
}


def it_value(nominal: float, grade: int) -> float:
    """ISO 286 IT değeri (mm)."""
    for i, hi in enumerate(_IT_RANGES):
        if nominal <= hi:
            return _IT[grade][i] / 1000.0
    return _IT[grade][-1] / 1000.0


def fit(nominal: float, letter: str, grade: int) -> Tuple[str, float, float]:
    """H (delik) ve h (mil) temel sapmaları: (gösterim, üst sapma, alt sapma) mm."""
    it = it_value(nominal, grade)
    if letter == "H":
        return f"H{grade}", it, 0.0
    if letter == "h":
        return f"h{grade}", 0.0, -it
    raise ValueError(letter)


def fit_text(nominal: float, letter: str, grade: int) -> str:
    code, up, lo = fit(nominal, letter, grade)

    def s(v):
        return "0" if abs(v) < 1e-9 else ("+" if v > 0 else "−") + fmt(abs(v), 3)
    return f"{code} ({s(up)}/{s(lo)})"


_GEN_LIN = {  # ISO 2768-1 doğrusal ölçüler: aralık üst sınırı → (f, m)
    3: (0.05, 0.1), 6: (0.05, 0.1), 30: (0.1, 0.2), 120: (0.15, 0.3), 400: (0.2, 0.5),
}


def general_lin(nominal: float, cls: str) -> float:
    k = 0 if cls == "f" else 1
    for hi, v in _GEN_LIN.items():
        if nominal <= hi:
            return v[k]
    return list(_GEN_LIN.values())[-1][k]


# --------------------------------------------------------------------------------------
# Yazı ölçüsü
# --------------------------------------------------------------------------------------
WIDTH_FACTOR = 0.8
_CAP = 0.729          # DejaVu Sans büyük harf yüksekliği / em


@lru_cache(maxsize=4096)
def _text_extent(s: str, bold: bool) -> Tuple[float, float, float]:
    """1 em boyutunda (x0, genişlik, y0) — matplotlib TextPath ile."""
    from matplotlib.font_manager import FontProperties
    from matplotlib.textpath import TextPath

    if not s:
        return 0.0, 0.0, 0.0
    fp = FontProperties(family="DejaVu Sans", weight="bold" if bold else "normal")
    e = TextPath((0, 0), s, size=1.0, prop=fp).get_extents()
    return float(e.x0), float(e.width), float(e.y0)


def text_width(s: str, h: float, bold: bool = False) -> float:
    return _text_extent(s, bold)[1] * h / _CAP * WIDTH_FACTOR


# --------------------------------------------------------------------------------------
# Kağıt ilkelleri
# --------------------------------------------------------------------------------------
LINE_STYLES = {
    "thick": (0.5, None),          # görünür kenar
    "thin": (0.25, None),          # ölçü, yardımcı, tarama
    "hidden": (0.25, (3.0, 1.5)),  # gizli kenar
    "center": (0.25, (12.0, 1.5, 1.0, 1.5)),  # eksen / simetri
    "cut": (0.7, None),            # kesit düzlemi uçları
    "frame": (0.7, None),          # çerçeve
}


@dataclass
class Text:
    x: float
    y: float
    s: str
    h: float = 3.0           # büyük harf yüksekliği (mm)
    rot: float = 0.0         # derece
    ha: str = "center"
    va: str = "center"       # center / bottom (taban çizgisi) / top
    box: bool = False        # beyaz zemin
    bold: bool = False


@dataclass
class Sheet:
    width: float = 420.0
    height: float = 297.0
    title: str = ""
    lines: List[Tuple[np.ndarray, str]] = field(default_factory=list)
    fills: List[np.ndarray] = field(default_factory=list)
    texts: List[Text] = field(default_factory=list)

    ARROW_L = 3.0
    ARROW_W = 1.0
    TXT = 3.0
    GAP = 1.0      # cisim ile yardımcı çizgi arası
    OVER = 2.0     # yardımcı çizginin ölçü çizgisini aşması

    # --- temel --------------------------------------------------------------------
    def line(self, pts, style: str = "thin") -> None:
        a = np.asarray(pts, dtype=float)
        if len(a) >= 2:
            self.lines.append((a, style))

    def seg(self, p, q, style: str = "thin") -> None:
        self.line([p, q], style)

    def fill(self, pts) -> None:
        self.fills.append(np.asarray(pts, dtype=float))

    def text(self, x, y, s, **kw) -> None:
        self.texts.append(Text(float(x), float(y), s, **kw))

    def rect(self, x0, y0, x1, y1, style="thin") -> None:
        self.line([(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)], style)

    def circle(self, c, r, style="thin", n=120) -> None:
        t = np.linspace(0, 2 * math.pi, n + 1)
        self.line(np.column_stack([c[0] + r * np.cos(t), c[1] + r * np.sin(t)]), style)

    def arc(self, c, r, a0, a1, style="thin", n=48) -> None:
        t = np.linspace(a0, a1, n)
        self.line(np.column_stack([c[0] + r * np.cos(t), c[1] + r * np.sin(t)]), style)

    # --- ölçü ögeleri (ISO 129-1) -------------------------------------------------
    def arrow(self, tip, direction) -> None:
        d = np.asarray(direction, float)
        d = d / (np.linalg.norm(d) + 1e-12)
        n = np.array([-d[1], d[0]])
        tip = np.asarray(tip, float)
        base = tip - self.ARROW_L * d
        self.fill([tip, base + 0.5 * self.ARROW_W * n, base - 0.5 * self.ARROW_W * n])

    @staticmethod
    def readable(ang: float) -> float:
        a = (ang + 180.0) % 360.0 - 180.0
        if a > 90.0 + 1e-9:
            a -= 180.0
        elif a <= -90.0 + 1e-9:
            a += 180.0
        return a

    def dim_line(self, p, q, label: str, text_pos: float = 0.5, side: float = 1.0,
                 out: Optional[str] = None, h: Optional[float] = None, extra: float = 0.0) -> None:
        """p → q ölçü çizgisi, iki uçta ok. Metin çizginin üstünde (side=+1) / altında.

        Metin sığmazsa (veya out = 'p'/'q') çizgi o uçtan uzatılır ve metin uzantının üstüne yazılır.
        """
        p, q = np.asarray(p, float), np.asarray(q, float)
        d = q - p
        L = float(np.linalg.norm(d))
        if L < 1e-9:
            return
        u = d / L
        nrm = np.array([-u[1], u[0]])
        hh = h or self.TXT
        tw = text_width(label, hh)
        arrows_in = L > 2.4 * self.ARROW_L
        if out is None and tw + 1.0 > L - (2 * self.ARROW_L if arrows_in else 0):
            out = "q"
        ang = math.degrees(math.atan2(u[1], u[0]))
        rot = self.readable(ang)
        flip = 1.0 if abs(((ang - rot) + 180.0) % 360.0 - 180.0) < 1.0 else -1.0
        off = (0.5 * hh + 0.9) * side * flip
        if arrows_in:
            self.arrow(p, -u)
            self.arrow(q, u)
            a, b = p, q
        else:
            self.arrow(p, u)
            self.arrow(q, -u)
            a, b = p - 2.2 * self.ARROW_L * u, q + 2.2 * self.ARROW_L * u
        if out == "q":
            b = q + (tw + 4.0 + extra + (0 if arrows_in else 2 * self.ARROW_L)) * u
            m = b - (0.5 * tw + 1.5) * u
        elif out == "p":
            a = p - (tw + 4.0 + extra + (0 if arrows_in else 2 * self.ARROW_L)) * u
            m = a + (0.5 * tw + 1.5) * u
        else:
            m = p + text_pos * d
        self.seg(a, b)
        m = m + off * nrm
        self.text(m[0], m[1], label, h=hh, rot=rot)

    def dim_h(self, p1, p2, y_line: float, label: str, out: Optional[str] = None,
              ext1: bool = True, ext2: bool = True) -> None:
        """Yatay ölçü: p1, p2 noktaları arası x farkı, ölçü çizgisi y = y_line."""
        p1, p2 = np.asarray(p1, float), np.asarray(p2, float)
        for p, e in ((p1, ext1), (p2, ext2)):
            if not e:
                continue
            s = 1.0 if y_line > p[1] else -1.0
            self.seg((p[0], p[1] + s * self.GAP), (p[0], y_line + s * self.OVER))
        a, b = sorted([p1[0], p2[0]])
        self.dim_line((a, y_line), (b, y_line), label, out=out)

    def dim_v(self, p1, p2, x_line: float, label: str, out: Optional[str] = None,
              ext1: bool = True, ext2: bool = True) -> None:
        p1, p2 = np.asarray(p1, float), np.asarray(p2, float)
        for p, e in ((p1, ext1), (p2, ext2)):
            if not e:
                continue
            s = 1.0 if x_line > p[0] else -1.0
            self.seg((p[0] + s * self.GAP, p[1]), (x_line + s * self.OVER, p[1]))
        a, b = sorted([p1[1], p2[1]])
        self.dim_line((x_line, a), (x_line, b), label, out=out)

    def dim_aligned(self, p1, p2, off: float, label: str, out: Optional[str] = None, extra: float = 0.0) -> None:
        p1, p2 = np.asarray(p1, float), np.asarray(p2, float)
        u = (p2 - p1) / (np.linalg.norm(p2 - p1) + 1e-12)
        n = np.array([-u[1], u[0]])
        if abs(off) > 1e-9:
            s = 1.0 if off >= 0 else -1.0
            for p in (p1, p2):
                self.seg(p + s * self.GAP * n, p + (off + s * self.OVER) * n)
        self.dim_line(p1 + off * n, p2 + off * n, label, side=1.0 if off >= 0 else -1.0, out=out, extra=extra)

    def dim_angle(self, c, a0: float, a1: float, r: float, label: str, text_r: Optional[float] = None,
                  horizontal: bool = False) -> None:
        """c merkezli, a0 → a1 (rad, saat yönü tersine) açı ölçüsü."""
        c = np.asarray(c, float)
        if a1 < a0:
            a0, a1 = a1, a0
        self.arc(c, r, a0, a1)
        for a, sgn in ((a0, -1), (a1, 1)):
            tip = c + r * np.array([math.cos(a), math.sin(a)])
            tang = sgn * np.array([-math.sin(a), math.cos(a)])
            self.arrow(tip, tang)
        am = 0.5 * (a0 + a1)
        if horizontal:
            tw = text_width(label, self.TXT)
            rr = text_r if text_r is not None else (
                r + 1.5 + 0.5 * (tw * abs(math.cos(am)) + self.TXT * abs(math.sin(am))))
            rot = 0.0
        else:
            rr = text_r if text_r is not None else r + 0.5 * self.TXT + 1.2
            rot = self.readable(math.degrees(am) - 90.0)
        pos = c + rr * np.array([math.cos(am), math.sin(am)])
        self.text(pos[0], pos[1], label, rot=rot)

    def leader(self, tip, knee, label: str, h: Optional[float] = None, arrow: bool = True,
               sub: str = "") -> None:
        """Kılavuz çizgi: ok ucu → dirsek → yatay çizgi üzerinde metin (sub: çizginin altında)."""
        tip, knee = np.asarray(tip, float), np.asarray(knee, float)
        hh = h or self.TXT
        w = max(text_width(label, hh), text_width(sub, 2.5) if sub else 0.0)
        sgn = 1.0 if knee[0] >= tip[0] else -1.0
        end = knee + np.array([sgn * (w + 2.0), 0.0])
        self.line([tip, knee, end])
        if arrow:
            self.arrow(tip, tip - knee)
        else:
            self.fill(_circle_poly(tip, 0.5))
        mid = 0.5 * (knee + end)
        self.text(mid[0], knee[1] + 0.5 * hh + 0.9, label, h=hh)
        if sub:
            self.text(mid[0], knee[1] - 2.2, sub, h=2.5)

    def fcf_size(self, cells: Sequence[str], h: float = 3.0) -> Tuple[float, float]:
        H = 2.0 * h
        return sum(max(H, text_width(c, h) + 2.6) for c in cells), H

    def fcf(self, x, y, cells: Sequence[str], h: float = 3.0) -> Tuple[float, float, float, float]:
        """Geometrik tolerans çerçevesi (ISO 1101); sol alt köşe (x, y). Kutuyu döndürür."""
        H = 2.0 * h
        x0 = x
        for c in cells:
            w = max(H, text_width(c, h) + 2.6)
            self.rect(x0, y, x0 + w, y + H)
            self.text(x0 + 0.5 * w, y + 0.5 * H, c, h=h)
            x0 += w
        return x, y, x0, y + H

    def datum(self, foot, direction, letter: str, length: float = 6.0) -> None:
        """Referans (datum) sembolü: dolu üçgen (taban yüzeyde) + kare içinde harf."""
        foot = np.asarray(foot, float)
        d = np.asarray(direction, float)
        d = d / np.linalg.norm(d)
        n = np.array([-d[1], d[0]])
        self.fill([foot + 1.6 * n, foot - 1.6 * n, foot + 2.6 * d])
        top = foot + length * d
        self.seg(foot + 2.6 * d, top)
        s = 6.5
        c = top + 0.5 * s * d
        self.rect(c[0] - s / 2, c[1] - s / 2, c[0] + s / 2, c[1] + s / 2)
        self.text(c[0], c[1], letter, h=3.5)

    def cut_plane(self, p, q, letter: str, view_dir, ext: float = 4.0) -> None:
        """Kesit düzlemi: ince eksen çizgisi, kalın uçlar, bakış yönünde oklar ve harfler."""
        p, q = np.asarray(p, float), np.asarray(q, float)
        u = (q - p) / np.linalg.norm(q - p)
        a, b = p - ext * u, q + ext * u
        self.seg(a, b, "center")
        self.seg(a, a + 5 * u, "cut")
        self.seg(b, b - 5 * u, "cut")
        v = np.asarray(view_dir, float)
        v = v / np.linalg.norm(v)
        for e, sgn in ((a, 1), (b, -1)):
            base = e + 1.0 * sgn * u
            self.seg(base, base + 6 * v)
            self.arrow(base + 6 * v, v)
            t = base + 3.0 * v - 4.2 * sgn * u
            self.text(t[0], t[1], letter, h=5.0, bold=True)

    def roughness(self, tip, label: str, direction=(0.0, 1.0)) -> None:
        """ISO 1302 yüzey işareti (talaşlı işlem gerekli), ucu yüzeyde, yukarı açılır."""
        tip = np.asarray(tip, float)
        h = 3.5
        sy = 1.0 if direction[1] >= 0 else -1.0       # -1: işaret yüzeyin altından
        a = tip + np.array([-0.6 * h, sy * h])
        b = tip + np.array([1.2 * h, sy * 2.1 * h])
        self.line([a, tip, b, b + np.array([text_width(label, 2.5) + 3.0, 0.0])])
        self.seg(a, a + np.array([1.2 * h, 0.0]))
        if sy > 0:
            self.text(b[0] + 1.5, b[1] + 0.8, label, h=2.5, ha="left", va="bottom")
        else:
            self.text(b[0] + 1.5, b[1] - 0.8, label, h=2.5, ha="left", va="top")


def _circle_poly(c, r, n=16):
    t = np.linspace(0, 2 * math.pi, n, endpoint=False)
    return np.column_stack([c[0] + r * np.cos(t), c[1] + r * np.sin(t)])


# --------------------------------------------------------------------------------------
# Görünüş verisi (model 2B koordinatları, mm)
# --------------------------------------------------------------------------------------
@dataclass
class ViewData:
    visible: List[np.ndarray] = field(default_factory=list)
    tris: List[np.ndarray] = field(default_factory=list)   # kesit yüzü üçgenleri (k×3×2)

    def bounds(self) -> Tuple[float, float, float, float]:
        pts = np.vstack(self.visible) if self.visible else np.zeros((1, 2))
        return float(pts[:, 0].min()), float(pts[:, 1].min()), float(pts[:, 0].max()), float(pts[:, 1].max())


@dataclass
class Placement:
    """model 2B → kağıt: P = origin + scale·(p − ref)"""
    origin: Tuple[float, float]
    scale: float
    ref: Tuple[float, float] = (0.0, 0.0)

    def __call__(self, p) -> np.ndarray:
        p = np.asarray(p, float)
        return np.asarray(self.origin) + self.scale * (p - np.asarray(self.ref))


def _hlr(shape, N, Vx, deflection: float) -> List[np.ndarray]:
    """Gizli çizgi kaldırma; görünür keskin kenarlar ve siluetler.
    2B çerçeve izleyicininkidir: u = Vx, v = N × Vx; göz +N tarafında."""
    from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt
    from OCP.HLRAlgo import HLRAlgo_Projector
    from OCP.HLRBRep import HLRBRep_Algo, HLRBRep_HLRToShape

    algo = HLRBRep_Algo()
    algo.Add(shape)
    algo.Projector(HLRAlgo_Projector(gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(*map(float, N)), gp_Dir(*map(float, Vx)))))
    algo.Update()
    algo.Hide()
    h = HLRBRep_HLRToShape(algo)
    vis = _edges2d(h.VCompound(), deflection) + _edges2d(h.OutLineVCompound(), deflection)
    return vis


def _edges2d(compound, deflection: float) -> List[np.ndarray]:
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.GCPnts import GCPnts_TangentialDeflection
    from OCP.TopAbs import TopAbs_EDGE
    from OCP.TopExp import TopExp_Explorer

    from .occ_compat import to_edge

    out: List[np.ndarray] = []
    if compound is None or compound.IsNull():
        return out
    ex = TopExp_Explorer(compound, TopAbs_EDGE)
    while ex.More():
        try:
            c = BRepAdaptor_Curve(to_edge(ex.Current()))
            d = GCPnts_TangentialDeflection(c, 0.08, deflection)
            n = d.NbPoints()
            if n >= 2:
                out.append(np.array([[d.Value(i).X(), d.Value(i).Y()] for i in range(1, n + 1)]))
        except Exception:
            pass
        ex.Next()
    return out


def _section_tris(shape, N, Vx, axis_index: int, level: float, deflection: float) -> List[np.ndarray]:
    """Şeklin verilen düzlemde (koordinat[axis_index] = level) kalan düzlemsel yüzlerinin
    üçgenleri, izleyici çerçevesinde 2B."""
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Plane

    from .geometry import face_triangles, faces, mesh_shape

    mesh_shape(shape, deflection, 8.0)
    U = np.asarray(Vx, float)
    V = np.cross(np.asarray(N, float), U)
    out = []
    for f in faces(shape):
        s = BRepAdaptor_Surface(f)
        if s.GetType() != GeomAbs_Plane:
            continue
        ax = s.Plane().Axis()
        d = ax.Direction()
        nrm = np.array([d.X(), d.Y(), d.Z()])
        if abs(abs(nrm[axis_index]) - 1.0) > 1e-6:
            continue
        loc = ax.Location()
        if abs([loc.X(), loc.Y(), loc.Z()][axis_index] - level) > 1e-4:
            continue
        pts, tris = face_triangles(f)
        if len(tris) == 0:
            continue
        p2 = np.column_stack([pts @ U, pts @ V])
        out.append(p2[tris])
    return out


def axial_section(m) -> ViewData:
    """Kesit A–A: z = 0 düzlemi, z ≤ 0 yarısı +z'den görülür. 2B: (x, y)."""
    from .geometry import half_section

    half = half_section(m.hardware)          # z > 0 yarısı kaldırıldı
    N, Vx = (0.0, 0.0, 1.0), (1.0, 0.0, 0.0)
    return ViewData(_hlr(half, N, Vx, 0.004), _section_tris(half, N, Vx, 2, 0.0, 0.01))


def radial_section(m, xc: float) -> ViewData:
    """x = xc düzleminde kesit; memba (x ≤ xc) parçası aşağı akımdan (+x) görülür. 2B: (y, z)."""
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.gp import gp_Pnt

    from .geometry import bbox, cut

    x0, y0, z0, x1, y1, z1 = bbox(m.hardware)
    B = 2 * max(abs(y0), abs(y1), abs(z0), abs(z1)) + 10
    part = cut(m.hardware, [BRepPrimAPI_MakeBox(gp_Pnt(xc, -B, -B), gp_Pnt(x1 + 5, B, B)).Shape()])
    N, Vx = (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)
    return ViewData(_hlr(part, N, Vx, 0.004), _section_tris(part, N, Vx, 0, xc, 0.01))


def iso_view(m) -> ViewData:
    """Memba–üst taraftan izometrik görünüş (yarım kesit: iç akış yüzeyleri de görünür)."""
    from .geometry import half_section

    N = np.array([-0.6, 0.55, 1.0])
    N /= np.linalg.norm(N)
    ax = np.array([1.0, 0.0, 0.0])
    Vx = ax - np.dot(ax, N) * N           # eksen yatay görünür
    Vx /= np.linalg.norm(Vx)
    half = half_section(m.hardware)          # z > 0 kaldırıldı; göz +z tarafında
    return ViewData(_hlr(half, N, Vx, 0.006), _section_tris(half, N, Vx, 2, 0.0, 0.01))


# --------------------------------------------------------------------------------------
# Tarama (ISO 128-50): 45° ince çizgiler, üçgenlerden aralık birleştirme
# --------------------------------------------------------------------------------------
def hatch_segments(tri_sets: List[np.ndarray], xf: Placement, spacing: float = 2.0,
                   angle_deg: float = 45.0) -> List[np.ndarray]:
    a = math.radians(angle_deg)
    d = np.array([math.cos(a), math.sin(a)])       # çizgi yönü
    n = np.array([-d[1], d[0]])                    # çizgi normali
    spans: Dict[int, List[Tuple[float, float]]] = {}
    for T in tri_sets:
        if len(T) == 0:
            continue
        P = np.asarray(xf.origin) + xf.scale * (T - np.asarray(xf.ref))    # k×3×2
        s = P @ n
        t = P @ d
        smin, smax = s.min(axis=1), s.max(axis=1)
        for k in range(len(P)):
            i0 = math.ceil(smin[k] / spacing)
            i1 = math.floor(smax[k] / spacing)
            for i in range(i0, i1 + 1):
                c = i * spacing
                ts = []
                for e0, e1 in ((0, 1), (1, 2), (2, 0)):
                    sa, sb = s[k, e0], s[k, e1]
                    if (sa - c) * (sb - c) <= 0 and abs(sb - sa) > 1e-12:
                        w = (c - sa) / (sb - sa)
                        ts.append(t[k, e0] + w * (t[k, e1] - t[k, e0]))
                if len(ts) >= 2:
                    spans.setdefault(i, []).append((min(ts), max(ts)))
    out = []
    for i, lst in spans.items():
        lst.sort()
        cur = list(lst[0])
        merged = []
        for a0, a1 in lst[1:]:
            if a0 <= cur[1] + 1e-3:
                cur[1] = max(cur[1], a1)
            else:
                merged.append(cur)
                cur = [a0, a1]
        merged.append(cur)
        c = i * spacing
        for a0, a1 in merged:
            if a1 - a0 > 0.05:
                out.append(np.array([c * n + a0 * d, c * n + a1 * d]))
    return out


def _clip_polyline_circle(pts: np.ndarray, c, r) -> List[np.ndarray]:
    """Çoklu çizginin daire içinde kalan parçaları."""
    c = np.asarray(c, float)
    out, cur = [], []

    def inside(p):
        return float(np.dot(p - c, p - c)) <= r * r
    for i in range(len(pts) - 1):
        p, q = pts[i], pts[i + 1]
        ip, iq = inside(p), inside(q)
        dvec = q - p
        A = float(dvec @ dvec)
        B = 2 * float(dvec @ (p - c))
        C = float((p - c) @ (p - c)) - r * r
        roots = []
        if A > 1e-18:
            disc = B * B - 4 * A * C
            if disc > 0:
                sq = math.sqrt(disc)
                roots = sorted(t for t in ((-B - sq) / (2 * A), (-B + sq) / (2 * A)) if 0 < t < 1)
        if ip and not cur:
            cur = [p]
        for t in roots:
            x = p + t * dvec
            if cur:
                cur.append(x)
                out.append(np.array(cur))
                cur = []
            else:
                cur = [x]
        if iq and cur:
            cur.append(q)
    if len(cur) >= 2:
        out.append(np.array(cur))
    return out


# --------------------------------------------------------------------------------------
# Ölçek, çerçeve, antet
# --------------------------------------------------------------------------------------
_SCALES = [(20, 1), (10, 1), (5, 1), (4, 1), (3, 1), (2, 1), (1, 1), (1, 2), (1, 5), (1, 10)]


def pick_scale(w_model: float, h_model: float, w_box: float, h_box: float) -> Tuple[float, str]:
    for a, b in _SCALES:
        s = a / b
        if w_model * s <= w_box and h_model * s <= h_box:
            return s, f"{a}:{b}"
    return 0.1, "1:10"


def _draw_view(sh: Sheet, v: ViewData, xf: Placement, hatch: bool = True,
               clip: Optional[Tuple[Tuple[float, float], float]] = None) -> None:
    for pl in v.visible:
        P = xf(pl)
        if clip is None:
            sh.line(P, "thick")
        else:
            for part in _clip_polyline_circle(P, clip[0], clip[1]):
                sh.line(part, "thick")
    if hatch and v.tris:
        sp = 2.0 if clip is None else 3.0
        for sgm in hatch_segments(v.tris, xf, spacing=sp):
            if clip is None:
                sh.line(sgm, "thin")
            else:
                for part in _clip_polyline_circle(sgm, clip[0], clip[1]):
                    sh.line(part, "thin")


def _border(sh: Sheet) -> None:
    W, H = sh.width, sh.height
    sh.rect(20, 10, W - 10, H - 10, "frame")      # ISO 5457: sol cilt payı 20 mm
    sh.rect(5, 5, W - 5, H - 5, "thin")
    sh.seg((W / 2, 5), (W / 2, 10), "frame")
    sh.seg((W / 2, H - 10), (W / 2, H - 5), "frame")
    sh.seg((5, H / 2), (20, H / 2), "frame")
    sh.seg((W - 10, H / 2), (W - 5, H / 2), "frame")
    ncol, nrow = 8, 4
    for i in range(ncol):
        x = 20 + (W - 30) * (i + 0.5) / ncol
        sh.text(x, H - 7.5, str(i + 1), h=2.5)
        sh.text(x, 7.5, str(i + 1), h=2.5)
        if i:
            xx = 20 + (W - 30) * i / ncol
            sh.seg((xx, H - 10), (xx, H - 5))
            sh.seg((xx, 5), (xx, 10))
    for j in range(nrow):
        y = 10 + (H - 20) * (j + 0.5) / nrow
        lab = "ABCD"[nrow - 1 - j]
        sh.text(12.5, y, lab, h=2.5)
        sh.text(W - 7.5, y, lab, h=2.5)
        if j:
            yy = 10 + (H - 20) * j / nrow
            sh.seg((5, yy), (20, yy))
            sh.seg((W - 10, yy), (W - 5, yy))


def _projection_symbol(sh: Sheet, x: float, y: float) -> None:
    """ISO 5456-2 birinci açı (E) projeksiyon sembolü; sol alt köşe (x, y), ~ 21×7 mm."""
    h = 7.0
    sh.line([(x + 11, y + 1.4), (x + 20, y), (x + 20, y + h), (x + 11, y + h - 1.4), (x + 11, y + 1.4)])
    sh.seg((x - 0.5, y + h / 2), (x + 21.5, y + h / 2), "center")
    sh.circle((x + 4, y + h / 2), 3.5)
    sh.circle((x + 4, y + h / 2), 2.3)


TB_TOP = 56.0      # antet üst kenarı (kağıt y)
TB_X0 = 230.0


def _title_block(sh: Sheet, o: DrawingOptions, scale_txt: str, mass_g: float, page: int,
                 sheet_title: str) -> None:
    x1, y0 = sh.width - 10, 10.0
    x0 = TB_X0
    rows = [9, 10, 9, 9, 9]
    ys = [y0]
    for r in rows:
        ys.append(ys[-1] + r)
    sh.rect(x0, y0, x1, ys[-1], "frame")
    for y in ys[1:-1]:
        sh.seg((x0, y), (x1, y))
    mat, spec = o.material, MATERIALS.get(o.material, (0, ""))[1]
    gen = f"ISO 2768-{o.general_class}K"
    # satır 0 (alt): resim no | rev | sayfa
    c = [x0, x0 + 110, x0 + 135, x1]
    for x in c[1:-1]:
        sh.seg((x, ys[0]), (x, ys[1]))
    _cell(sh, c[0], ys[0], c[1], ys[1], "Resim no", o.drawing_no, h=3.5, bold=True)
    _cell(sh, c[1], ys[0], c[2], ys[1], "Rev.", o.revision, h=3.5)
    _cell(sh, c[2], ys[0], c[3], ys[1], "Sayfa", f"{page} / {NPAGES}", h=3.5)
    # satır 1: parça adı | sayfa başlığı
    c = [x0, x0 + 110, x1]
    sh.seg((c[1], ys[1]), (c[1], ys[2]))
    _cell(sh, c[0], ys[1], c[1], ys[2], "Parça adı", o.title, h=3.5, bold=True)
    _cell(sh, c[1], ys[1], c[2], ys[2], "Sayfa içeriği", sheet_title, h=2.5)
    # satır 2: malzeme | kütle
    c = [x0, x0 + 140, x1]
    sh.seg((c[1], ys[2]), (c[1], ys[3]))
    _cell(sh, c[0], ys[2], c[1], ys[3], "Malzeme", f"{mat} — {spec}", h=2.5)
    _cell(sh, c[1], ys[2], c[2], ys[3], "Kütle", f"{fmt(mass_g, 1)} g")
    # satır 3: ölçek | genel tolerans | yüzey | projeksiyon | format
    c = [x0, x0 + 25, x0 + 70, x0 + 112, x0 + 145, x1]
    for x in c[1:-1]:
        sh.seg((x, ys[3]), (x, ys[4]))
    _cell(sh, c[0], ys[3], c[1], ys[4], "Ölçek", scale_txt)
    _cell(sh, c[1], ys[3], c[2], ys[4], "Genel toleranslar", gen)
    _cell(sh, c[2], ys[3], c[3], ys[4], "Yüzey (ISO 1302)", "Ra 3,2 genel")
    _projection_symbol(sh, c[3] + 6, ys[3] + 0.8)
    _cell(sh, c[4], ys[3], c[5], ys[4], "Format / birim", "A3 · mm")
    # satır 4: çizen | kontrol | onay | tarih | kurum
    c = [x0, x0 + 34, x0 + 68, x0 + 102, x0 + 128, x1]
    for x in c[1:-1]:
        sh.seg((x, ys[4]), (x, ys[5]))
    _cell(sh, c[0], ys[4], c[1], ys[5], "Çizen", o.drawn_by)
    _cell(sh, c[1], ys[4], c[2], ys[5], "Kontrol", o.checked_by)
    _cell(sh, c[2], ys[4], c[3], ys[5], "Onay", o.approved_by)
    _cell(sh, c[3], ys[4], c[4], ys[5], "Tarih", o.date_text())
    _cell(sh, c[4], ys[4], c[5], ys[5], "Kurum", o.organisation)


def _cell(sh, x0, y0, x1, y1, label, value, bold=False, h=3.0):
    sh.text(x0 + 1.0, y1 - 1.0, label, h=1.6, ha="left", va="top")
    if value:
        hh = h
        while hh > 1.8 and text_width(value, hh, bold) > (x1 - x0) - 3.0:
            hh -= 0.25
        sh.text(x0 + 1.8, y0 + 1.6, value, h=hh, ha="left", va="bottom", bold=bold)


def _view_title(sh: Sheet, x, y, title: str, scale_txt: str) -> None:
    sh.text(x, y, title, h=5.0, bold=True)
    sh.text(x, y - 6.0, f"ÖLÇEK {scale_txt}", h=3.0)


# --------------------------------------------------------------------------------------
# Tolerans planı
# --------------------------------------------------------------------------------------
def features(p) -> Dict[str, bool]:
    conv = p.ven_l_conv > 1e-6 and p.ven_r_in - p.ven_r_throat > 1e-6
    div = p.ven_l_div > 1e-6 and p.ven_div_angle > 1e-6
    return {"conv": conv, "div": div, "venturi": conv or div, "flare": p.flare_l > 1e-6}


@dataclass
class TolItem:
    feature: str
    nominal: str
    tol: str
    why: str
    check: str


def tolerance_plan(p: Params, rep, opt: DrawingOptions) -> Dict[str, object]:
    """Kritik özellikler: nominal, tolerans ve gerekçe. Çizim ve tablo aynı değerleri kullanır."""
    st = stations(p)
    rf, _ = injector(p)
    sp, ss = stage(p, "primary", st), stage(p, "secondary", st)
    T: Dict[str, object] = {
        "b": 0.03,        # kanat kanal yüksekliği (eksenel)
        "w": 0.03,        # kanal boğaz genişliği / delik çapı
        "t": 0.03,        # kanat kalınlığı
        "alpha": 0.5,     # kanat açısı (°)
        "Ri": 0.05,       # kanat iç ucu çapı
        "Dt": 0.02,       # venturi boğaz çapı
        "Dve": 0.05,      # venturi çıkış çapı
        "lip_x": 0.05,    # venturi dudak konumu
        "thd": 0.5,       # venturi diverjan yarım açısı (°)
        "thf": 0.5,       # flare yarım açısı (°)
        "Dfe": 0.1,       # flare çıkış çapı
        "pos": 0.25,      # kanatların açısal bölümü (°)
        "coax_t": 0.03,   # boğaz eş eksenlilik Ø
        "coax_f": 0.05,   # ferrule eş eksenlilik Ø
        "flat_A": 0.02,   # A yüzeyi düzlemsellik
        "perp_A": 0.03,   # A'nın B'ye dikliği
        "par": 0.02,      # plaka yüzlerinin A'ya paralelliği
        "runout_f": 0.1,  # flare dudağı salgı
    }
    items: List[TolItem] = []

    def add(*a):
        items.append(TolItem(*a))

    def stage_rows(sg, tag, b_label):
        add(f"{tag} kanal yüksekliği {b_label}", fmt(sg.b), f"±{fmt_tol(T['b'])}",
            "kademe akış alanı, debi payı", "blok mastar")
        if sg.vtype in ("flat", "curved"):
            add(f"{tag} kanal boğazı w ({sg.n}×)", fmt(sg.throat_width(), 2), f"±{fmt_tol(T['w'])}",
                "etkin alan A·C_d (en duyarlı)", "pim mastar %100")
            add(f"{tag} kanat kalınlığı t", fmt(sg.t), f"±{fmt_tol(T['t'])}", "boğaz, blokaj",
                "mikrometre")
        elif sg.vtype == "slot":
            add(f"{tag} kanal genişliği w ({sg.n}×)", fmt(sg.w), f"±{fmt_tol(T['w'])}",
                "etkin alan A·C_d", "pim mastar %100")
        else:
            add(f"{tag} delik çapı d ({sg.n}×)", fmt(sg.d), f"±{fmt_tol(T['w'])}",
                "etkin alan A·C_d", "pim mastar %100")
        add(f"{tag} kanat açısı α", fmt(math.degrees(sg.alpha), 2) + "°", f"±{fmt_angle_tol(T['alpha'])}",
            "swirl sayısı S", "optik / CMM")
        add(f"{tag} kanat iç ucu Ø2R_i", fmt(2 * sg.r_in), f"±{fmt_tol(T['Ri'])}",
            "moment kolu e = R_i sin α", "CMM")
        add(f"{tag} kanat bölümü ({sg.n}× {fmt(360 / sg.n, 2)}°)", "—", f"±{fmt_angle_tol(T['pos'])}",
            "çevresel debi düzgünlüğü", "CMM")

    stage_rows(sp, "Primer", "b_p")
    stage_rows(ss, "Sekonder", "b_s")
    F = features(p)
    vn = "Venturi" if F["venturi"] else "Ayırıcı borusu"
    add(f"{vn} {'boğaz' if F['venturi'] else 'iç'} çapı ØD_t", fmt(2 * p.ven_r_throat), f"±{fmt_tol(T['Dt'])}",
        "boğaz hızı, yakıt filmi", "pim / hava mastarı")
    add(f"{vn} {'boğazı' if F['venturi'] else 'iç çapı'} eş eksenlilik", "—", f"◎ Ø{fmt(T['coax_t'])} B",
        "film simetrisi", "CMM")
    if F["div"]:
        add("Venturi çıkış çapı ØD_ve", fmt(2 * st.r_ve), f"±{fmt_tol(T['Dve'])}", "kopma dudağı", "optik")
        add("Venturi diverjan yarım açısı θ_d", fmt(p.ven_div_angle) + "°", f"±{fmt_angle_tol(T['thd'])}",
            "ayrılma, film kalınlığı", "optik / CMM")
    add(f"{vn} dudak konumu (A'dan)", fmt(st.x_ve - st.x_front), f"±{fmt_tol(T['lip_x'])}",
        "dudak–çıkış mesafesi", "ölçü saati")
    if F["flare"]:
        add("Flare yarım açısı θ_f", fmt(p.flare_angle) + "°", f"±{fmt_angle_tol(T['thf'])}",
            "çıkış konisi, CRZ", "optik / CMM")
        add("Flare çıkış çapı ØD_fe", fmt(2 * st.r_fe), f"±{fmt_tol(T['Dfe'])}", "çıkış alanı", "kumpas")
        add("Flare dudağı dairesel salgı", "—", f"↗ {fmt(T['runout_f'])} B", "çıkış simetrisi", "ölçü saati")
    if rf > 0:
        add("Ferrule (nozul yuvası) Ø", fmt(2 * rf), fit_text(2 * rf, "H", 8),
            "nozul ucunun kayar geçmesi", "tampon mastar")
        add("Ferrule eş eksenlilik", "—", f"◎ Ø{fmt(T['coax_f'])} B", "nozul–venturi hizası", "CMM")
    add("Kap dış çapı ØD_co (referans B)", fmt(2 * st.r_co), fit_text(2 * st.r_co, "h", 7),
        "kubbe yuvası, montaj ekseni", "mikrometre")
    add("Ön yüz A düzlemsellik", "—", f"▱ {fmt(T['flat_A'])}", "sızdırmazlık", "düz plaka")
    add("Ön yüz A diklik", "—", f"⊥ {fmt(T['perp_A'])} B", "eksenel hizalama", "CMM")
    add("Plaka yüzleri paralellik", "—", f"∥ {fmt(T['par'])} A", "kanal yüksekliği düzgünlüğü", "CMM")
    T["items"] = items
    T["ACd"] = rep.values.get("ACd", float("nan"))
    T["split_p"] = rep.values.get("split_p", float("nan"))
    return T


def notes_text(p: Params, rep, opt: DrawingOptions, T: Dict[str, object]) -> List[str]:
    gen = f"ISO 2768-{opt.general_class}K"
    mat, spec = opt.material, MATERIALS.get(opt.material, (0, ""))[1]
    rA, rB, rC, rD = (float(p.get(k, 0.0)) for k in ("fil_A", "fil_B", "fil_C", "fil_D"))
    st = stations(p)
    F = features(p)
    rf, _ = injector(p)
    ven = "venturi" if F["venturi"] else "ayırıcı borusu"
    fl = "flare" if F["flare"] else "kap"
    n = []
    n.append(f"Ölçüler mm. Toleransı yazılmayan ölçüler {gen} (ISO 2768-1/-2, tablo). Geometrik "
             "toleranslar ISO 1101, referanslar ISO 5459, geçmeler ISO 286. Parantez içindeki ölçüler bilgi "
             "amaçlıdır.")
    n.append(f"Malzeme: {mat}; {spec}. Malzeme sertifikası EN 10204 3.1.")
    if opt.method == "am":
        n.append("İmalat: eklemeli imalat (L-PBF), yapım yönü +x (ön yüz tablada). Akış kanallarında destek "
                 "yapısı kullanılmayacak. Gerilme giderme + HIP + çözeltiye alma (malzeme şartnamesine göre).")
        fin = ["A yüzeyi", "B çapı"] + (["ferrule yuvası"] if rf > 0 else []) + \
            (["venturi boğazı, diverjanı ve dudağı"] if F["venturi"] else ["ayırıcı borusu iç çapı ve dudağı"]) + \
            [f"{fl} iç yüzeyi"]
        n.append("Son talaşlı işlem (işleme payı 0,3 mm): " + ", ".join(fin) + ".")
    else:
        n.append("İmalat: çubuktan talaşlı imalat (tornalama + 5 eksen frezeleme). Kanat kanalları tel erozyon "
                 "(EDM) veya frezeleme ile; EDM yeniden katılaşma tabakası ≤ 0,02 mm.")
        n.append("Kanat kanalları tek bağlamada işlenecek; kanat bölümü A ve B'ye göre ölçülecek.")
    fine = ("venturi konverjanı, boğazı, diverjanı" if F["venturi"] else "ayırıcı borusu iç yüzeyi") + \
        (" ve ferrule yuvası" if rf > 0 else "")
    n.append(f"Yüzey pürüzlülüğü (ISO 1302): genel Ra 3,2; kanat kanalları, {'kap ve flare' if F['flare'] else 'kap'} "
             f"iç yüzeyi Ra 1,6; {fine} Ra 0,8.")
    sharp = ["kanat iç uçları (R_i)", f"{ven} dudağı"]
    if rA <= 1e-6:
        sharp.append("hava girişi kenarları")
    n.append("KESKİN KENARLAR: " + ", ".join(sharp) + " keskin bırakılacak; yalnız çapak alınacak, kenar "
             "kırılmayacak (ISO 13715: ±0,02). Bu kenarlar akış kopma çizgileridir.")
    edges = []
    if rB > 1e-6:
        edges.append(f"iç akış köşeleri R{fmt(rB)} (B)")
    if rC > 1e-6:
        edges.append(f"kap/flare dış kenarları R{fmt(rC)} (C)")
    if rA > 1e-6:
        edges.append(f"hava girişi kenarları R{fmt(rA)} (A)")
    if rD > 1e-6:
        edges.append(f"venturi dudağı R{fmt(rD)} (D)")
    if p.flare_fillet_r > 0:
        edges.append(f"kap–flare geçişi R{fmt(p.flare_fillet_r)}")
    tail = "Diğer dış kenarlar 0,1–0,2 × 45° kırılacak; belirtilmeyen iç köşeler R ≤ 0,2."
    n.append(("Köşe yuvarlatmaları: " + "; ".join(edges) + " (±%20). " + tail) if edges else tail)
    eq = lambda a, b: abs(a - b) < 1e-6      # noqa: E731
    has_aft = p.aft_t > 0
    if eq(st.r_sp, st.r_fp) and (not has_aft or eq(st.r_ap, st.r_fp)):
        n.append(("Ön, ayırıcı ve arka" if has_aft else "Ön ve ayırıcı") +
                 f" plaka dış çapları eşittir: Ø{fmt(2 * st.r_fp)}.")
    elif has_aft and eq(st.r_ap, st.r_sp):
        n.append(f"Ayırıcı ve arka plaka dış çapları eşittir: Ø{fmt(2 * st.r_sp)}.")
    elif has_aft and eq(st.r_ap, st.r_fp):
        n.append(f"Ön ve arka plaka dış çapları eşittir: Ø{fmt(2 * st.r_fp)}.")
    acd = T.get("ACd", float("nan"))
    n.append(f"Akış kontrolü: ΔP/P3 = %{fmt(p.op_dp, 1)} hava ile etkin alan ΣC_d·A = {fmt(acd, 1)} mm² ±%3; "
             f"primer debi payı %{fmt(T.get('split_p', float('nan')), 1)} ±1,5 puan (kademeler ayrı ölçülür).")
    n.append("Tahribatsız muayene: %100 floresan sıvı penetrant (ASTM E1417, Seviye 3). Kanallarda talaş ve "
             "yabancı madde kalmayacak (endoskop).")
    n.append("Kanal boğazları (w) %100 pim mastarla; diğer kritik ölçüler (tablo) ilk parçada CMM ile, seri "
             "imalatta örneklemeyle kontrol edilecek.")
    n.append("İşaretleme: resim no, rev. ve seri no; titreşimli kalem veya lazer ile, akış yüzeyi olmayan dış "
             f"bölgeye. Kanal, {ven} ve {fl} iç yüzeyine işaretleme yapılmaz.")
    return n


# --------------------------------------------------------------------------------------
# Sayfalar
# --------------------------------------------------------------------------------------
def make_drawing(m, opt: Optional[DrawingOptions] = None, rep=None, progress=None) -> List[Sheet]:
    """Modelden üç sayfalık imalat resmi."""
    opt = opt or DrawingOptions()
    p = m.params
    rep = rep or compute(p)
    st = m.st
    T = tolerance_plan(p, rep, opt)
    dens = MATERIALS.get(opt.material, (8.0, ""))[0]
    mass = m.info.get("V_hardware", 0.0) * dens / 1000.0

    def prog(msg, f):
        if progress:
            progress(msg, f)

    prog("Kesit A–A", 0.1)
    vA = axial_section(m)
    sp, ss = stage(p, "primary", st), stage(p, "secondary", st)
    xB, xC = 0.5 * (st.x_p0 + st.x_p1), 0.5 * (st.x_s0 + st.x_s1)
    prog("Kesit B–B", 0.35)
    vB = radial_section(m, xB)
    prog("Kesit C–C", 0.55)
    vC = radial_section(m, xC)
    prog("İzometrik görünüş", 0.75)
    vI = iso_view(m)
    prog("Ölçüler", 0.9)
    s1 = _sheet1(p, st, opt, T, mass, vA, xB, xC)
    s2 = _sheet2(p, opt, T, mass, vB, vC, sp, ss)
    s3 = _sheet3(p, st, rep, opt, T, mass, vI)
    prog("Teknik resim hazır", 1.0)
    return [s1, s2, s3]


# ---- Sayfa 1: Kesit A–A ve Detay D ------------------------------------------------------
def _sheet1(p, st, opt, T, mass, vA, xB, xC) -> Sheet:
    sh = Sheet(title="Kesit A–A, Detay D")
    _border(sh)
    x0m, y0m, x1m, y1m = vA.bounds()
    # yer: sol 25…268, alt 18…286; ölçüler için kenar payları (kağıt mm)
    mL, mR, mT, mB = 40.0, 52.0, 48.0, 66.0
    area = (25.0, 18.0, 268.0, 286.0)
    R = st.r_env_max
    dc, dr = _detail_circle(p, st)
    s0, _ = pick_scale(x1m - x0m, y1m - y0m, area[2] - area[0] - mL - mR, area[3] - area[1] - mT - mB)
    cands = [a / b for a, b in _SCALES if a / b <= s0 + 1e-9] or [s0]
    for sA in cands:
        sA_txt = next(f"{a}:{b}" for a, b in _SCALES if abs(a / b - sA) < 1e-9)
        tmp = Sheet()
        cx = area[0] + mL + 0.5 * (area[2] - area[0] - mL - mR)
        cy = area[1] + mB + R * sA                      # alt ölçü yığını sabit, üst serbest
        xf = Placement((cx, cy), sA, (0.5 * (x0m + x1m), 0.0))
        _draw_view(tmp, vA, xf)
        tmp.seg(xf((x0m - 3, 0)), xf((x1m + 3, 0)), "center")
        for xc, L in ((xB, "B"), (xC, "C")):
            tmp.cut_plane(xf((xc, -R - 0.6)), xf((xc, R + 0.6)), L, view_dir=(-1.0, 0.0))
        top = _dims_axial(tmp, p, st, T, xf, sA)
        if top <= area[3] - 1.0 or sA == cands[-1]:
            break
    sh.lines += tmp.lines
    sh.fills += tmp.fills
    sh.texts += tmp.texts
    # detay D işareti
    Dc = xf(dc)
    sh.circle(Dc, dr * sA, "thin")
    t = Dc + dr * sA * np.array([math.cos(math.radians(150)), math.sin(math.radians(150))])
    sh.text(t[0] - 3.0, t[1] + 3.0, "D", h=5.0, bold=True)
    yb = xf((0, -R))[1]
    _view_title(sh, cx, max(area[1] + 8, yb - 59.0), "KESİT A–A", sA_txt)
    # Detay D (sağ sütun)
    boxD = (276.0, TB_TOP + 26.0, 410.0, 286.0)
    sD, sD_txt = pick_scale(2 * dr, 2 * dr, boxD[2] - boxD[0] - 34, boxD[3] - boxD[1] - 50)
    cD = (0.5 * (boxD[0] + boxD[2]) - 12, 0.5 * (boxD[1] + boxD[3]) + 12)
    xfD = Placement(cD, sD, dc)
    _draw_view(sh, vA, xfD, clip=(cD, dr * sD))
    sh.circle(cD, dr * sD, "thin")
    _dims_venturi(sh, p, st, T, xfD, sD, cD, dr * sD)
    _view_title(sh, cD[0], cD[1] - dr * sD - 14,
                "DETAY D (venturi)" if features(p)["venturi"] else "DETAY D (ayırıcı dudağı)", sD_txt)
    _title_block(sh, opt, sA_txt, mass, 1, "Kesit A–A, Detay D")
    return sh


def _detail_circle(p, st) -> Tuple[Tuple[float, float], float]:
    """Boğazın başından dudağın ötesine: boğaz, diverjan, dudak ve pah."""
    if features(p)["div"]:
        x0 = st.x_t0 - min(1.2, 0.5 * p.ven_l_conv)
    else:
        x0 = st.x_ve - 2.5                    # venturisiz: yalnız dudak
    x1 = st.x_ve + 0.8
    r0, r1 = p.ven_r_throat, st.r_vo
    c = (0.5 * (x0 + x1), 0.5 * (r0 + r1))
    r = max(0.5 * (x1 - x0), 0.5 * (r1 - r0) + 1.0) + 0.3
    return c, r


def _conv_r(p, st, x: float) -> float:
    """Konverjan profilinin x'teki yarıçapı."""
    L, Rin, Rt = p.ven_l_conv, p.ven_r_in, p.ven_r_throat
    if L <= 1e-9:
        return Rt
    f = min(max((st.x_t0 - x) / L, 0.0), 1.0)
    if p.ven_inlet_shape == "ellipse":
        return Rin - (Rin - Rt) * math.sqrt(max(0.0, 1.0 - f * f))
    return Rt + (Rin - Rt) * f


def _envelope_upstream(st, x) -> float:
    """x'ten memba tarafındaki en büyük dış yarıçap (plakalar)."""
    r = 0.0
    if x > st.x_front + 1e-9:
        r = max(r, st.r_fp)
    if x > st.x_p1 + 1e-9:
        r = max(r, st.r_sp)
    if x > st.x_s1 + 1e-9:
        r = max(r, st.r_ap)
    return r


def _dims_axial(sh: Sheet, p, st, T, xf: Placement, s: float) -> float:
    """A–A ölçüleri; kullanılan en üst kağıt y değerini döndürür."""
    rf, _ = injector(p)
    R = st.r_env_max
    P = lambda x, y: xf((x, y))     # noqa: E731
    yb = P(0, -R)[1]                 # parçanın alt sınırı (kağıt)
    ytop = P(0, R)[1]
    # --- eksenel ölçüler (alt) -----------------------------------------------------
    rows = [yb - 19.0, yb - 27.0, yb - 35.0, yb - 43.0, yb - 51.0]
    tb = f" ±{fmt_tol(T['b'])}"
    sh.dim_h(P(st.x_front, -st.r_fp), P(st.x_p0, -st.r_fp), rows[0], fmt(p.front_t), out="p")
    # (kanal yükseklikleri b_p, b_s: tablo ve sayfa 2)
    sh.dim_h(P(st.x_p1, -st.r_sp), P(st.x_s0, -st.r_sp), rows[0], fmt(p.sep_t))
    if p.aft_t > 0:
        sh.dim_h(P(st.x_s1, -st.r_ap), P(st.x_aft, -st.r_ap), rows[0], fmt(p.aft_t), out="q")
    sh.dim_h(P(st.x_p0, -st.r_inlet_p), P(st.x_p1, -st.r_inlet_p), rows[1], fmt(p.prim_b) + tb, out="p")
    sh.dim_h(P(st.x_s0, -st.r_inlet_s), P(st.x_s1, -st.r_inlet_s), rows[1], fmt(p.sec_b) + tb)
    sh.dim_h(P(st.x_front, -st.r_fp), P(st.x_ve, -st.r_vo), rows[2],
             fmt(st.x_ve - st.x_front) + f" ±{fmt_tol(T['lip_x'])}", ext1=False)
    F = features(p)
    if F["flare"]:
        sh.dim_h(P(st.x_front, -st.r_fp), P(st.x_f0, -p.cup_r), rows[3], fmt(st.x_f0 - st.x_front), ext1=False)
    sh.dim_h(P(st.x_front, -st.r_fp), P(st.x_fe, -st.r_fe_out), rows[4], fmt(st.x_fe - st.x_front), ext1=False)
    # ön yüzün yardımcı çizgisini en alt satıra uzat, A referansı
    a = P(st.x_front, -st.r_fp)
    sh.seg((a[0], a[1] - sh.GAP), (a[0], rows[4] - sh.OVER))
    sh.datum((a[0], rows[4] - 4.0), (-1.0, -0.0), "A", length=7.0)
    sh.seg((a[0], rows[4] - 4.0), (a[0], rows[4] - sh.OVER))
    # --- A yüzeyi: düzlemsellik + diklik (sol üst) ------------------------------------
    topA = P(st.x_front, st.r_fp * 0.55)
    w1, H = sh.fcf_size(["⊥", fmt(T["perp_A"]), "B"])
    bx0 = topA[0] - 12.0 - w1
    by0 = ytop + 14.0
    sh.fcf(bx0, by0, ["⊥", fmt(T["perp_A"]), "B"])
    sh.fcf(bx0, by0 - H, ["▱", fmt(T["flat_A"])])
    sh.line([(bx0 + 4.0, by0 - H), (bx0 + 4.0, topA[1]), (topA[0] - sh.GAP, topA[1])])
    sh.arrow((topA[0], topA[1]), (1.0, 0.0))

    # --- çap ölçüleri ------------------------------------------------------------------
    # Dış çaplar: memba tarafı serbestse solda yardımcı çizgilerle; değilse kesitten geçen
    # ölçü çizgisi ve parçanın üstünde metin. İç çaplar: kesitten geçer, metin üstte.
    xl = P(st.x_front, 0)[0]
    left_lane = 0
    callouts = []      # (x_model, r_model, etiket, fcf hücreleri | None, datum)

    def ext_diam(x, x_start, r, label, fcf=None, datum=None):
        nonlocal left_lane
        if r > _envelope_upstream(st, x_start) + 1e-6 and datum is None and fcf is None:
            xx = xl - 10.0 - 10.0 * left_lane
            sh.dim_v(P(x, -r), P(x, r), xx, label)
            left_lane += 1
        else:
            callouts.append((x, r, label, fcf, datum))

    ext_diam(st.x_front + 0.5 * p.front_t, st.x_front, st.r_fp, f"Ø{fmt(2 * st.r_fp)}")
    if abs(st.r_sp - st.r_fp) > 1e-6:
        ext_diam(0.5 * (st.x_p1 + st.x_s0), st.x_p1, st.r_sp, f"Ø{fmt(2 * st.r_sp)}")
    if p.aft_t > 0 and abs(st.r_ap - st.r_fp) > 1e-6 and abs(st.r_ap - st.r_sp) > 1e-6:
        ext_diam(0.5 * (st.x_s1 + st.x_aft), st.x_s1, st.r_ap, f"Ø{fmt(2 * st.r_ap)}")
    th = p.flare_angle * DEG
    x_cup_end = st.x_fe
    if p.flare_l > 0:
        x_cup_end = min(st.x_fe, st.x_f0 + (st.r_co - p.cup_r - p.flare_t / math.cos(th)) / max(math.tan(th), 1e-9))
    x_cup0 = max(st.x_aft, st.x_s1)
    if x_cup_end - x_cup0 > 0.3:
        callouts.append((x_cup0 + 0.7 * (x_cup_end - x_cup0), st.r_co,
                         f"Ø{fmt(2 * st.r_co)} {fit(2 * st.r_co, 'h', 7)[0]}", None, "B"))
    # iç çaplar
    if rf > 0:
        callouts.append((st.x_front + 0.5 * p.front_t, rf, f"Ø{fmt(2 * rf)} {fit(2 * rf, 'H', 8)[0]}",
                         ["◎", f"Ø{fmt(T['coax_f'])}", "B"], None))
    callouts.append((st.x_p0 + 0.3 * p.prim_b, p.prim_r_in, f"Ø{fmt(2 * p.prim_r_in)} ±{fmt_tol(T['Ri'])}",
                     None, None))
    callouts.append((st.x_s0 + 0.3 * p.sec_b, p.sec_r_in, f"Ø{fmt(2 * p.sec_r_in)} ±{fmt_tol(T['Ri'])}",
                     None, None))
    callouts.append((0.5 * (st.x_t0 + st.x_t1), p.ven_r_throat,
                     f"Ø{fmt(2 * p.ven_r_throat)} ±{fmt_tol(T['Dt'])}", ["◎", f"Ø{fmt(T['coax_t'])}", "B"], None))
    x_ci1 = st.fil_p0[0] if st.fil_r > 0 else st.x_f0
    callouts.append((st.x_s1 + 0.3 * (x_ci1 - st.x_s1), p.cup_r, f"Ø{fmt(2 * p.cup_r)}", None, None))
    top = _place_callouts(sh, callouts, P, ytop, s)

    # flare çıkış çapları: çıkış düzleminin sağında (flare yoksa kap çapları zaten ölçülü)
    xr = P(st.x_fe, 0)[0]
    bx = (0.0, 0.0, 0.0, ytop)
    if F["flare"]:
        sh.dim_v(P(st.x_fe, -st.r_fe), P(st.x_fe, st.r_fe), xr + 10.0,
                 f"Ø{fmt(2 * st.r_fe)} ±{fmt_tol(T['Dfe'])}")
        sh.dim_v(P(st.x_fe, -st.r_fe_out), P(st.x_fe, st.r_fe_out), xr + 20.0, "Ø" + fmt_ref(2 * st.r_fe_out))
        # salgı: flare dış yüzeyine kılavuz
        dd = min(1.5, 0.3 * p.flare_l)
        tipF = P(st.x_fe - dd, st.r_fe_out - dd * math.tan(th))
        bx = sh.fcf(xr + 4.0, P(0, st.r_fe_out)[1] + 10.0, ["↗", fmt(T["runout_f"]), "B"])
        knee = (bx[0] - 4.0, 0.5 * (bx[1] + bx[3]))
        sh.line([(bx[0], knee[1]), knee, tipF])
        sh.arrow(tipF, tipF - np.asarray(knee))
    # flare açısı
    if p.flare_l > 0:
        apex = P(st.x_f0, p.cup_r)
        r_arc = min(22.0, 0.75 * p.flare_l * s)
        sh.seg(apex + np.array([sh.GAP, 0.0]), apex + np.array([r_arc + 4.0, 0.0]))
        sh.dim_angle(apex, 0.0, th, r_arc, f"{fmt(p.flare_angle, 2)}° ±{fmt_angle_tol(T['thf'])}", horizontal=True)
    # kap–flare yuvarlatması (alt yarıda)
    if p.flare_fillet_r > 0 and st.fil_r > 0:
        cpt = np.array(st.fil_c)
        ang = math.radians(-90 + 0.5 * math.degrees(st.fil_turn))
        tip = P(cpt[0] + st.fil_r * math.cos(ang), -(cpt[1] + st.fil_r * math.sin(ang)))
        sh.leader(tip, tip + np.array([10.0, -12.0]), f"R{fmt(p.flare_fillet_r)}")
    # pürüzlülük işaretleri: venturi boğazı (alt yarı, iç), ferrule
    sh.roughness(P(0.5 * (st.x_t0 + st.x_t1) + 0.25 * p.ven_l_throat, -p.ven_r_throat), "Ra 0,8")
    return max(top, by0 + H, bx[3])


def _place_callouts(sh: Sheet, callouts, P, ytop: float, s: float) -> None:
    """Kesitten geçen çap ölçüleri; metinler parçanın üstünde dikey, şeritlere yerleşir.
    Geometrik tolerans çerçeveleri metinlerin üstünde bir sırada, ölçü çizgisine bağlı."""
    h = sh.TXT
    y_txt0 = ytop + 13.0                      # kesit düzlemi harflerinin üstü
    items = sorted(callouts, key=lambda c: c[0])
    placed = []                               # (x_sheet, lane)
    lane_of = []
    for (x, r, label, fcf, datum) in items:
        xs = P(x, 0)[0]
        lane = 0
        while any(l == lane and abs(xs - xp) < h + 3.0 for xp, l in placed):
            lane += 1
        placed.append((xs, lane))
        lane_of.append(lane)
    nl = (max(lane_of) + 1) if lane_of else 0
    lane_w = [0.0] * nl
    for c, ln in zip(items, lane_of):
        lane_w[ln] = max(lane_w[ln], text_width(c[2], h) + 4.0)
    lane_y = [y_txt0 + sum(lane_w[:k]) for k in range(nl + 1)]
    fcf_y = lane_y[-1] + 1.0
    next_fcf_x = -1e9
    for (x, r, label, fcf, datum), lane in zip(items, lane_of):
        a, b = P(x, -r), P(x, r)
        xs = a[0]
        y0 = lane_y[lane]
        tw = text_width(label, h)
        y_end = y0 + tw + 1.5
        top = y_end
        if fcf is not None:
            top = fcf_y
        sh.seg(a, (xs, top))
        sh.arrow(a, (0.0, -1.0) if datum is None else (0.0, -1.0))
        sh.arrow(b, (0.0, 1.0))
        sh.text(xs - 0.5 * h - 0.9, y0 + 0.5 * tw, label, h=h, rot=90.0)
        if datum is not None:
            # referans üçgeni ölçü çizgisinin alt ucunda (alt yüzeyde, dışa doğru)
            sh.datum(a - np.array([0.0, sh.ARROW_L + 0.3]), (0.0, -1.0), datum, length=5.0)
        if fcf is not None:
            w, H = sh.fcf_size(fcf, h)
            bx0 = max(xs - 4.0, next_fcf_x + 3.0)
            sh.fcf(bx0, fcf_y, fcf, h)
            if not (bx0 <= xs <= bx0 + w):
                sh.seg((xs, fcf_y), (bx0, fcf_y))
            next_fcf_x = bx0 + w
    tops = [ytop]
    for (x, r, label, fcf, datum), lane in zip(items, lane_of):
        tops.append(lane_y[lane] + text_width(label, h) + 1.5)
        if fcf is not None:
            tops.append(fcf_y + 2.0 * h)
    return max(tops)


def _dims_venturi(sh: Sheet, p, st, T, xf: Placement, s: float, cpos, rad) -> None:
    P = lambda x, y: xf((x, y))   # noqa: E731
    Rt = p.ven_r_throat
    F = features(p)
    if F["div"]:
        # diverjan açısı θ_d (boğaz sonu)
        c = P(st.x_t1, Rt)
        r_arc = 0.4 * p.ven_l_div * s
        sh.seg(c + np.array([sh.GAP, 0.0]), c + np.array([r_arc + 5.0, 0.0]))
        sh.dim_angle(c, 0.0, p.ven_div_angle * DEG, r_arc, f"{fmt(p.ven_div_angle)}° ±{fmt_angle_tol(T['thd'])}",
                     horizontal=True)
    # eksenel uzunluklar: boğaz, diverjan (detay dairesinin altında)
    yb = cpos[1] - rad - 9.0
    if F["div"]:
        sh.dim_h(P(st.x_t0, Rt), P(st.x_t1, Rt), yb, fmt(p.ven_l_throat))
        sh.dim_h(P(st.x_t1, Rt), P(st.x_ve, st.r_ve), yb, fmt(p.ven_l_div), out="q")
    lip = P(st.x_ve, st.r_ve)
    if F["div"]:
        sh.leader(lip, lip + np.array([6.0, -20.0]), f"Ø{fmt(2 * st.r_ve)} ±{fmt_tol(T['Dve'])}",
                  sub="KESKİN KENAR (not 6)")
    else:
        sh.leader(lip, lip + np.array([6.0, -20.0]), "KESKİN KENAR (not 6)", h=2.5)
    xr_ = st.x_t0 + 0.2 * p.ven_l_throat if F["div"] else st.x_ve - 1.6
    sh.roughness(P(xr_, Rt), "Ra 0,8", direction=(0.0, -1.0))
    # dudak kalınlığı ve pah
    if st.r_lip > st.r_ve + 1e-6:
        sh.dim_v(P(st.x_ve, st.r_ve), P(st.x_ve, st.r_lip), lip[0] + 8.0, fmt(st.r_lip - st.r_ve), out="q")
    if p.ven_lip_taper > 0 and st.r_lip < st.r_vo:
        yt = P(0, st.r_vo)[1] + 8.0
        sh.dim_h(P(st.x_ve - p.ven_lip_taper, st.r_vo), P(st.x_ve, st.r_lip), yt, fmt(p.ven_lip_taper), out="p")
    if not F["conv"]:
        return
    # konverjan profil
    shape = "çeyrek elips" if p.ven_inlet_shape == "ellipse" else "konik"
    xk = st.x_t0 - 0.5 * min(1.2, 0.5 * p.ven_l_conv)
    k = P(xk, _conv_r(p, st, xk))
    sh.leader(k, k + np.array([-8.0, 26.0]), f"konverjan: {shape} {fmt(p.ven_l_conv)} × {fmt(p.ven_r_in - Rt)}",
              h=2.5)


# ---- Sayfa 2: kanat kesitleri -----------------------------------------------------------
def _sheet2(p, opt, T, mass, vB, vC, sp, ss) -> Sheet:
    sh = Sheet(title="Kesit B–B, Kesit C–C")
    _border(sh)
    rmax = 0.0
    for v in (vB, vC):
        b = v.bounds()
        rmax = max(rmax, -b[0], -b[1], b[2], b[3])
    s_, s_txt = pick_scale(2 * rmax, 2 * rmax, 190 - 70, 286 - 30 - TB_TOP - 70)
    centers = [(118.0, 170.0), (318.0, 170.0)]
    for (v, sg, L, name), c in zip(((vB, sp, "B", "primer kanatlar"), (vC, ss, "C", "sekonder kanatlar")), centers):
        xf = Placement(c, s_, (0.0, 0.0))
        _draw_view(sh, v, xf)
        sh.seg(xf((-rmax - 3, 0)), xf((rmax + 3, 0)), "center")
        sh.seg(xf((0, -rmax - 3)), xf((0, rmax + 3)), "center")
        _dims_stage(sh, sg, T, xf, s_, rmax)
        if L == "B":
            sh.cut_plane(xf((-rmax - 0.5, 0)), xf((rmax + 0.5, 0)), "A", view_dir=(0.0, -1.0))
        _view_title(sh, c[0], c[1] + rmax * s_ + 24.0, f"KESİT {L}–{L}  ({name})", s_txt)
    sh.text(218.0, TB_TOP + 12.0, "Kesitler aşağı akımdan (yanma odası tarafından) bakıştır; "
            "bkz. sayfa 1, kesit A–A.", h=2.5)
    _title_block(sh, opt, s_txt, mass, 2, "Kesit B–B, Kesit C–C")
    return sh


def _rot(v, a):
    c, s = math.cos(a), math.sin(a)
    return np.array([c * v[0] - s * v[1], s * v[0] + c * v[1]])


def _text_box(t: Text) -> np.ndarray:
    """Metnin döndürülmüş dikdörtgeni (4×2, kağıt mm)."""
    w = text_width(t.s, t.h, t.bold)
    ox = {"left": 0.0, "center": 0.5 * w, "right": w}.get(t.ha, 0.5 * w)
    oy = {"bottom": 0.0, "baseline": 0.0, "center": 0.5 * t.h, "top": t.h}.get(t.va, 0.5 * t.h)
    loc = np.array([[-ox, -oy], [w - ox, -oy], [w - ox, t.h - oy], [-ox, t.h - oy]])
    loc += np.array([[-1.0, -0.8], [1.0, -0.8], [1.0, 0.8], [-1.0, 0.8]])
    a = math.radians(t.rot)
    R = np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])
    return loc @ R.T + np.array([t.x, t.y])


def _box_hits(box: np.ndarray, polys: List[np.ndarray]) -> bool:
    from matplotlib.path import Path

    bp = Path(box)
    u = np.linspace(0, 1, 7)
    v = np.linspace(0, 1, 4)
    g = np.array([box[0] + x * (box[1] - box[0]) + y * (box[3] - box[0]) for x in u for y in v])
    for P in polys:
        if bp.contains_points(P).any() or Path(P).contains_points(g).any():
            return True
    return False


class _Placer:
    """Ölçü ögelerini geçici sayfaya çizer; metin kutularının kanatlara, önceki metinlere ve çizgilere
    en az çarptığı (tercihen hiç çarpmadığı) adayı asıl sayfaya aktarır."""

    def __init__(self, sh: Sheet, obstacles: List[np.ndarray]):
        self.sh = sh
        self.obst = list(obstacles)          # kanat çokgenleri + yerleşmiş metin kutuları
        self.boxes: List[np.ndarray] = []
        self.pts: List[np.ndarray] = []      # yerleşmiş çizgilerin örnek noktaları

    def _score(self, tmp: Sheet, boxes) -> int:
        from matplotlib.path import Path

        sc = 0
        u = np.linspace(0, 1, 9)
        v = np.linspace(0, 1, 4)
        for bx in boxes:
            bp = Path(bx)
            g = np.array([bx[0] + x * (bx[1] - bx[0]) + y * (bx[3] - bx[0]) for x in u for y in v])
            for P in self.obst:
                sc += int(bp.contains_points(P).sum()) + int(Path(P).contains_points(g).sum())
            for P in self.pts:
                sc += int(bp.contains_points(P).sum())
        own = [_sample_line(l) for l, _ in tmp.lines]
        for bx in self.boxes:
            bp = Path(bx)
            for P in own:
                sc += int(bp.contains_points(P).sum())
        return sc

    def place(self, candidates) -> int:
        best = None
        for fn in candidates:
            tmp = Sheet()
            fn(tmp)
            boxes = [_text_box(t) for t in tmp.texts]
            sc = self._score(tmp, boxes)
            if best is None or sc < best[0]:
                best = (sc, tmp, boxes)
            if sc == 0:
                break
        if best is not None:
            self._commit(best[1], best[2])
            return best[0]
        return -1

    def _commit(self, tmp: Sheet, boxes) -> None:
        self.sh.lines += tmp.lines
        self.sh.fills += tmp.fills
        self.sh.texts += tmp.texts
        self.obst += boxes
        self.boxes += boxes
        self.pts += [_sample_line(l) for l, _ in tmp.lines]


def _sample_line(P: np.ndarray, step: float = 0.5) -> np.ndarray:
    out = [P[:1]]
    for a, b in zip(P[:-1], P[1:]):
        n = max(1, int(np.linalg.norm(b - a) / step))
        t = np.linspace(0, 1, n + 1)[1:, None]
        out.append(a + t * (b - a))
    return np.vstack(out)


def _pts_in(box: np.ndarray, pts: List[np.ndarray]) -> bool:
    from matplotlib.path import Path

    bp = Path(box)
    return any(bp.contains_points(P).any() for P in pts)


def _vane_polys(sg, xf: Placement) -> List[np.ndarray]:
    try:
        a, b = sg.section_outline(0.0, 0.0, n=41)
    except Exception:
        return []
    base = np.vstack([a, b[::-1]])
    out = []
    for k in range(sg.n):
        th = 2 * math.pi * k / sg.n
        out.append(xf(np.array([_rot(q, th) for q in base])))
    return out


def _dims_stage(sh: Sheet, sg, T, xf: Placement, s: float, rmax: float) -> None:
    """Kanat kesiti ölçüleri (B–B / C–C). Metinler kanat kesitlerinin üstüne düşmeyecek şekilde
    aday konumlar arasından seçilir."""
    c = xf((0, 0))
    tag = "p" if sg.name == "primary" else "s"
    n = sg.n
    pitch = 2 * math.pi / n
    pl = _Placer(sh, _vane_polys(sg, xf) if sg.vtype != "hole" else [])
    sh.circle(c, sg.r_in * s, "center")
    fd = sg.flow_dir()
    vane_dir = -fd / np.linalg.norm(fd)              # iç uçtan dışa
    order = sorted(range(n), key=lambda k: abs(((k * pitch - math.pi) + math.pi) % (2 * math.pi) - math.pi))

    # α: 0 numaralı kanat (θ = 0); metin yatay referans çizgisinin uzantısında, kanadın karşı yanında
    if sg.vtype in ("flat", "curved", "slot"):
        P0 = xf((sg.r_in, 0.0))
        va = math.atan2(vane_dir[1], vane_dir[0])
        lab = f"α_{tag} {fmt(math.degrees(sg.alpha), 2)}° ±{fmt_angle_tol(T['alpha'])}"
        tw = text_width(lab, sh.TXT)

        def alpha_fn(frac):
            def f(t: Sheet):
                r_arc = frac * (sg.r_out - sg.r_in) * s
                t.dim_angle(P0, min(0.0, va), max(0.0, va), r_arc, "", text_r=0.0)
                t.texts.pop()
                x_end = r_arc + 4.0 + tw
                t.seg(P0 + np.array([t.GAP, 0.0]), P0 + np.array([x_end, 0.0]))
                yo = -math.copysign(0.5 * t.TXT + 0.9, va)
                t.text(P0[0] + r_arc + 2.5 + 0.5 * tw, P0[1] + yo, lab)
            return f
        pl.place([alpha_fn(fr) for fr in (0.62, 0.45, 0.8, 0.3)])

    # Ø2R_i: çap çizgisi; metin dışarıda, kanatlar arasındaki boşluğa düşen doğrultuda
    lab = f"Ø{fmt(2 * sg.r_in)} ±{fmt_tol(T['Ri'])}"

    def ri_fn(deg):
        def f(t: Sheet):
            u = np.array([math.cos(math.radians(deg)), math.sin(math.radians(deg))])
            t.dim_line(c - sg.r_in * s * u, c + sg.r_in * s * u, lab, out="q")
        return f
    degs = sorted([d for d in range(96, 176, 2)] + [d for d in range(184, 266, 2)],
                  key=lambda d: abs(d - 120))
    pl.place([ri_fn(d) for d in degs])

    # t ve w (düz / eğri kanat), w (yarık), d (delik)
    if sg.vtype in ("flat", "curved"):
        if sg.vtype == "flat":
            cms = [(sg.line_point(f * sg.lam_out()), vane_dir) for f in (0.55, 0.4, 0.7)]
        else:
            cam = sg.camber(41)
            cms = []
            for j in (20, 14, 26):
                d = cam[j - 1] - cam[j + 1]
                cms.append((cam[j], d / np.linalg.norm(d)))
        lab_t = f"t {fmt(sg.t)} ±{fmt_tol(T['t'])}"

        def t_fn(k, cm, d, out, ex):
            def f(t: Sheet):
                nn = np.array([-d[1], d[0]])
                th = k * pitch
                t.dim_aligned(xf(_rot(cm + 0.5 * sg.t * nn, th)), xf(_rot(cm - 0.5 * sg.t * nn, th)), 0.0,
                              lab_t, out=out, extra=ex)
            return f
        pl.place([t_fn(k, cm, d, o, ex) for k in order for (cm, d) in cms for ex in (0.0, 6.0)
                  for o in ("q", "p")])
        q0, q1 = _throat_points(sg)
        if q0 is not None:
            lab_w = f"w {fmt(sg.throat_width(), 2)} ±{fmt_tol(T['w'])}"

            def w_fn(k, out, ex):
                def f(t: Sheet):
                    a2 = k * pitch
                    t.dim_line(xf(_rot(q0, a2)), xf(_rot(q1, a2)), lab_w, out=out, extra=ex)
                return f
            ks = sorted(range(n), key=lambda k: abs(((k * pitch - math.pi / 2) + math.pi) % (2 * math.pi) - math.pi))
            pl.place([w_fn(k, o, ex) for k in ks for ex in (0.0, 5.0, 10.0, 16.0) for o in ("q", "p")])
    elif sg.vtype == "slot":
        lab_w = f"w {fmt(sg.w)} ±{fmt_tol(T['w'])}"

        def ws_fn(k, f_, out, ex):
            def f(t: Sheet):
                cm = sg.line_point(f_ * sg.lam_out())
                nn = np.array([-vane_dir[1], vane_dir[0]])
                th = k * pitch
                t.dim_aligned(xf(_rot(cm + 0.5 * sg.w * nn, th)), xf(_rot(cm - 0.5 * sg.w * nn, th)), 0.0,
                              lab_w, out=out, extra=ex)
            return f
        pl.place([ws_fn(k, f_, o, ex) for k in order for f_ in (0.55, 0.4) for ex in (0.0, 6.0)
                  for o in ("q", "p")])
    else:
        lab_d = f"{n}× Ø{fmt(sg.d)} ±{fmt_tol(T['w'])}"

        def d_fn(k, dx, dy):
            def f(t: Sheet):
                cm = _rot(sg.line_point(0.5 * sg.lam_out()), k * pitch)
                t.leader(xf(cm), xf(cm) + np.array([dx, dy]), lab_d)
            return f
        pl.place([d_fn(k, dx, dy) for k in order for (dx, dy) in ((-14, 14), (14, 14), (-14, -14))])

    # kanat dış çapı: kılavuz (sağ alt)
    def ro_fn(deg):
        def f(t: Sheet):
            a2 = math.radians(deg)
            q = c + sg.r_out * s * np.array([math.cos(a2), math.sin(a2)])
            t.leader(q, q + np.array([12.0, -12.0]), f"Ø{fmt(2 * sg.r_out)} (kanat dış ucu)", h=2.5)
        return f
    pl.place([ro_fn(d) for d in (-58, -50, -66, -40)])
    lab = f"{n}× EŞİT BÖLÜNMÜŞ: {fmt(360.0 / n, 2)}° ±{fmt_angle_tol(T['pos'])}"
    sh.text(c[0], c[1] - rmax * s - 12.0, lab, h=3.0)
    rot = "saat yönünün tersine" if sg.sign > 0 else "saat yönünde"
    sh.text(c[0], c[1] - rmax * s - 17.5, f"çıkışta akış dönüşü {rot}", h=2.5)


def _throat_points(sg) -> Tuple[Optional[np.ndarray], Optional[np.ndarray]]:
    """0 numaralı kanadın iç ucu köşesi ile komşu kanadın yan çizgisi arasındaki en kısa doğru."""
    try:
        a, b = sg.section_outline(0.0, 0.0, n=41)
    except Exception:
        return None, None
    best = (1e9, None, None)
    for sgn in (1, -1):
        ang = sgn * 2 * math.pi / sg.n
        for corner in (a[-1], b[-1]):
            for side in (a, b):
                other = np.array([_rot(q, ang) for q in side])
                for i in range(len(other) - 1):
                    q, w = _closest_on_seg(corner, other[i], other[i + 1])
                    if 1e-6 < w < best[0]:
                        best = (w, corner, q)
    return best[1], best[2]


def _closest_on_seg(p, a, b):
    ab = b - a
    t = float(np.clip(np.dot(p - a, ab) / (np.dot(ab, ab) + 1e-18), 0.0, 1.0))
    q = a + t * ab
    return q, float(np.linalg.norm(p - q))


# ---- Sayfa 3: izometrik, tablolar, notlar --------------------------------------------------
def _sheet3(p, st, rep, opt, T, mass, vI) -> Sheet:
    sh = Sheet(title="İzometrik, toleranslar, notlar")
    _border(sh)
    b0, b1, b2, b3 = vI.bounds()
    boxI = (25.0, 168.0, 222.0, 284.0)
    sI, sI_txt = pick_scale(b2 - b0, b3 - b1, boxI[2] - boxI[0] - 10, boxI[3] - boxI[1] - 20)
    xfI = Placement((0.5 * (boxI[0] + boxI[2]), 0.5 * (boxI[1] + boxI[3]) + 6), sI,
                    (0.5 * (b0 + b2), 0.5 * (b1 + b3)))
    _draw_view(sh, vI, xfI)
    _view_title(sh, 0.5 * (boxI[0] + boxI[2]), boxI[1] + 2, "İZOMETRİK YARIM KESİT (bilgi)", sI_txt)
    _tol_table(sh, T["items"], 25.0, 150.0)
    _notes(sh, notes_text(p, rep, opt, T), 232.0, 282.0, width=176.0)
    _general_table(sh, opt, 232.0, TB_TOP + 5.0)
    _title_block(sh, opt, sI_txt, mass, 3, "İzometrik, toleranslar, notlar")
    return sh


def _general_table(sh: Sheet, opt: DrawingOptions, x: float, y: float) -> None:
    """ISO 2768-1 genel toleranslar: doğrusal ve açısal (sınıf f / m), alt kenar y."""
    cls = opt.general_class
    k = 0 if cls == "f" else 1
    h = 5.0
    lin_h = ["doğrusal", "0,5–3", ">3–6", ">6–30", ">30–120", ">120–400"]
    lin_v = [f"sınıf {cls} ±"] + [fmt(v[k]) for v in _GEN_LIN.values()]
    ang_h = ["açısal (kısa kenar)", "≤10", ">10–50", ">50–120", ">120–400", ">400"]
    ang_v = [f"sınıf {cls} ±", "1°", "0°30'", "0°20'", "0°10'", "0°05'"]
    w = [36, 25, 25, 25, 30, 30]
    rows = [(lin_h, True), (lin_v, False), (ang_h, True), (ang_v, False)]
    for j, (row, head) in enumerate(rows):
        yy = y + (len(rows) - 1 - j) * h
        xx = x
        for i, cell in enumerate(row):
            sh.rect(xx, yy, xx + w[i], yy + h)
            sh.text(xx + w[i] / 2, yy + h / 2, cell, h=2.2, bold=head)
            xx += w[i]
    sh.text(x, y + len(rows) * h + 2.5, f"GENEL TOLERANSLAR — ISO 2768-{cls}K (ölçüler mm)", h=3.0,
            ha="left", bold=True)


def _tol_table(sh: Sheet, items: List[TolItem], x: float, y_top: float) -> None:
    heads = ["Kritik özellik", "Nominal", "Tolerans", "Gerekçe", "Kontrol"]
    w = [60, 17, 33, 51, 36]
    h = 4.4
    sh.text(x, y_top + 3.5, "KRİTİK ÖLÇÜLER VE TOLERANSLAR", h=3.0, ha="left", bold=True)
    rows = [heads] + [[i.feature, i.nominal, i.tol, i.why, i.check] for i in items]
    y = y_top
    for j, row in enumerate(rows):
        xx = x
        for i, cell in enumerate(row):
            sh.rect(xx, y - h, xx + w[i], y)
            hh = 2.2
            sh.text(xx + 1.0, y - h / 2, _fit(cell, w[i] - 2.0, hh), h=hh, ha="left", bold=(j == 0))
            xx += w[i]
        y -= h


def _fit(s: str, width: float, h: float) -> str:
    if text_width(s, h) <= width:
        return s
    while s and text_width(s + "…", h) > width:
        s = s[:-1]
    return s + "…"


def _notes(sh: Sheet, notes: List[str], x: float, y_top: float, width: float) -> None:
    sh.text(x, y_top, "NOTLAR", h=3.5, ha="left", bold=True)
    h = 2.5
    y = y_top - 6.0
    for i, n in enumerate(notes, 1):
        lines = _wrap(n, width - 6.0, h)
        for k, ln in enumerate(lines):
            if k == 0:
                sh.text(x, y, f"{i}.", h=h, ha="left")
            sh.text(x + 5.0, y, ln, h=h, ha="left")
            y -= 3.7
        y -= 0.9


def _wrap(s: str, width: float, h: float) -> List[str]:
    words, out, cur = s.split(), [], ""
    for w in words:
        cand = (cur + " " + w) if cur else w
        if text_width(cand, h) > width and cur:
            out.append(cur)
            cur = w
        else:
            cur = cand
    if cur:
        out.append(cur)
    return out


# --------------------------------------------------------------------------------------
# Çıktı: matplotlib ve DXF
# --------------------------------------------------------------------------------------
MM_PER_PT = 25.4 / 72.0


def render(fig, sheet: Sheet, resize: bool = True):
    """Sayfayı matplotlib figürüne çizer; eksen birimi mm. resize=True figürü sayfa boyutuna eşitler
    (dosya çıktısı); ekranda (resize=False) sayfa pencereye sığdırılır."""
    from matplotlib.collections import LineCollection, PatchCollection, PolyCollection
    from matplotlib.font_manager import FontProperties
    from matplotlib.patches import PathPatch, Rectangle
    from matplotlib.textpath import TextPath
    from matplotlib.transforms import Affine2D

    fig.clear()
    k_lw = 1.0
    if resize:
        fig.set_size_inches(sheet.width / 25.4, sheet.height / 25.4)
    else:
        k_lw = max(0.45, min(1.0, fig.get_figwidth() / (sheet.width / 25.4)))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, sheet.width)
    ax.set_ylim(0, sheet.height)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.add_patch(Rectangle((0, 0), sheet.width, sheet.height, facecolor="white", edgecolor="none", zorder=0))
    by_style: Dict[str, list] = {}
    for pts, st in sheet.lines:
        by_style.setdefault(st, []).append(pts)
    for st, segs in by_style.items():
        lw_mm, dash = LINE_STYLES.get(st, (0.25, None))
        kw = {}
        if dash:
            kw["linestyles"] = [(0, tuple(d / lw_mm for d in dash))]
        ax.add_collection(LineCollection(segs, colors="black", linewidths=k_lw * lw_mm / MM_PER_PT,
                                         capstyle="butt", joinstyle="round",
                                         zorder=3 if st == "thick" else 2, **kw))
    if sheet.fills:
        ax.add_collection(PolyCollection(sheet.fills, facecolors="black", edgecolors="none", zorder=4))
    fps = {False: FontProperties(family="DejaVu Sans"), True: FontProperties(family="DejaVu Sans", weight="bold")}
    patches, boxes = [], []
    for t in sheet.texts:
        if not t.s:
            continue
        size = t.h / _CAP
        tp = TextPath((0, 0), t.s, size=size, prop=fps[t.bold])
        x0, w, _ = _text_extent(t.s, t.bold)
        w_mm = w * size * WIDTH_FACTOR
        ox = {"left": 0.0, "center": 0.5 * w_mm, "right": w_mm}.get(t.ha, 0.5 * w_mm)
        oy = {"bottom": 0.0, "baseline": 0.0, "center": 0.5 * t.h, "top": t.h}.get(t.va, 0.5 * t.h)
        tr = (Affine2D().translate(-x0 * size, 0).scale(WIDTH_FACTOR, 1.0).translate(-ox, -oy)
              .rotate_deg(t.rot).translate(t.x, t.y))
        path = tr.transform_path(tp)
        if t.box:
            boxes.append(Rectangle((-ox - 0.6, -oy - 0.6), w_mm + 1.2, t.h + 1.2,
                                   transform=Affine2D().rotate_deg(t.rot).translate(t.x, t.y) + ax.transData))
        patches.append(PathPatch(path))
    for b in boxes:
        b.set_facecolor("white")
        b.set_edgecolor("none")
        b.set_zorder(4.5)
        ax.add_patch(b)
    ax.add_collection(PatchCollection(patches, facecolors="black", edgecolors="none", zorder=5))
    return ax


def export_pdf(path: str, sheets: List[Sheet]) -> None:
    from matplotlib.backends.backend_pdf import PdfPages
    from matplotlib.figure import Figure

    with PdfPages(path) as pdf:
        for s in sheets:
            fig = Figure()
            render(fig, s)
            pdf.savefig(fig)


def export_image(path: str, sheet: Sheet, dpi: int = 200) -> None:
    from matplotlib.figure import Figure

    fig = Figure()
    render(fig, sheet)
    fig.savefig(path, dpi=dpi)


_DXF_LAYER = {"thick": "KENAR", "thin": "INCE", "hidden": "GIZLI", "center": "EKSEN", "cut": "KESIT",
              "frame": "CERCEVE"}


def export_dxf(path: str, sheet: Sheet) -> None:
    """DXF R12 (AC1009), mm. Katmanlar: KENAR, INCE, GIZLI, EKSEN, KESIT, CERCEVE, OK, METIN."""
    def tr(s: str) -> str:
        out = []
        for ch in s:
            o = ord(ch)
            if o in (0xD8, 0x2300):
                out.append("%%c")
            elif ch == "°":
                out.append("%%d")
            elif ch == "±":
                out.append("%%p")
            elif o < 128:
                out.append(ch)
            else:
                out.append(f"\\U+{o:04X}")
        return "".join(out)

    L: List[str] = []

    def g(code, val):
        L.append(f"{code}\n{val}")
    g(0, "SECTION"); g(2, "HEADER")                            # noqa: E702
    g(9, "$ACADVER"); g(1, "AC1009")                           # noqa: E702
    g(9, "$EXTMIN"); g(10, 0.0); g(20, 0.0)                    # noqa: E702
    g(9, "$EXTMAX"); g(10, sheet.width); g(20, sheet.height)   # noqa: E702
    g(0, "ENDSEC")
    g(0, "SECTION"); g(2, "TABLES")                            # noqa: E702
    g(0, "TABLE"); g(2, "LTYPE"); g(70, 4)                     # noqa: E702
    for name, desc, pat in (("CONTINUOUS", "Solid", []), ("HIDDEN", "__ __", [3.0, -1.5]),
                            ("CENTER", "____ _", [12.0, -1.5, 1.0, -1.5])):
        g(0, "LTYPE"); g(2, name); g(70, 0); g(3, desc); g(72, 65); g(73, len(pat))   # noqa: E702
        g(40, float(sum(abs(x) for x in pat)))
        for x in pat:
            g(49, float(x))
    g(0, "ENDTAB")
    layers = {"KENAR": 7, "INCE": 7, "GIZLI": 7, "EKSEN": 1, "KESIT": 7, "CERCEVE": 7, "OK": 7, "METIN": 7}
    g(0, "TABLE"); g(2, "LAYER"); g(70, len(layers))           # noqa: E702
    for name, col in layers.items():
        lt = {"GIZLI": "HIDDEN", "EKSEN": "CENTER"}.get(name, "CONTINUOUS")
        g(0, "LAYER"); g(2, name); g(70, 0); g(62, col); g(6, lt)   # noqa: E702
    g(0, "ENDTAB")
    g(0, "ENDSEC")
    g(0, "SECTION"); g(2, "ENTITIES")                          # noqa: E702
    for pts, st in sheet.lines:
        layer = _DXF_LAYER.get(st, "INCE")
        if len(pts) == 2:
            g(0, "LINE"); g(8, layer)                          # noqa: E702
            g(10, float(pts[0][0])); g(20, float(pts[0][1])); g(30, 0.0)   # noqa: E702
            g(11, float(pts[1][0])); g(21, float(pts[1][1])); g(31, 0.0)   # noqa: E702
        else:
            g(0, "POLYLINE"); g(8, layer); g(66, 1); g(10, 0.0); g(20, 0.0); g(30, 0.0)   # noqa: E702
            for q in pts:
                g(0, "VERTEX"); g(8, layer); g(10, float(q[0])); g(20, float(q[1])); g(30, 0.0)   # noqa: E702
            g(0, "SEQEND"); g(8, layer)                        # noqa: E702
    for f in sheet.fills:
        a, b, c = f[0], f[1], f[2]
        g(0, "SOLID"); g(8, "OK")                              # noqa: E702
        g(10, float(a[0])); g(20, float(a[1])); g(30, 0.0)     # noqa: E702
        g(11, float(b[0])); g(21, float(b[1])); g(31, 0.0)     # noqa: E702
        g(12, float(c[0])); g(22, float(c[1])); g(32, 0.0)     # noqa: E702
        g(13, float(c[0])); g(23, float(c[1])); g(33, 0.0)     # noqa: E702
    hmap = {"left": 0, "center": 1, "right": 2}
    vmap = {"bottom": 1, "baseline": 0, "center": 2, "top": 3}
    for t in sheet.texts:
        if not t.s:
            continue
        g(0, "TEXT"); g(8, "METIN")                            # noqa: E702
        g(10, t.x); g(20, t.y); g(30, 0.0)                     # noqa: E702
        g(40, t.h); g(1, tr(t.s)); g(50, t.rot); g(41, WIDTH_FACTOR)   # noqa: E702
        h, v = hmap.get(t.ha, 1), vmap.get(t.va, 2)
        if h or v:
            g(72, h); g(73, v)                                 # noqa: E702
            g(11, t.x); g(21, t.y); g(31, 0.0)                 # noqa: E702
    g(0, "ENDSEC")
    g(0, "EOF")
    with open(path, "w", encoding="ascii", errors="replace") as fh:
        fh.write("\n".join(L) + "\n")


def export_dxf_all(path_base: str, sheets: List[Sheet]) -> List[str]:
    """Her sayfa ayrı DXF: <taban>_1.dxf, _2.dxf, …"""
    import os

    root, _ = os.path.splitext(path_base)
    out = []
    for i, s in enumerate(sheets, 1):
        pth = f"{root}_{i}.dxf"
        export_dxf(pth, s)
        out.append(pth)
    return out
