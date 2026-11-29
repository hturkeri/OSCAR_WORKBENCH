"""'Issue'-type diagnostics of the Diagnostics Tools list that are cheap and well defined on a polyMesh.

Each evaluator returns a per-entity flag/count (0 = no issue) so the same MetricResult machinery (scope,
worst, select, histogram, reports) applies; the issue entities are those with value > 0.
Surface-mesh checks (self intersections, self proximity, point contacts) are registered N/A (see quality.py).
"""
from __future__ import annotations

import numpy as np

from .quality_base import EvalOutput
from .quality_geometry import _dot


def _boundary_na(out, mesh):
    out.mark_na(np.arange(mesh.n_faces) < mesh.n_internal, "internal_face",
                "iç yüz: bu kontrol sınır yüzeyi (boundary surface) içindir")


def free_faces(mesh, geom, **_):
    """Boundary faces with at least one free edge (edge used by exactly one boundary face); value = number of
    free edges of the face.  A closed volume-mesh boundary has none."""
    edges, (eo, ef) = mesh.boundary_edges
    cnt = np.diff(eo)
    v = np.zeros(mesh.n_faces)
    one = np.flatnonzero(cnt == 1)
    np.add.at(v, ef[eo[one]], 1.0)
    out = EvalOutput.empty(mesh.n_faces)
    out.values[:] = v
    _boundary_na(out, mesh)
    out.aggregates["n_free_edges"] = int(len(one))
    return out.finalize()


def multi_faces(mesh, geom, **_):
    """Boundary faces with a multiply-connected edge (edge shared by more than two boundary faces); value =
    number of such edges of the face."""
    edges, (eo, ef) = mesh.boundary_edges
    cnt = np.diff(eo)
    v = np.zeros(mesh.n_faces)
    many = np.flatnonzero(cnt > 2)
    if len(many):
        rep = np.repeat(many, cnt[many])
        idx = np.repeat(eo[many], cnt[many]) + (np.arange(len(rep)) - np.repeat(np.cumsum(cnt[many]) - cnt[many], cnt[many]))
        np.add.at(v, ef[idx], 1.0)
    out = EvalOutput.empty(mesh.n_faces)
    out.values[:] = v
    _boundary_na(out, mesh)
    out.aggregates["n_multi_edges"] = int(len(many))
    return out.finalize()


def invalid_normals(mesh, geom, **_):
    """Boundary faces whose area vector does not point out of the domain: S.(x_f - C_owner) <= 0 (1 = issue)."""
    s = _dot(geom.face_areas, geom.face_centres - geom.cell_centres[mesh.owner])
    v = (s <= 0).astype(float)
    out = EvalOutput.empty(mesh.n_faces)
    out.values[:] = v
    _boundary_na(out, mesh)
    return out.finalize()


def isolated_cells(mesh, geom, **_):
    """Cells without any internal or cyclic face (no face neighbour) (1 = issue).  The aggregate 'regions'
    is the number of face-connected cell regions."""
    has = np.zeros(mesh.n_cells, bool)
    ni = mesh.n_internal
    has[mesh.owner[:ni]] = True
    has[mesh.neighbour] = True
    cpl = geom.is_coupled_face
    has[mesh.owner[cpl]] = True
    out = EvalOutput.empty(mesh.n_cells)
    out.values[:] = (~has).astype(float)
    out.aggregates["regions"] = int(connected_regions(mesh)[1])
    return out.finalize()


def connected_regions(mesh):
    """(region label per cell, number of regions) over internal faces (pointer-jumping union-find)."""
    n = mesh.n_cells
    lab = np.arange(n)
    if n == 0:
        return lab, 0
    o, nb = mesh.owner[:mesh.n_internal], mesh.neighbour
    for _ in range(10000):
        lo = np.minimum(lab[o], lab[nb])
        new = lab.copy()
        np.minimum.at(new, o, lo)
        np.minimum.at(new, nb, lo)
        # hook roots
        np.minimum.at(new, lab[o], lo)
        np.minimum.at(new, lab[nb], lo)
        while True:
            j = new[new]
            if np.array_equal(j, new):
                break
            new = j
        if np.array_equal(new, lab):
            break
        lab = new
    u, inv = np.unique(lab, return_inverse=True)
    return inv, len(u)


def domain_extents(mesh, geom, **_):
    """Bounding box of the points used by faces (aggregate only; per-cell value 0)."""
    out = EvalOutput.empty(mesh.n_cells)
    out.values[:] = 0.0
    if mesh.n_points:
        used = np.unique(mesh.face_nodes)
        p = mesh.points[used]
        out.aggregates.update(bbox_min=p.min(0).tolist(), bbox_max=p.max(0).tolist(),
                              extent=(p.max(0) - p.min(0)).tolist(), length_unit=mesh.length_unit,
                              total_volume=float(geom.cell_volumes.sum()))
    return out.finalize()
