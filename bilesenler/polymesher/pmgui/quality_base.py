"""Evaluator output container shared by the evaluator modules (metric-evaluation step of the pipeline).

An evaluator is a callable ``evaluator(mesh, geom, **options) -> EvalOutput`` that computes ONE metric for ALL
entities of its domain (every cell, or every face) of the mesh.  Scoping, statistics and reporting are done
later by :mod:`pmgui.quality` on these full arrays (the arrays are cached per geometry, so re-scoping is free).

Status codes per entity: VALID (a number in the metric's meaning), NA (metric not defined for this entity
type; the reason is in ``labels``), INVALID (degenerate geometry, NaN, negative volume...; the raw computed
value is kept in ``values`` for inspection but it is never clamped into the theoretical range and never enters
the statistics).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

VALID, NA, INVALID = 0, 1, 2


@dataclass
class EvalOutput:
    values: np.ndarray
    status: np.ndarray
    group: np.ndarray            # index into labels for NA / INVALID entities, -1 otherwise
    labels: list = field(default_factory=list)  # [(key, reason_tr), ...]
    aggregates: dict = field(default_factory=dict)

    @classmethod
    def empty(cls, n):
        return cls(np.full(n, np.nan), np.zeros(n, np.int8), np.full(n, -1, np.int16), [], {})

    def _label(self, key, reason):
        for i, (k, r) in enumerate(self.labels):
            if k == key:
                return i
        self.labels.append((key, reason))
        return len(self.labels) - 1

    def mark_na(self, mask, key, reason):
        """Mark entities N/A (only those still VALID; an INVALID mark wins)."""
        mask = np.asarray(mask, bool) & (self.status == VALID)
        if mask.any():
            self.status[mask] = NA
            self.group[mask] = self._label(key, reason)
        return self

    def mark_invalid(self, mask, key, reason):
        """Mark entities INVALID (overrides N/A: a degenerate polyhedron is reported as invalid)."""
        mask = np.asarray(mask, bool)
        if mask.any():
            self.status[mask] = INVALID
            self.group[mask] = self._label(key, reason)
        return self

    def finalize(self):
        """Any non-finite value left VALID becomes INVALID (NaN never enters the statistics)."""
        bad = (self.status == VALID) & ~np.isfinite(self.values)
        self.mark_invalid(bad, "nan", "sayısal olarak tanımsız sonuç (NaN/Inf)")
        return self


CELL_INVALID_REASONS = {
    1: ("negative_volume", "negatif veya sıfır hücre hacmi (negative/zero volume)"),
    2: ("degenerate_face", "sıfır alanlı (dejenere) yüz içeren hücre (degenerate face)"),
    3: ("nonfinite", "sonlu olmayan geometri (NaN/Inf)"),
}


def apply_cell_invalid(out: EvalOutput, geom, codes=(1, 2, 3)):
    """Mark cells with invalid geometry (see QualityGeometry.invalid_cells)."""
    c = geom.invalid_cells()
    for code in codes:
        key, reason = CELL_INVALID_REASONS[code]
        out.mark_invalid(c == code, key, reason)
    return out


def apply_face_invalid(out: EvalOutput, geom):
    out.mark_invalid(geom.degenerate_faces(), "degenerate_face", "sıfır alanlı (dejenere) yüz (degenerate face)")
    return out


def na_metric(domain, key, reason):
    """Evaluator factory for metrics registered without an implementation (N/A everywhere, with reason)."""
    def ev(mesh, geom, **_):
        n = mesh.n_cells if domain == "cell" else mesh.n_faces
        out = EvalOutput.empty(n)
        out.mark_na(np.ones(n, bool), key, reason)
        return out
    ev.not_implemented_reason = reason
    return ev
