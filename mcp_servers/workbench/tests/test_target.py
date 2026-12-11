"""Hedef çözümleme (§6.3): session / project / hiçbiri dalları, ambiguous, ölü oturum."""
from __future__ import annotations

import json
import os

import pytest

from wbmcp_support import dead_pid, write_session_file
from workbench_mcp.errors import WbMcpError
from workbench_mcp.target import list_sessions, resolve_target


def _code(fn):
    with pytest.raises(WbMcpError) as ei:
        fn()
    return ei.value.code


@pytest.fixture
def prj_file(cfg):
    p = cfg.work_dir / "a.wbpj"
    p.write_text("{}", encoding="utf-8")
    return p


def test_no_session_no_project_invalid(cfg, sandbox):
    assert _code(lambda: resolve_target(cfg, sandbox, None, None, need_write=False)) == "invalid"


def test_project_file_mode(cfg, sandbox, prj_file):
    t = resolve_target(cfg, sandbox, "a.wbpj", None, need_write=True)
    assert t.mode == "file" and t.path == prj_file.resolve() and t.session is None
    t = resolve_target(cfg, sandbox, "a", None, need_write=False)        # .wbpj eklenir
    assert t.path == prj_file.resolve()
    assert _code(lambda: resolve_target(cfg, sandbox, "yok.wbpj", None, need_write=False)) == "not_found"
    assert resolve_target(cfg, sandbox, "yeni.wbpj", None, need_write=True, must_exist=False).mode == "file"
    assert _code(lambda: resolve_target(cfg, sandbox, "/etc/x.wbpj", None, need_write=False)) == "path_denied"


def test_project_matches_live_session(cfg, sandbox, prj_file):
    write_session_file(cfg, os.getpid(), str(prj_file))
    t = resolve_target(cfg, sandbox, str(prj_file), None, need_write=True)
    assert t.mode == "live" and t.pid == os.getpid() and t.project_path == str(prj_file)


def test_live_project_outside_roots_allowed(cfg, sandbox, tmp_path):
    outside = tmp_path / "disari" / "b.wbpj"
    outside.parent.mkdir()
    outside.write_text("{}")
    assert _code(lambda: resolve_target(cfg, sandbox, str(outside), None, need_write=False)) == "path_denied"
    write_session_file(cfg, os.getpid(), str(outside))
    assert resolve_target(cfg, sandbox, str(outside), None, need_write=True).mode == "live"


def test_single_session_default_and_ambiguous(cfg, sandbox, prj_file):
    write_session_file(cfg, os.getpid(), str(prj_file))
    t = resolve_target(cfg, sandbox, None, None, need_write=True)
    assert t.mode == "live" and t.pid == os.getpid()
    write_session_file(cfg, os.getppid(), None)
    with pytest.raises(WbMcpError) as ei:
        resolve_target(cfg, sandbox, None, None, need_write=False)
    assert ei.value.code == "ambiguous" and len(ei.value.details["sessions"]) == 2
    # session ile seçilir
    assert resolve_target(cfg, sandbox, None, os.getppid(), need_write=False).pid == os.getppid()


def test_two_sessions_same_project_ambiguous(cfg, sandbox, prj_file):
    write_session_file(cfg, os.getpid(), str(prj_file))
    write_session_file(cfg, os.getppid(), str(prj_file))
    assert _code(lambda: resolve_target(cfg, sandbox, str(prj_file), None, need_write=False)) == "ambiguous"


def test_session_branch(cfg, sandbox, prj_file):
    assert _code(lambda: resolve_target(cfg, sandbox, None, 999999, need_write=False)) == "no_session"
    write_session_file(cfg, os.getpid(), str(prj_file))
    t = resolve_target(cfg, sandbox, str(prj_file), os.getpid(), need_write=False)
    assert t.mode == "live"
    other = cfg.work_dir / "baska.wbpj"
    assert _code(lambda: resolve_target(cfg, sandbox, str(other), os.getpid(), need_write=False)) == "conflict"


def test_dead_session_ignored(cfg, sandbox, prj_file):
    pid = dead_pid()
    f = write_session_file(cfg, os.getpid(), str(prj_file))
    data = json.loads(f.read_text(encoding="utf-8"))
    data["pid"] = pid
    data["ctime"] = None
    dead = f.with_name(f"{pid}.json")
    dead.write_text(json.dumps(data), encoding="utf-8")
    f.unlink()
    assert list_sessions(cfg) == []
    assert not dead.exists()                                  # ölü oturum dosyası temizlenir
    t = resolve_target(cfg, sandbox, str(prj_file), None, need_write=True)
    assert t.mode == "file"
    assert _code(lambda: resolve_target(cfg, sandbox, None, pid, need_write=False)) == "no_session"


def test_stale_session_still_live(cfg, sandbox, prj_file):
    f = write_session_file(cfg, os.getpid(), str(prj_file))
    data = json.loads(f.read_text(encoding="utf-8"))
    data["heartbeat_ts"] = 0
    f.write_text(json.dumps(data), encoding="utf-8")
    ss = list_sessions(cfg)
    assert ss and ss[0]["stale"]
    assert resolve_target(cfg, sandbox, str(prj_file), None, need_write=True).mode == "live"
