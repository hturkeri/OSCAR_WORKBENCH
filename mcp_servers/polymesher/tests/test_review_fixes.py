# -*- coding: utf-8 -*-
"""Bağımsız inceleme bulgularının (INCELEME.md, 1-8) testleri. Windows ctypes yolları burada çalıştırılamaz; saf
işlevler (FILETIME dönüşümü, /proc/stat ayrıştırma, UNC mantığı) ve POSIX yolları sınanır."""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from polymesher_mcp import jobs as jobsmod
from polymesher_mcp import procutil, results as R, sandbox as sbmod
from polymesher_mcp.errors import PmMcpError
from polymesher_mcp.jobs import JobSpec, JobStore, read_json, write_json_atomic

posix_only = pytest.mark.skipif(sys.platform == "win32", reason="POSIX süreç testleri")
PY_IMG = Path(sys.executable).name


def _sleeper() -> subprocess.Popen:
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], stdin=subprocess.DEVNULL,
                         start_new_session=True)
    procutil.register(p)
    return p


def _mkjob(store: JobStore, jid: str, *, runner=None, launch=None, job_extra=None, age=600.0):
    d = store.root / jid
    d.mkdir(parents=True, exist_ok=True)
    now = time.time()
    job = {"kind": "mesh", "cmd": ["x"], "cwd": str(d), "created_ts": now - age, "child_image": PY_IMG}
    job.update(job_extra or {})
    write_json_atomic(d / "job.json", job)
    if launch is not None:
        write_json_atomic(d / "launch.json", launch)
    if runner is not None:
        write_json_atomic(d / "runner.json", runner)
    return d


# ------------------------------------------------------------------------------------------ 1: pencere bayrakları
def test_spawn_detached_windows_flags(monkeypatch, tmp_path):
    calls = []

    class FakePopen:
        pid = 4242

        def __init__(self, cmd, **kw):
            calls.append(kw["creationflags"])
            if kw["creationflags"] & procutil.CREATE_BREAKAWAY_FROM_JOB and len(calls) == 1:
                raise OSError("breakaway yok")

    monkeypatch.setattr(procutil, "IS_WINDOWS", True)
    monkeypatch.setattr(procutil.subprocess, "Popen", FakePopen)
    pid, ok = procutil.spawn_detached(["x"], tmp_path, {})
    procutil._SPAWNED.pop(4242, None)
    assert pid == 4242 and ok is False and len(calls) == 2
    for fl in calls:
        assert fl & procutil.CREATE_NO_WINDOW and fl & procutil.CREATE_NEW_PROCESS_GROUP
        assert not fl & procutil.DETACHED_PROCESS
    assert calls[0] & procutil.CREATE_BREAKAWAY_FROM_JOB and not calls[1] & procutil.CREATE_BREAKAWAY_FROM_JOB


# ------------------------------------------------------------------------------------------ 2: süreç kimliği
def test_filetime_and_stat_parsing():
    assert procutil.filetime_to_epoch(116444736000000000) == pytest.approx(0.0)
    assert procutil.filetime_to_epoch(116444736000000000 + 10_000_000 * 86400) == pytest.approx(86400.0)
    stat = b"123 (my (weird) name) S 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 987654 20"
    assert procutil.parse_proc_stat_starttime(stat) == 987654
    assert procutil.parse_proc_stat_starttime(b"garbage") is None


@posix_only
def test_process_ctime_and_identity():
    me = os.getpid()
    c = procutil.process_ctime(me)
    if c is None:
        pytest.skip("süreç oluşturulma zamanı bu platformda okunamıyor")
    assert time.time() - 86400 * 365 < c <= time.time() + 1
    assert procutil.ctime_matches(c, procutil.process_ctime(me))
    assert not procutil.ctime_matches(c, c + 5)
    assert procutil.identity_alive(me, c, ())
    assert not procutil.identity_alive(me, c - 1000, ())
    assert not procutil.identity_alive(None, c, ())


@posix_only
def test_kill_tree_refuses_own_and_parent():
    assert procutil.kill_tree(os.getpid(), ()) is False
    assert procutil.kill_tree(os.getppid(), ()) is False


@posix_only
def test_kill_tree_ctime_guard():
    p = _sleeper()
    try:
        ct = procutil.process_ctime(p.pid)
        if ct is None:
            pytest.skip("ctime yok")
        assert procutil.kill_tree(p.pid, (PY_IMG,), ctime=ct - 3600) is False   # PID yeniden kullanımı
        assert procutil.pid_alive(p.pid)
        assert procutil.kill_tree(p.pid, (PY_IMG,), not_after=ct - 3600) is False  # süreç daha sonra başlamış
        assert procutil.pid_alive(p.pid)
        assert procutil.kill_tree(p.pid, (PY_IMG,), ctime=ct) is True
        assert not procutil.pid_alive(p.pid)
    finally:
        if p.poll() is None:
            p.kill()


@posix_only
def test_cancel_lost_job_pid_reuse_does_not_kill(cfg, store):
    victim = _sleeper()
    try:
        vct = procutil.process_ctime(victim.pid)
        if vct is None:
            pytest.skip("ctime yok")
        old = time.time() - 3 * 86400
        # saklı ctime bu PID'ye ait değil (PID yeniden kullanılmış) -> kayıp, öldürme yok
        _mkjob(store, "20261101-120000-beef", runner={"runner_pid": victim.pid, "runner_ctime": vct - 5000,
                                                       "heartbeat_ts": old, "started_ts": old},
               launch={"runner_pid": victim.pid, "launched_ts": old})
        assert store.get("20261101-120000-beef").state == "lost"
        r = store.cancel("20261101-120000-beef")
        time.sleep(0.3)
        assert victim.poll() is None, "ilgisiz süreç öldürüldü"
        assert r.state == "cancelled"
    finally:
        if victim.poll() is None:
            victim.kill()


@posix_only
def test_cancel_lost_job_without_ctime_does_not_kill_child(cfg, store):
    victim = _sleeper()
    try:
        old = time.time() - 3600
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        _mkjob(store, "20261101-120001-beef", runner={"runner_pid": dead.pid, "child_pid": victim.pid,
                                                       "child_image": PY_IMG, "heartbeat_ts": old, "started_ts": old},
               launch={"runner_pid": dead.pid, "launched_ts": old})
        assert store.get("20261101-120001-beef").state == "lost"
        r = store.cancel("20261101-120001-beef")
        time.sleep(0.3)
        assert victim.poll() is None, "ctime saklanmamış kayıp işte süreç öldürülmemeli"
        assert r.state == "cancelled"
    finally:
        if victim.poll() is None:
            victim.kill()


@posix_only
def test_cancel_stalled_job_with_ctime_kills_runner(cfg, store, monkeypatch):
    monkeypatch.setattr(jobsmod, "CANCEL_GRACE_SEC", 0.1)
    monkeypatch.setattr(jobsmod, "HEARTBEAT_SEC", 0.1)
    victim = _sleeper()
    try:
        vct = procutil.process_ctime(victim.pid)
        if vct is None:
            pytest.skip("ctime yok")
        old = time.time() - 120
        _mkjob(store, "20261101-120002-beef", runner={"runner_pid": victim.pid, "runner_ctime": vct,
                                                       "heartbeat_ts": old, "started_ts": old},
               launch={"runner_pid": victim.pid, "launched_ts": old})
        assert store.get("20261101-120002-beef").state == "running"
        r = store.cancel("20261101-120002-beef")
        assert r.state == "cancelled"
        assert procutil.kill_tree(victim.pid, ()) is True   # zaten ölü
        assert victim.poll() is not None
    finally:
        if victim.poll() is None:
            victim.kill()


# ------------------------------------------------------------------------------------------ 3: lost / running
@posix_only
def test_stale_heartbeat_but_alive_stays_running_and_keeps_lock(cfg, store):
    me = os.getpid()
    now = time.time()
    lock = str(cfg.work_dir / "out")
    d = _mkjob(store, "20261201-120000-abcd", job_extra={"locks": [os.path.realpath(lock)]},
               runner={"runner_pid": me, "runner_ctime": procutil.process_ctime(me), "heartbeat_ts": now - 25,
                       "started_ts": now - 600},
               launch={"runner_pid": me, "launched_ts": now - 600})
    rec = store.get("20261201-120000-abcd")
    assert rec.state == "running" and rec.stalled is True
    assert store.running_count() == 1
    case = cfg.work_dir / "vaka"
    case.mkdir(parents=True)
    (case / "geometry.step").write_text("x")
    (case / "case.cfg").write_text("geometry geometry.step\n")
    spec = JobSpec(kind="mesh", cmd=cfg.polymesher_cmd("case.cfg"), cwd=case, locks=[lock], child_image=cfg.exe_image)
    with pytest.raises(PmMcpError) as ei:
        store.start(spec)
    assert ei.value.code in ("lock_conflict", "max_jobs")
    # koşucu gerçekten ölürse lost
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait()
    rn = read_json(d / "runner.json")
    rn.update(runner_pid=dead.pid, runner_ctime=None)
    write_json_atomic(d / "runner.json", rn)
    assert store.get("20261201-120000-abcd").state == "lost"


@posix_only
def test_runner_pid_reuse_is_lost_not_running(cfg, store):
    me = os.getpid()
    now = time.time()
    _mkjob(store, "20261201-120001-abcd",
           runner={"runner_pid": me, "runner_ctime": (procutil.process_ctime(me) or now) - 9999,
                   "heartbeat_ts": now - 100, "started_ts": now - 600},
           launch={"runner_pid": me, "launched_ts": now - 600})
    if procutil.process_ctime(me) is None:
        pytest.skip("ctime yok")
    assert store.get("20261201-120001-abcd").state == "lost"


@posix_only
def test_transient_unreadable_runner_json_stays_running(cfg, store, monkeypatch):
    me = os.getpid()
    now = time.time()
    _mkjob(store, "20261201-120002-abcd",
           runner={"runner_pid": me, "heartbeat_ts": now - 100, "started_ts": now - 600},   # bayat olurdu
           launch={"runner_pid": me, "launched_ts": now - 600})
    real_open = open

    def bad_open(p, *a, **k):
        if str(p).endswith("runner.json"):
            raise PermissionError(13, "paylaşım ihlali")
        return real_open(p, *a, **k)

    monkeypatch.setattr(jobsmod, "open", bad_open, raising=False)
    assert store.get("20261201-120002-abcd").state == "running"
    assert read_json(store.root / "20261201-120002-abcd" / "runner.json", strict=True) is jobsmod._UNREADABLE
    assert read_json(store.root / "20261201-120002-abcd" / "runner.json") is None
    monkeypatch.undo()
    assert store.get("20261201-120002-abcd").state == "running"   # bayat ama koşucu yaşıyor


@posix_only
def test_lost_job_with_live_child_holds_slot_and_lock(cfg, store):
    victim = _sleeper()
    try:
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        now = time.time()
        ct = procutil.process_ctime(victim.pid)
        lock = os.path.realpath(str(cfg.work_dir / "foamCase"))
        _mkjob(store, "20261201-120003-abcd", job_extra={"locks": [lock]},
               runner={"runner_pid": dead.pid, "child_pid": victim.pid, "child_ctime": ct, "child_image": PY_IMG,
                       "heartbeat_ts": now - 100, "started_ts": now - 600},
               launch={"runner_pid": dead.pid, "launched_ts": now - 600})
        assert store.get("20261201-120003-abcd").state == "lost"
        assert [r.job_id for r in store.active()] == ["20261201-120003-abcd"]
        case = cfg.work_dir / "vaka"
        case.mkdir(parents=True)
        (case / "case.cfg").write_text("geometry g.step\n")
        spec = JobSpec(kind="mesh", cmd=cfg.polymesher_cmd("case.cfg"), cwd=case, locks=[lock],
                       child_image=cfg.exe_image)
        with pytest.raises(PmMcpError) as ei:
            store.start(spec)
        assert ei.value.code in ("lock_conflict", "max_jobs")
    finally:
        victim.kill()
        victim.wait()
    assert store.active() == []


# ------------------------------------------------------------------------------------------ 5: UNC / eşlenmiş sürücü
def test_unc_allowed_from_resolved_roots():
    assert sbmod.unc_allowed_for_roots([r"\\server\share\work"]) is True
    assert sbmod.unc_allowed_for_roots(["//server/share/work"]) is True
    assert sbmod.unc_allowed_for_roots([r"C:\work", r"D:\x"]) is False
    assert sbmod.unc_allowed_for_roots([]) is False
    assert sbmod.unc_allowed_for_roots([r"\\?\C:\x"]) is False


def test_mapped_drive_root_resolving_to_unc_allows_unc(cfg, monkeypatch):
    # Z:\ eşlenmiş sürücü: ham kök UNC değil, realpath UNC. Dönen yollar reddedilmemeli.
    monkeypatch.setattr(sbmod, "_norm", lambda p: r"\\server\share\work" if str(p).startswith("Z:") else str(p))
    from dataclasses import replace
    cfg2 = replace(cfg, roots=(replace(cfg.roots[0], path=Path("Z:/work")), *cfg.roots[1:]))
    sb = sbmod.Sandbox(cfg2)
    assert sb._unc_allowed is True
    sbmod.check_path_syntax(r"\\server\share\work\a.cfg", windows=True, unc_allowed=sb._unc_allowed)
    with pytest.raises(PmMcpError):
        sbmod.check_path_syntax(r"\\server\share\work\a.cfg", windows=True, unc_allowed=False)


# ------------------------------------------------------------------------------------------ 6: prepare_case
def _src_case(cfg, text: str, extra_names=()) -> Path:
    src = Path(cfg.work_dir) / "kaynak"
    src.mkdir(parents=True, exist_ok=True)
    (src / "geometry.step").write_text("STEP")
    for n in extra_names:   # POSIX'te bu adlar sıradan dosya adlarıdır; Windows'ta kök / sürücüye göreli yollardır
        (src / n).write_text("X")
    (src / "m.cfg").write_text(text)
    return src / "m.cfg"


@pytest.mark.parametrize("ref", ["\\x.step", "C:x.step"])
def test_prepare_case_rejects_root_and_drive_relative_refs(cfg, sandbox, ref):
    from polymesher_mcp import knowledge
    if not (Path(cfg.mesher_dir) / "polyMesher.cpp").is_file():
        pytest.skip("polyMesher kaynağı yok")
    cfgfile = _src_case(cfg, f"geometry {ref}\n", extra_names=[ref] if sys.platform != "win32" else [])
    r = knowledge.prepare_case(cfg, sandbox, str(cfgfile), "kopya")
    dest = Path(r["dir"])
    miss = [m for m in r["missing"] if m["raw"] == ref]
    assert miss and "kök" in miss[0]["reason_tr"]
    assert ref not in r["copied"]
    assert sorted(p.name for p in Path(cfg.work_dir).iterdir()) == ["kaynak", "kopya"]   # hiçbir şey dışarı yazılmadı
    assert sorted(p.name for p in dest.iterdir()) == ["m.cfg"]


# ------------------------------------------------------------------------------------------ 7: sınırlı log okuma
def test_read_log_bounded_on_large_log(cfg, store, monkeypatch):
    monkeypatch.setattr(jobsmod, "LOG_READ_MAX_BYTES", 20_000)
    _mkjob(store, "20261201-120004-abcd")
    log = store.root / "20261201-120004-abcd" / "log.txt"
    n = 100_000
    with open(log, "w", encoding="utf-8") as fh:
        for i in range(1, n + 1):
            fh.write(f"satır {i}\n")
    assert log.stat().st_size > 20_000 * 20

    def boom(*a, **k):
        raise AssertionError("büyük logun tamamı okunmamalı")

    monkeypatch.setattr(jobsmod, "read_lines", boom)
    rows, first, total = store.read_log("20261201-120004-abcd", tail=5)
    assert total == n and first == n - 4
    assert rows == [f"satır {i}" for i in range(n - 4, n + 1)]
    rows, first, total = store.read_log("20261201-120004-abcd", tail=3, from_line=500)
    assert (rows, first, total) == (["satır 500", "satır 501", "satır 502"], 500, n)
    rows, first, total = store.read_log("20261201-120004-abcd", tail=0)
    assert rows == [] and total == n
    # sonda yeni satırsız son satır sayılır
    with open(log, "a", encoding="utf-8") as fh:
        fh.write("sonsuz")
    assert jobsmod.count_lines(log) == n + 1
    rows, _, total = store.read_log("20261201-120004-abcd", tail=1)
    assert rows == ["sonsuz"] and total == n + 1


def test_read_log_small_unchanged(cfg, store):
    _mkjob(store, "20261201-120005-abcd")
    (store.root / "20261201-120005-abcd" / "log.txt").write_text("a\nb\nc\n", encoding="utf-8")
    assert store.read_log("20261201-120005-abcd", tail=2) == (["b", "c"], 2, 3)
    assert store.read_log("20261201-120005-abcd") == (["a", "b", "c"], 1, 3)


def test_polymesh_check_skipped_above_threshold(tmp_path):
    pm = tmp_path / "polyMesh"
    pm.mkdir()
    (pm / "owner").write_text('FoamFile { note "nPoints:10  nCells:3  nFaces:20  nInternalFaces:8"; }\n' + "0\n" * 100)
    (pm / "faces").write_text("x" * 5000)
    chk = R._polymesh_check_guarded(pm, max_bytes=1000)
    assert chk["skipped"] is True and chk["ok"] is None and chk["warnings"]
    assert chk["nCells"] == 3 and chk["nFaces"] == 20
    # eşik üstü değilse gerçek denetim çalışır (burada bozuk dizin -> problems dolu)
    chk2 = R._polymesh_check_guarded(pm, max_bytes=10**9)
    assert "skipped" not in chk2 and chk2["problems"]


def test_mesh_result_polymesh_check_threshold_injectable():
    sys.path.insert(0, str(Path(__file__).parent))
    import _wp2_shim as S
    S.install()
    blok = S.DATA / "openfoam1912_binary" / "blok_3x2x2"
    if not blok.is_dir():
        pytest.skip("fixture yok")
    r = R.mesh_result(log_path=None, foam_case=blok, fluent_msh=None, include={"polymesh_check"},
                      polymesh_check_max_bytes=10)
    assert r["polymesh_check"]["skipped"] is True
    r2 = R.mesh_result(log_path=None, foam_case=blok, fluent_msh=None, include={"polymesh_check"})
    assert "skipped" not in r2["polymesh_check"]


def test_worker_and_selftest_stdout_utf8_under_legacy_codepage(tmp_path):
    """Windows'ta yönlendirilmiş stdout cp1252 olur; Türkçe karakter yazımı çökmemeli (gerçek Windows hatası)."""
    import subprocess, sys, os
    from pathlib import Path
    run = Path(__file__).resolve().parents[1] / "run_polymesher_mcp.py"
    env = dict(os.environ, PYTHONIOENCODING="cp1252")   # -I bunu yok sayar; aşağıda -X utf8=0 ile de zorla
    out = tmp_path / "r.json"
    p = subprocess.run([sys.executable, "-I", "-X", "utf8=0", str(run), "--worker", "quality", "--case",
                        str(tmp_path / "yok"), "--out", str(out)],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    assert b"UnicodeEncodeError" not in p.stdout + p.stderr
    # [WORKER] satırları UTF-8 olarak çözülebilmeli
    p.stdout.decode("utf-8")
