"""Surface / volume integrals on loaded results (Fluent 'Reports')."""
from __future__ import annotations

import numpy as np

from .postfields import PostContext, compute

SURFACE_REPORTS = [
    ("area", "Area"), ("area-weighted-average", "Area-Weighted Average"),
    ("facet-average", "Facet Average"), ("integral", "Integral"),
    ("mass-flow-rate", "Mass Flow Rate"), ("mass-weighted-average", "Mass-Weighted Average"),
    ("volume-flow-rate", "Volume Flow Rate"), ("max", "Facet Maximum"),
    ("min", "Facet Minimum"), ("uniformity-index", "Uniformity Index - Area Weighted"),
]
VOLUME_REPORTS = [
    ("volume", "Volume"), ("volume-average", "Volume-Average"),
    ("volume-integral", "Volume Integral"), ("mass-weighted-average", "Mass-Weighted Average"),
    ("mass", "Mass"), ("max", "Maximum"), ("min", "Minimum"),
]
NEEDS_FIELD_S = {"area-weighted-average", "facet-average", "integral", "mass-weighted-average",
                 "max", "min", "uniformity-index"}
NEEDS_FIELD_V = {"volume-average", "volume-integral", "mass-weighted-average", "max", "min"}


def _areas_normals(ds, normal_hint=None):
    sized = ds.compute_cell_sizes(length=False, area=True, volume=False)
    area = np.asarray(sized.cell_data["Area"])
    nrm = ds.compute_normals(cell_normals=True, point_normals=False, split_vertices=False,
                             consistent_normals=False, auto_orient_normals=False)
    n = np.asarray(nrm.cell_data["Normals"])
    if normal_hint is not None:
        hint = np.asarray(normal_hint, dtype=float)
        hint /= max(np.linalg.norm(hint), 1e-30)
        sign = np.sign(n @ hint)
        sign[sign == 0] = 1
        n = n * sign[:, None]
    return area, n


def _rho_cells(ds, ctx: PostContext):
    if "rho" in ds.cell_data:
        return np.asarray(ds.cell_data["rho"])
    if ctx.phases and "alpha.liquid" in ds.cell_data:
        a = np.asarray(ds.cell_data["alpha.liquid"])
        return a * ctx.phases[0] + (1 - a) * ctx.phases[2]
    return np.full(ds.n_cells, ctx.rho)


def surface_report(ds, report: str, key: str | None, ctx: PostContext, normal_hint=None):
    """Fluent sign convention: for boundary zones (no normal_hint) flow rates are positive
    into the domain; for planes they are positive along the plane normal."""
    if ds is None or ds.n_cells == 0:
        return float("nan")
    area, n = _areas_normals(ds, normal_hint)
    phi = None
    if report in NEEDS_FIELD_S:
        phi, _ = compute(ds, key, ctx, point_data=False)
        if phi is None:
            return float("nan")
    if report == "area":
        return float(area.sum())
    if report == "area-weighted-average":
        return float((phi * area).sum() / max(area.sum(), 1e-300))
    if report == "facet-average":
        return float(np.mean(phi))
    if report == "integral":
        return float((phi * area).sum())
    if report == "max":
        return float(np.max(phi))
    if report == "min":
        return float(np.min(phi))
    if report == "uniformity-index":
        avg = (phi * area).sum() / max(area.sum(), 1e-300)
        if avg == 0:
            return float("nan")
        return float(1.0 - (np.abs(phi - avg) * area).sum() / (2 * abs(avg) * area.sum()))
    if "U" not in ds.cell_data:
        return float("nan")
    un = np.einsum("ij,ij->i", np.asarray(ds.cell_data["U"]), n)
    if normal_hint is None:
        un = -un          # OpenFOAM boundary normals point out of the domain
    if report == "volume-flow-rate":
        return float((un * area).sum())
    rho = _rho_cells(ds, ctx)
    mflux = rho * un * area
    if report == "mass-flow-rate":
        return float(mflux.sum())
    if report == "mass-weighted-average":
        w = np.abs(mflux)
        return float((phi * w).sum() / max(w.sum(), 1e-300))
    return float("nan")


def volume_report(ds, report: str, key: str | None, ctx: PostContext):
    if ds is None or ds.n_cells == 0:
        return float("nan")
    vol = np.asarray(ds.compute_cell_sizes(length=False, area=False, volume=True)
                     .cell_data["Volume"])
    if report == "volume":
        return float(vol.sum())
    rho = _rho_cells(ds, ctx)
    if report == "mass":
        return float((rho * vol).sum())
    phi, _ = compute(ds, key, ctx, point_data=False)
    if phi is None:
        return float("nan")
    if report == "volume-average":
        return float((phi * vol).sum() / vol.sum())
    if report == "volume-integral":
        return float((phi * vol).sum())
    if report == "mass-weighted-average":
        return float((phi * rho * vol).sum() / (rho * vol).sum())
    if report == "max":
        return float(np.max(phi))
    if report == "min":
        return float(np.min(phi))
    return float("nan")


def mesh_statistics(internal) -> dict:
    sized = internal.compute_cell_sizes(length=False, area=False, volume=True)
    v = np.asarray(sized.cell_data["Volume"])
    b = internal.bounds
    return {"cells": internal.n_cells, "points": internal.n_points,
            "bounds": b, "vmin": float(v.min()) if v.size else 0.0,
            "vmax": float(v.max()) if v.size else 0.0, "vtot": float(v.sum())}


def fluent_table(title: str, quantity_label: str, unit: str, rows: list[tuple[str, float]],
                 net: float | None = None) -> str:
    w = max([len(r[0]) for r in rows] + [24])
    lines = [f"{title:>{w + 21}}", f"{quantity_label + (f' [{unit}]' if unit else ''):>{w + 21}}",
             "-" * w + " " + "-" * 20]
    for name, val in rows:
        lines.append(f"{name:>{w}} {val:20.7g}")
    if net is not None:
        lines.append(" " * (w - 16) + "-" * 16 + " " + "-" * 20)
        lines.append(f"{'Net':>{w}} {net:20.7g}")
    return "\n".join(lines)
