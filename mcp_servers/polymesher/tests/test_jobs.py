from __future__ import annotations

import json
import os
import signal
import sys
import time
from pathlib import Path

import pytest

from polymesher_mcp import procutil
from polymesher_mcp.errors import PmMcpError
from polymesher_mcp.jobs import JobSpec, JobStore, read_json, write_json_atomic

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="POSIX süreç testleri")

CFG_TEXT = "geometry geometry.step\nminSize 0.1\nmaxSize 1\noutput openfoam foamCase\noutput fluent mesh.msh\n"


def make_case(cfg, name="vaka") -> Path:
    d = cfg.work_dir / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "geometry.step").write_text("ISO-10303-21;\n")
    (d / "case.cfg").write_text(CFG_TEXT)
    return d


def mesh_spec(cfg, case: Path, **kw) -> JobSpec:
    return JobSpec(kind="mesh", cmd=cfg.polymesher_cmd("case.cfg"), cwd=case, label="test",
                   outputs={"foam_case": str(case / "foamCase")}, locks=[str(case / "foamCase"), str(case / "mesh.msh")],
                   child_image=cfg.exe_image, **kw)


def wait_state(store, job_id, states, timeout=30.0):
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        r = store.get(job_id)
        if r.state in states:
            return r
        time.sleep(0.1)
    raise AssertionError(f"{job_id} durumu {states} olmadı: {store.get(job_id)}")


def wait_child(store, job_id, timeout=15.0) -> int:
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        rn = read_json(store.root / job_id / "runner.json") or {}
        if rn.get("child_pid"):
            return rn["child_pid"]
        time.sleep(0.05)
    raise AssertionError("child_pid yazılmadı")


def wait_dead(pid, timeout=10.0) -> bool:
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        if not procutil.pid_alive(pid):
            return True
        time.sleep(0.05)
    return False


# --------------------------------------------------------------------------------------------- yaşam döngüsü
def test_lifecycle_start_running_done(cfg, store, fake_env):
    fake_env(delay=0.03)
    case = make_case(cfg)
    rec = store.start(mesh_spec(cfg, case, env_extra={"PM_DIAG": "1"}))
    assert rec.state == "running"
    assert rec.kind == "mesh" and rec.label == "test"
    assert rec.survives_client_exit is True
    assert rec.runner_pid
    assert store.running_count() == 1
    r = wait_state(store, rec.job_id, {"done", "error"})
    assert r.state == "done", r
    assert r.exit_code == 0 and r.ended_at and r.elapsed_s > 0
    assert store.running_count() == 0
    lines, first, total = store.read_log(rec.job_id)
    assert first == 1 and total == len(lines) > 10
    assert any(ln.startswith("RESULT:") for ln in lines)
    assert "[FAKE] env PM_DIAG=1" in lines
    tail, first, total2 = store.read_log(rec.job_id, tail=3)
    assert len(tail) == 3 and first == total2 - 2 and tail[-1] == lines[-1]
    part, first, _ = store.read_log(rec.job_id, from_line=2, tail=2)
    assert part == lines[1:3] and first == 2
    assert (case / "foamCase" / "constant" / "polyMesh" / "owner").is_file()
    assert (case / "foamCase" / "polyMesher_kayit.json").is_file()
    assert (case / "mesh.msh").is_file()
    # list
    assert [j.job_id for j in store.list()] == [rec.job_id]
    assert store.list(state="running") == []
    assert store.list(kind="quality") == []


def test_nonzero_exit_is_error(cfg, store, fake_env):
    fake_env(rc=3)
    case = make_case(cfg)
    rec = store.start(mesh_spec(cfg, case))
    r = wait_state(store, rec.job_id, {"done", "error"})
    assert r.state == "error" and r.exit_code == 3
    assert "3" in r.reason


def test_cancel_mid_run(cfg, store, fake_env):
    fake_env(delay=0.3)
    case = make_case(cfg)
    rec = store.start(mesh_spec(cfg, case))
    child = wait_child(store, rec.job_id)
    assert procutil.pid_alive(child)
    t0 = time.monotonic()
    r = store.cancel(rec.job_id)
    assert time.monotonic() - t0 < 8
    assert r.state == "cancelled", r
    assert wait_dead(child), "polyMesher (sahte) süreci hâlâ yaşıyor"
    assert wait_dead(rec.runner_pid)
    assert store.running_count() == 0
    # bitmiş işi yeniden iptal etmek durumu değiştirmez
    assert store.cancel(rec.job_id).state == "cancelled"


def test_lost_when_runner_killed(cfg, store, fake_env):
    fake_env(delay=0.04)
    case = make_case(cfg)
    rec = store.start(mesh_spec(cfg, case))
    child = wait_child(store, rec.job_id)
    os.kill(rec.runner_pid, signal.SIGKILL)
    r = wait_state(store, rec.job_id, {"lost"}, timeout=10)
    assert r.state == "lost" and r.reason
    assert store.running_count() == 0
    # çocuk log.txt'ye doğrudan yazdığı için log sonuna kadar dolar (karar logdan okunabilir)
    assert wait_dead(child, timeout=30)
    lines, _, _ = store.read_log(rec.job_id)
    assert any(ln.startswith("RESULT:") for ln in lines)
    assert store.get(rec.job_id).state == "lost"


def test_lost_by_stale_heartbeat(cfg, store, fake_env):
    fake_env()
    case = make_case(cfg)
    rec = store.start(mesh_spec(cfg, case))
    wait_state(store, rec.job_id, {"done"})
    d = store.root / rec.job_id
    rn = read_json(d / "runner.json")
    from polymesher_mcp import procutil as _pu
    for _ in range(100):                       # yürütücü exit.json'dan sonra birkaç ms daha yaşayabilir
        if not _pu.pid_alive(rn.get("runner_pid")):
            break
        time.sleep(0.05)
    os.remove(d / "exit.json")
    rn["heartbeat_ts"] = time.time() - 60
    write_json_atomic(d / "runner.json", rn)
    assert store.get(rec.job_id).state == "lost"


def test_restart_visibility(cfg, make_cfg, store, fake_env):
    fake_env(delay=0.05)
    case = make_case(cfg)
    rec = store.start(mesh_spec(cfg, case))
    # yeni yapılandırma + yeni JobStore (sunucu yeniden başlatıldı / başka istemci)
    cfg2 = make_cfg()
    other = JobStore(cfg2)
    r = other.get(rec.job_id)
    assert r.state == "running" and r.job_id == rec.job_id and r.cmd == rec.cmd
    assert other.running_count() == 1
    r = wait_state(other, rec.job_id, {"done"})
    assert store.get(rec.job_id).state == "done"


def test_max_jobs_refusal(cfg, store, fake_env):
    fake_env(delay=0.3)
    a = make_case(cfg, "a")
    b = make_case(cfg, "b")
    store.start(mesh_spec(cfg, a))
    with pytest.raises(PmMcpError) as ei:
        store.start(mesh_spec(cfg, b))
    assert ei.value.code == "max_jobs"
    assert "en fazla 1" in ei.value.message_tr


def test_output_lock_refusal(make_cfg, fake_env):
    cfg = make_cfg(PM_MCP_MAX_JOBS="3")
    store = JobStore(cfg)
    try:
        fake_env(delay=0.3)
        a = make_case(cfg, "a")
        store.start(mesh_spec(cfg, a))
        spec = mesh_spec(cfg, a)
        spec.locks = [str(a / "foamCase" / "constant")]
        with pytest.raises(PmMcpError) as ei:
            store.start(spec)
        assert ei.value.code == "lock_conflict"
        # reddedilen işin klasörü kalmaz
        assert len(store.list(limit=0)) == 1
        b = make_case(cfg, "b")
        r = store.start(mesh_spec(cfg, b))
        assert r.state == "running"
        assert store.running_count() == 2
    finally:
        from conftest import _cleanup
        _cleanup(store)


def test_max_runtime(cfg, store, fake_env):
    fake_env(delay=0.3)
    case = make_case(cfg)
    rec = store.start(mesh_spec(cfg, case, max_runtime_sec=1.0))
    child = wait_child(store, rec.job_id)
    r = wait_state(store, rec.job_id, {"done", "error", "cancelled"}, timeout=15)
    assert r.state == "error"
    assert "süre" in r.reason
    assert wait_dead(child)


def test_worker_kind_job_dir_placeholder(cfg, store):
    code = "import json,sys; open(sys.argv[1],'w').write(json.dumps({'ok': True}))"
    spec = JobSpec(kind="quality", cmd=[sys.executable, "-c", code, "{job_dir}/result.json"], cwd=cfg.work_dir,
                   result_file="result.json", child_image="python.exe")
    rec = store.start(spec)
    r = wait_state(store, rec.job_id, {"done", "error"})
    assert r.state == "done", (r, store.read_log(rec.job_id))
    assert r.result_path and json.loads(Path(r.result_path).read_text()) == {"ok": True}
    assert "{job_dir}" not in " ".join(r.cmd)


def test_disallowed_command_and_env(cfg, store):
    with pytest.raises(PmMcpError) as ei:
        store.start(JobSpec(kind="mesh", cmd=["/bin/echo", "x"], cwd=cfg.work_dir))
    assert ei.value.code == "not_allowed"
    with pytest.raises(PmMcpError) as ei:
        store.start(JobSpec(kind="mesh", cmd=cfg.polymesher_cmd("a.cfg"), cwd=cfg.work_dir,
                            env_extra={"PATH": "/tmp"}))
    assert ei.value.code == "not_allowed"
    with pytest.raises(PmMcpError):
        store.start(JobSpec(kind="bogus", cmd=cfg.polymesher_cmd("a.cfg"), cwd=cfg.work_dir))  # type: ignore[arg-type]
    with pytest.raises(PmMcpError):
        store.start(JobSpec(kind="mesh", cmd=cfg.polymesher_cmd("a.cfg"), cwd=cfg.work_dir / "yok"))
    assert store.list(limit=0) == []


def test_bad_job_ids(store):
    for jid in ("../etc", "20260101-000000-zzzz", "20260101-000000-abcd", ""):
        with pytest.raises(PmMcpError) as ei:
            store.get(jid)
        assert ei.value.code == "not_found"


def test_start_failure_recorded(make_cfg):
    cfg = make_cfg(PM_MCP_POLYMESHER_PREFIX=json.dumps(["/nonexistent/polyMesher"]))
    store = JobStore(cfg)
    rec = store.start(JobSpec(kind="mesh", cmd=cfg.polymesher_cmd("a.cfg"), cwd=cfg.work_dir))
    r = wait_state(store, rec.job_id, {"error"})
    assert "başlatılamadı" in r.reason
    lines, _, _ = store.read_log(rec.job_id)
    assert any("HATA" in ln for ln in lines)


def test_prune(make_cfg, fake_env):
    cfg = make_cfg(PM_MCP_KEEP_DAYS="10")
    store = JobStore(cfg)
    fake_env()
    case = make_case(cfg)
    old = store.start(mesh_spec(cfg, case))
    wait_state(store, old.job_id, {"done"})
    new = store.start(mesh_spec(cfg, case))
    wait_state(store, new.job_id, {"done"})
    ex = read_json(store.root / old.job_id / "exit.json")
    ex["ended_ts"] = time.time() - 40 * 86400
    write_json_atomic(store.root / old.job_id / "exit.json", ex)
    assert store.prune() == 1
    assert [j.job_id for j in store.list(limit=0)] == [new.job_id]


def test_image_matching():
    m = procutil.image_matches
    assert m("polyMesher.exe", ("polyMesher.exe",))
    assert m("POLYMESHER.EXE", ("polyMesher",))
    assert m("python3.13", ("python.exe",))
    assert m("pythonw.exe", ("python",))
    assert not m("notepad.exe", ("polyMesher.exe", "python.exe"))
    assert not m(None, ("python",))


def test_kill_tree_identity_guard():
    import subprocess
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"], stdin=subprocess.DEVNULL,
                         start_new_session=True)
    procutil.register(p)
    try:
        assert procutil.image_name(p.pid)
        assert procutil.kill_tree(p.pid, ("polyMesher.exe",)) is False
        assert procutil.pid_alive(p.pid)
        assert procutil.kill_tree(p.pid, ("python.exe",)) is True
        assert not procutil.pid_alive(p.pid)
    finally:
        if p.poll() is None:
            p.kill()
