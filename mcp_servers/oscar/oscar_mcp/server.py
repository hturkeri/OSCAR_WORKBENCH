"""MCP sunucu yüzeyi: araçlar, kaynaklar, istemler.

Kurallar (polyMesher MCP ile aynı):
  * Yalnız bu dosya `mcp`'yi içe aktarır. Alt katmanlar düz dict döndürür ve `OscarMcpError` fırlatır.
  * stdout'a ASLA yazılmaz (JSON-RPC). Her araç çağrısı state_dir/trace.jsonl'e (süre, hata) yazılır.
  * Uzun işler ayrık detjob işidir (start_* -> wait_job döngüsü).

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
import subprocess
import sys
import threading
import time
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import anyio
import anyio.to_thread
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations

from . import __version__, cases, foam, jobs, modelref
from .config import ServerConfig
from .errors import OscarMcpError
from .prompts_tr import DIAGNOSE_PROMPT, INSTRUCTIONS_TR, NEW_FGM_CASE_PROMPT, TOOL_DESC
from .sandbox import Sandbox

log = logging.getLogger("oscar_mcp.server")
MAX_RESPONSE_CHARS = 55_000
WAIT_POLL_SEC = 1.0
PROGRESS_EVERY_SEC = 10.0
_trace_lock = threading.Lock()


# ============================================================================================ yardımcılar
def _json_len(o: Any) -> int:
    return len(json.dumps(o, ensure_ascii=False, default=str))


def _shrink(o: Any, list_cap: int, str_cap: int) -> Any:
    if isinstance(o, str):
        return o if len(o) <= str_cap else o[:str_cap] + "…"
    if isinstance(o, (list, tuple)):
        lst = list(o)
        return [_shrink(x, list_cap, str_cap) for x in (lst[-list_cap:] if len(lst) > list_cap else lst)]
    if isinstance(o, dict):
        return {k: _shrink(v, list_cap, str_cap) for k, v in list(o.items())[:max(list_cap, 60)]}
    return o


def clip(obj: Any, max_chars: int = MAX_RESPONSE_CHARS) -> Any:
    obj = json.loads(json.dumps(obj, ensure_ascii=False, default=str))
    if _json_len(obj) <= max_chars:
        return obj
    for lc, sc in ((200, 4000), (100, 2000), (50, 1000), (25, 500), (10, 250), (5, 120)):
        cut = _shrink(obj, lc, sc)
        if isinstance(cut, dict):
            cut["truncated"] = True
        else:
            cut = {"result": cut, "truncated": True}
        if _json_len(cut) <= max_chars:
            return cut
    return {"truncated": True, "error_tr": "Yanıt çok büyük; daha dar bir istek (section, lines, fields) deneyin."}


def _trace(cfg: ServerConfig, rec: dict) -> None:
    try:
        with _trace_lock:
            cfg.state_dir.mkdir(parents=True, exist_ok=True)
            p = cfg.trace_log
            if p.is_file() and p.stat().st_size > 20 << 20:
                os.replace(p, p.with_suffix(".jsonl.1"))
            with open(p, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
    except OSError:
        pass


def _args_summary(kw: dict) -> dict:
    out = {}
    for k, v in kw.items():
        if k == "ctx":
            continue
        s = json.dumps(v, ensure_ascii=False, default=str)
        out[k] = s if len(s) <= 300 else s[:300] + "…"
    return out


def _guarded(cfg: ServerConfig, fn):
    name = fn.__name__

    def _convert(exc: BaseException):
        if isinstance(exc, ToolError):
            return exc
        if isinstance(exc, OscarMcpError):
            return ToolError(exc.message_tr)
        log.exception("Araç '%s' beklenmeyen hata verdi", name)
        return ToolError(f"'{name}' çalışırken beklenmeyen bir iç hata oluştu ({type(exc).__name__}: {exc}). "
                         "Ayrıntı state_dir/server.log ve trace.jsonl içinde.")

    def _rec(t0, kw, err=None, code=None):
        _trace(cfg, {"ts": datetime.now().astimezone().isoformat(timespec="milliseconds"), "tool": name,
                     "args": _args_summary(kw), "ms": round((time.monotonic() - t0) * 1000, 1),
                     "ok": err is None, "error": err, "code": code})

    if inspect.iscoroutinefunction(fn):
        @functools.wraps(fn)
        async def aw(*a, **k):
            t0 = time.monotonic()
            try:
                r = await fn(*a, **k)
            except Exception as exc:  # noqa: BLE001
                _rec(t0, k, str(exc)[:500], getattr(exc, "code", type(exc).__name__))
                raise _convert(exc) from None
            _rec(t0, k)
            return r
        return aw

    @functools.wraps(fn)
    def w(*a, **k):
        t0 = time.monotonic()
        try:
            r = fn(*a, **k)
        except Exception as exc:  # noqa: BLE001
            _rec(t0, k, str(exc)[:500], getattr(exc, "code", type(exc).__name__))
            raise _convert(exc) from None
        _rec(t0, k)
        return r
    return w


DOC_GLOBS = ("README.md", "VALIDATION.md", "PERIODIC_VALIDATION.md", "GUI/README_TR.md", "fgm/openfoam/*.md",
             "fgm/openfoam/*.txt", "../../docs/CANLI_IZLEME_PLAN.md")


# ============================================================================================ sunucu
def build_server(cfg: ServerConfig) -> MCPServer:
    sb = Sandbox(cfg)
    server = MCPServer(name="oscar", title="OSCAR (MiHAD çözücü) MCP", version=__version__,
                       instructions=INSTRUCTIONS_TR)

    def tool(name: str, *, ro: bool = False, destructive: Optional[bool] = None, idempotent: Optional[bool] = None):
        ann = ToolAnnotations(readOnlyHint=ro, destructiveHint=destructive if not ro else None,
                              idempotentHint=idempotent, openWorldHint=False, title=name)

        def deco(fn):
            server.tool(name=name, description=TOOL_DESC[name], annotations=ann)(_guarded(cfg, fn))
            return fn
        return deco

    def case_r(p: str, *, write: bool = False, must_exist: bool = True) -> Path:
        return sb.resolve(p, must_exist=must_exist, write=write, kind="dir")

    def start_job(case: Path, steps, kind, title, meta=None, env=None, solver=None) -> dict:
        r = jobs.start(cfg, sb, case, steps, kind=kind, title=title, meta=meta, env_extra=env, solver=solver)
        r["sonraki_tr"] = "wait_job(job_id) ile bitene kadar bekleyin (finished=true)."
        return r

    # ------------------------------------------------------------------------------------- bilgi
    @tool("server_info", ro=True, idempotent=True)
    def server_info(refresh: bool = False) -> Dict[str, Any]:
        warns = list(cfg.warnings_tr)
        inst = None
        try:
            inst = foam.installation(cfg, required=False, refresh=refresh)
        except OscarMcpError as exc:
            warns.append(exc.message_tr)
        if inst is None:
            warns.append("OSCAR/OpenFOAM çalışma zamanı bulunamadı: hesaplama ve ağ dönüştürme çalışmaz "
                         "(--foam-root / OSCAR_MCP_FOAM_ROOT).")
        try:
            from importlib.metadata import version as _v
            mcp_v = _v("mcp")
        except Exception:  # noqa: BLE001
            mcp_v = None
        try:
            import numpy
            np_v = numpy.__version__
        except ImportError:
            np_v = None
            warns.append("numpy kurulu değil: FGM tablo ve alan istatistikleri çalışmaz.")
        fgm_py = None
        try:
            fl = foam.core(cfg, "fgmlink")
            eng = fl.engine_dir(None)
            fgm_py = {"motor": str(eng), "gecerli": fl.valid_engine(eng), "python": cfg.fgm_python or "(otomatik, "
                      "ilk FGM işinde aranır)"}
        except OscarMcpError as exc:
            warns.append(exc.message_tr)
        return {"server_version": __version__, "mcp_version": mcp_v, "python": sys.version.split()[0],
                "platform": platform.platform(), "numpy": np_v, "repo_root": str(cfg.repo_root),
                "gui_dir": str(cfg.gui_dir), "work_dir": str(cfg.work_dir), "state_dir": str(cfg.state_dir),
                "trace_log": str(cfg.trace_log), "roots": sb.describe(), "max_wait_sec": cfg.max_wait_sec,
                "runtime": foam.describe_installation(inst), "runtime_candidates": [str(p) for p in
                                                                                    foam.candidate_roots(cfg)][:12],
                "fgm_engine": fgm_py, "debug_levels": ["off", "on", "full"], "warnings_tr": warns}

    @tool("list_models", ro=True, idempotent=True)
    def list_models(section: Optional[str] = None) -> Dict[str, Any]:
        M = foam.core(cfg, "model")
        mats = foam.core(cfg, "materials")
        r = modelref.reference(M, section, getattr(mats, "FLUIDS", None))
        if section and not r["bolumler"]:
            raise OscarMcpError(f"Bölüm yok: {section}. Bölümler: {list(modelref.SECTIONS)}", code="bad_arg")
        r["debug_kipleri"] = {"off": "kapalı", "on": "fieldMinMax (yerli), FOAM_SIGFPE/FOAM_ABORT yığın izi, "
                                                    "solverInfo, Courant; koşu sonunda OSCAR_debug.md",
                              "full": "on + FOAM_SETNAN, FGMThermo debug, ara sonuç halkası"}
        return clip(r)

    @tool("list_cases", ro=True, idempotent=True)
    def list_cases(include_examples: bool = True, limit: int = 60) -> Dict[str, Any]:
        roots = [("calisma", cfg.work_dir)]
        if include_examples:
            roots += [("oscar_egitim", cfg.oscar_dir / "fgm" / "openfoam" / "tutorials"),
                      ("oscar_ornek", cfg.oscar_dir / "fgm" / "examples"), ("ornekler", cfg.repo_root / "ornekler")]
        for r in cfg.roots:
            if r.name.startswith("extra"):
                roots.append((r.name, r.path))
        out = []
        dj = foam.core(cfg, "detjob")
        for label, root in roots:
            if not root.is_dir():
                continue
            for cd in sorted(root.rglob("controlDict")):
                if len(out) >= limit:
                    break
                if cd.parent.name != "system" or "processor" in str(cd):
                    continue
                case = cd.parent.parent
                e = {"kaynak": label, "case_dir": str(case), "proje": (case / "foamstudio.json").is_file(),
                     "ag": (case / "constant" / "polyMesh" / "boundary").is_file(),
                     "yazilabilir": sb.writable(case)}
                try:
                    lt = cases.list_times(case)["zamanlar"]
                    e["son_zaman"] = lt[-1] if lt else None
                    info = dj.latest(case)
                    if info is not None:
                        e["son_is"] = {"job_id": info.job_id, "durum": info.state, "baslik": info.title}
                except Exception:  # noqa: BLE001
                    pass
                out.append(e)
        return clip({"vakalar": out, "not_tr": "Yazılamayan örnekleri copy_case ile çalışma klasörüne kopyalayın."})

    # ------------------------------------------------------------------------------------- vaka
    @tool("open_case", ro=True, idempotent=True)
    def open_case(case_dir: str) -> Dict[str, Any]:
        case = case_r(case_dir)
        s = cases.summary(cfg, case)
        dj = foam.core(cfg, "detjob")
        info = dj.latest(case)
        if info is not None:
            s["son_is"] = jobs.status(cfg, info, with_progress=info.active())
        rep = case / "OSCAR_debug.json"
        if rep.is_file():
            try:
                r = json.loads(rep.read_text(encoding="utf-8"))
                s["son_debug_raporu"] = {"uretildi": r.get("uretildi"), "durum": r.get("durum"), "ozet": r.get("ozet")}
            except (OSError, ValueError):
                pass
        return clip(s)

    @tool("create_case", destructive=False)
    def create_case(case_dir: str, title: str = "", template_case: Optional[str] = None,
                    mesh_dir: Optional[str] = None) -> Dict[str, Any]:
        case = case_r(case_dir, write=True, must_exist=False)
        tpl = case_r(template_case) if template_case else None
        md = sb.resolve(mesh_dir, must_exist=True, kind="dir") if mesh_dir else None
        return clip(cases.create_case(cfg, case, title=title, template=tpl, mesh_dir=md))

    @tool("copy_case", destructive=False)
    def copy_case(source_case: str, target_dir: str, with_results: bool = False) -> Dict[str, Any]:
        src = case_r(source_case)
        dst = case_r(target_dir, write=True, must_exist=False)
        return cases.copy_case(src, dst, with_results=with_results)

    @tool("import_mesh", destructive=True)
    def import_mesh(case_dir: str, source: str, kind: str = "openfoam", scale: Optional[float] = None,
                    thickness: Optional[float] = None, renumber: bool = True) -> Dict[str, Any]:
        case = case_r(case_dir, write=True, must_exist=False)
        src = sb.resolve(source, must_exist=True)
        if not (case / "foamstudio.json").is_file():
            case.mkdir(parents=True, exist_ok=True)
            cases.save(foam.core(cfg, "model").CaseModel(title=case.name), case)
        steps, meta = cases.mesh_import_steps(cfg, case, src, kind, scale, thickness, renumber)
        out = {"meta": {k: v for k, v in meta.items() if k != "fluent_types"}}
        if meta.get("copied"):
            m, w, info = cases.load(cfg, case)
            out["sinirlar"] = cases.sync_mesh(cfg, m, case, info)
            cases.save(m, case)
        out.update(start_job(case, steps, "mesh", f"Ağ içe aktarma ({kind}) - {case.name}",
                             meta={"fluent_types": meta.get("fluent_types") or {}}))
        return clip(out)

    # ------------------------------------------------------------------------------------- kurulum
    @tool("read_setup", ro=True, idempotent=True)
    def read_setup(case_dir: str, section: Optional[str] = None) -> Dict[str, Any]:
        case = case_r(case_dir)
        m, w, info = cases.load(cfg, case)
        try:
            data = modelref.get_section(m, section)
        except (modelref.EditError, AttributeError, KeyError, IndexError) as exc:
            raise OscarMcpError(f"Bölüm okunamadı: {section} ({exc})", code="bad_arg") from exc
        return clip({"section": section or "(tümü)", "kurulum": data, "turetilmis": cases.derived(w),
                     "proje_dosyasi": (case / "foamstudio.json").is_file()})

    @tool("edit_setup", destructive=False)
    def edit_setup(case_dir: str, changes: Optional[Dict[str, Any]] = None,
                   ops: Optional[List[Dict[str, Any]]] = None, dry_run: bool = False,
                   force: bool = False) -> Dict[str, Any]:
        case = case_r(case_dir, write=not dry_run)
        allops = [{"op": "set", "path": k, "value": v} for k, v in (changes or {}).items()] + list(ops or [])
        if not allops:
            raise OscarMcpError("changes ya da ops verin.", code="bad_arg")
        return clip(cases.edit(cfg, case, allops, dry_run=dry_run, force=force))

    @tool("apply_recommended_controls", destructive=False, idempotent=True)
    def apply_recommended_controls(case_dir: str) -> Dict[str, Any]:
        return cases.apply_recommended(cfg, case_r(case_dir, write=True))

    @tool("check_case", ro=True, idempotent=True)
    def check_case(case_dir: str) -> Dict[str, Any]:
        return clip(cases.check(cfg, case_r(case_dir)))

    @tool("preview_files", ro=True, idempotent=True)
    def preview_files(case_dir: str, files: Optional[List[str]] = None) -> Dict[str, Any]:
        return clip(cases.preview(cfg, case_r(case_dir), files))

    @tool("write_case", destructive=False)
    def write_case(case_dir: str, allow_unmanaged: bool = False) -> Dict[str, Any]:
        return clip(cases.write_case(cfg, case_r(case_dir, write=True), allow_unmanaged=allow_unmanaged))

    @tool("initialize", destructive=True)
    def initialize(case_dir: str, discard_results: bool = False) -> Dict[str, Any]:
        case = case_r(case_dir, write=True)
        r = cases.initialize(cfg, case, discard_results=discard_results)
        if r["adimlar"]:
            r.update(start_job(case, r["adimlar"], "init", f"Hibrit başlatma - {case.name}"))
        return r

    @tool("patch_region", destructive=True)
    def patch_region(case_dir: str, field: str, value: Any, shape: str = "sphere",
                     centre: Optional[List[float]] = None, radius: Optional[float] = None,
                     min: Optional[List[float]] = None, max: Optional[List[float]] = None,  # noqa: A002
                     p1: Optional[List[float]] = None, p2: Optional[List[float]] = None) -> Dict[str, Any]:
        case = case_r(case_dir, write=True)
        reg = {"field": field, "value": value, "shape": shape}
        for k, v in (("centre", centre), ("radius", radius), ("min", min), ("max", max), ("p1", p1), ("p2", p2)):
            if v is not None:
                reg[k] = v
        steps = cases.patch_region(cfg, case, reg)
        return start_job(case, steps, "patch", f"Patch {field} - {case.name}")

    # ------------------------------------------------------------------------------------- FGM
    @tool("fgm_status", ro=True, idempotent=True)
    def fgm_status(case_dir: str) -> Dict[str, Any]:
        return clip(cases.fgm_status(cfg, case_r(case_dir)))

    @tool("fgm_table_job", destructive=False)
    def fgm_table_job(case_dir: str, kind: str = "both") -> Dict[str, Any]:
        case = case_r(case_dir, write=True)
        r = cases.fgm_steps(cfg, case, kind)
        stamp = next((s.get("post", {}).get("stamp") for s in r["adimlar"] if s.get("post")), None)
        out = start_job(case, r["adimlar"], "fgm", f"FGM {kind} - {case.name}", meta={"stamp": stamp})
        out.update({"python": r["python"], "motor": r["motor"], "cantera": r["cantera"]})
        return out

    # ------------------------------------------------------------------------------------- hesaplama
    @tool("start_solver_job", destructive=False)
    def start_solver_job(case_dir: str, iterations: Optional[int] = None, time_steps: Optional[int] = None,
                         cores: Optional[int] = None, debug: Optional[str] = None,
                         initialize_if_needed: bool = True, reconstruct: bool = False) -> Dict[str, Any]:
        case = case_r(case_dir, write=True)
        plan = cases.calculate_plan(cfg, case, iterations=iterations, time_steps=time_steps, cores=cores,
                                    debug=debug, initialize_if_needed=initialize_if_needed, reconstruct=reconstruct)
        out = start_job(case, plan["steps"], "solver", f"{plan['solver']} - {case.name}", meta=plan["meta"],
                        env=plan["env"], solver=plan["solver"])
        out.update({"cozucu": plan["solver"], "notlar": plan["notes"], "debug_kipi": plan["meta"]["debug_level"],
                    "hedef_iterasyon": plan["meta"]["run_target"], "bitis_zamani": plan["meta"]["end_time"]})
        return out

    @tool("run_utility", destructive=True)
    def run_utility(case_dir: str, app: str, args: Optional[List[str]] = None) -> Dict[str, Any]:
        if app not in cases.UTILITY_WHITELIST:
            raise OscarMcpError(f"İzin verilmeyen uygulama: {app}. İzinliler: {list(cases.UTILITY_WHITELIST)}",
                                code="bad_arg")
        case = case_r(case_dir, write=True)
        a = [str(x) for x in (args or [])]
        if any(x in ("-case",) for x in a):
            raise OscarMcpError("-case sunucu tarafından eklenir.", code="bad_arg")
        return start_job(case, [(app, a, f"log.{app}")], "utility", f"{app} - {case.name}")

    # ------------------------------------------------------------------------------------- işler
    def _job_view(info, with_progress=True) -> dict:
        st = jobs.status(cfg, info, with_progress=with_progress)
        if st["finished"]:
            done = jobs.collect(cfg, info) or jobs.collected_info(info)
            if done:
                st["son_islem"] = done
        return st

    @tool("get_job", ro=True, idempotent=True)
    def get_job(job: Optional[str] = None, case_dir: Optional[str] = None) -> Dict[str, Any]:
        return clip(_job_view(jobs.resolve(cfg, sb, job, case_dir)))

    @tool("wait_job", ro=True, idempotent=True)
    async def wait_job(ctx: Context, job: Optional[str] = None, case_dir: Optional[str] = None,
                       timeout_sec: float = 45.0, include_diagnosis: bool = False) -> Dict[str, Any]:
        info = await anyio.to_thread.run_sync(lambda: jobs.resolve(cfg, sb, job, case_dir))
        dj = foam.core(cfg, "detjob")
        deadline = time.monotonic() + min(max(0.0, float(timeout_sec)), cfg.max_wait_sec)
        last = -1e9
        while True:
            info = await anyio.to_thread.run_sync(dj.get, info.job_dir)
            fin = info.state in dj.FINISHED
            now = time.monotonic()
            if fin or now >= deadline:
                break
            if now - last >= PROGRESS_EVERY_SEC:
                last = now
                pr = await anyio.to_thread.run_sync(lambda: jobs.progress(cfg, info))
                msg = f"{info.state}: {pr.get('asama')} t={pr.get('son_zaman')}"
                with contextlib.suppress(Exception):
                    await ctx.report_progress(progress=float(pr.get("son_zaman") or 0), message=msg)
            await anyio.sleep(WAIT_POLL_SEC)
        st = await anyio.to_thread.run_sync(lambda: _job_view(info))
        if not st["finished"]:
            st["sonraki_tr"] = "İş sürüyor: wait_job'u yeniden çağırın."
        elif include_diagnosis:
            dbg = foam.core(cfg, "debugreport")
            rep = await anyio.to_thread.run_sync(lambda: dbg.write_report(Path(info.anchor), info.job_dir))
            st["teshis"] = {"durum": rep["durum"], "ozet": rep["ozet"],
                            "bulgular": [{k: f[k] for k in ("oncelik", "kod", "baslik")} for f in rep["bulgular"][:8]],
                            "rapor": rep["files"]}
        return clip(st)

    @tool("tail_job_log", ro=True, idempotent=True)
    def tail_job_log(job: Optional[str] = None, case_dir: Optional[str] = None, lines: int = 60,
                     step: Optional[str] = None, grep: Optional[str] = None) -> Dict[str, Any]:
        info = jobs.resolve(cfg, sb, job, case_dir)
        return clip(jobs.tail(cfg, info, lines, step, grep))

    @tool("cancel_job", destructive=True)
    def cancel_job(job: Optional[str] = None, case_dir: Optional[str] = None, force: bool = False) -> Dict[str, Any]:
        info = jobs.resolve(cfg, sb, job, case_dir)
        sb.resolve(info.anchor, write=True, must_exist=True)
        return jobs.cancel(cfg, info, force)

    @tool("list_jobs", ro=True, idempotent=True)
    def list_jobs(case_dir: Optional[str] = None, limit: int = 20) -> Dict[str, Any]:
        return clip({"isler": jobs.list_jobs(cfg, sb, case_dir, max(1, min(int(limit), 200)))})

    # ------------------------------------------------------------------------------------- sonuçlar
    def _solver_log(case: Path, log_path: Optional[str]) -> Path:
        if log_path:
            return sb.resolve(log_path, must_exist=True, kind="file")
        m, w, _ = cases.load(cfg, case)
        cand = [case / f"log.{w.solver}"] + sorted(case.glob("log.*"), key=lambda p: -p.stat().st_mtime)
        for p in cand:
            if p.is_file() and p.name[4:] not in cases.UTILITY_WHITELIST:
                return p
        raise OscarMcpError("Solver logu bulunamadı.", code="not_found")

    @tool("get_residuals", ro=True, idempotent=True)
    def get_residuals(case_dir: str, log_path: Optional[str] = None, last_n: int = 0,
                      max_points: int = 200) -> Dict[str, Any]:
        case = case_r(case_dir)
        log_p = _solver_log(case, log_path)
        dbg = foam.core(cfg, "debugreport")
        m, w, _ = cases.load(cfg, case)
        return clip(dbg.residual_history(log_p, not w.steady, int(last_n), max(10, min(int(max_points), 2000))))

    @tool("get_reports", ro=True, idempotent=True)
    def get_reports(case_dir: str, last_n: int = 5) -> Dict[str, Any]:
        return clip(cases.reports(case_r(case_dir), max(1, min(int(last_n), 100))))

    @tool("field_stats", ro=True, idempotent=True)
    def field_stats(case_dir: str, time: Optional[str] = None, fields: Optional[List[str]] = None) -> Dict[str, Any]:
        return clip(cases.field_stats(case_r(case_dir), time, fields))

    @tool("list_times", ro=True, idempotent=True)
    def list_times(case_dir: str) -> Dict[str, Any]:
        return cases.list_times(case_r(case_dir))

    # ------------------------------------------------------------------------------------- debug
    @tool("set_debug_mode", destructive=False, idempotent=True)
    def set_debug_mode(case_dir: str, level: str = "on", snapshot_every: Optional[int] = None,
                       snapshot_keep: Optional[int] = None) -> Dict[str, Any]:
        case = case_r(case_dir, write=True)
        dm = foam.core(cfg, "debugmode")
        lv = dm.normalise(level)
        if str(level).strip().lower() not in ("off", "on", "full", "0", "1", "2", "true", "false"):
            raise OscarMcpError("level: off | on | full", code="bad_arg")
        ch = {"run.debug_level": lv}
        if snapshot_every is not None:
            ch["run.debug_snapshot_every"] = int(snapshot_every)
        if snapshot_keep is not None:
            ch["run.debug_snapshot_keep"] = int(snapshot_keep)
        r = cases.edit(cfg, case, [{"op": "set", "path": k, "value": v} for k, v in ch.items()])
        m, w, _ = cases.load(cfg, case)
        return {"debug_kipi": lv, "degisiklikler": r["degisiklikler"], "ortam": dm.env_for(lv),
                "islev_nesneleri": sorted(dm.function_objects(lv, w.field_names(), transient=not w.steady,
                                                              fgm=w.fgm, raw=str)),
                "halka": dm.snapshot_controls(lv, m.run.debug_snapshot_every, m.run.debug_snapshot_keep),
                "not_tr": "Bir sonraki start_solver_job (ya da arayüzde Calculate) uygular; koşu sonunda "
                          "OSCAR_debug.md yazılır."}

    @tool("diagnose_debug", ro=False, destructive=False)
    def diagnose_debug(case_dir: Optional[str] = None, job: Optional[str] = None,
                       log_paths: Optional[List[str]] = None, write: bool = True) -> Dict[str, Any]:
        dbg = foam.core(cfg, "debugreport")
        job_dir = None
        if job:
            info = jobs.resolve(cfg, sb, job, case_dir)
            case = Path(info.anchor)
            job_dir = info.job_dir
        elif case_dir:
            case = case_r(case_dir)
        else:
            raise OscarMcpError("case_dir ya da job verin.", code="bad_arg")
        logs = [str(sb.resolve(p, must_exist=True, kind="file")) for p in log_paths] if log_paths else None
        if write and sb.writable(case):
            rep = dbg.write_report(case, job_dir, logs)
        else:
            rep = dbg.build_report(case, job_dir, logs)
            if write:
                out = cfg.work_dir / "debug_raporlari" / case.name
                rep = dbg.write_report(case, job_dir, logs, out_dir=out)
        keep = ("schema", "durum", "ozet", "cozucu", "debug_kipi", "bulgular", "plan", "sonuc", "artiklar", "alanlar",
                "fgm", "ag", "cokme", "hatalar", "files")
        out = {k: rep.get(k) for k in keep}
        out["is"] = {k: (rep.get("is") or {}).get(k) for k in ("job_id", "durum", "cikis_kodu", "gecen_s",
                                                                "calisan_asama", "sahip")} if rep.get("is") else None
        out["hata_cevresi"] = (rep.get("hata_cevresi") or {}).get("satirlar", [])[-25:] or None
        return clip(out)

    REPORT_SECTIONS = {"summary": ("schema", "uretildi", "vaka", "durum", "ozet", "cozucu", "debug_kipi", "sonuc"),
                       "findings": ("bulgular",), "plan": ("plan",), "residuals": ("artiklar", "courant",
                                                                                     "sureklilik_son",
                                                                                     "lineer_cozucu_maxiter",
                                                                                     "sinirlama"),
                       "fields": ("alanlar", "fgm"), "errors": ("hatalar",), "warnings": ("uyarilar",),
                       "crash": ("cokme", "hata_cevresi"), "job": ("is", "loglar"), "setup": ("kurulum", "ag"),
                       "log": ("son_satirlar", "hata_cevresi")}

    @tool("read_debug_report", ro=True, idempotent=True)
    def read_debug_report(case_dir: Optional[str] = None, path: Optional[str] = None, section: str = "summary",
                          refresh: bool = False, grep: Optional[str] = None) -> Dict[str, Any]:
        if path:
            p = sb.resolve(path, must_exist=True, kind="file")
        elif case_dir:
            case = case_r(case_dir)
            p = case / "OSCAR_debug.json"
            if refresh or not p.is_file():
                dbg = foam.core(cfg, "debugreport")
                if sb.writable(case):
                    dbg.write_report(case)
                else:
                    p = Path(dbg.write_report(case, out_dir=cfg.work_dir / "debug_raporlari" / case.name)["files"][
                        "json"])
        else:
            raise OscarMcpError("case_dir ya da path verin.", code="bad_arg")
        rep = json.loads(p.read_text(encoding="utf-8"))
        if section == "raw_json":
            data = rep
        elif section in REPORT_SECTIONS:
            data = {k: rep.get(k) for k in REPORT_SECTIONS[section]}
        else:
            raise OscarMcpError(f"section: {list(REPORT_SECTIONS) + ['raw_json']}", code="bad_arg")
        if grep:
            rx = re.compile(grep, re.I)
            txt = json.dumps(data, ensure_ascii=False, default=str, indent=1).splitlines()
            data = {"eslesen_satirlar": [l for l in txt if rx.search(l)][:300]}
        return clip({"rapor": str(p), "uretildi": rep.get("uretildi"), "durum": rep.get("durum"),
                     "section": section, "veri": data})

    @tool("debug_bundle", destructive=False)
    def debug_bundle(case_dir: str, log_tail_kb: int = 512) -> Dict[str, Any]:
        case = case_r(case_dir)
        dbg = foam.core(cfg, "debugreport")
        rep = dbg.build_report(case)
        out_dir = cfg.work_dir / "debug_paketleri"
        out_dir.mkdir(parents=True, exist_ok=True)
        zp = out_dir / f"{case.name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.zip"
        kb = max(16, min(int(log_tail_kb), 8192)) * 1024
        added = []
        with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("OSCAR_debug.json", json.dumps(rep, ensure_ascii=False, indent=1, default=str))
            z.writestr("OSCAR_debug.md", dbg.to_markdown(rep))
            for rel in ("foamstudio.json",) + cases.SETUP_FILES:
                p = case / rel
                if p.is_file() and p.stat().st_size < 4 << 20:
                    z.write(p, rel)
                    added.append(rel)
            for p in sorted(list(case.glob("log.*")) + list((case / "fgm").glob("log.*"))):
                with open(p, "rb") as fh:
                    fh.seek(0, 2)
                    n = fh.tell()
                    fh.seek(max(0, n - kb))
                    z.writestr(str(p.relative_to(case)), fh.read())
                added.append(str(p.relative_to(case)))
            djd = case / ".detjob"
            if djd.is_dir():
                for jd in sorted(djd.iterdir())[-5:]:
                    for f in ("job.json", "exit.json", "runner.json", "runner.err", "log.txt", "mcp_collect.json"):
                        p = jd / f
                        if p.is_file() and p.stat().st_size < 2 << 20:
                            z.write(p, f".detjob/{jd.name}/{f}")
            inst = foam.installation(cfg, required=False)
            z.writestr("ortam.json", json.dumps({"server": __version__, "python": sys.version,
                                                 "platform": platform.platform(),
                                                 "runtime": foam.describe_installation(inst)},
                                                ensure_ascii=False, indent=1, default=str))
        return {"zip": str(zp), "boyut": zp.stat().st_size, "dosyalar": added, "durum": rep["durum"],
                "ozet": rep["ozet"]}

    # ------------------------------------------------------------------------------------- belgeler / arayüz
    def _docs() -> Dict[str, Path]:
        out = {}
        for g in DOC_GLOBS:
            for p in sorted(cfg.oscar_dir.glob(g)):
                if p.is_file():
                    out[str(p.resolve().relative_to(cfg.repo_root)).replace("\\", "/")] = p
        return out

    @tool("list_docs", ro=True, idempotent=True)
    def list_docs() -> Dict[str, Any]:
        out = []
        for k, p in _docs().items():
            try:
                first = next((l.strip("# ").strip() for l in p.read_text(encoding="utf-8", errors="replace")
                              .splitlines() if l.strip()), "")
            except OSError:
                first = ""
            out.append({"ad": k, "baslik": first[:120], "boyut": p.stat().st_size})
        return {"belgeler": out}

    @tool("read_doc", ro=True, idempotent=True)
    def read_doc(name: str, section: Optional[str] = None, max_chars: int = 30000) -> Dict[str, Any]:
        docs = _docs()
        p = docs.get(name) or next((v for k, v in docs.items() if k.endswith(name)), None)
        if p is None:
            raise OscarMcpError(f"Belge yok: {name}. list_docs ile bakın.", code="not_found")
        txt = p.read_text(encoding="utf-8", errors="replace")
        if section:
            lines = txt.splitlines()
            i = next((k for k, l in enumerate(lines) if l.startswith("#") and section.lower() in l.lower()), None)
            if i is None:
                raise OscarMcpError(f"Bölüm bulunamadı: {section}", code="not_found")
            lvl = len(lines[i]) - len(lines[i].lstrip("#"))
            j = next((k for k in range(i + 1, len(lines)) if lines[k].startswith("#")
                      and len(lines[k]) - len(lines[k].lstrip("#")) <= lvl), len(lines))
            txt = "\n".join(lines[i:j])
        mc = max(1000, min(int(max_chars), 50000))
        return {"ad": name, "metin": txt[:mc], "kirpildi": len(txt) > mc}

    @tool("open_gui", destructive=False)
    def open_gui(case_dir: Optional[str] = None) -> Dict[str, Any]:
        script = cfg.gui_dir / "run_foamstudio.py"
        if not script.is_file():
            raise OscarMcpError(f"Arayüz betiği yok: {script}", code="not_found")
        argv = [sys.executable, str(script)]
        if case_dir:
            argv.append(str(case_r(case_dir)))
        dj = foam.core(cfg, "detjob")
        kw = dj.child_popen_kwargs()
        env = dict(os.environ)
        env.pop("PYTHONSAFEPATH", None)
        with open(os.devnull, "wb") as dn:
            p = subprocess.Popen(argv, cwd=str(cfg.gui_dir), stdin=subprocess.DEVNULL, stdout=dn, stderr=dn,
                                 env=env, **kw)
        return {"pid": p.pid, "komut": argv, "not_tr": "Arayüz açıldı; vakada koşan iş varsa otomatik izlenir."}

    # ------------------------------------------------------------------------------------- kaynaklar / istemler
    @server.resource("oscar://models", name="models", mime_type="application/json",
                     description="Model başvurusu (list_models çıktısı)")
    def models_res() -> str:
        M = foam.core(cfg, "model")
        return json.dumps(modelref.reference(M), ensure_ascii=False, default=str)

    @server.resource("oscar://debug/report-format", name="debug_report_format", mime_type="text/markdown",
                     description="OSCAR debug rapor şeması (oscar.debug/1)")
    def report_format() -> str:
        dbg = foam.core(cfg, "debugreport")
        return dbg.__doc__ or ""

    @server.prompt(name="diagnose_solver", description="Koşan/biten OSCAR işini debug eder ve en çok 3 değişiklik önerir.")
    def diagnose_solver(case_dir: str) -> str:
        return DIAGNOSE_PROMPT.format(case_dir=case_dir)

    @server.prompt(name="new_fgm_case", description="Yeni FGM yanma vakasını uçtan uca kurar.")
    def new_fgm_case(case_dir: str) -> str:
        return NEW_FGM_CASE_PROMPT.format(case_dir=case_dir)

    server._oscar_tools = tuple(TOOL_DESC)  # type: ignore[attr-defined]
    return server
