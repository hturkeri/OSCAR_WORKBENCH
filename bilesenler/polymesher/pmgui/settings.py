"""Per-user settings (window layout, viewer preferences); independent of the project files.

Location: QSettings with the product's organisation / application names (Windows: registry
HKEY_CURRENT_USER\\Software\\polyMesher\\polyMesher, Linux: ~/.config/polyMesher/polyMesher.conf).
The environment variable POLYMESHER_SETTINGS_DIR redirects them to <dir>/polyMesher.ini, so that tests (or a
portable installation) neither read nor change the user's settings."""
import os
from dataclasses import asdict, dataclass, fields

from PyQt5 import QtCore

from .theme import TOKENS

ORG = "polyMesher"
APP = "polyMesher"
ENV_DIR = "POLYMESHER_SETTINGS_DIR"


def settings():
    d = os.environ.get(ENV_DIR, "").strip()
    if d:
        os.makedirs(d, exist_ok=True)
        return QtCore.QSettings(os.path.join(d, "polyMesher.ini"), QtCore.QSettings.IniFormat)
    return QtCore.QSettings(ORG, APP)


BG_STYLES = (  # key, label
    ("vertical", "Üst-alt gradyan (Top-Bottom)"),
    ("horizontal", "Sol-sağ gradyan (Left-Right)"),
    ("diagonal", "Çapraz gradyan (Diagonal)"),
    ("uniform", "Düz renk (Uniform)"),
)
COLOR_SCHEMES = (("zone", "Bölgeye göre (zone)"), ("type", "Sınır türüne göre (Classic)"))
PROJECTIONS = (("perspective", "Perspektif"), ("parallel", "Ortografik (paralel)"))


BIG_MESH_FACES = 2_000_000
MAX_DRAW_FACES = 1_500_000


@dataclass
class ViewerPrefs:
    bg_style: str = "vertical"
    bg1: str = TOKENS.colors.viewer_top  # top / left / top-left colour
    bg2: str = TOKENS.colors.viewer_bottom
    foreground: str = TOKENS.colors.foreground
    wall: str = TOKENS.colors.wall
    edge: str = TOKENS.colors.edge
    surface: str = TOKENS.colors.cut_surface
    edge_width: float = 1.0
    projection: str = "perspective"
    axes: bool = True
    color_scheme: str = "zone"
    # very large volume meshes (see polymesher_gui.PolyMeshData / Viewer.set_polys); meshes below big_mesh_faces are
    # loaded and drawn exactly as before
    big_mesh_faces: int = BIG_MESH_FACES  # total faces from which: background load with progress, on-demand cut data
    max_draw_faces: int = MAX_DRAW_FACES  # big meshes: more drawn polygons than this -> decimated static display

    GROUP = "viewer"
    OLD_BG = ("#CCD3E3", "#FFFFFF")  # default background before the light-blue gradient

    @classmethod
    def load(cls, qs=None):
        qs = qs or settings()
        p = cls()
        qs.beginGroup(cls.GROUP)
        for f in fields(cls):
            if not qs.contains(f.name):
                continue
            raw = qs.value(f.name)
            default = getattr(p, f.name)
            try:
                if isinstance(default, bool):
                    val = raw if isinstance(raw, bool) else str(raw).lower() in ("1", "true", "yes", "on")
                elif isinstance(default, int):
                    val = int(float(raw))
                elif isinstance(default, float):
                    val = float(raw)
                else:
                    val = str(raw)
            except (TypeError, ValueError):
                continue
            setattr(p, f.name, val)
        qs.endGroup()
        if (p.bg1.upper(), p.bg2.upper()) == cls.OLD_BG:  # saved while this was the default: follow the new default
            p.bg1, p.bg2 = cls().bg1, cls().bg2
        p.sanitize()
        return p

    def save(self, qs=None):
        qs = qs or settings()
        qs.beginGroup(self.GROUP)
        for k, v in asdict(self).items():
            qs.setValue(k, v)
        qs.endGroup()
        qs.sync()

    def sanitize(self):
        if self.bg_style not in dict(BG_STYLES):
            self.bg_style = "vertical"
        if self.projection not in dict(PROJECTIONS):
            self.projection = "perspective"
        if self.color_scheme not in dict(COLOR_SCHEMES):
            self.color_scheme = "zone"
        self.edge_width = float(min(max(self.edge_width, 0.5), 5.0))
        self.big_mesh_faces = int(min(max(self.big_mesh_faces, 100_000), 1_000_000_000))
        self.max_draw_faces = int(min(max(self.max_draw_faces, 50_000), 1_000_000_000))
        return self
