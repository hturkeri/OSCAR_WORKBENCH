"""Dosya kipi (MIMARI_PLAN.md §6.4): GUI yok; .wbpj yüklenir, işlem uygulanır, hemen kaydedilir.

* Okuma kilitsizdir (`Project.save` atomik `os.replace` ile yazar).
* Yazma: `<proje>.wbpj.mcp.lock` (`O_CREAT|O_EXCL`) -> canlı oturum denetimi yinelenir -> `Project.load` + motorlar ->
  işlem -> `project.save()` -> kilit bırakılır. Hata olursa kaydedilmez (diskteki dosya değişmez).
* Kilit içeriği: {"pid","ctime","purpose":"write"|"job","job_id","ts"}. Bayatlık: "write" -> sahibi ölü ya da 120 sn'den
  eski; "job" -> işin exit.json'u var ya da işçi ölü. Bayat kilit devralınır. Edinme LOCK_WAIT_SEC denenir; olmazsa
  `locked`. Bir iş (job) kilidi bayat değilse beklemeden `locked` döner.
"""
from __future__ import annotations

import contextlib
import json
import os
import threading
import time
from pathlib import Path
from typing import Any, Callable, Iterator, Optional

from . import procutil, wbcore
from .errors import WbMcpError

LOCK_SUFFIX = ".mcp.lock"
LOCK_WAIT_SEC = 10.0
WRITE_STALE_SEC = 120.0
JOB_LAUNCH_GRACE_SEC = 60.0

_local_lock = threading.Lock()


def lock_path(project_path: Path | str) -> Path:
    p = Path(project_path)
    return p.with_name(p.name + LOCK_SUFFIX)


def read_lock(project_path: Path | str) -> Optional[dict]:
    lp = lock_path(project_path)
    try:
        data = json.loads(lp.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return {}           # yazılırken okunmuş / bozuk: yaşına bakılır


def _read_json(p: Path) -> Optional[dict]:
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def lock_is_stale(cfg, project_path: Path | str, info: Optional[dict]) -> bool:
    """Kilit bayat mı (devralınabilir mi)?"""
    lp = lock_path(project_path)
    if info is None:
        return True
    try:
        age = time.time() - lp.stat().st_mtime
    except OSError:
        return True
    if not info:                     # okunamayan kilit: 5 sn'den eskiyse bozuk say
        return age > 5.0
    purpose = info.get("purpose") or "write"
    if purpose == "job":
        jid = str(info.get("job_id") or "")
        jd = Path(cfg.jobs_dir) / jid if jid else None
        if jd is None or not jd.is_dir():
            return age > JOB_LAUNCH_GRACE_SEC
        if (jd / "exit.json").exists():
            return True
        launch = _read_json(jd / "launch.json")
        if not launch:
            return age > JOB_LAUNCH_GRACE_SEC
        return not procutil.identity_alive(launch.get("worker_pid"), launch.get("worker_ctime"))
    ts = float(info.get("ts") or 0.0)
    if time.time() - ts > WRITE_STALE_SEC:
        return True
    return not procutil.identity_alive(info.get("pid"), info.get("ctime"))


def _try_create(lp: Path, payload: dict) -> bool:
    try:
        fd = os.open(str(lp), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
    except FileExistsError:
        return False
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False)
    return True


def _locked_error(project_path: Path, info: Optional[dict]) -> WbMcpError:
    info = info or {}
    if info.get("purpose") == "job":
        msg = (f"Proje şu anda bir güncelleme işi tarafından kilitli: {project_path} (iş: {info.get('job_id')}). "
               "İşin bitmesini bekleyin (get_update_status) ya da cancel_update ile durdurun.")
    else:
        msg = (f"Proje başka bir MCP işlemi tarafından kilitli: {project_path} (pid {info.get('pid')}). "
               "Biraz sonra yeniden deneyin.")
    return WbMcpError(msg, code="locked", details={"lock": info, "project_path": str(project_path)})


def acquire_lock(cfg, project_path: Path | str, *, purpose: str = "write", job_id: Optional[str] = None,
                 timeout: Optional[float] = None) -> dict:
    """Kilidi al; kilit içeriğini döndürür. Alınamazsa WbMcpError(code='locked')."""
    pp = Path(project_path)
    lp = lock_path(pp)
    lp.parent.mkdir(parents=True, exist_ok=True)
    payload = {"pid": os.getpid(), "ctime": procutil.process_ctime(os.getpid()), "purpose": purpose,
               "job_id": job_id, "ts": time.time()}
    deadline = time.monotonic() + (LOCK_WAIT_SEC if timeout is None else max(0.0, float(timeout)))
    while True:
        with _local_lock:
            if _try_create(lp, payload):
                return payload
            info = read_lock(pp)
            if lock_is_stale(cfg, pp, info):
                with contextlib.suppress(OSError):
                    os.remove(lp)
                if _try_create(lp, payload):
                    return payload
                info = read_lock(pp)
        if (info or {}).get("purpose") == "job" or time.monotonic() >= deadline:
            raise _locked_error(pp, info)
        time.sleep(0.1)


def release_lock(project_path: Path | str, *, job_id: Optional[str] = None, force: bool = False) -> bool:
    """Kilidi bırak: yalnız bize (bu pid / bu iş) aitse ya da force. Silindiyse True."""
    pp = Path(project_path)
    info = read_lock(pp)
    if info is None:
        return False
    own = (job_id is not None and info.get("job_id") == job_id) or \
          (job_id is None and info.get("purpose") != "job" and info.get("pid") == os.getpid())
    if not (own or force):
        return False
    try:
        os.remove(lock_path(pp))
        return True
    except OSError:
        return False


@contextlib.contextmanager
def project_lock(cfg, project_path: Path | str, timeout: Optional[float] = None) -> Iterator[dict]:
    info = acquire_lock(cfg, project_path, purpose="write", timeout=timeout)
    try:
        yield info
    finally:
        release_lock(project_path)


# --------------------------------------------------------------------------------------------- işlemler
def running_job_for(cfg, project_path: Path | str) -> Optional[str]:
    """Bu projede çalışan güncelleme işi (kilit purpose=job ve bayat değil) varsa iş kimliği."""
    info = read_lock(project_path)
    if info and info.get("purpose") == "job" and not lock_is_stale(cfg, project_path, info):
        return str(info.get("job_id") or "") or None
    return None


def _ensure_not_live(cfg, project_path: Path) -> None:
    from .target import sessions_for_path
    live = sessions_for_path(cfg, project_path)
    if live:
        raise WbMcpError(f"Proje şu anda MiHAD penceresinde açık (pid {live[0].get('pid')}): {project_path}. "
                         "Dosya kipinde yazılmaz; işlemi canlı kipte yapın (session verin ya da project ile aynı yolu "
                         "kullanın).", code="conflict", details={"session_pid": live[0].get("pid")})


def read_op(cfg, project_path: Path, action: str, args: Optional[dict] = None, *,
            with_engines: bool = False) -> dict:
    """Salt okunur eylem: yükle -> remote_ops.execute. Çalışan iş varsa `job_running` eklenir."""
    c = wbcore.core()
    prj = wbcore.load_project(project_path, attach_engines=with_engines)
    ctx = wbcore.op_context(with_engines=with_engines)
    env = c.remote_ops.execute(prj, action, dict(args or {}), ctx=ctx)
    jid = running_job_for(cfg, project_path)
    if jid:
        env["job_running"] = jid
    return env


def with_project(cfg, project_path: Path, fn: Callable[[Any], Any], *, save: bool | Callable[[Any], bool] = True,
                 lock_timeout: Optional[float] = None) -> tuple[Any, Any, bool]:
    """Kilit altında yükle -> fn(project) -> (gerekirse) kaydet. (fn sonucu, proje, kaydedildi) döndürür.

    `save` bir işlevse fn sonucuyla çağrılır (ör. kuru çalıştırmada False). fn hata verirse kaydedilmez."""
    pp = Path(project_path)
    with project_lock(cfg, pp, timeout=lock_timeout):
        _ensure_not_live(cfg, pp)
        prj = wbcore.load_project(pp, attach_engines=True)
        res = fn(prj)
        do_save = save(res) if callable(save) else bool(save)
        if do_save:
            try:
                prj.save()
            except OSError as exc:
                raise WbMcpError(f"Proje kaydedilemedi: {pp} ({exc})", code="io_error") from exc
        return res, prj, do_save


def write_op(cfg, project_path: Path, action: str, args: Optional[dict] = None) -> tuple[dict, Any, bool]:
    """Değiştirici eylem (kilitli): yükle -> execute -> kaydet. (zarf, proje, kaydedildi)."""
    c = wbcore.core()

    def fn(prj):
        return c.remote_ops.execute(prj, action, dict(args or {}), ctx=wbcore.op_context())
    return with_project(cfg, project_path, fn)


def apply_ops(cfg, project_path: Path, operations: list, *, atomic: bool, dry_run: bool) -> tuple[dict, Any, bool]:
    c = wbcore.core()

    def fn(prj):
        return c.remote_ops.apply_operations(prj, list(operations), atomic=atomic, dry_run=dry_run,
                                             ctx=wbcore.op_context())

    def should_save(res: dict) -> bool:
        return not dry_run and int(res.get("applied") or 0) > 0
    return with_project(cfg, project_path, fn, save=should_save)


def create_project(cfg, path: Path, *, overwrite: bool = False) -> dict:
    """Boş proje kaydet. Var olan dosyada overwrite yoksa `conflict`."""
    c = wbcore.core()
    p = Path(path)
    if p.suffix.lower() != ".wbpj":
        p = p.with_suffix(".wbpj")
    with project_lock(cfg, p):
        _ensure_not_live(cfg, p)
        if p.exists() and not overwrite:
            raise WbMcpError(f"Dosya zaten var: {p}. Üzerine yazmak için overwrite=true verin.", code="conflict",
                             details={"path": str(p)})
        prj = c.Project()
        try:
            saved = prj.save(p)
        except OSError as exc:
            raise WbMcpError(f"Proje kaydedilemedi: {p} ({exc})", code="io_error") from exc
    return {"path": str(saved), "files_dir": str(prj.dir)}
