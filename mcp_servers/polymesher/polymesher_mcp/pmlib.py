"""pmgui / mesher_cfg / mesher araçlarına izin listeli, Qt'siz erişim.

Kurallar (PLAN_MCP.md §0, §5 ortak sözleşme):
* `workbench.engines.mesher_cfg` paket yoluyla içe aktarılmaz (engines/__init__ -> base -> workbench.core.registry);
  dosya yolundan `pm_mcp_mesher_cfg` adıyla yüklenir.
* `pmgui` yalnız izin listesindeki Qt'siz modüllerle kullanılır; sonra sys.modules'ta Qt/VTK olmadığı doğrulanır.
* sys.path düzenlemesi yalnız burada yapılır (mesher_cfg.load_pmgui ile aynı kural: mesher_dir başa eklenir).
* Kütüphane çağrıları sırasında stdout stderr'e yönlendirilir (MCP stdio akışı bozulmasın).
"""
from __future__ import annotations

import contextlib
import importlib
import importlib.util
import sys
import threading
from pathlib import Path
from types import ModuleType

from .config import ServerConfig
from .errors import PmMcpError

PMGUI_ALLOWED = frozenset({
    "bl_log", "yplus", "bolge_oneri", "run_log", "run_settings", "bl_settings", "rev_deps", "rev_checks", "rev_fsutil", "rules",
    "project_paths", "meshio_poly", "foam_binary", "quality", "quality_base", "quality_fluent",
    "quality_geometry", "quality_issues", "quality_openfoam",
})
TOOLS_ALLOWED = frozenset({"poly_denetim", "poly_karsilastir"})
QT_MODULES = ("PyQt5", "PyQt6", "PySide2", "PySide6", "vtk", "vtkmodules")
MESHER_CFG_MODNAME = "pm_mcp_mesher_cfg"

_lock = threading.RLock()
_cfg: ServerConfig | None = None
_mesher_cfg_mod: ModuleType | None = None


def init(cfg: ServerConfig) -> None:
    """Yapılandırmayı kaydet. Başka bir mesher_dir ile yeniden çağrılırsa önbellek temizlenir."""
    global _cfg, _mesher_cfg_mod
    with _lock:
        if _cfg is not None and (_cfg.mesher_dir != cfg.mesher_dir
                                 or _cfg.workbench_engines_dir != cfg.workbench_engines_dir):
            _mesher_cfg_mod = None
            sys.modules.pop(MESHER_CFG_MODNAME, None)
        _cfg = cfg


def _config() -> ServerConfig:
    global _cfg
    with _lock:
        if _cfg is None:
            from .config import load_config
            _cfg = load_config([])
        return _cfg


@contextlib.contextmanager
def quiet_stdout():
    """Kütüphane çağrılarında stdout'u stderr'e yönlendir."""
    with contextlib.redirect_stdout(sys.stderr):
        yield


def qt_modules_loaded() -> list[str]:
    return sorted(m for m in sys.modules if m.split(".")[0] in QT_MODULES)


def _assert_no_qt(what: str) -> None:
    bad = qt_modules_loaded()
    if bad:
        raise PmMcpError(f"{what} içe aktarıldıktan sonra Qt/VTK modülleri yüklenmiş: {', '.join(bad[:5])}. "
                         "Sunucu Qt'siz çalışmalı.", code="qt_loaded")


def _ensure_path(d: Path) -> None:
    key = str(d)
    if key not in sys.path:
        sys.path.insert(0, key)


def _purge_foreign_pmgui(mesher_dir: Path) -> None:
    key = str(mesher_dir)
    for name in [n for n in sys.modules if n == "pmgui" or n.startswith("pmgui.")]:
        f = getattr(sys.modules[name], "__file__", "") or ""
        if f and not str(f).startswith(key):
            del sys.modules[name]  # başka bir mesher kopyasından kalma modül


# --------------------------------------------------------------------------------------------- API
def mesher_cfg() -> ModuleType:
    """workbench/engines/mesher_cfg.py'yi dosya yolundan yükle (önbellekli)."""
    global _mesher_cfg_mod
    with _lock:
        if _mesher_cfg_mod is not None:
            return _mesher_cfg_mod
        cfg = _config()
        path = cfg.workbench_engines_dir / "mesher_cfg.py"
        if not path.is_file():
            raise PmMcpError(f"mesher_cfg.py bulunamadı: {path}", code="not_found")
        spec = importlib.util.spec_from_file_location(MESHER_CFG_MODNAME, path)
        if spec is None or spec.loader is None:
            raise PmMcpError(f"mesher_cfg.py yüklenemedi: {path}", code="import_error")
        mod = importlib.util.module_from_spec(spec)
        sys.modules[MESHER_CFG_MODNAME] = mod
        try:
            with quiet_stdout():
                spec.loader.exec_module(mod)
        except Exception as exc:  # noqa: BLE001
            sys.modules.pop(MESHER_CFG_MODNAME, None)
            raise PmMcpError(f"mesher_cfg.py yüklenemedi: {exc}", code="import_error") from exc
        _assert_no_qt("mesher_cfg")
        _mesher_cfg_mod = mod
        return mod


def pmgui(name: str) -> ModuleType:
    """İzin listesindeki bir `pmgui.<name>` modülünü yükle."""
    if name not in PMGUI_ALLOWED:
        raise PmMcpError(f"pmgui.{name} izin listesinde değil (Qt içerebilir).", code="not_allowed")
    with _lock:
        cfg = _config()
        if not (cfg.mesher_dir / "pmgui" / f"{name}.py").is_file():
            raise PmMcpError(f"pmgui/{name}.py bulunamadı: {cfg.mesher_dir}", code="not_found")
        _ensure_path(cfg.mesher_dir)
        _purge_foreign_pmgui(cfg.mesher_dir)
        try:
            with quiet_stdout():
                mod = importlib.import_module(f"pmgui.{name}")
        except PmMcpError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise PmMcpError(f"pmgui.{name} yüklenemedi: {exc}", code="import_error") from exc
        _assert_no_qt(f"pmgui.{name}")
        return mod


def mesher_tool(name: str) -> ModuleType:
    """`<mesher_dir>/tools/<name>.py` (yalnız poly_denetim, poly_karsilastir; worker süreçlerinde kullanılır)."""
    if name not in TOOLS_ALLOWED:
        raise PmMcpError(f"tools/{name} izin listesinde değil.", code="not_allowed")
    with _lock:
        cfg = _config()
        tools = cfg.mesher_dir / "tools"
        if not (tools / f"{name}.py").is_file():
            raise PmMcpError(f"tools/{name}.py bulunamadı: {tools}", code="not_found")
        _ensure_path(cfg.mesher_dir)
        _ensure_path(tools)
        _purge_foreign_pmgui(cfg.mesher_dir)
        try:
            with quiet_stdout():
                mod = importlib.import_module(name)
        except Exception as exc:  # noqa: BLE001
            raise PmMcpError(f"tools/{name} yüklenemedi: {exc}", code="import_error") from exc
        _assert_no_qt(f"tools/{name}")
        return mod


def numpy_version() -> str | None:
    """numpy'yi içe aktarmadan sürümünü bul (başlangıç hızlı kalsın)."""
    try:
        from importlib.metadata import PackageNotFoundError, version
        try:
            return version("numpy")
        except PackageNotFoundError:
            return None
    except Exception:  # noqa: BLE001
        return None


def available() -> dict:
    """{"pmgui": bool, "mesher_cfg": bool, "numpy": str|None, "errors": [...]}. Hafif modüllerle denetler."""
    errors: list[str] = []
    ok_cfg = ok_pm = False
    try:
        mesher_cfg()
        ok_cfg = True
    except PmMcpError as exc:
        errors.append(exc.message_tr)
    try:
        pmgui("bl_log")
        pmgui("rev_deps")
        ok_pm = True
    except PmMcpError as exc:
        errors.append(exc.message_tr)
    return {"pmgui": ok_pm, "mesher_cfg": ok_cfg, "numpy": numpy_version(), "errors": errors}
