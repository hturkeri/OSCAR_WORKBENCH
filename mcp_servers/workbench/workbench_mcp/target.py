"""Hedef çözümleme (MIMARI_PLAN.md §6.3): bir araç çağrısı canlı GUI oturumuna mı, diskteki .wbpj'ye mi gider?

1. `session` verildi -> o canlı oturum (yaşamıyorsa `no_session`); `project` de verildiyse ve oturumun projesi değilse
   `conflict`.
2. `project` verildi -> yol çözülür; bir canlı oturumun projesiyle eşleşirse canlı kip (iki oturum -> `ambiguous`),
   değilse dosya kipi (yol sanal alandan geçer).
3. İkisi de yok -> tek canlı oturum varsa o; hiç yoksa `invalid`; birden çoksa `ambiguous` (+ oturum listesi).
Bayat (stale) oturum yine canlı kip seçilir; o projeye dosya kipinde yazılmaz.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from . import wbcore
from .errors import WbMcpError

PROJECT_SUFFIX = ".wbpj"


@dataclass(frozen=True)
class Target:
    mode: str                      # "live" | "file"
    session: Optional[dict]
    path: Optional[Path]

    @property
    def pid(self) -> Optional[int]:
        return int(self.session["pid"]) if self.session else None

    @property
    def project_path(self) -> Optional[str]:
        if self.session is not None:
            return self.session.get("project_path") or None
        return str(self.path) if self.path else None


def list_sessions(cfg) -> list[dict]:
    """Canlı MiHAD oturumları (yalnız süreci yaşayanlar)."""
    try:
        return list(wbcore.core().remote_channel.list_sessions(cfg.state_dir))
    except NotImplementedError:
        return []
    except OSError:
        return []


def session_brief(s: dict) -> dict[str, Any]:
    return {k: s.get(k) for k in ("pid", "project_path", "project_name", "dirty", "busy", "busy_label", "title",
                                  "stale", "fake_engines", "heartbeat_ts")}


def same_path(a: Any, b: Any) -> bool:
    if not a or not b:
        return False
    try:
        return wbcore.core().remote_channel.same_path(a, b)
    except Exception:  # noqa: BLE001 - iskelet / beklenmeyen: yerel karşılaştırma
        return os.path.normcase(os.path.realpath(str(a))) == os.path.normcase(os.path.realpath(str(b)))


def _with_suffix(p: str) -> str:
    s = str(p)
    return s if s.lower().endswith((PROJECT_SUFFIX, ".wbpz")) else s + PROJECT_SUFFIX


def sessions_for_path(cfg, path: Path | str, sessions: list[dict] | None = None) -> list[dict]:
    ss = list_sessions(cfg) if sessions is None else sessions
    return [s for s in ss if same_path(s.get("project_path"), path)]


def resolve_target(cfg, sandbox, project: Optional[str], session: Optional[int], *, need_write: bool,
                   must_exist: bool = True) -> Target:
    sessions = list_sessions(cfg)
    if session is not None:
        try:
            pid = int(session)
        except (TypeError, ValueError) as exc:
            raise WbMcpError(f"session bir süreç numarası (pid) olmalı: {session!r}", code="invalid") from exc
        match = [s for s in sessions if int(s.get("pid") or 0) == pid]
        if not match:
            raise WbMcpError(f"{pid} numaralı canlı MiHAD oturumu yok (pencere kapanmış olabilir). list_sessions ile "
                             "açık oturumlara bakın ya da open_workbench ile açın.", code="no_session",
                             details={"sessions": [session_brief(s) for s in sessions]})
        s = match[0]
        if project:
            p = sandbox.absolute(_with_suffix(project))
            if not same_path(s.get("project_path"), p):
                raise WbMcpError(f"session={pid} oturumunda açık proje ({s.get('project_path') or 'Adsız'}) verilen "
                                 f"project ile ({p}) aynı değil. Yalnız birini verin.", code="conflict",
                                 details={"session": session_brief(s), "project": str(p)})
        return Target("live", s, None)

    if project:
        p = sandbox.absolute(_with_suffix(project))
        live = sessions_for_path(cfg, p, sessions)
        if len(live) > 1:
            raise WbMcpError(f"{p} birden çok MiHAD penceresinde açık; session (pid) verin.", code="ambiguous",
                             details={"sessions": [session_brief(s) for s in live]})
        if live:
            return Target("live", live[0], None)
        real = sandbox.resolve(p, must_exist=must_exist, write=need_write, kind="file")
        return Target("file", None, real)

    if not sessions:
        raise WbMcpError("Hedef proje belirsiz: project (.wbpj yolu) verin ya da open_workbench ile MiHAD'i açın.",
                         code="invalid")
    if len(sessions) > 1:
        raise WbMcpError(f"{len(sessions)} MiHAD penceresi açık; project ya da session (pid) verin.",
                         code="ambiguous", details={"sessions": [session_brief(s) for s in sessions]})
    return Target("live", sessions[0], None)
