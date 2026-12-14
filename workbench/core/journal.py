"""Komut günlüğü (Python betiği) ve betik / batch çalıştırma (SPEC §5 #14)."""
from __future__ import annotations

import contextlib
import functools
import inspect
import os
import sys
import threading
import time
import traceback
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable

if TYPE_CHECKING:  # pragma: no cover
    from .project import Project
    from .update import Updater

HEADER = (
    "# -*- coding: utf-8 -*-\n"
    "# MiHAD Workbench günlüğü — {date}\n"
    "# Çalıştırma: python run_workbench.py -B -R journal.py [proje.wbpj]\n"
    "# Adlar: wb (proje), update_project(), update_cell(), update_design_points(), set_parameter(), save()\n"
)


class Journal:
    """Kamu değiştirici çağrıların Python satırları olarak kaydı."""

    def __init__(self) -> None:
        self.lines: list[str] = []
        self.enabled: bool = True
        self._local = threading.local()   # iş parçacığı başına iç içe çağrı derinliği
        self.listeners: list[Callable[[str], None]] = []

    @property
    def depth(self) -> int:
        """İç içe çağrılar yalnız en dışta (depth 0) yazılır."""
        return getattr(self._local, "depth", 0)

    @depth.setter
    def depth(self, v: int) -> None:
        self._local.depth = v

    @contextlib.contextmanager
    def suspended(self):
        """Bu blokta yapılan çağrılar günlüğe yazılmaz."""
        self.depth += 1
        try:
            yield
        finally:
            self.depth -= 1

    def record(self, line: str) -> None:
        if not self.enabled:
            return
        self.lines.append(line)
        for cb in list(self.listeners):
            try:
                cb(line)
            except Exception:  # noqa: BLE001 - dinleyici hatası günlüğü bozmasın
                pass

    def text(self) -> str:
        return HEADER.format(date=time.strftime("%Y-%m-%d %H:%M")) + "\n".join(self.lines) + "\n"

    def save(self, path: str | os.PathLike) -> Path:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(self.text(), encoding="utf-8")
        return p

    def clear(self) -> None:
        self.lines.clear()


def _fmt(v: Any) -> str:
    if isinstance(v, os.PathLike):
        return repr(os.fspath(v))
    if hasattr(v, "value") and v.__class__.__module__.endswith("registry"):  # CellType
        return repr(v.value)
    if isinstance(v, tuple):
        return "(" + ", ".join(_fmt(x) for x in v) + ("," if len(v) == 1 else "") + ")"
    if isinstance(v, list):
        return "[" + ", ".join(_fmt(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{" + ", ".join(f"{_fmt(k)}: {_fmt(x)}" for k, x in v.items()) + "}"
    if isinstance(v, float) and v.is_integer() and abs(v) < 1e15:
        return repr(v)
    return repr(v)


_SKIP_ARGS = {"cancel"}


def render_call(func: Callable, args: tuple, kwargs: dict, prefix: str = "wb.", result: Any = None) -> str:
    """Bir çağrıyı tek satır Python olarak biçimle."""
    sig = inspect.signature(func)
    params = list(sig.parameters.values())
    has_self = bool(params) and params[0].name == "self"
    try:
        bound = sig.bind(*((None,) + tuple(args) if has_self else args), **kwargs)
    except TypeError:
        bound = None
    parts: list[str] = []
    if bound is not None:
        for p in params[1:] if has_self else params:
            if p.name not in bound.arguments or p.name in _SKIP_ARGS:
                continue
            v = bound.arguments[p.name]
            if p.kind in (p.VAR_POSITIONAL,):
                parts.extend(_fmt(x) for x in v)
            elif p.kind == p.VAR_KEYWORD:
                parts.extend(f"{k}={_fmt(x)}" for k, x in v.items())
            elif p.default is p.empty:
                parts.append(_fmt(v))
            elif v != p.default:
                parts.append(f"{p.name}={_fmt(v)}")
    else:
        parts = [_fmt(a) for a in args] + [f"{k}={_fmt(v)}" for k, v in kwargs.items()]
    line = f"{prefix}{func.__name__}({', '.join(parts)})"
    var = _result_var(result)
    return f"{var} = {line}" if var else line


def _result_var(result: Any) -> str:
    cls = type(result).__name__
    if cls == "System":
        return f"sys{result.id}"
    if cls == "Parameter":
        return result.id.lower()
    if cls == "Link":
        return f"link{result.id.lstrip('L')}"
    if cls == "DesignPoint":
        return result.name.lower()
    return ""


def journaled(func: Callable) -> Callable:
    """Project değiştiricisi: kilit altında çalıştır, en dış çağrıyı günlüğe yaz."""

    @functools.wraps(func)
    def wrapper(self, *args, **kwargs):
        with self._lock:
            j: Journal = self.journal
            j.depth += 1
            try:
                result = func(self, *args, **kwargs)
            finally:
                j.depth -= 1
            if j.depth == 0:
                j.record(render_call(func, args, kwargs, "wb.", result))
            return result

    wrapper.__journaled__ = True  # type: ignore[attr-defined]
    return wrapper


def journaled_updater(func: Callable) -> Callable:
    """Updater yöntemi: projenin günlüğüne `update_project()` biçiminde yaz."""

    @functools.wraps(func)
    def wrapper(self, *args, **kwargs):
        j: Journal = self.project.journal
        if j.depth == 0:
            j.record(render_call(func, args, kwargs, ""))
        j.depth += 1
        try:
            return func(self, *args, **kwargs)
        finally:
            j.depth -= 1

    return wrapper


# --------------------------------------------------------------------------- betik

def script_namespace(project: "Project", updater: "Updater") -> dict[str, Any]:
    """Betiğe sunulan adlar."""
    from . import dx
    from .registry import CellType
    from .states import CellState

    def save(path: str | os.PathLike | None = None) -> None:
        project.save(path)

    return {
        "wb": project, "project": project, "updater": updater,
        "update_project": updater.update_project, "update_cell": updater.update_cell,
        "update_system": updater.update_system, "refresh_project": updater.refresh_project,
        "refresh_cell": updater.refresh_cell,
        "update_design_points": updater.update_design_points,
        "set_parameter": project.set_parameter, "save": save, "archive": project.archive,
        "run_doe": lambda uid: dx.run_doe(project, updater, uid),
        "run_optimization": lambda uid: dx.run_optimization(project, updater, uid),
        "CellType": CellType, "CellState": CellState,
    }


def run_script(path: str | os.PathLike, project: "Project | None" = None,
               updater: "Updater | None" = None) -> "Project":
    """Günlük/betik dosyasını çalıştır; projeyi döndür."""
    from .project import Project
    from .update import Updater

    project = project if project is not None else Project()
    updater = updater if updater is not None else Updater(project)
    if project.engines is None:      # motor kancaları (init_cell, accepts) betikteki add_system'de de çalışsın
        try:
            updater.engines  # noqa: B018 - tembel kayıt: project.engines'i ayarlar
        except Exception:  # noqa: BLE001
            pass
    p = Path(path)
    code = compile(p.read_text(encoding="utf-8"), str(p), "exec")
    ns = script_namespace(project, updater)
    ns.update({"__file__": str(p), "__name__": "__mtagwb_script__"})
    exec(code, ns)  # noqa: S102 - kullanıcının kendi betiği
    return project


def make_engine_registry(fake: bool | None = None):
    """Motor kaydı: MTAGWB_ENGINE_FACTORY="modül:işlev" ya da engines.default_registry."""
    factory = os.environ.get("MTAGWB_ENGINE_FACTORY")
    if factory:
        import importlib
        mod, _, fn = factory.partition(":")
        return getattr(importlib.import_module(mod), fn or "make_registry")()
    if fake is None:
        fake = os.environ.get("MTAGWB_FAKE_ENGINES", "") == "1"
    try:
        from workbench.engines import default_registry
    except ImportError as exc:
        raise RuntimeError(f"Motor paketi yüklenemedi (workbench.engines): {exc}") from exc
    return default_registry(fake=fake)


def run_batch(script: str | os.PathLike, project_path: str | os.PathLike | None = None,
              fake: bool | None = None, out=None) -> int:
    """GUI'siz çalıştırma: `-B -R betik.py [proje.wbpj]`. Çıkış kodu döndürür."""
    from .project import Project
    from .update import Updater

    # Türkçe Windows konsolu cp1254: '→', '≥', '✓' gibi karakterler (ileti metinlerinde var) print'te
    # UnicodeEncodeError verip toplu çalışmayı çökertirdi; kodlanamayanlar '?' olsun.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError, OSError):
            pass            # pythonw.exe'de akış None olabilir / yeniden yapılandırılamaz
    out = out or sys.stdout

    def log(level: str, text: str) -> None:
        print(f"[{level}] {text}", file=out, flush=True)

    try:
        project = Project.load(project_path) if project_path else Project()
        updater = Updater(project, engines=lambda: make_engine_registry(fake), log=log)
        run_script(script, project, updater)
    except SystemExit as exc:
        return int(exc.code or 0)
    except Exception:  # noqa: BLE001
        traceback.print_exc(file=out)
        return 1
    return 0
