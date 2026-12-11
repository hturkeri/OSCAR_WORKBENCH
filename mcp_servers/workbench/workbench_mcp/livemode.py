"""Canlı kip (MIMARI_PLAN.md §4, §6.4): açık MiHAD penceresine `remote_channel.request` ile istek.

Köprü (GUI) işlemi GUI iş parçacığında yürütür; kullanıcı anında görür ve Ctrl+Z ile geri alabilir. Değişiklik diske
yazılmaz (save_project kaydeder). Hata kodları (busy, gui_modal, gui_timeout, expired, no_session, ...) olduğu gibi
taşınır; `server._guard` iletiye `[kod]` ekler.
"""
from __future__ import annotations

import time
from typing import Any, Optional

from . import wbcore
from .errors import WbMcpError

#: Daha uzun süren köprü eylemleri (§4.4)
SLOW_ACTIONS = {"open_project": 30.0, "screenshot": 30.0, "save": 30.0, "new_project": 30.0, "archive": 60.0}
CLIENT_NAME = "workbench_mcp"


def call(cfg, session: dict, action: str, args: Optional[dict] = None, *, timeout: Optional[float] = None) -> Any:
    """Köprüye istek gönder; `result`'ı döndür. RemoteOpError olduğu gibi yükselir (sunucu ToolError'a çevirir)."""
    rc = wbcore.core().remote_channel
    t = float(timeout) if timeout is not None else max(float(cfg.gui_timeout_sec), SLOW_ACTIONS.get(action, 0.0))
    try:
        return rc.request(session, action, dict(args or {}), timeout=t, client_name=CLIENT_NAME)
    except OSError as exc:
        raise WbMcpError(f"MiHAD kanalına yazılamadı ({exc}); pencere kapanmış olabilir.", code="no_session") from exc


def status(cfg, session: dict, log_lines: int = 0, *, timeout: Optional[float] = None) -> dict:
    return call(cfg, session, "status", {"log_lines": int(max(0, min(200, log_lines)))}, timeout=timeout)


def wait_idle(cfg, session: dict, sec: float) -> dict:
    """GUI meşgul olmayana dek (en çok `sec` sn) `status` yokla; son durumu döndür (`idle` alanıyla)."""
    deadline = time.monotonic() + max(0.0, float(sec))
    st: dict = {}
    while True:
        try:
            st = status(cfg, session)
        except Exception as exc:  # noqa: BLE001 - GUI açılırken kısa süre yanıt vermeyebilir
            code = getattr(exc, "code", "")
            if code not in ("gui_timeout", "expired") or time.monotonic() >= deadline:
                raise
            st = {}
        if st and not st.get("busy"):
            st["idle"] = True
            return st
        if time.monotonic() >= deadline:
            st["idle"] = False
            return st
        time.sleep(0.25)
