"""Gerçek stdio smoke testi: `python -I run_polymesher_mcp.py` alt süreci, sahte polyMesher ile tam akış.

Doğrular: başlatma (initialize + list_tools) < 3 sn, 31 araç, stdout bozulmadan JSON-RPC akışı, tam ağ akışının < 30 sn
bitmesi, wait_job'un max_wait_sec + 2 sn içinde dönmesi.
"""
from __future__ import annotations

import json
import os
import sys
import time

import anyio
import pytest

pytest.importorskip("mcp")

from mcp import Client, StdioServerParameters  # noqa: E402

from conftest import FAKE_PM, REPO, SERVER_DIR  # noqa: E402

RUN_SCRIPT = SERVER_DIR / "run_polymesher_mcp.py"
MAX_WAIT = 3


def _params(tmp_path) -> StdioServerParameters:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PM_MCP_", "FAKE_PM_"))}
    env.update({
        "PM_MCP_WORK_DIR": str(tmp_path / "work"), "PM_MCP_STATE_DIR": str(tmp_path / "state"),
        "PM_MCP_POLYMESHER_PREFIX": json.dumps([sys.executable, str(FAKE_PM)]),
        "PM_MCP_MAX_WAIT": str(MAX_WAIT), "PM_MCP_SYNC_BUDGET": "20", "PM_MCP_PRIORITY": "normal",
        "PM_MCP_MAX_THREADS": "2", "PYTHONUTF8": "1",
        "FAKE_PM_DELAY": "0.01", "FAKE_PM_SLEEP": "5",   # ağ ~5 sn sürer: wait_job en az bir kez max_wait'te kesilir
    })
    return StdioServerParameters(command=sys.executable, args=["-I", str(RUN_SCRIPT), "--repo", str(REPO)], env=env,
                                 cwd=str(tmp_path))


def test_stdio_full_flow(tmp_path):
    (tmp_path / "work").mkdir()
    (tmp_path / "work" / "kutu.step").write_text("ISO-10303-21; fake\n", encoding="utf-8")
    params = _params(tmp_path)
    marks: dict = {}

    async def main():
        t_launch = time.monotonic()
        async with Client(params) as c:
            tools = (await c.list_tools()).tools
            marks["startup"] = time.monotonic() - t_launch
            names = {t.name for t in tools}
            assert len(tools) == 31 and {"start_mesh_job", "wait_job", "get_mesh_result"} <= names
            assert c.instructions and "wait_job" in c.instructions
            t_flow = time.monotonic()

            async def call(name, args=None):
                r = await c.call_tool(name, args or {})
                assert not r.is_error, (name, [getattr(x, "text", x) for x in r.content])
                return r.structured_content

            info = await call("server_info")
            assert info["limits"]["max_wait_sec"] == MAX_WAIT and info["polymesher"]["dev_prefix"]
            cc = await call("create_cfg", {"path": "kutu.cfg", "geometry": "kutu.step",
                                           "patches": [{"name": "giris", "type": "inlet", "faces": [1]}]})
            assert cc["validation"]["ok"], cc["validation"]
            h = await call("start_mesh_job", {"cfg_path": "kutu.cfg"})
            jid = h["job_id"]
            waits = []
            fin = None
            for _ in range(20):
                t0 = time.monotonic()
                s = await call("wait_job", {"job_id": jid, "timeout_sec": 120})
                waits.append(time.monotonic() - t0)
                if s["finished"]:
                    fin = s
                    break
            assert fin is not None and fin["state"] == "done", fin
            assert max(waits) <= MAX_WAIT + 2, waits
            assert len(waits) >= 2, "iş wait_job'u en az bir kez max_wait'te kesmeliydi"
            mr = await call("get_mesh_result", {"job_id": jid})
            assert mr["verdict"] in ("valid", "valid_limits_exceeded") and mr["mesh"]["cells"]
            q = await call("check_mesh_quality", {"case_path": mr["source"]["foam_case"], "metrics": ["of_skewness"],
                                                   "wait_sec": 20})
            if "pending_job_id" in q:
                for _ in range(10):
                    s = await call("wait_job", {"job_id": q["pending_job_id"], "timeout_sec": 5})
                    if s["finished"]:
                        break
                q = await call("get_job_result", {"job_id": q["pending_job_id"]})
            assert q["mesh"]["cells"] == 12
            marks["flow"] = time.monotonic() - t_flow
            marks["waits"] = waits

    anyio.run(main)
    assert marks["startup"] < 3.0, f"başlatma {marks['startup']:.2f} sn (hedef < 3 sn)"
    assert marks["flow"] < 30.0, f"akış {marks['flow']:.1f} sn"
    print(f"\nstdio: startup={marks['startup']:.2f}s flow={marks['flow']:.1f}s waits={[round(w, 1) for w in marks['waits']]}")
