"""Persistent user settings and OpenFOAM auto-detection."""
from __future__ import annotations

import os
import sys
from pathlib import Path

from PySide6.QtCore import QSettings

from .core.foamenv import FoamInstallation


def app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


def read_site_config() -> dict:
    """site.json written by the Windows installer (OpenFOAM folder chosen at install)."""
    import json
    for p in (app_dir() / "site.json", app_dir().parent / "site.json"):
        try:
            if p.exists():
                return json.loads(p.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            pass
    return {}


class Settings:
    def __init__(self):
        self.q = QSettings("FoamStudio", "FoamStudio-v2106-Corrected")

    def get(self, key, default=None, typ=None):
        v = self.q.value(key, default)
        if typ is bool:
            return v in (True, "true", "1", 1)
        if typ is int:
            try:
                return int(v)
            except (TypeError, ValueError):
                return default
        return v

    def set(self, key, value):
        self.q.setValue(key, value)

    @property
    def recent(self) -> list[str]:
        v = self.q.value("recent", [])
        if isinstance(v, str):
            v = [v]
        return [p for p in (v or []) if p]

    def add_recent(self, path: str):
        r = [p for p in self.recent if p != path]
        r.insert(0, path)
        self.q.setValue("recent", r[:10])


def candidate_roots(settings: Settings | None = None) -> list[Path]:
    if sys.platform == "win32":
        return [app_dir().parent / "openfoam"]
    c: list[Path] = []
    env = os.environ.get("FOAMSTUDIO_FOAM_ROOT")
    if env:
        c.append(Path(env))
    if settings:
        s = settings.get("foam_root")
        if s:
            c.append(Path(s))
    base = app_dir()
    for runtime_base in (base, base.parent):
        if (runtime_base / "openfoam" / "bin").is_dir():
            c.append(runtime_base / "openfoam")
        project_runtime = runtime_base / "runtime" / "windows"
        if sys.platform == "win32" and project_runtime.is_dir():
            c.append(project_runtime)
    site = read_site_config()
    if site.get("foam_root"):
        c.append(Path(site["foam_root"]))
    for parent in (base, base.parent, base.parent.parent):
        try:
            for p in sorted(parent.iterdir()):
                if p.is_dir() and "openfoam" in p.name.lower():
                    c.append(p)
        except OSError:
            pass
    if sys.platform.startswith("win"):
        for pat in (r"C:\CFD", r"C:\OpenFOAM", "C:\\"):
            try:
                for p in Path(pat).iterdir():
                    if p.is_dir() and "openfoam" in p.name.lower():
                        c.append(p)
            except OSError:
                pass
    seen, out = set(), []
    for p in c:
        k = str(p).lower()
        if k not in seen:
            seen.add(k)
            out.append(p)
    return out


def autodetect(settings: Settings | None = None) -> FoamInstallation | None:
    for root in candidate_roots(settings):
        try:
            return FoamInstallation.detect(root)
        except (FileNotFoundError, OSError):
            continue
    return None
