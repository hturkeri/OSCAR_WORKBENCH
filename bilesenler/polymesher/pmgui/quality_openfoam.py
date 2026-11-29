"""OpenFOAM-family evaluators (definitions of OpenFOAM v1912 checkMesh; vectorised numpy).

Sources (OpenFOAM-v1912, src/OpenFOAM/meshes/primitiveMesh/... and polyMesh/polyMeshCheck):
  primitiveMeshTools.C  faceOrthogonality, faceSkewness, boundaryFaceSkewness, cellDeterminant, cellClosedness,
                        faceConcavity, faceFlatness
  polyMeshTools.C       faceOrthogonality, faceSkewness, faceWeights, volRatio (coupled faces with transformed
                        neighbour centres; non-coupled boundary faces get 1 / 1 / 1 and are reported N/A here)
  primitiveMeshCheck.C  checkFacePyramids, checkConcaveCells, checkFaceAngles, checkFaceFlatness, checkEdgeLength
  polyMeshCheck.C       checkFaceOrthogonality (max/average reporting), checkFaceSkewness, checkFaceWeight,
                        checkVolRatio
  polyMeshTetDecomposition.C checkFaceTets
  applications/utilities/mesh/manipulation/checkMesh/writeFields.C (cell fields: max/min face->cell)
Only 3-D meshes are handled (all solution directions active; no empty/wedge patches).
"""
from __future__ import annotations

import numpy as np

from .quality_base import EvalOutput, apply_cell_invalid, apply_face_invalid, VALID
from .quality_geometry import ROOTVSMALL, VSMALL, SMALL, _cross, _dot, _norm

BOUNDARY_NA = ("boundary_face", "sınır yüzü: komşu hücre yok (OpenFOAM bu yüzlere sabit değer atar; burada N/A)")


def _master_mask(mesh, geom):
    """Faces entering the checkMesh averages (verified against v1912 output): internal faces and the faces of
    the owner side (lower patch index) of every cyclic pair.  Non-coupled boundary faces are NOT counted
    (with them the swirler average would be 17.62 deg instead of the reported 17.98 deg)."""
    m = np.zeros(mesh.n_faces, bool)
    m[:mesh.n_internal] = True
    idx = {p.name: k for k, p in enumerate(mesh.patches)}
    for k, p in enumerate(mesh.patches):
        if p.name in geom.coupled_patches and idx.get(p.extra.get("neighbourPatch"), k + 1) > k:
            m[p.start:p.stop] = True
    return m


def _neighbour_cc_all(mesh, geom):
    ncc = np.full((mesh.n_faces, 3), np.nan)
    ids, cc = geom.neighbour_centres()
    ncc[ids] = cc
    return ncc


# ------------------------------------------------------------------------------------------- non-orthogonality
def face_cos_ortho(mesh, geom):
    """cos of the angle between d = C_N - C_P and S_f (primitiveMeshTools::faceOrthogonality) for internal and
    coupled faces; NaN for other boundary faces."""
    def f():
        ncc = _neighbour_cc_all(mesh, geom)
        d = ncc - geom.cell_centres[mesh.owner]
        s = geom.face_areas
        return _dot(d, s) / (_norm(d) * geom.face_mag + ROOTVSMALL)
    return geom.memo("of_cos_ortho", f)


def non_orthogonality(mesh, geom, **_):
    c = face_cos_ortho(mesh, geom)
    ang = np.degrees(np.arccos(np.clip(c, -1.0, 1.0)))
    out = EvalOutput.empty(mesh.n_faces)
    out.values[:] = ang
    has = np.isfinite(c)
    out.mark_na(~has, *BOUNDARY_NA)
    apply_face_invalid(out, geom)
    # checkMesh reporting (polyMeshCheck::checkFaceOrthogonality): statistics over internal + master coupled
    # faces; max and AVERAGE are both taken on the cosine and converted afterwards:
    # average = acos(mean(cos)) -- NOT mean(angle) (the latter is what polyMesher's own report prints).
    master = _master_mask(mesh, geom)
    sel = c[master]
    if len(sel):
        out.aggregates["checkmesh_max_deg"] = float(np.degrees(np.arccos(np.clip(sel.min(), -1, 1))))
        out.aggregates["checkmesh_average_deg"] = float(np.degrees(np.arccos(np.clip(sel.mean(), -1, 1))))
        out.aggregates["checkmesh_n_summed"] = int(len(sel))
    if master.any():
        out.aggregates["mean_angle_deg"] = float(ang[master].mean())
        cb = np.where(has, c, 1.0)
        out.aggregates["acos_mean_cos_incl_boundary_deg"] = float(np.degrees(np.arccos(np.clip(cb.mean(), -1, 1))))
        out.aggregates["n_severe_gt70"] = int(np.count_nonzero(ang[has] > 70.0))
    return out


def cell_non_orthogonality(mesh, geom, **_):
    """Cell field of checkMesh -writeFields nonOrthoAngle: max over all faces of the cell (boundary faces 0)."""
    c = face_cos_ortho(mesh, geom)
    ang = np.degrees(np.arccos(np.clip(np.where(np.isfinite(c), c, 1.0), -1.0, 1.0)))
    out = EvalOutput.empty(mesh.n_cells)
    out.values[:] = _max_face_to_cell(mesh, ang)
    apply_cell_invalid(out, geom)
    return out


def _max_face_to_cell(mesh, fv):
    r = np.full(mesh.n_cells, -np.inf)
    np.maximum.at(r, mesh.owner, fv)
    if mesh.n_internal:
        np.maximum.at(r, mesh.neighbour, fv[:mesh.n_internal])
    return r


def _min_face_to_cell(mesh, fv):
    r = np.full(mesh.n_cells, np.inf)
    np.minimum.at(r, mesh.owner, fv)
    if mesh.n_internal:
        np.minimum.at(r, mesh.neighbour, fv[:mesh.n_internal])
    return r


# ------------------------------------------------------------------------------------------- skewness
def face_skewness_raw(mesh, geom):
    """polyMeshTools::faceSkewness for every face (internal, coupled, boundary)."""
    def f():
        nf = mesh.n_faces
        fc, sf = geom.face_centres, geom.face_areas
        own_c = geom.cell_centres[mesh.owner]
        ncc = _neighbour_cc_all(mesh, geom)
        has = np.isfinite(ncc[:, 0])
        cpf = fc - own_c
        d = np.where(has[:, None], ncc - own_c, 0.0)
        # boundary (non-coupled): d = n (n . Cpf), normalisation 0.4 |d|
        nh = sf / (geom.face_mag + VSMALL)[:, None]
        db = nh * _dot(nh, cpf)[:, None]
        d = np.where(has[:, None], d, db)
        sv = cpf - (_dot(sf, cpf) / (_dot(sf, d) + ROOTVSMALL))[:, None] * d
        msv = _norm(sv)
        svh = sv / (msv + ROOTVSMALL)[:, None]
        fd = np.where(has, 0.2, 0.4) * _norm(d) + ROOTVSMALL
        proj = np.empty(nf)
        for f0, f1, nodes, sizes, loffs, fid, nxt, prv in geom._chunks():
            if f1 == f0:
                continue
            P = mesh.points[nodes]
            pr = np.abs(_dot(svh[f0:f1][fid], P - fc[f0:f1][fid]))
            proj[f0:f1] = np.maximum.reduceat(pr, loffs)
        fd = np.maximum(fd, proj)
        return msv / fd
    return geom.memo("of_skew_raw", f)


def skewness(mesh, geom, **_):
    out = EvalOutput.empty(mesh.n_faces)
    out.values[:] = face_skewness_raw(mesh, geom)
    apply_face_invalid(out, geom)
    out.aggregates["n_gt4"] = int(np.count_nonzero(out.values > 4.0))
    return out


def cell_skewness(mesh, geom, **_):
    out = EvalOutput.empty(mesh.n_cells)
    out.values[:] = _max_face_to_cell(mesh, face_skewness_raw(mesh, geom))
    apply_cell_invalid(out, geom)
    return out


# ------------------------------------------------------------------------------------------- sizes
def cell_volume(mesh, geom, **_):
    out = EvalOutput.empty(mesh.n_cells)
    v = geom.cell_volumes
    out.values[:] = v
    apply_cell_invalid(out, geom, codes=(1, 3))
    if len(v):
        out.aggregates.update(checkmesh_min=float(v.min()), checkmesh_max=float(v.max()), total=float(v.sum()))
    return out


def face_area(mesh, geom, **_):
    out = EvalOutput.empty(mesh.n_faces)
    out.values[:] = geom.face_mag
    apply_face_invalid(out, geom)
    if mesh.n_faces:
        out.aggregates.update(checkmesh_min=float(geom.face_mag.min()), checkmesh_max=float(geom.face_mag.max()))
    st = geom.face_stats()
    if mesh.n_faces:
        out.aggregates.update(min_edge_length=float(st["min_edge"].min()), max_edge_length=float(st["max_edge"].max()))
    return out


def face_flatness(mesh, geom, **_):
    st = geom.face_stats()
    out = EvalOutput.empty(mesh.n_faces)
    out.values[:] = st["of_flatness"]
    apply_face_invalid(out, geom)
    if mesh.n_faces:
        big = mesh.face_sizes > 3  # checkMesh averages over the faces with more than 3 vertices
        out.aggregates.update(checkmesh_min=float(st["of_flatness"].min()),
                              checkmesh_average=float(st["of_flatness"][big].mean()) if big.any() else 1.0,
                              n_lt_0p8=int(np.count_nonzero(st["of_flatness"] < 0.8)))
    return out


def face_concavity(mesh, geom, **_):
    st = geom.face_stats()
    out = EvalOutput.empty(mesh.n_faces)
    out.values[:] = st["of_concavity"]
    apply_face_invalid(out, geom)
    v = st["of_concavity"]
    out.aggregates.update(n_concave=int(np.count_nonzero(v > SMALL)),
                          max_concave_angle_deg=float(np.degrees(np.arcsin(min(1.0, v.max())))) if len(v) else 0.0)
    return out


# ------------------------------------------------------------------------------------------- determinant
def cell_determinant(mesh, geom, **_):
    nc, ni = mesh.n_cells, mesh.n_internal
    used = np.zeros(mesh.n_faces, bool)
    used[:ni] = True
    used |= geom.is_coupled_face
    S = geom.face_areas
    mag = np.where(used, geom.face_mag, 0.0)
    cnt = mesh._cell_sum(used.astype(float))
    avg = mesh._cell_sum(mag)
    with np.errstate(invalid="ignore", divide="ignore"):
        avg = avg / cnt
    T = np.zeros((nc, 6))
    comps = ((0, 0), (0, 1), (0, 2), (1, 1), (1, 2), (2, 2))
    for k, (a, b) in enumerate(comps):
        fv = np.where(used, S[:, a] * S[:, b], 0.0)
        T[:, k] = mesh._cell_sum(fv)
    with np.errstate(invalid="ignore", divide="ignore"):
        T /= (avg ** 2)[:, None]
    xx, xy, xz, yy, yz, zz = T.T
    det = xx * (yy * zz - yz * yz) - xy * (xy * zz - yz * xz) + xz * (xy * yz - yy * xz)
    # normalisation: checkMesh v1912 reports |det| / 8 (a cube with six internal faces -> 1); verified on the
    # cellDeterminant field written by checkMesh -writeAllFields (ratio 8 for every cell, rel. diff 5e-6)
    val = np.abs(det) / 8.0
    val[(cnt == 0) | ~(avg >= VSMALL)] = 0.0
    out = EvalOutput.empty(nc)
    out.values[:] = val
    apply_cell_invalid(out, geom)
    if nc:
        out.aggregates.update(checkmesh_min=float(val.min()), checkmesh_average=float(val.mean()),
                              n_lt_0p001=int(np.count_nonzero(val < 0.001)))
    return out


# ------------------------------------------------------------------------------------------- weights / ratios
def face_weight(mesh, geom, **_):
    ncc = _neighbour_cc_all(mesh, geom)
    has = np.isfinite(ncc[:, 0])
    fc, sf = geom.face_centres, geom.face_areas
    dO = np.abs(_dot(sf, fc - geom.cell_centres[mesh.owner]))
    dN = np.abs(_dot(sf, ncc - fc))
    w = np.minimum(dN, dO) / (dN + dO + VSMALL)
    out = EvalOutput.empty(mesh.n_faces)
    out.values[:] = w
    out.mark_na(~has, *BOUNDARY_NA)
    apply_face_invalid(out, geom)
    wm = w[_master_mask(mesh, geom)]
    if len(wm):
        out.aggregates.update(checkmesh_min=float(wm.min()), checkmesh_average=float(wm.mean()),
                              n_lt_0p05=int(np.count_nonzero(w[has] < 0.05)))
    return out


def volume_ratio(mesh, geom, **_):
    ni = mesh.n_internal
    v = geom.cell_volumes
    vo = v[mesh.owner]
    vn = np.full(mesh.n_faces, np.nan)
    vn[:ni] = v[mesh.neighbour]
    cpl = geom.is_coupled_face
    if cpl.any():
        # neighbour volume across a cyclic: the owner volume of the paired face
        idx = {p.name: p for p in mesh.patches}
        for p in mesh.patches:
            if p.name in geom.coupled_patches:
                q = idx[p.extra["neighbourPatch"]]
                vn[p.start:p.stop] = v[mesh.owner[q.start:q.stop]]
    has = np.isfinite(vn)
    r = np.minimum(vo, vn) / (np.maximum(vo, vn) + VSMALL)
    out = EvalOutput.empty(mesh.n_faces)
    out.values[:] = r
    out.mark_na(~has, *BOUNDARY_NA)
    inv = geom.invalid_cells()
    bad = inv[mesh.owner] == 1
    bad[:ni] |= inv[mesh.neighbour] == 1
    out.mark_invalid(bad, "negative_volume", "negatif/sıfır hacimli komşu hücre")
    rm = r[_master_mask(mesh, geom)]
    if len(rm):
        out.aggregates.update(checkmesh_min=float(rm.min()), checkmesh_average=float(rm.mean()),
                              n_lt_0p01=int(np.count_nonzero(r[has] < 0.01)))
    return out


# ------------------------------------------------------------------------------------------- closedness
def _closedness(mesh, geom):
    def f():
        S = geom.face_areas
        sc = np.stack([np.bincount(mesh.owner, S[:, k], mesh.n_cells) -
                       (np.bincount(mesh.neighbour, S[:mesh.n_internal, k], mesh.n_cells) if mesh.n_internal else 0)
                       for k in range(3)], 1)
        sm = np.stack([mesh._cell_sum(np.abs(S[:, k])) for k in range(3)], 1)
        openness = np.max(np.abs(sc) / (sm + ROOTVSMALL), axis=1) if mesh.n_cells else np.zeros(0)
        ar = sm.max(1) / (sm.min(1) + ROOTVSMALL) if mesh.n_cells else np.zeros(0)
        v = np.maximum(ROOTVSMALL, geom.cell_volumes)
        ar = np.maximum(ar, (1.0 / 6.0) * sm.sum(1) / v ** (2.0 / 3.0))
        return openness, ar
    return geom.memo("of_closedness", f)


def aspect_ratio(mesh, geom, **_):
    out = EvalOutput.empty(mesh.n_cells)
    out.values[:] = _closedness(mesh, geom)[1]
    apply_cell_invalid(out, geom)
    if mesh.n_cells:
        out.aggregates["checkmesh_max"] = float(out.values.max())
    return out


def cell_openness(mesh, geom, **_):
    out = EvalOutput.empty(mesh.n_cells)
    out.values[:] = _closedness(mesh, geom)[0]
    if mesh.n_cells:
        out.aggregates["checkmesh_max"] = float(out.values.max())
    return out.finalize()


# ------------------------------------------------------------------------------------------- pyramids, tets
def face_pyramids(mesh, geom, **_):
    """min of the owner and neighbour face-pyramid volumes, oriented so that a valid pyramid is positive:
    V_P = S.(x_f - C_P)/3, V_N = S.(C_N - x_f)/3 (checkFacePyramids; flagged when < 0 within SMALL)."""
    fc, sf = geom.face_centres, geom.face_areas
    vo = _dot(sf, fc - geom.cell_centres[mesh.owner]) / 3.0
    ni = mesh.n_internal
    v = vo.copy()
    if ni:
        vn = _dot(sf[:ni], geom.cell_centres[mesh.neighbour] - fc[:ni]) / 3.0
        v[:ni] = np.minimum(vo[:ni], vn)
    out = EvalOutput.empty(mesh.n_faces)
    out.values[:] = v
    out.aggregates["n_negative"] = int(np.count_nonzero(v < -SMALL))
    return out.finalize()


def face_tets(mesh, geom, **_):
    """Face-tet decomposition check (polyMeshTetDecomposition::checkFaceTets as run by checkMesh v1912).

    value = min( q_centre, q_base ) where
      q_centre: minimum oriented quality of the face-centre decomposition tets (p_i, p_i+1, x_f, C) on the owner
                and neighbour side (positive = valid),
      q_base:   best (over the face vertices as base point) of the minimum quality of the fan tets
                (C, p_base, p_a, p_b) on both sides (findSharedBasePoint),
    tet quality = signed volume / (8/(9 sqrt 3) R^3).  A face fails when value <= minTetQuality = 1e-15."""
    st = geom.face_stats()
    qc = np.fmin(st["own_tet_q"], st["nei_tet_q"])
    qb = geom.memo("of_basepoint_q", lambda: _base_point_quality(mesh, geom))
    q = np.minimum(qc, qb)
    out = EvalOutput.empty(mesh.n_faces)
    out.values[:] = q
    out.aggregates["n_failed"] = int(np.count_nonzero(q <= 1e-15))
    out.aggregates["n_failed_centre_decomposition"] = int(np.count_nonzero(qc <= 1e-15))
    out.aggregates["n_failed_base_point"] = int(np.count_nonzero(qb <= 1e-15))
    # faces failing only by a quality inside the round-off band |q| <= 1e-15 (sign not reproducible between codes)
    out.aggregates["n_failed_roundoff_band"] = int(np.count_nonzero(np.abs(q) <= 1e-15))
    return out.finalize()


def _base_point_quality(mesh, geom):
    """Best base-point minimum fan-tet quality per face.  Base points are tried in order (as OpenFOAM); a face
    leaves the loop as soon as a base point gives quality > 1e-15 on both sides, so the reported value is the
    first acceptable base point's quality (or the best one when none is acceptable)."""
    from .quality_geometry import _tet_quality
    nf = mesh.n_faces
    res = np.empty(nf)
    ncc = _neighbour_cc_all(mesh, geom)
    sz, fo, fn, P = mesh.face_sizes, mesh.face_offsets, mesh.face_nodes, mesh.points
    for n in np.unique(sz):
        F = np.flatnonzero(sz == n)
        for c0 in range(0, len(F), 200000):
            todo = F[c0:c0 + 200000]
            best = np.full(len(todo), -np.inf)
            pos = np.arange(len(todo))
            for b in range(n):
                if not len(pos):
                    break
                Fc = todo[pos]
                V = np.stack([fn[fo[Fc] + k] for k in range(n)], 1)
                oc = geom.cell_centres[mesh.owner[Fc]]
                nc = ncc[Fc]
                hasn = np.isfinite(nc[:, 0])
                ncz = np.where(hasn[:, None], nc, 0.0)
                mn = np.full(len(Fc), np.inf)
                pb = P[V[:, b]]
                for t in range(1, n - 1):
                    a = (t + b) % n
                    c = (a + 1) % n
                    pa, pc = P[V[:, a]], P[V[:, c]]
                    q0 = _tet_quality(oc, pb, pa, pc)
                    q1 = np.where(hasn, _tet_quality(ncz, pb, pc, pa), np.inf)
                    mn = np.minimum(mn, np.minimum(q0, q1))
                ok = mn > 1e-15
                best[pos[ok]] = mn[ok]
                best[pos[~ok]] = np.maximum(best[pos[~ok]], mn[~ok])
                pos = pos[~ok]
            res[todo] = best
    return res


def concave_cells(mesh, geom, **_):
    """1 if the centre of another face of the cell lies on the outer side of (or in) the plane of a face of the
    cell (primitiveMeshCheck::checkConcaveCells, planarCosAngle = 1e-6), else 0."""
    nc = mesh.n_cells
    offs, cf = mesh.cell_faces
    fc = geom.face_centres
    nh = geom.face_areas / np.maximum(geom.face_mag, VSMALL)[:, None]
    flag = np.zeros(nc, bool)
    nfc = np.diff(offs)
    # chunks of about 3M (face i, face j) pairs of the same cell
    pairs = np.cumsum(nfc.astype(np.int64) ** 2)
    c0 = 0
    while c0 < nc:
        c1 = int(np.searchsorted(pairs, (pairs[c0 - 1] if c0 else 0) + 3_000_000, side="right"))
        c1 = min(nc, max(c1, c0 + 1))
        k = nfc[c0:c1]
        kk1 = k * k
        cells = np.repeat(np.arange(c0, c1), kk1)
        base = np.repeat(offs[c0:c1], kk1)
        kk = np.repeat(k, kk1)
        loc = np.arange(len(cells)) - np.repeat(np.cumsum(kk1) - kk1, kk1)
        i = loc // kk
        j = loc % kk
        sel = i != j
        fi = cf[base[sel] + i[sel]]
        fj = cf[base[sel] + j[sel]]
        cs = cells[sel]
        sign = np.where(mesh.owner[fi] == cs, 1.0, -1.0)
        pc = fc[fj] - fc[fi]
        pc /= np.maximum(_norm(pc), VSMALL)[:, None]
        bad = _dot(pc, nh[fi]) * sign > -1e-6
        flag[np.unique(cs[bad])] = True
        c0 = c1
    out = EvalOutput.empty(nc)
    out.values[:] = flag.astype(float)
    out.aggregates["n_concave"] = int(flag.sum())
    return out.finalize()
