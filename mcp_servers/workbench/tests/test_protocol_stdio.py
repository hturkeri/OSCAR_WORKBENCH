"""Gerçek stdio testi: `python -I run_workbench_mcp.py --repo` alt süreci.

Doğrular: başlatma (initialize + list_tools) < 3 sn, 38 araç, stdout bozulmadan JSON-RPC akışı (swirler_designer
ekleme dahil: motor init_cell kancası), sahte motorlarla güncelleme işi < 30 sn, --selftest 0 döner.
İşaretli (gui_real) test: open_workbench (offscreen, MTAGWB_NO_SYNC=1) -> canlı add_system -> gui_command(screenshot)
-> süreç sonlandırma.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time

import anyio
import pytest

pytest.importorskip("mcp")

from mcp import Client, StdioServerParameters  # noqa: E402

from wbmcp_support import REPO, RUN_SCRIPT  # noqa: E402


def _env(tmp_path, **extra) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("WB_MCP_")}
    env.update({"WB_MCP_WORK_DIR": str(tmp_path / "work"), "WB_MCP_STATE_DIR": str(tmp_path / "state"),
                "WB_MCP_MAX_WAIT": "5", "MTAGWB_FAKE_ENGINES": "1", "PYTHONUTF8": "1",
                "MTAGWB_SETTINGS": str(tmp_path / "settings.json")})
    env.update({k: str(v) for k, v in extra.items()})
    return env


def _params(tmp_path, **extra) -> StdioServerParameters:
    return StdioServerParameters(command=sys.executable, args=["-I", str(RUN_SCRIPT), "--repo", str(REPO)],
                                 env=_env(tmp_path, **extra), cwd=str(tmp_path))


def test_selftest_ok(tmp_path):
    r = subprocess.run([sys.executable, "-I", str(RUN_SCRIPT), "--selftest", "--repo", str(REPO)],
                       env=_env(tmp_path), capture_output=True, timeout=60)
    out = r.stdout.decode("utf-8", "replace")
    assert r.returncode == 0, out + r.stderr.decode("utf-8", "replace")
    assert "SONUÇ: kurulum hazır." in out and "Qt modülü yüklenmedi" in out and "API_VERSION = 1" in out


def test_version(tmp_path):
    r = subprocess.run([sys.executable, "-I", str(RUN_SCRIPT), "--version"], capture_output=True, timeout=30)
    assert r.returncode == 0 and b"workbench_mcp" in r.stderr and r.stdout == b""


def test_stdio_full_flow(tmp_path):
    (tmp_path / "work").mkdir()
    marks: dict = {}

    async def main():
        t_launch = time.monotonic()
        async with Client(_params(tmp_path)) as c:
            tools = (await c.list_tools()).tools
            marks["startup"] = time.monotonic() - t_launch
            assert len(tools) == 38
            assert c.instructions and "get_update_status" in c.instructions

            async def call(name, args=None):
                r = await c.call_tool(name, args or {})
                assert not r.is_error, (name, [getattr(x, "text", x) for x in r.content])
                return r.structured_content

            info = await call("server_info")
            assert info["engines"] == "sahte" and info["core_api_version"] == 1
            assert not any("Qt" in w for w in info["warnings_tr"]), info["warnings_tr"]
            prj = (await call("create_project", {"path": "stdio.wbpj"}))["project_path"]
            # motor init_cell kancası (Swirler Designer) sunucu sürecinde çalışır: stdout bozulmamalı
            sw = await call("add_system", {"template_id": "swirler_designer", "project": prj})
            assert sw["result"]["system"]["template_id"] == "swirler_designer"
            await call("delete_system", {"system": "A", "project": prj})
            ap = await call("apply_operations", {"project": prj, "operations": [
                {"action": "add_system", "args": {"template_id": "fluid_flow_corrected", "as": "ff"}},
                {"action": "set_cell_settings", "args": {"cell": "$ff:geometry", "settings": {"pcad": "m.pcad"}}}]})
            assert ap["ok"] and ap["saved"]
            t_flow = time.monotonic()
            u = await call("update", {"scope": "project", "project": prj})
            fin = None
            for _ in range(20):
                s = await call("get_update_status", {"update_id": u["update_id"], "wait_sec": 10})
                if s["finished"]:
                    fin = s
                    break
            assert fin and fin["state"] == "done", fin
            marks["flow"] = time.monotonic() - t_flow
            d = await call("describe_project", {"project": prj, "detail": "brief"})
            assert set(d["state_summary"]) == {"uptodate"}

    anyio.run(main)
    assert marks["startup"] < 3.0, f"başlatma {marks['startup']:.2f} sn (hedef < 3 sn)"
    assert marks["flow"] < 30.0, f"güncelleme {marks['flow']:.1f} sn"


@pytest.mark.gui_real
def test_real_gui_live_mode(tmp_path):
    pytest.importorskip("PySide6")
    (tmp_path / "work").mkdir()
    shot = tmp_path / "work" / "ekran.png"
    state: dict = {}

    async def main():
        async with Client(_params(tmp_path, QT_QPA_PLATFORM="offscreen", MTAGWB_NO_SYNC="1",
                                  WB_MCP_GUI_TIMEOUT="20")) as c:
            async def call(name, args=None):
                r = await c.call_tool(name, args or {})
                assert not r.is_error, (name, [getattr(x, "text", x) for x in r.content])
                return r.structured_content

            prj = (await call("create_project", {"path": "gui.wbpj"}))["project_path"]
            ow = await call("open_workbench", {"project": prj, "wait_sec": 60})
            pid = ow["session"]["pid"]
            state["pid"] = pid
            state["launcher"] = ow.get("launcher_pid")
            r = await call("add_system", {"template_id": "fluid_flow_corrected"})
            assert r["mode"] == "live" and r["session"] == pid and r["saved"] is False
            ap = await call("apply_operations", {"operations": [
                {"action": "add_system", "args": {"template_id": "results", "as": "r"}},
                {"action": "connect", "args": {"src": "A5", "dst": "$r:results"}}]})
            assert ap["ok"] and ap["mode"] == "live" and ap["result"]["applied"] == 2
            un = await call("gui_command", {"command": "undo"})               # toplu işlem tek geri al adımı
            d = await call("describe_project", {"detail": "brief"})
            assert d["counts"]["systems"] == 1, d["counts"]
            g = await call("gui_command", {"command": "screenshot", "path": str(shot)})
            assert g["result"]["width"] > 0
            s = await call("save_project", {})
            assert s["saved"]
            st = await call("gui_command", {"command": "status"})
            assert st["result"]["dirty"] is False

    try:
        anyio.run(main)
    finally:
        from workbench_mcp import procutil
        for p in (state.get("pid"), state.get("launcher")):
            if p:
                procutil.kill_tree(int(p), ())
    assert shot.is_file() and shot.stat().st_size > 0
