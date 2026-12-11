"""`--job <iş klasörü>` işçisi: dosya kipinde güncellemeyi çekirdek `Updater` ile ayrık süreçte yürütür (§6.5).

Akış: job.json oku -> `Project.load` -> `make_engine_registry()` -> `Updater(project, engines, log=log.txt,
settings=WorkbenchSettings.load())` -> `remote_ops.run_update` ayrı iş parçacığında; ana döngü 1 sn'de bir kalp atışı
yazar ve `cancel.request` görürse iptal olayını kurar -> bitince `project.save()`, sonuc.json, exit.json; `finally`
içinde proje kilidi bırakılır.
"""
from __future__ import annotations

import contextlib
import sys
import threading
import time
import traceback
from pathlib import Path

from .jobs import read_json, write_json

DURUM_EVERY_SEC = 0.5
HEARTBEAT_SEC = 1.0
TERMINAL_CELL_STATES = ("uptodate", "failed", "interrupted", "attention", "unfulfilled")


def main(job_dir: str, argv: list[str] | None = None) -> int:
    d = Path(job_dir).resolve()
    job = read_json(d / "job.json")
    if not job:
        sys.stderr.write(f"İş tanımı okunamadı: {d / 'job.json'}\n")
        return 2
    t0 = time.time()
    project_path = Path(job["project_path"])
    jid = str(job.get("job_id") or d.name)
    log_fh = open(d / "log.txt", "a", encoding="utf-8", newline="\n")  # noqa: SIM115
    log_lock = threading.Lock()

    def log(level: str, text: str) -> None:
        with log_lock:
            for ln in str(text).splitlines() or [""]:
                log_fh.write(f"[{level}] {ln}\n")
            log_fh.flush()

    durum = {"state": "running", "heartbeat_ts": time.time(), "started_ts": t0, "current_cell": None,
             "cells": {}, "done": 0, "total": 0, "worker_pid": None, "cell_jobs": {}}
    durum_lock = threading.Lock()
    last_write = [0.0]
    done_set: set[str] = set()
    will_run: set[str] = set()

    def write_durum(force: bool = False) -> None:
        with durum_lock:
            now = time.time()
            if not force and now - last_write[0] < DURUM_EVERY_SEC:
                return
            durum["heartbeat_ts"] = now
            last_write[0] = now
            with contextlib.suppress(OSError):
                write_json(d / "durum.json", durum)

    import os
    durum["worker_pid"] = os.getpid()
    write_durum(force=True)

    exit_state, reason = "error", ""
    cfg = None
    try:
        from . import wbcore
        from .config import load_config
        cfg = load_config(argv or [])
        wbcore.init(cfg)
        c = wbcore.core()
        ro = c.remote_ops
        log("info", f"MCP güncelleme işi {jid}: {job.get('label_tr') or ''} — {project_path}")
        with contextlib.redirect_stdout(sys.stderr):
            prj = c.Project.load(project_path)
            engines = c.journal.make_engine_registry()
            settings = wbcore.settings()
        prj.engines = engines
        prj.settings = settings
        req = dict(job.get("request") or {})
        try:
            plan = ro.plan_update(prj, req)
            will_run.update(str(u) for u in plan.get("will_run") or [])
            durum["total"] = len(will_run)
        except Exception as exc:  # noqa: BLE001 - plan yalnız ilerleme içindir
            log("warning", f"güncelleme planı alınamadı: {exc}")

        def on_event(event: str, data: dict) -> None:
            if event != "cell_state":
                return
            uid = str(data.get("cell") or "")
            st = str(data.get("state") or "")
            with durum_lock:
                durum["cells"][uid] = st
                if st == "pending":
                    durum["current_cell"] = uid
                elif st in TERMINAL_CELL_STATES:
                    if uid in will_run or not will_run:
                        done_set.add(uid)
                        durum["done"] = len(done_set)
                    if durum.get("current_cell") == uid:
                        durum["current_cell"] = None
            write_durum()

        prj.listeners.append(on_event)
        updater = c.Updater(prj, engines, log=log, settings=settings)

        def on_cell_job(uid: str, info) -> None:
            """Ayrık hücre işi başladı/bağlandı: iş klasörü durum.json'a (cancel_update(force) yetim bırakmasın)."""
            if isinstance(info, dict):
                jd = info.get("job_dir")
            else:
                jd = getattr(info, "job_dir", None)
            if not jd:
                return
            with durum_lock:
                durum["cell_jobs"][str(uid)] = str(jd)
            write_durum(force=True)
        if hasattr(updater, "on_cell_job"):
            updater.on_cell_job = on_cell_job
        cancel = threading.Event()
        holder: dict = {}

        def run() -> None:
            try:
                with contextlib.redirect_stdout(sys.stderr):
                    holder["res"] = ro.run_update(prj, updater, req, cancel)
            except BaseException as exc:  # noqa: BLE001
                holder["exc"] = exc
                holder["tb"] = traceback.format_exc()

        th = threading.Thread(target=run, name="wb-mcp-update", daemon=True)
        th.start()
        cancel_seen = False
        force_seen = False
        while th.is_alive():
            th.join(HEARTBEAT_SEC)
            if not force_seen and (d / "cancel.request").exists():
                req_c = read_json(d / "cancel.request") or {}
                if not cancel_seen:
                    cancel_seen = True
                    log("warning", "iptal istendi (cancel_update)")
                    cancel.set()
                    with contextlib.suppress(Exception):
                        updater.cancel()
                if req_c.get("force"):
                    force_seen = True
                    log("warning", "zorla iptal istendi (cancel_update force=true)")
                    fs = getattr(updater, "force_stop", None)
                    if callable(fs):
                        with contextlib.suppress(Exception):
                            fs()
            write_durum(force=True)
        with contextlib.suppress(Exception):
            prj.listeners.remove(on_event)
        if "exc" in holder:
            log("error", holder.get("tb") or str(holder["exc"]))
            raise holder["exc"]
        res = dict(holder.get("res") or {})
        with contextlib.redirect_stdout(sys.stderr):
            prj.save()
        try:
            res["project"] = ro.describe_project(prj, "brief")
        except Exception as exc:  # noqa: BLE001
            res["project_error"] = str(exc)
        write_json(d / "sonuc.json", res)
        if res.get("cancelled") or cancel_seen and not res.get("ok"):
            exit_state, reason = "cancelled", "kullanıcı iptal etti"
        elif res.get("ok"):
            exit_state, reason = "done", ""
        else:
            failed = res.get("failed") or []
            exit_state = "error"
            reason = "; ".join(f"{f.get('cell')}: {f.get('message') or f.get('state')}" for f in failed[:5]) \
                or "güncelleme başarısız"
        log("info", f"iş bitti: {exit_state} {reason}".rstrip())
    except BaseException as exc:  # noqa: BLE001
        exit_state = "error"
        msg = getattr(exc, "message_tr", None) or f"{type(exc).__name__}: {exc}"
        reason = str(msg)
        log("error", traceback.format_exc())
    finally:
        with durum_lock:
            durum["state"] = exit_state
            durum["current_cell"] = None
        write_durum(force=True)
        with contextlib.suppress(OSError):
            write_json(d / "exit.json", {"state": exit_state, "reason": reason, "ended_ts": time.time(),
                                         "elapsed_s": round(time.time() - t0, 2)})
        try:
            from . import filemode
            filemode.release_lock(project_path, job_id=jid)
        except Exception:  # noqa: BLE001
            pass
        with contextlib.suppress(Exception):
            log_fh.close()
    return 0 if exit_state in ("done", "cancelled") else 1
