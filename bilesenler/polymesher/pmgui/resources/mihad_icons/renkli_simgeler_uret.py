"""polyMesher renkli simge paketini üretir: mihad_icons/renkli altına 32x32 dolgulu SVG.

Görsel dil hex-dominant-mesher ön işlemcisinin simgeleriyle aynıdır (prepdemo/resources/icons/make_icons.py):
düz dolgu, tek palet (mürekkep #2b3a4a, mavi tonları, yeşil / turuncu / kırmızı vurgular), 32x32 koordinat.
HEX sözlüğündeki çizimler o depodan olduğu gibi alınmıştır; YENI altındakiler aynı yardımcılarla polyMesher
için çizilmiştir. Simgelerin kaynağı bu dosyadır; değişiklikten sonra çalıştırın:

    python pmgui/resources/mihad_icons/renkli_simgeler_uret.py

Dosya adı simge anahtarıdır: pmgui.icons.icon("<ad>") önce renkli/<ad>.svg dosyasını, yoksa light/<ad>.svg çizgi
simgesini çizer.
"""
import math
import os

INK, BLUE, BLUE_D, BLUE_L = "#2b3a4a", "#4a90d9", "#2f6fb3", "#a9cdf0"
GREEN, ORANGE, RED, GREY, GREY_L, YELLOW, PURPLE, TEAL = ("#3fa66b", "#e8892b", "#d9534f", "#8a97a6", "#d5dce4", "#f2c14e",
                                                          "#8e6bbf", "#2aa3a3")
WHITE = "#ffffff"
T, R, BR, B, BL, L, C = (16, 4), (27, 10), (27, 22), (16, 28), (5, 22), (5, 10), (16, 16)


def pts(*p):
    return " ".join(f"{x:g},{y:g}" for x, y in p)


def poly(p, fill, stroke=INK, w=1.3, extra=""):
    return f'<polygon points="{pts(*p)}" fill="{fill}" stroke="{stroke}" stroke-width="{w}" stroke-linejoin="round" {extra}/>'


def line(a, b, stroke=INK, w=1.6, extra=""):
    return (f'<line x1="{a[0]:g}" y1="{a[1]:g}" x2="{b[0]:g}" y2="{b[1]:g}" stroke="{stroke}" stroke-width="{w}" '
            f'stroke-linecap="round" {extra}/>')


def path(d, fill="none", stroke=INK, w=1.6, extra=""):
    return (f'<path d="{d}" fill="{fill}" stroke="{stroke}" stroke-width="{w}" stroke-linecap="round" '
            f'stroke-linejoin="round" {extra}/>')


def circle(c, r, fill, stroke=INK, w=1.2):
    return f'<circle cx="{c[0]:g}" cy="{c[1]:g}" r="{r:g}" fill="{fill}" stroke="{stroke}" stroke-width="{w}"/>'


def rect(x, y, w, h, fill, stroke=INK, sw=1.3, rx=1.5, extra=""):
    return (f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" rx="{rx:g}" fill="{fill}" stroke="{stroke}" '
            f'stroke-width="{sw}" {extra}/>')


def text(x, y, s, size=9, fill=WHITE, weight="bold"):
    return (f'<text x="{x:g}" y="{y:g}" font-family="Arial, Helvetica, sans-serif" font-size="{size:g}" '
            f'font-weight="{weight}" text-anchor="middle" fill="{fill}">{s}</text>')


def cube(top=BLUE_L, left=BLUE, right=BLUE_D, w=1.3):
    return poly((T, R, C, L), top, w=w) + poly((L, C, B, BL), left, w=w) + poly((C, R, BR, B), right, w=w)


def lerp(a, b, t):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def grid_face(p0, p1, p2, p3, n, stroke=INK, w=0.9):
    """Dörtgen yüz üzerinde n x n ağ çizgileri."""
    s = ""
    for i in range(1, n):
        t = i / n
        s += line(lerp(p0, p1, t), lerp(p3, p2, t), stroke, w) + line(lerp(p0, p3, t), lerp(p1, p2, t), stroke, w)
    return s


def badge(cx, cy, r, fill, glyph):
    return circle((cx, cy), r, fill, WHITE, 1.2) + glyph


def plus(cx, cy, s=3, c=WHITE):
    return line((cx - s, cy), (cx + s, cy), c, 1.8) + line((cx, cy - s), (cx, cy + s), c, 1.8)


def cross(cx, cy, s=2.5, c=WHITE):
    return line((cx - s, cy - s), (cx + s, cy + s), c, 1.8) + line((cx - s, cy + s), (cx + s, cy - s), c, 1.8)


def arrow(a, b, c=INK, w=1.8, head=3.2):
    ang = math.atan2(b[1] - a[1], b[0] - a[0])
    h1 = (b[0] - head * math.cos(ang - 0.5), b[1] - head * math.sin(ang - 0.5))
    h2 = (b[0] - head * math.cos(ang + 0.5), b[1] - head * math.sin(ang + 0.5))
    return line(a, b, c, w) + path(f"M{h1[0]:g},{h1[1]:g} L{b[0]:g},{b[1]:g} L{h2[0]:g},{h2[1]:g}", "none", c, w)


def scaled(body, x, y, sc):
    return f'<g transform="translate({x:g},{y:g}) scale({sc:g})">{body}</g>'


def hexagon(cx, cy, a, fill):
    """Düz tepeli altıgen (çokyüzlü hücre kesiti)."""
    h = a * 0.866
    return poly(((cx - a, cy), (cx - a / 2, cy - h), (cx + a / 2, cy - h), (cx + a, cy), (cx + a / 2, cy + h),
                 (cx - a / 2, cy + h)), fill)


DOC = path("M7,3 H19 L25,9 V29 H7 Z", WHITE, INK, 1.3) + path("M19,3 V9 H25", GREY_L, INK, 1.3)
FRAME = "".join(path(d, "none", INK, 2) for d in ("M3,9 V3 H9", "M23,3 H29 V9", "M29,23 V29 H23", "M9,29 H3 V23"))
WINDOW = rect(3, 5, 26, 22, WHITE) + rect(3, 5, 26, 5, GREY_L)

#: hex-dominant-mesher simgelerinden olduğu gibi alınan çizimler (anahtar: polyMesher simge adı)
HEX = {
    'open': '<path d="M4,9 h8 l2.5,3 H27 a1,1 0 0 1 1,1 V25 a1,1 0 0 1 -1,1 H5 a1,1 0 0 1 -1,-1 Z" fill="#f2c14e" stroke="#2b3a4a" stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round" /><path d="M4,26 L8,15 H31 L27,26 Z" fill="#f7d98a" stroke="#2b3a4a" stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round" /><g transform="translate(15.5,5) scale(0.42)"><polygon points="16,4 27,10 16,16 5,10" fill="#a9cdf0" stroke="#2b3a4a" stroke-width="1.3" stroke-linejoin="round" /><polygon points="5,10 16,16 16,28 5,22" fill="#4a90d9" stroke="#2b3a4a" stroke-width="1.3" stroke-linejoin="round" /><polygon points="16,16 27,10 27,22 16,28" fill="#2f6fb3" stroke="#2b3a4a" stroke-width="1.3" stroke-linejoin="round" /></g>',
    'save': '<path d="M4,4 H23 L28,9 V28 H4 Z" fill="#4a90d9" stroke="#2b3a4a" stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round" /><rect x="9" y="4" width="12" height="7" rx="1.5" fill="#ffffff" stroke="#2b3a4a" stroke-width="1"/><rect x="8" y="16" width="16" height="12" rx="1.5" fill="#ffffff" stroke="#2b3a4a" stroke-width="1"/><line x1="14" y1="18" x2="14" y2="26" stroke="#8a97a6" stroke-width="0.9" stroke-linecap="round" /><line x1="10" y1="20.6667" x2="22" y2="20.6667" stroke="#8a97a6" stroke-width="0.9" stroke-linecap="round" /><line x1="18" y1="18" x2="18" y2="26" stroke="#8a97a6" stroke-width="0.9" stroke-linecap="round" /><line x1="10" y1="23.3333" x2="22" y2="23.3333" stroke="#8a97a6" stroke-width="0.9" stroke-linecap="round" />',
    'fit': '<g transform="translate(6.4,6.4) scale(0.6)"><polygon points="16,4 27,10 16,16 5,10" fill="#a9cdf0" stroke="#2b3a4a" stroke-width="1.3" stroke-linejoin="round" /><polygon points="5,10 16,16 16,28 5,22" fill="#4a90d9" stroke="#2b3a4a" stroke-width="1.3" stroke-linejoin="round" /><polygon points="16,16 27,10 27,22 16,28" fill="#2f6fb3" stroke="#2b3a4a" stroke-width="1.3" stroke-linejoin="round" /></g><path d="M3,9 V3 H9" fill="none" stroke="#2b3a4a" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" /><path d="M23,3 H29 V9" fill="none" stroke="#2b3a4a" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" /><path d="M29,23 V29 H23" fill="none" stroke="#2b3a4a" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" /><path d="M9,29 H3 V23" fill="none" stroke="#2b3a4a" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" />',
    'iso': '<polygon points="16,4 27,10 16,16 5,10" fill="#a9cdf0" stroke="#2b3a4a" stroke-width="1.3" stroke-linejoin="round" /><polygon points="5,10 16,16 16,28 5,22" fill="#4a90d9" stroke="#2b3a4a" stroke-width="1.3" stroke-linejoin="round" /><polygon points="16,16 27,10 27,22 16,28" fill="#2f6fb3" stroke="#2b3a4a" stroke-width="1.3" stroke-linejoin="round" /><line x1="16" y1="16" x2="16" y2="7.5" stroke="#d9534f" stroke-width="1.5" stroke-linecap="round" /><path d="M17.2465,9.78171 L16,7.5 L14.7535,9.78171" fill="none" stroke="#d9534f" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" /><line x1="16" y1="16" x2="23.5" y2="20" stroke="#3fa66b" stroke-width="1.5" stroke-linecap="round" /><path d="M20.9001,20.0261 L23.5,20 L22.0733,17.8264" fill="none" stroke="#3fa66b" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" /><line x1="16" y1="16" x2="8.5" y2="20" stroke="#1d4f8a" stroke-width="1.5" stroke-linecap="round" /><path d="M9.92669,17.8264 L8.5,20 L11.0999,20.0261" fill="none" stroke="#1d4f8a" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" />',
    'geometry': '<polygon points="16,4 27,10 16,16 5,10" fill="#a9cdf0" stroke="#2b3a4a" stroke-width="1.3" stroke-linejoin="round" /><polygon points="5,10 16,16 16,28 5,22" fill="#4a90d9" stroke="#2b3a4a" stroke-width="1.3" stroke-linejoin="round" /><polygon points="16,16 27,10 27,22 16,28" fill="#2f6fb3" stroke="#2b3a4a" stroke-width="1.3" stroke-linejoin="round" />',
    'stop': '<circle cx="16" cy="16" r="12" fill="#d9534f" stroke="#a83a36" stroke-width="1.4"/><line x1="11" y1="11" x2="21" y2="21" stroke="#ffffff" stroke-width="1.8" stroke-linecap="round" /><line x1="11" y1="21" x2="21" y2="11" stroke="#ffffff" stroke-width="1.8" stroke-linecap="round" />',
    'show': '<path d="M3,16 q13,-13 26,0 q-13,13 -26,0 Z" fill="#ffffff" stroke="#2b3a4a" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" /><circle cx="16" cy="16" r="5" fill="#4a90d9" stroke="#2b3a4a" stroke-width="1.2"/><circle cx="16" cy="16" r="2" fill="#2b3a4a" stroke="#2b3a4a" stroke-width="0.5"/>',
    'hide': '<path d="M3,16 q13,-13 26,0 q-13,13 -26,0 Z" fill="#d5dce4" stroke="#8a97a6" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" /><circle cx="16" cy="16" r="5" fill="#8a97a6" stroke="#8a97a6" stroke-width="1.2"/><line x1="6" y1="26" x2="26" y2="6" stroke="#d9534f" stroke-width="2.4" stroke-linecap="round" />',
    'select_face': '<polygon points="16,4 27,10 16,16 5,10" fill="#e8892b" stroke="#2b3a4a" stroke-width="1.3" stroke-linejoin="round" /><polygon points="5,10 16,16 16,28 5,22" fill="#d5dce4" stroke="#2b3a4a" stroke-width="1.3" stroke-linejoin="round" /><polygon points="16,16 27,10 27,22 16,28" fill="#8a97a6" stroke="#2b3a4a" stroke-width="1.3" stroke-linejoin="round" /><path d="M20,18 l0,10 l2.6,-2.4 l1.9,4 l1.8,-0.9 l-1.9,-3.9 l3.5,-0.3 Z" fill="#ffffff" stroke="#2b3a4a" stroke-width="1.1" stroke-linecap="round" stroke-linejoin="round" />',
    'boxzoom': '<rect x="4" y="5" width="20" height="16" fill="#cfe3ff" fill-opacity="0.6" stroke="#1f5fbf" stroke-width="1.6" stroke-dasharray="3,2" /><polygon points="11,10 16,13 11,16 7,13" fill="#e8892b" stroke="#2b3a4a" stroke-width="1" stroke-linejoin="round" /><path d="M20,16 l0,10 l2.6,-2.4 l1.9,4 l1.8,-0.9 l-1.9,-3.9 l3.5,-0.3 Z" fill="#ffffff" stroke="#2b3a4a" stroke-width="1.1" stroke-linecap="round" stroke-linejoin="round" />',
    'delete': '<path d="M9,10 H23 L21.6,27 H10.4 Z" fill="#d5dce4" stroke="#2b3a4a" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round" /><line x1="6.5" y1="10" x2="25.5" y2="10" stroke="#2b3a4a" stroke-width="2" stroke-linecap="round" /><path d="M13,10 V6.5 H19 V10" fill="none" stroke="#2b3a4a" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" /><line x1="13.5" y1="14" x2="14" y2="23" stroke="#2b3a4a" stroke-width="1.2" stroke-linecap="round" /><line x1="18.5" y1="14" x2="18" y2="23" stroke="#2b3a4a" stroke-width="1.2" stroke-linecap="round" />',
    'undo': '<path d="M9,13 H20 a6.5,6.5 0 0 1 0,13 H12" fill="none" stroke="#2f6fb3" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" /><path d="M13,7 L6.5,13 L13,19" fill="none" stroke="#2f6fb3" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" />',
    'redo': '<path d="M23,13 H12 a6.5,6.5 0 0 0 0,13 H20" fill="none" stroke="#2f6fb3" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" /><path d="M19,7 L25.5,13 L19,19" fill="none" stroke="#2f6fb3" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" />',
    'quit': '<rect x="6" y="4" width="14" height="24" rx="1.5" fill="#d5dce4" stroke="#2b3a4a" stroke-width="1.3"/><circle cx="16.5" cy="16" r="1.2" fill="#2b3a4a" stroke="#2b3a4a" stroke-width="0.5"/><line x1="18" y1="16" x2="29" y2="16" stroke="#d9534f" stroke-width="2.4" stroke-linecap="round" /><path d="M25.4897,17.9177 L29,16 L25.4897,14.0823" fill="none" stroke="#d9534f" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" />',
    'panel_console': '<rect x="4" y="6" width="24" height="20" rx="1.5" fill="#ffffff" stroke="#2b3a4a" stroke-width="1.3"/><rect x="4" y="6" width="24" height="5" rx="1.5" fill="#d5dce4" stroke="#2b3a4a" stroke-width="1.3"/><line x1="7" y1="15" x2="24" y2="15" stroke="#8a97a6" stroke-width="1.5" stroke-linecap="round" /><line x1="7" y1="18.5" x2="20" y2="18.5" stroke="#8a97a6" stroke-width="1.5" stroke-linecap="round" /><line x1="7" y1="22" x2="22" y2="22" stroke="#8a97a6" stroke-width="1.5" stroke-linecap="round" />',
    'quality': '<rect x="4" y="6" width="8" height="10" rx="0" fill="#3fa66b" stroke="#2b3a4a" stroke-width="1"/><rect x="4" y="16" width="8" height="10" rx="0" fill="#a8dfc0" stroke="#2b3a4a" stroke-width="1"/><rect x="12" y="6" width="8" height="10" rx="0" fill="#f2c14e" stroke="#2b3a4a" stroke-width="1"/><rect x="12" y="16" width="8" height="10" rx="0" fill="#3fa66b" stroke="#2b3a4a" stroke-width="1"/><rect x="20" y="6" width="8" height="10" rx="0" fill="#d9534f" stroke="#2b3a4a" stroke-width="1"/><rect x="20" y="16" width="8" height="10" rx="0" fill="#e8892b" stroke="#2b3a4a" stroke-width="1"/><rect x="4" y="28" width="24" height="2.6" rx="0" fill="none" stroke="#2b3a4a" stroke-width="0.8"/><rect x="4" y="28" width="6" height="2.6" rx="0" fill="#4a90d9" stroke="none" stroke-width="0"/><rect x="10" y="28" width="6" height="2.6" rx="0" fill="#3fa66b" stroke="none" stroke-width="0"/><rect x="16" y="28" width="6" height="2.6" rx="0" fill="#f2c14e" stroke="none" stroke-width="0"/><rect x="22" y="28" width="6" height="2.6" rx="0" fill="#d9534f" stroke="none" stroke-width="0"/>',
    'refine': '<rect x="4" y="5" width="24" height="22" rx="0" fill="#ffffff" stroke="#2b3a4a" stroke-width="1.3"/><line x1="16" y1="5" x2="16" y2="27" stroke="#2b3a4a" stroke-width="1.2" stroke-linecap="round" /><line x1="4" y1="16" x2="28" y2="16" stroke="#2b3a4a" stroke-width="1.2" stroke-linecap="round" /><rect x="16" y="5" width="12" height="11" rx="0" fill="#bfe6e6" stroke="#2b3a4a" stroke-width="1.2"/><line x1="19" y1="5" x2="19" y2="16" stroke="#2aa3a3" stroke-width="0.9" stroke-linecap="round" /><line x1="16" y1="7.75" x2="28" y2="7.75" stroke="#2aa3a3" stroke-width="0.9" stroke-linecap="round" /><line x1="22" y1="5" x2="22" y2="16" stroke="#2aa3a3" stroke-width="0.9" stroke-linecap="round" /><line x1="16" y1="10.5" x2="28" y2="10.5" stroke="#2aa3a3" stroke-width="0.9" stroke-linecap="round" /><line x1="25" y1="5" x2="25" y2="16" stroke="#2aa3a3" stroke-width="0.9" stroke-linecap="round" /><line x1="16" y1="13.25" x2="28" y2="13.25" stroke="#2aa3a3" stroke-width="0.9" stroke-linecap="round" />',
    'section': '<polygon points="16,4 27,10 16,16 5,10" fill="#a9cdf0" stroke="#2b3a4a" stroke-width="1.3" stroke-linejoin="round" /><polygon points="5,10 16,16 16,28 5,22" fill="#4a90d9" stroke="#2b3a4a" stroke-width="1.3" stroke-linejoin="round" /><polygon points="16,16 27,10 27,22 16,28" fill="#2f6fb3" stroke="#2b3a4a" stroke-width="1.3" stroke-linejoin="round" /><line x1="19.6667" y1="6" x2="8.66667" y2="12" stroke="#2b3a4a" stroke-width="0.9" stroke-linecap="round" /><line x1="12.3333" y1="6" x2="23.3333" y2="12" stroke="#2b3a4a" stroke-width="0.9" stroke-linecap="round" /><line x1="23.3333" y1="8" x2="12.3333" y2="14" stroke="#2b3a4a" stroke-width="0.9" stroke-linecap="round" /><line x1="8.66667" y1="8" x2="19.6667" y2="14" stroke="#2b3a4a" stroke-width="0.9" stroke-linecap="round" /><line x1="8.66667" y1="12" x2="8.66667" y2="24" stroke="#2b3a4a" stroke-width="0.9" stroke-linecap="round" /><line x1="5" y1="14" x2="16" y2="20" stroke="#2b3a4a" stroke-width="0.9" stroke-linecap="round" /><line x1="12.3333" y1="14" x2="12.3333" y2="26" stroke="#2b3a4a" stroke-width="0.9" stroke-linecap="round" /><line x1="5" y1="18" x2="16" y2="24" stroke="#2b3a4a" stroke-width="0.9" stroke-linecap="round" /><line x1="19.6667" y1="14" x2="19.6667" y2="26" stroke="#2b3a4a" stroke-width="0.9" stroke-linecap="round" /><line x1="16" y1="20" x2="27" y2="14" stroke="#2b3a4a" stroke-width="0.9" stroke-linecap="round" /><line x1="23.3333" y1="12" x2="23.3333" y2="24" stroke="#2b3a4a" stroke-width="0.9" stroke-linecap="round" /><line x1="16" y1="24" x2="27" y2="18" stroke="#2b3a4a" stroke-width="0.9" stroke-linecap="round" /><rect x="14" y="2" width="16" height="17" fill="#ffffff" fill-opacity="0.75" stroke="#e8892b" stroke-width="1.8" stroke-dasharray="3 2"/><circle cx="14" cy="10.5" r="2" fill="#e8892b" stroke="#2b3a4a" stroke-width="1.2"/><circle cx="22" cy="19" r="2" fill="#e8892b" stroke="#2b3a4a" stroke-width="1.2"/><circle cx="30" cy="10.5" r="2" fill="#e8892b" stroke="#2b3a4a" stroke-width="1.2"/><circle cx="22" cy="2" r="2" fill="#e8892b" stroke="#2b3a4a" stroke-width="1.2"/>',
    'update': '<polygon points="16,4 27,10 16,16 5,10" fill="#a9cdf0" stroke="#2b3a4a" stroke-width="1.3" stroke-linejoin="round" /><polygon points="5,10 16,16 16,28 5,22" fill="#4a90d9" stroke="#2b3a4a" stroke-width="1.3" stroke-linejoin="round" /><polygon points="16,16 27,10 27,22 16,28" fill="#2f6fb3" stroke="#2b3a4a" stroke-width="1.3" stroke-linejoin="round" /><line x1="19.6667" y1="6" x2="8.66667" y2="12" stroke="#2b3a4a" stroke-width="0.9" stroke-linecap="round" /><line x1="12.3333" y1="6" x2="23.3333" y2="12" stroke="#2b3a4a" stroke-width="0.9" stroke-linecap="round" /><line x1="23.3333" y1="8" x2="12.3333" y2="14" stroke="#2b3a4a" stroke-width="0.9" stroke-linecap="round" /><line x1="8.66667" y1="8" x2="19.6667" y2="14" stroke="#2b3a4a" stroke-width="0.9" stroke-linecap="round" /><line x1="8.66667" y1="12" x2="8.66667" y2="24" stroke="#2b3a4a" stroke-width="0.9" stroke-linecap="round" /><line x1="5" y1="14" x2="16" y2="20" stroke="#2b3a4a" stroke-width="0.9" stroke-linecap="round" /><line x1="12.3333" y1="14" x2="12.3333" y2="26" stroke="#2b3a4a" stroke-width="0.9" stroke-linecap="round" /><line x1="5" y1="18" x2="16" y2="24" stroke="#2b3a4a" stroke-width="0.9" stroke-linecap="round" /><line x1="19.6667" y1="14" x2="19.6667" y2="26" stroke="#2b3a4a" stroke-width="0.9" stroke-linecap="round" /><line x1="16" y1="20" x2="27" y2="14" stroke="#2b3a4a" stroke-width="0.9" stroke-linecap="round" /><line x1="23.3333" y1="12" x2="23.3333" y2="24" stroke="#2b3a4a" stroke-width="0.9" stroke-linecap="round" /><line x1="16" y1="24" x2="27" y2="18" stroke="#2b3a4a" stroke-width="0.9" stroke-linecap="round" /><circle cx="24" cy="24" r="6.5" fill="#2f6fb3" stroke="#ffffff" stroke-width="1.2"/><path d="M20.6,24 a3.4,3.4 0 1 1 1.2,2.6" fill="none" stroke="#ffffff" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" /><path d="M19.6,26.6 l2.4,0.4 l0.2,-2.4" fill="none" stroke="#ffffff" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round" />',
    'check': '<polygon points="16,4 27,10 16,16 5,10" fill="#a9cdf0" stroke="#2b3a4a" stroke-width="1.3" stroke-linejoin="round" /><polygon points="5,10 16,16 16,28 5,22" fill="#4a90d9" stroke="#2b3a4a" stroke-width="1.3" stroke-linejoin="round" /><polygon points="16,16 27,10 27,22 16,28" fill="#2f6fb3" stroke="#2b3a4a" stroke-width="1.3" stroke-linejoin="round" /><circle cx="23" cy="23" r="7.5" fill="#3fa66b" stroke="#ffffff" stroke-width="1.2"/><path d="M19.2,23.2 L22.2,26.2 L27.2,20.2" fill="none" stroke="#ffffff" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" />',
    'task_layers': '<rect x="4" y="5" width="24" height="22" rx="0" fill="#ffffff" stroke="#2b3a4a" stroke-width="1.3"/><rect x="4" y="19" width="24" height="8" rx="0" fill="#bfe6e6" stroke="#2aa3a3" stroke-width="1.0"/><line x1="4" y1="23.5" x2="28" y2="23.5" stroke="#2aa3a3" stroke-width="1" stroke-linecap="round" /><line x1="4" y1="21" x2="28" y2="21" stroke="#2aa3a3" stroke-width="1" stroke-linecap="round" /><line x1="10" y1="19" x2="10" y2="27" stroke="#2aa3a3" stroke-width="1" stroke-linecap="round" /><line x1="16" y1="19" x2="16" y2="27" stroke="#2aa3a3" stroke-width="1" stroke-linecap="round" /><line x1="22" y1="19" x2="22" y2="27" stroke="#2aa3a3" stroke-width="1" stroke-linecap="round" /><line x1="4" y1="27" x2="28" y2="27" stroke="#e8892b" stroke-width="2.4" stroke-linecap="round" />',
    'history': '<path d="M8,9 A11,11 0 1 1 5.5,19" fill="none" stroke="#e8892b" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round" /><path d="M3.5,5 L8.2,9.6 L13.5,6" fill="none" stroke="#e8892b" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round" /><line x1="16" y1="10" x2="16" y2="17" stroke="#2b3a4a" stroke-width="2" stroke-linecap="round" /><line x1="16" y1="17" x2="21" y2="20" stroke="#2b3a4a" stroke-width="2" stroke-linecap="round" />',
    'revert': '<path d="M8,9 A11,11 0 1 1 5.5,19" fill="none" stroke="#e8892b" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round" /><path d="M3.5,5 L8.2,9.6 L13.5,6" fill="none" stroke="#e8892b" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round" /><line x1="16" y1="10" x2="16" y2="17" stroke="#2b3a4a" stroke-width="2" stroke-linecap="round" /><line x1="16" y1="17" x2="21" y2="20" stroke="#2b3a4a" stroke-width="2" stroke-linecap="round" />',
    'rename': '<rect x="3" y="9" width="26" height="14" rx="2" fill="#ffffff" stroke="#2b3a4a" stroke-width="1.3"/><text x="12" y="20" font-family="Arial, Helvetica, sans-serif" font-size="10" font-weight="bold" text-anchor="middle" fill="#2b3a4a">Ab</text><line x1="22" y1="6" x2="22" y2="26" stroke="#e8892b" stroke-width="2" stroke-linecap="round" /><line x1="20" y1="6" x2="24" y2="6" stroke="#e8892b" stroke-width="2" stroke-linecap="round" /><line x1="20" y1="26" x2="24" y2="26" stroke="#e8892b" stroke-width="2" stroke-linecap="round" />',
    'convert': '<g transform="translate(0,2) scale(0.72)"><polygon points="16,4 27,10 16,16 5,10" fill="#a9cdf0" stroke="#2b3a4a" stroke-width="1.3" stroke-linejoin="round" /><polygon points="5,10 16,16 16,28 5,22" fill="#4a90d9" stroke="#2b3a4a" stroke-width="1.3" stroke-linejoin="round" /><polygon points="16,16 27,10 27,22 16,28" fill="#2f6fb3" stroke="#2b3a4a" stroke-width="1.3" stroke-linejoin="round" /></g><line x1="17" y1="24" x2="29" y2="24" stroke="#3fa66b" stroke-width="2.4" stroke-linecap="round" /><path d="M25.4897,25.9177 L29,24 L25.4897,22.0823" fill="none" stroke="#3fa66b" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" /><text x="9" y="30" font-family="Arial, Helvetica, sans-serif" font-size="6.5" font-weight="bold" text-anchor="middle" fill="#2b3a4a">STEP</text>',
    'planar': '<polygon points="3,20 16,12 29,18 16,26" fill="#a9cdf0" stroke="#2b3a4a" stroke-width="1.3" stroke-linejoin="round" /><line x1="9.5" y1="16" x2="22.5" y2="22" stroke="#d9534f" stroke-width="1.6" stroke-linecap="round" stroke-dasharray="2.6 1.8"/><line x1="8" y1="9" x2="13" y2="13" stroke="#3fa66b" stroke-width="1.8" stroke-linecap="round" /><path d="M10.2426,12.5132 L13,13 L11.9198,10.4167" fill="none" stroke="#3fa66b" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" /><line x1="25" y1="8" x2="20" y2="12.5" stroke="#3fa66b" stroke-width="1.8" stroke-linecap="round" /><path d="M20.9284,9.85841 L20,12.5 L22.7245,11.854" fill="none" stroke="#3fa66b" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" />',
    'edges': '<polygon points="16,4 27,10 16,16 5,10" fill="#a9cdf0" stroke="#2b3a4a" stroke-width="1.3" stroke-linejoin="round" /><polygon points="5,10 16,16 16,28 5,22" fill="#4a90d9" stroke="#2b3a4a" stroke-width="1.3" stroke-linejoin="round" /><polygon points="16,16 27,10 27,22 16,28" fill="#2f6fb3" stroke="#2b3a4a" stroke-width="1.3" stroke-linejoin="round" /><line x1="19.6667" y1="6" x2="8.66667" y2="12" stroke="#2b3a4a" stroke-width="0.9" stroke-linecap="round" /><line x1="12.3333" y1="6" x2="23.3333" y2="12" stroke="#2b3a4a" stroke-width="0.9" stroke-linecap="round" /><line x1="23.3333" y1="8" x2="12.3333" y2="14" stroke="#2b3a4a" stroke-width="0.9" stroke-linecap="round" /><line x1="8.66667" y1="8" x2="19.6667" y2="14" stroke="#2b3a4a" stroke-width="0.9" stroke-linecap="round" /><line x1="8.66667" y1="12" x2="8.66667" y2="24" stroke="#2b3a4a" stroke-width="0.9" stroke-linecap="round" /><line x1="5" y1="14" x2="16" y2="20" stroke="#2b3a4a" stroke-width="0.9" stroke-linecap="round" /><line x1="12.3333" y1="14" x2="12.3333" y2="26" stroke="#2b3a4a" stroke-width="0.9" stroke-linecap="round" /><line x1="5" y1="18" x2="16" y2="24" stroke="#2b3a4a" stroke-width="0.9" stroke-linecap="round" /><line x1="19.6667" y1="14" x2="19.6667" y2="26" stroke="#2b3a4a" stroke-width="0.9" stroke-linecap="round" /><line x1="16" y1="20" x2="27" y2="14" stroke="#2b3a4a" stroke-width="0.9" stroke-linecap="round" /><line x1="23.3333" y1="12" x2="23.3333" y2="24" stroke="#2b3a4a" stroke-width="0.9" stroke-linecap="round" /><line x1="16" y1="24" x2="27" y2="18" stroke="#2b3a4a" stroke-width="0.9" stroke-linecap="round" />',
    'show_faces': '<polygon points="5,10 17,5 17,19 5,24" fill="#e8892b" stroke="#2b3a4a" stroke-width="1.3" stroke-linejoin="round" /><polygon points="13,14 27,9 27,23 13,28" fill="#ffd9a8" stroke="#2b3a4a" stroke-width="1.3" stroke-linejoin="round" stroke-dasharray="2.4 1.6"/>',
}

YENI = {
    # ---- proje / dosya
    "new": DOC + badge(24, 24, 6.5, GREEN, plus(24, 24)),
    "save_as": HEX["save"] + badge(24, 24, 6.5, ORANGE, path("M21,27 l0.9,-3 l4.2,-4.2 l2.1,2.1 l-4.2,4.2 Z", WHITE, WHITE, 0.6)),
    "geo_file": HEX["open"],
    "import": scaled(cube(), 9.5, 1, 0.7) + arrow((3, 24), (17, 24), GREEN, 2.6, 4.4) + line((21, 19), (21, 29), INK, 2),
    "backend": WINDOW + path("M8,15 l4,3.3 l-4,3.3", "none", BLUE_D, 2) + line((15, 22), (22, 22), BLUE_D, 2),
    "camera": path("M3,10 h6 l2,-3.5 h10 l2,3.5 h6 v16 h-26 Z", BLUE, INK, 1.3) + circle((16, 17.5), 5.6, WHITE, INK, 1.3)
              + circle((16, 17.5), 2.6, BLUE_D, INK, 0.8),
    "save_console": HEX["panel_console"] + badge(24, 24, 6.5, GREEN, line((24, 20.4), (24, 27), WHITE, 1.8)
                                                 + path("M21.2,24.6 L24,27.4 L26.8,24.6", "none", WHITE, 1.8)),
    "report_mesh": DOC + rect(10.5, 13, 11, 11, "#eaf3fc", BLUE_D, 1, 0)
                   + grid_face((10.5, 13), (21.5, 13), (21.5, 24), (10.5, 24), 3, BLUE_D, 0.9),
    "report_quality": DOC + rect(10, 19, 3, 6, GREEN, INK, 0.8, 0.5) + rect(14.5, 14, 3, 11, YELLOW, INK, 0.8, 0.5)
                      + rect(19, 16.5, 3, 8.5, RED, INK, 0.8, 0.5),
    # ---- görevler
    "mesh": poly(((2, 23), (12, 7), (30, 9), (20, 25)), BLUE_L) + grid_face((2, 23), (12, 7), (30, 9), (20, 25), 3, INK, 0.9)
            + "".join(line(lerp(lerp((2, 23), (12, 7), i / 3), lerp((20, 25), (30, 9), i / 3), j / 3),
                           lerp(lerp((2, 23), (12, 7), (i + 1) / 3), lerp((20, 25), (30, 9), (i + 1) / 3), (j + 1) / 3),
                           BLUE_D, 0.9) for i in range(3) for j in range(3)),
    "task_volume": hexagon(10.5, 10, 6.4, BLUE_L) + hexagon(10.5, 21.1, 6.4, BLUE) + hexagon(20.1, 15.55, 6.4, BLUE_D),
    "task_zones": cube(top=ORANGE, left=BLUE, right=GREEN),
    "boundary": cube(top=ORANGE, left=BLUE, right=GREEN),
    "task_periodic": poly(((16, 29), (5, 9), (27, 9)), BLUE_L) + line((16, 29), (5, 9), ORANGE, 3.2)
                     + line((16, 29), (27, 9), GREEN, 3.2) + path("M9,5.5 Q16,1.5 23,5.5", "none", INK, 1.6)
                     + path("M20.4,2.6 L23,5.5 L19.4,6.6", "none", INK, 1.6) + path("M11.6,2.6 L9,5.5 L12.6,6.6", "none", INK, 1.6),
    "flow": rect(4, 3.5, 24, 6.5, BLUE_L, INK, 1.3, 2) + rect(4, 12.8, 24, 6.5, BLUE, INK, 1.3, 2)
            + rect(4, 22, 24, 6.5, BLUE_D, INK, 1.3, 2) + line((16, 10), (16, 12.8), INK, 1.6) + line((16, 19.3), (16, 22), INK, 1.6),
    "update_to": scaled(HEX["edges"], 5, 0, 0.62) + arrow((24.5, 5), (24.5, 21), GREEN, 2.4, 4) + line((5, 27), (28, 27), INK, 2.2),
    # ---- seçim / görünüm
    "clear_sel": rect(4, 4, 19, 19, "#cfe3ff", "#1f5fbf", 1.6, 2, 'stroke-dasharray="3 2"') + badge(23.5, 23.5, 6.5, RED, cross(23.5, 23.5)),
    "back": arrow((27, 16), (6, 16), BLUE_D, 3.2, 7),
    "forward": arrow((5, 16), (26, 16), BLUE_D, 3.2, 7),
    "perspective": poly(((11, 6), (21, 6), (29, 27), (3, 27)), BLUE_L) + line((16, 6), (16, 27), INK, 1.1)
                   + line((8.2, 13.5), (23.8, 13.5), INK, 1.1) + line((5.6, 20.5), (26.4, 20.5), INK, 1.1),
    "axes": arrow((16, 19), (16, 4), "#1d4f8a", 2.4, 4) + arrow((16, 19), (28, 26), GREEN, 2.4, 4)
            + arrow((16, 19), (4, 26), RED, 2.4, 4) + circle((16, 19), 2.2, WHITE, INK, 1.2),
    "isolate": FRAME + scaled(HEX["show"], 5.6, 5.6, 0.65),
    "hide_face": poly(((3, 25), (10, 8), (29, 8), (22, 25)), GREY_L, GREY, 1.3, 'stroke-dasharray="2.4 1.6"') + line((6, 29), (26, 4), RED, 2.4),
    "isolate_face": FRAME + poly(((8, 22), (12.5, 10), (24, 10), (19.5, 22)), ORANGE),
    "wire": cube(top="#f6f8fb", left="#f6f8fb", right="#f6f8fb", w=1.5) + line(T, C, GREY, 1, 'stroke-dasharray="2 1.6"')
            + line(BL, C, GREY, 1, 'stroke-dasharray="2 1.6"') + line(BR, C, GREY, 1, 'stroke-dasharray="2 1.6"'),
    "transparent": rect(3, 3, 18, 18, BLUE_L) + f'<g opacity="0.62">{rect(11, 11, 18, 18, BLUE)}</g>' + rect(11, 11, 18, 18, "none"),
    "search": circle((13, 13), 8.5, "#eaf3fc", INK, 1.8) + line((19.5, 19.5), (28, 28), INK, 3.4),
    # ---- pencere / yardım
    "panel_left": rect(3, 5, 26, 22, WHITE) + rect(3, 5, 9.5, 22, BLUE_L) + "".join(line((5.5, y), (10, y), BLUE_D, 1.4) for y in (10, 14, 18)),
    "reset_layout": rect(3, 5, 26, 22, WHITE) + rect(3, 5, 9.5, 22, GREY_L)
                    + badge(23, 22, 6.8, BLUE_D, path("M19.6,22 a3.4,3.4 0 1 1 1.2,2.6", "none", WHITE, 1.6)
                            + path("M18.6,24.2 L20.8,24.8 L21.4,22.6", "none", WHITE, 1.4)),
    "settings": "".join(line((16 + 8.5 * math.cos(k * math.pi / 4), 16 + 8.5 * math.sin(k * math.pi / 4)),
                             (16 + 12.2 * math.cos(k * math.pi / 4), 16 + 12.2 * math.sin(k * math.pi / 4)), INK, 5.2)
                        for k in range(8))
                + "".join(line((16 + 8.5 * math.cos(k * math.pi / 4), 16 + 8.5 * math.sin(k * math.pi / 4)),
                               (16 + 12 * math.cos(k * math.pi / 4), 16 + 12 * math.sin(k * math.pi / 4)), GREY, 3)
                          for k in range(8))
                + circle((16, 16), 9, GREY_L, INK, 1.3) + circle((16, 16), 3.8, WHITE, INK, 1.3),
    "shortcuts": rect(2, 8, 28, 16, GREY_L, INK, 1.3, 2.5)
                 + "".join(rect(x, y, 3.4, 3, WHITE, INK, 0.8, 0.6) for y in (10.8, 15) for x in (5, 9.6, 14.2, 18.8, 23.4))
                 + rect(9, 19.3, 14, 2.6, WHITE, INK, 0.8, 0.6),
    "mouse": rect(9, 3, 14, 26, WHITE, INK, 1.5, 7) + path("M9,13 V10 a7,7 0 0 1 7,-7 V13 Z", BLUE, INK, 1.3) + line((9, 13), (23, 13), INK, 1.3),
    "about": circle((16, 16), 12, BLUE, BLUE_D, 1.4) + text(16, 22, "i", 17),
    "more": "".join(circle((x, 16), 2.6, GREY, INK, 1) for x in (7, 16, 25)),
    "fault": path("M16,3.5 L30,28 H2 Z", YELLOW, INK, 1.4) + line((16, 12), (16, 20), INK, 2.4) + circle((16, 24), 1.3, INK, INK, 0.5),
}

ICONS = dict(HEX)
ICONS.update(YENI)


def svg(body):
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" viewBox="0 0 32 32">{body}</svg>\n'


def write(root=None):
    root = root or os.path.join(os.path.dirname(os.path.abspath(__file__)), "renkli")
    os.makedirs(root, exist_ok=True)
    for name in sorted(ICONS):
        with open(os.path.join(root, name + ".svg"), "w", encoding="utf-8", newline="\n") as f:
            f.write(svg(ICONS[name]))
    return len(ICONS)


if __name__ == "__main__":
    print(write(), "simge")
