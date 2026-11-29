"""Optimizasyon / DOE canlı izleme: olay durumu (RunState), çözücü günlüğü kuyruk okuyucu (LogTail),
iş parçacığı köprüsü (DxMonitorHub). Sözleşme: docs/DX_IZLEME.md.

* Çekirdek ``project.emit("dx_progress", payload)`` olayını İŞÇİ iş parçacığından yayar. ProjectController bu olayı
  ``DxMonitorHub.post`` ile kilitli bir kuyruğa koyar; hub, ``QueuedConnection`` ile ana iş parçacığında kuyruğu boşaltır,
  hücre başına ``RunState``'i günceller ve ``changed(uid)`` sinyalini en çok ~8 Hz'de (birleştirerek) yayar.
  Arayüz öğelerine işçi iş parçacığından asla dokunulmaz.
* Ekran kapalıyken başlayan/biten çalışmalar ``<dx hücre dizini>/run/status.json`` + ``history.jsonl``'den doldurulur;
  ``run/`` yoksa (eski projeler) hücrenin ``outputs.history`` kaydından.
"""
from __future__ import annotations

import json
import math
import re
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Qt, QTimer, Signal

STATUS_TEXT = {"idle": "Başlatılmadı", "running": "Çalışıyor", "done": "Tamamlandı", "stopped": "Durduruldu",
               "failed": "Başarısız", "budget": "Bütçe doldu", "stale": "Yarıda kaldı"}
STAGE_ORDER = ["geometry", "mesh", "setup", "solution", "results"]
STAGE_TITLE = {"geometry": "Geometri", "mesh": "Ağ", "setup": "Kurulum", "solution": "Çözüm", "results": "Sonuçlar"}
METHOD_TEXT = {"nelder-mead": "Nelder–Mead (SciPy)", "nelder-mead-py": "Nelder–Mead (yerleşik)",
               "scan": "Tarama (ızgara)", "full_factorial": "Tam faktöriyel", "lhs": "Latin hiperküp (LHS)",
               "ccd": "Merkez-kompozit (CCD)"}
_ROW_META = {"eval", "ok", "feasible", "score", "objective", "duration_s", "dp_name", "eval_dir", "message",
             "violations", "cached", "inputs", "files"}


def _f(v) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def fmt_num(v, digits=5) -> str:
    x = _f(v)
    if x is None:
        return "—" if v is None else str(v)
    if x == 0:
        return "0"
    if abs(x) >= 1e6:
        return f"{x:.{max(1, digits - 2)}e}"
    return f"{x:.{digits}g}"


def fmt_duration(s) -> str:
    x = _f(s)
    if x is None or x < 0:
        return "—"
    x = int(round(x))
    if x < 60:
        return f"{x} sn"
    m, sec = divmod(x, 60)
    if m < 60:
        return f"{m} dk {sec:02d} sn"
    h, m = divmod(m, 60)
    return f"{h} sa {m:02d} dk"


def fmt_eta(s) -> str:
    x = _f(s)
    if x is None:
        return "—"
    if x < 60:
        return f"~{max(1, int(round(x)))} sn"
    if x < 3600:
        return f"~{int(round(x / 60))} dk"
    return f"~{x / 3600:.1f} sa"


# =========================================================================== çalışma durumu
class RunState:
    """Tek bir DX hücresinin (son) çalışmasının arayüz tarafı özeti. Qt'siz; yalnız ana iş parçacığında değişir."""

    def __init__(self, cell: str = ""):
        self.cell = cell
        self.kind = "optimization"
        self.run_id = ""
        self.method = ""
        self.objective: dict = {}
        self.variables: dict[str, dict] = {}
        self.constraints: list[dict] = []
        self.requirements: dict = {}               # {"n": kısıt sayısı, "ids": [IST-…]} (İsterler'den otomatik)
        self.max_evals = 0
        self.keep = "best"
        self.started_at: float | None = None
        self.run_dir = ""
        self.status = "idle"
        self.rows: list[dict] = []
        self.best: dict | None = None
        self.current: dict | None = None          # {"eval","inputs","dp_name","eval_dir","cached","stages","t0"}
        self.elapsed_s: float | None = None
        self.mean_eval_s: float | None = None
        self.eta_s: float | None = None
        self._eta_t: float | None = None
        self.end: dict = {}
        self.source = ""                           # "events" | "disk" | "outputs"
        self.version = 0
        self.tails: dict[str, Any] = {}            # günlük yolu -> LogTail (arayüz doldurur)

    # ------------------------------------------------------------------ olaylar
    def apply(self, ev: dict) -> str:
        ph = str(ev.get("phase", ""))
        now = time.time()
        if ph == "start":
            self.__init__(self.cell or str(ev.get("cell", "")))
            self.kind = str(ev.get("kind", "optimization"))
            self.run_id = str(ev.get("run_id", ""))
            self.method = str(ev.get("method", ""))
            self.objective = dict(ev.get("objective") or {})
            self.variables = {str(k): dict(v or {}) for k, v in (ev.get("variables") or {}).items()}
            self.constraints = [dict(c) for c in ev.get("constraints") or []]
            self.requirements = dict(ev["requirements"]) if isinstance(ev.get("requirements"), dict) else {}
            self.max_evals = int(ev.get("max_evals") or 0)
            self.keep = str(ev.get("keep", "best"))
            self.started_at = _f(ev.get("started_at")) or now
            self.run_dir = str(ev.get("run_dir") or "")
            self.status = "running"
            self.source = "events"
        elif ph == "eval_start":
            self.status = "running" if self.status in ("idle", "running", "stale") else self.status
            self.current = {"eval": int(ev.get("eval") or len(self.rows) + 1), "inputs": dict(ev.get("inputs") or {}),
                            "dp_name": ev.get("dp_name", ""), "eval_dir": ev.get("eval_dir", ""),
                            "cached": bool(ev.get("cached")), "stages": {}, "t0": now}
        elif ph == "stage":
            cur = self.current
            if cur is None or (ev.get("eval") is not None and int(ev.get("eval")) != cur.get("eval")):
                cur = self.current = {"eval": int(ev.get("eval") or len(self.rows) + 1), "inputs": {},
                                      "dp_name": "", "eval_dir": "", "cached": False, "stages": {}, "t0": now}
            ct = str(ev.get("cell_type", "")).lower()
            st = cur["stages"].setdefault(ct, {})
            st.update({"cell": ev.get("stage_cell") or ev.get("cell_uid") or ev.get("cell", ""),
                       "state": str(ev.get("state", "")), "message": str(ev.get("message", "") or "")})
            if ev.get("log"):
                st["log"] = str(ev["log"])
        elif ph == "eval_end":
            row = dict(ev.get("row") or {})
            if not row.get("ok", True) and str(row.get("message", "")) == "İptal edildi":
                # durdurulan değerlendirme: çekirdek geçmişe yazmıyor (sürdürmede yeniden çözülür)
                if self.current is not None:
                    self.current["done"] = True
                    self.current["cancelled"] = True
                self.version += 1
                return ph
            if "eval" not in row:
                row["eval"] = int(ev.get("eval") or len(self.rows) + 1)
            if self.current and self.current.get("cached"):
                row.setdefault("cached", True)
            self._add_row(row)
            if "best" in ev:
                self.best = dict(ev["best"]) if ev.get("best") else self._compute_best()
            else:
                self.best = self._compute_best()
            self.elapsed_s = _f(ev.get("elapsed_s"))
            self.mean_eval_s = _f(ev.get("mean_eval_s"))
            self.eta_s = _f(ev.get("eta_s"))
            self._eta_t = now
            if self.current is not None:
                self.current["done"] = True
        elif ph == "applied":
            self.end["applied"] = ev.get("best_dp") or "DP0"
        elif ph == "end":
            self.status = str(ev.get("status") or "done")
            if ev.get("best"):
                self.best = dict(ev["best"])
            self.end = {k: ev.get(k) for k in ("best_dp", "best_dir", "report", "csv", "best_paths", "message")
                        if ev.get(k)}
            if self.started_at:
                self.elapsed_s = max(self.elapsed_s or 0.0, now - self.started_at)
            self.eta_s = 0.0
            self._eta_t = now
        else:
            return ""
        self.version += 1
        return ph

    def _add_row(self, row: dict):
        n = int(row.get("eval") or 0)
        for i, r in enumerate(self.rows):
            if int(r.get("eval") or 0) == n:
                self.rows[i] = row
                return
        self.rows.append(row)

    # ------------------------------------------------------------------ türetilmiş
    @property
    def obj_pid(self) -> str:
        return str(self.objective.get("pid") or "")

    @property
    def goal(self) -> str:
        return str(self.objective.get("goal") or "min")

    @property
    def running(self) -> bool:
        return self.status == "running"

    def objective_of(self, row: dict | None):
        if not row:
            return None
        v = row.get("objective")
        if _f(v) is None and self.obj_pid:
            v = row.get(self.obj_pid)
        return _f(v)

    @staticmethod
    def is_good(row: dict) -> bool:
        return bool(row.get("ok", True)) and bool(row.get("feasible", True))

    def _compute_best(self) -> dict | None:
        good = [r for r in self.rows if self.is_good(r) and _f(r.get("score")) is not None]
        if good:
            return min(good, key=lambda r: _f(r.get("score")))
        good = [r for r in self.rows if self.is_good(r) and self.objective_of(r) is not None]
        if not good:
            return None
        sign = -1.0 if self.goal == "max" else 1.0
        return min(good, key=lambda r: sign * self.objective_of(r))

    @property
    def best_eval(self) -> int | None:
        return int(self.best["eval"]) if self.best and self.best.get("eval") is not None else None

    @property
    def n_done(self) -> int:
        return len(self.rows)

    def elapsed(self, now: float | None = None) -> float | None:
        now = time.time() if now is None else now
        if self.running and self.started_at:
            return max(0.0, now - self.started_at)
        if self.elapsed_s is not None:
            return self.elapsed_s
        durs = [_f(r.get("duration_s")) for r in self.rows]
        durs = [d for d in durs if d is not None]
        return sum(durs) if durs else None

    def mean_eval(self) -> float | None:
        if self.mean_eval_s is not None:
            return self.mean_eval_s
        durs = [_f(r.get("duration_s")) for r in self.rows if not r.get("cached")]
        durs = [d for d in durs if d is not None]
        return sum(durs) / len(durs) if durs else None

    def eta(self, now: float | None = None) -> float | None:
        if not self.running:
            return None
        now = time.time() if now is None else now
        if self.eta_s is not None and self._eta_t is not None:
            return max(0.0, self.eta_s - (now - self._eta_t))
        m = self.mean_eval()
        if m is not None and self.max_evals:
            return max(0.0, (self.max_evals - self.n_done) * m)
        return None

    def fraction(self) -> float:
        if not self.max_evals:
            return 1.0 if self.status in ("done", "budget") else 0.0
        if self.status in ("done", "budget"):
            return 1.0
        return max(0.0, min(1.0, self.n_done / self.max_evals))

    def var_label(self, pid: str) -> str:
        v = self.variables.get(pid) or {}
        return f"{pid} {v.get('name', '')}".strip()

    def summary(self) -> str:
        """Durum çubuğu özeti: 'Optimizasyon B1: 5/14 · en iyi P14=0.0038 · ~12 dk kaldı'."""
        kind = "DOE" if self.kind == "doe" else "Optimizasyon"
        s = f"{kind} {self.cell}: {self.n_done}/{self.max_evals or '?'}"
        bv = self.objective_of(self.best)
        if bv is not None and self.obj_pid:
            s += f" · en iyi {self.obj_pid}={fmt_num(bv, 4)}"
        if self.running:
            e = self.eta()
            if e is not None:
                s += f" · {fmt_eta(e)} kaldı"
        else:
            s += f" · {STATUS_TEXT.get(self.status, self.status)}"
        return s

    # ------------------------------------------------------------------ diskten / outputs'tan doldurma
    def load_disk(self, run_dir: Path, busy: bool = False) -> bool:
        """run/status.json + history.jsonl'i doğrudan oku (yollar proje-göreli kalabilir; tercihen load_record)."""
        run_dir = Path(run_dir)
        st_path, hist_path = run_dir / "status.json", run_dir / "history.jsonl"
        if not st_path.is_file() and not hist_path.is_file():
            return False
        st: dict = {}
        try:
            st = json.loads(st_path.read_text(encoding="utf-8-sig")) if st_path.is_file() else {}
        except (OSError, ValueError):
            st = {}
        rows = []
        if hist_path.is_file():
            try:
                for line in hist_path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        r = json.loads(line)
                    except ValueError:
                        continue      # yarıda kesilmiş son satır
                    if isinstance(r, dict):
                        rows.append(r.get("row") if isinstance(r.get("row"), dict) else r)
            except OSError:
                pass
        return self.load_record(st, rows, run_dir, busy)

    def load_record(self, st: dict | None, rows: list, run_dir, busy: bool = False) -> bool:
        """dx.read_run çıktısı (status + history, mutlak yollar) ile doldur."""
        st = dict(st or {})
        if not st and not rows:
            return False
        run_dir = Path(run_dir)
        start = st.get("start") if isinstance(st.get("start"), dict) else st
        self.apply({**start, "phase": "start", "cell": self.cell})
        self.source = "disk"
        for r in rows:
            self._add_row(r)
        self.best = dict(st["best"]) if isinstance(st.get("best"), dict) else self._compute_best()
        self.elapsed_s = _f(st.get("elapsed_s"))
        self.eta_s = _f(st.get("eta_s"))
        self._eta_t = _f(st.get("updated_at")) or time.time()
        self.mean_eval_s = _f(st.get("mean_eval_s"))
        status = str(st.get("status") or ("done" if rows else "idle"))
        if status == "running" and not busy:
            status = "stale"
        self.status = status
        if status in ("running", "stale") and (st.get("current") or st.get("eval")):
            cur = st.get("current") if isinstance(st.get("current"), dict) else {}
            stg = st.get("stage") if isinstance(st.get("stage"), dict) else {}
            stages = {}
            if stg.get("cell_type"):
                stages[str(stg["cell_type"])] = {"cell": stg.get("cell", ""), "state": stg.get("state", ""),
                                                 "message": stg.get("message") or "", "log": stg.get("log") or ""}
            if st.get("current_log") and "solution" not in stages:
                stages["solution"] = {"state": "running", "log": st["current_log"]}
            self.current = {"eval": int(cur.get("eval") or st.get("eval") or len(rows) + 1),
                            "inputs": dict(cur.get("inputs") or {}), "dp_name": cur.get("dp_name") or "",
                            "eval_dir": cur.get("eval_dir") or "", "cached": bool(cur.get("cached")),
                            "t0": time.time(), "stages": stages, "done": status != "running"}
        if st.get("kind"):
            self.kind = str(st["kind"])
        for k in ("best_dp", "best_dir", "report", "csv", "best_paths", "message"):
            if st.get(k):
                self.end[k] = st[k]
        if not self.end.get("report") and (run_dir / "rapor.html").is_file():
            self.end["report"] = str(run_dir / "rapor.html")
        if not self.end.get("csv") and (run_dir / "history.csv").is_file():
            self.end["csv"] = str(run_dir / "history.csv")
        self.run_dir = self.run_dir or str(run_dir)
        self.version += 1
        return True

    def load_outputs(self, cell, project) -> bool:
        """Eski kayıt: hücre ``outputs.history`` + ayarlar (süre bilgisi yok)."""
        out = getattr(cell, "outputs", None) or {}
        st = getattr(cell, "settings", None) or {}
        hist = out.get("history") or []
        if self.source in ("events", "disk") and len(self.rows) >= len(hist):
            return False
        pars = getattr(project, "parameters", {}) or {}
        obj = out.get("objective") or st.get("objective") or ""
        par = pars.get(obj)
        self.objective = {"pid": obj, "name": getattr(par, "name", ""), "unit": getattr(par, "unit", ""),
                          "goal": out.get("goal") or st.get("goal", "min")} if obj else {}
        self.variables = {}
        x0 = st.get("x0") or {}
        for pid, rng in (st.get("variables") or st.get("ranges") or {}).items():
            pp = pars.get(pid)
            try:
                lo, hi = float(rng[0]), float(rng[1])
            except (TypeError, ValueError, IndexError):
                lo = hi = None
            self.variables[pid] = {"name": getattr(pp, "name", ""), "unit": getattr(pp, "unit", ""), "lo": lo,
                                   "hi": hi, "x0": x0.get(pid)}
        self.constraints = []
        for c in st.get("constraints") or []:
            pp = pars.get(c.get("pid"))
            self.constraints.append({**c, "name": getattr(pp, "name", "")})
        self.requirements = dict(st["requirements"]) if isinstance(st.get("requirements"), dict) else {}
        self.method = str(st.get("method", ""))
        self.max_evals = int(st.get("max_evals") or len(hist) or 0)
        self.rows = [dict(r) for r in hist]
        self.best = dict(out["best"]) if out.get("best") else self._compute_best()
        if out.get("best_design_point"):
            self.end["best_dp"] = out["best_design_point"]
        state = str(getattr(getattr(cell, "state", ""), "value", getattr(cell, "state", ""))).lower()
        self.status = str(out.get("status") or "") or {"uptodate": "done", "interrupted": "stopped",
                                                        "failed": "failed"}.get(state, "done" if hist else "idle")
        if self.status == "running":
            self.status = "stale"
        for k in ("report", "csv", "best_dir"):
            if out.get(k):
                self.end[k] = out[k]
        if out.get("best_files"):
            self.end["best_paths"] = dict(out["best_files"])
        if out.get("keep"):
            self.keep = str(out["keep"])
        if out.get("run_dir"):
            self.run_dir = str(out["run_dir"])
        self.source = "outputs"
        self.version += 1
        return True


# =========================================================================== çözücü günlüğü kuyruğu
_SOLVING = re.compile(r"Solving for (\w+), Initial residual = ([-+0-9.eE]+)")
_TIME = re.compile(r"^Time = (\S+)")


class LogTail:
    """OpenFOAM çözücü günlüğünü artımlı okur: yalnız yeni baytlar; yarım kalan son satır bir sonraki okumaya kalır.

    ``fields[name] = [(iterasyon, ilk kalıntı), ...]`` — her zaman adımında alanın İLK çözümü alınır."""

    MAX_POINTS = 4000

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.offset = 0
        self._buf = b""
        self.iteration = 0
        self.time_value = ""
        self.fields: dict[str, list[tuple[int, float]]] = {}
        self._seen: set[str] = set()
        self.ended = False
        self.version = 0

    def reset(self):
        self.__init__(self.path)

    def poll(self, max_bytes: int = 4 << 20) -> bool:
        try:
            size = self.path.stat().st_size
        except OSError:
            return False
        if size < self.offset:            # dosya yeniden yazıldı (yeni değerlendirme)
            self.reset()
        if size == self.offset:
            return False
        try:
            with open(self.path, "rb") as fh:
                fh.seek(self.offset)
                data = fh.read(min(max_bytes, size - self.offset))
        except OSError:
            return False
        self.offset += len(data)
        data = self._buf + data
        lines = data.split(b"\n")
        self._buf = lines.pop()           # tamamlanmamış son satır
        changed = False
        for raw in lines:
            changed |= self._line(raw.decode("utf-8", errors="replace").rstrip("\r"))
        if changed:
            self.version += 1
        return changed

    def _line(self, line: str) -> bool:
        m = _TIME.match(line)
        if m:
            self.iteration += 1
            self.time_value = m.group(1)
            self._seen.clear()
            return True
        m = _SOLVING.search(line)
        if m:
            name = m.group(1)
            if name in self._seen:
                return False
            self._seen.add(name)
            try:
                r = float(m.group(2))
            except ValueError:
                return False
            pts = self.fields.setdefault(name, [])
            pts.append((max(1, self.iteration), r))
            if len(pts) > self.MAX_POINTS:
                del pts[1::2]             # seyrelt (ilk ve son korunur)
            return True
        if line.strip() == "End":
            self.ended = True
            return True
        return False

    def last(self) -> dict[str, float]:
        return {k: v[-1][1] for k, v in self.fields.items() if v}


# =========================================================================== iş parçacığı köprüsü
class DxMonitorHub(QObject):
    """İşçi iş parçacığından gelen dx_progress yüklerini ana iş parçacığına taşır ve birleştirir."""

    changed = Signal(str)       # hücre uid (birleştirilmiş, ~8 Hz)
    runStarted = Signal(str)
    runFinished = Signal(str)
    _wake = Signal()

    COALESCE_MS = 120

    def __init__(self, controller=None, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.states: dict[str, RunState] = {}
        self._q: deque = deque()
        self._lock = threading.Lock()
        self._pending = False
        self._dirty: set[str] = set()
        self._wake.connect(self._drain, Qt.QueuedConnection)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(self.COALESCE_MS)
        self._timer.timeout.connect(self._flush)

    # ---- herhangi bir iş parçacığı
    def post(self, payload: dict):
        with self._lock:
            self._q.append(dict(payload))
            wake = not self._pending
            self._pending = True
        if wake:
            self._wake.emit()

    # ---- ana iş parçacığı
    def _drain(self):
        with self._lock:
            items = list(self._q)
            self._q.clear()
            self._pending = False
        for ev in items:
            uid = self._route(ev)
            if not uid:
                continue
            st = self.states.get(uid)
            if st is None:
                st = self.states[uid] = RunState(uid) if ev.get("phase") == "start" else self.state(uid)
            ph = st.apply(ev)
            if ph == "start":
                self._dirty.discard(uid)
                self.runStarted.emit(uid)
            elif ph == "end":
                self._dirty.add(uid)
                self._flush()
                self.runFinished.emit(uid)
                continue
            if ph:
                self._dirty.add(uid)
        if self._dirty and not self._timer.isActive():
            self._timer.start()

    def _route(self, ev: dict) -> str:
        """Olayın ait olduğu DX hücresi. ``stage`` olayında ``cell`` zincir hücresi olabilir (sözleşmede iki anlam):
        ``dx_cell``/``dx`` varsa o; yoksa ``cell`` bir DX hücresi değilse çalışan (son başlayan) DX hücresi."""
        for k in ("dx_cell", "dx", "dx_uid"):
            if ev.get(k):
                return str(ev[k])
        uid = str(ev.get("cell") or "")
        if ev.get("phase") == "stage":
            if uid not in self.states or not self._is_dx(uid):
                run = [u for u, s in self.states.items() if s.running]
                if run:
                    ev.setdefault("stage_cell", uid)
                    return run[-1]
        return uid

    def _is_dx(self, uid: str) -> bool:
        c = self.controller
        cell = c.project.cells.get(uid) if c is not None else None
        if cell is None:
            return uid in self.states
        return str(getattr(cell.type, "value", cell.type)).lower() in ("doe", "optimization")

    def _flush(self):
        dirty, self._dirty = self._dirty, set()
        for uid in sorted(dirty):
            self.changed.emit(uid)

    def flush_now(self):
        """Testler: kuyruğu hemen işle."""
        self._drain()
        self._timer.stop()
        self._flush()

    def clear(self):
        self.states.clear()

    # ---- erişim
    def run_dir(self, uid: str) -> Path | None:
        st = self.states.get(uid)
        if st is not None and st.run_dir:
            return Path(st.run_dir)
        c = self.controller
        if c is None:
            return None
        try:
            from workbench.core import dx
            if callable(getattr(dx, "run_dir", None)):
                return Path(dx.run_dir(c.project, uid))
            return Path(c.project.cell_dir(uid, "dp0", create=False)) / "run"
        except Exception:  # noqa: BLE001
            return None

    def state(self, uid: str) -> RunState:
        """Hücrenin durumu; olay gelmediyse diskten (run/) ya da outputs'tan doldurulur."""
        st = self.states.get(uid)
        c = self.controller
        if st is None:
            st = RunState(uid)
            busy = bool(c is not None and c.busy)
            loaded = False
            try:
                from workbench.core import dx
                rr = getattr(dx, "read_run", None)
                if callable(rr) and c is not None and uid in c.project.cells:
                    rec = rr(c.project, uid) or {}
                    loaded = st.load_record(rec.get("status"), rec.get("history") or [], rec.get("run_dir") or "",
                                            busy)
            except Exception:  # noqa: BLE001
                loaded = False
            if not loaded:
                rd = self.run_dir(uid)
                if rd is not None:
                    st.load_disk(rd, busy=busy)
            self.states[uid] = st
        if c is not None and not st.running:
            cell = c.project.cells.get(uid)
            if cell is not None:
                if st.source == "" and str(getattr(cell.type, "value", cell.type)).lower() == "doe":
                    st.kind = "doe"
                st.load_outputs(cell, c.project)
        return st

    def active(self) -> list[str]:
        return [u for u, s in self.states.items() if s.running]
