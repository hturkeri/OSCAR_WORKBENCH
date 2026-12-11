"""Ayrık iş koşucusu: `python -I run_polymesher_mcp.py --runner <job_dir>`.

job.json'u okur, çocuğu (polyMesher ya da worker) başlatır, 2 s'lik dilimlerle bekler, kalp atışını yazar,
`cancel.request` ve en uzun çalışma süresini uygular, sonunda exit.json'u atomik yazar.
Koşucunun stdout/stderr'i runner.err'e gider (spawn_detached); çocuğun çıktısı log.txt'ye.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
import traceback
from pathlib import Path

from . import procutil
from .jobs import HEARTBEAT_SEC, now_iso, read_json, write_json_atomic

POLL_SEC = 0.25


def _child_env(job: dict) -> dict:
    env = dict(os.environ)
    exe = job.get("polymesher_exe")
    if exe:
        exe_dir = str(Path(exe).parent)
        env["PATH"] = exe_dir + os.pathsep + env.get("PATH", "")  # gmsh-*.dll exe'nin yanında
    for k, v in (job.get("env_extra") or {}).items():
        env[str(k)] = str(v)
    return env


def _write_exit(d: Path, rc, state: str, reason: str, started_ts: float | None) -> None:
    ended = time.time()
    write_json_atomic(d / "exit.json", {
        "rc": rc, "state": state, "reason": reason, "ended_at": now_iso(), "ended_ts": ended,
        "elapsed_s": round(ended - started_ts, 2) if started_ts else None,
    })


def run(job_dir: Path) -> int:
    d = Path(job_dir)
    job = read_json(d / "job.json")
    if job is None:
        sys.stderr.write(f"job.json okunamadı: {d}\n")
        return 2
    if (d / "exit.json").exists():
        return 0
    cmd = [str(c) for c in job.get("cmd", [])]
    cwd = job.get("cwd") or str(d)
    max_rt = job.get("max_runtime_sec")
    started_ts = time.time()
    state = {"runner_pid": os.getpid(), "runner_ctime": procutil.process_ctime(os.getpid()),
             "child_pid": None, "child_ctime": None, "child_image": job.get("child_image"),
             "started_at": now_iso(), "started_ts": started_ts,
             "heartbeat_at": now_iso(), "heartbeat_ts": started_ts,
             # ortak ayrık iş sözleşmesi (detjob/1): izleyici tek adımın logunu takip eder
             "step": 0, "step_count": 1, "phase": "main",
             "watch": {"role": "main", "name": "polyMesher", "log": str(d / "log.txt")}}
    write_json_atomic(d / "runner.json", state)

    if (d / "cancel.request").exists():
        _write_exit(d, None, "cancelled", "başlamadan iptal edildi", started_ts)
        return 0

    log = open(d / "log.txt", "ab")  # noqa: SIM115
    try:
        try:
            proc = subprocess.Popen(cmd, cwd=cwd, env=_child_env(job), stdin=subprocess.DEVNULL, stdout=log,
                                    stderr=subprocess.STDOUT, close_fds=True, shell=False,
                                    **procutil.child_popen_kwargs(job.get("priority", "below_normal")))
        except OSError as exc:
            msg = f"süreç başlatılamadı: {cmd[0] if cmd else '?'} ({exc})"
            log.write(("HATA: " + msg + "\n").encode("utf-8"))
            _write_exit(d, None, "error", msg, started_ts)
            return 1
    finally:
        log.close()

    procutil.register(proc)
    state["child_pid"] = proc.pid
    state["child_ctime"] = procutil.process_ctime(proc.pid)
    write_json_atomic(d / "runner.json", state)

    final_state = None
    reason = ""
    last_hb = time.monotonic()
    t0 = time.monotonic()
    while True:
        try:
            rc = proc.wait(timeout=POLL_SEC)
            break
        except subprocess.TimeoutExpired:
            pass
        now = time.monotonic()
        if now - last_hb >= HEARTBEAT_SEC:
            state["heartbeat_at"] = now_iso()
            state["heartbeat_ts"] = time.time()
            try:
                write_json_atomic(d / "runner.json", state)
            except OSError:
                pass
            last_hb = now
        if final_state is None and (d / "cancel.request").exists():
            final_state, reason = "cancelled", "kullanıcı isteğiyle iptal edildi"
            procutil.kill_tree(proc.pid, ())
        elif final_state is None and max_rt and now - t0 > float(max_rt):
            final_state, reason = "error", f"en uzun çalışma süresi aşıldı ({float(max_rt) / 60:.1f} dk); süreç sonlandırıldı"
            procutil.kill_tree(proc.pid, ())
            try:
                with open(d / "log.txt", "ab") as fh:
                    fh.write(("HATA: " + reason + "\n").encode("utf-8"))
            except OSError:
                pass
    if final_state is None:
        final_state = "done" if rc == 0 else "error"
        reason = "" if rc == 0 else f"çıkış kodu {rc}"
    _write_exit(d, rc, final_state, reason, started_ts)
    return 0


def main(job_dir: str | os.PathLike) -> int:
    d = Path(job_dir)
    try:
        return run(d)
    except Exception as exc:  # noqa: BLE001
        traceback.print_exc(file=sys.stderr)
        try:
            if not (d / "exit.json").exists():
                _write_exit(d, None, "error", f"koşucu hatası: {exc}", None)
        except Exception:  # noqa: BLE001
            pass
        return 1
