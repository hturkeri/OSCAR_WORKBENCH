"""Dosya kipi: kilit edinme / bayat devralma / locked; yükle-işle-kaydet; hatada dosya değişmez; canlıda açık
projeye yazma reddi."""
from __future__ import annotations

import json
import os
import time

import pytest

from wbmcp_support import dead_pid, write_session_file
from workbench_mcp import filemode, procutil
from workbench_mcp.errors import WbMcpError


@pytest.fixture
def prj(cfg):
    res = filemode.create_project(cfg, cfg.work_dir / "proje.wbpj")
    return cfg.work_dir / "proje.wbpj" if res else None


def _write_lock(path, **info):
    lp = filemode.lock_path(path)
    lp.write_text(json.dumps(info), encoding="utf-8")
    return lp


def test_create_project_and_conflict(cfg, prj):
    data = json.loads(prj.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    with pytest.raises(WbMcpError) as ei:
        filemode.create_project(cfg, prj)
    assert ei.value.code == "conflict"
    assert filemode.create_project(cfg, prj, overwrite=True)["path"] == str(prj)
    assert not filemode.lock_path(prj).exists()


def test_lock_acquire_release(cfg, prj):
    info = filemode.acquire_lock(cfg, prj)
    assert info["pid"] == os.getpid() and filemode.lock_path(prj).exists()
    with pytest.raises(WbMcpError) as ei:
        filemode.acquire_lock(cfg, prj, timeout=0.3)
    assert ei.value.code == "locked"
    assert filemode.release_lock(prj)
    assert not filemode.lock_path(prj).exists()


def test_stale_lock_taken_over(cfg, prj):
    # sahibi ölü süreç
    _write_lock(prj, pid=dead_pid(), ctime=None, purpose="write", job_id=None, ts=time.time())
    filemode.acquire_lock(cfg, prj, timeout=0.5)
    filemode.release_lock(prj)
    # sahibi yaşıyor ama 120 sn'den eski
    _write_lock(prj, pid=os.getppid(), ctime=procutil.process_ctime(os.getppid()), purpose="write", job_id=None,
                ts=time.time() - 500)
    filemode.acquire_lock(cfg, prj, timeout=0.5)
    filemode.release_lock(prj)


def test_live_foreign_lock_locked(cfg, prj):
    _write_lock(prj, pid=os.getppid(), ctime=procutil.process_ctime(os.getppid()), purpose="write", job_id=None,
                ts=time.time())
    t0 = time.monotonic()
    with pytest.raises(WbMcpError) as ei:
        filemode.acquire_lock(cfg, prj, timeout=0.5)
    assert ei.value.code == "locked" and time.monotonic() - t0 >= 0.4
    assert not filemode.release_lock(prj)            # bizim değil
    assert filemode.lock_path(prj).exists()


def test_job_lock_fails_fast_and_stale_after_exit(cfg, prj):
    jd = cfg.jobs_dir / "20261205-120000-abcd"
    jd.mkdir(parents=True)
    (jd / "launch.json").write_text(json.dumps({"worker_pid": os.getppid(),
                                                "worker_ctime": procutil.process_ctime(os.getppid())}))
    _write_lock(prj, pid=os.getpid(), ctime=None, purpose="job", job_id=jd.name, ts=time.time())
    t0 = time.monotonic()
    with pytest.raises(WbMcpError) as ei:
        filemode.acquire_lock(cfg, prj, timeout=5)
    assert ei.value.code == "locked" and time.monotonic() - t0 < 1.0
    assert "güncelleme işi" in ei.value.message_tr
    assert filemode.running_job_for(cfg, prj) == jd.name
    (jd / "exit.json").write_text(json.dumps({"state": "done"}))
    assert filemode.running_job_for(cfg, prj) is None
    filemode.acquire_lock(cfg, prj, timeout=0.5)       # bayat iş kilidi devralınır
    filemode.release_lock(prj)


def test_write_op_load_execute_save(cfg, prj):
    env, project, saved = filemode.write_op(cfg, prj, "add_system", {"template_id": "fluid_flow_corrected", "title": "Akış"})
    assert saved and env["changed"] and env["result"]["system"]["letter"] == "A"
    data = json.loads(prj.read_text(encoding="utf-8"))
    assert json.dumps(data, ensure_ascii=False).count("Akış") >= 1
    env = filemode.read_op(cfg, prj, "describe", {"detail": "brief"})
    assert env["result"]["counts"]["systems"] == 1
    assert not filemode.lock_path(prj).exists()


def test_error_leaves_file_unchanged(cfg, prj):
    filemode.write_op(cfg, prj, "add_system", {"template_id": "fluid_flow_corrected"})
    before = prj.read_bytes()
    from workbench.core.remote_ops import RemoteOpError
    with pytest.raises(RemoteOpError) as ei:
        filemode.write_op(cfg, prj, "connect", {"src": "A5", "dst": "A1"})     # Sonuçlar -> Geometri: kural
    assert ei.value.code in ("rule", "invalid")
    with pytest.raises(RemoteOpError):
        filemode.write_op(cfg, prj, "add_system", {"template_id": "yok_boyle"})
    with pytest.raises(RemoteOpError) as ei:
        filemode.write_op(cfg, prj, "add_system", {"template_id": "fluid_flow_corrected", "bilinmeyen": 1})
    assert ei.value.code == "invalid"
    assert prj.read_bytes() == before
    assert not filemode.lock_path(prj).exists()


def test_apply_ops_atomic_and_dry_run(cfg, prj):
    before = prj.read_bytes()
    ops = [{"action": "add_system", "args": {"template_id": "mesh", "as": "m"}},
           {"action": "add_system", "args": {"template_id": "mihad_corrected", "transfer_from": "$m:mesh"}}]
    res, _p, saved = filemode.apply_ops(cfg, prj, ops, atomic=True, dry_run=True)
    assert not saved and res["dry_run"] and prj.read_bytes() == before
    from workbench.core.remote_ops import RemoteOpError
    with pytest.raises(RemoteOpError):
        filemode.apply_ops(cfg, prj, ops + [{"action": "delete_system", "args": {"system": "Z"}}], atomic=True,
                           dry_run=False)
    assert prj.read_bytes() == before
    res, _p, saved = filemode.apply_ops(cfg, prj, ops, atomic=True, dry_run=False)
    assert saved and res["ok"] and res["applied"] == 2


def test_write_refused_when_open_live(cfg, prj):
    write_session_file(cfg, os.getpid(), str(prj))
    before = prj.read_bytes()
    with pytest.raises(WbMcpError) as ei:
        filemode.write_op(cfg, prj, "add_system", {"template_id": "geometry"})
    assert ei.value.code == "conflict" and "MiHAD" in ei.value.message_tr
    assert prj.read_bytes() == before
    assert not filemode.lock_path(prj).exists()
