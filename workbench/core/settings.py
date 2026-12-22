"""Araç yolları ve genel seçenekler (QSettings yerine json)."""
from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

_DL = str(Path.home() / "Downloads")   # eski (depo öncesi) dış konumlar; yalnız gömülü klasör yoksa

#: Workbench'in içine kopyalanan bileşen klasörleri: <uygulama kökü>/bilesenler/<ad>
BUNDLED = {"persistcad_dir": "persistcad", "mesher_dir": "polymesher", "solver_dir": "oscar",
           "swirler_dir": "swirler", "mitcad_dir": "mitcad",
           "oscar_private_dir": "oscar_private"}
#: Eski sürümlerin varsayılan (Workbench dışı) konumları; settings.json'da bunlar ya da boş değer varsa ve gömülü
#: klasör mevcutsa gömülü klasöre geçilir (kullanıcının bilerek seçtiği başka yollara dokunulmaz). Herhangi bir
#: kullanıcı adı / sürücü harfi eşleşir; karşılaştırma '/' ile ve büyük/küçük harfe duyarsız.
_LEGACY = {
    "persistcad_dir": (r"[a-z]:/users/[^/]+/downloads/designloop/components/persistcad",),
    "mesher_dir": (r"[a-z]:/users/[^/]+/downloads/claude_mesher_bl",),
    "solver_dir": (r"[a-z]:/users/[^/]+/downloads/designloop/components/solver",),
    "swirler_dir": (r"[a-z]:/users/[^/]+/downloads/designloop/components/cad",),
    "mesher_python": (r"[a-z]:/users/[^/]+/downloads/claude_mesher_bl/\.venv/scripts/pythonw?\.exe",),
}
_LEGACY_DEFAULT = {"persistcad_dir": _DL + r"\designLoop\components\persistcad",
                   "mesher_dir": _DL + r"\Claude_Mesher_BL",
                   "solver_dir": _DL + r"\designLoop\components\solver",
                   "swirler_dir": _DL + r"\designLoop\components\cad"}


def app_root() -> Path:
    """Uygulama kökü = run_workbench.py'nin klasörü (MTAGWB_APP_ROOT ortam değişkeni geçersiz kılar)."""
    env = os.environ.get("MTAGWB_APP_ROOT")
    if env:
        return Path(env)
    return Path(__file__).resolve().parents[2]


def bundled_dir(name: str) -> Path:
    """Gömülü bileşen klasörü (persistcad_dir | mesher_dir | solver_dir ya da doğrudan 'persistcad' vb.)."""
    return app_root() / "bilesenler" / BUNDLED.get(name, name)


def active_solver_dir() -> Path:
    """Etkin tek CFD çözücüsünün (MiHAD Corrected) klasörü. `solver_dir` ayarı emekli MiHAD CFD'yi (bilesenler/oscar)
    gösterir ve yalnız eski projelerin hücrelerinde kullanılır."""
    d = bundled_dir("mihad_corrected")
    return d if d.is_dir() else bundled_dir("oscar") / "mihad_corrected"


def is_legacy_default(name: str, value) -> bool:
    """Değer eski varsayılan dış yol mu (ya da boş mu)?"""
    v = str(value or "").strip()
    if not v:
        return True
    n = v.replace("\\", "/").rstrip("/").casefold()
    if any(re.fullmatch(pat, n) for pat in _LEGACY.get(name, ())):
        return True
    # taşınmış Workbench: eski konumdaki gömülü klasör yolu artık yoksa varsayılana dön
    sub = BUNDLED.get(name)
    return bool(sub) and n.endswith("/bilesenler/" + sub) and not os.path.isdir(v)


def default_tool_dir(name: str) -> str:
    """Varsayılan bileşen klasörü: gömülü klasör varsa o, yoksa eski dış konum."""
    b = bundled_dir(name)
    return str(b) if b.is_dir() else _LEGACY_DEFAULT.get(name, "")


def resolve_tool_dir(name: str, value) -> str:
    """Kayıtlı değer boş/eski varsayılansa ve gömülü klasör varsa gömülü klasör; değilse değer olduğu gibi."""
    if name in BUNDLED and is_legacy_default(name, value):
        b = bundled_dir(name)
        if b.is_dir():
            return str(b)
        return str(value or "") or _LEGACY_DEFAULT.get(name, "")
    return str(value or "")


def default_config_path() -> Path:
    """Windows: %APPDATA%/MTAGWorkbench/settings.json; diğer: ~/.config/MTAGWorkbench/settings.json."""
    env = os.environ.get("MTAGWB_SETTINGS")
    if env:
        return Path(env)
    if sys.platform.startswith("win"):
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "MTAGWorkbench" / "settings.json"


@dataclass
class WorkbenchSettings:
    """Bileşen araçlarının konumları ve çalışma seçenekleri (SPEC §1 varsayılanları)."""

    persistcad_dir: str = field(default_factory=lambda: default_tool_dir("persistcad_dir"))
    mesher_dir: str = field(default_factory=lambda: default_tool_dir("mesher_dir"))
    solver_dir: str = field(default_factory=lambda: default_tool_dir("solver_dir"))
    swirler_dir: str = field(default_factory=lambda: default_tool_dir("swirler_dir"))   # Swirler Designer (Tasarım Araçları)
    mitcad_dir: str = field(default_factory=lambda: default_tool_dir("mitcad_dir"))     # MitCad (Geometri, ikinci CAD)
    oscar_private_dir: str = field(default_factory=lambda: default_tool_dir("oscar_private_dir"))   # OSCAR Private (bin/oscar_private[.exe])
    mesher_python: str = ""      # boş: Workbench ortamı (PyQt5+vtk varsa) > <mesher_dir>\.venv > Downloads\Claude_Mesher_BL\.venv
    solver_python: str = "python"
    swirler_python: str = ""     # boş: Workbench ortamı (OCP varsa) > <swirler_dir>\.venv > PATH'teki python
    foam_root: str = ""          # boş: <solver_dir>\openfoam
    paraview_exe: str = ""       # boş: PATH'teki paraview
    nprocs: int = 1
    keep_dp_files: bool = True
    extra: dict = field(default_factory=dict)   # motorlara özgü ek seçenekler

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "WorkbenchSettings":
        names = {f.name for f in fields(cls)}
        s = cls(**{k: v for k, v in d.items() if k in names})
        s.nprocs = int(s.nprocs)
        s.keep_dp_files = bool(s.keep_dp_files)
        s.migrate()
        return s

    def migrate(self) -> bool:
        """Eski varsayılan dış yolları gömülü bileşen klasörlerine çevir (değişiklik olduysa True)."""
        changed = False
        for name in BUNDLED:
            old = getattr(self, name)
            new = resolve_tool_dir(name, old)
            if new != old:
                setattr(self, name, new)
                changed = True
        if self.mesher_python and is_legacy_default("mesher_python", self.mesher_python):
            self.mesher_python = ""          # otomatik seçim aynı .venv'i yedek olarak zaten dener
            changed = True
        return changed

    def save(self, path: str | os.PathLike | None = None) -> Path:
        p = Path(path) if path else default_config_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(self.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
        return p

    @classmethod
    def load(cls, path: str | os.PathLike | None = None) -> "WorkbenchSettings":
        """Dosya yoksa/bozuksa varsayılanlar."""
        p = Path(path) if path else default_config_path()
        try:
            return cls.from_dict(json.loads(p.read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError):
            return cls()
