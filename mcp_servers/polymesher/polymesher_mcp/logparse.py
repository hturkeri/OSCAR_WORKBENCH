"""polyMesher log parsing (WP2).

Wraps ``pmgui.bl_log.BLLog`` (stages, [BL]/[TETQ]/[POLYQ]/[PLANAR]/[VOLRATIO] lines) and
``mesher_cfg.parse_mesher_log`` (point/face/cell counts), and adds what neither of them provides: the quality limit
violations ("non-orthogonality max 84.16 avg 6.89  (> 70: 52 faces)"), the total time of the RESULT line, the surface
pass number and a monotone progress estimate.

Pure Python, no Qt, no numpy, no ``mcp`` import.  The pmgui modules are reached through ``pmlib`` (lazily, so that
importing this module is cheap).  All returned objects are JSON-serialisable.
"""
from __future__ import annotations

import copy
import re
from collections import OrderedDict
from pathlib import Path
from typing import Iterable

# ----------------------------------------------------------------------------------------------- constants
# Progress weights per stage (sum 1.0).  A stage that is done or skipped counts fully, the running (or failed) one
# half, so the fraction never goes down while a log grows.
STAGE_WEIGHTS = {
    "SURFACE": 0.10, "REGIONS": 0.01, "BL": 0.05, "TET": 0.15, "TETREFINE": 0.02, "POLY": 0.12, "BLJOIN": 0.01,
    "POLYQUALITY": 0.30, "PLANAR": 0.12, "AUTOREPAIR": 0.05, "CHECK": 0.05, "WRITE": 0.02,
}
STATE_TR = {"pending": "bekliyor", "running": "çalışıyor", "done": "bitti", "skipped": "atlandı", "failed": "hata",
            "cancelled": "iptal"}
_BL_STATE = {"bekliyor": "pending", "calisiyor": "running", "bitti": "done", "atlandi": "skipped", "hata": "failed",
             "iptal": "cancelled"}

_NUM = r"([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)"
_STAGE_RE = re.compile(r"^\[STAGE\]\s+(\S+)\s+(begin|end|skip|fail)\b\s*(.*)$")
_NONORTHO_RE = re.compile(r"^non-orthogonality max " + _NUM + r" avg " + _NUM + r"(?:\s+\(>\s*" + _NUM + r":\s*(\d+) faces?\))?")
_SKEW_RE = re.compile(r"^skewness max " + _NUM + r"(?:\s+\(>\s*" + _NUM + r":\s*(\d+) faces?\))?")
_VIOL_RE = re.compile(r"faces above " + _NUM + r" deg:\s*(\d+),\s*above skewness " + _NUM + r":\s*(\d+)"
                      r"(?:;\s*cells below the limits:\s*(\d+))?")
_NEG_RE = re.compile(r"negative volumes (\d+)\s+negative face pyramids (\d+)")
_TOTAL_RE = re.compile(r"\(([\d.]+)\s*s\)\s*$")
_TIMER_TOTAL_RE = re.compile(r"of " + _NUM + r"s total")
_PATCH_RE = re.compile(r"^patch\s+(\S+)\s+(\S+)\s+(\d+) faces")
_COUNTS_RE = re.compile(r"^points\s+\d+\s+faces\s+\d+\s+\(internal\s+\d+\)\s+cells\s+\d+")

_MAX_LOG_BYTES = 64 * 1024 * 1024
_KEEP_LAST = 30

_CACHE: "OrderedDict[tuple, dict]" = OrderedDict()
_CACHE_MAX = 16


# ------------------------------------------------------------------------------------------------- helpers
def _bl_log():
    from . import pmlib
    return pmlib.pmgui("bl_log")


def _run_log():
    from . import pmlib
    return pmlib.pmgui("run_log")


def _rev_checks():
    from . import pmlib
    return pmlib.pmgui("rev_checks")


def _mesher_cfg():
    from . import pmlib
    return pmlib.mesher_cfg()


def _jsonable(o):
    """tuples -> lists, dict keys -> str, so that json.dumps never fails."""
    if isinstance(o, dict):
        return {str(k): _jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_jsonable(v) for v in o]
    return o


def _clip(s: str, n: int = 300) -> str:
    s = str(s)
    return s if len(s) <= n else s[: n - 1] + "…"


def _f(m, i):
    return float(m.group(i)) if m is not None and m.group(i) is not None else None


def _i(m, i):
    return int(m.group(i)) if m is not None and m.group(i) is not None else None


def verdict_from_result(result: str | None) -> str | None:
    """RESULT text -> valid | valid_limits_exceeded | invalid | surface_only | None (unknown text)."""
    if not result:
        return None
    r = result.strip().lower()
    if r.startswith("mesh valid, all quality limits met"):
        return "valid"
    if r.startswith("mesh valid"):
        return "valid_limits_exceeded"
    if "invalid" in r:
        return "invalid"
    if r.startswith(("surface mesh generated", "geometry imported")):
        return "surface_only"
    return None


def _note(info: dict) -> str:
    skip = {"cpu_s", "is_parcacigi"}
    return _clip(" ".join(f"{k}={v}" for k, v in info.items() if k not in skip), 200)


def _fraction(states: dict[str, str]) -> float:
    total = 0.0
    for name, w in STAGE_WEIGHTS.items():
        st = states.get(name, "pending")
        if st in ("done", "skipped"):
            total += w
        elif st in ("running", "failed", "cancelled"):
            total += 0.5 * w
    return round(min(total, 1.0), 4)


# -------------------------------------------------------------------------------------------- main parser
def parse_log_lines(lines: Iterable[str], *, finished: bool | None = None, cancelled: bool = False) -> dict:
    """Parse polyMesher stdout lines into one summary dict.

    ``finished=True`` (the process has ended) turns a stage still "running" into "failed" (or "cancelled") like
    ``BLLog.finish``; leave it ``None`` for a live log.  Keys: has_stages, verdict, result_line, complete,
    total_seconds, stages[], pass_count, pass_no, current_stage, mesh{}, quality{}, tetq, polyq, bl_request,
    bl_final, bl_decision, planar, surf, volratio, surface_reuse, auto_bl, auto_surf, records, errors, warnings,
    warnings_tr, notes, write_failure_tr, progress{}, line_count, last_lines."""
    bl = _bl_log()
    mc = _mesher_cfg()
    log = bl.BLLog()
    lines = [str(l).rstrip("\r\n") for l in lines]
    for l in lines:
        log.feed(l + "\n")
    # events: own stage tracker (BLLog keeps stale states of the later stages when SURFACE starts a second pass)
    states: dict[str, str] = {n: "pending" for n in bl.STAGE_NAMES}
    surface_begins = 0
    last_stage = None
    peak = 0.0
    quality = {"non_ortho_max": None, "non_ortho_avg": None, "skewness_max": None, "oq_min": None,
               "oq_threshold": None, "oq_below": None, "negative_volumes": None, "negative_face_pyramids": None,
               "limits": {"maxNonOrtho": None, "maxSkewness": None},
               "violations": {"faces_above_non_ortho": None, "faces_above_skewness": None, "cells_below_limits": None}}
    patches: list[dict] = []
    other_errors: list[str] = []
    timer_total = None
    for raw in lines:
        s = raw.strip()
        if not s:
            continue
        m = _STAGE_RE.match(s)
        if m:
            name, verb = m.group(1), m.group(2)
            if name == "SURFACE" and verb == "begin":
                surface_begins += 1
                if surface_begins > 1:
                    states = {n: "pending" for n in states}
            states.setdefault(name, "pending")
            states[name] = {"begin": "running", "end": "done", "skip": "skipped", "fail": "failed"}[verb]
            last_stage = name
            peak = max(peak, _fraction(states))
            continue
        m = _NONORTHO_RE.match(s)
        if m:
            quality["non_ortho_max"], quality["non_ortho_avg"] = _f(m, 1), _f(m, 2)
            if m.group(3) is not None:
                quality["limits"]["maxNonOrtho"] = _f(m, 3)
                quality["violations"]["faces_above_non_ortho"] = _i(m, 4)
            continue
        m = _SKEW_RE.match(s)
        if m:
            quality["skewness_max"] = _f(m, 1)
            if m.group(2) is not None:
                quality["limits"]["maxSkewness"] = _f(m, 2)
                quality["violations"]["faces_above_skewness"] = _i(m, 3)
            continue
        m = _VIOL_RE.search(s)
        if m:
            quality["limits"]["maxNonOrtho"] = _f(m, 1)
            quality["violations"]["faces_above_non_ortho"] = _i(m, 2)
            quality["limits"]["maxSkewness"] = _f(m, 3)
            quality["violations"]["faces_above_skewness"] = _i(m, 4)
            if m.group(5) is not None:
                quality["violations"]["cells_below_limits"] = _i(m, 5)
            continue
        if s.startswith("[CHECKMESH]"):   # (polyMesher v33.8) checkMesh errors with OpenFOAM's definitions
            kv = dict(t.split("=", 1) for t in s.split()[1:] if "=" in t)
            def _n(k, cast=int):
                try:
                    return cast(kv[k])
                except (KeyError, ValueError):
                    return None
            quality["checkmesh"] = {
                "cell_determinant_min": _n("det_min", float), "under_determined_cells": _n("det_alti"),
                "under_determined_layer_cells": _n("det_alti_bl"), "concave_cells": _n("icbukey_hucre"),
                "concave_layer_cells": _n("icbukey_hucre_bl"), "interpolation_weight_min": _n("agirlik_min", float),
                "low_weight_faces": _n("agirlik_alti"), "low_weight_layer_faces": _n("agirlik_alti_bl"),
                "face_tets": _n("yuz_tet"), "concave_faces": _n("icbukey_yuz"), "concave_angle_max": _n("icbukey_aci_max", float),
                "errors": _n("hata"), "required": kv.get("zorunlu") == "evet"}
            continue
        m = _NEG_RE.search(s)
        if m:
            quality["negative_volumes"], quality["negative_face_pyramids"] = int(m.group(1)), int(m.group(2))
            continue
        if _COUNTS_RE.match(s):
            patches = []
            continue
        m = _PATCH_RE.match(s)
        if m:
            patches.append({"name": m.group(1), "type": m.group(2), "n_faces": int(m.group(3))})
            continue
        m = _TIMER_TOTAL_RE.search(s)
        if m and s.startswith("time (not covered"):
            timer_total = float(m.group(1))
            continue
        if s.startswith("ERROR:"):
            other_errors.append(_clip(s[6:].strip()))
    if finished:
        log.finish(cancelled=cancelled)
        for n, st in log.stages.items():
            if st.state in (bl.FAILED, bl.CANCELLED) and states.get(n) == "running":
                states[n] = _BL_STATE[st.state]
    mesh_counts = mc.parse_mesher_log(lines)["summary"]

    # --- stages
    stage_rows = []
    if log.has_stages:
        for st in log.ordered_stages():
            state = states.get(st.name, "pending")
            if state == "pending" and log.result:     # the run is over: a stage that never started was not needed
                state = "skipped"
                reason_override = "çalıştırılmadı"
            else:
                reason_override = ""
            done_like = state in ("done", "skipped", "failed", "cancelled")
            info = st.info if state == "done" else {}
            note = ""
            if reason_override:
                note = reason_override
            elif state in ("skipped", "failed", "cancelled") and st.reason:
                note = _clip(st.reason)
            elif state == "done":
                note = _note(info)
            stage_rows.append({
                "name": st.name, "title_tr": bl.STAGE_TR.get(st.name, st.name), "state": state,
                "state_tr": STATE_TR.get(state, state),
                "seconds": st.seconds if state == "done" else None, "note": note,
                "cpu_s": info.get("cpu_s") if isinstance(info.get("cpu_s"), (int, float)) else None,
                "threads": info.get("is_parcacigi") if isinstance(info.get("is_parcacigi"), int) else None,
                "reason": _clip(st.reason) if (done_like and st.reason) else ""})
    # --- verdict
    result = log.result or None
    verdict = verdict_from_result(result)
    failed_stage = next((r for r in stage_rows if r["state"] == "failed"), None)
    errors = list(dict.fromkeys([_clip(e) for e in log.errors] + other_errors))
    if verdict is None and result is None and (failed_stage or log.errors):
        verdict = "failed"
    complete = result is not None
    total = None
    if result:
        mt = _TOTAL_RE.search(result)
        if mt:
            total = float(mt.group(1))
    if total is None:
        total = timer_total
    # --- quality extras from [POLYQ] / [TETQ]
    poly = log.polyq[-1] if log.polyq else {}
    quality["oq_min"] = poly.get("min")
    quality["oq_threshold"] = poly.get("esik")
    quality["oq_below"] = poly.get("esik_alti")
    quality["tetq"] = [dict(q) for q in log.tetq[:10]]
    # --- warnings
    wtr = list(bl.summary_warnings(log))
    wtr += [f"Arka uç uyarısı: {_clip(w)}" for w in log.warnings[:20]]
    wf = bl.write_failure(log)
    surface_reuse = None
    if log.surface_reuse:
        surface_reuse = dict(log.surface_reuse)
        surface_reuse["text_tr"] = bl.surface_reuse_text(log.surface_reuse)
    pass_count = max(1, surface_begins) if log.has_stages else 0
    out = {
        "has_stages": log.has_stages,
        "verdict": verdict, "result_line": result, "complete": complete, "total_seconds": total,
        "stages": stage_rows, "pass_count": pass_count, "pass_no": max(1, surface_begins) if log.has_stages else None,
        "current_stage": last_stage,
        "mesh": {"points": mesh_counts.get("points"), "faces": mesh_counts.get("faces"),
                 "internal_faces": mesh_counts.get("internalFaces"), "cells": mesh_counts.get("cells"),
                 "patches": patches},
        "quality": quality,
        "polyq": [dict(q) for q in log.polyq[-1:]],
        "bl_request": _jsonable(log.bl_request), "bl_final": _jsonable(log.bl_final),
        "bl_decision": log.bl_decision,
        "planar": _jsonable(log.planar[-1]) if log.planar else None,
        "surf": _jsonable(log.surf),
        "volratio": {"ozet": _jsonable(log.volratio.ozet), "r": _jsonable(log.volratio.r),
                     "sc": _jsonable(log.volratio.sc), "iface": _jsonable(log.volratio.iface),
                     "improve": _jsonable(log.volratio.improve), "present": bool(log.volratio.present)},
        "surface_reuse": _jsonable(surface_reuse),
        "auto_bl": _jsonable(log.auto_bl), "auto_surf": _jsonable(log.auto_surf),
        "records": {"bl": log.bl_record, "run": log.run_record},
        "errors": errors[:30], "warnings": [_clip(w) for w in log.warnings[:30]], "notes": [_clip(n) for n in log.notes[:20]],
        "warnings_tr": [_clip(w, 400) for w in wtr[:40]],
        "write_failure": wf, "write_failure_tr": bl.write_failure_text(wf) if wf is not None else None,
        "progress_peak": peak, "line_count": len(lines),
        "last_lines": [_clip(l, 300) for l in lines[-_KEEP_LAST:]],
    }
    out["progress"] = progress(out)
    return out


def progress(summary: dict) -> dict:
    """{current_stage, current_stage_tr, stage_index, n_stages, fraction, pass_no} for a ``parse_log_lines`` result.

    fraction is approximate (stage weights) and never decreases while a log grows (second SURFACE pass included)."""
    bl = _bl_log()
    rows = summary.get("stages") or []
    states = {r["name"]: r["state"] for r in rows}
    cur = None
    for r in rows:
        if r["state"] == "running":
            cur = r["name"]
            break
    if cur is None:
        cur = summary.get("current_stage")
    names = list(bl.STAGE_NAMES)
    idx = (names.index(cur) + 1) if cur in names else None
    frac = max(_fraction(states), float(summary.get("progress_peak") or 0.0))
    if summary.get("complete"):
        frac = 1.0
    return {"current_stage": cur, "current_stage_tr": bl.STAGE_TR.get(cur, cur) if cur else None,
            "stage_index": idx, "n_stages": len(names), "fraction": round(frac, 4),
            "pass_no": summary.get("pass_no")}


# ------------------------------------------------------------------------------------------------- files
def _read_lines(path: Path) -> tuple[list[str], bool]:
    from . import textdecode
    size = path.stat().st_size
    truncated = False
    with open(path, "rb") as fh:
        if size > _MAX_LOG_BYTES:
            fh.seek(size - _MAX_LOG_BYTES)
            fh.readline()  # drop the partial first line
            truncated = True
        data = fh.read()
    raw = data.split(b"\n")
    if raw and raw[-1] == b"":
        raw.pop()
    return [textdecode.decode_line(r.rstrip(b"\r")) for r in raw], truncated


def parse_log_file(path: Path, *, finished: bool | None = None, cancelled: bool = False) -> dict:
    """``parse_log_lines`` of a file, cached by (path, size, mtime).  A missing file gives an empty summary."""
    path = Path(path)
    try:
        st = path.stat()
    except OSError:
        out = parse_log_lines([], finished=finished)
        out["log_missing"] = True
        return out
    key = (str(path), st.st_size, st.st_mtime_ns, bool(finished), bool(cancelled))
    hit = _CACHE.get(key)
    if hit is not None:
        _CACHE.move_to_end(key)
        return copy.deepcopy(hit)
    lines, truncated = _read_lines(path)
    out = parse_log_lines(lines, finished=finished, cancelled=cancelled)
    out["log_truncated"] = truncated
    _CACHE[key] = out
    while len(_CACHE) > _CACHE_MAX:
        _CACHE.popitem(last=False)
    return copy.deepcopy(out)


def job_status_extras(log_path: Path, *, tail: int = 15, finished: bool | None = None, cancelled: bool = False) -> dict:
    """The log-derived part of ``JobStatus``: verdict, result_line, stages, errors, warnings_tr, current_stage(_tr),
    stage_index, n_stages, pass_no, progress (0-1) and the last ``tail`` lines."""
    s = parse_log_file(Path(log_path), finished=finished, cancelled=cancelled)
    p = s["progress"]
    tail = max(0, min(int(tail), _KEEP_LAST))
    return {
        "verdict": s["verdict"], "result_line": s["result_line"], "complete": s["complete"],
        "current_stage": p["current_stage"], "current_stage_tr": p["current_stage_tr"],
        "stage_index": p["stage_index"], "n_stages": p["n_stages"], "pass_no": p["pass_no"],
        "progress": p["fraction"], "total_seconds": s["total_seconds"],
        "stages": s["stages"], "errors": s["errors"], "warnings_tr": s["warnings_tr"],
        "write_failure_tr": s["write_failure_tr"],
        "last_lines": s["last_lines"][-tail:] if tail else [],
    }
