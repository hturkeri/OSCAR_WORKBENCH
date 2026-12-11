"""foamstudio çekirdeğine (Qt'siz) erişim ve OpenFOAM/OSCAR çalışma zamanı tespiti.

foamstudio.config PySide6 içe aktardığı için kullanılmaz; aday kök listesi burada aynı kurallarla kurulur.
"""
from __future__ import annotations

import importlib
import os
import sys
import threading
from pathlib import Path

from .config import ServerConfig, read_site_json
from .errors import OscarMcpError

_lock = threading.Lock()
_inst_cache: dict = {}


def ensure_path(cfg: ServerConfig) -> None:
    g = str(cfg.gui_dir)
    if g not in sys.path:
        sys.path.insert(0, g)


def core(cfg: ServerConfig, name: str):
    """foamstudio.core.<name> modülünü yükle."""
    ensure_path(cfg)
    try:
        return importlib.import_module(f"foamstudio.core.{name}")
    except ImportError as exc:
        raise OscarMcpError(f"foamstudio.core.{name} yüklenemedi: {exc}. numpy kurulu mu?", code="config") from exc


def candidate_roots(cfg: ServerConfig) -> list[Path]:
    c: list[Path] = []
    if cfg.foam_root:
        c.append(cfg.foam_root)
    for k in ("OSCAR_MCP_FOAM_ROOT", "FOAMSTUDIO_FOAM_ROOT"):
        if os.environ.get(k):
            c.append(Path(os.environ[k]))
    for base in (cfg.gui_dir, cfg.gui_dir.parent):
        if (base / "openfoam" / "bin").is_dir() or (base / "openfoam" / "etc").is_dir():
            c.append(base / "openfoam")
        rt = base / "runtime" / "windows"
        if sys.platform == "win32" and rt.is_dir():
            c.append(rt)
    site = read_site_json(cfg.gui_dir)
    if site.get("foam_root"):
        c.append(Path(site["foam_root"]))
    for parent in (cfg.gui_dir, cfg.gui_dir.parent, cfg.gui_dir.parent.parent):
        try:
            for p in sorted(parent.iterdir()):
                if p.is_dir() and "openfoam" in p.name.lower():
                    c.append(p)
        except OSError:
            pass
    if sys.platform == "win32":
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


def installation(cfg: ServerConfig, required: bool = True, refresh: bool = False):
    """FoamInstallation (önbellekli). required=True iken bulunamazsa OscarMcpError."""
    with _lock:
        if not refresh and "inst" in _inst_cache:
            inst, tried = _inst_cache["inst"], _inst_cache["tried"]
        else:
            fe = core(cfg, "foamenv")
            inst, tried = None, []
            for root in candidate_roots(cfg):
                tried.append(str(root))
                try:
                    inst = fe.FoamInstallation.detect(root)
                    break
                except (FileNotFoundError, OSError):
                    continue
            _inst_cache.update(inst=inst, tried=tried)
    if inst is None and required:
        raise OscarMcpError("OSCAR/OpenFOAM çalışma zamanı bulunamadı. Denenen: " + "; ".join(tried or ["(yok)"])
                            + ". --foam-root ya da OSCAR_MCP_FOAM_ROOT ile verin.", code="no_runtime")
    return inst


def describe_installation(inst) -> dict | None:
    if inst is None:
        return None
    try:
        apps = inst.list_apps()
    except OSError:
        apps = []
    return {"root": str(inst.root), "bin_dir": str(inst.bin_dir), "version": inst.version, "api": inst.api,
            "wm_options": inst.wm_options, "windows_binaries": inst.windows_binaries, "mpi": inst.mpi,
            "parallel": inst.parallel_available, "fgm_solvers": inst.fgm_solvers(),
            "fgm_available": inst.fgm_available, "app_count": len(apps),
            "has": {a: (a in apps) for a in ("simpleFoam", "pimpleFoam", "buoyantSimpleFoam", "rhoSimpleFoam",
                                             "potentialFoam", "checkMesh", "decomposePar", "reconstructPar",
                                             "fluentMeshToFoam", "foamToVTK", "setFields", "renumberMesh",
                                             "transformPoints", "blockMesh", "postProcess")}}
