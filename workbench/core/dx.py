"""Tasarım Keşfi: DOE (tam faktöriyel, LHS, merkez-kompozit) ve Doğrudan Optimizasyon (Nelder–Mead/tarama).

Hücre ayarları (project cell settings):

DOE::
    {"method": "full_factorial"|"lhs"|"ccd", "ranges": {"P1": [min, max], ...},
     "levels": 3 | {"P1": 3}, "samples": 10, "seed": 0, "replace": true, "run": true}

Optimizasyon::
    {"objective": "P3", "goal": "min"|"max", "variables": {"P1": [min, max]},
     "constraints": [{"pid": "P4", "op": "<=", "value": 1.0}], "method": "nelder-mead"|"nelder-mead-py"|"scan",
     "max_evals": 60, "tol": 1e-4, "x0": {"P1": 0.5}, "scan_levels": 5, "insert_best": true,
     "keep": "best"|"all"|"none", "restart": false}

    Vekil model (kısıtlı Bayesçi) optimizasyon: ``"method": "vekil-bo"`` (ayarlar ve ön süzgeç protokolü:
    workbench/core/dx_bo.py; docs/DX_VEKIL_BO.md).

İzleme sözleşmesi: docs/DX_IZLEME.md (dx_progress olayları, <dx hücre dizini>/run/ kayıtları, en_iyi/,
best_paths/apply_best/read_run, sürdürme).
"""
from __future__ import annotations

import hashlib
import itertools
import json
import math
import os
import random
import shutil
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, Sequence

from .params import DesignPoint, Value, dp_dirname
from .registry import CellType
from .states import CellState

if TYPE_CHECKING:  # pragma: no cover
    from .project import Project
    from .update import Updater

Ranges = dict[str, tuple[float, float]]


# --------------------------------------------------------------------------- örnekleme

def _lin(lo: float, hi: float, n: int) -> list[float]:
    if n <= 1:
        return [(lo + hi) / 2.0]
    return [lo + (hi - lo) * i / (n - 1) for i in range(n)]


def full_factorial(ranges: Ranges, levels: int | dict[str, int] = 3) -> list[dict[str, float]]:
    """Tam faktöriyel: her parametre için eşit aralıklı seviyeler, tüm kombinasyonlar."""
    keys = list(ranges)
    axes = []
    for k in keys:
        n = levels.get(k, 3) if isinstance(levels, dict) else int(levels)
        axes.append(_lin(float(ranges[k][0]), float(ranges[k][1]), n))
    return [dict(zip(keys, combo)) for combo in itertools.product(*axes)]


def latin_hypercube(ranges: Ranges, samples: int, seed: int | None = 0) -> list[dict[str, float]]:
    """Latin hiper küp (tohumlu): her boyutta n eşit tabakadan birer örnek."""
    rng = random.Random(seed)
    keys = list(ranges)
    cols = []
    for _ in keys:
        perm = list(range(samples))
        rng.shuffle(perm)
        cols.append([(perm[i] + rng.random()) / samples for i in range(samples)])
    out = []
    for i in range(samples):
        out.append({k: float(ranges[k][0]) + (float(ranges[k][1]) - float(ranges[k][0])) * cols[j][i]
                    for j, k in enumerate(keys)})
    return out


def central_composite(ranges: Ranges, alpha: float = 1.0) -> list[dict[str, float]]:
    """Merkez-kompozit (alpha=1: yüz merkezli): merkez + 2^k köşe + 2k eksen noktası."""
    keys = list(ranges)
    mid = {k: (float(ranges[k][0]) + float(ranges[k][1])) / 2 for k in keys}
    half = {k: (float(ranges[k][1]) - float(ranges[k][0])) / 2 for k in keys}
    pts = [dict(mid)]
    for signs in itertools.product((-1, 1), repeat=len(keys)):
        pts.append({k: mid[k] + s * half[k] for k, s in zip(keys, signs)})
    for k in keys:
        for s in (-1, 1):
            p = dict(mid)
            p[k] = mid[k] + s * alpha * half[k]
            pts.append(p)
    return pts


def doe_points(method: str, ranges: Ranges, levels: int | dict[str, int] = 3, samples: int = 10,
               seed: int | None = 0) -> list[dict[str, float]]:
    m = method.lower().replace("-", "_")
    if m in ("full_factorial", "ff", "factorial"):
        return full_factorial(ranges, levels)
    if m in ("lhs", "latin_hypercube"):
        return latin_hypercube(ranges, samples, seed)
    if m in ("ccd", "central_composite"):
        return central_composite(ranges)
    raise ValueError(f"Bilinmeyen DOE yöntemi: {method}")


def _ranges_from(project: "Project", raw: dict) -> Ranges:
    out: Ranges = {}
    for k, (lo, hi) in raw.items():
        p = project.find_parameter(k)
        if p.direction != "input":
            raise ValueError(f"{p.id} giriş parametresi değil")
        out[p.id] = (float(lo), float(hi))
    if not out:
        raise ValueError("En az bir giriş parametresi aralığı gerekli")
    return out


def generate_doe(project: "Project", cell_uid: str | None = None, method: str | None = None,
                 ranges: dict | None = None, levels: int | dict | None = None, samples: int | None = None,
                 seed: int | None = None, replace: bool | None = None) -> list[DesignPoint]:
    """DOE noktalarını üret ve tasarım noktası tablosuna ekle. Argümanlar verilmezse hücre ayarları."""
    st: dict = {}
    source = ""
    if cell_uid is not None:
        c = project.get_cell(cell_uid)
        st, source = dict(c.settings), c.cid
    method = method or st.get("method", "full_factorial")
    rng = _ranges_from(project, ranges if ranges is not None else st.get("ranges", {}))
    levels = levels if levels is not None else st.get("levels", 3)
    samples = samples if samples is not None else int(st.get("samples", 10))
    seed = seed if seed is not None else st.get("seed", 0)
    replace = replace if replace is not None else st.get("replace", True)
    pts = doe_points(method, rng, levels, samples, seed)
    with project.lock:
        if replace and source:
            for dp in [d for d in project.design_points if d.source == source]:
                project.remove_design_point(dp.name)
        return [project.add_design_point(p, source=source) for p in pts]


def _table(project: "Project", names: Sequence[str]) -> list[dict]:
    rows = []
    for n in names:
        dp = project.get_design_point(n)
        row: dict = {"name": dp.name, "state": dp.state}
        for pid, p in project.parameters.items():
            row[pid] = dp.values.get(pid)
        rows.append(row)
    return rows


# --------------------------------------------------------------------------- izleme (docs/DX_IZLEME.md)

RUN_DIRNAME = "run"
BEST_DIRNAME = "en_iyi"
KEEP_MODES = ("best", "all", "none")
_FILE_KEYS = {  # hücre tipi -> (outputs anahtarı, best_paths anahtarı)
    "geometry": (("pcad", "geometry_pcad"), ("step", "geometry_step")),
    "mesh": (("foam_case", "mesh_case"), ("cfg", "mesh_cfg")),
    "setup": (("case_dir", "setup_case"),),
    "solution": (("case_dir", "solution_case"), ("log", "solution_log")),
}
_ROW_FIXED = ("eval", "ok", "feasible", "score", "objective", "duration_s", "dp_name", "eval_dir", "message")


def _clean(o: Any) -> Any:
    """JSON'a uygun (numpy sayıları -> float/int/bool; NaN/inf -> None; Path -> str)."""
    if isinstance(o, dict):
        return {str(k): _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    if isinstance(o, bool) or o is None or isinstance(o, str):
        return o
    if isinstance(o, Path):
        return str(o)
    if isinstance(o, int):
        return int(o)
    if hasattr(o, "item") and not isinstance(o, (list, dict)):   # numpy skaler
        try:
            o = o.item()
        except Exception:  # noqa: BLE001
            return str(o)
        return _clean(o)
    if isinstance(o, float):
        return float(o) if math.isfinite(o) else None
    return str(o)


def _write_atomic(path: Path, text: str, encoding: str = "utf-8") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp{os.getpid()}_{threading.get_ident()}")
    tmp.write_text(text, encoding=encoding)
    os.replace(tmp, path)


def problem_signature(problem: dict) -> str:
    """Sürdürme imzası: değişkenler+sınırlar, amaç (+hedef), kısıtlar, yöntem."""
    sig = {"variables": {k: [float(v["lo"]), float(v["hi"])] for k, v in sorted(problem["variables"].items())},
           "objective": (problem.get("objective") or {}).get("pid"),
           "goal": (problem.get("objective") or {}).get("goal"),
           "constraints": [[k["pid"], k["op"], float(k["value"])] for k in problem.get("constraints", [])],
           "method": problem.get("method")}
    return hashlib.sha1(json.dumps(sig, sort_keys=True).encode()).hexdigest()[:16]


def run_dir(project: "Project", cell_uid: str) -> Path:
    """`<dx hücre dizini>/run/` (oluşturmadan)."""
    c = project.get_cell(cell_uid)
    return project.cell_dir(c.cid, create=False) / RUN_DIRNAME


def best_dir(project: "Project", cell_uid: str) -> Path:
    c = project.get_cell(cell_uid)
    return project.cell_dir(c.cid, create=False) / BEST_DIRNAME


def _rel(project: "Project") -> Callable[[str], str]:
    return project._relativizer(project.dir)


def _abs(project: "Project") -> Callable[[str], str]:
    return project._absolutizer(project.dir)


def read_run(project: "Project", cell_uid: str) -> dict:
    """Diskteki izleme kayıtları (yollar mutlak): {"status": dict|None, "history": [row], "run_dir": str}.

    Arayüz kapanıp açıldığında izleme ekranını doldurmak için. Bozuk satırlar atlanır.
    """
    rd = run_dir(project, cell_uid)
    ab = _abs(project)
    status = None
    try:
        status = project._map_strings(json.loads((rd / "status.json").read_text(encoding="utf-8")), ab)
    except Exception:  # noqa: BLE001
        pass
    return {"status": status, "history": _read_history(rd / "history.jsonl", ab, project), "run_dir": str(rd)}


def _read_history(path: Path, ab: Callable[[str], str], project: "Project") -> list[dict]:
    rows: list[dict] = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return rows
    for ln in lines:
        ln = ln.strip()
        if not ln:
            continue
        try:
            r = json.loads(ln)
        except ValueError:
            continue
        if isinstance(r, dict):
            rows.append(project._map_strings(r, ab))
    return rows


def _fmt(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, float):
        return f"{v:.10g}"
    return str(v)


class _RunMonitor:
    """dx_progress olayları + run/ kayıtları (status.json, history.jsonl, history.csv, rapor.html)."""

    def __init__(self, project: "Project", cell, problem: dict, total: int, keep: str,
                 resume: bool, restart: bool):
        self.project, self.cell = project, cell
        self.problem = problem
        self.total = max(1, int(total))
        self.keep = keep
        self.dir = project.cell_dir(cell.cid) / RUN_DIRNAME
        self.rel, self.ab = _rel(project), _abs(project)
        self.signature = problem_signature(problem)
        self.started = time.time()
        self.run_id = time.strftime("%Y%m%d_%H%M%S", time.localtime(self.started))
        self.cached: list[dict] = []
        self.archived: str | None = None
        old_sig = None
        try:
            old_sig = json.loads((self.dir / "status.json").read_text(encoding="utf-8")).get("signature")
        except Exception:  # noqa: BLE001
            pass
        if self.dir.exists():
            if resume and not restart and old_sig == self.signature:
                self.cached = _read_history(self.dir / "history.jsonl", self.ab, project)
                for f in ("rapor.html",):
                    (self.dir / f).unlink(missing_ok=True)
            elif resume or restart:
                # farklı problem ya da "sıfırdan başlat": eski kayıtlar run_<zaman>/ olarak arşivlenir
                stamp = time.strftime("%Y%m%d_%H%M%S", time.localtime(self._mtime()))
                dst = self.dir.with_name(f"{RUN_DIRNAME}_{stamp}")
                i = 1
                while dst.exists():
                    i += 1
                    dst = self.dir.with_name(f"{RUN_DIRNAME}_{stamp}_{i}")
                os.replace(self.dir, dst)
                self.archived = str(dst)
            else:
                shutil.rmtree(self.dir, ignore_errors=True)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.history: list[dict] = []
        self.best: dict | None = None
        self.durations: list[float] = []
        self.status: dict = {}

    def _mtime(self) -> float:
        try:
            return (self.dir / "status.json").stat().st_mtime
        except OSError:
            return time.time()

    # ---------------------------------------------------------------- yollar
    @property
    def status_path(self) -> Path:
        return self.dir / "status.json"

    @property
    def jsonl_path(self) -> Path:
        return self.dir / "history.jsonl"

    @property
    def csv_path(self) -> Path:
        return self.dir / "history.csv"

    @property
    def report_path(self) -> Path:
        return self.dir / "rapor.html"

    # ---------------------------------------------------------------- olaylar
    def emit(self, phase: str, **fields: Any) -> None:
        # "cell" = DX hücresi; yalnız stage'de (sözleşme tablosu) zincir hücresi — yönlendirme için "dx_cell"
        payload = _clean({"cell": self.cell.uid, "cid": self.cell.cid, "run_id": self.run_id, "phase": phase,
                          **fields, "dx_cell": self.cell.uid})
        st = self.status
        if phase == "start":
            st.clear()
            st.update({k: v for k, v in payload.items()})
            st.update({"signature": self.signature, "status": "running", "evaluations": 0, "eval": 0,
                       "stage": None, "current_log": None, "best": None})
        else:
            st["phase"] = phase
            if "eval" in payload:
                st["eval"] = payload["eval"]
            if phase == "eval_start":
                st["current"] = {k: payload.get(k) for k in ("eval", "inputs", "dp_name", "eval_dir", "cached")}
                st["stage"] = None
                st["current_log"] = None
            elif phase == "stage":
                st["stage"] = {k: payload.get(k) for k in ("cell", "cell_type", "state", "message", "log")}
                if payload.get("log"):
                    st["current_log"] = payload["log"]
            elif phase == "eval_end":
                st["evaluations"] = len(self.history)
                st["best"] = payload.get("best")
                st["eta_s"] = payload.get("eta_s")
                st["mean_eval_s"] = payload.get("mean_eval_s")
            elif phase == "end":
                st.update({k: payload.get(k) for k in ("status", "best", "best_dp", "best_dir", "report", "csv",
                                                        "message", "best_paths")})
                st["eta_s"] = 0.0
        st["elapsed_s"] = round(time.time() - self.started, 3)
        st["updated_at"] = time.time()
        try:
            _write_atomic(self.status_path, json.dumps(self.project._map_strings(st, self.rel),
                                                       ensure_ascii=False, indent=1))
        except OSError:
            pass
        self.project.emit("dx_progress", **payload)

    def timing(self) -> dict:
        mean = sum(self.durations) / len(self.durations) if self.durations else 0.0
        left = max(0, self.total - len(self.history))
        return {"elapsed_s": round(time.time() - self.started, 3), "mean_eval_s": round(mean, 4),
                "eta_s": round(left * mean, 3) if self.durations else None}

    # ---------------------------------------------------------------- kayıt
    def record(self, row: dict, persist: bool = True) -> None:
        self.history.append(row)
        if not row.get("cached"):
            self.durations.append(float(row.get("duration_s") or 0.0))
        if persist:
            try:
                with open(self.jsonl_path, "a", encoding="utf-8") as fh:
                    fh.write(json.dumps(_clean(self.project._map_strings(row, self.rel)), ensure_ascii=False) + "\n")
            except OSError:
                pass
        self.write_csv()

    def columns(self) -> list[str]:
        return list(self.project.parameters)

    def write_csv(self) -> None:
        prj = self.project
        pids = self.columns()
        head = ["eval", "ok", "feasible", "score", "objective", "duration_s", "cached", "dp_name"]
        for pid in pids:
            p = prj.parameters[pid]
            head.append(f"{pid} {p.name}" + (f" [{p.unit}]" if p.unit else ""))
        head += ["violations", "message", "eval_dir"]
        lines = [";".join(head)]
        for r in self.history:
            vals = [_fmt(r.get(k)) for k in ("eval", "ok", "feasible", "score", "objective", "duration_s")]
            vals += [_fmt(bool(r.get("cached"))), _fmt(r.get("dp_name"))]
            vals += [_fmt(r.get(pid)) for pid in pids]
            viol = r.get("violations") or {}
            vals.append(" ".join(f"{k}={_fmt(v)}" for k, v in viol.items() if v))
            vals.append(str(r.get("message") or "").replace(";", ",").replace("\n", " "))
            vals.append(_fmt(r.get("eval_dir")))
            lines.append(";".join(vals))
        try:
            _write_atomic(self.csv_path, "\n".join(lines) + "\n", encoding="utf-8-sig")
        except OSError:
            pass

    def write_report(self, status: str, best: dict | None, best_dp: str | None, paths: dict) -> str:
        try:
            html = _report_html(self.project, self.cell, self.problem, self.history, best, best_dp, paths, status,
                                self.started, self.run_id)
            _write_atomic(self.report_path, html)
        except Exception:  # noqa: BLE001 - rapor hatası sonucu bozmasın
            return ""
        return str(self.report_path)


# --------------------------------------------------------------------------- rapor (satır içi SVG)

def _esc(x: Any) -> str:
    import html as _h
    return _h.escape(_fmt(x) if not isinstance(x, str) else x)


def _svg_xy(series: list[tuple[str, list[tuple[float, float]], str, bool]], xlabel: str, ylabel: str,
            w: int = 520, h: int = 300) -> str:
    """Basit XY grafiği. series: (ad, [(x,y)], renk, çizgi_mi)."""
    pts = [p for _n, ps, _c, _l in series for p in ps]
    if not pts:
        return "<p><i>Veri yok</i></p>"
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    if x1 == x0:
        x0, x1 = x0 - 0.5, x1 + 0.5
    if y1 == y0:
        y0, y1 = y0 - (abs(y0) * 0.05 or 0.5), y1 + (abs(y1) * 0.05 or 0.5)
    ml, mr, mt, mb = 64, 12, 12, 40
    pw, ph = w - ml - mr, h - mt - mb

    def X(v: float) -> float:
        return ml + (v - x0) / (x1 - x0) * pw

    def Y(v: float) -> float:
        return mt + ph - (v - y0) / (y1 - y0) * ph

    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
           f'font-family="sans-serif" font-size="11">',
           f'<rect x="{ml}" y="{mt}" width="{pw}" height="{ph}" fill="#fff" stroke="#999"/>']
    for i in range(5):
        fy = y0 + (y1 - y0) * i / 4
        fx = x0 + (x1 - x0) * i / 4
        out.append(f'<line x1="{ml}" x2="{ml + pw}" y1="{Y(fy):.1f}" y2="{Y(fy):.1f}" stroke="#eee"/>')
        out.append(f'<text x="{ml - 4}" y="{Y(fy) + 4:.1f}" text-anchor="end">{_esc(f"{fy:.4g}")}</text>')
        out.append(f'<text x="{X(fx):.1f}" y="{mt + ph + 14}" text-anchor="middle">{_esc(f"{fx:.4g}")}</text>')
    out.append(f'<text x="{ml + pw / 2}" y="{h - 6}" text-anchor="middle">{_esc(xlabel)}</text>')
    out.append(f'<text x="12" y="{mt + ph / 2}" text-anchor="middle" transform="rotate(-90 12 {mt + ph / 2})">'
               f'{_esc(ylabel)}</text>')
    for name, ps, color, line in series:
        if line and len(ps) > 1:
            d = " ".join(f"{X(x):.1f},{Y(y):.1f}" for x, y in ps)
            out.append(f'<polyline fill="none" stroke="{color}" stroke-width="2" points="{d}"><title>{_esc(name)}'
                       f'</title></polyline>')
        elif not line:
            for x, y in ps:
                out.append(f'<circle cx="{X(x):.1f}" cy="{Y(y):.1f}" r="3.5" fill="{color}" fill-opacity="0.8">'
                           f'<title>{_esc(name)}: ({x:.6g}, {y:.6g})</title></circle>')
    out.append("</svg>")
    return "".join(out)


def _report_html(project: "Project", cell, problem: dict, history: list[dict], best: dict | None,
                 best_dp: str | None, paths: dict, status: str, started: float, run_id: str) -> str:
    prj = project
    obj = problem.get("objective") or {}
    opid = obj.get("pid")
    stx = {"done": "Tamamlandı", "stopped": "Durduruldu", "failed": "Başarısız", "budget": "Bütçe doldu"}
    parts = ["<!DOCTYPE html><html lang='tr'><head><meta charset='utf-8'>",
             f"<title>Tasarım Keşfi raporu — {_esc(cell.title or cell.uid)}</title><style>",
             "body{font-family:Segoe UI,sans-serif;margin:24px;color:#222}table{border-collapse:collapse;"
             "font-size:12px}td,th{border:1px solid #ccc;padding:3px 6px;text-align:right}th{background:#f0f0f0}"
             "td.l,th.l{text-align:left}tr.best td{background:#e6f4ea;font-weight:600}tr.bad td{color:#999}"
             "h2{border-bottom:2px solid #2b6cb0;padding-bottom:2px;margin-top:28px}.grid{display:flex;"
             "flex-wrap:wrap;gap:12px}code{background:#f6f6f6;padding:1px 4px}</style></head><body>",
             f"<h1>Tasarım Keşfi raporu — {_esc(cell.uid)} {_esc(cell.title or '')}</h1>",
             f"<p>Proje: <b>{_esc(prj.name)}</b> · Çalıştırma: {_esc(run_id)} · Başlangıç: "
             f"{_esc(time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(started)))} · Durum: "
             f"<b>{_esc(stx.get(status, status))}</b> · Değerlendirme: {len(history)} "
             f"({sum(1 for r in history if r.get('cached'))} önbellekten)</p>"]
    # problem
    parts.append("<h2>Problem tanımı</h2><table><tr><th class='l'>Öğe</th><th class='l'>Tanım</th></tr>")
    parts.append(f"<tr><td class='l'>Yöntem</td><td class='l'>{_esc(problem.get('method'))}</td></tr>")
    if opid:
        parts.append(f"<tr><td class='l'>Amaç</td><td class='l'>{_esc(obj.get('goal'))} {_esc(opid)} "
                     f"{_esc(obj.get('name'))} [{_esc(obj.get('unit'))}]</td></tr>")
    for pid, v in problem.get("variables", {}).items():
        parts.append(f"<tr><td class='l'>Değişken {_esc(pid)}</td><td class='l'>{_esc(v.get('name'))} ∈ "
                     f"[{_esc(v.get('lo'))}, {_esc(v.get('hi'))}] {_esc(v.get('unit'))}"
                     + (f" (x0 = {_esc(v.get('x0'))})" if v.get("x0") is not None else "") + "</td></tr>")
    for k in problem.get("constraints", []):
        parts.append(f"<tr><td class='l'>Kısıt</td><td class='l'>{_esc(k['pid'])} {_esc(k.get('name'))} "
                     f"{_esc(k['op'])} {_esc(k['value'])}"
                     + (f" — ister {_esc(k['req_id'])}" if k.get("req_id") else "") + "</td></tr>")
    parts.append(f"<tr><td class='l'>Bütçe</td><td class='l'>{_esc(problem.get('max_evals'))}</td></tr></table>")
    # en iyi
    parts.append("<h2>En iyi nokta</h2>")
    if best:
        parts.append(f"<p>Değerlendirme #{_esc(best.get('eval'))}"
                     + (f" · Tasarım noktası <b>{_esc(best_dp)}</b>" if best_dp else "") + "</p><table>"
                     "<tr><th class='l'>Parametre</th><th class='l'>Ad</th><th>Değer</th><th class='l'>Birim</th></tr>")
        for pid, p in prj.parameters.items():
            parts.append(f"<tr><td class='l'>{_esc(pid)}</td><td class='l'>{_esc(p.name)}</td>"
                         f"<td>{_esc(best.get(pid))}</td><td class='l'>{_esc(p.unit)}</td></tr>")
        parts.append("</table>")
    else:
        parts.append("<p><i>Uygun nokta yok.</i></p>")
    # dosyalar
    if paths:
        parts.append("<h2>En iyi dosyalar</h2><table><tr><th class='l'>Öğe</th><th class='l'>Yol</th></tr>")
        for k, v in paths.items():
            uri = Path(v).as_uri() if Path(v).is_absolute() else v
            parts.append(f"<tr><td class='l'>{_esc(k)}</td><td class='l'><a href='{_esc(uri)}'><code>{_esc(v)}"
                         f"</code></a></td></tr>")
        parts.append("</table>")
    # grafikler
    good = [r for r in history if r.get("ok") and isinstance(r.get("objective"), (int, float))]
    if opid and good:
        parts.append("<h2>Yakınsama</h2>")
        sign = -1.0 if obj.get("goal") == "max" else 1.0
        feas = [(float(r["eval"]), float(r["objective"])) for r in good if r.get("feasible")]
        infeas = [(float(r["eval"]), float(r["objective"])) for r in good if not r.get("feasible")]
        run: list[tuple[float, float]] = []
        cur = None
        for r in sorted((r for r in good if r.get("feasible")), key=lambda r: r["eval"]):
            y = float(r["objective"])
            if cur is None or sign * y < sign * cur:
                cur = y
            run.append((float(r["eval"]), cur))
        if run and history:
            run.append((float(max(r["eval"] for r in history)), run[-1][1]))
        parts.append(_svg_xy([("en iyi", run, "#2b6cb0", True), ("uygun", feas, "#38a169", False),
                              ("kısıt ihlali", infeas, "#e53e3e", False)],
                             "değerlendirme", f"{opid} {obj.get('name', '')}"))
        parts.append("<p style='font-size:11px'>Mavi çizgi: şu ana kadarki en iyi; yeşil: uygun; kırmızı: kısıt "
                     "ihlali.</p><h2>Değişken – amaç</h2><div class='grid'>")
        for pid, v in problem.get("variables", {}).items():
            ok_pts = [(float(r[pid]), float(r["objective"])) for r in good if r.get("feasible")
                      and isinstance(r.get(pid), (int, float))]
            bad_pts = [(float(r[pid]), float(r["objective"])) for r in good if not r.get("feasible")
                       and isinstance(r.get(pid), (int, float))]
            bp = [(float(best[pid]), float(best[opid]))] if best and isinstance(best.get(pid), (int, float)) \
                and isinstance(best.get(opid), (int, float)) else []
            parts.append(_svg_xy([("uygun", ok_pts, "#38a169", False), ("kısıt ihlali", bad_pts, "#e53e3e", False),
                                  ("en iyi", bp, "#2b6cb0", False)],
                                 f"{pid} {v.get('name', '')}", f"{opid}", w=380, h=260))
        parts.append("</div>")
    # geçmiş
    pids = list(prj.parameters)
    parts.append("<h2>Değerlendirme geçmişi</h2><table><tr><th>#</th><th>Başarılı</th><th>Uygun</th>"
                 "<th>Süre [s]</th><th class='l'>DP</th>"
                 + "".join(f"<th>{_esc(pid)}<br>{_esc(prj.parameters[pid].name)}</th>" for pid in pids)
                 + "<th class='l'>İleti</th></tr>")
    beval = best.get("eval") if best else None
    for r in history:
        cls = "best" if beval is not None and r.get("eval") == beval else ("bad" if not r.get("ok") else "")
        parts.append(f"<tr class='{cls}'><td>{_esc(r.get('eval'))}</td><td>{'evet' if r.get('ok') else 'hayır'}"
                     f"</td><td>{'evet' if r.get('feasible') else 'hayır'}</td>"
                     f"<td>{'önb.' if r.get('cached') else _esc(r.get('duration_s'))}</td>"
                     f"<td class='l'>{_esc(r.get('dp_name'))}</td>"
                     + "".join(f"<td>{_esc(r.get(pid))}</td>" for pid in pids)
                     + f"<td class='l'>{_esc(r.get('message') or '')}</td></tr>")
    parts.append("</table><p style='font-size:11px;color:#777'>MiHAD — Tasarım Keşfi</p></body></html>")
    return "".join(parts)


def _collect_files(files: dict, info: dict) -> None:
    """Aşama bildiriminden (uptodate) en iyi dosya yolları anahtarlarını topla (ilk hücre kazanır)."""
    ct = info.get("cell_type")
    outs = info.get("outputs") or {}
    for ok_key, key in _FILE_KEYS.get(ct, ()):
        v = outs.get(ok_key)
        if isinstance(v, str) and v and key not in files:
            files[key] = v
    if ct == "results" and info.get("workdir") and "results_dir" not in files:
        files["results_dir"] = info["workdir"]


def _remap(files: dict, src: str, dst: str) -> dict:
    s = src.replace("\\", "/").rstrip("/")
    out = {}
    for k, v in files.items():
        vv = str(v).replace("\\", "/")
        if vv == s or vv.startswith(s + "/"):
            out[k] = str(Path(dst).joinpath(*[x for x in vv[len(s):].split("/") if x]))
        else:
            out[k] = v
    return out


def best_paths(project: "Project", cell_uid: str) -> dict:
    """En iyi değerlendirmenin dosyaları (en_iyi/ kopyası varsa oradan). Var olmayan anahtar eklenmez.

    Anahtarlar: geometry_pcad, geometry_step, mesh_case, mesh_cfg, setup_case, solution_case, solution_log,
    results_dir, dir.
    """
    c = project.get_cell(cell_uid)
    out = c.outputs or {}
    files = dict(out.get("best_files") or {})
    bdir = out.get("best_dir")
    if not files:
        st = (read_run(project, cell_uid).get("status") or {})
        files = dict(st.get("best_paths") or {})
        bdir = bdir or st.get("best_dir")
    if bdir:
        files.setdefault("dir", bdir)
    return {k: str(v) for k, v in files.items() if isinstance(v, str) and v and Path(v).exists()}


def apply_best(project: "Project", cell_uid: str) -> str:
    """En iyi noktayı geçerli tasarım (DP0) yap; değişen hücreler güncelleme gerekli olur. DP adını döndürür.

    En iyi DP tabloda yoksa (insert_best=False) değişken değerleri doğrudan DP0'a yazılır ve "" döner.
    """
    c = project.get_cell(cell_uid)
    out = c.outputs or {}
    name = out.get("best_design_point")
    with project.lock:
        if name and any(d.name == name for d in project.design_points):
            project.set_current_design_point(name)
            project.emit("dx_progress", cell=c.uid, cid=c.cid, phase="applied", best_dp=name)
            return name
        best = out.get("best")
        if not best:
            raise ValueError("En iyi nokta yok")
        for pid in (c.settings or {}).get("variables", {}):
            p = project.find_parameter(pid)
            if p.direction == "input" and best.get(p.id) is not None and best[p.id] != p.value:
                project.set_parameter(p.id, best[p.id])
    return ""


def _var_info(project: "Project", rng: Ranges, x0: dict | None = None) -> dict:
    out = {}
    for pid, (lo, hi) in rng.items():
        p = project.parameters[pid]
        x = (x0 or {}).get(pid)
        out[pid] = {"name": p.name, "unit": p.unit, "lo": float(lo), "hi": float(hi),
                    "x0": float(x) if isinstance(x, (int, float)) else None}
    return out


_PARENT_STALE = "Üst hücre güncel değil"      # update.py: üst hücre başarısızsa alt hücrenin aşama iletisi


def _stage_handler(mon: "_RunMonitor", n: int, files: dict, msgs: list[str]) -> Callable[[dict], None]:
    def cb(info: dict) -> None:
        if info.get("state") == "uptodate":
            _collect_files(files, info)
        if info.get("state") == "failed" and info.get("message") and info.get("message") != _PARENT_STALE:
            # alt hücrelerin "Üst hücre güncel değil" yinelemesi kök nedeni (ör. A2 mesher hatası) ezmesin
            msgs.append(f"{info.get('cell')}: {info.get('message')}")
        mon.emit("stage", eval=n, cell=info.get("cell"), stage_cid=info.get("cid"), cell_type=info.get("cell_type"),
                 state=info.get("state"), message=info.get("message", ""), log=info.get("log"))
    return cb


def run_doe(project: "Project", updater: "Updater", cell_uid: str,
            cancel: threading.Event | None = None, run: bool | None = None) -> bool:
    """DOE hücresini çalıştır: noktaları üret, (run ise) güncelle, sonuç tablosunu outputs'a yaz.

    Çalıştırmada dx_progress olayları ve run/ kayıtları (docs/DX_IZLEME.md) üretilir; amaç yoktur.
    """
    c = project.get_cell(cell_uid)
    cancel = cancel or updater.cancel_event
    with project.lock:
        project._set_state(c, CellState.PENDING, "")
    try:
        dps = generate_doe(project, c.cid)
    except Exception as exc:  # noqa: BLE001
        with project.lock:
            project._set_state(c, CellState.ATTENTION, str(exc))
        return False
    names = [d.name for d in dps]
    run = c.settings.get("run", True) if run is None else run
    ok = True
    extra: dict = {}
    if run:
        st = dict(c.settings)
        with project.lock:
            rng = _ranges_from(project, st.get("ranges", {}))
            keep_dp = updater._get_settings().keep_dp_files
            problem = {"method": st.get("method", "full_factorial"), "objective": None,
                       "variables": _var_info(project, rng), "constraints": [], "max_evals": len(names)}
            mon = _RunMonitor(project, c, problem, len(names), "all" if keep_dp else "none", resume=False,
                              restart=False)
        mon.emit("start", method=problem["method"], objective=None, variables=problem["variables"],
                 constraints=[], max_evals=len(names), keep=mon.keep, started_at=mon.started, run_dir=str(mon.dir),
                 kind="doe", cached_available=0, archived=None)
        res: dict[str, bool] = {}
        for i, n in enumerate(names, 1):
            if cancel.is_set():
                break
            dp = project.get_design_point(n)
            edir = str(project.dir / dp_dirname(n))
            with project.lock:
                inputs = {pid: dp.values.get(pid) for pid in rng}
            mon.emit("eval_start", eval=i, inputs=inputs, dp_name=n, eval_dir=edir, cached=False)
            files: dict = {}
            msgs: list[str] = []
            t0 = time.time()
            try:
                r = updater.run_design_point(dp, cancel, None, on_stage=_stage_handler(mon, i, files, msgs))
            except Exception as exc:  # noqa: BLE001
                r = False
                msgs.append(str(exc))
            res[n] = r
            with project.lock:
                vals = dict(dp.values)
            row: dict = {"eval": i, "ok": bool(r), "feasible": bool(r), "score": None, "objective": None,
                         "duration_s": round(time.time() - t0, 4), "dp_name": n,
                         "eval_dir": edir if Path(edir).exists() else "",
                         "message": "İptal edildi" if cancel.is_set() and not r else "; ".join(msgs[-3:]),
                         "violations": {}, "files": files, "cached": False}
            row.update({pid: vals.get(pid) for pid in project.parameters})
            row = _clean(row)
            mon.record(row)
            mon.emit("eval_end", eval=i, row=row, best=None, **mon.timing())
            project.emit("design_points")
        ok = bool(res) and all(res.get(n, False) for n in names)
        status = "stopped" if cancel.is_set() else ("done" if ok else "failed")
        report = mon.write_report(status, None, None, {})
        mon.emit("end", status=status, best=None, best_dp=None, best_dir=None, report=report,
                 csv=str(mon.csv_path), best_paths={})
        extra = {"run_dir": str(mon.dir), "report": report, "csv": str(mon.csv_path), "status": status}
    with project.lock:
        c.outputs = {"design_points": names, "table": _table(project, names), **extra}
        if cancel is not None and cancel.is_set():
            project._set_state(c, CellState.INTERRUPTED, "İptal edildi")
        else:
            project._set_state(c, CellState.UP_TO_DATE if ok else CellState.FAILED,
                               "" if ok else "Bazı tasarım noktaları başarısız")
    project.emit("design_points")
    return ok


# --------------------------------------------------------------------------- optimizasyon

class _Stop(Exception):
    pass


def nelder_mead(f: Callable[[list[float]], float], x0: Sequence[float], step: float = 0.25,
                max_evals: int = 200, xtol: float = 1e-4, ftol: float = 1e-8) -> tuple[list[float], float]:
    """Saf Python Nelder–Mead (sınırlar çağıran tarafından [0,1]'e kırpılır)."""
    n = len(x0)
    pts = [list(map(float, x0))]
    for i in range(n):
        p = list(map(float, x0))
        p[i] = p[i] + step if p[i] + step <= 1.0 else p[i] - step
        pts.append(p)
    vals = [f(p) for p in pts]
    evals = len(pts)
    a, g, r, s = 1.0, 2.0, 0.5, 0.5
    while evals < max_evals:
        order = sorted(range(n + 1), key=lambda i: vals[i])
        pts = [pts[i] for i in order]
        vals = [vals[i] for i in order]
        if max(abs(vals[i] - vals[0]) for i in range(1, n + 1)) <= ftol and \
                max(abs(pts[i][j] - pts[0][j]) for i in range(1, n + 1) for j in range(n)) <= xtol:
            break
        cen = [sum(p[j] for p in pts[:-1]) / n for j in range(n)]
        xr = [cen[j] + a * (cen[j] - pts[-1][j]) for j in range(n)]
        fr = f(xr)
        evals += 1
        if fr < vals[0]:
            xe = [cen[j] + g * (xr[j] - cen[j]) for j in range(n)]
            fe = f(xe)
            evals += 1
            pts[-1], vals[-1] = (xe, fe) if fe < fr else (xr, fr)
        elif fr < vals[-2]:
            pts[-1], vals[-1] = xr, fr
        else:
            xc = [cen[j] + r * (pts[-1][j] - cen[j]) for j in range(n)]
            fc = f(xc)
            evals += 1
            if fc < vals[-1]:
                pts[-1], vals[-1] = xc, fc
            else:
                for i in range(1, n + 1):
                    pts[i] = [pts[0][j] + s * (pts[i][j] - pts[0][j]) for j in range(n)]
                    vals[i] = f(pts[i])
                    evals += 1
    i = min(range(n + 1), key=lambda k: vals[k])
    return pts[i], vals[i]


def _check(op: str, v: float, lim: float) -> float:
    """Kısıt ihlal miktarı (0 = sağlanıyor)."""
    if op in ("<=", "<"):
        return max(0.0, v - lim)
    if op in (">=", ">"):
        return max(0.0, lim - v)
    if op in ("==", "="):
        return abs(v - lim)
    raise ValueError(f"Bilinmeyen kısıt işleci: {op}")


def run_optimization(project: "Project", updater: "Updater", cell_uid: str,
                     cancel: threading.Event | None = None) -> bool:
    """Doğrudan optimizasyon: her değerlendirme geçici bir DP (opt<N>, dizin dp_opt<N>) olarak Updater ile çalışır.

    İzleme (docs/DX_IZLEME.md): dx_progress olayları, run/ kayıtları, keep (best/all/none), en_iyi/ kopyası,
    aynı problem imzasıyla sürdürme (history.jsonl önbelleği; ``restart: true`` → run_<zaman>/ arşivi).
    """
    c = project.get_cell(cell_uid)
    st = dict(c.settings)
    cancel = cancel or updater.cancel_event
    try:
        obj = project.find_parameter(st["objective"]).id
        var = _ranges_from(project, st.get("variables", {}))
        user_cons = [{"pid": project.find_parameter(k["pid"]).id, "op": k.get("op", "<="), "value": float(k["value"])}
                     for k in st.get("constraints", [])]
        req_info = None
        from . import requirements as _rq
        if st.get("requirements_as_constraints", True) and _rq.requirement_cells(project):
            with project.lock:
                auto = _rq.auto_constraints(project)
            merged = _rq.merge_constraints(user_cons, auto)
            ids = sorted({x for a in auto for x in str(a.get("req_id", "")).split(", ") if x})
            req_info = {"n": len(auto), "ids": ids}
        else:
            merged = user_cons
        cons = [(k["pid"], k["op"], float(k["value"])) for k in merged]
        cons_req = {(k["pid"], k["op"]): k.get("req_id", "") for k in merged}
        keep = str(st.get("keep", "best")).lower()
        if keep not in KEEP_MODES:
            raise ValueError(f"keep: {keep!r} (best/all/none)")
    except Exception as exc:  # noqa: BLE001
        with project.lock:
            project._set_state(c, CellState.ATTENTION, f"Eksik optimizasyon ayarı: {exc}")
        return False
    goal = st.get("goal", "min")
    sign = -1.0 if goal == "max" else 1.0
    method = st.get("method", "nelder-mead")
    if method == "vekil-bo":
        from . import dx_bo
        max_evals = dx_bo.max_evals_of(st)              # null = sınırsız (durma: durgunluk ya da kullanıcı)
    else:
        max_evals = int(st.get("max_evals", 60))
    tol = float(st.get("tol", 1e-4))
    keys = list(var)
    lo = [var[k][0] for k in keys]
    hi = [var[k][1] for k in keys]
    x0_raw = st.get("x0", {})
    steps: dict[str, float] = {}
    for k_, s_ in (st.get("steps") or {}).items():     # imalat ızgarası: değerler bu adımın katlarına yuvarlanır
        try:
            steps[project.find_parameter(k_).id] = float(s_)
        except KeyError:
            pass

    def to_real(u: Sequence[float]) -> dict[str, float]:
        # float(): scipy numpy sayıları verir; motorlara (ör. persistCAD --set) "np.float64(..)" gitmesin
        out = {k: float(lo[i] + (hi[i] - lo[i]) * min(1.0, max(0.0, float(u[i])))) for i, k in enumerate(keys)}
        if steps:
            from .dx_bo import snap
            out = {k: float(snap(v, steps.get(k), lo[i], hi[i])) for i, (k, v) in enumerate(out.items())}
        return out

    x0 = []
    for i, k in enumerate(keys):
        if k in x0_raw and hi[i] > lo[i]:
            x0.append((float(x0_raw[k]) - lo[i]) / (hi[i] - lo[i]))
        else:
            x0.append(0.5)
    total = max_evals
    if method == "vekil-bo" and max_evals >= 10 ** 9:     # sınırsız: ilerleme başlangıç taramasına göre
        total = int(st.get("initial") or 2 * len(keys) + 2)
    if method == "scan":
        total = min(max_evals, int(st.get("scan_levels", 5)) ** len(keys))

    with project.lock:
        op = project.parameters[obj]
        problem = {"method": method, "max_evals": max_evals,
                   "objective": {"pid": obj, "name": op.name, "unit": op.unit, "goal": goal},
                   "variables": _var_info(project, var, {k: to_real(x0)[k] for k in keys}),
                   "constraints": [{"pid": pid, "name": project.parameters[pid].name, "op": o, "value": v,
                                    **({"req_id": cons_req[(pid, o)]} if cons_req.get((pid, o)) else {})}
                                   for pid, o, v in cons]}
        if req_info:
            problem["requirements"] = req_info
        mon = _RunMonitor(project, c, problem, total, keep, resume=True, restart=bool(st.get("restart", False)))
        if st.get("restart"):
            c.settings.pop("restart", None)      # tek seferlik: sonraki Çalıştır yine sürdürür
        project._set_state(c, CellState.PENDING, "")

    def key_of(vals: dict) -> tuple:
        return tuple(round(float(vals[k]), 12) for k in keys)

    resume_cache: dict[tuple, dict] = {}
    for r in mon.cached:
        try:
            resume_cache.setdefault(key_of(r), r)
        except (KeyError, TypeError, ValueError):
            continue
    mon.emit("start", method=method, objective=problem["objective"], variables=problem["variables"],
             constraints=problem["constraints"], max_evals=max_evals, keep=keep, started_at=mon.started,
             run_dir=str(mon.dir), kind="optimization", cached_available=len(resume_cache), archived=mon.archived,
             requirements=problem.get("requirements"))

    history = mon.history
    cache: dict[tuple, float] = {}
    best_ref: list[dict | None] = [None]
    flags = {"budget": False}

    def is_better(row: dict) -> bool:
        b = best_ref[0]
        return bool(row.get("ok") and row.get("feasible")) and (b is None or row["score"] < b["score"])

    def drop_dir(d: str | None) -> None:
        if d and keep != "all":
            shutil.rmtree(d, ignore_errors=True)

    def accept(row: dict) -> None:
        if is_better(row):
            old = best_ref[0]
            best_ref[0] = row
            if keep == "best" and old is not None and old.get("eval_dir") != row.get("eval_dir"):
                drop_dir(old.get("eval_dir"))
                old["eval_dir"] = ""
        elif keep == "best" and row.get("eval_dir") and (best_ref[0] is None
                                                         or best_ref[0].get("eval_dir") != row.get("eval_dir")):
            drop_dir(row.get("eval_dir"))
            if not row.get("cached"):
                row["eval_dir"] = ""

    def dp_name_for(n: int) -> str:
        name, i = f"opt{n}", 0
        used = {r.get("dp_name") for r in mon.cached} | {r.get("dp_name") for r in history}
        while name in used or (project.dir / dp_dirname(name)).exists():
            i += 1
            name = f"opt{n}_{i}"
        return name

    def f(u: Sequence[float]) -> float:
        if cancel.is_set():
            raise _Stop()
        real = to_real(u)
        key = key_of(real)
        if key in cache:
            return cache[key]
        if len(history) >= max_evals:
            flags["budget"] = True
            raise _Stop()
        n = len(history) + 1
        hit = resume_cache.pop(key, None)
        if hit is not None:
            row = dict(hit)
            row.update({"eval": n, "cached": True})
            mon.emit("eval_start", eval=n, inputs=real, dp_name=row.get("dp_name"), eval_dir=row.get("eval_dir"),
                     cached=True)
            accept(row)
            mon.record(row, persist=False)
            mon.emit("eval_end", eval=n, row=row, best=best_ref[0], **mon.timing())
            cache[key] = float(row["score"]) if isinstance(row.get("score"), (int, float)) else 1e30
            return cache[key]
        name = dp_name_for(n)
        edir = str(project.dir / dp_dirname(name))
        mon.emit("eval_start", eval=n, inputs=real, dp_name=name, eval_dir=edir, cached=False)
        files: dict = {}
        msgs: list[str] = []
        t0 = time.time()
        try:
            ok, vals = updater.evaluate(real, name=name, cancel=cancel, keep_files=keep != "none",
                                        on_stage=_stage_handler(mon, n, files, msgs))
        except Exception as exc:  # noqa: BLE001 - değerlendirme hatası optimizasyonu durdurmaz
            ok, vals = False, dict(real)
            msgs.append(f"{type(exc).__name__}: {exc}")
        dur = round(time.time() - t0, 4)
        y = vals.get(obj)
        pen = 0.0
        feasible = True
        viol_d: dict[str, float] = {}
        for pid, op_, lim in cons:
            v = vals.get(pid)
            viol = _check(op_, float(v), lim) if isinstance(v, (int, float)) else math.inf
            viol_d[pid] = viol
            if viol > 0:
                feasible = False
            pen += viol
        if not ok or not isinstance(y, (int, float)):
            score = 1e30
        else:
            score = sign * float(y) + 1e6 * pen
        stopped = cancel.is_set() and not ok
        msg = "İptal edildi" if stopped else ("; ".join(msgs[-3:]) if msgs else ("" if ok else "Güncelleme başarısız"))
        row: dict = {"eval": n, "ok": bool(ok), "feasible": bool(feasible), "score": score,
                     "objective": float(y) if ok and isinstance(y, (int, float)) else None, "duration_s": dur,
                     "dp_name": name, "eval_dir": edir if Path(edir).exists() else "", "message": msg,
                     "violations": viol_d, "files": files, "cached": False}
        row.update({pid: vals.get(pid) for pid in project.parameters})
        row = _clean(row)
        if stopped:   # yarım değerlendirme kaydedilmez/önbelleğe girmez
            shutil.rmtree(edir, ignore_errors=True)
            row["eval_dir"] = ""
            mon.emit("eval_end", eval=n, row=row, best=best_ref[0], **mon.timing())
            raise _Stop()
        accept(row)
        mon.record(row)
        mon.emit("eval_end", eval=n, row=row, best=best_ref[0], **mon.timing())
        cache[key] = score
        return score

    interrupted = False
    try:
        if method == "vekil-bo":
            from . import dx_bo
            with project.lock:
                pnames = [project.parameters[k].name for k in keys]

            def ev(u: list[float]) -> dict | None:
                n_before = len(history)
                f(u)                                   # _Stop (bütçe/iptal) yukarıya geçer
                if len(history) > n_before:
                    return history[-1]
                key = key_of(to_real(u))
                return next((r for r in history if key_of(r) == key), None)

            res = dx_bo.run(st, keys, pnames, lo, hi, cons, obj, sign, ev, lambda: list(history), cancel,
                            lambda t: updater.log("info", f"[{c.uid}] {t}"), mon.dir)
            if res == "stopped":
                raise _Stop()
            flags["budget"] = len(history) >= max_evals
            flags["stalled"] = res == "stalled"
        elif method == "scan":
            n = int(st.get("scan_levels", 5))
            for combo in itertools.product(*[_lin(0.0, 1.0, n) for _ in keys]):
                f(list(combo))
        elif method == "nelder-mead":
            try:
                from scipy.optimize import minimize  # type: ignore
            except ImportError:
                nelder_mead(f, x0, max_evals=max_evals, xtol=tol, ftol=tol * 1e-2)
            else:
                n = len(x0)
                simplex = [list(x0)] + [[x0[j] + (0.25 if j == i and x0[j] + 0.25 <= 1 else
                                                  (-0.25 if j == i else 0.0)) for j in range(n)] for i in range(n)]
                minimize(lambda u: f(list(u)), x0, method="Nelder-Mead", bounds=[(0.0, 1.0)] * n,
                         options={"maxfev": max_evals, "xatol": tol, "fatol": tol * 1e-2,
                                  "initial_simplex": simplex})
            flags["budget"] = flags["budget"] or len(history) >= max_evals
        else:
            nelder_mead(f, x0, max_evals=max_evals, xtol=tol, ftol=tol * 1e-2)
            flags["budget"] = flags["budget"] or len(history) >= max_evals
    except _Stop:
        interrupted = cancel.is_set()
    except Exception as exc:  # noqa: BLE001 - beklenmeyen optimizer hatası: kayıtlar yine yazılır
        updater.log("error", f"[{c.uid}] Optimizasyon hatası: {exc}")
        flags["error"] = str(exc)

    best = best_ref[0]
    status = "stopped" if interrupted else ("failed" if best is None or flags.get("error")
                                           else ("budget" if flags["budget"] else "done"))
    # en iyi dizin -> <dx hücre dizini>/en_iyi/
    bdir_path = project.cell_dir(c.cid) / BEST_DIRNAME
    best_files: dict = {}
    bdir: str | None = None
    if best is not None:
        src = best.get("eval_dir")
        best_files = dict(best.get("files") or {})
        if src and Path(src).is_dir():
            shutil.rmtree(bdir_path, ignore_errors=True)
            try:
                shutil.copytree(src, bdir_path)
                bdir = str(bdir_path)
                best_files = _remap(best_files, src, bdir)
            except OSError as exc:
                updater.log("warning", f"[{c.uid}] en_iyi kopyalanamadı: {exc}")
                bdir = src
        if bdir:
            best_files["dir"] = bdir
        best_files = {k: v for k, v in best_files.items() if Path(v).exists()}
    with project.lock:
        out: dict = {"history": history, "evaluations": len(history), "objective": obj, "goal": goal,
                     "best": best, "status": status, "run_dir": str(mon.dir), "csv": str(mon.csv_path),
                     "best_dir": bdir, "best_files": best_files, "keep": keep}
        best_dp = None
        if best is not None and st.get("insert_best", True):
            src = c.cid
            for dp in [d for d in project.design_points if d.source == src]:
                project.remove_design_point(dp.name)
            dp = project.add_design_point({k: best[k] for k in keys}, source=src)
            dp.values.update({pid: best.get(pid) for pid in project.parameters})
            dp.state = "uptodate"
            out["best_design_point"] = best_dp = dp.name
    report = mon.write_report(status, best, best_dp, best_files)
    with project.lock:
        out["report"] = report
        c.outputs = out
        if interrupted:
            project._set_state(c, CellState.INTERRUPTED, "İptal edildi")
        elif best is None:
            project._set_state(c, CellState.FAILED, flags.get("error") or "Uygun (kısıtları sağlayan) nokta bulunamadı")
        else:
            project._set_state(c, CellState.UP_TO_DATE, f"En iyi {obj} = {best.get(obj)}")
    mon.emit("end", status=status, best=best, best_dp=best_dp, best_dir=bdir, report=report, csv=str(mon.csv_path),
             best_paths=best_files, message=flags.get("error", ""))
    project.emit("design_points")
    return best is not None and not interrupted and not flags.get("error")


def run_dx_cell(project: "Project", updater: "Updater", cell_uid: str,
                cancel: threading.Event | None = None) -> bool:
    c = project.get_cell(cell_uid)
    if c.type == CellType.DOE:
        return run_doe(project, updater, cell_uid, cancel)
    return run_optimization(project, updater, cell_uid, cancel)
