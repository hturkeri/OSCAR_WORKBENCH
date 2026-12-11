"""Comparison of two ``mesh_result`` dicts (WP2, ``compare_runs``).  Pure Python, no Qt/numpy/mcp."""
from __future__ import annotations

from pathlib import Path


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _delta(a, b, nd: int = 6):
    a, b = _num(a), _num(b)
    return round(b - a, nd) if a is not None and b is not None else None


def _pct(a, b):
    a, b = _num(a), _num(b)
    return round(100.0 * (b - a) / a, 3) if a not in (None, 0) and b is not None else None


def _label(res: dict, fallback: str) -> str:
    src = res.get("source") or {}
    if src.get("job_id"):
        return str(src["job_id"])
    fc = src.get("foam_case")
    if fc:
        p = Path(fc)
        return f"{p.parent.name}/{p.name}" if p.parent.name else p.name
    return fallback


def _side(res: dict, fallback: str) -> dict:
    return {"label": _label(res, fallback), "verdict": res.get("verdict"),
            "cells": (res.get("mesh") or {}).get("cells"), "total_s": res.get("total_seconds")}


def _triple(a, b) -> dict:
    return {"a": a, "b": b, "delta": _delta(a, b)}


def _bl_row(d: dict) -> dict:
    ds = d.get("d") or []
    return {"n_requested": d.get("n_requested"), "faces": d.get("faces"), "full": d.get("full"),
            "transition": d.get("transition"), "no_layer": d.get("no_layer"), "d1": ds[0] if ds else None,
            "T": d.get("T"), "order_violations": d.get("order_violations"),
            "nonpositive_projection": d.get("nonpositive_projection")}


def compare_results(a: dict, b: dict, cfg_diff: dict | None) -> dict:
    """Compare two mesh results (``results.mesh_result``) and an optional ``cfg_diff`` (``diff_cfg_text``).

    Returns {a{label, verdict, cells, total_s}, b{...}, delta{cells, cells_pct, total_s, stages[{name, a_s, b_s}],
    quality{nonOrthoMax, skewnessMax, oqMin, violations}}, bl[{patch, a, b}], cfg_diff, same_geometry,
    deep_job_id (None: set by the server when a deep comparison job was started), notes_tr[]}."""
    qa, qb = a.get("quality") or {}, b.get("quality") or {}
    va, vb = qa.get("violations") or {}, qb.get("violations") or {}
    ma, mb = a.get("mesh") or {}, b.get("mesh") or {}

    sa = {s["name"]: s for s in (a.get("stages") or [])}
    sb = {s["name"]: s for s in (b.get("stages") or [])}
    order = list(sa) + [n for n in sb if n not in sa]
    stages = [{"name": n, "a_s": (sa.get(n) or {}).get("seconds"), "b_s": (sb.get(n) or {}).get("seconds"),
               "delta_s": _delta((sa.get(n) or {}).get("seconds"), (sb.get(n) or {}).get("seconds"), 3)}
              for n in order]

    pa = {p["patch"]: p for p in ((a.get("bl") or {}).get("patches") or [])}
    pb = {p["patch"]: p for p in ((b.get("bl") or {}).get("patches") or [])}
    bl = [{"patch": n, "a": _bl_row(pa[n]) if n in pa else None, "b": _bl_row(pb[n]) if n in pb else None}
          for n in list(pa) + [n for n in pb if n not in pa]]

    ga = (a.get("run_record") or {}).get("geometry_sha256")
    gb = (b.get("run_record") or {}).get("geometry_sha256")
    same_geo = (ga == gb) if (ga and gb) else None

    out = {
        "a": _side(a, "a"), "b": _side(b, "b"),
        "delta": {
            "cells": _delta(ma.get("cells"), mb.get("cells"), 0), "cells_pct": _pct(ma.get("cells"), mb.get("cells")),
            "total_s": _delta(a.get("total_seconds"), b.get("total_seconds"), 3),
            "stages": stages,
            "quality": {"nonOrthoMax": _triple(qa.get("non_ortho_max"), qb.get("non_ortho_max")),
                        "skewnessMax": _triple(qa.get("skewness_max"), qb.get("skewness_max")),
                        "oqMin": _triple(qa.get("oq_min"), qb.get("oq_min")),
                        "violations": {k: _triple(va.get(k), vb.get(k))
                                       for k in ("faces_above_non_ortho", "faces_above_skewness", "cells_below_limits")}},
        },
        "bl": bl[:40],
        "cfg_diff": cfg_diff,
        "same_geometry": same_geo,
        "deep_job_id": None,
    }
    out["notes_tr"] = _notes(out, cfg_diff)
    return out


def _notes(c: dict, cfg_diff: dict | None) -> list[str]:
    notes = []
    va, vb = c["a"]["verdict"], c["b"]["verdict"]
    if va != vb:
        notes.append(f"Sonuç değişti: {va or 'bilinmiyor'} → {vb or 'bilinmiyor'}.")
    d = c["delta"]
    if d["cells_pct"] is not None and abs(d["cells_pct"]) >= 1:
        notes.append(f"Hücre sayısı %{d['cells_pct']:+.1f} değişti ({c['a']['cells']} → {c['b']['cells']}).")
    no = d["quality"]["nonOrthoMax"]
    if no["delta"] is not None and abs(no["delta"]) >= 0.5:
        notes.append(f"En büyük non-ortogonallik {no['a']} → {no['b']}.")
    if c["same_geometry"] is False:
        notes.append("Geometri dosyaları farklı (sha256 eşleşmiyor): karşılaştırma aynı model üzerinde değil.")
    if cfg_diff:
        ch = len(cfg_diff.get("changed") or []) + len(cfg_diff.get("added") or []) + len(cfg_diff.get("removed") or [])
        if ch:
            notes.append(f"cfg'de {ch} anahtar farklı.")
        if cfg_diff.get("surface_reusable") is False:
            notes.append("cfg farkı yüzey ağını geçersiz kılıyor (yüzey yeniden üretilir).")
    return notes
