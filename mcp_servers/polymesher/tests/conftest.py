"""Ortak test donanımı (bütün WP'ler kullanır).

Sabitler: REPO, MESHER_DIR, SERVER_DIR, FAKE_PM.
Donanımlar:
  make_cfg(**env)  -> ServerConfig (work/state tmp altında, sahte polyMesher öneki, öncelik normal)
  cfg              -> make_cfg()
  sandbox          -> Sandbox(cfg)
  store            -> JobStore(cfg); test sonunda çalışan işler iptal edilir
  fake_env         -> sahte polyMesher ortam değişkenlerini ayarlayan yardımcı (monkeypatch ile)
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

SERVER_DIR = Path(__file__).resolve().parents[1]
REPO = SERVER_DIR.parents[1]
MESHER_DIR = REPO / "bilesenler" / "polymesher"
FAKE_PM = Path(__file__).resolve().parent / "fake_polymesher.py"

if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from polymesher_mcp import pmlib  # noqa: E402
from polymesher_mcp.config import ServerConfig, load_config  # noqa: E402


def fake_prefix() -> str:
    return json.dumps([sys.executable, str(FAKE_PM)])


@pytest.fixture
def make_cfg(tmp_path):
    made: list[ServerConfig] = []

    def _make(argv: list[str] | None = None, **env: str) -> ServerConfig:
        e = dict(os.environ)
        for k in [k for k in e if k.startswith("PM_MCP_")]:
            del e[k]
        e.update({
            "PM_MCP_REPO": str(REPO),
            "PM_MCP_WORK_DIR": str(tmp_path / "work"),
            "PM_MCP_STATE_DIR": str(tmp_path / "state"),
            "PM_MCP_POLYMESHER_PREFIX": fake_prefix(),
            "PM_MCP_PRIORITY": "normal",
        })
        e.update({k: str(v) for k, v in env.items()})
        cfg = load_config(argv or [], e)
        cfg.ensure_dirs()
        pmlib.init(cfg)
        made.append(cfg)
        return cfg

    return _make


@pytest.fixture
def cfg(make_cfg) -> ServerConfig:
    return make_cfg()


@pytest.fixture
def sandbox(cfg):
    from polymesher_mcp.sandbox import Sandbox
    return Sandbox(cfg)


@pytest.fixture
def store(cfg):
    from polymesher_mcp.jobs import JobStore
    st = JobStore(cfg)
    yield st
    _cleanup(st)


def _cleanup(st) -> None:
    from polymesher_mcp import procutil
    from polymesher_mcp.jobs import read_json
    for r in st.list(limit=0):
        d = Path(st.root) / r.job_id
        if r.state in ("running", "lost"):
            try:
                st.cancel(r.job_id)
            except Exception:  # noqa: BLE001
                pass
        runner = read_json(d / "runner.json") or {}
        for pid in (runner.get("child_pid"), runner.get("runner_pid")):
            if pid and procutil.pid_alive(pid):
                procutil.kill_tree(pid, ("python",))


@pytest.fixture
def fake_env(monkeypatch):
    """fake_env(log=..., delay=..., rc=..., sleep=...) sahte polyMesher davranışını ayarlar."""
    def _set(*, log: str | Path | None = None, delay: float | None = None, rc: int | None = None,
             sleep: float | None = None) -> None:
        for name, val in (("FAKE_PM_LOG", log), ("FAKE_PM_DELAY", delay), ("FAKE_PM_RC", rc),
                          ("FAKE_PM_SLEEP", sleep)):
            if val is None:
                monkeypatch.delenv(name, raising=False)
            else:
                monkeypatch.setenv(name, str(val))
    _set()
    return _set
