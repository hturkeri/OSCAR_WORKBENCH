"""Ayrık işler: foamstudio.core.detjob üzerine ince katman.

İşler vaka klasörüne (`<vaka>/.detjob/`) bağlanır; böylece MiHAD CFD arayüzü aynı işi görür ve izleyebilir
(arayüz başka sahipli işleri "Watching ..." diye izler), sunucu kapansa da iş sürer. Sunucu ayrıca
`state_dir/jobs.json` içinde iş kimliği -> klasör dizinini tutar.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path

from . import foam
from .config import ServerConfig
from .errors import OscarMcpError

OWNER_APP = "oscar_mcp"
STOP_GRACE_S = 1800.0
_index_lock = threading.Lock()


def _dj(cfg):
    return foam.core(cfg, "detjob")


# =============================================================================================== dizin
def _load_index(cfg: ServerConfig) -> dict:
    try:
        return json.loads(cfg.jobs_index.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_index(cfg: ServerConfig, idx: dict) -> None:
    cfg.state_dir.mkdir(parents=True, exist_ok=True)
    if len(idx) > 500:
        for k in sorted(idx, key=lambda k: idx[k].get("created", 0))[:len(idx) - 500]:
            idx.pop(k, None)
    tmp = cfg.jobs_index.with_suffix(".tmp")
    tmp.write_text(json.dumps(idx, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, cfg.jobs_index)


def remember(cfg, info, kind: str, case: Path) -> None:
    with _index_lock:
        idx = _load_index(cfg)
        idx[info.job_id] = {"job_dir": info.job_dir, "case_dir": str(case), "kind": kind, "created": time.time(),
                            "title": info.title}
        _save_index(cfg, idx)


def resolve(cfg, sb, job: str | None = None, case_dir: str | None = None):
    """İş başvurusu: iş kimliği, iş klasörü yolu ya da (yalnız case_dir) vakanın son işi."""
    dj = _dj(cfg)
    if job:
        idx = _load_index(cfg)
        if job in idx:
            jd = Path(idx[job]["job_dir"])
            sb.resolve(str(jd), must_exist=True)
            return dj.get(jd)
        if case_dir:
            case = sb.resolve(case_dir, must_exist=True, kind="dir")
            jd = case / dj.DIRNAME / job
            if (jd / "job.json").is_file():
                return dj.get(jd)
        p = sb.resolve(job, must_exist=True)
        if (p / "job.json").is_file():
            return dj.get(p)
        raise OscarMcpError(f"İş bulunamadı: {job}", code="not_found")
    if case_dir:
        case = sb.resolve(case_dir, must_exist=True, kind="dir")
        info = dj.latest(case)
        if info is None:
            raise OscarMcpError(f"Bu vakada kayıtlı iş yok: {case}", code="not_found")
        return info
    raise OscarMcpError("job ya da case_dir verin.", code="bad_arg")


# =============================================================================================== başlatma
def _steps(cfg, case: Path, steps: list, env_extra: dict, solver: str | None):
    dj = _dj(cfg)
    inst = foam.installation(cfg, required=False)
    native = foam.core(cfg, "foamenv").to_native_path
    out, shown = [], []
    main = None
    for i, s in enumerate(steps):
        if isinstance(s, dict) and s.get("name") == solver or (isinstance(s, tuple) and s[0] == solver):
            main = i
    if main is None:
        main = len(steps) - 1
    for i, s in enumerate(steps):
        role = "main" if i == main else ("pre" if i < main else "post")
        if isinstance(s, tuple):
            app, args, log = s
            if inst is None:
                foam.installation(cfg, required=True)
            if not inst.has_app(app):
                raise OscarMcpError(f"OpenFOAM uygulaması bulunamadı: {app}", code="missing_app")
            program, pargs = inst.command(app, list(args) + ["-case", native(case)])
            env = inst.environment()
            env.update(env_extra)
            argv, name, cwd = [program, *pargs], app, str(case)
        else:
            prog = s["program"]
            is_py = "python" in os.path.basename(str(prog)).lower() or str(prog).lower().endswith(("py", "py.exe"))
            if is_py:
                env = dict(os.environ)
                env.update({"PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"})
            else:
                env = inst.environment() if inst is not None else dict(os.environ)
                env.update(env_extra)
            argv, name, cwd = [prog, *s.get("args", [])], s["name"], s.get("cwd") or str(case)
            log = s.get("log")
        env_set, env_unset = dj.env_delta(env)
        logp = str(case / log) if log and not Path(log).is_absolute() else log
        is_main = role == "main"
        out.append(dj.Step(name=name, argv=[str(a) for a in argv], cwd=cwd, log=logp, role=role, log_mode="w",
                           env_set=env_set, env_unset=list(env_unset), allow_fail=False,
                           stop_file=str(case / "foamstudio.stop") if is_main and solver else None,
                           grace_s=STOP_GRACE_S if is_main and solver else 0.0))
        shown.append(" ".join([name] + [a if " " not in a else f'"{a}"' for a in map(str, argv[1:])])[:500])
    return out, shown


def start(cfg, sb, case: Path, steps: list, *, kind: str, title: str, meta: dict | None = None,
          env_extra: dict | None = None, solver: str | None = None) -> dict:
    if not steps:
        raise OscarMcpError("Çalıştırılacak adım yok.", code="bad_arg")
    dj = _dj(cfg)
    st, shown = _steps(cfg, case, steps, dict(env_extra or {}), solver)
    meta = dict(meta or {})
    meta.update({"mcp_kind": kind, "steps": [s.name for s in st], "case_dir": str(case)})
    if solver:
        meta.setdefault("solver", solver)
    try:
        info = dj.start_chain(str(case), st, tool="openfoam" if kind != "fgm" else "fgm", title=title,
                              owner={"app": OWNER_APP, "pid": os.getpid()}, meta=meta)
    except dj.JobBusy as exc:
        j = exc.job
        raise OscarMcpError(f"Bu vakada zaten etkin bir iş var: {j.job_id} ({j.title}, {j.state}, sahibi "
                            f"{(j.owner or {}).get('app')}). Bitmesini bekleyin ya da cancel_job.",
                            code="busy", details={"job_id": j.job_id}) from exc
    remember(cfg, info, kind, case)
    return {"job_id": info.job_id, "job_dir": info.job_dir, "state": info.state, "title": info.title,
            "steps": shown, "survives_client_exit": info.survives_parent_exit}


# =============================================================================================== durum
def _tail_bytes(p: Path, n: int = 262_144) -> list[str]:
    try:
        with open(p, "rb") as fh:
            fh.seek(0, 2)
            size = fh.tell()
            fh.seek(max(0, size - n))
            data = fh.read()
    except OSError:
        return []
    lines = data.decode("utf-8", errors="replace").splitlines()
    return lines[1:] if size > n else lines


def progress(cfg, info) -> dict:
    """Ana adım logunun sonundan hızlı ilerleme: son iterasyon, artıklar, Courant, ölümcül hata."""
    dj = _dj(cfg)
    lp = foam.core(cfg, "logparse")
    steps = dj.job_steps(info.job_dir)
    idx = min(info.step, len(steps) - 1) if steps else -1
    main_i = next((i for i, s in enumerate(steps) if s.get("role") == "main"), idx)
    cur = steps[idx] if idx >= 0 else {}
    out = {"asama": cur.get("name"), "asama_no": idx, "asama_sayisi": len(steps), "evre": info.phase}
    mlog = steps[main_i].get("log") if steps and main_i >= 0 else None
    if mlog and Path(mlog).is_file():
        meta = info.meta or {}
        p = lp.SolverLogParser(0, bool(meta.get("transient")))
        last, fatal, conv, end = None, None, None, False
        times = []
        for line in _tail_bytes(Path(mlog)):
            for ev in p.feed(line):
                if ev[0] == "iteration":
                    last = ev[1]
                    if ev[1].clock is not None:
                        times.append(ev[1].clock)
                elif ev[0] == "fatal":
                    fatal = ev[1]
                elif ev[0] == "converged":
                    conv = True
                elif ev[0] == "end":
                    end = True
        for ev in p.close():
            if ev[0] == "iteration":
                last = ev[1]
            elif ev[0] == "fatal":
                fatal = ev[1]
        try:
            age = time.time() - Path(mlog).stat().st_mtime
        except OSError:
            age = None
        out.update({"log": mlog, "log_yasi_s": round(age, 1) if age is not None else None,
                    "yakinsadi": conv, "bitti": end, "olumcul": fatal[:1500] if fatal else None})
        if last is not None:
            out["son_zaman"] = last.time
            out["son_artiklar"] = {k: float(f"{v:.4g}") for k, v in last.residuals.items()}
            if last.courant is not None:
                out["courant_max"] = last.courant
            # Steady: TIME = iteration; meta.start_iteration + last time / dt yaklaşık
            if not meta.get("transient") and meta.get("run_target"):
                out["hedef_iterasyon"] = meta["run_target"]
            if len(times) >= 2:
                out["sn_per_adim"] = round((times[-1] - times[0]) / max(1, len(times) - 1), 4)
    return out


def status(cfg, info, *, with_progress: bool = True) -> dict:
    d = info.to_dict()
    out = {"job_id": d["job_id"], "job_dir": d["job_dir"], "case_dir": d["anchor"], "title": d["title"],
           "state": d["state"], "finished": d["state"] in ("done", "error", "cancelled", "lost"),
           "rc": d["rc"], "reason": d["reason"], "elapsed_s": d["elapsed_s"], "stalled": d["stalled"],
           "owner": (d["owner"] or {}).get("app"), "kind": (d["meta"] or {}).get("mcp_kind"),
           "cancel_requested": d["cancel_requested"], "collected": d["collected"]}
    if with_progress:
        try:
            out["progress"] = progress(cfg, info)
        except Exception as exc:  # noqa: BLE001
            out["progress"] = {"hata": str(exc)}
    return out


def list_jobs(cfg, sb, case_dir: str | None = None, limit: int = 20) -> list:
    dj = _dj(cfg)
    out = []
    if case_dir:
        case = sb.resolve(case_dir, must_exist=True, kind="dir")
        for d in dj._job_dirs(case)[:limit]:
            try:
                out.append(status(cfg, dj.get(d), with_progress=False))
            except (FileNotFoundError, OSError):
                continue
        return out
    idx = _load_index(cfg)
    for jid in sorted(idx, key=lambda k: -idx[k].get("created", 0))[:limit]:
        try:
            out.append(status(cfg, dj.get(idx[jid]["job_dir"]), with_progress=False))
        except (FileNotFoundError, OSError):
            out.append({"job_id": jid, "state": "missing", "job_dir": idx[jid]["job_dir"]})
    return out


def tail(cfg, info, lines: int = 60, step: str | int | None = None, grep: str | None = None) -> dict:
    dj = _dj(cfg)
    steps = dj.job_steps(info.job_dir)
    if step is None:
        i = min(info.step, len(steps) - 1)
    elif isinstance(step, int) or str(step).isdigit():
        i = int(step)
    else:
        i = next((k for k, s in enumerate(steps) if s.get("name") == step), -1)
    if not (0 <= i < len(steps)):
        raise OscarMcpError(f"Adım yok: {step}. Adımlar: {[s.get('name') for s in steps]}", code="not_found")
    log = steps[i].get("log")
    ll = _tail_bytes(Path(log), 2_000_000) if log else []
    if grep:
        try:
            rx = re.compile(grep, re.I)
        except re.error as exc:
            raise OscarMcpError(f"Geçersiz grep deseni: {exc}", code="bad_arg") from exc
        ll = [l for l in ll if rx.search(l)]
    lines = max(1, min(int(lines), 1000))
    runner_log = Path(info.job_dir) / "log.txt"
    ev = _tail_bytes(runner_log, 16_000)[-20:] if runner_log.is_file() else []
    return {"adim": steps[i].get("name"), "log": log, "satirlar": ll[-lines:], "kosucu_olaylari": ev}


def cancel(cfg, info, force: bool = False) -> dict:
    dj = _dj(cfg)
    info2 = dj.cancel(info, force=force, by=OWNER_APP)
    return status(cfg, info2, with_progress=False)


# =============================================================================================== toplama
def collect(cfg, info) -> dict | None:
    """Bitmiş sunucu işinin son işlemleri bir kez: ağ -> sınırlar, FGM -> damga, çözücü -> iterasyon sayısı +
    debug raporu. collected.json ile tekrar önlenir."""
    dj = _dj(cfg)
    if info.state not in dj.FINISHED or info.collected or (info.owner or {}).get("app") != OWNER_APP:
        return None
    meta = info.meta or {}
    kind = meta.get("mcp_kind")
    case = Path(info.anchor)
    done = {"kind": kind}
    from . import cases
    try:
        if kind == "mesh" and info.state == "done":
            m, w, mi = cases.load(cfg, case)
            done["sinirlar"] = cases.sync_mesh(cfg, m, case, None, meta.get("fluent_types") or {})
            cases.save(m, case)
            tmp = case / ".oscar_mcp_import"
            if tmp.is_dir():
                import shutil
                shutil.rmtree(tmp, ignore_errors=True)
        if kind == "fgm" and info.state == "done" and meta.get("stamp"):
            fl = foam.core(cfg, "fgmlink")
            pd, liquid, carrier = meta["stamp"]
            fl.write_case_table_stamp(case, Path(pd), liquid, bool(carrier))
            done["damga"] = True
        if kind == "solver":
            m, w, _ = cases.load(cfg, case)
            sname = meta.get("solver")
            dbg = foam.core(cfg, "debugreport")
            log = case / f"log.{sname}"
            if log.is_file() and not meta.get("transient"):
                sc = dbg.LogScan(log, transient=False, max_lines=20_000_000).run()
                m.iteration_count = int(meta.get("start_iteration") or 0) + sc.iters
                done["iterasyon"] = m.iteration_count
            cases.save(m, case)
            dm = foam.core(cfg, "debugmode")
            if dm.enabled(meta.get("debug_level")) or info.state != "done":
                rep = dbg.write_report(case, info.job_dir)
                done["debug_raporu"] = rep["files"]
                done["ozet"] = rep["ozet"]
    except Exception as exc:  # noqa: BLE001
        done["hata"] = f"{type(exc).__name__}: {exc}"
    try:
        dj.mark_collected(info, OWNER_APP)
    except Exception:  # noqa: BLE001
        pass
    try:
        (Path(info.job_dir) / "mcp_collect.json").write_text(json.dumps(done, ensure_ascii=False, default=str),
                                                             encoding="utf-8")
    except OSError:
        pass
    return done


def collected_info(info) -> dict | None:
    try:
        return json.loads((Path(info.job_dir) / "mcp_collect.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
