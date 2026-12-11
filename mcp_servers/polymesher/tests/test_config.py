from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

from conftest import MESHER_DIR, REPO
from polymesher_mcp.config import load_config, parse_root_spec
from polymesher_mcp.errors import PmMcpError


def test_defaults_resolve_against_repo():
    cfg = load_config([], {})
    assert cfg.repo_root == REPO
    assert cfg.mesher_dir == MESHER_DIR
    assert cfg.workbench_engines_dir == REPO / "workbench" / "engines"
    assert cfg.work_dir == REPO / "calisma_mcp"
    assert cfg.state_dir == REPO / ".pm_mcp"
    assert cfg.polymesher_exe.parent == MESHER_DIR
    assert cfg.polymesher_exe.name in ("polyMesher", "polyMesher.exe")
    assert cfg.exe_prefix == ()
    assert cfg.max_jobs == 1
    assert cfg.max_threads == max(1, (os.cpu_count() or 1) - 2)
    assert cfg.max_wait_sec == 50 and cfg.sync_budget_sec == 40
    assert cfg.job_priority == "below_normal" and cfg.keep_jobs_days == 30
    names = {r.name: r for r in cfg.roots}
    assert names["repo"].path == REPO and not names["repo"].writable
    assert names["work"].path == REPO / "calisma_mcp" and names["work"].writable
    assert REPO / "bilesenler" in cfg.deny_write and cfg.state_dir in cfg.deny_write
    assert cfg.polymesher_cmd("a.cfg") == [str(cfg.polymesher_exe), "a.cfg"]


def test_cli_beats_env(tmp_path):
    env = {"PM_MCP_REPO": str(REPO), "PM_MCP_WORK_DIR": str(tmp_path / "env_work")}
    cfg = load_config(["--work-dir", str(tmp_path / "cli_work"), "--selftest"], env)
    assert cfg.work_dir == tmp_path / "cli_work"
    cfg2 = load_config([], env)
    assert cfg2.work_dir == tmp_path / "env_work"


def test_exe_resolution(tmp_path):
    exe = tmp_path / "pm.exe"
    exe.write_text("x")
    cfg = load_config([], {"PM_MCP_REPO": str(REPO), "POLYMESHER": str(exe)})
    assert cfg.polymesher_exe == exe
    cfg = load_config(["--polymesher", str(tmp_path / "other.exe")], {"PM_MCP_REPO": str(REPO), "POLYMESHER": str(exe)})
    assert cfg.polymesher_exe == tmp_path / "other.exe"
    # POLYMESHER yoksa yok sayılır
    cfg = load_config([], {"PM_MCP_REPO": str(REPO), "POLYMESHER": str(tmp_path / "yok.exe")})
    assert cfg.polymesher_exe.parent == MESHER_DIR


def test_mesher_dir_env(tmp_path):
    md = tmp_path / "mesher"
    md.mkdir()
    cfg = load_config([], {"PM_MCP_REPO": str(REPO), "MTAGWB_MESHER_DIR": str(md)})
    assert cfg.mesher_dir == md
    assert any(r.name == "mesher" and r.path == md and not r.writable for r in cfg.roots)
    assert md in cfg.deny_write
    cfg = load_config(["--mesher-dir", str(MESHER_DIR)], {"PM_MCP_REPO": str(REPO), "MTAGWB_MESHER_DIR": str(md)})
    assert cfg.mesher_dir == MESHER_DIR


def test_prefix_and_limits():
    env = {"PM_MCP_REPO": str(REPO), "PM_MCP_POLYMESHER_PREFIX": json.dumps([sys.executable, "f.py"]),
           "PM_MCP_MAX_JOBS": "3", "PM_MCP_MAX_THREADS": "4", "PM_MCP_MAX_WAIT": "20", "PM_MCP_SYNC_BUDGET": "5",
           "PM_MCP_PRIORITY": "normal", "PM_MCP_KEEP_DAYS": "7"}
    cfg = load_config([], env)
    assert cfg.polymesher_cmd("--tessellate", "a", "b") == [sys.executable, "f.py", "--tessellate", "a", "b"]
    assert (cfg.max_jobs, cfg.max_threads, cfg.max_wait_sec, cfg.sync_budget_sec) == (3, 4, 20.0, 5.0)
    assert cfg.job_priority == "normal" and cfg.keep_jobs_days == 7
    assert cfg.exe_image == Path(sys.executable).name


@pytest.mark.parametrize("env", [
    {"PM_MCP_PRIORITY": "high"}, {"PM_MCP_MAX_JOBS": "x"}, {"PM_MCP_POLYMESHER_PREFIX": "python fake.py"},
    {"PM_MCP_POLYMESHER_PREFIX": "[]"},
])
def test_bad_env(env):
    with pytest.raises(PmMcpError):
        load_config([], {"PM_MCP_REPO": str(REPO), **env})


def test_bad_repo(tmp_path):
    with pytest.raises(PmMcpError):
        load_config(["--repo", str(tmp_path / "yok")], {})


def test_roots(tmp_path):
    a, b, c = tmp_path / "a", tmp_path / "b", tmp_path / "c"
    for d in (a, b, c):
        d.mkdir()
    env = {"PM_MCP_REPO": str(REPO), "PM_MCP_ROOTS": f"{b}*{os.pathsep}{c}"}
    cfg = load_config(["--allow-root", f"{a}:rw", "--allow-root", str(tmp_path / "missing")], env)
    extra = {r.path: r.writable for r in cfg.roots if r.name.startswith("extra")}
    assert extra == {a: True, b: True, c: False}
    assert any("missing" in w for w in cfg.warnings_tr)


def test_parse_root_spec_windows_drive():
    assert parse_root_spec(r"C:\data:rw", cli=True) == (r"C:\data", True)
    assert parse_root_spec(r"C:\data", cli=True) == (r"C:\data", False)
    assert parse_root_spec(r"D:\x*", cli=False) == (r"D:\x", True)
