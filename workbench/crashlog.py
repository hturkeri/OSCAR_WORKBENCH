"""Oturum ve çökme günlüğü.

pythonw.exe ile açılan Workbench'te stdout/stderr yoktur; yakalanmamış istisnalar ve yerel çökmeler (segfault,
Qt fatal) iz bırakmadan kaybolur. Bu modül:
- <uygulama kökü>/logs/oturum_<zaman>.log : stdout/stderr, Mesajlar paneli satırları, Qt uyarıları, istisnalar
- <uygulama kökü>/logs/cokme_<zaman>.log  : faulthandler (yerel çökmede tüm iş parçacıklarının yığını)
- en çok 20 oturumun günlüğü tutulur.
"""
from __future__ import annotations

import datetime
import faulthandler
import io
import os
import sys
import threading
import traceback
from pathlib import Path

_STATE: dict = {}
KEEP = 20


def log_dir() -> Path:
    env = os.environ.get("MTAGWB_LOG_DIR")
    if env:
        return Path(env)
    try:
        from workbench.core.settings import app_root
        return app_root() / "logs"
    except Exception:  # noqa: BLE001
        return Path.home() / "MTAGWorkbench_logs"


class _Tee(io.TextIOBase):
    def __init__(self, fh, orig):
        self._fh, self._orig = fh, orig

    def write(self, s):
        try:
            self._fh.write(s)
            self._fh.flush()
        except Exception:  # noqa: BLE001
            pass
        if self._orig is not None:
            try:
                self._orig.write(s)
            except Exception:  # noqa: BLE001
                pass
        return len(s)

    def flush(self):
        try:
            self._fh.flush()
            if self._orig is not None:
                self._orig.flush()
        except Exception:  # noqa: BLE001
            pass


def write(level: str, text: str) -> None:
    fh = _STATE.get("fh")
    if fh is None:
        return
    try:
        with _STATE["lock"]:
            fh.write(f"{datetime.datetime.now():%H:%M:%S} [{level}] {text}\n")
            fh.flush()
    except Exception:  # noqa: BLE001
        pass


def _prune(d: Path) -> None:
    for pat in ("oturum_*.log", "cokme_*.log"):
        files = sorted(d.glob(pat), key=lambda p: p.stat().st_mtime, reverse=True)
        for old in files[KEEP:]:
            try:
                old.unlink()
            except OSError:
                pass
        # boş çökme günlükleri (çökme olmadı) gereksiz
        if pat.startswith("cokme"):
            for f in files[1:]:
                try:
                    if f.exists() and f.stat().st_size == 0:
                        f.unlink()
                except OSError:
                    pass


def install() -> Path | None:
    """Oturum günlüğünü kur (birden çok çağrı güvenli). Günlük dosyasının yolunu döner."""
    if _STATE.get("fh") is not None:
        return _STATE.get("path")
    d = log_dir()
    try:
        d.mkdir(parents=True, exist_ok=True)
        _prune(d)
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        path = d / f"oturum_{stamp}.log"
        fh = open(path, "a", encoding="utf-8", errors="replace")  # noqa: SIM115
        crash = open(d / f"cokme_{stamp}.log", "w", encoding="utf-8")  # noqa: SIM115
    except OSError:
        return None
    _STATE.update(fh=fh, path=path, crash=crash, lock=threading.Lock())
    fh.write(f"MiHAD Workbench oturumu {datetime.datetime.now():%Y-%m-%d %H:%M:%S} — Python {sys.version.split()[0]}"
             f" — {sys.executable}\n")
    fh.flush()
    faulthandler.enable(file=crash, all_threads=True)
    sys.stdout = _Tee(fh, sys.stdout)
    sys.stderr = _Tee(fh, sys.stderr)

    def _hook(t, v, tb):
        write("ISTISNA", "Yakalanmamış istisna:\n" + "".join(traceback.format_exception(t, v, tb)))
        _notify(f"{t.__name__}: {v}")

    def _thook(args):
        write("ISTISNA", f"İş parçacığında yakalanmamış istisna ({args.thread.name if args.thread else '?'}):\n"
              + "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback)))

    sys.excepthook = _hook
    threading.excepthook = _thook
    try:
        from PySide6.QtCore import QtMsgType, qInstallMessageHandler

        names = {QtMsgType.QtDebugMsg: "Qt", QtMsgType.QtInfoMsg: "Qt", QtMsgType.QtWarningMsg: "Qt-uyari",
                 QtMsgType.QtCriticalMsg: "Qt-kritik", QtMsgType.QtFatalMsg: "Qt-OLUMCUL"}

        def _qt(mode, ctx, msg):
            if "propagateSizeHints" in msg:
                return
            write(names.get(mode, "Qt"), msg)

        qInstallMessageHandler(_qt)
    except Exception:  # noqa: BLE001
        pass
    return path


def _notify(text: str) -> None:
    """Yakalanmamış istisnayı (ana iş parçacığında, Qt döngüsü çalışırken) Mesajlar paneline de düşür."""
    cb = _STATE.get("notify")
    if cb is not None:
        try:
            cb(text)
        except Exception:  # noqa: BLE001
            pass


def set_notifier(cb) -> None:
    _STATE["notify"] = cb


def current_log() -> Path | None:
    return _STATE.get("path")
