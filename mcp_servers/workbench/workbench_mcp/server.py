"""MCP sunucu yüzeyi: 38 araç, kaynaklar, istemler (MIMARI_PLAN.md §6.6, §6.7).

Kurallar:
  * Yalnız bu dosya `mcp`'yi içe aktarır. Alt katmanlar düz dict döndürür ve `WbMcpError` / `RemoteOpError` fırlatır.
  * `WbMcpError`/`RemoteOpError` -> `ToolError("<Türkçe ileti> [kod]")`; beklenmeyen hata -> Türkçe genel ileti +
    traceback günlüğe (state_dir/server.log).
  * stdout'a ASLA yazılmaz (JSON-RPC akışı). Araç gövdeleri `_quiet()` içinde (stdout -> stderr).
  * Araçlar yalnız `remote_ops.ACTIONS` beyaz listesindeki eylemleri ve köprü eylemlerini çağırır; betik/günlük
    çalıştırma aracı yoktur.
  * Eşzamansız olmayan araçlar SDK tarafından iş parçacığında çalıştırılır (olay döngüsü bloke olmaz).

Bu dosyada `from __future__ import annotations` KULLANILMAZ: SDK araç şemalarını gerçek tür açıklamalarından üretir.
"""
import contextlib
import functools
import inspect
import json
import logging
import os
import platform
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Union

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ResourceError, ToolError
from mcp_types import ToolAnnotations

from . import __version__, filemode, gui_launch, livemode, wbcore
from .config import ServerConfig
from .errors import WbMcpError
from .jobs import JobStore
from .prompts_tr import (DOCS, INSTRUCTIONS_TR, TOOL_DESC, build_cfd_workflow_text, connect_systems_text,
                         diagnose_project_text, parametric_study_text)
from .sandbox import Sandbox
from .target import Target, list_sessions, resolve_target, same_path, session_brief, sessions_for_path

log = logging.getLogger("workbench_mcp.server")

MAX_RESPONSE_CHARS = 55_000
POLL_SEC = 1.0
MAX_OPERATIONS = 200
TOOL_NAMES = (
    "server_info", "list_templates", "list_sessions", "list_projects", "describe_project", "get_cell",
    "connection_options", "validate_project", "get_update_status", "get_journal", "read_doc", "plan_update",
    "list_design_data", "tail_cell_log", "open_workbench", "create_project", "add_system", "connect_cells",
    "disconnect", "delete_system", "modify_system", "duplicate_system", "replace_cell_source", "set_cell_settings",
    "reset_cell", "parameters", "design_points", "requirements", "apply_operations", "auto_layout", "update",
    "cancel_update", "save_project", "gui_command", "watch_cell", "gui_sessions", "gui_snapshot", "gui_watch",
)
RO_TOOLS = TOOL_NAMES[:14] + ("gui_sessions", "gui_snapshot", "gui_watch")
TAIL_MAX_LINES = 400
Scalar = Union[float, int, str, bool]


# ============================================================================================ yardımcılar
_quiet_lock = threading.Lock()
_quiet_depth = 0
_quiet_stack: Optional[contextlib.ExitStack] = None


@contextlib.contextmanager
def _quiet():
    """Kütüphane çağrılarında stdout'u stderr'e yönlendir (iç içe/eşzamanlı çağrılarda sayaçla güvenli)."""
    global _quiet_depth, _quiet_stack
    with _quiet_lock:
        if _quiet_depth == 0:
            _quiet_stack = contextlib.ExitStack()
            _quiet_stack.enter_context(contextlib.redirect_stdout(sys.stderr))
        _quiet_depth += 1
    try:
        yield
    finally:
        with _quiet_lock:
            _quiet_depth -= 1
            if _quiet_depth == 0 and _quiet_stack is not None:
                _quiet_stack.close()
                _quiet_stack = None


def _json_len(o: Any) -> int:
    return len(json.dumps(o, ensure_ascii=False, default=str))


def _shrink(o: Any, list_cap: int, str_cap: int) -> Any:
    if isinstance(o, str):
        return o if len(o) <= str_cap else o[:str_cap] + "…"
    if isinstance(o, (list, tuple)):
        return [_shrink(x, list_cap, str_cap) for x in o[:list_cap]]
    if isinstance(o, dict):
        items = list(o.items())
        return {k: _shrink(v, list_cap, str_cap) for k, v in items[:max(list_cap, 40)]}
    return o


def clip(obj: Any, max_chars: int = MAX_RESPONSE_CHARS) -> Any:
    """Yanıtı JSON olarak `max_chars` altında tut: uzun liste/metinleri kademeli kırpar, `truncated: true` ekler."""
    try:
        if _json_len(obj) <= max_chars:
            return obj
    except (TypeError, ValueError):
        obj = json.loads(json.dumps(obj, ensure_ascii=False, default=str))
    for list_cap, str_cap in ((200, 4000), (100, 2000), (50, 1000), (25, 600), (10, 300), (5, 150)):
        cut = _shrink(obj, list_cap, str_cap)
        info = {"list_cap": list_cap, "str_cap": str_cap, "original_chars": _json_len(obj)}
        if isinstance(cut, dict):
            cut["truncated"] = True
            cut["truncation"] = info
        else:
            cut = {"result": cut, "truncated": True, "truncation": info}
        if _json_len(cut) <= max_chars:
            return cut
    return {"truncated": True, "truncation": {"original_chars": _json_len(obj)},
            "error_tr": "Yanıt çok büyük olduğu için içeriği atlandı; daha dar bir istek (detail=brief, include, "
                        "tail) deneyin."}


def _err_text(exc: BaseException) -> Optional[str]:
    """WbMcpError / RemoteOpError (ördek tipleme) -> 'ileti [kod]' (+ kısa ayrıntı)."""
    msg = getattr(exc, "message_tr", None)
    code = getattr(exc, "code", None)
    if not isinstance(msg, str) or not isinstance(code, str):
        return None
    text = f"{msg} [{code}]"
    details = getattr(exc, "details", None) or {}
    if details:
        try:
            dj = json.dumps(details, ensure_ascii=False, default=str)
            if len(dj) <= 1500:
                text += f" Ayrıntı: {dj}"
        except (TypeError, ValueError):
            pass
    return text


def _guard(fn):
    """WbMcpError/RemoteOpError -> ToolError; beklenmeyen hata -> genel Türkçe ileti + günlük."""
    name = fn.__name__

    def _convert(exc: BaseException):
        if isinstance(exc, ToolError):
            return exc
        t = _err_text(exc)
        if t is not None:
            return ToolError(t)
        if isinstance(exc, NotImplementedError):
            return ToolError(f"'{name}': MiHAD çekirdeğinin bu işlevi henüz uygulanmamış (remote_ops/remote_channel "
                             "sürümünü güncelleyin). [internal]")
        log.exception("Araç '%s' beklenmeyen hata verdi", name)
        return ToolError(f"'{name}' çalışırken beklenmeyen bir iç hata oluştu ({type(exc).__name__}). Ayrıntı sunucu "
                         "günlüğünde (state_dir/server.log). Girdileri kontrol edip yeniden deneyin; sürerse "
                         "server_info çıktısıyla birlikte bildirin. [internal]")

    if inspect.iscoroutinefunction(fn):
        @functools.wraps(fn)
        async def awrapper(*a, **k):
            try:
                return await fn(*a, **k)
            except Exception as exc:  # noqa: BLE001
                raise _convert(exc) from None
        return awrapper

    @functools.wraps(fn)
    def wrapper(*a, **k):
        try:
            with _quiet():
                return fn(*a, **k)
        except Exception as exc:  # noqa: BLE001
            raise _convert(exc) from None
    return wrapper


def _clean(d: Dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in d.items() if v is not None}


def _is_envelope(x: Any) -> bool:
    return isinstance(x, dict) and "action" in x and "result" in x


def _schematic(desc: Optional[dict]) -> List[Dict[str, Any]]:
    if not isinstance(desc, dict):
        return []
    out = []
    for s in desc.get("systems") or []:
        cells = ", ".join(f"{c.get('uid')}:{c.get('type')}:{c.get('state')}" + ("" if c.get("owned", True)
                                                                                 else "(paylaşılan)")
                          for c in s.get("cells") or [])
        out.append({"letter": s.get("letter"), "sid": s.get("sid"), "title": s.get("title"), "cells": cells})
    return out


def _with_suffix(p: str) -> str:
    return p if str(p).lower().endswith(".wbpj") else str(p) + ".wbpj"


# ============================================================================================ uygulama durumu
class _App:
    def __init__(self, cfg: ServerConfig) -> None:
        self.cfg = cfg
        wbcore.init(cfg)
        self.sb = Sandbox(cfg)
        self.store = JobStore(cfg)

    @property
    def ro(self):
        return wbcore.core().remote_ops

    # ----------------------------------------------------------------------------- hedef
    def target(self, project: Optional[str], session: Optional[int], *, need_write: bool,
               must_exist: bool = True) -> Target:
        return resolve_target(self.cfg, self.sb, project, session, need_write=need_write, must_exist=must_exist)

    def meta(self, t: Target) -> dict[str, Any]:
        return {"mode": t.mode, "session": t.pid, "project_path": t.project_path}

    # ----------------------------------------------------------------------------- okuma
    def read(self, project: Optional[str], session: Optional[int], action: str, args: Dict[str, Any], *,
             with_engines: bool = False) -> dict[str, Any]:
        t = self.target(project, session, need_write=False)
        args = _clean(args)
        if t.mode == "live":
            env = livemode.call(self.cfg, t.session, action, args)
        else:
            env = filemode.read_op(self.cfg, t.path, action, args, with_engines=with_engines)
        res = env.get("result") if _is_envelope(env) else env
        out: Dict[str, Any] = dict(res) if isinstance(res, dict) else {"result": res}
        for k, v in self.meta(t).items():
            if k == "project_path":
                out.setdefault(k, v)
            else:
                out[k] = v
        if isinstance(env, dict) and env.get("job_running"):
            out["job_running"] = env["job_running"]
            out["hint_tr"] = (f"Bu projede güncelleme işi sürüyor ({env['job_running']}); diskteki durum güncelleme "
                              "öncesidir. get_update_status ile izleyin.")
        if isinstance(env, dict) and env.get("warnings_tr"):
            out.setdefault("warnings_tr", env["warnings_tr"])
        return clip(out)

    # ----------------------------------------------------------------------------- yazma
    def live_brief(self, session: dict) -> Optional[dict]:
        try:
            env = livemode.call(self.cfg, session, "describe", {"detail": "brief"})
            return env.get("result") if _is_envelope(env) else env
        except Exception:  # noqa: BLE001 - özet isteğe bağlı
            return None

    def envelope(self, t: Target, env: Any, desc: Optional[dict], saved: bool,
                 extra_warn: Optional[List[str]] = None) -> dict[str, Any]:
        if _is_envelope(env):
            result, changed = env.get("result"), env.get("changed", True)
            relettered = env.get("relettered") or {"systems": {}, "cells": {}}
            warns = list(env.get("warnings_tr") or [])
        else:
            result, changed = env, True
            relettered = (env or {}).get("relettered") if isinstance(env, dict) else None
            relettered = relettered or {"systems": {}, "cells": {}}
            warns = list((env or {}).get("warnings_tr") or []) if isinstance(env, dict) else []
        warns += list(extra_warn or [])
        if t.mode == "live":
            hint = "Değişiklik MiHAD penceresinde uygulandı (Ctrl+Z ile geri alınabilir); diske yazmak için save_project."
        else:
            hint = "Değişiklik diskteki projeye kaydedildi." if saved else "Proje diske yazılmadı."
        if relettered.get("systems") or relettered.get("cells"):
            hint += " DİKKAT: sistem harfleri kaydı (relettered); sonraki çağrılarda yeni harfleri ya da sid/cid kullanın."
        out = {"ok": True, **self.meta(t), "saved": bool(saved), "changed": bool(changed), "result": result,
               "relettered": relettered, "warnings_tr": warns, "schematic": _schematic(desc), "hint_tr": hint}
        if t.mode == "file" and desc is not None and t.path is not None:
            out["project_path"] = str(t.path)
        return clip(out)

    def mutate(self, project: Optional[str], session: Optional[int], action: str, args: Dict[str, Any],
               *, warn_open_edits: bool = False) -> dict[str, Any]:
        t = self.target(project, session, need_write=True)
        args = _clean(args)
        extra: List[str] = []
        if t.mode == "live":
            if warn_open_edits:
                try:
                    st = livemode.status(self.cfg, t.session)
                    if st.get("open_edits"):
                        extra.append("MiHAD'de açık bileşen düzenlemesi var (" + ", ".join(map(str, st["open_edits"]))
                                     + "); silinen/değiştirilen hücrenin düzenleyicisi açıksa kapatın.")
                except Exception:  # noqa: BLE001
                    pass
            env = livemode.call(self.cfg, t.session, action, args)
            return self.envelope(t, env, self.live_brief(t.session), False, extra)
        env, prj, saved = filemode.write_op(self.cfg, t.path, action, args)
        return self.envelope(t, env, self.ro.describe_project(prj, "brief"), saved, extra)

    # ----------------------------------------------------------------------------- güncelleme durumu
    def live_update_status(self, s: dict, update_no: Optional[int], wait_sec: float, log_lines: int) -> dict[str, Any]:
        deadline = time.monotonic() + max(0.0, wait_sec)
        while True:
            st = livemode.status(self.cfg, s, log_lines)
            lu = st.get("last_update")
            if not lu:
                raise WbMcpError("Bu MiHAD oturumunda henüz MCP/GUI güncellemesi yok.", code="not_found")
            mine = update_no is None or int(lu.get("update_no") or -1) == int(update_no)
            running = bool(lu.get("running")) and mine
            if not running or time.monotonic() >= deadline:
                break
            time.sleep(POLL_SEC)
        pid = int(s.get("pid") or 0)
        uid = f"live:{pid}:{lu.get('update_no')}"
        out: Dict[str, Any] = {"update_id": uid, "mode": "live", "session": pid,
                               "project_path": st.get("project_path"), "label_tr": lu.get("label_tr"),
                               "request": lu.get("request"), "log": st.get("log") or [],
                               "cell_jobs": st.get("cell_jobs") or []}
        if not mine:
            out.update({"state": "unknown", "finished": True, "ok": None,
                        "hint_tr": f"Bu pencerede daha yeni bir güncelleme başlatılmış ({uid}); istenen güncellemenin "
                                   "sonucu artık izlenemiyor. describe_project ile durumlara bakın."})
            return out
        res = lu.get("result") or {}
        if lu.get("running"):
            state = "running"
        elif lu.get("cancelled") or res.get("cancelled"):
            state = "cancelled"
        else:
            state = "done" if lu.get("ok") else "error"
        out.update({"state": state, "finished": state != "running", "ok": lu.get("ok"), "result": res or None,
                    "cells": res.get("cells") or {}, "failed": res.get("failed") or [],
                    "started_ts": lu.get("started_ts"), "ended_ts": lu.get("ended_ts"),
                    "busy_label": st.get("busy_label")})
        return out

    def file_update_status(self, job_id: str, wait_sec: float, log_lines: int) -> dict[str, Any]:
        deadline = time.monotonic() + max(0.0, wait_sec)
        while True:
            st = self.store.status(job_id, log_lines=log_lines)
            if st["finished"] or time.monotonic() >= deadline:
                return st
            time.sleep(POLL_SEC)

    # ----------------------------------------------------------------------------- ayrık hücre işleri
    def file_cell_job(self, path: Path, cell_ref: str) -> tuple:
        """Dosya kipi (salt okunur): proje yüklenir; (proje, hücre, Updater, iş|None). Proje kaydedilmez."""
        c = wbcore.core()
        prj = wbcore.load_project(path, attach_engines=True)
        cell = c.remote_ops.resolve_cell(prj, cell_ref)
        up = c.Updater(prj, prj.engines, log=lambda *_a: None, settings=prj.settings)
        job = None
        fn = getattr(up, "cell_job", None)
        if callable(fn):
            job = fn(cell.uid)
        elif c.celljobs is not None:
            job = c.celljobs.find(prj, cell)
        return prj, cell, up, job

    def live_cell_job_dir(self, t: Target, cell_ref: str) -> tuple:
        """Canlı kip: (uid, iş klasörü|None). Önce pencerenin etkin işleri, sonra diskteki proje (biten işler)."""
        env = livemode.call(self.cfg, t.session, "describe_cell", {"cell": cell_ref, "include": []})
        res = env.get("result") if _is_envelope(env) else env
        info = (res or {}).get("cell") or {}
        uid, cid = info.get("uid") or cell_ref, info.get("cid")
        st = livemode.status(self.cfg, t.session)
        for j in st.get("cell_jobs") or []:
            if j.get("cell") == uid and j.get("job_dir"):
                return uid, j["job_dir"]
        pp = t.project_path
        if pp and Path(pp).is_file():
            _prj, _cell, _up, job = self.file_cell_job(Path(pp), cid or uid)
            if job is not None:
                return uid, str(job.job_dir)
        return uid, None

    def clamp_wait(self, wait_sec: Optional[float]) -> tuple:
        want = max(0.0, float(wait_sec or 0.0))
        return min(want, float(self.cfg.max_wait_sec)), want > self.cfg.max_wait_sec


def _unfulfilled_hint(out: Dict[str, Any]) -> None:
    """Biten güncellemede girdisiz (unfulfilled) hücre kaldıysa ajanı uyar: 'ok' olsa da o hücreler koşmadı."""
    if not out.get("finished") or out.get("hint_tr"):
        return
    res = out.get("result") if isinstance(out.get("result"), dict) else {}
    cells = res.get("cells") or out.get("cells") or {}
    miss = sorted(u for u, st in cells.items() if st == "unfulfilled")
    if miss:
        out["hint_tr"] = ("Girdisi olmayan (unfulfilled) hücreler koşmadı: " + ", ".join(miss[:12])
                          + ("…" if len(miss) > 12 else "") + ". validate_project ile eksik girdiyi/bağı görün "
                          "(kök hücreye set_cell_settings ile dosya verin ya da kaynak bağlayın), sonra yeniden update.")


def _job_brief(uid: str, job: Any) -> Dict[str, Any]:
    from .jobs import _job_brief as jb
    return jb(uid, job)


def _decode_line(raw: bytes) -> str:
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1254", errors="replace")


def _inside(p: Path, root: str) -> bool:
    """p, root klasörünün altında mı (çözülmüş yollarla)? root boşsa False."""
    if not root:
        return False
    try:
        rp, rr = os.path.normcase(os.path.realpath(p)), os.path.normcase(os.path.realpath(root))
    except (OSError, ValueError):
        return False
    return rp == rr or rp.startswith(rr.rstrip("\\/") + os.sep)


def _tail_file(p: Path, n: int, max_bytes: int = 512 * 1024) -> tuple:
    """(son n satır, dosya boyu). Tutamaç açık tutulmaz (yazan süreçle paylaşımlı okuma)."""
    with open(p, "rb") as fh:
        fh.seek(0, os.SEEK_END)
        size = fh.tell()
        start = max(0, size - max_bytes)
        fh.seek(start)
        data = fh.read()
    lines = data.replace(b"\r\n", b"\n").replace(b"\r", b"\n").split(b"\n")
    if start > 0 and lines:
        lines = lines[1:]
    if lines and lines[-1] == b"":
        lines = lines[:-1]
    return [_decode_line(x) for x in lines[-n:]] if n > 0 else [], size


def _parse_live_id(update_id: str) -> tuple:
    try:
        _p, pid, n = update_id.split(":", 2)
        return int(pid), int(n)
    except ValueError as exc:
        raise WbMcpError(f"Geçersiz canlı güncelleme kimliği: {update_id!r} (biçim live:<pid>:<no>).",
                         code="invalid") from exc


def _only(op: str, given: Dict[str, Any], allowed: tuple) -> None:
    extra = sorted(k for k, v in given.items() if v is not None and k not in allowed)
    if extra:
        raise WbMcpError(f"op={op} için kullanılmayan argüman(lar): {', '.join(extra)}. Bu işlem şunları alır: "
                         f"{', '.join(allowed) or '-'}", code="invalid")


# ============================================================================================ sunucu
def build_server(cfg: ServerConfig) -> MCPServer:
    app = _App(cfg)
    sb, store = app.sb, app.store

    server = MCPServer(name="workbench", title="MiHAD Workbench MCP", version=__version__,
                       instructions=INSTRUCTIONS_TR)

    def tool(name: str, *, ro: bool = False, destructive: bool = False, idempotent: Optional[bool] = None):
        ann = ToolAnnotations(readOnlyHint=ro, destructiveHint=destructive if not ro else None,
                              idempotentHint=idempotent, openWorldHint=False, title=name)

        def deco(fn):
            wrapped = _guard(fn)
            server.tool(name=name, description=TOOL_DESC[name], annotations=ann)(wrapped)
            return fn
        return deco

    # ---------------------------------------------------------------------------------------- bilgi
    @tool("server_info", ro=True, idempotent=True)
    def server_info() -> dict[str, Any]:
        try:
            from importlib.metadata import version as _v
            mcp_v = _v("mcp")
        except Exception:  # noqa: BLE001
            mcp_v = None
        warns = list(cfg.warnings_tr)
        api = None
        try:
            api = wbcore.api_version()
            if api != wbcore.EXPECTED_API_VERSION:
                warns.append(f"remote_ops.API_VERSION={api}, sunucu {wbcore.EXPECTED_API_VERSION} bekliyor.")
        except Exception as exc:  # noqa: BLE001
            warns.append(f"MiHAD çekirdeği yüklenemedi: {exc}")
        qt = wbcore.qt_modules_loaded()
        if qt:
            warns.append(f"Sunucu sürecinde Qt modülü yüklü: {', '.join(qt[:5])}")
        sessions = [session_brief(s) for s in list_sessions(cfg)]
        return clip({
            "server_version": __version__, "mcp_version": mcp_v, "python": sys.version.split()[0],
            "platform": platform.platform(), "repo_root": str(cfg.repo_root), "work_dir": str(cfg.work_dir),
            "state_dir": str(cfg.state_dir), "roots": sb.describe(),
            "limits": {"max_jobs": cfg.max_jobs, "max_wait_sec": cfg.max_wait_sec,
                       "gui_timeout_sec": cfg.gui_timeout_sec, "keep_jobs_days": cfg.keep_jobs_days,
                       "max_operations": MAX_OPERATIONS},
            "core_api_version": api, "engines": "sahte" if wbcore.fake_engines() else "gerçek",
            "sessions": sessions, "running_jobs": store.running(), "warnings_tr": warns,
            "hint_tr": ("Canlı kip için open_workbench; dosya kipi için project=<.wbpj>. Önce describe_project. "
                        "Güncelleme: update -> get_update_status(wait_sec) döngüsü."),
        })

    @tool("list_templates", ro=True, idempotent=True)
    def list_templates() -> dict[str, Any]:
        ro = app.ro
        out = dict(ro.list_templates())
        out["connection_rules"] = ro.connection_rules()
        return clip(out)

    @tool("list_sessions", ro=True, idempotent=True)
    def list_sessions_tool() -> dict[str, Any]:
        ss = [session_brief(s) for s in list_sessions(cfg)]
        hint = ("Açık MiHAD penceresi yok; open_workbench ile açın ya da project ile dosya kipinde çalışın."
                if not ss else "Birden çok pencere varsa araçlara session=<pid> verin.")
        return {"sessions": ss, "count": len(ss), "hint_tr": hint}

    @tool("list_projects", ro=True, idempotent=True)
    def list_projects(directory: Optional[str] = None, limit: int = 50) -> dict[str, Any]:
        limit = max(1, min(int(limit), 500))
        bases = [sb.resolve(directory, must_exist=True, kind="dir")] if directory else \
            [r.path for r in cfg.roots if r.path.is_dir()]
        skip = {".git", ".venv", "venv", "__pycache__", "node_modules", "bilesenler", ".wb_mcp", ".pm_mcp"}
        found: Dict[str, Path] = {}
        for base in bases:
            base_depth = len(Path(base).parts)
            for dirpath, dirnames, filenames in os.walk(base):
                dirnames[:] = [d for d in dirnames if d not in skip and not d.endswith("_files")
                               and not d.startswith(".")]
                if len(Path(dirpath).parts) - base_depth >= 6:
                    dirnames[:] = []
                for f in filenames:
                    if f.lower().endswith(".wbpj"):
                        p = Path(dirpath) / f
                        found.setdefault(os.path.normcase(str(p.resolve())), p.resolve())
        sessions = list_sessions(cfg)
        rows = []
        for p in found.values():
            try:
                mt = p.stat().st_mtime
            except OSError:
                continue
            live = [int(s.get("pid") or 0) for s in sessions if same_path(s.get("project_path"), p)]
            rows.append({"name": p.stem, "path": str(p), "mtime": time.strftime("%Y-%m-%dT%H:%M:%S",
                                                                                 time.localtime(mt)),
                         "_mt": mt, "live_sessions": live, "job_running": filemode.running_job_for(cfg, p)})
        rows.sort(key=lambda r: r["_mt"], reverse=True)
        for r in rows:
            r.pop("_mt", None)
        return clip({"projects": rows[:limit], "count": len(rows), "searched": [str(b) for b in bases]})

    # ---------------------------------------------------------------------------------------- okuma
    @tool("describe_project", ro=True, idempotent=True)
    def describe_project(detail: Literal["brief", "normal", "full"] = "normal", project: Optional[str] = None,
                         session: Optional[int] = None) -> dict[str, Any]:
        return app.read(project, session, "describe", {"detail": detail})

    @tool("get_cell", ro=True, idempotent=True)
    def get_cell(cell: str, include: Optional[List[str]] = None, project: Optional[str] = None,
                 session: Optional[int] = None) -> dict[str, Any]:
        return app.read(project, session, "describe_cell", {"cell": cell, "include": include}, with_engines=True)

    @tool("connection_options", ro=True, idempotent=True)
    def connection_options(cell: Optional[str] = None, template_id: Optional[str] = None,
                           include_blocked: bool = False, project: Optional[str] = None,
                           session: Optional[int] = None) -> dict[str, Any]:
        if not cell and not template_id:
            raise WbMcpError("cell ya da template_id verin.", code="invalid")
        return app.read(project, session, "connection_options",
                        {"cell": cell, "template_id": template_id, "include_blocked": bool(include_blocked)})

    @tool("validate_project", ro=True, idempotent=True)
    def validate_project(deep: bool = False, project: Optional[str] = None,
                         session: Optional[int] = None) -> dict[str, Any]:
        return app.read(project, session, "validate", {"deep": bool(deep)}, with_engines=bool(deep))

    @tool("get_update_status", ro=True, idempotent=True)
    def get_update_status(update_id: Optional[str] = None, wait_sec: float = 0.0, log_lines: int = 20,
                          project: Optional[str] = None, session: Optional[int] = None) -> dict[str, Any]:
        wait, clamped = app.clamp_wait(wait_sec)
        log_lines = int(max(0, min(200, log_lines)))
        if update_id and update_id.startswith("live:"):
            pid, n = _parse_live_id(update_id)
            ss = [s for s in list_sessions(cfg) if int(s.get("pid") or 0) == pid]
            if not ss:
                raise WbMcpError(f"{pid} numaralı MiHAD penceresi artık açık değil; güncellemenin sonucu izlenemiyor.",
                                 code="no_session")
            out = app.live_update_status(ss[0], n, wait, log_lines)
        elif update_id:
            out = app.file_update_status(update_id, wait, log_lines)
        else:
            t = app.target(project, session, need_write=False)
            if t.mode == "live":
                out = app.live_update_status(t.session, None, wait, log_lines)
            else:
                jid = store.latest_for(t.path)
                if not jid:
                    raise WbMcpError(f"Bu proje için MCP güncelleme işi yok: {t.path}", code="not_found")
                out = app.file_update_status(jid, wait, log_lines)
        if clamped:
            out["clamped_to_sec"] = cfg.max_wait_sec
        if not out.get("finished"):
            out.setdefault("hint_tr", "Sürüyor: get_update_status(update_id, wait_sec=40) çağrısını yineleyin.")
        _unfulfilled_hint(out)
        return clip(out)

    @tool("get_journal", ro=True, idempotent=True)
    def get_journal(tail: int = 50, project: Optional[str] = None, session: Optional[int] = None) -> dict[str, Any]:
        return app.read(project, session, "journal", {"tail": max(0, int(tail))})

    @tool("read_doc", ro=True, idempotent=True)
    def read_doc(name: Optional[str] = None, max_chars: int = 40000, offset: int = 0) -> dict[str, Any]:
        if not name:
            return {"docs": [{"name": k, "path": v, "exists": (cfg.repo_root / v).is_file()} for k, v in DOCS.items()]}
        key = name.strip().upper().removesuffix(".MD")
        if key not in DOCS:
            raise WbMcpError(f"Bilinmeyen belge: {name}. Seçenekler: {', '.join(DOCS)}", code="not_found")
        p = cfg.repo_root / DOCS[key]
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            raise WbMcpError(f"Belge okunamadı: {p} ({exc})", code="not_found") from exc
        offset = max(0, int(offset))
        max_chars = max(1000, min(int(max_chars), 50000))
        part = text[offset:offset + max_chars]
        out = {"name": key, "path": str(p), "total_chars": len(text), "offset": offset, "text": part}
        if offset + len(part) < len(text):
            out["next_offset"] = offset + len(part)
        return out

    @tool("plan_update", ro=True, idempotent=True)
    def plan_update(scope: Literal["project", "system", "cell", "design_points"] = "project",
                    target: Optional[str] = None, design_points: Optional[List[str]] = None, include_dx: bool = False,
                    project: Optional[str] = None, session: Optional[int] = None) -> dict[str, Any]:
        return app.read(project, session, "plan_update", {"scope": scope, "target": target,
                                                          "design_points": design_points,
                                                          "include_dx": bool(include_dx) if scope == "project" else None})

    @tool("list_design_data", ro=True, idempotent=True)
    def list_design_data(what: Literal["parameters", "design_points", "requirements", "available_parameters"],
                         cell: Optional[str] = None, project: Optional[str] = None,
                         session: Optional[int] = None) -> dict[str, Any]:
        if what in ("requirements", "available_parameters") and not cell:
            raise WbMcpError(f"what={what} için cell gerekli.", code="invalid")
        action = {"parameters": "list_parameters", "design_points": "list_design_points",
                  "requirements": "list_requirements", "available_parameters": "available_parameters"}[what]
        args = {"cell": cell} if what in ("requirements", "available_parameters") else {}
        return app.read(project, session, action, args, with_engines=(what == "available_parameters"))

    @tool("tail_cell_log", ro=True, idempotent=True)
    def tail_cell_log(cell: str, lines: int = 80, source: Literal["tool", "engine"] = "tool",
                      project: Optional[str] = None, session: Optional[int] = None) -> dict[str, Any]:
        n = int(max(1, min(TAIL_MAX_LINES, lines)))
        dj = wbcore.detjob()
        t = app.target(project, session, need_write=False)
        if t.mode == "live":
            uid, job_dir = app.live_cell_job_dir(t, cell)
        else:
            _prj, c_, _up, job0 = app.file_cell_job(t.path, cell)
            uid, job_dir = c_.uid, (str(job0.job_dir) if job0 is not None else None)
        if not job_dir:
            raise WbMcpError(f"{uid} hücresinde ayrık iş kaydı yok (hücre ayrık işle güncellenmemiş ya da motoru "
                             "desteklemiyor).", code="not_found", details={"cell": uid})
        job = dj.get(job_dir)
        watch = dict(getattr(job, "watch", None) or {})
        engine_log = Path(str(job.job_dir)) / "log.txt"
        log_path = engine_log
        note = None
        if source == "tool":
            tl = watch.get("log")
            if tl and Path(str(tl)).is_file() and _inside(Path(str(tl)), getattr(job, "anchor", "") or ""):
                log_path = Path(str(tl))      # yalnız hücre dizini altındaki araç logu (iş kaydı diskte bir dosyadır)
            else:
                note = ("Araç logu henüz yok (iş hazırlık aşamasında olabilir); motor/olay günlüğü (source=engine) "
                        "gösteriliyor.")
        try:
            out_lines, size = _tail_file(log_path, n)
        except FileNotFoundError:
            out_lines, size = [], 0
        out: Dict[str, Any] = {"cell": uid, "mode": t.mode, "source": "tool" if log_path != engine_log else "engine",
                               "log_path": str(log_path), "size_bytes": size, "lines": out_lines,
                               "job": _job_brief(uid, job)}
        if note:
            out["note_tr"] = note
        if job.active():
            out["hint_tr"] = "İş sürüyor; yeniden çağırarak logu izleyin ya da watch_cell ile arayüzde açın."
        return clip(out)

    # ---------------------------------------------------------------------------------------- GUI / proje
    @tool("open_workbench", idempotent=True)
    def open_workbench(project: Optional[str] = None, wait_sec: float = 30.0, wait_idle: bool = True) -> dict[str, Any]:
        p = None
        if project:
            pa = sb.absolute(_with_suffix(project))
            if not sessions_for_path(cfg, pa):
                pa = sb.resolve(pa, must_exist=True, kind="file")
            p = pa
        res = gui_launch.open_workbench(cfg, p, wait_sec=max(5.0, min(float(wait_sec), 120.0)),
                                        wait_idle=bool(wait_idle))
        res.setdefault("hint_tr", "MiHAD açık; sonraki araçlar canlı kipte çalışır (session="
                       f"{(res.get('session') or {}).get('pid')}).")
        return res

    @tool("create_project")
    def create_project(path: str, overwrite: bool = False, open_in_gui: bool = False) -> dict[str, Any]:
        p = sb.resolve(_with_suffix(path), write=True, kind="file")
        res = filemode.create_project(cfg, p, overwrite=bool(overwrite))
        out: Dict[str, Any] = {"ok": True, "mode": "file", "saved": True, "project_path": res["path"],
                               "files_dir": res["files_dir"],
                               "hint_tr": f"Boş proje oluşturuldu. Sonraki araçlara project='{res['path']}' verin."}
        if open_in_gui:
            out["gui"] = gui_launch.open_workbench(cfg, Path(res["path"]), wait_sec=30.0, wait_idle=True)
            out["mode"] = "live"
            out["session"] = (out["gui"].get("session") or {}).get("pid")
        return out

    # ---------------------------------------------------------------------------------------- yapı
    @tool("add_system")
    def add_system(template_id: str, title: Optional[str] = None, pos: Optional[List[float]] = None,
                   share_from: Optional[str] = None, transfer_from: Optional[str] = None,
                   feed_to: Optional[str] = None, project: Optional[str] = None,
                   session: Optional[int] = None) -> dict[str, Any]:
        return app.mutate(project, session, "add_system",
                          {"template_id": template_id, "title": title, "pos": pos, "share_from": share_from,
                           "transfer_from": transfer_from, "feed_to": feed_to})

    @tool("connect_cells")
    def connect_cells(src: str, dst: str, kind: Literal["auto", "transfer", "share", "dx"] = "auto",
                      project: Optional[str] = None, session: Optional[int] = None) -> dict[str, Any]:
        return app.mutate(project, session, "connect", {"src": src, "dst": dst, "kind": kind})

    @tool("disconnect", destructive=True)
    def disconnect(link: Optional[str] = None, src: Optional[str] = None, dst: Optional[str] = None,
                   kind: Optional[Literal["transfer", "share", "dx", "param"]] = None, project: Optional[str] = None,
                   session: Optional[int] = None) -> dict[str, Any]:
        if not link and not (src and dst):
            raise WbMcpError("link (ör. 'L3') ya da src ve dst verin.", code="invalid")
        return app.mutate(project, session, "disconnect", {"link": link, "src": src, "dst": dst, "kind": kind})

    @tool("delete_system", destructive=True)
    def delete_system(system: str, project: Optional[str] = None, session: Optional[int] = None) -> dict[str, Any]:
        return app.mutate(project, session, "delete_system", {"system": system}, warn_open_edits=True)

    @tool("modify_system", idempotent=True)
    def modify_system(system: str, title: Optional[str] = None, pos: Optional[List[float]] = None,
                      project: Optional[str] = None, session: Optional[int] = None) -> dict[str, Any]:
        if title is None and pos is None:
            raise WbMcpError("title ya da pos verin.", code="invalid")
        return app.mutate(project, session, "modify_system", {"system": system, "title": title, "pos": pos})

    @tool("duplicate_system")
    def duplicate_system(system: str, title: Optional[str] = None, pos: Optional[List[float]] = None,
                         project: Optional[str] = None, session: Optional[int] = None) -> dict[str, Any]:
        return app.mutate(project, session, "duplicate_system", {"system": system, "title": title, "pos": pos})

    @tool("replace_cell_source", destructive=True)
    def replace_cell_source(cell: str, template_id: str = "external_data", settings: Optional[Dict[str, Any]] = None,
                            project: Optional[str] = None, session: Optional[int] = None) -> dict[str, Any]:
        return app.mutate(project, session, "replace_cell_source",
                          {"cell": cell, "template_id": template_id, "settings": settings}, warn_open_edits=True)

    # ---------------------------------------------------------------------------------------- hücre / tasarım verisi
    @tool("set_cell_settings", idempotent=True)
    def set_cell_settings(cell: str, settings: Dict[str, Any], replace: bool = False, project: Optional[str] = None,
                          session: Optional[int] = None) -> dict[str, Any]:
        return app.mutate(project, session, "set_cell_settings",
                          {"cell": cell, "settings": settings, "replace": bool(replace)})

    @tool("reset_cell", destructive=True)
    def reset_cell(cell: str, project: Optional[str] = None, session: Optional[int] = None) -> dict[str, Any]:
        return app.mutate(project, session, "reset_cell", {"cell": cell})

    @tool("parameters")
    def parameters(op: Literal["expose", "unexpose", "set", "add_derived", "set_expression", "rename"],
                   cell: Optional[str] = None, key: Optional[str] = None, parameter: Optional[str] = None,
                   name: Optional[str] = None, value: Optional[Scalar] = None, unit: Optional[str] = None,
                   direction: Optional[Literal["input", "output"]] = None, expression: Optional[str] = None,
                   project: Optional[str] = None, session: Optional[int] = None) -> dict[str, Any]:
        given = {"cell": cell, "key": key, "parameter": parameter, "name": name, "value": value, "unit": unit,
                 "direction": direction, "expression": expression}
        spec = {"expose": ("expose_parameter", ("cell", "key", "name", "value", "unit", "direction")),
                "unexpose": ("unexpose_parameter", ("parameter",)),
                "set": ("set_parameter", ("parameter", "value")),
                "add_derived": ("add_derived_parameter", ("name", "expression", "unit")),
                "set_expression": ("set_parameter_expression", ("parameter", "expression")),
                "rename": ("rename_parameter", ("parameter", "name"))}
        action, allowed = spec[op]
        _only(op, given, allowed)
        return app.mutate(project, session, action, {k: given[k] for k in allowed})

    @tool("design_points")
    def design_points(op: Literal["add", "remove", "duplicate", "set_value", "set_retain", "set_current"],
                      name: Optional[str] = None, values: Optional[Dict[str, Scalar]] = None,
                      parameter: Optional[str] = None, value: Optional[Scalar] = None, retain: Optional[bool] = None,
                      project: Optional[str] = None, session: Optional[int] = None) -> dict[str, Any]:
        given = {"name": name, "values": values, "parameter": parameter, "value": value, "retain": retain}
        spec = {"add": ("add_design_point", ("values", "name", "retain")),
                "remove": ("remove_design_point", ("name",)),
                "duplicate": ("duplicate_design_point", ("name",)),
                "set_value": ("set_design_point_value", ("name", "parameter", "value")),
                "set_retain": ("set_design_point_retain", ("name", "retain")),
                "set_current": ("set_current_design_point", ("name",))}
        action, allowed = spec[op]
        _only(op, given, allowed)
        return app.mutate(project, session, action, {k: given[k] for k in allowed})

    @tool("requirements")
    def requirements(op: Literal["set", "add", "remove", "replace_all", "report"], cell: str,
                     id: Optional[str] = None, fields: Optional[Dict[str, Any]] = None,  # noqa: A002
                     records: Optional[List[Dict[str, Any]]] = None, out_dir: Optional[str] = None,
                     project: Optional[str] = None, session: Optional[int] = None) -> dict[str, Any]:
        given = {"cell": cell, "id": id, "fields": fields, "records": records, "out_dir": out_dir}
        spec = {"set": ("set_requirement", ("cell", "id", "fields")),
                "add": ("add_requirement", ("cell", "fields")),
                "remove": ("remove_requirement", ("cell", "id")),
                "replace_all": ("set_requirements", ("cell", "records")),
                "report": ("requirements_report", ("cell", "out_dir"))}
        action, allowed = spec[op]
        _only(op, given, allowed)
        args = {k: given[k] for k in allowed}
        if op != "report":
            return app.mutate(project, session, action, args)
        if out_dir:
            args["out_dir"] = str(sb.resolve(out_dir, write=True, kind="dir"))
        t = app.target(project, session, need_write=False)
        if t.mode == "live":
            env = livemode.call(cfg, t.session, action, _clean(args))
        else:
            env = filemode.read_op(cfg, t.path, action, _clean(args))
        res = env.get("result") if _is_envelope(env) else env
        return {"ok": True, **app.meta(t), "result": res,
                "hint_tr": "İster raporu yazıldı (HTML + CSV); proje değişmedi."}

    # ---------------------------------------------------------------------------------------- toplu işlem / yerleşim
    @tool("apply_operations")
    def apply_operations(operations: List[Dict[str, Any]], atomic: bool = True, dry_run: bool = False,
                         project: Optional[str] = None, session: Optional[int] = None) -> dict[str, Any]:
        if not isinstance(operations, list) or not operations:
            raise WbMcpError("operations boş olmayan bir liste olmalı: [{\"action\": ..., \"args\": {...}}].",
                             code="invalid")
        if len(operations) > MAX_OPERATIONS:
            raise WbMcpError(f"En çok {MAX_OPERATIONS} işlem gönderilebilir (verilen: {len(operations)}).",
                             code="invalid")
        t = app.target(project, session, need_write=True)
        if t.mode == "live":
            res = livemode.call(cfg, t.session, "apply_operations",
                                {"operations": operations, "atomic": bool(atomic), "dry_run": bool(dry_run)})
            desc = None if dry_run else app.live_brief(t.session)
            saved = False
        else:
            res, prj, saved = filemode.apply_ops(cfg, t.path, operations, atomic=bool(atomic), dry_run=bool(dry_run))
            desc = None if dry_run else app.ro.describe_project(prj, "brief")
        out = app.envelope(t, res, desc if desc is not None else (res or {}).get("preview"), saved)
        out["ok"] = bool((res or {}).get("ok", True))
        out["changed"] = (not dry_run) and int((res or {}).get("applied") or 0) > 0
        if dry_run:
            out["hint_tr"] = "Kuru çalıştırma: hiçbir şey uygulanmadı; preview sonucu gösterir. Uygulamak için dry_run=false."
        elif not out["ok"]:
            out["hint_tr"] = ("Toplu işlem yarıda durdu (atomic=false): ilk 'applied' işlem uygulandı. "
                              "results içindeki hatayı düzeltip kalan işlemleri gönderin.")
        return out

    @tool("auto_layout", idempotent=True)
    def auto_layout(systems: Optional[List[str]] = None, project: Optional[str] = None,
                    session: Optional[int] = None) -> dict[str, Any]:
        return app.mutate(project, session, "auto_layout", {"systems": systems})

    # ---------------------------------------------------------------------------------------- güncelleme
    @tool("update")
    def update(scope: Literal["project", "system", "cell", "design_points"] = "project",
               target: Optional[str] = None, design_points: Optional[List[str]] = None, include_dx: bool = False,
               wait_sec: float = 0.0, project: Optional[str] = None,
               session: Optional[int] = None) -> dict[str, Any]:
        if scope in ("system", "cell") and not target:
            raise WbMcpError(f"scope={scope} için target (sistem/hücre başvurusu) gerekli.", code="invalid")
        req = _clean({"scope": scope, "target": target, "design_points": design_points,
                      "include_dx": bool(include_dx) if scope == "project" else None})
        wait, clamped = app.clamp_wait(wait_sec)
        t = app.target(project, session, need_write=True)
        if t.mode == "live":
            started = livemode.call(cfg, t.session, "update", req)
            n = started.get("update_no")
            out = {"update_id": f"live:{t.pid}:{n}", "mode": "live", "session": t.pid,
                   "project_path": t.project_path, "label_tr": started.get("label_tr"), "finished": False,
                   "state": "running"}
            if wait > 0:
                out = app.live_update_status(t.session, n, wait, 20)
        else:
            out = store.start(t.path, req)
            if wait > 0:
                out = app.file_update_status(out["job_id"], wait, 20)
        if clamped:
            out["clamped_to_sec"] = cfg.max_wait_sec
        if not out.get("finished"):
            out["hint_tr"] = (f"Güncelleme sürüyor: get_update_status(update_id='{out['update_id']}', wait_sec=40) "
                              "çağrısını finished=true olana dek yineleyin.")
        _unfulfilled_hint(out)
        return clip(out)

    @tool("cancel_update", destructive=True)
    def cancel_update(update_id: Optional[str] = None, force: bool = False, project: Optional[str] = None,
                      session: Optional[int] = None) -> dict[str, Any]:
        live_s = None
        if update_id and update_id.startswith("live:"):
            pid, _n = _parse_live_id(update_id)
            ss = [s for s in list_sessions(cfg) if int(s.get("pid") or 0) == pid]
            if not ss:
                raise WbMcpError(f"{pid} numaralı MiHAD penceresi açık değil.", code="no_session")
            live_s = ss[0]
        elif not update_id:
            t = app.target(project, session, need_write=False)
            if t.mode == "live":
                live_s = t.session
            else:
                update_id = store.latest_for(t.path)
                if not update_id:
                    raise WbMcpError(f"Bu proje için MCP güncelleme işi yok: {t.path}", code="not_found")
        if live_s is not None:
            res = livemode.call(cfg, live_s, "stop_update", {"force": True} if force else {})
            hint = "Durdurma istendi; get_update_status ile bitişi izleyin."
            if not force:
                hint += " Ayrık iş nazik durdurmaya yanıt vermezse cancel_update(force=true)."
            return {"mode": "live", "session": int(live_s.get("pid") or 0), "result": res, "hint_tr": hint}
        return clip(store.cancel(str(update_id), force=bool(force)))

    # ---------------------------------------------------------------------------------------- kaydet
    @tool("save_project")
    def save_project(path: Optional[str] = None, archive_path: Optional[str] = None,
                     journal_path: Optional[str] = None, project: Optional[str] = None,
                     session: Optional[int] = None, overwrite: bool = False) -> dict[str, Any]:
        new = sb.resolve(_with_suffix(path), write=True, kind="file") if path else None
        arch = None
        if archive_path:
            a = archive_path if archive_path.lower().endswith(".wbpz") else archive_path + ".wbpz"
            arch = sb.resolve(a, write=True, kind="file")
        jp = None
        if journal_path:
            # Günlük bir Python betiğidir; yalnız .py/.txt yazılır (yapılandırma/kabuk dosyaları ezilemesin).
            suf = Path(journal_path).suffix.lower()
            if suf == "":
                journal_path += ".py"
            elif suf not in (".py", ".txt"):
                raise WbMcpError(f"journal_path uzantısı .py ya da .txt olmalı (verilen: {journal_path}).",
                                 code="invalid")
            jp = sb.resolve(journal_path, write=True, kind="file")
        t = app.target(project, session, need_write=True)
        out: Dict[str, Any] = {"ok": True, **app.meta(t)}
        if t.mode == "live":
            out["save"] = livemode.call(cfg, t.session, "save", {"path": str(new)} if new else {})
            if arch is not None:
                env = livemode.call(cfg, t.session, "archive", {"path": str(arch)})
                out["archive"] = env.get("result") if _is_envelope(env) else env
            if jp is not None:
                env = livemode.call(cfg, t.session, "export_journal", {"path": str(jp)})
                out["journal"] = env.get("result") if _is_envelope(env) else env
            out["saved"] = True
            saved_path = (out["save"] or {}).get("path") if isinstance(out["save"], dict) else None
            if saved_path:
                out["project_path"] = saved_path
            out["hint_tr"] = "MiHAD penceresindeki proje kaydedildi."
            return clip(out)
        ro = app.ro
        src = t.path
        out["saved"] = True
        if new is not None and not same_path(new, src):
            if new.exists() and not overwrite:
                raise WbMcpError(f"Hedef proje zaten var: {new}. Üzerine yazmak için overwrite=true verin.",
                                 code="conflict")
            if sessions_for_path(cfg, new):
                raise WbMcpError(f"Hedef proje MiHAD'de açık: {new}", code="conflict")
            with filemode.project_lock(cfg, new):
                res, _prj, _s = filemode.with_project(cfg, src, lambda prj: ro.execute(
                    prj, "save", {"path": str(new)}, ctx=wbcore.op_context(with_engines=False)), save=False)
            out["save"] = res.get("result") if _is_envelope(res) else res
            out["project_path"] = str(new)
            src = new
        else:
            out["save"] = {"path": str(src), "note_tr": "Dosya kipinde her işlem zaten kaydedilir."}
        if arch is not None:
            res, _prj, _s = filemode.with_project(cfg, src, lambda prj: ro.execute(
                prj, "archive", {"path": str(arch)}, ctx=wbcore.op_context(with_engines=False)), save=False)
            out["archive"] = res.get("result") if _is_envelope(res) else res
        if jp is not None:
            res, _prj, _s = filemode.with_project(cfg, src, lambda prj: ro.execute(
                prj, "export_journal", {"path": str(jp)}, ctx=wbcore.op_context(with_engines=False)), save=False)
            out["journal"] = res.get("result") if _is_envelope(res) else res
        out["hint_tr"] = "Kaydedildi." if new is None else f"Farklı kaydedildi: {new}. Sonraki araçlara bu yolu verin."
        return clip(out)

    # ---------------------------------------------------------------------------------------- canlı yayın
    def _live_pick(pid: Optional[int]) -> dict:
        from workbench.core import live_feed
        try:
            return live_feed.pick(pid)
        except LookupError as exc:
            raise WbMcpError(str(exc), code="not_found") from None

    @tool("gui_sessions", ro=True, idempotent=True)
    def gui_sessions(include_closed: bool = False) -> dict[str, Any]:
        from workbench.core import live_feed
        ss = live_feed.sessions(include_closed=bool(include_closed))
        return clip({"root": str(live_feed.default_root()), "sessions": ss, "count": len(ss),
                     "hint_tr": ("gui_snapshot(pid=...) anlık durumu, gui_watch(pid=..., since_seq=...) kullanıcının "
                                 "yaptığı yeni değişiklikleri verir. Pencereyi canlı sürmek için mihad-canli MCP "
                                 "sunucusu (mcp_servers/mihad_canli)." if ss else
                                 "Açık MiHAD penceresi yok: open_workbench çağırın ya da kullanıcı MiHAD'i açsın "
                                 "(yayın MIHAD_GUI_CANLI=0 ile kapatılmış olabilir).")})

    @tool("gui_snapshot", ro=True, idempotent=True)
    def gui_snapshot(pid: Optional[int] = None, include_settings: bool = True,
                     message_lines: int = 40) -> dict[str, Any]:
        from workbench.core import live_feed
        s = _live_pick(pid)
        try:
            snap = live_feed.snapshot(Path(s["klasor"]))
        except LookupError as exc:
            raise WbMcpError(str(exc), code="not_found") from None
        if not include_settings:
            snap.pop("ayarlar", None)
        snap["mesajlar_son"] = live_feed.messages_tail(Path(s["klasor"]), max(0, min(int(message_lines), 400)))
        snap["canli"] = s.get("canli")
        snap["hint_tr"] = f"Bundan sonraki değişiklikler için gui_watch(pid={s['pid']}, since_seq={snap.get('seq', 0)})."
        return clip(snap)

    @tool("gui_watch", ro=True, idempotent=True)
    def gui_watch(pid: Optional[int] = None, since_seq: int = 0, wait_sec: float = 20.0,
                  types: Optional[List[Literal["oturum_basladi", "proje", "kaydedildi", "sekme", "secim", "iletisim",
                                               "sema", "hucre_durumu", "ayar", "parametre", "tasarim_noktasi",
                                               "is_basladi", "is_bitti", "mesaj", "hata", "mcp",
                                               "oturum_kapandi"]]] = None,
                  max_events: int = 100) -> dict[str, Any]:
        from workbench.core import live_feed
        s = _live_pick(pid)
        wait = max(0.0, min(float(wait_sec), cfg.max_wait_sec))
        evs, last = live_feed.wait_events(Path(s["klasor"]), int(since_seq), wait, list(types) if types else None,
                                          max(1, min(int(max_events), 500)))
        alive = live_feed._pid_alive(int(s["pid"]))
        closed = any(e.get("tur") == "oturum_kapandi" for e in evs) or not alive
        return clip({"pid": s["pid"], "events": evs, "count": len(evs), "next_seq": last,
                     "ozet": [live_feed.describe(e) for e in evs][-60:], "gui_open": not closed,
                     "hint_tr": ("Pencere kapandı." if closed else
                                 f"Sonraki değişiklikler için gui_watch(pid={s['pid']}, since_seq={last}).")})

    # ---------------------------------------------------------------------------------------- GUI komutu
    @tool("gui_command")
    def gui_command(command: Literal["status", "undo", "redo", "fit_view", "screenshot", "open_project",
                                     "new_project", "log_message", "open_cell_tool"] = "status",
                    path: Optional[str] = None, target: Optional[Literal["window", "schematic"]] = None,
                    text: Optional[str] = None, level: Optional[Literal["info", "warning", "error"]] = None,
                    discard_changes: bool = False, log_lines: int = 20, cell: Optional[str] = None,
                    mode: Optional[Literal["auto", "watch", "edit"]] = None, project: Optional[str] = None,
                    session: Optional[int] = None) -> dict[str, Any]:
        try:
            t = app.target(project, session, need_write=False, must_exist=False)
        except WbMcpError as exc:
            if exc.code == "invalid":
                raise WbMcpError("Açık MiHAD penceresi yok; gui_command yalnız canlı kipte çalışır. open_workbench "
                                 "ile açın.", code="no_session") from None
            raise
        if t.mode != "live":
            raise WbMcpError("Bu proje bir MiHAD penceresinde açık değil; gui_command yalnız canlı kipte çalışır "
                             "(open_workbench ile açın).", code="no_session")
        args: Dict[str, Any] = {}
        if command == "status":
            args["log_lines"] = int(max(0, min(200, log_lines)))
        elif command == "screenshot":
            if path:
                args["path"] = str(sb.resolve(path if path.lower().endswith(".png") else path + ".png", write=True,
                                              kind="file"))
            if target:
                args["target"] = target
        elif command == "open_project":
            if not path:
                raise WbMcpError("open_project için path (.wbpj ya da .wbpz) gerekli.", code="invalid")
            args["path"] = str(sb.resolve(path, must_exist=True, kind="file"))
            args["discard_changes"] = bool(discard_changes)
        elif command == "new_project":
            args["discard_changes"] = bool(discard_changes)
        elif command == "log_message":
            if not text:
                raise WbMcpError("log_message için text gerekli.", code="invalid")
            args["text"] = text
            if level:
                args["level"] = level
        elif command == "open_cell_tool":
            if not cell:
                raise WbMcpError("open_cell_tool için cell gerekli.", code="invalid")
            args["cell"] = cell
            args["mode"] = mode or "auto"
        res = livemode.call(cfg, t.session, command, args)
        return clip({"ok": True, "mode": "live", "session": t.pid, "command": command, "result": res})

    @tool("watch_cell")
    def watch_cell(cell: str, project: Optional[str] = None, session: Optional[int] = None) -> dict[str, Any]:
        t = app.target(project, session, need_write=False)
        if t.mode == "live":
            res = livemode.call(cfg, t.session, "open_cell_tool", {"cell": cell, "mode": "watch"})
            hint = ("Bileşen arayüzü MiHAD penceresinden izleme kipinde açıldı." if not res.get("waiting_ready") else
                    "Vaka hazırlanıyor; MiHAD hazır olunca izleme penceresini kendiliğinden açacak.")
            return clip({"ok": True, "mode": "live", "session": t.pid, "result": res, "hint_tr": hint})
        prj, c_, up, job = app.file_cell_job(t.path, cell)
        uid = c_.uid
        if job is None or not job.active():
            raise WbMcpError(f"{uid} hücresinde arka planda süren bir iş yok; izlenecek bir şey yok.",
                             code="not_found", details={"cell": uid, "state": getattr(job, "state", None)})
        brief = _job_brief(uid, job)
        if not (getattr(job, "watch", None) or {}).get("gui_ready"):
            return clip({"ok": True, "mode": "file", "project_path": str(t.path), "opened": False,
                         "waiting_ready": True, "job": brief,
                         "hint_tr": "Vaka hazırlanıyor (aşama: " + str(brief.get("phase") or "?") + "); birkaç saniye "
                                    "sonra watch_cell'i yeniden çağırın."})
        eng = up.engine_for(c_)
        if eng is None or not callable(getattr(eng, "watch", None)):
            raise WbMcpError(f"{uid}: bu hücrenin motoru izleme kipini desteklemiyor.", code="invalid")
        ctx = up.make_context(c_, "dp0")
        proc = eng.watch(ctx, job)
        if proc is None:
            raise WbMcpError(f"{uid}: bu hücrenin yazılımı izleme kipini desteklemiyor.", code="invalid")
        return clip({"ok": True, "mode": "file", "project_path": str(t.path), "opened": True,
                     "pid": getattr(proc, "pid", None), "job": brief,
                     "hint_tr": "Bileşen arayüzü izleme kipinde açıldı (girdilere dokunulmaz). İş bitince sonuç "
                                "işin sahibi tarafından (MCP işçisi ya da MiHAD) hücreye alınır."})

    # ============================================================================================ kaynaklar
    def _res(fn):
        @functools.wraps(fn)
        def inner(*a, **k):
            try:
                with _quiet():
                    return fn(*a, **k)
            except Exception as exc:  # noqa: BLE001
                t = _err_text(exc)
                raise ResourceError(t or f"{type(exc).__name__}: {exc}") from None
        return inner

    @server.resource("workbench://templates", name="templates", mime_type="application/json",
                     description="Sistem şablonları ve hücre tipleri (list_templates).")
    @_res
    def res_templates() -> str:
        return json.dumps(app.ro.list_templates(), ensure_ascii=False, default=str)

    @server.resource("workbench://connection-rules", name="connection_rules", mime_type="application/json",
                     description="Bağlantı kuralları: kaynak tip -> hedef tipler, çok girişli tipler, bağ türleri.")
    @_res
    def res_rules() -> str:
        return json.dumps(app.ro.connection_rules(), ensure_ascii=False, default=str)

    @server.resource("workbench://actions", name="actions", mime_type="application/json",
                     description="remote_ops eylem şeması (apply_operations için eylem adları ve argümanları).")
    @_res
    def res_actions() -> str:
        return json.dumps(app.ro.action_schema(), ensure_ascii=False, default=str)

    @server.resource("workbench://sessions", name="sessions", mime_type="application/json",
                     description="Açık MiHAD pencereleri (canlı oturumlar).")
    @_res
    def res_sessions() -> str:
        return json.dumps([session_brief(s) for s in list_sessions(cfg)], ensure_ascii=False, default=str)

    @server.resource("workbench://docs/{name}", name="doc", mime_type="text/markdown",
                     description="MiHAD belgesi: KULLANIM, BAGLANTI_YONTEMLERI, ISTERLER, DX_IZLEME, "
                                 "SWIRLER_ENTEGRASYON, SPEC, README_MCP.")
    @_res
    def res_doc(name: str) -> str:
        key = name.strip().upper().removesuffix(".MD")
        if key not in DOCS:
            raise WbMcpError(f"Bilinmeyen belge: {name}. Seçenekler: {', '.join(DOCS)}", code="not_found")
        return (cfg.repo_root / DOCS[key]).read_text(encoding="utf-8", errors="replace")

    # ============================================================================================ istemler
    @server.prompt(name="build_cfd_workflow",
                   description="Geometri -> Ağ -> MiHAD Corrected akışını apply_operations ile kurma adımları.")
    def build_cfd_workflow(geometri_dosyasi: str = "", cozucu: str = "mihad_corrected") -> str:
        return build_cfd_workflow_text(geometri_dosyasi, cozucu)

    @server.prompt(name="diagnose_project",
                   description="validate_project(deep) + get_cell + günlük ile proje sorunlarını teşhis.")
    def diagnose_project(project: str = "") -> str:
        return diagnose_project_text(project)

    @server.prompt(name="parametric_study",
                   description="Parametre açma, tasarım noktaları ekleme ve update(scope=design_points).")
    def parametric_study(parametreler: str = "") -> str:
        return parametric_study_text(parametreler)

    @server.prompt(name="connect_systems",
                   description="connection_options ile doğru bağ türünü seçip iki hücreyi bağlama.")
    def connect_systems(kaynak: str = "", hedef: str = "") -> str:
        return connect_systems_text(kaynak, hedef)

    return server
