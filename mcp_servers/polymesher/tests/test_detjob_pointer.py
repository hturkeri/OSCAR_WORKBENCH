"""Canlı izleme (docs/CANLI_IZLEME_PLAN.md §7, §9 D-6): polymesher MCP ağ işleri ortak ayrık iş sözleşmesine uyar.

* start(kind="mesh") -> job.json'da detjob/1 alanları, <cfg klasörü>/.detjob/active.json işaretçisi, runner.json watch.
* detjob.find_active(<cfg klasörü>) işi running görür (ortak kitaplık varsa).
* Çapada başka uygulamanın etkin işi varsa işaretçi ezilmez (lock_conflict).
* open_gui(watch_job=...) / open_gui(path=<cfg klasörü>) arayüzü DETJOB_WATCH ile açar.
"""
from __future__ import annotations

import asyncio
import sys
import time
from pathlib import Path

import pytest

from polymesher_mcp.errors import PmMcpError
from polymesher_mcp.jobs import _load_detjob, read_json

from test_jobs import make_case, mesh_spec, wait_state

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="POSIX süreç testleri")


def _dj():
    dj = _load_detjob()
    if dj is None or not hasattr(dj, "find_active"):
        pytest.skip("ortak detjob kitaplığı yok")
    return dj


def test_mesh_job_writes_detjob_fields_and_pointer(cfg, store, fake_env):
    fake_env(delay=0.05)
    case = make_case(cfg)
    rec = store.start(mesh_spec(cfg, case))
    d = store.root / rec.job_id
    job = read_json(d / "job.json")
    assert job["kind"] == "mesh"                      # polymesher_mcp türü korunur
    assert job["schema"] == "detjob/1" and job["tool"] == "polymesher"
    assert job["owner"]["app"] == "polymesher_mcp" and job["title"] == "test"
    assert job["anchor"] == str(case)
    (st,) = job["steps"]
    assert st["argv"] == job["cmd"] and st["log"] == str(d / "log.txt") and st["role"] == "main"
    ptr = read_json(case / ".detjob" / "active.json")
    assert ptr == {"schema": "detjob/1", "job_id": rec.job_id, "job_dir": str(d)}
    launch = read_json(d / "launch.json")
    assert launch["survives_parent_exit"] is True
    r = wait_state(store, rec.job_id, {"done", "error"})
    assert r.state == "done"
    rn = read_json(d / "runner.json")
    assert rn["watch"] == {"role": "main", "name": "polyMesher", "log": str(d / "log.txt")}
    assert rn["step_count"] == 1


def test_light_jobs_have_no_pointer(cfg, store, fake_env):
    from polymesher_mcp.jobs import JobSpec
    case = make_case(cfg, "hafif")
    rec = store.start(JobSpec(kind="tessellate", cmd=cfg.polymesher_cmd("case.cfg"), cwd=case, label="t",
                              child_image=cfg.exe_image))
    wait_state(store, rec.job_id, {"done", "error"})
    assert not (case / ".detjob").exists()
    assert "schema" not in read_json(store.root / rec.job_id / "job.json")


def test_find_active_sees_running_mesh_job(cfg, store, fake_env):
    dj = _dj()
    fake_env(delay=0.3)
    case = make_case(cfg, "izle")
    rec = store.start(mesh_spec(cfg, case))
    job = dj.find_active(case)
    assert job is not None and Path(job.job_dir) == store.root / rec.job_id
    assert job.state in ("starting", "running")
    assert job.tool == "polymesher" and job.owner.get("app") == "polymesher_mcp"
    store.cancel(rec.job_id)
    assert dj.get(store.root / rec.job_id).state in dj.FINISHED


def test_pointer_not_overwritten_when_other_app_job_active(cfg, store, fake_env):
    dj = _dj()
    case = make_case(cfg, "dolu")
    other = dj.start_chain(case, [dj.Step(name="uyku", argv=[sys.executable, "-c", "import time; time.sleep(30)"],
                                          cwd=str(case))],
                           tool="polymesher", title="GUI koşusu", owner={"app": "polymesher_gui"})
    try:
        t0 = time.monotonic()
        while not dj.get(other.job_dir).active() and time.monotonic() - t0 < 10:
            time.sleep(0.1)
        with pytest.raises(PmMcpError) as ei:
            store.start(mesh_spec(cfg, case))
        assert ei.value.code == "lock_conflict"
        assert read_json(case / ".detjob" / "active.json")["job_dir"] == str(other.job_dir)
        assert store.list(limit=5) == []              # yarım iş klasörü kalmaz
    finally:
        dj.wait(dj.cancel(dj.get(other.job_dir), force=True), timeout=15)


def test_open_gui_watch_job_sets_env(tmp_path, monkeypatch, make_cfg, fake_env):
    from mcp import Client
    from polymesher_mcp.jobs import JobStore
    from polymesher_mcp.server import build_server
    stub = tmp_path / "gui_stub.py"
    marker = tmp_path / "izle.txt"
    stub.write_text("import os\nopen(%r,'a').write(os.environ.get('DETJOB_WATCH','-') + '\\n')\n" % str(marker))
    monkeypatch.setenv("PM_MCP_GUI_SCRIPT", str(stub))
    monkeypatch.setenv("DETJOB_WATCH", "/eski/deger")       # sunucunun ortamındaki değer çocuğa sızmamalı
    cfg = make_cfg()
    fake_env(delay=0.01)
    case = make_case(cfg, "gui")
    store = JobStore(cfg)
    rec = store.start(mesh_spec(cfg, case))
    wait_state(store, rec.job_id, {"done", "error"})
    jd = str(store.root / rec.job_id)

    async def body():
        async with Client(build_server(cfg)) as c:
            r = await c.call_tool("open_gui", {"watch_job": rec.job_id})
            assert not r.is_error, r.content
            assert r.structured_content["watch_job_dir"] == jd
            r = await c.call_tool("open_gui", {"path": str(case)})          # cfg klasörü -> active.json
            assert not r.is_error, r.content
            assert r.structured_content["watch_job_dir"] == jd
            empty = cfg.work_dir / "bos"
            empty.mkdir()
            r = await c.call_tool("open_gui", {"path": str(empty)})
            assert r.is_error and "izlenecek" in " ".join(getattr(x, "text", "") for x in r.content)
            r = await c.call_tool("open_gui", {"watch_job": "20990101-000000-abcd"})
            assert r.is_error
    asyncio.run(body())
    for _ in range(100):
        if marker.exists() and len(marker.read_text().splitlines()) >= 2:
            break
        time.sleep(0.1)
    assert marker.read_text().splitlines() == [jd, jd]


def test_start_mesh_job_pointer_via_tool(make_cfg, fake_env):
    """start_mesh_job sonrası <cfg klasörü>/.detjob/active.json var; ipucu open_gui(watch_job) önerir."""
    import anyio
    from mcp import Client
    from polymesher_mcp.server import build_server
    cfg = make_cfg(PM_MCP_MAX_WAIT="6", PM_MCP_MAX_THREADS="2")
    (cfg.work_dir / "box.step").write_text("ISO-10303-21; fake step\n", encoding="utf-8")
    fake_env(delay=0.02)

    async def main():
        async with Client(build_server(cfg)) as c:
            r = await c.call_tool("create_cfg", {"path": "box.cfg", "geometry": "box.step", "patches": [
                {"name": "inlet", "type": "inlet", "faces": [1]}]})
            assert not r.is_error, r.content
            r = await c.call_tool("start_mesh_job", {"cfg_path": "box.cfg", "label": "ptr", "auto_tune": False})
            assert not r.is_error, r.content
            h = r.structured_content
            assert f"watch_job='{h['job_id']}'" in h["hint_tr"] and "open_gui(path=" in h["hint_tr"]
            ptr = read_json(cfg.work_dir / ".detjob" / "active.json")
            assert ptr["job_id"] == h["job_id"]
            dj = _load_detjob()
            if dj is not None and hasattr(dj, "find_active"):
                j = dj.find_active(cfg.work_dir, include_uncollected=True) or dj.latest(cfg.work_dir)
                assert j is not None and j.job_id == h["job_id"]
            for _ in range(40):
                w = (await c.call_tool("wait_job", {"job_id": h["job_id"], "timeout_sec": 5})).structured_content
                if w["finished"]:
                    break
    anyio.run(main)
