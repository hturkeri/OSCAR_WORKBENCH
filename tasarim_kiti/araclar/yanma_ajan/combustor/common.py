"""Ortak yardımcılar: veri dosyaları, enterpolasyon, kontrol kayıtları."""
from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"


@lru_cache(maxsize=None)
def load_data(name: str) -> dict:
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def corr(key: str) -> dict:
    return load_data("correlations.json")[key]


def interp(table, x: float, log_y: bool = False) -> float:
    """Doğrusal enterpolasyon (uçlarda sabit değil, doğrusal ekstrapolasyon). table=[[x,y],...]."""
    pts = sorted(table)
    if len(pts) == 1:
        return pts[0][1]
    for i in range(len(pts) - 1):
        if x <= pts[i + 1][0] or i == len(pts) - 2:
            x0, y0 = pts[i]
            x1, y1 = pts[i + 1]
            t = (x - x0) / (x1 - x0)
            if log_y:
                return math.exp(math.log(y0) + t * (math.log(y1) - math.log(y0)))
            return y0 + t * (y1 - y0)
    return pts[-1][1]


def bisect(f, lo: float, hi: float, tol: float = 1e-9, it: int = 200) -> float:
    flo = f(lo)
    fhi = f(hi)
    if flo * fhi > 0:
        raise ValueError(f"bisect: kök aralıkta değil f({lo})={flo:.3g}, f({hi})={fhi:.3g}")
    for _ in range(it):
        mid = 0.5 * (lo + hi)
        fm = f(mid)
        if abs(hi - lo) < tol:
            break
        if flo * fm <= 0:
            hi, fhi = mid, fm
        else:
            lo, flo = mid, fm
    return 0.5 * (lo + hi)


class Checks:
    """Tasarım kontrolleri (ister/limit karşılaştırmaları) toplayıcı."""

    def __init__(self):
        self.items = []

    def add(self, name: str, value, limit, ok: bool, unit: str = "", note: str = "", category: str = "genel",
            severity: str = "hata"):
        margin = None
        try:
            if limit not in (None, 0) and value is not None:
                margin = float(value) / float(limit) - 1.0
        except (TypeError, ValueError):
            margin = None
        self.items.append({"kategori": category, "ad": name, "deger": value, "limit": limit, "birim": unit,
                           "gecti": bool(ok), "pay": margin, "not": note,
                           "onem": severity if not ok else "bilgi"})

    @property
    def failed(self):
        return [c for c in self.items if not c["gecti"]]

    def to_list(self):
        return self.items


def r(x, n=4):
    """JSON/rapor için anlamlı basamağa yuvarla."""
    if isinstance(x, float):
        if x == 0 or not math.isfinite(x):
            return x
        return float(f"{x:.{n}g}")
    if isinstance(x, dict):
        return {k: r(v, n) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [r(v, n) for v in x]
    return x
