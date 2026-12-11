"""Yapılandırma: öncelik sırası (CLI > ortam > varsayılan), kökler, sınırlar, yasaklı klasörler."""
from __future__ import annotations

import os

import pytest

from wbmcp_support import REPO
from workbench_mcp.config import DENY_SUBDIRS, find_repo_root, is_repo, load_config, parse_root_spec
from workbench_mcp.errors import WbMcpError


def test_defaults_resolve_against_repo():
    cfg = load_config([], {})
    assert cfg.repo_root == REPO and is_repo(REPO) and find_repo_root() == REPO
    assert cfg.work_dir == REPO / "calisma_mcp" / "workbench"
    assert cfg.state_dir == REPO / ".wb_mcp"
    assert cfg.jobs_dir == REPO / ".wb_mcp" / "jobs"
    assert (cfg.max_jobs, cfg.max_wait_sec, cfg.gui_timeout_sec, cfg.keep_jobs_days) == (1, 50.0, 15.0, 30)
    names = {r.name: r for r in cfg.roots}
    assert names["repo"].path == REPO and names["repo"].writable
    assert names["work"].writable
    assert "state" not in names                      # durum klasörü depo içinde
    for d in DENY_SUBDIRS:
        assert REPO / d in cfg.deny_write
    assert cfg.state_dir in cfg.deny_write
    assert cfg.workbench_script == REPO / "run_workbench.py"


def test_cli_beats_env(tmp_path):
    env = {"WB_MCP_REPO": str(REPO), "WB_MCP_WORK_DIR": str(tmp_path / "env_work"),
           "WB_MCP_STATE_DIR": str(tmp_path / "env_state")}
    cfg = load_config(["--work-dir", str(tmp_path / "cli_work"), "--state-dir", str(tmp_path / "cli_state"),
                       "--selftest"], env)
    assert cfg.work_dir == tmp_path / "cli_work" and cfg.state_dir == tmp_path / "cli_state"
    cfg2 = load_config([], env)
    assert cfg2.work_dir == tmp_path / "env_work" and cfg2.state_dir == tmp_path / "env_state"
    # depo dışı durum klasörü salt okunur kök olarak eklenir
    st = {r.name: r for r in cfg2.roots}["state"]
    assert st.path == tmp_path / "env_state" and not st.writable


def test_limits_from_env():
    env = {"WB_MCP_REPO": str(REPO), "WB_MCP_MAX_JOBS": "3", "WB_MCP_MAX_WAIT": "20", "WB_MCP_GUI_TIMEOUT": "7",
           "WB_MCP_KEEP_DAYS": "2"}
    cfg = load_config([], env)
    assert (cfg.max_jobs, cfg.max_wait_sec, cfg.gui_timeout_sec, cfg.keep_jobs_days) == (3, 20.0, 7.0, 2)
    cfg = load_config([], {"WB_MCP_REPO": str(REPO), "WB_MCP_MAX_JOBS": "0", "WB_MCP_MAX_WAIT": "0"})
    assert cfg.max_jobs == 1 and cfg.max_wait_sec == 1.0       # alt sınırlar


@pytest.mark.parametrize("env", [{"WB_MCP_MAX_JOBS": "x"}, {"WB_MCP_MAX_WAIT": "çok"}, {"WB_MCP_GUI_TIMEOUT": "?"}])
def test_bad_env(env):
    with pytest.raises(WbMcpError) as ei:
        load_config([], {"WB_MCP_REPO": str(REPO), **env})
    assert ei.value.code == "config"


def test_bad_repo(tmp_path):
    with pytest.raises(WbMcpError):
        load_config(["--repo", str(tmp_path / "yok")], {})
    cfg = load_config(["--repo", str(tmp_path)], {})        # var ama depo değil: uyarı
    assert any("workbench/" in w for w in cfg.warnings_tr)


def test_repo_env_and_cli(tmp_path):
    cfg = load_config([], {"WB_MCP_REPO": str(tmp_path)})
    assert cfg.repo_root == tmp_path
    cfg = load_config(["--repo", str(REPO)], {"WB_MCP_REPO": str(tmp_path)})
    assert cfg.repo_root == REPO


def test_roots(tmp_path):
    a, b, c = tmp_path / "a", tmp_path / "b", tmp_path / "c"
    for d in (a, b, c):
        d.mkdir()
    env = {"WB_MCP_REPO": str(REPO), "WB_MCP_ROOTS": f"{b}*{os.pathsep}{c}"}
    cfg = load_config(["--allow-root", f"{a}:rw", "--allow-root", str(tmp_path / "missing")], env)
    extra = {r.path: r.writable for r in cfg.roots if r.name.startswith("extra")}
    assert extra == {a: True, b: True, c: False}
    assert any("missing" in w for w in cfg.warnings_tr)


def test_parse_root_spec_windows_drive():
    assert parse_root_spec(r"C:\data:rw", cli=True) == (r"C:\data", True)
    assert parse_root_spec(r"C:\data:RO", cli=True) == (r"C:\data", False)
    assert parse_root_spec(r"C:\data", cli=True) == (r"C:\data", False)
    assert parse_root_spec(r"D:\x*", cli=False) == (r"D:\x", True)


def test_ensure_dirs(make_cfg, tmp_path):
    cfg = make_cfg()
    assert cfg.work_dir.is_dir() and cfg.state_dir.is_dir() and cfg.jobs_dir.is_dir()
