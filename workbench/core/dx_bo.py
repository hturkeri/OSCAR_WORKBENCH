"""Doğrudan Optimizasyon yöntemi ``vekil-bo``: kısıtlı Bayesçi optimizasyon (pahalı CFD değerlendirmeleri için).

``dx.run_optimization`` bu modülü çağırır; değerlendirme, izleme (dx_progress, run/ kayıtları), sürdürme ve keep
davranışı DX'in kendi ``f`` fonksiyonundadır. Burada yalnız aday seçimi vardır.

Hücre ayarları (DX optimizasyon hücresi)::

    {"method": "vekil-bo", "objective": "MARGIN", "goal": "max",
     "variables": {"OL1_d": [1.1, 3.3], ...},            # parametre adı ya da P-id
     "steps": {"OL1_d": 0.1, ...},                        # imalat ızgarası (değerler bu adımla yuvarlanır)
     "constraints": [{"pid": "OTDF", "op": "<=", "value": 0.25}, ...],
     "initial": 54, "batch": 2, "seed": 1, "max_evals": null,
     "stall_rounds": 8, "stall_tol": 0.02,
     "prefilter": {"cmd": ["python", "-m", "aerojet", "opt-serve"], "cwd": "C:/.../aerojet"}}

Ön süzgeç protokolü (JSON satırları, stdin/stdout): istek ``{"id": n, "values": {ad: değer}}``, cevap
``{"id": n, "feasible": bool, "values": {ad: değer}, "violations": [{"id": ..., ...}]}``. ``values`` onarılmış
(ızgaraya oturtulmuş, kurallara uydurulmuş) noktadır; CFD her zaman bu noktayla yapılır. ``feasible: false`` olan
nokta ağlanmaz ve çözülmez; ``<run>/prefilter.jsonl`` dosyasına kural kimlikleriyle yazılır.

Algoritma:
1. Başlangıç: ön süzgeçten geçen ``initial`` adet maksimin LHS noktası (varsayılan 2·d + 2).
2. Her tur: başarılı değerlendirmelerden amaç (goal=max ise işareti çevrilmiş) ve her kısıt için birer GP;
   edinim = EI × Π P(kısıt sağlanır) (uygun nokta yoksa yalnız Π P). ``batch`` aday Kriging believer ile seçilir,
   her aday ön süzgeçten geçer (sıradaki en iyi adaylar denenir).
3. Durma: bütçe (``max_evals``, null = sınırsız), iptal ya da durgunluk: uygun nokta varken art arda
   ``stall_rounds`` turda en iyi skor ``stall_tol`` (göreli) kadar iyileşmedi.
"""
from __future__ import annotations

import json
import math
import subprocess
import threading
from pathlib import Path
from typing import Callable, Sequence

import numpy as np

from . import surrogate as sg


class PrefilterError(RuntimeError):
    pass


class Prefilter:
    """JSON-satır ön süzgeç süreci (ayarda ``prefilter`` yoksa her nokta uygun ve değişmeden döner)."""

    def __init__(self, spec: dict | None):
        self.spec = spec or None
        self.proc: subprocess.Popen | None = None
        self.n = 0

    def __enter__(self) -> "Prefilter":
        if self.spec:
            cmd = self.spec.get("cmd")
            if not cmd:
                raise PrefilterError("prefilter.cmd eksik")
            self.proc = subprocess.Popen(cmd, cwd=self.spec.get("cwd") or None, stdin=subprocess.PIPE,
                                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                                         encoding="utf-8", bufsize=1)
        return self

    def __exit__(self, *exc) -> None:
        if self.proc is not None:
            try:
                self.proc.stdin.close()
                self.proc.wait(timeout=10)
            except Exception:  # noqa: BLE001
                self.proc.kill()

    def __call__(self, values: dict[str, float]) -> dict:
        if self.proc is None:
            return {"feasible": True, "values": dict(values), "violations": []}
        self.n += 1
        self.proc.stdin.write(json.dumps({"id": self.n, "values": values}) + "\n")
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        if not line:
            raise PrefilterError("ön süzgeç süreci cevap vermedi (kapandı)")
        r = json.loads(line)
        if r.get("error"):
            raise PrefilterError(f"ön süzgeç hatası: {r['error']}")
        return r


def run(st: dict, keys: Sequence[str], names: Sequence[str], lo: Sequence[float], hi: Sequence[float],
        cons: Sequence[tuple[str, str, float]], obj: str, sign: float,
        evaluate: Callable[[list[float]], dict | None], known: Callable[[], list[dict]],
        cancel: threading.Event, log: Callable[[str], None], run_dir: Path) -> str:
    """BO döngüsü. ``evaluate(u)``: [0,1]^d noktasını DX ``f`` ile değerlendirir, kaydedilen satırı döndürür
    (bütçe/iptal → None). ``known()``: o ana dek kaydedilmiş satırlar (sürdürülenler dahil).

    Döner: "budget" | "stalled" | "stopped"."""
    d = len(keys)
    seed = int(st.get("seed", 1))
    batch = max(1, int(st.get("batch", 1)))
    n0 = int(st.get("initial") or 2 * d + 2)
    stall_rounds = int(st.get("stall_rounds", 8))
    stall_tol = float(st.get("stall_tol", 0.02))
    lo_a, hi_a = np.asarray(lo, float), np.asarray(hi, float)
    span = np.where(hi_a > lo_a, hi_a - lo_a, 1.0)
    pre_log = run_dir / "prefilter.jsonl"

    def u_of(row_or_vals: dict) -> np.ndarray:
        return np.clip((np.array([float(row_or_vals[k]) for k in keys]) - lo_a) / span, 0.0, 1.0)

    def real_of(u: np.ndarray) -> dict[str, float]:
        return {names[i]: float(lo_a[i] + span[i] * u[i]) for i in range(d)}

    def seen(u: np.ndarray) -> bool:
        rows = known()
        return any(np.abs(u_of(r) - u).max() < 1e-9 for r in rows if all(k in r for k in keys))

    def screen(pf: Prefilter, u: np.ndarray, tag: str) -> np.ndarray | None:
        r = pf(real_of(u))
        rec = {"tag": tag, "feasible": bool(r.get("feasible")), "violations": r.get("violations", []),
               "values": r.get("values")}
        with open(pre_log, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        if not r.get("feasible"):
            return None
        vals = r.get("values") or {}
        try:
            return u_of({k: vals[n] for k, n in zip(keys, names)})
        except KeyError as exc:
            raise PrefilterError(f"ön süzgeç cevabında değişken yok: {exc}") from exc

    with Prefilter(st.get("prefilter")) as pf:
        # ---- 1) başlangıç taraması ---------------------------------------------------------
        need = max(0, n0 - len(known()))
        k, tries = 0, 0
        lhs = sg.maximin_lhs(max(n0, 1), d, seed)
        extra = 0
        while need > 0 and tries < 20 * max(n0, 1):
            if cancel.is_set():
                return "stopped"
            if k < len(lhs):
                u = lhs[k]
            else:
                extra += 1
                u = np.random.default_rng(seed + 1000 + extra).random(d)
            k += 1
            tries += 1
            v = screen(pf, u, "initial")
            if v is None or seen(v):
                continue
            if evaluate(list(v)) is None:
                return "stopped" if cancel.is_set() else "budget"
            need -= 1
        if need > 0:
            log(f"vekil-bo: başlangıç için {n0} uygun nokta bulunamadı ({tries} deneme); eldekilerle devam")

        # ---- 2) BO turları ------------------------------------------------------------------
        best_hist: list[float] = []
        rnd = 0
        while True:
            if cancel.is_set():
                return "stopped"
            rnd += 1
            rows = [r for r in known() if r.get("ok") and isinstance(r.get(obj), (int, float))
                    and all(isinstance(r.get(p), (int, float)) for p, _o, _v in cons)]
            if len(rows) < 2:
                u = np.random.default_rng(seed + 5000 + rnd).random(d)
                v = screen(pf, u, "random")
                if v is not None and not seen(v) and evaluate(list(v)) is None:
                    return "stopped" if cancel.is_set() else "budget"
                continue
            X = np.array([u_of(r) for r in rows])
            y = np.array([sign * float(r[obj]) for r in rows])
            feas = np.array([bool(r.get("feasible")) for r in rows])
            cdat = [(np.array([float(r[p]) for r in rows]), o, v) for p, o, v in cons]
            models = sg.fit_models(X, y, cdat, feas, seed + rnd)
            # durgunluk
            if models.best is not None:
                best_hist.append(models.best)
                if len(best_hist) > stall_rounds:
                    old = best_hist[-1 - stall_rounds]
                    if old - models.best <= stall_tol * max(abs(old), 1e-9):
                        log(f"vekil-bo: {stall_rounds} turdur iyileşme < %{100 * stall_tol:g}: durgunluk")
                        return "stalled"
            # toplu öneri (Kriging believer)
            picks: list[np.ndarray] = []
            m = models
            X_all = np.array([u_of(r) for r in known() if all(k_ in r for k_ in keys)])
            for q in range(batch):
                cand = sg.propose(m, d, seed + 97 * rnd + q, np.vstack([X_all] + [p[None] for p in picks])
                                  if picks else X_all)
                chosen = None
                for c in cand[:12]:
                    v = screen(pf, c, f"round{rnd}")
                    if v is None or seen(v) or any(np.abs(v - p).max() < 1e-9 for p in picks):
                        continue
                    chosen = v
                    break
                if chosen is None:
                    continue
                picks.append(chosen)
                m = sg.Models(sg.kriging_believer(m.objective, chosen) if m.objective else None,
                              [(sg.kriging_believer(g, chosen), o, v) for g, o, v in m.constraints], m.best)
            if not picks:
                log("vekil-bo: bu turda ön süzgeçten geçen yeni aday yok; rastgele nokta deneniyor")
                picks = []
                u = np.random.default_rng(seed + 9000 + rnd).random(d)
                v = screen(pf, u, "random")
                if v is not None and not seen(v):
                    picks.append(v)
            for v in picks:
                if evaluate(list(v)) is None:
                    return "stopped" if cancel.is_set() else "budget"


def max_evals_of(st: dict) -> int:
    """vekil-bo'da ``max_evals: null`` sınırsız bütçe demektir."""
    v = st.get("max_evals", None)
    return 10 ** 9 if v in (None, "", 0) else int(v)


def snap(v: float, step: float | None, lo: float, hi: float) -> float:
    """Mutlak ızgaraya (step'in katları) yuvarla, sınırların içinde kalan en yakın ızgara değeri."""
    if not step:
        return v
    q = round(round(v / step) * step, 10)
    if q < lo - 1e-12:
        q = round(math.ceil(lo / step - 1e-9) * step, 10)
    if q > hi + 1e-12:
        q = round(math.floor(hi / step + 1e-9) * step, 10)
    return q
