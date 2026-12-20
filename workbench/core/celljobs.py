"""Ayrık hücre işleri (CANLI_IZLEME_PLAN §3.3): ağır motorların update()'i MiHAD'dan bağımsız bir işçi sürecinde.

Qt'siz. İş hücre çalışma dizinine bağlıdır (`<hücre dizini>/.detjob/`, detjob.start_custom kind="engine"). İşçi
`run_workbench.py --cell-job <job_dir>` (workbench.core.cellworker) ctx.json'dan bağlamı kurar, motoru çalıştırır,
result.json yazar. MiHAD kapanınca iş sürer; yeniden açılınca Updater.adopt_running sonucu normal yoldan uygular.
`MTAGWB_DETACH=0` ayrık kipi kapatır (motor süreç içinde çalışır).
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

from . import detjob
from .params import dp_dirname

#: wait_result/run dönüşü: iş arka planda sürüyor (MiHAD bağlantıyı bıraktı)
DETACHED = object()
CTX_FILE = "ctx.json"
RESULT_FILE = "result.json"
POLL_SEC = 0.2


def _app_root() -> Path:
    return Path(__file__).resolve().parents[2]


def enabled(engine, dp: str = "dp0") -> bool:
    """Motor ayrık işçide çalışmalı mı? detached_update motoru, MTAGWB_DETACH != "0", dp0, sahte motor değil."""
    if engine is None or not getattr(engine, "detached_update", False):
        return False
    if os.environ.get("MTAGWB_DETACH", "1").strip() == "0":
        return False
    if dp_dirname(dp) != "dp0":
        return False
    return not type(engine).__module__.endswith(".fake")


# ------------------------------------------------------------------------------------------ anahtar / anlık görüntü
def _jsonable(v) -> Any:
    return json.loads(json.dumps(v, default=str, ensure_ascii=False))


def _stamp(path: str):
    try:
        st = os.stat(path)
    except (OSError, ValueError, TypeError):
        return None
    return [int(st.st_mtime_ns), int(st.st_size) if not os.path.isdir(path) else 0]


def _path_stamps(obj, out: dict) -> None:
    """Çıktılardaki (iç içe) yol dizgelerinin damgaları: üst hücre dosyası değiştiyse anahtar değişir."""
    if isinstance(obj, str):
        if len(obj) < 1024 and (os.sep in obj or "/" in obj) and os.path.exists(obj):
            out[obj] = _stamp(obj)
    elif isinstance(obj, dict):
        for v in obj.values():
            _path_stamps(v, out)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _path_stamps(v, out)


def _cell_settings(engine, cell) -> dict:
    skip = set(getattr(engine, "settings_exclude", ()) or ())
    return {k: v for k, v in (getattr(cell, "settings", None) or {}).items() if k not in skip}


def input_key(engine, ctx) -> str:
    """Girdi anahtarı: sha256(motor, ayarlar (settings_exclude hariç), parametreler, üst hücreler (cid, çıktılar,
    çıktılardaki yolların damgaları)). Aynı anahtarlı iş bitmişse sonucu bu hücreye uygulanabilir."""
    ups = []
    for c in ctx.inputs or []:
        outs = _jsonable(getattr(c, "outputs", None) or {})
        stamps: dict = {}
        _path_stamps(outs, stamps)
        ups.append([getattr(c, "cid", "") or getattr(c, "uid", ""), outs, sorted(stamps.items())])
    data = {"engine": getattr(engine, "engine_id", type(engine).__name__),
            "settings": _jsonable(_cell_settings(engine, ctx.cell)),
            "params": _jsonable(ctx.params or {}), "inputs": ups}
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()


def _cell_dict(c) -> dict:
    t = getattr(c, "type", None)
    st = getattr(c, "state", None)
    return {"uid": getattr(c, "uid", ""), "cid": getattr(c, "cid", ""), "type": getattr(t, "value", t),
            "system": getattr(c, "system", ""), "engine_id": getattr(c, "engine_id", ""),
            "title": getattr(c, "title", ""), "state": getattr(st, "value", st),
            "settings": _jsonable(getattr(c, "settings", None) or {}),
            "outputs": _jsonable(getattr(c, "outputs", None) or {}),
            "message": getattr(c, "message", "")}


def _settings_dict(settings) -> dict:
    if settings is None:
        return {"kind": "none", "data": {}}
    if hasattr(settings, "to_dict") and callable(settings.to_dict):
        return {"kind": "workbench", "data": _jsonable(settings.to_dict())}
    if isinstance(settings, dict):
        return {"kind": "dict", "data": _jsonable(settings)}
    return {"kind": "namespace", "data": _jsonable(dict(vars(settings)))}


def _factory_paths() -> list:
    """MTAGWB_ENGINE_FACTORY modülünün bulunduğu kök (işçi `-I` ile çalışır: PYTHONPATH yok sayılır)."""
    fac = os.environ.get("MTAGWB_ENGINE_FACTORY", "")
    if not fac:
        return []
    mod = fac.partition(":")[0]
    try:
        import importlib.util
        spec = importlib.util.find_spec(mod)
    except (ImportError, ValueError):
        spec = None
    if spec is None or not spec.origin:
        return []
    p = Path(spec.origin).resolve().parent
    for _ in range(mod.count(".")):
        p = p.parent
    return [str(p)]


def _site_dirs() -> list:
    """Kullanıcı site-packages klasörü (pip install --user): işçi `-I` ile çalıştığından kendiliğinden eklenmez;
    MiHAD onu kullanıyorsa (numpy vb. orada kuruluysa) işçiye de eklenir."""
    try:
        import site
        us = site.getusersitepackages()
    except Exception:  # noqa: BLE001
        return []
    if not us or not os.path.isdir(us):
        return []
    here = {os.path.normcase(os.path.abspath(p)) for p in sys.path if p}
    return [us] if os.path.normcase(os.path.abspath(us)) in here else []


def snapshot(engine, ctx, dp: str) -> dict:
    """ctx.json: işçinin bağlamı yeniden kurması için gereken her şey (proje nesnesi YOK)."""
    env = {k: os.environ[k] for k in ("MTAGWB_ENGINE_FACTORY", "MTAGWB_FAKE_ENGINES", "MTAGWB_APP_ROOT",
                                      "MTAGWB_SETTINGS") if k in os.environ}
    return {"schema": "mihad-cell-ctx/1", "engine_id": getattr(engine, "engine_id", ""), "dp": dp_dirname(dp),
            "cell": _cell_dict(ctx.cell), "inputs": [_cell_dict(c) for c in ctx.inputs or []],
            "params": _jsonable(ctx.params or {}), "workdir": str(ctx.workdir),
            "settings": _settings_dict(ctx.settings), "env": env, "sys_path": _factory_paths(),
            "site_dirs": _site_dirs(), "app_root": str(_app_root())}


def worker_cmd() -> list:
    """Hücre işçisi komutu ("{job_dir}" yer tutuculu)."""
    if getattr(sys, "frozen", False):
        return [sys.executable, "--cell-job", "{job_dir}"]
    py = detjob.runner_python() or [sys.executable]
    return py + ["-I", str(_app_root() / "run_workbench.py"), "--cell-job", "{job_dir}"]


def start(engine, ctx, dp: str, owner=None) -> detjob.JobInfo:
    """Hücre işini başlat (çapa: hücre çalışma dizini)."""
    Path(ctx.workdir).mkdir(parents=True, exist_ok=True)
    cell = ctx.cell
    title = f"{getattr(cell, 'uid', '')} {getattr(cell, 'title', '') or getattr(engine, 'title', '')}".strip()
    tool = {"polymesher": "polymesher", "oscar_solution": "openfoam", "oscar_corrected_solution": "openfoam",
            "oscar_private_solution": "oscar_private"}.get(getattr(engine, "engine_id", ""),
                                                           getattr(engine, "engine_id", ""))
    meta = {"cell": getattr(cell, "uid", ""), "cid": getattr(cell, "cid", ""),
            "engine_id": getattr(engine, "engine_id", ""), "dp": dp_dirname(dp)}
    return detjob.start_custom(ctx.workdir, worker_cmd(), kind="engine", tool=tool, title=title,
                               owner=owner or {"app": "mihad"}, meta=meta, input_key=input_key(engine, ctx),
                               files={CTX_FILE: snapshot(engine, ctx, dp)})


def find(project, cell, dp: str = "dp0") -> detjob.JobInfo | None:
    """Hücrenin çalışma dizinindeki son motor işi (etkin ya da bitmiş); yoksa None."""
    try:
        wd = project.cell_dir(cell.cid, dp, create=False)
    except TypeError:
        wd = project.cell_dir(cell.cid, dp)
    except Exception:  # noqa: BLE001
        return None
    if not (Path(wd) / detjob.DIRNAME).is_dir():
        return None
    try:
        info = detjob.latest(wd)
    except Exception:  # noqa: BLE001
        return None
    if info is None or info.kind != "engine":
        return None
    return info


def result_from_job(info: detjob.JobInfo):
    """Bitmiş işin sonucu → EngineResult."""
    from workbench.engines.base import EngineResult
    d = Path(info.job_dir)
    if info.state == "lost":
        info = detjob.reap(info)
        return EngineResult(False, message="İşçi süreci kayboldu (MiHAD dışında sonlandı); hücreyi yeniden güncelleyin.")
    if info.state == "cancelled":
        r = detjob.read_json(d / RESULT_FILE) or {}
        return EngineResult(False, outputs=dict(r.get("outputs") or {}), message="İptal edildi")
    r = detjob.read_json(d / RESULT_FILE)
    if r is None:
        return EngineResult(False, message=info.reason or "İşçi sonuç yazmadı (result.json yok)")
    return EngineResult(bool(r.get("ok")), outputs=dict(r.get("outputs") or {}),
                        out_params=dict(r.get("out_params") or {}), message=str(r.get("message") or ""))


def _is_set(ev) -> bool:
    return ev is not None and ev.is_set()


def wait_result(job, ctx, *, log: Callable[[str], None], cancel: threading.Event | None,
                detach: threading.Event | None, force: threading.Event | None = None, from_start: bool = True):
    """İşi izle: log.txt satırları → log; cancel → nazik iptal, force → zorla; detach → DETACHED. Bitişte
    EngineResult (cancelled → "İptal edildi"; lost → reap + "İşçi süreci kayboldu …")."""
    job_dir = Path(job.job_dir if isinstance(job, detjob.JobInfo) else job)
    lf = detjob.LogFollower(job_dir / "log.txt", from_start=from_start)
    sent_soft = sent_force = False

    def drain():
        for _ in range(64):
            lines = lf.poll()
            if not lines:
                break
            for ln in lines:
                try:
                    log(ln)
                except Exception:  # noqa: BLE001
                    pass
    while True:
        drain()
        if _is_set(force) and not sent_force:
            sent_force = sent_soft = True
            detjob.cancel(job_dir, force=True, by="mihad")
        elif _is_set(cancel) and not sent_soft:
            sent_soft = True
            detjob.cancel(job_dir, force=False, by="mihad")
        try:
            info = detjob.get(job_dir)
        except (FileNotFoundError, OSError):
            from workbench.engines.base import EngineResult
            return EngineResult(False, message=f"İş kaydı bulunamadı: {job_dir}")
        if info.state in detjob.FINISHED:
            drain()
            return result_from_job(info)
        if _is_set(detach) and not sent_soft:
            return DETACHED
        detjob.reap_children()
        time.sleep(POLL_SEC)


def run(engine, ctx, dp: str, *, log: Callable[[str], None], cancel, detach, force=None, owner=None,
        on_job: Callable[[detjob.JobInfo], None] | None = None):
    """Hücre işini başlat (ya da aynı girdilerle süren işe BAĞLAN) ve sonucu bekle → EngineResult | DETACHED."""
    from workbench.engines.base import EngineResult
    key = input_key(engine, ctx)
    cur = detjob.find_active(ctx.workdir)
    from_start = True
    if cur is not None:
        if cur.kind != "engine":
            return EngineResult(False, message=f"Bu hücrenin klasöründe başka bir iş sürüyor ({cur.title or cur.job_id});"
                                               " önce durdurun")
        if cur.input_key != key:
            return EngineResult(False, message="Bu hücrede farklı girdilerle başlatılmış bir iş sürüyor; önce durdurun")
        log(f"Süren iş izleniyor ({cur.job_id})")
        job = cur
    else:
        try:
            job = start(engine, ctx, dp, owner=owner)
        except detjob.JobBusy as exc:
            return EngineResult(False, message=f"Bu hücrede bir iş sürüyor ({exc.job.job_id}); önce durdurun")
        except Exception as exc:  # noqa: BLE001
            return EngineResult(False, message=f"Hücre işi başlatılamadı: {exc}")
        if job.survives_parent_exit is False:
            log("UYARI: iş MiHAD'ın iş nesnesinden koparılamadı; MiHAD kapanırsa iş de sonlanabilir.")
    if on_job is not None:
        try:
            on_job(job)
        except Exception:  # noqa: BLE001
            pass
    return wait_result(job, ctx, log=log, cancel=cancel, detach=detach, force=force, from_start=from_start)


def scan_project(project, engines) -> list:
    """dp0'da detached_update motorlu hücrelerin son işleri: [(Cell, JobInfo)] (etkin ya da bitmiş)."""
    out = []
    try:
        cells = list(project._cells.values())
    except AttributeError:
        cells = list(getattr(project, "cells", []) or [])
    for c in cells:
        try:
            eng = engines.get(c.engine_id)
        except Exception:  # noqa: BLE001
            continue
        if not getattr(eng, "detached_update", False):
            continue
        info = find(project, c, "dp0")
        if info is not None:
            out.append((c, info))
    return out
