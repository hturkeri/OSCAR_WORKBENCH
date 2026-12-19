"""Small hand-drawn SVG icon set (24x24) - no third party artwork."""
from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QByteArray, Qt, QSize
from PySide6.QtGui import QIcon, QPixmap, QPainter
from PySide6.QtSvg import QSvgRenderer

B, G, O, R, K, P, Y, C = ("#2f6db5", "#3a9a4a", "#e08a1e", "#c8402e", "#555555",
                          "#7a4fb0", "#e6b800", "#1c9aa8")

_S = {
    "open": f'<path d="M2 6h7l2 2h11v12H2z" fill="{Y}" stroke="#a07a00"/><path d="M2 10h20l-2 10H2z" fill="#ffd54a" stroke="#a07a00"/>',
    "save": f'<rect x="3" y="3" width="18" height="18" rx="2" fill="{B}"/><rect x="7" y="3" width="10" height="6" fill="#fff"/><rect x="6" y="13" width="12" height="8" fill="#dde8f5"/>',
    "new": f'<path d="M5 2h10l4 4v16H5z" fill="#fff" stroke="{K}"/><path d="M15 2v4h4" fill="none" stroke="{K}"/><path d="M12 10v8M8 14h8" stroke="{G}" stroke-width="2"/>',
    "mesh": f'<rect x="3" y="3" width="18" height="18" fill="#e9f1fb" stroke="{B}"/><path d="M3 9h18M3 15h18M9 3v18M15 3v18M3 3l18 18" stroke="{B}" stroke-width="1"/>',
    "import": f'<rect x="7" y="7" width="14" height="14" fill="#e9f1fb" stroke="{B}"/><path d="M7 12h14M12 7v14" stroke="{B}"/><path d="M2 2l8 8M10 4v6H4" stroke="{G}" stroke-width="2" fill="none"/>',
    "check": f'<circle cx="12" cy="12" r="9" fill="{G}"/><path d="M7 12l3 3 7-7" stroke="#fff" stroke-width="2.4" fill="none"/>',
    "quality": f'<rect x="3" y="14" width="4" height="7" fill="{G}"/><rect x="10" y="9" width="4" height="12" fill="{O}"/><rect x="17" y="4" width="4" height="17" fill="{R}"/>',
    "info": f'<circle cx="12" cy="12" r="9" fill="{B}"/><rect x="11" y="10" width="2" height="8" fill="#fff"/><circle cx="12" cy="7" r="1.4" fill="#fff"/>',
    "scale": f'<rect x="3" y="11" width="10" height="10" fill="none" stroke="{K}" stroke-dasharray="2 1"/><rect x="3" y="3" width="18" height="18" fill="none" stroke="{B}" stroke-width="1.6"/><path d="M13 11l6-6M15 5h4v4" stroke="{O}" stroke-width="1.8" fill="none"/>',
    "display": f'<rect x="2" y="4" width="20" height="13" rx="1" fill="#dfe9f6" stroke="{K}"/><path d="M8 21h8M12 17v4" stroke="{K}" stroke-width="1.6"/><path d="M5 14l4-5 3 3 3-4 4 6z" fill="{B}"/>',
    "general": f'<circle cx="12" cy="12" r="4" fill="none" stroke="{K}" stroke-width="2"/><path d="M12 2v4M12 18v4M2 12h4M18 12h4M5 5l3 3M16 16l3 3M5 19l3-3M16 8l3-3" stroke="{K}" stroke-width="2"/>',
    "models": f'<path d="M3 17c3-8 6 4 9-4s6 4 9-2" stroke="{B}" stroke-width="2.2" fill="none"/><path d="M3 21c3-6 6 2 9-2s6 2 9 0" stroke="{C}" stroke-width="1.6" fill="none"/>',
    "energy": f'<path d="M13 2L5 14h6l-2 8 9-13h-6z" fill="{O}" stroke="#a65d00"/>',
    "viscous": f'<path d="M2 7c4-4 6 4 10 0s6 4 10 0M2 12c4-4 6 4 10 0s6 4 10 0M2 17c4-4 6 4 10 0s6 4 10 0" stroke="{B}" stroke-width="1.8" fill="none"/>',
    "materials": f'<path d="M12 2l9 5v10l-9 5-9-5V7z" fill="#cfe0f5" stroke="{B}"/><path d="M12 12l9-5M12 12v10M12 12L3 7" stroke="{B}"/>',
    "cellzone": f'<path d="M3 5l9-3 9 3v14l-9 3-9-3z" fill="#d5ecd8" stroke="{G}"/><path d="M3 5l9 3 9-3M12 8v14" stroke="{G}" fill="none"/>',
    "boundary": f'<rect x="4" y="4" width="16" height="16" fill="#fff" stroke="{K}"/><path d="M4 4v16" stroke="{B}" stroke-width="3"/><path d="M20 4v16" stroke="{R}" stroke-width="3"/><path d="M4 20h16" stroke="{K}" stroke-width="3"/>',
    "inlet": f'<path d="M2 12h12M10 7l5 5-5 5" stroke="{B}" stroke-width="2.4" fill="none"/><rect x="17" y="3" width="4" height="18" fill="{B}"/>',
    "outlet": f'<rect x="3" y="3" width="4" height="18" fill="{R}"/><path d="M9 12h12M17 7l5 5-5 5" stroke="{R}" stroke-width="2.4" fill="none"/>',
    "wall": f'<rect x="3" y="15" width="18" height="6" fill="#999"/><path d="M5 15l3-4M10 15l3-4M15 15l3-4M20 15l2-3" stroke="{K}"/>',
    "symmetry": f'<path d="M12 2v20" stroke="{P}" stroke-width="2" stroke-dasharray="3 2"/><path d="M4 8l5 4-5 4zM20 8l-5 4 5 4z" fill="{P}"/>',
    "methods": f'<path d="M4 20V4M4 20h16" stroke="{K}" stroke-width="1.6"/><path d="M6 17l4-6 4 3 5-9" stroke="{B}" stroke-width="2" fill="none"/>',
    "controls": f'<path d="M6 3v18M12 3v18M18 3v18" stroke="{K}" stroke-width="1.4"/><rect x="3" y="12" width="6" height="3" fill="{O}"/><rect x="9" y="6" width="6" height="3" fill="{O}"/><rect x="15" y="15" width="6" height="3" fill="{O}"/>',
    "monitor": f'<rect x="2" y="3" width="20" height="16" fill="#fff" stroke="{K}"/><path d="M4 7l4 5 4-2 4 5 4-1" stroke="{R}" stroke-width="1.6" fill="none"/><path d="M4 9l4 3 4 1 4 3 4 1" stroke="{G}" stroke-width="1.6" fill="none"/>',
    "report": f'<path d="M5 2h10l4 4v16H5z" fill="#fff" stroke="{K}"/><path d="M8 10h8M8 14h8M8 18h5" stroke="{B}" stroke-width="1.6"/>',
    "init": f'<circle cx="12" cy="12" r="9" fill="#e3f2e5" stroke="{G}" stroke-width="1.6"/><path d="M12 6v6l4 3" stroke="{G}" stroke-width="2" fill="none"/>',
    "patch": f'<rect x="3" y="3" width="18" height="18" fill="#fff" stroke="{K}"/><rect x="8" y="8" width="9" height="9" fill="{R}" opacity="0.8"/>',
    "run": f'<circle cx="12" cy="12" r="10" fill="{G}"/><path d="M9 7l8 5-8 5z" fill="#fff"/>',
    "stop": f'<circle cx="12" cy="12" r="10" fill="{R}"/><rect x="8" y="8" width="8" height="8" fill="#fff"/>',
    "calc": f'<rect x="4" y="2" width="16" height="20" rx="2" fill="#dde8f5" stroke="{B}"/><rect x="7" y="5" width="10" height="4" fill="#fff"/><path d="M8 13h2M14 13h2M8 17h2M14 17h2" stroke="{B}" stroke-width="2"/>',
    "contour": f'<rect x="2" y="2" width="20" height="20" fill="#2952c8"/><circle cx="14" cy="10" r="9" fill="#20b0e0"/><circle cx="14" cy="10" r="6.5" fill="#4cd06a"/><circle cx="14" cy="10" r="4" fill="#f2e14c"/><circle cx="14" cy="10" r="1.8" fill="#e23b2b"/>',
    "vector": f'<path d="M3 18l6-4M8 12l6-4M13 18l6-4M3 9l6-4M16 8l5-4" stroke="{B}" stroke-width="1.8"/><path d="M9 14l-2.5-.2 1.4-2zM14 8l-2.5-.2 1.4-2zM19 14l-2.5-.2 1.4-2zM9 5l-2.5-.2 1.4-2zM21 4l-2.5 0 1.2-2.2z" fill="{B}"/>',
    "pathline": f'<path d="M2 18c5 0 5-12 10-12s5 12 10 12" stroke="{O}" stroke-width="2" fill="none"/><path d="M2 21c5 0 5-9 10-9s5 9 10 9" stroke="{R}" stroke-width="1.6" fill="none"/><path d="M2 15c5 0 5-14 10-14s5 14 10 14" stroke="{G}" stroke-width="1.4" fill="none"/>',
    "xyplot": f'<path d="M3 21V3M3 21h18" stroke="{K}" stroke-width="1.6"/><circle cx="7" cy="16" r="1.6" fill="{R}"/><circle cx="11" cy="11" r="1.6" fill="{R}"/><circle cx="15" cy="12" r="1.6" fill="{R}"/><circle cx="19" cy="6" r="1.6" fill="{R}"/><path d="M7 16l4-5 4 1 4-6" stroke="{B}" fill="none"/>',
    "residual": f'<path d="M3 21V3M3 21h18" stroke="{K}" stroke-width="1.6"/><path d="M4 5c3 2 4 8 8 9s5 4 9 5" stroke="{R}" stroke-width="1.8" fill="none"/><path d="M4 8c3 1 4 6 8 7s5 3 9 3" stroke="{G}" stroke-width="1.6" fill="none"/>',
    "surface": f'<path d="M2 16l8-8h12l-8 8z" fill="#cfe0f5" stroke="{B}"/><path d="M6 12l4 4" stroke="{B}"/>',
    "plane": f'<path d="M2 17l6-10h14l-6 10z" fill="#ffe3b8" stroke="{O}"/>',
    "line": f'<path d="M3 20L21 4" stroke="{R}" stroke-width="2.2"/><circle cx="3" cy="20" r="2" fill="{R}"/><circle cx="21" cy="4" r="2" fill="{R}"/>',
    "flux": f'<path d="M2 8h14M12 4l4 4-4 4M22 16H8M12 12l-4 4 4 4" stroke="{B}" stroke-width="2" fill="none"/>',
    "force": f'<path d="M4 20L18 6M12 6h6v6" stroke="{R}" stroke-width="2.4" fill="none"/>',
    "integral": f'<path d="M15 3c-3 0-3 2-4 8s-1 10-4 10" stroke="{K}" stroke-width="2" fill="none"/><path d="M14 13h7" stroke="{B}" stroke-width="2"/>',
    "paraview": f'<rect x="2" y="2" width="20" height="20" rx="3" fill="#4a5f8c"/><path d="M7 17V7h5a3 3 0 010 6H7" stroke="#fff" stroke-width="2.2" fill="none"/>',
    "export": f'<path d="M5 2h10l4 4v16H5z" fill="#fff" stroke="{K}"/><path d="M9 14h9M15 11l3 3-3 3" stroke="{G}" stroke-width="2" fill="none"/>',
    "picture": f'<rect x="2" y="4" width="20" height="16" fill="#e8f3ff" stroke="{K}"/><circle cx="8" cy="9" r="2" fill="{Y}"/><path d="M3 19l6-6 4 4 3-3 5 5z" fill="{G}"/>',
    "fit": f'<path d="M3 8V3h5M16 3h5v5M21 16v5h-5M8 21H3v-5" stroke="{K}" stroke-width="2" fill="none"/><rect x="8" y="8" width="8" height="8" fill="{B}"/>',
    "iso": f'<path d="M12 2l9 5v10l-9 5-9-5V7z" fill="#e9f1fb" stroke="{K}"/><path d="M12 12l9-5M12 12v10M12 12L3 7" stroke="{K}"/>',
    "rotate": f'<path d="M19 12a7 7 0 11-3-5.7" stroke="{K}" stroke-width="2" fill="none"/><path d="M18 2v5h-5" stroke="{K}" stroke-width="2" fill="none"/>',
    "pan": f'<path d="M12 2v20M2 12h20" stroke="{K}" stroke-width="1.8"/><path d="M12 2l-3 3h6zM12 22l-3-3h6zM2 12l3-3v6zM22 12l-3-3v6z" fill="{K}"/>',
    "zoom": f'<circle cx="10" cy="10" r="6.5" fill="#fff" stroke="{K}" stroke-width="2"/><path d="M15 15l6 6" stroke="{K}" stroke-width="3"/><path d="M7 10h6M10 7v6" stroke="{B}" stroke-width="1.8"/>',
    "probe": f'<path d="M3 21l7-7" stroke="{K}" stroke-width="2"/><circle cx="14" cy="10" r="6" fill="#fff" stroke="{R}" stroke-width="2"/><circle cx="14" cy="10" r="2" fill="{R}"/>',
    "light": f'<circle cx="12" cy="10" r="6" fill="{Y}" stroke="#a07a00"/><rect x="9" y="16" width="6" height="5" fill="{K}"/>',
    "edges": f'<rect x="3" y="3" width="18" height="18" fill="#fff" stroke="{K}"/><path d="M3 12h18M12 3v18" stroke="{K}"/>',
    "axes": f'<path d="M5 19V4M5 19h15M5 19l-3 3" stroke="{K}" stroke-width="1"/><path d="M5 19h14" stroke="{R}" stroke-width="2.4"/><path d="M5 19V5" stroke="{G}" stroke-width="2.4"/><path d="M5 19l-3 3" stroke="{B}" stroke-width="2.4"/>',
    "help": f'<circle cx="12" cy="12" r="10" fill="{B}"/><path d="M9 9a3 3 0 116 0c0 2-3 2-3 5" stroke="#fff" stroke-width="2.2" fill="none"/><circle cx="12" cy="18" r="1.3" fill="#fff"/>',
    "clear": f'<path d="M4 20h16" stroke="{K}" stroke-width="2"/><path d="M8 17l9-12 3 2-9 12z" fill="{O}" stroke="#a65d00"/>',
    "folder": f'<path d="M2 6h7l2 2h11v12H2z" fill="{Y}" stroke="#a07a00"/>',
    "settings": f'<circle cx="12" cy="12" r="3.2" fill="none" stroke="{K}" stroke-width="2"/><path d="M12 2l2 3 3.5-.8.8 3.5 3 2-2 3 2 3-3 2-.8 3.5-3.5-.8-2 3-2-3-3.5.8-.8-3.5-3-2 2-3-2-3 3-2 .8-3.5 3.5.8z" fill="none" stroke="{K}" stroke-width="1.4"/>',
    "files": f'<path d="M8 2h9l4 4v12H8z" fill="#fff" stroke="{K}"/><path d="M4 6h3v16h12v-3" stroke="{K}" fill="none"/><path d="M11 9h7M11 12h7M11 15h5" stroke="{B}"/>',
    "parallel": f'<rect x="3" y="4" width="8" height="7" fill="#dde8f5" stroke="{B}"/><rect x="13" y="4" width="8" height="7" fill="#dde8f5" stroke="{B}"/><rect x="3" y="13" width="8" height="7" fill="#dde8f5" stroke="{B}"/><rect x="13" y="13" width="8" height="7" fill="#dde8f5" stroke="{B}"/>',
    "gravity": f'<circle cx="12" cy="7" r="4" fill="{K}"/><path d="M12 12v9M8 17l4 4 4-4" stroke="{B}" stroke-width="2" fill="none"/>',
    "box": f'<path d="M3 7l9-4 9 4v10l-9 4-9-4z" fill="#e9f1fb" stroke="{B}"/><path d="M3 7l9 4 9-4M12 11v10" stroke="{B}" fill="none"/>',
    "transform": f'<rect x="3" y="9" width="9" height="9" fill="none" stroke="{K}" stroke-dasharray="2 1"/><rect x="11" y="4" width="9" height="9" fill="#dde8f5" stroke="{B}"/><path d="M7 9l5-4" stroke="{O}" stroke-width="1.6"/>',
    "refresh": f'<path d="M20 12a8 8 0 11-2.3-5.7" stroke="{G}" stroke-width="2.2" fill="none"/><path d="M19 3v4h-4" stroke="{G}" stroke-width="2.2" fill="none"/>',
    "flame": f'<path d="M12 2c1 4 6 6 6 12a6 6 0 01-12 0c0-3 2-5 3-7 0 2 1 3 2 3 0-3-1-5 1-8z" fill="{O}" stroke="#a65d00"/><path d="M12 13c1 2 3 3 3 5a3 3 0 01-6 0c0-2 2-3 3-5z" fill="{Y}"/>',
    "spray": f'<rect x="9" y="2" width="6" height="6" rx="1" fill="{K}"/><path d="M12 8l-7 14M12 8l7 14M12 8v14M12 8l-3.5 14M12 8l3.5 14" stroke="{B}" stroke-width="1" stroke-dasharray="1.5 1.5"/>',
    "table": f'<rect x="3" y="3" width="18" height="18" fill="#fff" stroke="{K}"/><path d="M3 9h18M3 15h18M9 3v18M15 3v18" stroke="{K}"/><rect x="9" y="9" width="6" height="6" fill="{O}"/>',
}


# MiHAD simge paketi (assets/mihad_icons/<tema>/<ad>.svg, 24x24). Eşleşen adlar paketten, diğerleri _S'den çizilir.
PACK_THEME = "light"
_PACK_MAP = {"open": "open", "save": "save", "new": "new", "mesh": "mesh", "import": "import",
             "materials": "materials", "boundary": "boundary", "contour": "contour", "rotate": "rotate",
             "settings": "settings", "stop": "stop", "run": "play", "residual": "residuals", "export": "export",
             "iso": "geometry", "plane": "section", "energy": "heat", "viscous": "flow"}


def _assets():
    from pathlib import Path
    return Path(__file__).resolve().parents[1] / "assets"


def _pack_svg(name: str) -> str | None:
    pack = _PACK_MAP.get(name)
    if not pack:
        return None
    f = _assets() / "mihad_icons" / PACK_THEME / f"{pack}.svg"
    try:
        return f.read_text(encoding="utf-8")
    except OSError:
        return None


@lru_cache(maxsize=256)
def icon(name: str, size: int = 24) -> QIcon:
    svg = _pack_svg(name)
    if svg is None:
        body = _S.get(name)
        if body is None:
            body = f'<rect x="3" y="3" width="18" height="18" rx="3" fill="{K}"/>'
        svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="{size}" height="{size}">{body}</svg>'
    renderer = QSvgRenderer(QByteArray(svg.encode()))
    ico = QIcon()
    for s in (16, 24, 32, 48):
        pm = QPixmap(QSize(s, s))
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        renderer.render(p)
        p.end()
        ico.addPixmap(pm)
    return ico


APP_ID = "MiHAD.OSCAR"


def apply_taskbar(widget) -> None:
    """Görev çubuğunda OSCAR logosu: Windows 11 pencere ikonunu değil pencerenin özelliklerini kullanır."""
    from .taskbar_identity import apply_to_window, python_command
    gui = _assets().parents[1]
    apply_to_window(widget, APP_ID, str(_assets() / "oscar_mihad.ico"), "MiHAD CFD",
                    python_command(str(gui / "run_foamstudio.py")))


def app_icon() -> QIcon:
    """OSCAR logosu: MiHAD logosu + turuncu çözücü rozeti (assets/oscar_<boyut>.png)."""
    ico = QIcon()
    for s in (16, 20, 24, 32, 40, 48, 64, 128, 256):
        f = _assets() / f"oscar_{s}.png"
        if f.is_file():
            ico.addFile(str(f), QSize(s, s))
    if not ico.isNull():
        return ico
    from pathlib import Path
    svg = (Path(__file__).resolve().parents[1] / "assets" / "oscar-symbol.svg").read_text(encoding="utf-8")
    renderer = QSvgRenderer(QByteArray(svg.encode()))
    ico = QIcon()
    for s in (16, 24, 32, 48, 64, 128, 256):
        pm = QPixmap(QSize(s, s))
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        renderer.render(p)
        p.end()
        ico.addPixmap(pm)
    return ico
