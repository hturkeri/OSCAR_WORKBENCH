"""Ayrık hücre işçisi (CANLI_IZLEME_PLAN §3.4): `run_workbench.py --cell-job <job_dir>`.

ctx.json'dan hücre bağlamını kurar (proje nesnesi yok), motorun update(ctx)'ini ayrı bir iş parçacığında çalıştırır,
cancel.request'i uygular ("soft" → ctx.cancel; "force" → ayrıca run_process süreç ağaçları öldürülür), result.json'u
atomik yazar ve exit.json ile biter. Qt içe aktarılmaz. Satır günlüğü iş klasöründeki log.txt'ye gider.
"""
from __future__ import annotations

import os
import sys
import threading
import time
import traceback
from pathlib import Path
from types import SimpleNamespace

from . import detjob

POLL_SEC = 0.25
FORCE_JOIN_SEC = 15.0


def _cell(d: dict):
    from .project import Cell
    from .registry import CellType
    from .states import CellState
    try:
        ctype = CellType(d.get("type"))
    except ValueError:
        ctype = d.get("type")
    try:
        state = CellState(d.get("state") or "pending")
    except ValueError:
        state = CellState.PENDING
    return Cell(uid=d.get("uid", ""), type=ctype, system=d.get("system", ""), engine_id=d.get("engine_id", ""),
                state=state, settings=dict(d.get("settings") or {}), outputs=dict(d.get("outputs") or {}),
                message=d.get("message", ""), cid=d.get("cid", ""), title=d.get("title", ""))


def _settings(s: dict):
    kind, data = (s or {}).get("kind"), dict((s or {}).get("data") or {})
    if kind == "workbench":
        from .settings import WorkbenchSettings
        return WorkbenchSettings.from_dict(data)
    if kind == "dict":
        return data
    if kind == "namespace":
        return SimpleNamespace(**data)
    return None


def run(job_dir) -> int:
    d = Path(job_dir)
    if (d / "exit.json").exists():
        return 0
    with detjob.RunnerSession(d) as sess:
        snap = detjob.read_json(d / "ctx.json")
        if snap is None:
            sess.log("HATA: ctx.json okunamadı")
            sess.finish("error", None, "ctx.json okunamadı")
            return 1
        for k, v in (snap.get("env") or {}).items():
            os.environ[str(k)] = str(v)
        for p in reversed(snap.get("sys_path") or []):
            if p not in sys.path:
                sys.path.insert(0, p)
        for p in snap.get("site_dirs") or []:      # MiHAD'ın kullandığı kullanıcı site-packages (-I onu kapatır)
            if p not in sys.path and os.path.isdir(p):
                import site
                site.addsitedir(p)
        if sess.cancel_requested():
            sess.finish("cancelled", None, "başlamadan iptal edildi")
            return 0
        from workbench.engines import base
        from .journal import make_engine_registry
        try:
            engine = make_engine_registry().get(snap.get("engine_id") or snap["cell"].get("engine_id"))
        except Exception as exc:  # noqa: BLE001
            sess.log(f"HATA: motor yüklenemedi: {exc}")
            sess.finish("error", None, f"motor yüklenemedi: {exc}")
            return 1
        cancel = threading.Event()
        ctx = base.EngineContext(project=None, cell=_cell(snap["cell"]), workdir=Path(snap["workdir"]),
                                 inputs=[_cell(c) for c in snap.get("inputs") or []],
                                 params=dict(snap.get("params") or {}), log=sess.log, cancel=cancel,
                                 settings=_settings(snap.get("settings")),
                                 publish=lambda w: sess.publish(**dict(w or {})))
        box: dict = {}

        def target():
            try:
                box["res"] = engine.update(ctx)
            except Exception as exc:  # noqa: BLE001
                sess.log("HATA: " + "".join(traceback.format_exception(type(exc), exc, exc.__traceback__)).rstrip())
                box["res"] = base.EngineResult(False, message=f"{type(exc).__name__}: {exc}")

        th = threading.Thread(target=target, name="cell-update", daemon=True)
        th.start()
        req = None
        t_force = None
        child = None
        while th.is_alive():
            th.join(POLL_SEC)
            live = base.live_processes()
            pid = live[-1].pid if live else None
            if pid != child:
                child = pid
                img = None
                if live:
                    a = live[-1].args
                    img = os.path.basename(str(a[0] if isinstance(a, (list, tuple)) else a))
                sess.set_child(pid, img)
            r = sess.cancel_requested()
            if r and req is None:
                req = r
                sess.log("Durdurma isteği alındı" + (" (zorla)" if r == "force" else ""))
                cancel.set()
            if r == "force" and t_force is None:
                req = "force"
                cancel.set()
                t_force = time.monotonic()
            if t_force is not None:
                base.kill_live_processes()
                if time.monotonic() - t_force > FORCE_JOIN_SEC:
                    sess.log("UYARI: motor iş parçacığı zorla iptalden sonra bitmedi; işçi sonlandırılıyor")
                    break
        res = box.get("res") or base.EngineResult(False, message="İptal edildi" if req else "motor sonuç vermedi")
        data = {"ok": bool(getattr(res, "ok", False)), "outputs": dict(getattr(res, "outputs", {}) or {}),
                "out_params": dict(getattr(res, "out_params", {}) or {}),
                "message": str(getattr(res, "message", "") or "")}
        detjob.write_json_atomic(d / "result.json", data)
        if req or cancel.is_set():
            sess.finish("cancelled", None, "kullanıcı isteğiyle durduruldu" if req != "force"
                        else "kullanıcı isteğiyle zorla sonlandırıldı")
        elif data["ok"]:
            sess.finish("done", 0, "")
        else:
            sess.finish("error", 1, data["message"])
    return 0


def main(job_dir) -> int:
    d = Path(job_dir)
    try:
        return run(d)
    except Exception as exc:  # noqa: BLE001
        traceback.print_exc(file=sys.stderr)
        try:
            if not (d / "exit.json").exists():
                detjob.write_json_atomic(d / "exit.json", {"state": "error", "rc": None,
                                                           "reason": f"işçi hatası: {exc}", "ended_ts": time.time()})
        except Exception:  # noqa: BLE001
            pass
        return 1
