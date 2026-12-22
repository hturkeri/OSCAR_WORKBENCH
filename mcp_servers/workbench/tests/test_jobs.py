"""Dosya kipi güncelleme işleri uçtan uca (MTAGWB_FAKE_ENGINES=1, gerçek `--job` işçi alt süreci)."""
from __future__ import annotations

import json
import time

import pytest

pytest.importorskip("mcp")

from wbmcp_support import call, run_client, text_of  # noqa: E402
from workbench_mcp import filemode, jobs, procutil  # noqa: E402


async def _setup(c, name="is.wbpj"):
    prj = (await call(c, "create_project", {"path": name})).structured_content["project_path"]
    await call(c, "add_system", {"template_id": "fluid_flow_corrected", "project": prj})
    await call(c, "set_cell_settings", {"cell": "A1", "settings": {"pcad": "model.pcad"}, "project": prj})
    return prj


async def _wait(c, uid, rounds=40):
    for _ in range(rounds):
        s = (await call(c, "get_update_status", {"update_id": uid, "wait_sec": 3})).structured_content
        if s["finished"]:
            return s
    raise AssertionError("iş bitmedi")


def test_update_job_end_to_end(make_cfg):
    cfg = make_cfg(WB_MCP_MAX_WAIT="3")

    async def body(c):
        prj = await _setup(c)
        t0 = time.monotonic()
        u = (await call(c, "update", {"scope": "project", "project": prj})).structured_content
        uid = u["update_id"]
        assert u["mode"] == "file" and jobs.JOB_ID_RE.match(uid) and "get_update_status" in u["hint_tr"]
        assert u["label_tr"]
        s = (await call(c, "get_update_status", {"update_id": uid, "wait_sec": 99})).structured_content
        if not s["finished"]:
            assert s.get("clamped_to_sec") == 3
        fin = await _wait(c, uid)
        assert fin["state"] == "done" and fin["ok"], fin
        assert set(fin["cells"].values()) == {"uptodate"}, fin["cells"]
        assert fin["result"]["project"]["counts"]["systems"] == 1
        assert fin["log"] and time.monotonic() - t0 < 30
        # update_id olmadan: projenin son işi
        s2 = (await call(c, "get_update_status", {"project": prj})).structured_content
        assert s2["update_id"] == uid
        d = (await call(c, "describe_project", {"project": prj, "detail": "brief"})).structured_content
        assert set(d["state_summary"]) == {"uptodate"}
        return prj
    prj = run_client(cfg, body)
    assert not filemode.lock_path(prj).exists()
    data = json.loads(open(prj, encoding="utf-8").read())
    assert "uptodate" in json.dumps(data)


def test_locked_during_job_and_cancel(make_cfg, monkeypatch):
    monkeypatch.setenv("MTAGWB_FAKE_DELAY", "4")
    cfg = make_cfg(WB_MCP_MAX_WAIT="5")

    async def body(c):
        prj = await _setup(c)
        other = await _setup(c, "diger.wbpj")
        u = (await call(c, "update", {"scope": "project", "project": prj})).structured_content
        uid = u["update_id"]
        t0 = time.monotonic()
        r = await call(c, "add_system", {"template_id": "geometry", "project": prj}, ok=False)
        assert "[locked]" in text_of(r) and time.monotonic() - t0 < 3
        d = (await call(c, "describe_project", {"project": prj})).structured_content
        assert d["job_running"] == uid
        r = await call(c, "update", {"scope": "project", "project": other}, ok=False)
        assert "[busy]" in text_of(r)                                     # WB_MCP_MAX_JOBS=1
        time.sleep(1.0)
        cz = (await call(c, "cancel_update", {"update_id": uid})).structured_content
        assert cz["cancel_requested"]
        fin = await _wait(c, uid)
        assert fin["state"] == "cancelled", fin
        assert not filemode.lock_path(prj).exists()
        await call(c, "add_system", {"template_id": "geometry", "project": prj})
        return True
    assert run_client(cfg, body)


def test_worker_killed_lost_and_lock_taken_over(make_cfg, monkeypatch, store):
    monkeypatch.setenv("MTAGWB_FAKE_DELAY", "20")
    cfg = make_cfg()

    async def body(c):
        prj = await _setup(c)
        u = (await call(c, "update", {"scope": "project", "project": prj})).structured_content
        return prj, u["update_id"]
    prj, uid = run_client(cfg, body)
    st = jobs.JobStore(cfg)
    launch = jobs.read_json(cfg.jobs_dir / uid / "launch.json")
    time.sleep(1.0)
    assert st.state_of(uid) == "running"
    assert procutil.kill_tree(int(launch["worker_pid"]), ("python",))
    for _ in range(20):
        if st.state_of(uid) == "lost":
            break
        time.sleep(0.2)
    s = st.status(uid)
    assert s["state"] == "lost" and s["finished"] and "kilidi" in s["hint_tr"]
    assert filemode.lock_path(prj).exists() and filemode.running_job_for(cfg, prj) is None
    filemode.acquire_lock(cfg, prj, timeout=1.0)                         # bayat iş kilidi devralınır
    filemode.release_lock(prj)
    c = st.cancel(uid)
    assert c["state"] == "cancelled"


def test_force_cancel_kills_worker(make_cfg, monkeypatch):
    monkeypatch.setenv("MTAGWB_FAKE_DELAY", "30")
    monkeypatch.setattr(jobs, "FORCE_GRACE_SEC", 0.5)
    cfg = make_cfg()

    async def body(c):
        prj = await _setup(c)
        u = (await call(c, "update", {"scope": "project", "project": prj})).structured_content
        time.sleep(0.3)
        return prj, u["update_id"]
    prj, uid = run_client(cfg, body)
    st = jobs.JobStore(cfg)
    # işçi daha cancel.request'i görmeden zorla: FORCE_GRACE_SEC sonra öldürülür (sahte motor gecikmesi iptal
    # edilebilir olduğundan bu yarışta işçi kendisi de bitebilir: iki sonuç da 'cancelled')
    s = st.cancel(uid, force=True)
    for _ in range(40):
        s = st.status(uid)
        if s["finished"]:
            break
        time.sleep(0.25)
    assert s["state"] == "cancelled", s
    assert not filemode.lock_path(prj).exists()


def test_prune_and_ids(cfg):
    st = jobs.JobStore(cfg)
    d = cfg.jobs_dir / "20200101-000000-abcd"
    d.mkdir(parents=True)
    jobs.write_json(d / "job.json", {"job_id": d.name, "project_path": "x", "created_ts": 0})
    jobs.write_json(d / "exit.json", {"state": "done", "ended_ts": 0})
    assert st.ids() == [d.name] and st.state_of(d.name) == "done"
    with pytest.raises(Exception):
        st.job_dir("../../x")
    assert st.prune() == 1 and not d.exists()


def test_read_json_retries_on_transient_lock(tmp_path, monkeypatch):
    """Windows: işçi durum.json'u yenilerken okuma PermissionError verirse yeniden denenir (yanlış 'lost' olmasın)."""
    from pathlib import Path
    p = tmp_path / "durum.json"
    p.write_text(json.dumps({"heartbeat_ts": 1.0}), encoding="utf-8")
    real = Path.read_text
    n = {"k": 0}

    def flaky(self, *a, **k):
        if self == p and n["k"] < 2:
            n["k"] += 1
            raise PermissionError(13, "kilitli")
        return real(self, *a, **k)
    monkeypatch.setattr(Path, "read_text", flaky)
    assert jobs.read_json(p) == {"heartbeat_ts": 1.0} and n["k"] == 2
    assert jobs.read_json(tmp_path / "yok.json") is None
