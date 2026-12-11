"""Dosya kipi güncelleme işleri (MIMARI_PLAN.md §6.5).

```
<state_dir>/jobs/<YYYYMMDD-HHMMSS-xxxx>/
  job.json        {"job_id","project_path","request","label_tr","created_ts","server_pid","fake_engines"}
  launch.json     {"worker_pid","worker_ctime","survives_client_exit","launched_ts"}
  durum.json      {"state":"running","heartbeat_ts","started_ts","current_cell","cells":{uid:durum},"done","total",
                   "cell_jobs":{uid: ayrık hücre işi klasörü}}   # docs/CANLI_IZLEME_PLAN.md §7
  log.txt         Updater günlüğü ("[düzey] metin") + motor çıktıları
  cancel.request  iptal bayrağı {"ts","force"}
  sonuc.json      run_update çıktısı + describe_project(brief)
  exit.json       {"state":"done"|"error"|"cancelled","reason","ended_ts","elapsed_s"}
  worker.err      işçinin kendi stderr/stdout'u
```
İşçi: `python -I run_workbench_mcp.py --job <klasör> --repo <depo>` (ayrık süreç, worker.py). Proje kilidi
`purpose="job"` ile alınır; işçi bitince bırakır.
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import secrets
import shutil
import sys
import time
from pathlib import Path
from typing import Any, Optional

from . import filemode, procutil, wbcore
from .config import CORE_ENV_VARS, RUN_SCRIPT
from .errors import WbMcpError

JOB_ID_RE = re.compile(r"^\d{8}-\d{6}-[0-9a-f]{4}$")
HEARTBEAT_LOST_SEC = 30.0
FORCE_GRACE_SEC = 30.0
FINISHED = ("done", "error", "cancelled")
WORKER_IMAGES = ("python", "pythonw")


def new_job_id() -> str:
    return time.strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(2)


def read_json(p: Path) -> Optional[dict]:
    """JSON nesnesi oku; yoksa None. Windows'ta işçi dosyayı os.replace ile yenilerken okuma kısa süre
    PermissionError verebilir: yeniden denenir (aksi halde durum.json okunamayınca iş yanlışlıkla 'lost' sayılır)."""
    for i in range(6):
        try:
            d = json.loads(Path(p).read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else None
        except FileNotFoundError:
            return None
        except PermissionError:
            time.sleep(0.03 * (i + 1))
        except (OSError, ValueError):
            return None
    return None


def write_json(p: Path, obj: Any) -> None:
    p = Path(p)
    tmp = p.with_name(f".{p.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    for i in range(10):
        try:
            os.replace(tmp, p)
            return
        except PermissionError:
            time.sleep(0.05 * (i + 1))
    os.replace(tmp, p)


def tail_lines(p: Path, n: int) -> list[str]:
    if n <= 0:
        return []
    try:
        with open(p, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            fh.seek(max(0, size - 256 * 1024))
            data = fh.read()
    except OSError:
        return []
    text = data.decode("utf-8", errors="replace")
    return text.splitlines()[-n:]


def _job_brief(uid: str, job: Any) -> dict[str, Any]:
    watch = dict(getattr(job, "watch", None) or {})
    started = getattr(job, "started_ts", None) or getattr(job, "created_ts", None)
    ended = getattr(job, "ended_ts", None)
    try:
        elapsed = round(float(ended or time.time()) - float(started), 1) if started else None
    except (TypeError, ValueError):
        elapsed = None
    jd = str(getattr(job, "job_dir", "") or "")
    return {"cell": uid, "tool": getattr(job, "tool", "") or "", "state": str(getattr(job, "state", "") or ""),
            "phase": watch.get("phase") or getattr(job, "phase", None) or "", "job_dir": jd,
            "log": str(watch.get("log") or (Path(jd) / "log.txt")), "elapsed_s": elapsed,
            "stalled": bool(getattr(job, "stalled", False))}


def cell_jobs_info(mapping: dict) -> list[dict[str, Any]]:
    """durum.json cell_jobs {uid: iş klasörü} -> [{cell, tool, state, phase, job_dir, log, elapsed_s}]."""
    if not mapping:
        return []
    try:
        dj = wbcore.detjob()
    except WbMcpError:
        return [{"cell": u, "job_dir": jd, "state": "unknown"} for u, jd in mapping.items()]
    out = []
    for uid, jd in mapping.items():
        try:
            out.append(_job_brief(str(uid), dj.get(jd)))
        except Exception as exc:  # noqa: BLE001 - kayıt okunamazsa yine listelensin
            out.append({"cell": uid, "job_dir": jd, "state": "unknown", "error": str(exc)})
    return out


def cancel_cell_jobs(mapping: dict, timeout: float = 15.0) -> list[str]:
    """Etkin ayrık hücre işlerini zorla sonlandır (detjob.cancel(force=True)) ve bitmelerini bekle."""
    if not mapping:
        return []
    try:
        dj = wbcore.detjob()
    except WbMcpError:
        return []
    done = []
    for uid, jd in mapping.items():
        try:
            job = dj.get(jd)
            if not job.active():
                continue
            job = dj.cancel(job, force=True, by="workbench_mcp")
            job = dj.wait(job, timeout=timeout)
            if job.active():
                job = dj.reap(job)
            done.append(str(uid))
        except Exception:  # noqa: BLE001
            continue
    return done


class JobStore:
    def __init__(self, cfg) -> None:
        self.cfg = cfg
        self.root = Path(cfg.jobs_dir)

    # ----------------------------------------------------------------------------- sorgu
    def job_dir(self, job_id: str) -> Path:
        if not isinstance(job_id, str) or not JOB_ID_RE.match(job_id):
            raise WbMcpError(f"Geçersiz iş kimliği: {job_id!r} (biçim: YYYYMMDD-HHMMSS-xxxx).", code="invalid")
        d = self.root / job_id
        if not (d / "job.json").is_file():
            raise WbMcpError(f"İş bulunamadı: {job_id}", code="not_found")
        return d

    def ids(self) -> list[str]:
        try:
            names = [n.name for n in self.root.iterdir() if n.is_dir() and JOB_ID_RE.match(n.name)]
        except OSError:
            return []
        return sorted(names, reverse=True)

    def state_of(self, job_id: str) -> str:
        d = self.root / job_id
        ex = read_json(d / "exit.json")
        if ex:
            return str(ex.get("state") or "error")
        launch = read_json(d / "launch.json")
        job = read_json(d / "job.json") or {}
        if not launch:
            created = float(job.get("created_ts") or 0.0)
            return "starting" if time.time() - created < filemode.JOB_LAUNCH_GRACE_SEC else "lost"
        if not procutil.identity_alive(launch.get("worker_pid"), launch.get("worker_ctime")):
            # işçi bitti ama exit.json yazılmadıysa kısa bir yarış olabilir: bir kez daha bak
            ex = read_json(d / "exit.json")
            return str(ex.get("state")) if ex else "lost"
        durum = read_json(d / "durum.json") or {}
        hb = float(durum.get("heartbeat_ts") or launch.get("launched_ts") or 0.0)
        if time.time() - hb > HEARTBEAT_LOST_SEC:
            return "lost"
        return "running"

    def status(self, job_id: str, log_lines: int = 20) -> dict[str, Any]:
        d = self.job_dir(job_id)
        job = read_json(d / "job.json") or {}
        durum = read_json(d / "durum.json") or {}
        ex = read_json(d / "exit.json")
        state = self.state_of(job_id)
        finished = state in FINISHED or state == "lost"
        now = time.time()
        started = float(durum.get("started_ts") or job.get("created_ts") or now)
        ended = float(ex.get("ended_ts")) if ex and ex.get("ended_ts") else None
        out: dict[str, Any] = {
            "update_id": job_id, "job_id": job_id, "mode": "file", "project_path": job.get("project_path"),
            "state": state, "finished": finished, "label_tr": job.get("label_tr"), "request": job.get("request"),
            "current_cell": durum.get("current_cell"), "done": durum.get("done"), "total": durum.get("total"),
            "cells": durum.get("cells") or {},
            "elapsed_s": round((ended or now) - started, 1),
            "heartbeat_age_s": round(now - float(durum["heartbeat_ts"]), 1) if durum.get("heartbeat_ts") else None,
            "cancel_requested": (d / "cancel.request").exists(),
            "cell_jobs": cell_jobs_info(durum.get("cell_jobs") or {}),
            "log": tail_lines(d / "log.txt", int(max(0, min(400, log_lines)))),
        }
        if ex:
            out["exit"] = ex
        if finished:
            res = read_json(d / "sonuc.json")
            if res is not None:
                out["result"] = res
                out["ok"] = bool(res.get("ok"))
                out["failed"] = res.get("failed") or []
            else:
                out["ok"] = False
            if state == "lost":
                out["hint_tr"] = ("İşçi süreci kayboldu (öldürülmüş ya da çökmüş). Proje kilidi devralınabilir; "
                                  "worker.err ve log'a bakıp update ile yeniden başlatın.")
            err = tail_lines(d / "worker.err", 20)
            if err and state in ("error", "lost"):
                out["worker_err"] = err
        return out

    def list(self, limit: int = 20, project_path: Optional[str] = None) -> list[dict[str, Any]]:
        out = []
        for jid in self.ids():
            job = read_json(self.root / jid / "job.json") or {}
            if project_path is not None:
                from .target import same_path
                if not same_path(job.get("project_path"), project_path):
                    continue
            out.append({"job_id": jid, "project_path": job.get("project_path"), "state": self.state_of(jid),
                        "label_tr": job.get("label_tr"), "created_ts": job.get("created_ts")})
            if limit and len(out) >= limit:
                break
        return out

    def running(self) -> list[str]:
        return [j for j in self.ids() if self.state_of(j) in ("running", "starting")]

    def running_count(self) -> int:
        return len(self.running())

    def latest_for(self, project_path: str | Path) -> Optional[str]:
        lst = self.list(limit=1, project_path=str(project_path))
        return lst[0]["job_id"] if lst else None

    # ----------------------------------------------------------------------------- başlatma
    def start(self, project_path: Path, request: dict) -> dict[str, Any]:
        cfg = self.cfg
        n = self.running_count()
        if n >= cfg.max_jobs:
            raise WbMcpError(f"Eşzamanlı güncelleme işi sınırı dolu ({n}/{cfg.max_jobs}, WB_MCP_MAX_JOBS). Çalışan "
                             "işin bitmesini bekleyin ya da cancel_update ile durdurun.", code="busy",
                             details={"running": self.running()})
        c = wbcore.core()
        jid = new_job_id()
        while (self.root / jid).exists():
            jid = new_job_id()
        pp = Path(project_path)
        filemode.acquire_lock(cfg, pp, purpose="job", job_id=jid)
        d = self.root / jid
        try:
            filemode._ensure_not_live(cfg, pp)
            prj = wbcore.load_project(pp)
            norm = c.remote_ops.normalize_update_request(prj, dict(request))
            d.mkdir(parents=True, exist_ok=False)
            write_json(d / "job.json", {"job_id": jid, "project_path": str(pp), "request": norm,
                                        "label_tr": norm.get("label_tr"), "created_ts": time.time(),
                                        "server_pid": os.getpid(), "fake_engines": wbcore.fake_engines()})
            env = dict(os.environ)
            env["WB_MCP_STATE_DIR"] = str(cfg.state_dir)
            env["WB_MCP_WORK_DIR"] = str(cfg.work_dir)
            env.setdefault("MTAGWB_APP_ROOT", str(cfg.repo_root))
            env["PYTHONUTF8"] = "1"
            cmd = [sys.executable, "-I", str(RUN_SCRIPT), "--job", str(d), "--repo", str(cfg.repo_root)]
            pid, ok = procutil.spawn_detached(cmd, cwd=d, env=env, stdout_path=d / "worker.err")
            write_json(d / "launch.json", {"worker_pid": pid, "worker_ctime": procutil.process_ctime(pid),
                                           "survives_client_exit": bool(ok), "launched_ts": time.time()})
        except BaseException as exc:
            filemode.release_lock(pp, job_id=jid)
            if d.is_dir():
                write_json(d / "exit.json", {"state": "error", "reason": f"başlatılamadı: {exc}",
                                             "ended_ts": time.time(), "elapsed_s": 0.0})
            raise
        return self.status(jid, log_lines=0)

    # ----------------------------------------------------------------------------- iptal
    def _finish_externally(self, job_id: str, reason: str) -> None:
        d = self.root / job_id
        job = read_json(d / "job.json") or {}
        if not (d / "exit.json").exists():
            durum = read_json(d / "durum.json") or {}
            started = float(durum.get("started_ts") or job.get("created_ts") or time.time())
            write_json(d / "exit.json", {"state": "cancelled", "reason": reason, "ended_ts": time.time(),
                                         "elapsed_s": round(time.time() - started, 2)})
        if job.get("project_path"):
            filemode.release_lock(job["project_path"], job_id=job_id)

    def cancel(self, job_id: str, force: bool = False) -> dict[str, Any]:
        d = self.job_dir(job_id)
        state = self.state_of(job_id)
        if state in FINISHED:
            st = self.status(job_id, log_lines=10)
            st["hint_tr"] = f"İş zaten bitmiş ({state})."
            return st
        if state == "lost":
            self._finish_externally(job_id, "işçi kayıp; iptal edildi, kilit bırakıldı")
            return self.status(job_id, log_lines=10)
        with contextlib.suppress(OSError):
            prev = read_json(d / "cancel.request") if (d / "cancel.request").exists() else None
            if prev is None and (d / "cancel.request").exists():
                prev = {}
            if prev is None or (force and not prev.get("force")):
                write_json(d / "cancel.request", {"ts": time.time(), "force": bool(force), "by": "workbench_mcp"})
        if force:
            deadline = time.monotonic() + FORCE_GRACE_SEC
            while time.monotonic() < deadline and self.state_of(job_id) in ("running", "starting"):
                time.sleep(0.25)
            if self.state_of(job_id) in ("running", "starting"):
                launch = read_json(d / "launch.json") or {}
                pid = launch.get("worker_pid")
                if pid:
                    procutil.kill_tree(int(pid), WORKER_IMAGES, ctime=launch.get("worker_ctime"))
                self._finish_externally(job_id, "zorla sonlandırıldı")
            # işçinin başlattığı ayrık hücre işleri (motor süreçleri) yetim kalmasın
            durum = read_json(d / "durum.json") or {}
            killed = cancel_cell_jobs(durum.get("cell_jobs") or {})
            if killed:
                self._append_log(d, "warning", "zorla iptal: ayrık hücre işleri sonlandırıldı: " + ", ".join(killed))
        st = self.status(job_id, log_lines=10)
        if not st["finished"]:
            st["hint_tr"] = ("İptal istendi; motorlar çalışan adımı durduruyor. get_update_status(wait_sec=...) ile "
                             "bitişi izleyin; yanıt vermezse cancel_update(force=true).")
        return st

    @staticmethod
    def _append_log(d: Path, level: str, text: str) -> None:
        with contextlib.suppress(OSError), open(d / "log.txt", "a", encoding="utf-8", newline="\n") as fh:
            fh.write(f"[{level}] {text}\n")

    # ----------------------------------------------------------------------------- temizlik
    def prune(self) -> int:
        keep = float(self.cfg.keep_jobs_days)
        if keep <= 0:
            return 0
        limit = time.time() - keep * 86400.0
        n = 0
        for jid in self.ids():
            d = self.root / jid
            ex = read_json(d / "exit.json")
            if not ex:
                continue
            if float(ex.get("ended_ts") or 0.0) < limit:
                shutil.rmtree(d, ignore_errors=True)
                n += 1
        return n
