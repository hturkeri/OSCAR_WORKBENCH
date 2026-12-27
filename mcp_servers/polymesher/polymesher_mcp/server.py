"""MCP sunucu yüzeyi (WP4): 31 araç, kaynaklar, istemler.

Kurallar:
  * Yalnız bu dosya ve models.py `mcp`'yi içe aktarır. Alt katmanlar düz dict döndürür ve `PmMcpError` fırlatır.
  * `PmMcpError` -> `ToolError(message_tr)`; beklenmeyen hata -> Türkçe genel mesaj + traceback stderr'e (günlük).
  * stdout'a ASLA yazılmaz (JSON-RPC akışı). Kütüphane çağrıları `_quiet()` içinde (stdout -> stderr).
  * Her araç eşitleme bütçesi içinde döner; uzun iş = JobStore işi (start_mesh_job, wait_job döngüsü).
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
import re
import shutil
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Union

import anyio
import anyio.to_thread
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ResourceError, ToolError
from mcp_types import ToolAnnotations

from . import (__version__, canli, cfgtools, compare, debugreport, geometry, guikanal, keyref, knowledge, logparse, pmlib,
               procutil, results, textdecode, tuner)
from . import tani as tani_mod
from .config import RUN_SCRIPT, ServerConfig
from .errors import PmMcpError
from .jobs import JOB_ID_RE, JobRecord, JobSpec, JobStore, active_pointer, new_job_id
from .models import JobHandle, JobStatus, PatchSpec, PolymesherInfo, ServerInfo, WaitStatus
from .prompts_tr import (INSTRUCTIONS_TR, TOOL_DESC, diagnose_failed_mesh_text, improve_mesh_quality_text,
                         new_case_from_step_text, plan_from_debug_text)
from .sandbox import Sandbox

log = logging.getLogger("polymesher_mcp.server")
#: hacim işlerinde izleme penceresi için yazılan yüzey ağı önizlemesi (surfaceSave; auto kipinin surface.pmsurf'ü değil)
PREVIEW_SURF = "surface_onizleme.pmsurf"

MAX_RESPONSE_CHARS = 55_000        # JSON; SDK metin + yapılandırılmış içerik verir, ikisi de bu sınırın altında kalır
WAIT_POLL_SEC = 1.0
PROGRESS_EVERY_SEC = 10.0
MIN_FREE_DISK_GB = 2.0
TOOL_NAMES = (
    "server_info", "inspect_geometry", "suggest_patches", "cfg_key_reference", "read_cfg", "validate_cfg",
    "create_cfg", "edit_cfg", "diff_cfg", "start_mesh_job", "get_job", "wait_job", "tail_job_log", "cancel_job",
    "list_jobs", "get_mesh_result", "check_mesh_quality", "get_job_result", "compare_runs", "list_cases",
    "prepare_case", "list_docs", "read_doc", "open_gui", "gui_command", "tune_mesh",
    "read_debug_report", "diagnose_debug", "gui_sessions", "gui_snapshot", "gui_watch", "run_check_mesh",
    "check_yplus",
)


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
            _quiet_stack.enter_context(pmlib.quiet_stdout())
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
            "error_tr": "Yanıt çok büyük olduğu için içeriği atlandı; daha dar bir istek (limit, include, filter) deneyin."}


def _guard(fn):
    """PmMcpError -> ToolError; beklenmeyen hata -> genel Türkçe mesaj + günlük. Sync ve async işlevler için."""
    name = fn.__name__

    def _convert(exc: BaseException):
        if isinstance(exc, ToolError):
            return exc
        if isinstance(exc, PmMcpError):
            return ToolError(exc.message_tr)
        log.exception("Araç '%s' beklenmeyen hata verdi", name)
        return ToolError(f"'{name}' çalışırken beklenmeyen bir iç hata oluştu ({type(exc).__name__}). "
                         "Ayrıntı sunucu günlüğünde (state_dir/server.log). Girdileri kontrol edip yeniden deneyin; "
                         "sürerse server_info çıktısıyla birlikte bildirin.")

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


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    with open(tmp, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)
        fh.flush()
        with contextlib.suppress(OSError):
            os.fsync(fh.fileno())
    for i in range(10):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            time.sleep(0.05 * (i + 1))
    os.replace(tmp, path)


def _rss_mb(pid: Optional[int]) -> Optional[float]:
    if not pid:
        return None
    try:
        import psutil  # type: ignore
        return round(psutil.Process(pid).memory_info().rss / 1048576, 1)
    except ImportError:
        pass
    except Exception:  # noqa: BLE001
        return None
    try:
        with open(f"/proc/{int(pid)}/status", "r", encoding="ascii", errors="replace") as fh:
            for ln in fh:
                if ln.startswith("VmRSS:"):
                    return round(int(ln.split()[1]) / 1024, 1)
    except (OSError, ValueError):
        return None
    return None


def _fmt_dur(sec: float) -> str:
    sec = int(max(0, sec))
    h, r = divmod(sec, 3600)
    m, s = divmod(r, 60)
    return f"{h}sa {m:02d}dk" if h else (f"{m}dk {s:02d}sn" if m else f"{s}sn")


# ============================================================================================ uygulama durumu
class _App:
    def __init__(self, cfg: ServerConfig) -> None:
        self.cfg = cfg
        pmlib.init(cfg)
        self.sb = Sandbox(cfg)
        self.store = JobStore(cfg)
        self._cat: Optional[dict] = None
        self._cat_lock = threading.Lock()
        self._exe_hash: Dict[tuple, str] = {}

    def catalog(self) -> dict:
        with self._cat_lock:
            if self._cat is None:
                self._cat = keyref.load_catalog(self.cfg)
            return self._cat

    def exe_sha256(self, p: Path) -> Optional[str]:
        try:
            st = p.stat()
        except OSError:
            return None
        key = (str(p), st.st_size, st.st_mtime_ns)
        if key not in self._exe_hash:
            import hashlib
            h = hashlib.sha256()
            with open(p, "rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 20), b""):
                    h.update(chunk)
            self._exe_hash = {key: h.hexdigest()}
        return self._exe_hash[key]

    # ------------------------------------------------------------------------- iş durumu
    def job_status(self, rec: JobRecord, log_tail: int = 15) -> dict[str, Any]:
        finished = rec.state != "running"
        log_tail = max(0, min(int(log_tail), 200))
        ex: Dict[str, Any] = {}
        if rec.kind == "mesh":
            ex = logparse.job_status_extras(Path(rec.log_path), tail=min(log_tail, 30), finished=finished,
                                            cancelled=rec.state == "cancelled")
        last = ex.get("last_lines")
        if last is None or log_tail > 30:
            try:
                last, _, _ = self.store.read_log(rec.job_id, tail=log_tail)
            except PmMcpError:
                last = []
            last = [x[:300] for x in last]
        if rec.kind == "tune":
            ex = self.tune_extras(rec)
        verdict = ex.get("verdict")
        if rec.kind == "mesh" and verdict is None and rec.state == "error":
            verdict = "failed"
        progress = ex.get("progress")
        if progress is None and rec.state == "done":
            progress = 1.0
        out: Dict[str, Any] = {
            "job_id": rec.job_id, "kind": rec.kind, "label": rec.label, "state": rec.state, "exit_code": rec.exit_code,
            "verdict": verdict, "result_line": ex.get("result_line"), "current_stage": ex.get("current_stage"),
            "current_stage_tr": ex.get("current_stage_tr"), "stage_index": ex.get("stage_index"),
            "n_stages": ex.get("n_stages"), "pass_no": ex.get("pass_no"), "progress": progress,
            "elapsed_s": rec.elapsed_s, "stages": ex.get("stages") or [], "errors": ex.get("errors") or [],
            "warnings_tr": ex.get("warnings_tr") or [], "last_lines": last or [], "outputs": rec.outputs,
            "rss_mb": _rss_mb(rec.child_pid) if rec.state == "running" else None, "reason": rec.reason,
            "cfg_path": (rec.inputs or {}).get("cfg_path"), "started_at": rec.started_at, "ended_at": rec.ended_at,
            "hint_tr": self._hint(rec, verdict),
        }
        if ex.get("write_failure_tr"):
            out["write_failure_tr"] = ex["write_failure_tr"]
        if rec.kind == "tune":
            out["tune"] = ex.get("tune")
        return out

    def tune_extras(self, rec: JobRecord) -> dict:
        d = None
        with contextlib.suppress(OSError, ValueError):
            d = json.loads((Path(rec.log_path).parent / "tune_durum.json").read_text(encoding="utf-8"))
        if not isinstance(d, dict):
            return {"progress": 0.0 if rec.state == "running" else None}
        turlar = d.get("turlar") or []
        n = max(1, int(d.get("max_iter") or 1))
        best = d.get("en_iyi") or {}
        bm = best.get("olculer") or {}
        kisa = [{"tur": t.get("tur"), "degisiklik": t.get("bu_tur"), "puan": t.get("puan"), "kabul": t.get("kabul"),
                 "sonuc": (t.get("olculer") or {}).get("result_line"),
                 "vr_max": (t.get("olculer") or {}).get("vr_max"), "oq_min": (t.get("olculer") or {}).get("oq_min"),
                 "non_ortho_max": (t.get("olculer") or {}).get("non_ortho_max"),
                 "cells": (t.get("olculer") or {}).get("cells")} for t in turlar]
        return {"progress": 1.0 if d.get("bitti") else min(0.99, len(turlar) / n),
                "current_stage": f"tur {len(turlar)}/{n}", "current_stage_tr": f"otomatik ayar: tur {len(turlar)}/{n}",
                "verdict": bm.get("verdict"), "result_line": bm.get("result_line"),
                "tune": {"backend": d.get("backend"), "turlar": kisa, "en_iyi_tur": best.get("tur"),
                         "en_iyi_degisiklik": best.get("degisiklik"), "bitti": d.get("bitti")}}

    @staticmethod
    def _hint(rec: JobRecord, verdict: Optional[str]) -> str:
        jid = rec.job_id
        if rec.state == "running":
            return f"İş sürüyor: bitene kadar wait_job(job_id='{jid}') çağırmayı sürdürün."
        if rec.state == "lost":
            return ("Koşucu süreci kayboldu (sunucu/istemci kapanmış olabilir). Log ve sonuç yine de okunabilir: "
                    f"get_mesh_result(job_id='{jid}'); gerekirse işi yeniden başlatın.")
        if rec.state == "cancelled":
            return "İş iptal edildi; ara çıktılar silinmedi. Gerekirse yeniden başlatın."
        if rec.kind == "tune" and rec.state == "done":
            return (f"Otomatik ayar bitti: en iyi tur için get_mesh_result(job_id='{jid}'), bütün turlar ve ayarlı cfg için "
                    f"get_job_result(job_id='{jid}').")
        if rec.kind == "mesh":
            if rec.state == "error" or verdict in ("failed", "invalid"):
                return (f"İş başarısız/geçersiz: tail_job_log(job_id='{jid}', filter='errors') ve get_mesh_result(job_id='{jid}') "
                        "ile nedenine bakın (istem: diagnose_failed_mesh).")
            return f"İş bitti: ayrıntı için get_mesh_result(job_id='{jid}')."
        if rec.state == "error":
            return f"İş hata ile bitti: tail_job_log(job_id='{jid}') ile bakın."
        return f"İş bitti: sonuç için get_job_result(job_id='{jid}')."

    def job(self, job_id: str) -> JobRecord:
        return self.store.get(job_id)

    # ------------------------------------------------------------------------- geometri önbelleği
    def cached_parsed(self, step: Path, ident: Optional[Path]) -> Optional[dict]:
        cache_dir = geometry.geometry_cache_dir(self.cfg, step, ident)
        parsed = geometry.load_parsed(cache_dir)
        if parsed is not None:
            return parsed
        for rec in self.store.list(kind="tessellate", state="done", limit=40):
            if (rec.inputs or {}).get("cache_dir") == str(cache_dir):
                return self.finalize_tess(rec)
        if ident is None:
            root = cache_dir.parent
            prefix = cache_dir.name.split("_")[0]
            best = None
            if root.is_dir():
                for d in sorted(root.iterdir()):
                    if d.name.startswith(prefix + "_"):
                        p = geometry.load_parsed(d)
                        if p is not None and (best is None or any(f.get("label") for f in p["faces"].values())):
                            best = p
            return best
        return None

    def finalize_tess(self, rec: JobRecord) -> dict:
        cache_dir = Path(rec.inputs["cache_dir"])
        lines, _, _ = self.store.read_log(rec.job_id)
        parsed = geometry.store_parsed(cache_dir, lines, ident_given=bool(rec.inputs.get("ident_given")))
        if not parsed["faces"]:
            tail = " | ".join(x for x in lines[-5:] if x.strip())[:400]
            raise PmMcpError("polyMesher geometriyi okuyamadı (FACE satırı yok). STEP dosyasını ve polyMesher sürümünü "
                             f"kontrol edin. Son çıktı: {tail}", code="invalid")
        return parsed

    # ------------------------------------------------------------------------- iş bekleme (eşzamanlı, iş parçacığı)
    def poll_job(self, job_id: str, wait_sec: float) -> JobRecord:
        deadline = time.monotonic() + max(0.0, wait_sec)
        while True:
            rec = self.store.get(job_id)
            if rec.state != "running" or time.monotonic() >= deadline:
                return rec
            time.sleep(min(0.25, max(0.0, deadline - time.monotonic())))

    def budget(self, wait_sec: Optional[float]) -> float:
        b = float(self.cfg.sync_budget_sec)
        return b if wait_sec is None else max(0.0, min(float(wait_sec), b))

    # ------------------------------------------------------------------------- sonuç yardımcıları
    def mesh_result_for_job(self, rec: JobRecord, include: Optional[set] = None) -> dict:
        if rec.kind == "tune":
            d = None
            with contextlib.suppress(OSError, ValueError):
                d = json.loads((Path(rec.log_path).parent / "result.json").read_text(encoding="utf-8"))
            if not isinstance(d, dict) or not d.get("en_iyi"):
                with contextlib.suppress(OSError, ValueError):
                    d = json.loads((Path(rec.log_path).parent / "tune_durum.json").read_text(encoding="utf-8"))
            best = (d or {}).get("en_iyi")
            if not best:
                raise PmMcpError(f"{rec.job_id}: henüz tamamlanmış bir tur yok (durum: {rec.state}).", code="invalid")
            res = results.mesh_result(
                log_path=Path(best["log_path"]), foam_case=Path(best["foam_case"]) if best.get("foam_case") else None,
                fluent_msh=Path(best["fluent_msh"]) if best.get("fluent_msh") else None, include=include,
                job_id=rec.job_id, cwd=Path(rec.cwd), finished=True)
            res["tune"] = {"en_iyi_tur": best.get("tur"), "degisiklik": best.get("degisiklik"), "puan": best.get("puan"),
                           "ozet_tr": (d or {}).get("ozet_tr"), "ayarli_cfg": (d or {}).get("ayarli_cfg"),
                           "turlar": [{"tur": t.get("tur"), "bu_tur": t.get("bu_tur"), "puan": t.get("puan"),
                                       "kabul": t.get("kabul"), "neden_tr": t.get("neden_tr")}
                                      for t in (d or {}).get("turlar", [])]}
            return res
        if rec.kind != "mesh":
            raise PmMcpError(f"{rec.job_id} bir ağ işi değil (tür: {rec.kind}); sonucu için get_job_result kullanın.",
                             code="invalid")
        o = rec.outputs or {}
        cfg_text = None
        used = (rec.inputs or {}).get("cfg_used")
        if used:
            with contextlib.suppress(OSError):
                cfg_text = textdecode.read_text(used)
        return results.mesh_result(
            log_path=Path(rec.log_path), foam_case=Path(o["foam_case"]) if o.get("foam_case") else None,
            fluent_msh=Path(o["fluent_msh"]) if o.get("fluent_msh") else None, cfg_text=cfg_text, include=include,
            job_id=rec.job_id, cwd=Path(rec.cwd), run_record=Path(o["run_record"]) if o.get("run_record") else None,
            bl_record=Path(o["bl_record"]) if o.get("bl_record") else None, finished=rec.state != "running")

    def mesh_result_for_dir(self, case_dir: str, log_path: Optional[str], include: Optional[set]) -> dict:
        d = self.sb.resolve(case_dir, must_exist=True, kind="dir")
        def is_foam(q: Path) -> bool:
            return ((q / "constant" / "polyMesh").is_dir() or (q / "polyMesher_kayit.json").is_file()
                    or (q / "bl_kayit.json").is_file() or (q / "constant" / "cht_ag.json").is_file())

        foam = None
        if is_foam(d):
            foam = d
        elif d.name == "polyMesh" and d.parent.name == "constant":
            foam = d.parent.parent
        elif (d / "foamCase").is_dir():
            foam = d / "foamCase"
        else:
            for c in sorted(d.iterdir()):
                if c.is_dir() and is_foam(c):
                    foam = c
                    break
        base = foam.parent if (foam is not None and foam != d and d.name != "polyMesh") else (foam or d)
        if d.name == "polyMesh" and foam is not None:
            base = foam
        msh = None
        for root in (d, foam):
            if root is not None and root.is_dir():
                cand = sorted(root.glob("*.msh"))
                if cand:
                    msh = cand[0]
                    break
        lp = None
        if log_path:
            lp = self.sb.resolve(log_path, must_exist=True, kind="file")
        else:
            for root in (d, base, foam):
                if root is not None and (root / "log.txt").is_file():
                    lp = root / "log.txt"
                    break
        if foam is None and lp is None and msh is None:
            raise PmMcpError(f"'{d}' içinde ağ bulunamadı (constant/polyMesh, foamCase/, *.msh ya da log.txt yok).",
                             code="not_found")
        return results.mesh_result(log_path=lp, foam_case=foam, fluent_msh=msh, include=include,
                                   cwd=base if base.is_dir() else d, finished=True)

    def result_for_ref(self, ref: str) -> tuple:
        """job_id ya da vaka klasörü -> (mesh_result, JobRecord|None)."""
        if JOB_ID_RE.match(ref or ""):
            rec = self.store.get(ref)
            return self.mesh_result_for_job(rec), rec
        return self.mesh_result_for_dir(ref, None, None), None

    def cfg_text_of(self, ref: str) -> str:
        """cfg yolu / job_id / çalıştırma kaydı (.json) -> cfg metni."""
        if JOB_ID_RE.match(ref or ""):
            rec = self.store.get(ref)
            snap = (rec.inputs or {}).get("cfg_text")
            if isinstance(snap, str) and snap:
                return snap
            used = (rec.inputs or {}).get("cfg_used") or (rec.inputs or {}).get("cfg_path")
            if used and Path(used).is_file():
                return textdecode.read_text(used)
            rr = (rec.outputs or {}).get("run_record")
            if rr:
                t = results.record_cfg_text(Path(rr))
                if t:
                    return t
            raise PmMcpError(f"{ref} işinin cfg metni bulunamadı.", code="not_found")
        p = self.sb.resolve(ref, must_exist=True, kind="file")
        if p.suffix.lower() == ".json":
            t = results.record_cfg_text(p)
            if t is None:
                raise PmMcpError(f"{p} içinde cfg metni (cfg.metin) yok.", code="not_found")
            return t
        return textdecode.read_text(p)


# ============================================================================================ sunucu
def build_server(cfg: ServerConfig) -> MCPServer:
    app = _App(cfg)
    sb, store = app.sb, app.store

    server = MCPServer(name="polymesher", title="polyMesher MCP", version=__version__,
                       instructions=INSTRUCTIONS_TR)

    def tool(name: str, *, ro: bool = False, destructive: Optional[bool] = None, idempotent: Optional[bool] = None):
        ann = ToolAnnotations(readOnlyHint=ro, destructiveHint=destructive if not ro else None,
                              idempotentHint=idempotent, openWorldHint=False, title=name)

        def deco(fn):
            wrapped = _guard(fn)
            server.tool(name=name, description=TOOL_DESC[name], annotations=ann)(wrapped)
            return fn
        return deco

    # ---------------------------------------------------------------------------------------- info
    @tool("server_info", ro=True, idempotent=True)
    def server_info() -> ServerInfo:
        exe = cfg.polymesher_exe
        exe_dir = exe.parent
        notes_file = knowledge.release_notes_file(cfg.mesher_dir)
        mt = None
        if exe.is_file():
            mt = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(exe.stat().st_mtime))
        try:
            from importlib.metadata import version as _v
            mcp_v = _v("mcp")
        except Exception:  # noqa: BLE001
            mcp_v = None
        av = pmlib.available()
        warns = list(cfg.warnings_tr) + list(av.get("errors") or [])
        if not cfg.exe_prefix and not exe.is_file():
            warns.append(f"polyMesher yürütülebilir dosyası bulunamadı: {exe}. Ağ üretimi çalışmaz (POLYMESHER / --polymesher).")
        if av["numpy"] is None:
            warns.append("numpy kurulu değil: check_mesh_quality çalışmaz.")
        pm = PolymesherInfo(
            exe=str(exe), exists=exe.is_file(), sha256=app.exe_sha256(exe), mtime=mt,
            gmsh_dll_present=bool(list(exe_dir.glob("gmsh*.dll"))) if exe_dir.is_dir() else False,
            release_version=knowledge.release_version(cfg.mesher_dir),
            release_notes_file=str(notes_file.name) if notes_file else None,
            dev_prefix=list(cfg.exe_prefix) or None)
        return ServerInfo(
            server_version=__version__, mcp_version=mcp_v, python=sys.version.split()[0], platform=platform.platform(),
            repo_root=str(cfg.repo_root), mesher_dir=str(cfg.mesher_dir), polymesher=pm, roots=sb.describe(),
            work_dir=str(cfg.work_dir), state_dir=str(cfg.state_dir),
            limits={"max_jobs": cfg.max_jobs, "max_threads": cfg.max_threads, "max_wait_sec": cfg.max_wait_sec,
                    "sync_budget_sec": cfg.sync_budget_sec, "job_priority": cfg.job_priority,
                    "keep_jobs_days": cfg.keep_jobs_days},
            pmgui_available=av["pmgui"], mesher_cfg_available=av["mesher_cfg"], numpy_version=av["numpy"],
            running_jobs=store.running_count(), warnings_tr=warns,
            tools_hint_tr="Ağ üretimi: start_mesh_job -> wait_job (finished=true olana dek) -> get_mesh_result.")

    # ---------------------------------------------------------------------------------------- geometri
    @tool("inspect_geometry", ro=True, idempotent=True)
    def inspect_geometry(step_path: str, face_identities_path: Optional[str] = None, max_faces: int = 300,
                         wait_sec: Optional[float] = None) -> dict[str, Any]:
        step = sb.resolve(step_path, must_exist=True, kind="file")
        ident = sb.resolve(face_identities_path, must_exist=True, kind="file") if face_identities_path else None
        max_faces = max(0, min(int(max_faces), 2000))
        cache_dir = geometry.geometry_cache_dir(cfg, step, ident)
        parsed = app.cached_parsed(step, ident)
        cached = parsed is not None
        if parsed is None:
            rec = None
            for r in store.list(kind="tessellate", state="running", limit=20):
                if (r.inputs or {}).get("cache_dir") == str(cache_dir):
                    rec = r
                    break
            if rec is None:
                cache_dir.mkdir(parents=True, exist_ok=True)
                cmd = geometry.tessellate_cmd(cfg, step, cache_dir / "cad.vtk", ident)
                if not cfg.exe_prefix and not cfg.polymesher_exe.is_file():
                    raise PmMcpError(f"polyMesher bulunamadı: {cfg.polymesher_exe}. Geometri incelenemez.", code="config")
                spec = JobSpec(kind="tessellate", cmd=cmd, cwd=cache_dir, label=f"geometri: {step.name}",
                               inputs={"step": str(step), "cache_dir": str(cache_dir), "ident_given": bool(ident),
                                       "cfg_path": None},
                               outputs={"cad_vtk": str(cache_dir / "cad.vtk")}, child_image=cfg.exe_image)
                rec = store.start(spec)
            rec = app.poll_job(rec.job_id, app.budget(wait_sec))
            if rec.state == "running":
                return {"pending_job_id": rec.job_id, "state": "running", "cached": False,
                        "hint_tr": f"Tesselasyon sürüyor: wait_job(job_id='{rec.job_id}') ile bekleyin, bitince inspect_geometry'yi "
                                   "aynı argümanlarla yeniden çağırın (sonuç önbellekten gelir)."}
            if rec.state != "done":
                tail, _, _ = store.read_log(rec.job_id, tail=5)
                raise PmMcpError(f"Geometri incelemesi başarısız (durum: {rec.state}; {rec.reason}). Son çıktı: "
                                 + " | ".join(t for t in tail if t.strip())[:400], code="invalid")
            parsed = app.finalize_tess(rec)
        vtk = cache_dir / "cad.vtk"
        out = geometry.geometry_summary(parsed, max_faces, vtk)
        out.update({"cached": cached, "step_path": str(step), "step_sha256": geometry.step_sha256(step),
                    "cad_vtk": str(vtk) if vtk.is_file() else None,
                    "next_tr": "Yama önermek için suggest_patches(step_path=...) çağırın."})
        return clip(out)

    @tool("suggest_patches", ro=True, idempotent=True)
    def suggest_patches(step_path: str, names: Optional[List[str]] = None,
                        patch_types: Optional[Dict[str, str]] = None, mode: Literal["label", "faces"] = "label",
                        face_identities_path: Optional[str] = None) -> dict[str, Any]:
        step = sb.resolve(step_path, must_exist=True, kind="file")
        ident = sb.resolve(face_identities_path, must_exist=True, kind="file") if face_identities_path else None
        parsed = app.cached_parsed(step, ident)
        if parsed is None:
            raise PmMcpError(f"Geometri henüz incelenmedi: önce inspect_geometry(step_path='{step_path}') çağırın "
                             "(bitince önbellekten okunur).", code="not_found")
        out = geometry.suggest_patches(parsed, names, patch_types, mode)
        out["next_tr"] = "patches listesini create_cfg(patches=...) içine verin."
        return clip(out)

    # ---------------------------------------------------------------------------------------- cfg bilgisi
    @tool("cfg_key_reference", ro=True, idempotent=True)
    def cfg_key_reference(query: Optional[str] = None, keys: Optional[List[str]] = None,
                          category: Optional[str] = None, limit: int = 25, full_text: bool = False) -> dict[str, Any]:
        return clip(keyref.search(app.catalog(), query=query, keys=keys, category=category, limit=limit,
                                  full_text=full_text))

    @tool("read_cfg", ro=True, idempotent=True)
    def read_cfg(cfg_path: str) -> dict[str, Any]:
        p = sb.resolve(cfg_path, must_exist=True, kind="file")
        text = textdecode.read_text(p)
        parsed = cfgtools.parse_cfg_text(text, app.catalog())
        out = dict(parsed)
        out["path"] = str(p)
        out["text"] = text
        out["file_refs"] = cfgtools.file_refs(parsed, p.parent, sb)
        if len(out["text"]) > 30000:
            out["text"] = out["text"][:30000] + "\n…"
            out["text_truncated"] = True
        lines = out.get("lines") or []
        if len(lines) > 400:
            out["lines"] = lines[:400]
            out["lines_truncated"] = True
        return clip(out)

    @tool("validate_cfg", ro=True, idempotent=True)
    def validate_cfg(cfg_path: Optional[str] = None, cfg_text: Optional[str] = None,
                     base_dir: Optional[str] = None) -> dict[str, Any]:
        if bool(cfg_path) == bool(cfg_text is not None and cfg_text != ""):
            raise PmMcpError("cfg_path ya da cfg_text'ten tam olarak biri verilmeli.", code="invalid")
        if cfg_path:
            p = sb.resolve(cfg_path, must_exist=True, kind="file")
            text, cdir = textdecode.read_text(p), p.parent
        else:
            text = cfg_text or ""
            cdir = sb.resolve(base_dir, must_exist=True, kind="dir") if base_dir else cfg.work_dir
        return clip(cfgtools.validate(text, cfg_dir=cdir, sandbox=sb, catalog=app.catalog(),
                                      max_threads=cfg.max_threads))

    @tool("create_cfg", destructive=False, idempotent=False)
    def create_cfg(path: str, geometry: str, patches: Optional[List[PatchSpec]] = None,
                   template: str = "workbench_default",
                   params: Optional[Dict[str, Union[float, int, str]]] = None,
                   layer_patches: Optional[List[str]] = None, extra_lines: Optional[List[str]] = None,
                   output_openfoam: str = "foamCase", output_fluent: Optional[str] = "mesh.msh",
                   overwrite: bool = False) -> dict[str, Any]:
        target = sb.resolve(path, write=True)
        if target.exists() and not overwrite:
            raise PmMcpError(f"Dosya zaten var: {target}. Üzerine yazmak için overwrite=true verin ya da edit_cfg kullanın.",
                             code="invalid")
        if target.is_dir():
            raise PmMcpError(f"Hedef bir klasör: {target}. Bir .cfg dosya yolu verin.", code="path_invalid")
        tpl = template
        if template not in ("workbench_default", "gui_new_geometry"):
            tp = sb.resolve(template, must_exist=True, kind="file")
            tpl = textdecode.read_text(tp)
        plist = [p.model_dump(exclude_none=True) for p in (patches or [])]
        text = cfgtools.create_cfg_text(
            geometry=geometry, patches=plist, template=tpl, params=dict(params or {}), layer_patches=layer_patches,
            extra_lines=list(extra_lines or []), output_openfoam=output_openfoam, output_fluent=output_fluent,
            mesher_dir=cfg.mesher_dir)
        _atomic_write(target, text)
        val = cfgtools.validate(text, cfg_dir=target.parent, sandbox=sb, catalog=app.catalog(),
                                max_threads=cfg.max_threads)
        return clip({"path": str(target), "text": text, "validation": val,
                     "next_tr": "validation.ok ise start_mesh_job(cfg_path=...) ile başlayın (önce mode='surface' ön kontrolü önerilir)."
                     if val.get("ok") else "validation.errors içindeki sorunları edit_cfg ile düzeltin."})

    @tool("edit_cfg", destructive=False, idempotent=False)
    def edit_cfg(cfg_path: str, set: Optional[Dict[str, Union[str, float, int, bool]]] = None,  # noqa: A002
                 remove: Optional[List[str]] = None, append: Optional[List[str]] = None,
                 dry_run: bool = False) -> dict[str, Any]:
        p = sb.resolve(cfg_path, must_exist=True, kind="file", write=not dry_run)
        old = textdecode.read_text(p)
        new, changes = cfgtools.edit_cfg_text(old, set=dict(set or {}), remove=list(remove or []),
                                              append=list(append or []))
        changed = new != old
        out: Dict[str, Any] = {"path": str(p), "changed": changed, "changes": changes}
        if dry_run:
            out["text"] = new
            out["dry_run"] = True
        elif changed:
            bak = sb.resolve(str(p) + ".bak", write=True)
            _atomic_write(bak, old)
            _atomic_write(p, new)
            out["backup_path"] = str(bak)
        out["validation"] = cfgtools.validate(new, cfg_dir=p.parent, sandbox=sb, catalog=app.catalog(),
                                              max_threads=cfg.max_threads)
        return clip(out)

    @tool("diff_cfg", ro=True, idempotent=True)
    def diff_cfg(a: str, b: str) -> dict[str, Any]:
        return clip(cfgtools.diff_cfg_text(app.cfg_text_of(a), app.cfg_text_of(b), catalog=app.catalog()))

    # ---------------------------------------------------------------------------------------- işler
    def _start_tune(cfgp: Path, cap: int, iters: int, backend: str, label: Optional[str], warns: List[str],
                    max_runtime_min: Optional[float] = None) -> JobHandle:
        iters = max(1, min(int(iters), 12))
        if backend not in ("auto", "gui", "headless"):
            raise PmMcpError("backend auto | gui | headless olmalı.", code="invalid")
        if backend == "gui" and guikanal.active(cfg.state_dir) is None:
            raise PmMcpError("backend='gui' için açık bir arayüz yok: önce open_gui çağırın ya da backend='auto'.",
                             code="not_found")
        if not sb.writable(cfgp.parent):
            raise PmMcpError(f"cfg klasörü yazılamaz: {cfgp.parent}. Önce prepare_case ile çalışma klasörüne kopyalayın.",
                             code="path_readonly")
        cmd = [sys.executable, "-I", str(RUN_SCRIPT), "--worker", "tune", "--cfg", str(cfgp), "--out",
               "{job_dir}/result.json", "--backend", backend, "--max-iter", str(iters), "--threads", str(cap),
               "--repo", str(cfg.repo_root), "--mesher-dir", str(cfg.mesher_dir), "--state-dir", str(cfg.state_dir),
               "--work-dir", str(cfg.work_dir)]
        env_extra: dict[str, str] = {}
        if cfg.exe_prefix:
            env_extra["PM_MCP_POLYMESHER_PREFIX"] = json.dumps(list(cfg.exe_prefix))
        else:
            cmd += ["--polymesher", str(cfg.polymesher_exe)]
        env_extra["PM_MCP_MAX_THREADS"] = str(cap)
        env_extra["PM_MCP_PRIORITY"] = str(cfg.job_priority)
        gui_on = backend == "gui" or (backend == "auto" and guikanal.active(cfg.state_dir) is not None)
        spec = JobSpec(kind="tune", cmd=cmd, cwd=cfgp.parent, label=label or f"{cfgp.stem} (otomatik ayar)",
                       inputs={"cfg_path": str(cfgp), "max_iter": iters, "backend": backend, "threads_cap": cap},
                       locks=[str(cfgp.parent / "_ayar")], result_file="result.json", env_extra=env_extra,
                       max_runtime_sec=(float(max_runtime_min) * 60.0 if max_runtime_min else None))
        rec = store.start(spec)
        return JobHandle(
            job_id=rec.job_id, kind="tune", state=rec.state, cwd=rec.cwd, cfg_used=str(cfgp), log_path=rec.log_path,
            outputs={}, effective_changes=[], started_at=rec.started_at, warnings_tr=warns,
            hint_tr=(f"Otomatik ayar iyileştirme başladı ({iters} tura kadar; "
                     f"{'arayüzde eş zamanlı' if gui_on else 'arka planda'}): temel koşu, ardından logdaki teşhise göre her "
                     f"turda tek bir kalite ayarı denenir, iyileşmezse geri alınır. wait_job(job_id='{rec.job_id}') ile "
                     f"bekleyin; bitince get_mesh_result(job_id='{rec.job_id}') en iyi turu, get_job_result bütün turları verir. "
                     "Otomatik ayarı istemezseniz start_mesh_job(..., auto_tune=false)."))

    @tool("tune_mesh", destructive=False, idempotent=False)
    def tune_mesh(cfg_path: str, max_iterations: int = 4, backend: Literal["auto", "gui", "headless"] = "auto",
                  threads: Optional[int] = None, label: Optional[str] = None) -> JobHandle:
        cfgp = sb.resolve(cfg_path, must_exist=True, kind="file")
        text = textdecode.read_text(cfgp)
        if not cfg.exe_prefix and not cfg.polymesher_exe.is_file():
            raise PmMcpError(f"polyMesher yürütülebilir dosyası bulunamadı: {cfg.polymesher_exe}", code="config")
        cap = min(cfg.max_threads, int(threads)) if threads else cfg.max_threads
        val = cfgtools.validate(text, cfg_dir=cfgp.parent, sandbox=sb, catalog=app.catalog(), max_threads=cap)
        if val.get("errors"):
            raise PmMcpError("cfg hatalı, otomatik ayar başlatılmadı: " + " | ".join(
                f"satır {e.get('line')}: {e.get('message_tr')}" for e in val["errors"][:8]), code="invalid",
                details={"errors": val["errors"][:30]})
        warns = [f"satır {w.get('line')}: {w.get('message_tr')}" for w in val.get("warnings", [])]
        return _start_tune(cfgp, cap, max_iterations, backend, label, warns)

    @tool("start_mesh_job", destructive=False, idempotent=False)
    def start_mesh_job(cfg_path: str, mode: Literal["volume", "surface"] = "volume", threads: Optional[int] = None,
                       surface_reuse: Literal["off", "load", "save", "auto"] = "off",
                       diag_env: Optional[List[Literal["PM_DIAG", "PM_JT_DIAG"]]] = None,
                       max_runtime_min: Optional[float] = None, label: Optional[str] = None,
                       allow_warnings: bool = True, auto_tune: Optional[bool] = None,
                       tune_iterations: int = 4, debug: Literal["off", "on", "full"] = "off") -> JobHandle:
        # 1. yol
        cfgp = sb.resolve(cfg_path, must_exist=True, kind="file")
        cfg_dir = cfgp.parent
        text = textdecode.read_text(cfgp)
        if not cfg.exe_prefix and not cfg.polymesher_exe.is_file():
            raise PmMcpError(f"polyMesher yürütülebilir dosyası bulunamadı: {cfg.polymesher_exe} "
                             "(POLYMESHER / --polymesher ile verin; server_info'ya bakın).", code="config")
        cap = cfg.max_threads
        warns: List[str] = []
        if threads is not None:
            if threads < 1:
                raise PmMcpError("threads en az 1 olmalı.", code="invalid")
            if threads > cap:
                warns.append(f"İstenen iş parçacığı ({threads}) sunucu sınırını ({cap}) aşıyor; {cap} kullanıldı.")
            cap = min(cap, int(threads))
        if max_runtime_min is not None and max_runtime_min <= 0:
            raise PmMcpError("max_runtime_min pozitif olmalı.", code="invalid")
        # 2. doğrulama (hatalar engeller)
        val = cfgtools.validate(text, cfg_dir=cfg_dir, sandbox=sb, catalog=app.catalog(), max_threads=cap)
        if val.get("errors"):
            msgs = [f"satır {e.get('line')}: {e.get('message_tr')}" for e in val["errors"][:8]]
            miss = any(e.get("code") == "input_missing" for e in val["errors"])
            raise PmMcpError("cfg hatalı, iş başlatılmadı" + (" (girdi dosyası eksik)" if miss else "") + ": "
                             + " | ".join(msgs) + (f" (+{len(val['errors']) - 8} hata daha)" if len(val["errors"]) > 8 else "")
                             + ". validate_cfg ile inceleyip edit_cfg ile düzeltin.", code="invalid",
                             details={"errors": val["errors"][:30]})
        warns += [f"satır {w.get('line')}: {w.get('message_tr')}" for w in val.get("warnings", [])]
        if warns and not allow_warnings:
            raise PmMcpError("cfg uyarıları var ve allow_warnings=false: " + " | ".join(warns[:8]), code="invalid")
        # 3. cwd yazılabilir olmalı
        if not sb.writable(cfg_dir):
            raise PmMcpError(f"cfg klasörü yazılamaz (salt okunur kök): {cfg_dir}. polyMesher çıktıyı cfg klasörüne yazar; "
                             "önce prepare_case ile çalışma klasörüne kopyalayın.", code="path_readonly")
        # 3b. otomatik ayar iyileştirme (hacim ağında varsayılan açık; PM_MCP_AUTO_TUNE=0 ile varsayılan kapanır)
        tune_on = auto_tune if auto_tune is not None else \
            os.environ.get("PM_MCP_AUTO_TUNE", "1").strip().lower() not in ("0", "false", "off", "hayir", "hayır")
        if mode == "volume" and tune_on and surface_reuse == "off" and not diag_env and debug == "off":
            return _start_tune(cfgp, cap, tune_iterations, "auto", label, warns, max_runtime_min)
        # 4. etkin cfg
        eff_text, changes = cfgtools.effective_cfg_text(text, max_threads=cap, mode=mode, surface_reuse=surface_reuse,
                                                        cfg_dir=cfg_dir)
        if mode == "volume" and not re.search(r"(?m)^\s*surface(Save|Load)\b", eff_text):
            # izleme penceresi yüzey ağını SURFACE aşaması biter bitmez gösterebilsin ('[SURFACE] kayit dosya=...');
            # ağı değiştirmez, auto kipinin aradığı surface.pmsurf adını da kullanmaz
            eff_text = eff_text.rstrip("\r\n") + "\nsurfaceSave " + PREVIEW_SURF + "\n"
            changes = list(changes) + [{"key": "surfaceSave", "old": None, "new": PREVIEW_SURF,
                                        "reason_tr": "izleme penceresi için yüzey ağı önizlemesi (ağı değiştirmez)."}]
        parsed = cfgtools.parse_cfg_text(eff_text)
        refs = cfgtools.file_refs(parsed, cfg_dir, sb)
        bad = [r for r in refs if r.get("allowed") is False]
        if bad:
            raise PmMcpError("cfg izin verilen köklerin dışındaki yollara başvuruyor: "
                             + "; ".join(f"{r['role']} '{r['raw']}' ({'yazma' if r['mode'] == 'w' else 'okuma'})" for r in bad)
                             + ". Yazma yalnız çalışma klasöründe mümkündür.", code="path_denied")
        # 6. çıktı yolları / kilitler
        def last(role: str) -> Optional[Path]:
            hit = [Path(r["resolved"]) for r in refs if r["role"] == role]
            return hit[-1] if hit else None
        foam = last("output_openfoam")
        fluent = last("output_fluent")
        has_output = any(r["role"].startswith("output_") for r in refs)
        if foam is None and not has_output and mode == "volume":
            foam = cfg_dir / "polyCase"
        bl_rec = last("blRecord") or (foam / "bl_kayit.json" if foam else None)
        run_rec = last("runRecord") or (foam / "polyMesher_kayit.json" if foam else None)
        surf_vtk = last("surfaceOnly")
        outputs = {"foam_case": str(foam) if foam else None, "fluent_msh": str(fluent) if fluent else None,
                   "bl_record": str(bl_rec) if bl_rec else None, "run_record": str(run_rec) if run_rec else None,
                   "surface_vtk": str(surf_vtk) if surf_vtk else None}
        locks = sorted({str(Path(r["resolved"])) for r in refs if r["mode"] == "w"}
                       | {v for v in outputs.values() if v})
        # 7. disk
        try:
            free_gb = shutil.disk_usage(cfg_dir).free / 1e9
            if free_gb < MIN_FREE_DISK_GB:
                warns.append(f"Diskte yalnız {free_gb:.1f} GB boş alan var (< {MIN_FREE_DISK_GB:g} GB): büyük ağlar yazılamayabilir.")
        except OSError:
            pass
        # 5. etkin cfg dosyası (job_id ancak start'ta belli olur: aynı biçimde ayrı bir belirteç kullanılır)
        used = cfgp
        wrote = False
        if eff_text != text:
            used = cfg_dir / f"{cfgp.stem}.mcp_{new_job_id()}.cfg"
            _atomic_write(used, eff_text)
            wrote = True
        env_extra = {k: "1" for k in (diag_env or [])}
        if debug != "off":
            env_extra["PM_DEBUG"] = debug   # pm_debug.hpp: log + JSON özet (ağı değiştirmez)
        spec = JobSpec(
            kind="mesh", cmd=cfg.polymesher_cmd(str(used)), cwd=cfg_dir,
            label=label or f"{cfgp.stem} ({mode})",
            inputs={"cfg_path": str(cfgp), "cfg_used": str(used), "mode": mode, "surface_reuse": surface_reuse,
                    "threads_cap": cap, "effective_changes": changes, "cfg_text": eff_text, "debug": debug},
            outputs=outputs, locks=locks, env_extra=env_extra,
            max_runtime_sec=(float(max_runtime_min) * 60.0 if max_runtime_min else None), child_image=cfg.exe_image)
        try:
            # 8. başlat
            rec = store.start(spec)
        except BaseException:
            if wrote:
                with contextlib.suppress(OSError):
                    used.unlink()
            raise
        return JobHandle(
            job_id=rec.job_id, kind=rec.kind, state=rec.state, cwd=rec.cwd, cfg_used=str(used), log_path=rec.log_path,
            outputs=outputs, effective_changes=changes, started_at=rec.started_at, warnings_tr=warns,
            hint_tr=f"İş başladı. Bitene kadar wait_job(job_id='{rec.job_id}') çağırmayı sürdürün (finished=true olunca "
                    f"get_mesh_result(job_id='{rec.job_id}')). Arayüzde canlı izlemek için "
                    f"open_gui(path='{cfg_dir}', watch_job='{rec.job_id}')."
                    + (f" Tam debug raporu açık: bitince diagnose_debug(job_id='{rec.job_id}')." if debug != "off" else ""))

    @tool("get_job", ro=True, idempotent=True)
    def get_job(job_id: str, log_tail: int = 15) -> JobStatus:
        return JobStatus(**app.job_status(store.get(job_id), log_tail))

    @tool("wait_job", ro=True, idempotent=True)
    async def wait_job(job_id: str, ctx: Context, timeout_sec: float = 30.0) -> WaitStatus:
        t0 = time.monotonic()
        want = max(0.0, float(timeout_sec))
        timeout = min(want, float(cfg.max_wait_sec))
        deadline = t0 + timeout
        last_key: Any = None
        last_report = -1e9
        while True:
            rec = await anyio.to_thread.run_sync(store.get, job_id)
            st = await anyio.to_thread.run_sync(app.job_status, rec, 15)
            finished = rec.state != "running"
            now = time.monotonic()
            if not finished:
                key = (st.get("current_stage"), round(float(st.get("progress") or 0.0), 2))
                if key != last_key or now - last_report >= PROGRESS_EVERY_SEC:
                    msg = f"{st.get('current_stage_tr') or st.get('kind')} ({_fmt_dur(st.get('elapsed_s') or 0)})"
                    try:
                        await ctx.report_progress(round(float(st.get("progress") or 0.0) * 100, 1), 100, msg)
                    except Exception:  # noqa: BLE001 - ilerleme bildirimi başarısız olsa da bekleme sürer
                        log.debug("ilerleme bildirimi gönderilemedi", exc_info=True)
                    last_key, last_report = key, now
            if finished or now >= deadline:
                break
            await anyio.sleep(min(WAIT_POLL_SEC, max(0.0, deadline - now)))
        st["finished"] = finished
        st["waited_s"] = round(time.monotonic() - t0, 2)
        if want > cfg.max_wait_sec:
            st["clamped_to_sec"] = cfg.max_wait_sec
        return WaitStatus(**st)

    @tool("tail_job_log", ro=True, idempotent=True)
    def tail_job_log(job_id: str, lines: int = 80, filter: Literal["all", "stages", "tags", "errors", "warnings"] = "all",  # noqa: A002
                     contains: Optional[str] = None, from_line: Optional[int] = None) -> dict[str, Any]:
        n = max(1, min(int(lines), 400))
        store.job_dir(job_id)
        if filter == "all" and not contains:
            rows, first, total = store.read_log(job_id, tail=n, from_line=from_line)
            rows = [r[:600] for r in rows]
            nxt = (first + len(rows)) if from_line is not None else total + 1
            return {"lines": rows, "first_line_no": first, "total_lines": total, "next_from_line": nxt, "filter": filter,
                    "truncated": False}
        allr, first0, total = store.read_log(job_id)  # büyük logda yalnız son LOG_READ_MAX_BYTES; first0 mutlak satır no
        base = first0 - 1
        tags = tuple(pmlib.pmgui("bl_log").TAG_PREFIXES)

        def keep(s: str) -> bool:
            t = s.lstrip()
            if filter == "stages":
                ok = t.startswith("[STAGE]")
            elif filter == "tags":
                ok = t.startswith(tags)
            elif filter == "errors":
                low = t.lower()
                ok = (low.startswith("error") or "mesh invalid" in low or " fail " in f" {low} " or "[fail]" in low
                      or low.startswith("[stage]") and " fail" in low or "hata" in low and low.startswith("[worker]"))
            elif filter == "warnings":
                low = t.lower()
                ok = low.startswith("warning") or low.startswith("uyarı") or low.startswith("uyari") or "warning:" in low
            else:
                ok = True
            return ok and (not contains or contains in s)

        idx = [i for i, s in enumerate(allr, first0) if keep(s)]
        if from_line is not None:
            sel = [i for i in idx if i >= int(from_line)][:n]
            nxt = (sel[-1] + 1) if sel else max(int(from_line), total + 1)
            if len(sel) < n:
                nxt = total + 1
        else:
            sel = idx[-n:]
            nxt = total + 1
        rows = [allr[i - 1 - base][:600] for i in sel]
        return {"lines": rows, "line_numbers": sel, "first_line_no": sel[0] if sel else None, "total_lines": total,
                "matched_lines": len(idx), "next_from_line": nxt, "filter": filter, "contains": contains,
                "truncated": len(idx) > len(sel) and from_line is None}

    @tool("cancel_job", destructive=True, idempotent=True)
    def cancel_job(job_id: str) -> JobStatus:
        rec = store.cancel(job_id)
        return JobStatus(**app.job_status(rec))

    @tool("list_jobs", ro=True, idempotent=True)
    def list_jobs(state: Optional[str] = None, kind: Optional[str] = None, limit: int = 20) -> dict[str, Any]:
        recs = store.list(state=state, kind=kind, limit=max(1, min(int(limit), 200)))
        rows = []
        for r in recs:
            verdict = None
            if r.kind == "mesh":
                with contextlib.suppress(Exception):
                    verdict = logparse.job_status_extras(Path(r.log_path), tail=0, finished=r.state != "running",
                                                         cancelled=r.state == "cancelled")["verdict"]
                if verdict is None and r.state == "error":
                    verdict = "failed"
            rows.append({"job_id": r.job_id, "kind": r.kind, "label": r.label, "state": r.state, "verdict": verdict,
                         "started_at": r.started_at, "elapsed_s": r.elapsed_s,
                         "cfg_path": (r.inputs or {}).get("cfg_path")})
        return clip({"jobs": rows, "count": len(rows)})

    # ---------------------------------------------------------------------------------------- sonuçlar
    @tool("get_mesh_result", ro=True, idempotent=True)
    def get_mesh_result(job_id: Optional[str] = None, case_dir: Optional[str] = None, log_path: Optional[str] = None,
                        include: Optional[List[str]] = None) -> dict[str, Any]:
        inc = None
        if include is not None:
            bad = [x for x in include if x not in results.ALL_INCLUDE]
            if bad:
                raise PmMcpError(f"Geçersiz include: {', '.join(bad)}. Geçerli: {', '.join(results.ALL_INCLUDE)}.",
                                 code="invalid")
            inc = set(include)
        if bool(job_id) == bool(case_dir):
            raise PmMcpError("job_id ya da case_dir'den tam olarak biri verilmeli.", code="invalid")
        if job_id:
            res = app.mesh_result_for_job(store.get(job_id), inc)
        else:
            res = app.mesh_result_for_dir(case_dir, log_path, inc)
        return clip(res)

    @tool("check_mesh_quality", ro=True, idempotent=True)
    def check_mesh_quality(case_path: str, metrics: Optional[List[str]] = None, patches: Optional[List[str]] = None,
                           bl_patch: Optional[str] = None, bins: int = 10, worst_n: int = 10,
                           independent_audit: bool = False, wait_sec: Optional[float] = None,
                           source: Literal["auto", "tani", "compute"] = "auto") -> dict[str, Any]:
        case = sb.resolve(case_path, must_exist=True, kind="dir")
        # polyMesher'in yazdığı tanı özeti varsa ağ Python'da yeniden okunmaz (auto: yalnız hesap gerektiren bir
        # istek yokken); dosya yoksa / bozuksa / bu ağa ait değilse bugünkü hesap yoluna düşülür.
        needs_compute = bool(metrics or patches or bl_patch or independent_audit)
        td = None
        if source == "tani" or (source == "auto" and not needs_compute):
            td = tani_mod.read_tani(case)
            fast = tani_mod.quality_result(td, tani_mod.case_dir_of(case), worst_n) if td is not None else None
            if fast is not None:
                return clip(fast)
            if source == "tani":
                raise PmMcpError(f"'{case}' içinde kullanılabilir {tani_mod.FILE_NAME} yok (eski polyMesher, temiz ağ "
                                 "ya da diagSets off). source='auto' ya da 'compute' ile ölçütleri hesaplatın.",
                                 code="not_found")
        if pmlib.numpy_version() is None:
            raise PmMcpError("numpy kurulu değil: kalite denetimi çalışamaz (pip install numpy).", code="import_error")
        cmd = [sys.executable, "-I", str(RUN_SCRIPT), "--worker", "quality", "--case", str(case),
               "--out", "{job_dir}/result.json", "--bins", str(max(1, int(bins))), "--worst", str(max(0, int(worst_n))),
               "--repo", str(cfg.repo_root)]
        if metrics:
            cmd += ["--metrics", *[str(m) for m in metrics]]
        if patches:
            cmd += ["--patches", *[str(m) for m in patches]]
        if bl_patch:
            cmd += ["--bl-patch", str(bl_patch)]
        if independent_audit:
            cmd.append("--audit")
        spec = JobSpec(kind="quality", cmd=cmd, cwd=cfg.work_dir, label=f"kalite: {case.name}",
                       inputs={"case": str(case), "cfg_path": None}, result_file="result.json")
        rec = store.start(spec)
        rec = app.poll_job(rec.job_id, app.budget(wait_sec))
        if rec.state == "running":
            return {"pending_job_id": rec.job_id, "state": "running",
                    "hint_tr": f"Kalite hesabı sürüyor: wait_job(job_id='{rec.job_id}') ile bekleyin, sonra "
                               f"get_job_result(job_id='{rec.job_id}') ile sonucu alın."}
        return clip(_worker_result(rec))

    @tool("run_check_mesh", ro=False, destructive=False, idempotent=True)
    def run_check_mesh(case_path: str, all_geometry: bool = True, all_topology: bool = True,
                       extra_args: Optional[List[str]] = None, foam_root: Optional[str] = None,
                       wait_sec: Optional[float] = None) -> dict[str, Any]:
        case = sb.resolve(case_path, must_exist=True, kind="dir")
        cm_args = (["-allGeometry"] if all_geometry else []) + (["-allTopology"] if all_topology else [])
        for a in extra_args or []:
            a = str(a).strip()
            if a and a not in cm_args:
                if not re.fullmatch(r"-?[A-Za-z0-9_.:=+-]+", a):
                    raise PmMcpError(f"Geçersiz checkMesh argümanı: {a!r}", code="invalid")
                cm_args.append(a)
        cmd = [sys.executable, "-I", str(RUN_SCRIPT), "--worker", "checkmesh", "--case", str(case),
               "--out", "{job_dir}/result.json", "--repo", str(cfg.repo_root), "--cm-args=" + " ".join(cm_args)]
        if foam_root:
            cmd += ["--foam-root", str(foam_root)]
        spec = JobSpec(kind="checkmesh", cmd=cmd, cwd=cfg.work_dir, label=f"checkMesh: {case.name}",
                       inputs={"case": str(case), "cfg_path": None}, result_file="result.json")
        rec = store.start(spec)
        rec = app.poll_job(rec.job_id, app.budget(wait_sec))
        if rec.state == "running":
            return {"pending_job_id": rec.job_id, "state": "running",
                    "hint_tr": f"checkMesh sürüyor: wait_job(job_id='{rec.job_id}') ile bekleyin, sonra "
                               f"get_job_result(job_id='{rec.job_id}') ile sonucu alın."}
        return clip(_worker_result(rec))

    @tool("check_yplus", ro=True, idempotent=True)
    def check_yplus(case_path: Optional[str] = None, target_yplus: float = 1.0, time: Optional[str] = None,
                    patches: Optional[List[str]] = None, nu_m2_s: Optional[float] = None,
                    speed_m_s: Optional[float] = None, length_m: Optional[float] = None,
                    flow: Literal["duct", "plate"] = "duct", temperature_K: Optional[float] = None,
                    pressure_Pa: Optional[float] = None, rho_kg_m3: Optional[float] = None,
                    mu_Pa_s: Optional[float] = None, growth: float = 1.2,
                    wait_sec: Optional[float] = None) -> dict[str, Any]:
        if pmlib.numpy_version() is None:
            raise PmMcpError("numpy kurulu değil: y+ hesabı çalışamaz (pip install numpy).", code="import_error")
        if (case_path is None) == (speed_m_s is None):
            raise PmMcpError("Tahmin için speed_m_s + length_m, denetim için case_path verin (ikisinden biri).", code="invalid")
        if case_path is None:
            Y = pmlib.pmgui("yplus")
            if length_m is None:
                raise PmMcpError("length_m gerekli: kanalda hidrolik çap, plakada hücum kenarından uzaklık (m).", code="invalid")
            try:
                r = Y.suggest(speed_m_s, length_m, flow, target_yplus, growth, temperature_K, pressure_Pa, rho_kg_m3, mu_Pa_s)
            except ValueError as exc:
                raise PmMcpError(str(exc), code="invalid") from exc
            return {"ok": True, "kind": "yplus_estimate", **r, "ozet_tr": Y.suggest_text(r)}
        case = sb.resolve(case_path, must_exist=True, kind="dir")
        cmd = [sys.executable, "-I", str(RUN_SCRIPT), "--worker", "yplus", "--case", str(case),
               "--out", "{job_dir}/result.json", "--repo", str(cfg.repo_root), f"--target={float(target_yplus)}"]
        if time is not None:
            cmd.append(f"--time={float(time)}")
        if nu_m2_s is not None:
            cmd.append(f"--nu={float(nu_m2_s)}")
        if patches:
            cmd += ["--patches", *[str(p) for p in patches]]
        spec = JobSpec(kind="quality", cmd=cmd, cwd=cfg.work_dir, label=f"y+: {case.name}",
                       inputs={"case": str(case), "cfg_path": None}, result_file="result.json")
        rec = store.start(spec)
        rec = app.poll_job(rec.job_id, app.budget(wait_sec))
        if rec.state == "running":
            return {"pending_job_id": rec.job_id, "state": "running",
                    "hint_tr": f"y+ denetimi sürüyor: wait_job(job_id='{rec.job_id}') ile bekleyin, sonra "
                               f"get_job_result(job_id='{rec.job_id}') ile sonucu alın."}
        return clip(_worker_result(rec))

    def _worker_result(rec: JobRecord) -> dict[str, Any]:
        data = None
        if rec.result_path:
            data = _read_result_json(Path(rec.result_path))
        if rec.state == "running":
            raise PmMcpError(f"İş henüz bitmedi: wait_job(job_id='{rec.job_id}') ile bekleyin.", code="invalid")
        if data is None:
            tail, _, _ = store.read_log(rec.job_id, tail=5)
            raise PmMcpError(f"İş sonuç dosyası üretmedi (durum: {rec.state}; {rec.reason}). Son çıktı: "
                             + " | ".join(t for t in tail if t.strip())[:400], code="not_found")
        if data.get("ok") is False:
            raise PmMcpError(str(data.get("error_tr") or "İş başarısız oldu."), code="invalid")
        data["job_id"] = rec.job_id
        return data

    def _read_result_json(p: Path) -> Optional[dict]:
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else None
        except (OSError, ValueError):
            return None

    @tool("get_job_result", ro=True, idempotent=True)
    def get_job_result(job_id: str) -> dict[str, Any]:
        rec = store.get(job_id)
        if rec.kind == "tune" and rec.state == "running":
            return clip({"job_id": job_id, "state": "running", **app.tune_extras(rec)})
        if rec.kind == "mesh":
            return clip(app.mesh_result_for_job(rec))
        if rec.state == "running":
            raise PmMcpError(f"İş henüz bitmedi: wait_job(job_id='{job_id}') ile bekleyin.", code="invalid")
        if rec.kind == "tessellate":
            if rec.state != "done":
                raise PmMcpError(f"Geometri işi başarısız (durum: {rec.state}); tail_job_log ile bakın.", code="invalid")
            parsed = app.finalize_tess(rec)
            return clip({"job_id": job_id, **geometry.geometry_summary(parsed, 300, Path(rec.inputs["cache_dir"]) / "cad.vtk")})
        return clip(_worker_result(rec))

    @tool("compare_runs", ro=True, idempotent=True)
    def compare_runs(a: str, b: str, deep: bool = False) -> dict[str, Any]:
        ra, reca = app.result_for_ref(a)
        rb, recb = app.result_for_ref(b)
        cfg_diff = None
        try:
            ta = _cfg_text_for_result(ra, reca)
            tb = _cfg_text_for_result(rb, recb)
            if ta is not None and tb is not None:
                cfg_diff = cfgtools.diff_cfg_text(ta, tb, catalog=app.catalog())
        except PmMcpError:
            cfg_diff = None
        out = compare.compare_results(ra, rb, cfg_diff)
        if deep:
            ca, cb = _case_of(ra), _case_of(rb)
            if not ca or not cb:
                out["deep_error_tr"] = "Ayrıntılı karşılaştırma için iki koşunun da OpenFOAM vaka klasörü gerekli."
            else:
                try:
                    spec = JobSpec(kind="compare", cmd=[sys.executable, "-I", str(RUN_SCRIPT), "--worker", "compare-deep",
                                                        "--a", ca, "--b", cb, "--out", "{job_dir}/result.json",
                                                        "--repo", str(cfg.repo_root)],
                                   cwd=cfg.work_dir, label="karşılaştırma (ayrıntılı)", inputs={"a": a, "b": b, "cfg_path": None},
                                   result_file="result.json")
                    out["deep_job_id"] = store.start(spec).job_id
                    out["deep_hint_tr"] = (f"wait_job(job_id='{out['deep_job_id']}') sonra "
                                           f"get_job_result(job_id='{out['deep_job_id']}').")
                except PmMcpError as exc:
                    out["deep_error_tr"] = exc.message_tr
        return clip(out)

    def _cfg_text_for_result(res: dict, rec: Optional[JobRecord]) -> Optional[str]:
        if rec is not None:          # işin kendi anlık cfg kopyası (kayıt dosyası sonraki koşuyla ezilmiş olabilir)
            with contextlib.suppress(PmMcpError):
                return app.cfg_text_of(rec.job_id)
        rr = (res.get("source") or {}).get("run_record")
        if rr:
            return results.record_cfg_text(Path(rr))
        return None

    def _case_of(res: dict) -> Optional[str]:
        s = res.get("source") or {}
        return s.get("foam_case")

    # ---------------------------------------------------------------------------------------- vakalar ve belgeler
    @tool("list_cases", ro=True, idempotent=True)
    def list_cases(source: Literal["examples", "acceptance", "workdir", "all"] = "all") -> dict[str, Any]:
        return clip(knowledge.list_cases(cfg, sb, source))

    @tool("prepare_case", destructive=False, idempotent=False)
    def prepare_case(source_cfg: str, dest_name: str, include_outputs: bool = False) -> dict[str, Any]:
        return clip(knowledge.prepare_case(cfg, sb, source_cfg, dest_name, include_outputs))

    @tool("list_docs", ro=True, idempotent=True)
    def list_docs() -> dict[str, Any]:
        docs = [{k: (str(v) if isinstance(v, Path) else v) for k, v in d.items()}
                for d in knowledge.list_docs(cfg.mesher_dir)]
        return clip({"docs": docs, "count": len(docs),
                     "hint_tr": "name alanını read_doc(name=...) ile verin; sürüm notları için name='latest'."})

    @tool("read_doc", ro=True, idempotent=True)
    def read_doc(name: str, section: Optional[str] = None, max_chars: int = 20000) -> dict[str, Any]:
        return clip(knowledge.read_doc(cfg.mesher_dir, name, section=section, max_chars=max(500, min(int(max_chars), 40000))))

    # ============================================================================================ arayüz
    @tool("open_gui", destructive=False, idempotent=False)
    def open_gui(path: Optional[str] = None,
                 task: Optional[Literal["import", "zones", "periodic", "local", "surface", "layers", "volume"]] = None,
                 watch_job: Optional[str] = None) -> dict[str, Any]:
        stub = os.environ.get("PM_MCP_GUI_SCRIPT")          # yalnız testler: arayüz yerine taklit betik
        gui = Path(stub) if stub else (cfg.mesher_dir / "polymesher_gui.py")
        if not gui.is_file():
            raise PmMcpError(f"polyMesher arayüzü bulunamadı: {gui}", code="not_found")
        args: list[str] = []
        watch_dir: Optional[Path] = None
        if watch_job:
            watch_dir = _watch_job_dir(watch_job)
        if path:
            pp = sb.resolve(path, must_exist=True, kind="any")
            if pp.is_dir():
                # cfg klasörü: orada süren (ya da son) ağ işini izle (<klasör>/.detjob/active.json)
                d = pp
                if watch_dir is None:
                    ptr = active_pointer(d)
                    if not ptr or not ptr.get("job_dir") or not Path(ptr["job_dir"]).is_dir():
                        raise PmMcpError(f"Bu klasörde izlenecek ağ işi yok: {d} (.detjob/active.json bulunamadı). "
                                         "Bir geometri/proje dosyası verin ya da start_mesh_job ile iş başlatın.",
                                         code="not_found")
                    watch_dir = Path(ptr["job_dir"])
            else:
                p = sb.resolve(path, must_exist=True, kind="file")
                if p.suffix.lower() not in (".step", ".stp", ".json", ".scdoc"):
                    raise PmMcpError("open_gui yalnız .step / .stp / .scdoc geometri, polyMesher proje .json dosyası "
                                     "ya da (iş izlemek için) cfg klasörü açar.", code="invalid")
                args.append(str(p))
        if watch_dir is not None and not args:
            proj = _watch_project(watch_dir)      # projesiz açılmasın: işin ayarları ve geometrisi panellerde
            if proj is not None:
                args.append(str(proj))
        py = Path(sys.executable)
        pyw = py.with_name("pythonw.exe")
        exe = pyw if (sys.platform == "win32" and pyw.is_file()) else py
        env = dict(os.environ)
        env.pop("DETJOB_WATCH", None)
        if watch_dir is not None:
            env["DETJOB_WATCH"] = str(watch_dir)       # arayüz bu işi izleme kipinde açar (CANLI_IZLEME §4)
        env["POLYMESHER"] = str(cfg.polymesher_exe)
        env["PATH"] = str(cfg.polymesher_exe.parent) + os.pathsep + env.get("PATH", "")
        gdir = cfg.state_dir / "gui"
        gdir.mkdir(parents=True, exist_ok=True)
        log = gdir / time.strftime("gui_%Y%m%d-%H%M%S.log")
        if stub:
            cmd = [str(exe), str(gui), *args]
        else:
            launcher = Path(__file__).with_name("gui_launcher.py")
            cmd = [str(exe), str(launcher), "--mesher-dir", str(cfg.mesher_dir), "--state-dir", str(cfg.state_dir)]
            mcfg = Path(cfg.workbench_engines_dir) / "mesher_cfg.py"
            if mcfg.is_file():
                cmd += ["--mesher-cfg", str(mcfg)]
            if task:
                cmd += ["--task", task]
            cmd += args
        pid, _ok = procutil.spawn_detached(cmd, gui.parent, env, stdout_path=log)
        out = {"pid": pid, "python": str(exe), "script": str(gui), "opened": args[0] if args else None, "task": task,
               "log_path": str(log),
               "hint_tr": "polyMesher arayüzü ayrı bir süreç olarak başlatıldı; pencere birkaç saniye içinde açılır. "
                          "Açılmazsa log_path dosyasına bakın."}
        if watch_dir is not None:
            out["watch_job_dir"] = str(watch_dir)
            out["hint_tr"] += (" Arayüz işi izleme kipinde açar (log ve aşamalar baştan ve canlı); arayüzü kapatmak "
                               "işi durdurmaz.")
        return out

    def _watch_project(watch_dir: Path) -> Optional[Path]:
        """İzlenen MCP işinin koştuğu cfg'den (job.json inputs.cfg_used) arayüz proje dosyası: izleme penceresi işin
        bölgelerini, boyutlarını, katmanlarını ve geometrisini göstersin. Yazılamazsa None (arayüz projesiz açılır)."""
        try:
            job = json.loads((watch_dir / "job.json").read_text(encoding="utf-8"))
            used = Path(((job.get("inputs") or {}).get("cfg_used")) or "")
            if not used.is_file():
                return None
            import importlib.util
            mpath = Path(cfg.workbench_engines_dir) / "mesher_cfg.py"
            spec = importlib.util.spec_from_file_location("pm_mcp_watch_mesher_cfg", mpath)
            mc = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mc)
            lines = used.read_text(encoding="utf-8", errors="replace").splitlines()
            st = mc.state_from_run_cfg(lines, {})
            cdir = used.parent
            for ln in lines:
                tk = ln.split("#", 1)[0].split()
                if tk and tk[0] == "geometry" and len(tk) > 1:
                    gp = " ".join(tk[1:]).strip('"')
                    st["geometry"] = gp if os.path.isabs(gp) else os.path.normpath(str(cdir / gp))
                elif tk and tk[0] == "output" and len(tk) > 2 and tk[1] == "openfoam":
                    st.setdefault("volume", {})["foamCase"] = tk[2]
            stem = Path(st.get("geometry") or "vaka").stem
            st["workdir"] = str(cdir / f"{stem}_polyMesher")
            out = cfg.state_dir / "gui" / f"izleme_{watch_dir.name}.json"
            out.parent.mkdir(parents=True, exist_ok=True)
            tmp = out.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, out)
            return out
        except Exception as exc:  # noqa: BLE001
            log.warning("izleme projesi yazılamadı: %s", exc)
            return None

    def _watch_job_dir(ref: str) -> Path:
        """watch_job: polymesher MCP iş kimliği ya da iş klasörü yolu -> iş klasörü."""
        if JOB_ID_RE.match(str(ref)):
            return store.job_dir(str(ref))
        q = Path(os.path.realpath(str(ref)))
        root = Path(os.path.realpath(store.root))
        if q.parent == root and JOB_ID_RE.match(q.name):
            return store.job_dir(q.name)
        d = sb.resolve(ref, must_exist=True, kind="dir")
        if not (d / "job.json").is_file():
            raise PmMcpError(f"İş klasörü değil (job.json yok): {d}", code="not_found")
        return d

    def _gui_request(req: dict, timeout: float) -> tuple[int, dict]:
        import uuid
        aktif = cfg.state_dir / "gui" / "aktif.json"
        try:
            info = json.loads(aktif.read_text(encoding="utf-8"))
            pid, kanal = int(info["pid"]), Path(info["kanal"])
        except Exception:  # noqa: BLE001
            raise PmMcpError("MCP ile açılmış bir polyMesher arayüzü yok. Önce open_gui çağırın.", code="not_found") from None
        if not procutil.pid_alive(pid):
            raise PmMcpError(f"polyMesher arayüzü (pid {pid}) kapanmış. open_gui ile yeniden açın.", code="not_found")
        rid = uuid.uuid4().hex
        yanit = kanal / "yanit.json"
        try:
            yanit.unlink()
        except FileNotFoundError:
            pass
        tmp = kanal / "istek.json.tmp"
        tmp.write_text(json.dumps({"id": rid, **req}), encoding="utf-8")
        os.replace(tmp, kanal / "istek.json")
        deadline = time.monotonic() + max(1.0, timeout)
        while time.monotonic() < deadline:
            try:
                r = json.loads(yanit.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                time.sleep(0.2)
                continue
            if r.get("id") != rid:
                time.sleep(0.2)
                continue
            if not r.get("ok"):
                raise PmMcpError(f"Arayüz komutu başarısız: {r.get('error')}", code="invalid")
            return pid, (r.get("result") or {})
        raise PmMcpError("Arayüz zamanında yanıt vermedi (meşgul olabilir: içe aktarma / ağ üretimi). Biraz sonra tekrar deneyin.",
                         code="io_error")

    @tool("gui_command", destructive=False, idempotent=False)
    def gui_command(action: str = "status",
                    task: Optional[Literal["import", "zones", "periodic", "local", "surface", "layers", "volume"]] = None,
                    cfg_path: Optional[str] = None, target: Optional[str] = None, path: Optional[str] = None,
                    wait_sec: float = 0.0, lines: int = 30, timeout_sec: float = 10.0) -> dict[str, Any]:
        action = (action or "status").strip()
        if not re.fullmatch(r"[a-z_]{2,40}", action):
            raise PmMcpError(f"Geçersiz eylem adı: {action!r}", code="invalid")
        if action == "select_task" and not task:
            raise PmMcpError("select_task için 'task' gerekli (import, zones, periodic, local, surface, layers, volume).",
                             code="invalid")
        req: dict[str, Any] = {"action": "status" if action == "wait" else action, "task": task,
                               "lines": max(1, min(int(lines), 200))}
        if action == "load_cfg":
            if not (cfg_path or path):
                raise PmMcpError("load_cfg için 'cfg_path' gerekli.", code="invalid")
            req["cfg_path"] = str(sb.resolve(cfg_path or path, must_exist=True, kind="file"))
        elif action == "load_project":
            if not path:
                raise PmMcpError("load_project için 'path' (proje .json) gerekli.", code="invalid")
            req["path"] = str(sb.resolve(path, must_exist=True, kind="file"))
        if action == "set_debug" and (target or "").strip().lower() not in ("off", "on", "full"):
            raise PmMcpError("set_debug için target 'off', 'on' ya da 'full' olmalı.", code="invalid")
        if action == "click" and not target:
            raise PmMcpError("click için 'target' gerekli (düğme yazısı ya da eylem anahtarı; list_controls ile bakın).",
                             code="invalid")
        if target:
            req["target"] = str(target)[:200]
        budget = cfg.sync_budget_sec
        t0 = time.monotonic()
        pid, res = _gui_request(req, min(float(timeout_sec), budget))
        waited = 0.0
        wait = float(wait_sec) if action != "wait" else max(float(wait_sec), 1.0)
        if wait > 0:
            # arayüz boşalana (iş bitene) kadar bekle; sunucunun eşzamanlı bütçesini aşma
            limit = min(wait, max(1.0, cfg.max_wait_sec - (time.monotonic() - t0) - 2))
            end = time.monotonic() + limit
            time.sleep(0.5)
            while time.monotonic() < end:
                _, res = _gui_request({"action": "status", "lines": req["lines"]}, 5.0)
                if not res.get("busy"):
                    break
                time.sleep(1.0)
            waited = round(time.monotonic() - t0, 1)
        out = {"pid": pid, "action": action, "task": task, "waited_s": waited, **res}
        if res.get("busy"):
            out["hint_tr"] = ("Arayüzde iş sürüyor: gui_command(action='wait', wait_sec=45) ile beklemeyi sürdürün; bitince "
                              "son koşunun log_path ve workdir değerleriyle get_mesh_result(log_path=..., case_dir=...) çağırın.")
        else:
            runs = res.get("runs") or []
            if runs and runs[-1].get("ended"):
                r = runs[-1]
                out["hint_tr"] = (f"Son koşu bitti ({r.get('label')}: {r.get('result_line') or 'RESULT yok'}). Ayrıntı için "
                                  f"get_mesh_result(log_path='{r.get('log_path')}', case_dir='{r.get('workdir')}').")
        return clip(out)

    # ============================================================================================ debug raporu
    def _live_dirs() -> list:
        """Açık (ya da yakın zamanda kapanmış) arayüzlerin çalışma klasörleri: kullanıcının kendi arayüzünde açtığı
        klasördeki debug raporları sandbox köklerinin dışında olsa da okunabilir (yalnız okuma)."""
        out = []
        for ss in canli.sessions(include_closed=True)[:20]:
            with contextlib.suppress(Exception):
                snap = canli.snapshot(Path(ss["klasor"]))
                wd = ((snap.get("ayarlar") or {}).get("workdir")) or ""
                if wd:
                    out.append(Path(os.path.realpath(wd)))
                for k in ("log", "json"):
                    v = (snap.get("debug_raporu") or {}).get(k)
                    if v:
                        out.append(Path(os.path.realpath(v)).parent)
        return out

    def _readable(p: str, kind: str) -> Path:
        try:
            return sb.resolve(p, must_exist=True, kind=kind)
        except PmMcpError as exc:
            if exc.code not in ("path_denied",):
                raise
            q = Path(os.path.realpath(str(p)))
            for d in _live_dirs():
                if q == d or d in q.parents:
                    if not q.exists():
                        raise PmMcpError(f"Bulunamadı: {q}", code="not_found") from None
                    return q
            raise

    def _debug_json(job_id: Optional[str], case_dir: Optional[str], path: Optional[str]) -> Path:
        if sum(x is not None and x != "" for x in (job_id, case_dir, path)) != 1:
            raise PmMcpError("Tam olarak birini verin: job_id, case_dir ya da path.", code="invalid")
        if path:
            p = _readable(path, "file")
            if p.suffix.lower() == ".log":
                p = p.with_suffix(".json")
            if p.suffix.lower() != ".json" or not p.is_file():
                raise PmMcpError(f"Debug raporu (.json) bulunamadı: {p}", code="not_found")
            return p
        if job_id:
            rec = store.get(job_id)
            cands: list = []
            with contextlib.suppress(OSError):
                with open(rec.log_path, encoding="utf-8", errors="replace") as f:
                    head = [ln for _, ln in zip(range(4000), f)]
                a = debugreport.announced_paths(head)
                if a:
                    jp = Path(a["json"])
                    cands.append(jp if jp.is_absolute() else Path(rec.cwd) / jp)
            for key in ("foam_case",):
                v = (rec.outputs or {}).get(key)
                if v:
                    cands.append(Path(v) / "polyMesher_debug.json")
            for c in cands:
                if c.is_file():
                    return c
            found = debugreport.find_in_dir(Path(rec.cwd), max_depth=2)
            if found:
                return found[0]
            dbg = (rec.inputs or {}).get("debug")
            raise PmMcpError(f"Bu işin debug raporu yok (debug={dbg or 'off'}). start_mesh_job(..., debug='full', auto_tune=false) "
                             "ile yeniden koşun.", code="not_found")
        d = _readable(case_dir, "dir")
        found = debugreport.find_in_dir(d)
        if not found:
            raise PmMcpError(f"{d} altında polyMesher_debug*.json yok. Debug raporu açık bir koşu gerekir "
                             "(cfg 'debug full', arayüzde 'Debug raporu', ya da start_mesh_job(debug='full')).", code="not_found")
        return found[0]

    @tool("read_debug_report", ro=True, idempotent=True)
    def read_debug_report(job_id: Optional[str] = None, case_dir: Optional[str] = None, path: Optional[str] = None,
                          section: Literal["summary", "stages", "errors", "warnings", "tags", "timers", "log", "cfg",
                                           "raw_json"] = "summary",
                          stage: Optional[str] = None, tag: Optional[str] = None, grep: Optional[str] = None,
                          lines: int = 200, start_line: Optional[int] = None) -> dict[str, Any]:
        jp = _debug_json(job_id, case_dir, path)
        d = debugreport.load(jp)
        out = debugreport.read_section(d, section, stage=stage, tag=tag, grep=grep, lines=lines, start_line=start_line)
        out = dict(out)
        out.setdefault("json", str(jp))
        out["rapor_yasi"] = debugreport.describe_age(jp)
        return clip(out)

    @tool("diagnose_debug", ro=True, idempotent=True)
    def diagnose_debug(job_id: Optional[str] = None, case_dir: Optional[str] = None,
                       path: Optional[str] = None) -> dict[str, Any]:
        jp = _debug_json(job_id, case_dir, path)
        with _quiet():
            out = debugreport.diagnose(debugreport.load(jp))
        out["rapor_yasi"] = debugreport.describe_age(jp)
        return clip(out)

    # ============================================================================================ canlı arayüz
    def _live_pick(pid: Optional[int]) -> dict:
        try:
            return canli.pick(pid)
        except LookupError as exc:
            raise PmMcpError(str(exc), code="not_found") from None

    @tool("gui_sessions", ro=True, idempotent=True)
    def gui_sessions(include_closed: bool = False) -> dict[str, Any]:
        ss = canli.sessions(include_closed=include_closed)
        return clip({"root": str(canli.default_root()), "sessions": ss, "count": len(ss),
                     "hint_tr": ("gui_snapshot(pid=...) anlık durumu, gui_watch(pid=..., since_seq=...) yeni değişiklikleri verir."
                                 if ss else "Açık arayüz yok: kullanıcı polyMesher arayüzünü açmalı ya da open_gui çağırın "
                                            "(yayın PM_GUI_CANLI=0 ile kapatılmış olabilir).")})

    @tool("gui_snapshot", ro=True, idempotent=True)
    def gui_snapshot(pid: Optional[int] = None, include_cfg: bool = True, console_lines: int = 40) -> dict[str, Any]:
        s = _live_pick(pid)
        try:
            snap = canli.snapshot(Path(s["klasor"]))
        except LookupError as exc:
            raise PmMcpError(str(exc), code="not_found") from None
        if not include_cfg:
            snap.pop("cfg_onizleme", None)
        snap["konsol_son"] = canli.console_tail(Path(s["klasor"]), max(0, min(int(console_lines), 400)))
        snap["canli"] = s.get("canli")
        snap["hint_tr"] = f"Bundan sonraki değişiklikler için gui_watch(pid={s['pid']}, since_seq={snap.get('seq', 0)})."
        return clip(snap)

    @tool("gui_watch", ro=True, idempotent=True)
    def gui_watch(pid: Optional[int] = None, since_seq: int = 0, wait_sec: float = 20.0,
                  types: Optional[List[Literal["oturum_basladi", "ayar", "gorev", "gorev_durumu", "is_basladi", "is_bitti",
                                               "proje", "geometri", "secim", "konsol", "hata", "oturum_kapandi"]]] = None,
                  max_events: int = 100) -> dict[str, Any]:
        s = _live_pick(pid)
        wait = max(0.0, min(float(wait_sec), cfg.max_wait_sec, cfg.sync_budget_sec))
        evs, last = canli.wait_events(Path(s["klasor"]), int(since_seq), wait, list(types) if types else None,
                                      max(1, min(int(max_events), 500)))
        alive = canli._pid_alive(int(s["pid"]))
        closed = any(e.get("tur") == "oturum_kapandi" for e in evs) or not alive
        return clip({"pid": s["pid"], "events": evs, "count": len(evs), "next_seq": last,
                     "ozet": [canli.describe(e) for e in evs][-60:], "gui_open": not closed,
                     "hint_tr": ("Arayüz kapandı." if closed else
                                 f"İzlemeyi sürdürmek için gui_watch(pid={s['pid']}, since_seq={last}, wait_sec=...)."
                                 + (" Bir iş bitti: debug raporu varsa diagnose_debug(path=...)." if any(
                                     e.get("tur") == "is_bitti" for e in evs) else ""))})

    # ============================================================================================ kaynaklar
    def _res(fn):
        @functools.wraps(fn)
        def inner(*a, **k):
            try:
                with _quiet():
                    return fn(*a, **k)
            except PmMcpError as exc:
                raise ResourceError(exc.message_tr) from None
        return inner

    @server.resource("polymesher://docs/index", name="docs_index", mime_type="text/markdown",
                     description="polyMesher belge dizini (ad, tür, başlık, URI).")
    @_res
    def res_docs_index() -> str:
        rows = ["# polyMesher belgeleri", ""]
        for d in knowledge.list_docs(cfg.mesher_dir):
            rows.append(f"- `{d['name']}` ({d['kind']}): {d.get('title', '')} — polymesher://docs/{d['uri_name']}")
        return "\n".join(rows) + "\n"

    @server.resource("polymesher://docs/{name}", name="doc", mime_type="text/markdown",
                     description="Bir belge; ad içindeki '/' yerine '--' yazılır (ör. v33.2--DEGISIKLIK_f1).")
    @_res
    def res_doc(name: str) -> str:
        return knowledge.read_doc(cfg.mesher_dir, name.replace("--", "/"), max_chars=400_000)["text"]

    @server.resource("polymesher://release-notes/latest", name="release_notes_latest", mime_type="text/plain",
                     description="En son polyMesher sürüm notları.")
    @_res
    def res_notes_latest() -> str:
        return knowledge.release_notes(cfg.mesher_dir, "latest")

    @server.resource("polymesher://release-notes/{version}", name="release_notes", mime_type="text/plain",
                     description="Belirli sürümün notları (ör. v33.2).")
    @_res
    def res_notes(version: str) -> str:
        return knowledge.release_notes(cfg.mesher_dir, version)

    @server.resource("polymesher://cfg-keys", name="cfg_keys", mime_type="application/json",
                     description="Tam cfg anahtar kataloğu (JSON).")
    @_res
    def res_cfg_keys() -> str:
        return json.dumps(app.catalog(), ensure_ascii=False)

    @server.resource("polymesher://log-format", name="log_format", mime_type="text/markdown",
                     description="polyMesher log biçimi: aşamalar, etiketler, RESULT satırları.")
    @_res
    def res_log_format() -> str:
        bl = pmlib.pmgui("bl_log")
        rows = ["# polyMesher log biçimi", "", "Aşama satırları: `[STAGE] ADI begin|end <sn>s k=v...|skip <neden>|fail <neden>`", "",
                "## Aşamalar (sıra)", ""]
        for n, tr in bl.STAGES:
            rows.append(f"- **{n}** ({tr}): {bl.STAGE_HELP.get(n, '')}")
        rows += ["", "## Makine etiketleri", "", ", ".join(f"`{t.strip()}`" for t in bl.TAG_PREFIXES), "",
                 "## Sonuç satırları (`RESULT:`)", "",
                 "- `RESULT: mesh valid, all quality limits met  (17.1s)` -> verdict=valid",
                 "- `RESULT: mesh valid, some cells exceed the quality limits` -> valid_limits_exceeded",
                 "- `RESULT: MESH INVALID ...` -> invalid",
                 "- `RESULT: surface mesh generated` -> surface_only",
                 "- `error: ...` satırı ve RESULT yok -> failed", "",
                 "## Kalite ihlali satırları", "",
                 "- `non-orthogonality max 84.16 avg 6.89  (> 70: 52 faces)`",
                 "- `skewness max 3.731 (> 4.0: 0 faces)`",
                 "- `faces above 70 deg: 52, above skewness 4.0: 0; cells below the limits: 66`"]
        return "\n".join(rows) + "\n"

    @server.resource("polymesher://quality-metrics", name="quality_metrics", mime_type="application/json",
                     description="Kalite ölçütleri kataloğu (check_mesh_quality metrics değerleri).")
    @_res
    def res_quality_metrics() -> str:
        q = pmlib.pmgui("quality")
        return json.dumps({"default_metrics": list(q.DEFAULT_METRICS),
                           "metrics": [m.describe() for m in q.list_metrics()]}, ensure_ascii=False, default=str)

    @server.resource("polymesher://jobs/{job_id}/log", name="job_log", mime_type="text/plain",
                     description="Bir işin logunun son 400 satırı.")
    @_res
    def res_job_log(job_id: str) -> str:
        rows, first, total = store.read_log(job_id, tail=400)
        head = f"# {job_id}: satır {first}-{first + len(rows) - 1} / {total}\n" if rows else f"# {job_id}: log boş\n"
        return head + "\n".join(rows) + "\n"

    # ============================================================================================ istemler
    @server.prompt(name="diagnose_failed_mesh",
                   description="Başarısız/geçersiz ağ işinin nedenini bulur ve en çok 3 cfg değişikliği önerir.")
    def diagnose_failed_mesh(job_id: str) -> str:
        return diagnose_failed_mesh_text(job_id)

    @server.prompt(name="improve_mesh_quality",
                   description="Kalite ihlallerini ve en kötü ölçütleri okuyup cfg iyileştirmeleri önerir.")
    def improve_mesh_quality(job_id: str, target: str = "") -> str:
        return improve_mesh_quality_text(job_id, target)

    @server.prompt(name="plan_from_debug",
                   description="Tam debug raporundan kök nedeni bulur ve sıralı çözüm planı hazırlar.")
    def plan_from_debug(source: str) -> str:
        return plan_from_debug_text(source)

    @server.prompt(name="new_case_from_step",
                   description="STEP dosyasından yeni vaka kurar: inceleme, yamalar, cfg, yüzey ön kontrolü, hacim ağı.")
    def new_case_from_step(step_path: str) -> str:
        return new_case_from_step_text(step_path)

    return server
