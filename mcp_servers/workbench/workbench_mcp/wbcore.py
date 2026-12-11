"""MiHAD çekirdeğine (workbench.core) Qt'siz erişim.

* `init(cfg)`: depo kökünü `sys.path`'e ekler; `MTAGWB_APP_ROOT` tanımsızsa depo köküne ayarlar (`-I` kipi).
* `core()`: `workbench.core` modüllerini tembel içe aktarır (remote_ops, remote_channel, Project, Updater, detjob,
  celljobs, ...).
* `engines()`: motor kaydı önbelleği (`journal.make_engine_registry`; MTAGWB_FAKE_ENGINES/MTAGWB_ENGINE_FACTORY).
* `settings()`: `WorkbenchSettings.load()` (GUI ile aynı ayar dosyası).
* `load_project(path)`: `Project.load` (olay yayımı sessiz).
* `qt_modules_loaded()`: Qt/VTK modülü yüklendi mi denetimi (sunucu süreci Qt'siz olmalı).
"""
from __future__ import annotations

import contextlib
import os
import sys
import threading
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from .errors import WbMcpError

QT_MODULES = ("PySide6", "PySide2", "PyQt5", "PyQt6", "shiboken6", "shiboken2", "vtk", "vtkmodules")
EXPECTED_API_VERSION = 1

_lock = threading.RLock()
_core: SimpleNamespace | None = None
_engines: dict[str, Any] = {}
_repo: Path | None = None


def init(cfg) -> None:
    """Depo kökünü sys.path'e ekle (bir kez). Birden çok yapılandırmada (testler) son depo geçerlidir."""
    global _repo
    repo = Path(cfg.repo_root)
    with _lock:
        key = str(repo)
        if key not in sys.path:
            sys.path.insert(0, key)
        os.environ.setdefault("MTAGWB_APP_ROOT", key)
        _repo = repo


def qt_modules_loaded() -> list[str]:
    return sorted(m for m in sys.modules if m.split(".")[0] in QT_MODULES)


def core() -> SimpleNamespace:
    """workbench.core modülleri (tembel). İçe aktarma hatası -> WbMcpError(code='internal')."""
    global _core
    with _lock:
        if _core is not None:
            return _core
        if _repo is None:
            raise WbMcpError("wbcore.init(cfg) çağrılmadan çekirdek kullanılamaz.", code="internal")
        qt_before = set(qt_modules_loaded())  # süreçte önceden yüklü Qt (ör. aynı pytest oturumu) suç sayılmaz
        try:
            from workbench.core import journal, registry, remote_channel, remote_ops
            from workbench.core.project import Project
            from workbench.core.settings import WorkbenchSettings
            from workbench.core.update import Updater
        except Exception as exc:  # noqa: BLE001
            raise WbMcpError(f"MiHAD çekirdeği (workbench.core) içe aktarılamadı: {type(exc).__name__}: {exc}. "
                             f"Depo kökü doğru mu? ({_repo})", code="internal") from exc
        try:  # ayrık hücre işleri (docs/CANLI_IZLEME_PLAN.md); eski çekirdekte yoksa None
            from workbench.core import celljobs, detjob
        except ImportError:
            celljobs = detjob = None
        bad = [m for m in qt_modules_loaded() if m not in qt_before]
        if bad:
            raise WbMcpError(f"workbench.core içe aktarıldıktan sonra Qt modülleri yüklendi: {', '.join(bad[:5])}. "
                             "Sunucu Qt'siz çalışmalı.", code="internal")
        _core = SimpleNamespace(remote_ops=remote_ops, remote_channel=remote_channel, journal=journal,
                                registry=registry, Project=Project, Updater=Updater,
                                WorkbenchSettings=WorkbenchSettings, detjob=detjob, celljobs=celljobs)
        return _core


def api_version() -> int | None:
    try:
        return int(getattr(core().remote_ops, "API_VERSION", 0))
    except WbMcpError:
        return None


def fake_engines() -> bool:
    return os.environ.get("MTAGWB_FAKE_ENGINES", "").strip().lower() not in ("", "0", "false", "no")


def engines() -> Any:
    """Motor kaydı (önbellekli; anahtar: sahte/gerçek + fabrika). Motor kurulamazsa WbMcpError."""
    key = f"{fake_engines()}|{os.environ.get('MTAGWB_ENGINE_FACTORY', '')}"
    with _lock:
        reg = _engines.get(key)
        if reg is not None:
            return reg
        c = core()
        qt_before = set(qt_modules_loaded())
        try:
            with contextlib.redirect_stdout(sys.stderr):
                reg = c.journal.make_engine_registry()
        except Exception as exc:  # noqa: BLE001
            raise WbMcpError(f"Motor kaydı kurulamadı: {type(exc).__name__}: {exc}", code="internal") from exc
        bad = [m for m in qt_modules_loaded() if m not in qt_before]
        if bad:
            raise WbMcpError(f"Motorlar Qt modülü yükledi: {', '.join(bad[:5])}. Sunucu Qt'siz çalışmalı.",
                             code="internal")
        _engines[key] = reg
        return reg


def settings() -> Any:
    """GUI ile aynı ayar dosyasından WorkbenchSettings (okunamazsa varsayılan)."""
    c = core()
    try:
        return c.WorkbenchSettings.load()
    except Exception:  # noqa: BLE001
        return c.WorkbenchSettings()


def op_context(*, with_engines: bool = True, aliases: dict | None = None) -> Any:
    """remote_ops.OpContext (dosya kipi). Motor kaydı kurulamazsa motorsuz bağlam."""
    c = core()
    eng = None
    st = None
    if with_engines:
        try:
            eng = engines()
            st = settings()
        except WbMcpError:
            eng = None
    return c.remote_ops.OpContext(engines=eng, settings=st, aliases=dict(aliases or {}))


def load_project(path: str | os.PathLike, *, attach_engines: bool = False) -> Any:
    """`Project.load(path)`. attach_engines: GUI ile aynı accepts()/init_cell davranışı için motor + ayar bağlanır."""
    c = core()
    p = Path(path)
    if not p.is_file():
        raise WbMcpError(f"Proje dosyası bulunamadı: {p}", code="not_found", details={"path": str(p)})
    try:
        prj = c.Project.load(p)
    except (OSError, ValueError) as exc:
        raise WbMcpError(f"Proje okunamadı: {p} ({type(exc).__name__}: {exc})", code="io_error",
                         details={"path": str(p)}) from exc
    if attach_engines:
        try:
            prj.engines = engines()
        except WbMcpError:
            prj.engines = None
        prj.settings = settings()
    return prj


def detjob():
    """workbench.core.detjob (ayrık iş kitaplığı); yoksa WbMcpError."""
    d = core().detjob
    if d is None:
        raise WbMcpError("MiHAD çekirdeğinde ayrık iş desteği (workbench.core.detjob) yok; depoyu güncelleyin.",
                         code="internal")
    return d
