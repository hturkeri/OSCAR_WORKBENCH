"""Fluent-family evaluators: only definitions documented in the ANSYS Fluent User's Guide.

Primary sources (fetched 2026-11-19; the equation images of the help pages could not be retrieved, so every
implemented formula is backed by the TEXT of the pages; see docs/kalite_metrikleri.md):

[FUG-6.2.2]  Fluent User's Guide 2024 R2, 6.2.2 Mesh Quality (solution mode)
             https://ansyshelp.ansys.com/public/Views/Secured/corp/v242/en/flu_ug/flu_ug_GridQuality.html
[FUG-6.3.3.4] Fluent User's Guide 2024 R2 (Meshing mode), 6.3.3.4 Quality Measure
             https://ansyshelp.ansys.com/public/Views/Secured/corp/v242/en/flu_ug/tgd_user_report.html
[ICM-OQ]     ICEM CFD help 2024 R2, "Orthogonal Quality" (Fluent definition)
             https://ansyshelp.ansys.com/public/Views/Secured/corp/v242/en/icm_help/iedit_fluentortho.html
[F63-UG]     Fluent 6.3 User's Guide 6.2.2 (cell squish, aspect ratio thresholds)
             https://wwwafs.portici.enea.it/project/neptunius/docs/fluent/html/ug/node167.htm

The orthogonal-quality family is managed by :class:`OrthogonalQualityEvaluator` (its own interface, section 6
of the specification): it owns the per-face cosine terms and derives Orthogonal Quality, Inverse Orthogonal
Quality and Ortho Skew from them with the documented, type-dependent rules.
"""
from __future__ import annotations

import numpy as np

from .meshio_poly import TET, PYRAMID, PRISM, HEX, POLYPRISM, POLYHEDRON, TRI, QUAD, CELL_TYPE_NAMES
from .quality_base import EvalOutput, apply_cell_invalid, apply_face_invalid, VALID, NA
from .quality_geometry import QualityGeometry, VSMALL, _cross, _dot, _norm

STANDARD_TYPES = (TET, PYRAMID, PRISM, HEX)
SKEW_GT1 = ("skewness_gt_1", "Fluent: skewness > 1 geçersiz eleman (içbükey köşe / ters hücre) [6.3.3.4]")


def _skew_invalid(out):
    """Fluent UG 6.3.3.4: 'values above 1 are invalid' -- kept raw, counted as INVALID, never clamped."""
    out.mark_invalid((out.status != 1) & np.isfinite(out.values) & (out.values > 1.0), *SKEW_GT1)
    return out


def _na_types(out, mesh, types, reason_fmt):
    ct = mesh.cell_types
    for t in types:
        out.mark_na(ct == t, CELL_TYPE_NAMES[t], reason_fmt.format(CELL_TYPE_NAMES[t]))


# =============================================================================================== skewness
def face_equiangle_skewness_all(mesh, geom):
    """Normalized equiangle skewness of triangles and quads [FUG-6.3.3.4 Eq. 6-2]:
    max((theta_max - theta_e)/(180 - theta_e), (theta_e - theta_min)/theta_e), theta_e = 60 (tri) / 90 (quad).
    NaN for polygons (theta_e not documented)."""
    def f():
        st = geom.face_stats()
        te = np.where(mesh.face_sizes == 3, 60.0, np.where(mesh.face_sizes == 4, 90.0, np.nan))
        return np.maximum((st["max_angle"] - te) / (180.0 - te), (te - st["min_angle"]) / te)
    return geom.memo("fl_face_equiangle", f)


def face_equiangle_skewness(mesh, geom, **_):
    out = EvalOutput.empty(mesh.n_faces)
    out.values[:] = face_equiangle_skewness_all(mesh, geom)
    out.mark_na(mesh.face_sizes > 4, "polygon", "çokgen yüz (n>4): Fluent eşaçı skewness ideal açısı yalnız üçgen "
                "(60°) ve dörtgen (90°) için belgelenmiş")
    apply_face_invalid(out, geom)
    return _skew_invalid(out).finalize()


def cell_equiangle_skewness_all(mesh, geom):
    """Cell value = maximum face skewness over the faces of the cell [FUG-6.3.3.4: 'The cell skewness will be
    the maximum skewness computed for any face']; NaN for cells with a polygonal face."""
    def f():
        fs = face_equiangle_skewness_all(mesh, geom)
        r = np.full(mesh.n_cells, -np.inf)
        np.maximum.at(r, mesh.owner, np.where(np.isnan(fs), np.inf, fs))
        if mesh.n_internal:
            np.maximum.at(r, mesh.neighbour, np.where(np.isnan(fs[:mesh.n_internal]), np.inf, fs[:mesh.n_internal]))
        r[np.isinf(r)] = np.nan
        return r
    return geom.memo("fl_cell_equiangle", f)


def equiangle_skewness(mesh, geom, **_):
    out = EvalOutput.empty(mesh.n_cells)
    out.values[:] = cell_equiangle_skewness_all(mesh, geom)
    _na_types(out, mesh, (POLYPRISM, POLYHEDRON),
              "{}: Fluent normalized equiangle skewness yalnız tri/quad yüzlü hücreler (tet, piramit, prizma, hex) için tanımlı")
    apply_cell_invalid(out, geom)
    return _skew_invalid(out).finalize()


def _tet_vertices(mesh, cells):
    """(n, 4) vertex ids of tetrahedral cells (first face + the opposite vertex of the second face)."""
    offs, cf = mesh.cell_faces
    f1 = cf[offs[cells]]
    f2 = cf[offs[cells] + 1]
    fo, fn = mesh.face_offsets, mesh.face_nodes
    a = np.stack([fn[fo[f1] + k] for k in range(3)], 1)
    b = np.stack([fn[fo[f2] + k] for k in range(3)], 1)
    notin = (b[:, :, None] != a[:, None, :]).all(2)
    d = b[np.arange(len(cells)), np.argmax(notin, 1)]
    return np.concatenate([a, d[:, None]], 1)


def equivolume_skewness_all(mesh, geom):
    """Equilateral-volume skewness of tets [FUG-6.3.3.4 Eq. 6-1]: (V_opt - V)/V_opt, V_opt = volume of the
    equilateral tet with the same circumradius R: V_opt = 8 sqrt(3) R^3 / 27.  NaN for other cells."""
    def f():
        r = np.full(mesh.n_cells, np.nan)
        tets = np.flatnonzero(mesh.cell_types == TET)
        if len(tets):
            v = _tet_vertices(mesh, tets)
            P = mesh.points
            a = P[v[:, 0]]
            A, B, C = P[v[:, 1]] - a, P[v[:, 2]] - a, P[v[:, 3]] - a
            vol6 = _dot(A, _cross(B, C))
            num = (_dot(A, A)[:, None] * _cross(B, C) + _dot(B, B)[:, None] * _cross(C, A)
                   + _dot(C, C)[:, None] * _cross(A, B))
            with np.errstate(divide="ignore", invalid="ignore"):
                R = _norm(num) / (2.0 * np.abs(vol6))
                vopt = 8.0 * np.sqrt(3.0) / 27.0 * R ** 3
                r[tets] = (vopt - np.abs(vol6) / 6.0) / vopt
        return r
    return geom.memo("fl_equivolume", f)


def equivolume_skewness(mesh, geom, **_):
    out = EvalOutput.empty(mesh.n_cells)
    out.values[:] = equivolume_skewness_all(mesh, geom)
    _na_types(out, mesh, (PYRAMID, PRISM, HEX, POLYPRISM, POLYHEDRON),
              "{}: Fluent equilateral-volume skewness yalnız tetrahedron için tanımlı (Eq. 6-1)")
    apply_cell_invalid(out, geom)
    return _skew_invalid(out).finalize()


def fluent_cell_skewness_all(mesh, geom, tet_method="equivolume"):
    """Fluent (meshing mode) cell skewness: tets by the selected tet method (default Equilateral Volume
    Deviation), pyramids/prisms/hexes by normalized equiangle; NaN for polygonal prisms/polyhedra."""
    ea = cell_equiangle_skewness_all(mesh, geom)
    if tet_method == "equiangle":
        return ea
    ev = equivolume_skewness_all(mesh, geom)
    return np.where(mesh.cell_types == TET, ev, ea)


def fluent_skewness(mesh, geom, tet_method="equivolume", **_):
    out = EvalOutput.empty(mesh.n_cells)
    out.values[:] = fluent_cell_skewness_all(mesh, geom, tet_method)
    _na_types(out, mesh, (POLYPRISM, POLYHEDRON),
              "{}: Fluent kılavuzu çokyüzlü hücre skewness'ini tanımlamıyor (Eq. 6-1 yalnız tet, Eq. 6-2 tri/quad yüzlü hücreler)")
    apply_cell_invalid(out, geom)
    out.aggregates["tet_method"] = tet_method
    return _skew_invalid(out).finalize()


# =============================================================================================== orthogonal family
class OrthogonalQualityEvaluator:
    """Orthogonal-quality family [FUG-6.2.2, FUG-6.3.3.4, ICM-OQ].

    Per face i of a cell with outward area vector A_i, f_i = (face centroid - cell centroid) and c_i =
    (neighbour centroid - cell centroid):
        orthogonality(cell) = min_i min( A_i.f_i/(|A_i||f_i|), A_i.c_i/(|A_i||c_i|) )
    The c_i term does not exist for boundary faces ('the vector across the boundary face is ignored',
    [FUG-6.3.3.4] Ortho Skew); cyclic faces use the transformed neighbour centroid.
        Orthogonal Quality:  tet/prism/pyramid: min(orthogonality, 1 - cell skewness); hex/polyhedron:
                             orthogonality  [FUG-6.2.2], [ICM-OQ].  Range -1..1, not clamped.
        Inverse OQ:          1 - Orthogonal Quality  [FUG-6.3.3.4]
        Ortho Skew:          max_i (1 - cos) over the same vectors = 1 - orthogonality; pyramids:
                             max(cell skewness, that)  [FUG-6.3.3.4 Eqs. 6-5, 6-6]

    Variant parameters exist only for the documented-variant investigation (reference comparison):
    centroid = 'volume' (default; volume centroid by pyramid decomposition, exact for planar faces),
    'face_mean' (average of face centroids) or 'vertex_mean' (average of the cell's distinct vertices);
    boundary = 'face_vector' (default, documented) or 'none' (boundary faces ignored completely)."""

    definition_version = "fluent-oq-2024R2-v1"

    def __init__(self, mesh, geom: QualityGeometry, centroid="volume", boundary="face_vector",
                 tet_method="equivolume"):
        self.mesh, self.geom = mesh, geom
        self.centroid, self.boundary, self.tet_method = centroid, boundary, tet_method

    def cell_centroids(self):
        g, m = self.geom, self.mesh
        if self.centroid == "volume":
            return g.cell_centres
        if self.centroid == "face_mean":
            return g.cell_centres_estimate
        if self.centroid == "vertex_mean":
            return g.memo("vertex_mean_cc", lambda: _vertex_mean_centres(m))
        raise ValueError(self.centroid)

    def face_terms(self):
        """(cos_f_owner, cos_f_neighbour (NaN on boundary), cos_c (NaN on non-coupled boundary)) per face."""
        key = ("fl_oq_terms", self.centroid)

        def f():
            m, g = self.mesh, self.geom
            cc = self.cell_centroids()
            A, fc, am = g.face_areas, g.face_centres, g.face_mag
            ni = m.n_internal
            fo = fc - cc[m.owner]
            cos_fo = _dot(A, fo) / (am * _norm(fo) + VSMALL)
            cos_fn = np.full(m.n_faces, np.nan)
            if ni:
                fn = fc[:ni] - cc[m.neighbour]
                cos_fn[:ni] = _dot(-A[:ni], fn) / (am[:ni] * _norm(fn) + VSMALL)
            ncc = np.full((m.n_faces, 3), np.nan)
            ncc[:ni] = cc[m.neighbour]
            if self.centroid == "volume":
                ncc[ni:] = g.coupled_cc
            else:
                # the coupled transform is that of the volume centroids; apply the same displacement
                ncc[ni:] = g.coupled_cc + 0.0
            d = ncc - cc[m.owner]
            cos_c = _dot(A, d) / (am * _norm(d) + VSMALL)
            return cos_fo, cos_fn, cos_c
        return self.geom.memo(key, f)

    def orthogonality(self):
        m = self.mesh
        cos_fo, cos_fn, cos_c = self.face_terms()
        ni = m.n_internal
        tO = np.fmin(cos_fo, cos_c)  # fmin ignores NaN (boundary c term)
        if self.boundary == "none":
            tO = np.where(np.isnan(cos_c), np.inf, tO)
        tN = np.fmin(cos_fn[:ni], cos_c[:ni])
        r = np.full(m.n_cells, np.inf)
        np.minimum.at(r, m.owner, tO)
        if ni:
            np.minimum.at(r, m.neighbour, tN)
        r[np.isinf(r)] = np.nan
        return r

    def orthogonal_quality(self):
        orth = self.orthogonality()
        ct = self.mesh.cell_types
        withsk = (ct == TET) | (ct == PRISM) | (ct == PYRAMID)
        if not withsk.any():  # hex / polyhedral meshes: no skewness term (and no face-angle pass needed)
            return orth
        sk = fluent_cell_skewness_all(self.mesh, self.geom, self.tet_method)
        return np.where(withsk, np.fmin(orth, 1.0 - sk), orth)

    def inverse_orthogonal_quality(self):
        return 1.0 - self.orthogonal_quality()

    def ortho_skew(self):
        r = 1.0 - self.orthogonality()
        ct = self.mesh.cell_types
        if not (ct == PYRAMID).any():
            return r
        sk = fluent_cell_skewness_all(self.mesh, self.geom, self.tet_method)
        return np.where(ct == PYRAMID, np.fmax(r, sk), r)

    # ------------------------------------------------------------------------------------- outputs
    def output(self, which):
        m = self.mesh
        out = EvalOutput.empty(m.n_cells)
        out.values[:] = {"oq": self.orthogonal_quality, "ioq": self.inverse_orthogonal_quality,
                         "orthoskew": self.ortho_skew, "orth": self.orthogonality}[which]()
        apply_cell_invalid(out, self.geom)
        out.aggregates.update(centroid=self.centroid, boundary=self.boundary, tet_method=self.tet_method)
        return out.finalize()


def _vertex_mean_centres(mesh):
    own = np.repeat(mesh.owner, mesh.face_sizes)
    ni = mesh.n_internal
    nei = np.repeat(mesh.neighbour, mesh.face_sizes[:ni])
    cells = np.concatenate([own, nei])
    nodes = np.concatenate([mesh.face_nodes, mesh.face_nodes[:mesh.face_offsets[ni]]])
    key = np.unique(cells * np.int64(mesh.n_points) + nodes)
    c = key // mesh.n_points
    n = key % mesh.n_points
    cnt = np.bincount(c, minlength=mesh.n_cells)
    return np.stack([np.bincount(c, mesh.points[n, k], mesh.n_cells) for k in range(3)], 1) / np.maximum(cnt, 1)[:, None]


def orthogonal_quality(mesh, geom, tet_method="equivolume", centroid="volume", boundary="face_vector", **_):
    return OrthogonalQualityEvaluator(mesh, geom, centroid=centroid, boundary=boundary,
                                      tet_method=tet_method).output("oq")


def inverse_orthogonal_quality(mesh, geom, tet_method="equivolume", centroid="volume", boundary="face_vector", **_):
    return OrthogonalQualityEvaluator(mesh, geom, centroid=centroid, boundary=boundary,
                                      tet_method=tet_method).output("ioq")


def ortho_skew(mesh, geom, tet_method="equivolume", **_):
    return OrthogonalQualityEvaluator(mesh, geom, tet_method=tet_method).output("orthoskew")


def face_orthogonal_quality(mesh, geom, **_):
    """Surface (face) orthogonal quality [ICM-OQ, FUG-6.3.3.4 Eq. 6-7 vectors]: per face, minimum over its edges
    of cos(edge normal e_n, face centroid -> edge centroid vector), e_n = edge x face normal (in-plane, outward)."""
    nf = mesh.n_faces
    r = np.empty(nf)
    fc = geom.face_centres
    nh = geom.face_areas / np.maximum(geom.face_mag, VSMALL)[:, None]
    for f0, f1, nodes, sizes, loffs, fid, nxt, prv in geom._chunks():
        if f1 == f0:
            continue
        P = mesh.points[nodes]
        Q = P[nxt]
        e = Q - P
        en = _cross(e, nh[f0:f1][fid])
        v = 0.5 * (P + Q) - fc[f0:f1][fid]
        c = _dot(en, v) / (_norm(en) * _norm(v) + VSMALL)
        r[f0:f1] = np.minimum.reduceat(c, loffs)
    out = EvalOutput.empty(nf)
    out.values[:] = r
    apply_face_invalid(out, geom)
    return out.finalize()


# =============================================================================================== aspect ratio etc.
def fluent_aspect_ratio(mesh, geom, **_):
    """[FUG-6.2.2], [FUG-6.3.3.4 'Fluent Aspect Ratio']: max/min over {normal distances cell centroid -> face
    centroids} U {distances cell centroid -> nodes}; any cell type incl. polyhedra (unit cube: 0.866/0.5)."""
    m, g = mesh, geom
    st = g.face_stats()
    cc = g.cell_centres
    nh = g.face_areas / np.maximum(g.face_mag, VSMALL)[:, None]
    ni = m.n_internal
    dn_o = np.abs(_dot(nh, g.face_centres - cc[m.owner]))
    dmax = np.full(m.n_cells, -np.inf)
    dmin = np.full(m.n_cells, np.inf)
    np.maximum.at(dmax, m.owner, st["own_node_dmax"])
    np.minimum.at(dmin, m.owner, np.minimum(st["own_node_dmin"], dn_o))
    if ni:
        dn_n = np.abs(_dot(nh[:ni], g.face_centres[:ni] - cc[m.neighbour]))
        # node distances to the neighbour centre are in nei_node_* (internal + coupled); internal part used
        np.maximum.at(dmax, m.neighbour, st["nei_node_dmax"][:ni])
        np.minimum.at(dmin, m.neighbour, np.minimum(st["nei_node_dmin"][:ni], dn_n))
    with np.errstate(divide="ignore", invalid="ignore"):
        ar = dmax / dmin
    out = EvalOutput.empty(m.n_cells)
    out.values[:] = ar
    apply_cell_invalid(out, g)
    return out.finalize()


def edge_ratio(mesh, geom, **_):
    """[FUG-6.3.3.4 Edge Ratio]: longest / shortest edge of the element (cells: over the edges of all faces)."""
    st = geom.face_stats()
    m = mesh
    mx = np.full(m.n_cells, -np.inf)
    mn = np.full(m.n_cells, np.inf)
    np.maximum.at(mx, m.owner, st["max_edge"])
    np.minimum.at(mn, m.owner, st["min_edge"])
    if m.n_internal:
        np.maximum.at(mx, m.neighbour, st["max_edge"][:m.n_internal])
        np.minimum.at(mn, m.neighbour, st["min_edge"][:m.n_internal])
    with np.errstate(divide="ignore", invalid="ignore"):
        r = mx / mn
    out = EvalOutput.empty(m.n_cells)
    out.values[:] = r
    out.mark_invalid(mn <= 0, "zero_edge", "sıfır uzunluklu kenar")
    apply_cell_invalid(out, geom)
    return out.finalize()


def face_edge_ratio(mesh, geom, **_):
    st = geom.face_stats()
    with np.errstate(divide="ignore", invalid="ignore"):
        r = st["max_edge"] / st["min_edge"]
    out = EvalOutput.empty(mesh.n_faces)
    out.values[:] = r
    out.mark_invalid(st["min_edge"] <= 0, "zero_edge", "sıfır uzunluklu kenar")
    apply_face_invalid(out, geom)
    return out.finalize()


def size_change(mesh, geom, **_):
    """[FUG-6.3.3.4 Size Change]: ratio of the cell volume to the volume of each face-neighbour cell.  The
    per-cell reduction (largest of V_n/V and V/V_n over the face neighbours, >= 1) is this product's choice and
    is stated as such (the guide only says min and max values are reported)."""
    m, g = mesh, geom
    v = g.cell_volumes
    ni = m.n_internal
    o, n = m.owner[:ni], m.neighbour
    with np.errstate(divide="ignore", invalid="ignore"):
        r = np.maximum(v[o] / v[n], v[n] / v[o])
    res = np.full(m.n_cells, -np.inf)
    if ni:
        np.maximum.at(res, o, r)
        np.maximum.at(res, n, r)
    out = EvalOutput.empty(m.n_cells)
    out.values[:] = res
    out.mark_na(np.isinf(res), "no_neighbour", "komşu hücresi olmayan hücre (oran tanımsız)")
    apply_cell_invalid(out, g)
    return out.finalize()


def face_size_change(mesh, geom, **_):
    """Boundary faces: largest area ratio (>= 1) to the edge-adjacent faces of the boundary surface."""
    m, g = mesh, geom
    edges, (eo, ef) = m.boundary_edges
    out = EvalOutput.empty(m.n_faces)
    out.mark_na(np.arange(m.n_faces) < m.n_internal, "internal_face",
                "iç yüz: yüz boyut değişimi yüzey (sınır) ağı için hesaplanır")
    res = np.full(m.n_faces, -np.inf)
    cnt = np.diff(eo)
    two = np.flatnonzero(cnt == 2)
    if len(two):
        a, b = ef[eo[two]], ef[eo[two] + 1]
        A = g.face_mag
        with np.errstate(divide="ignore", invalid="ignore"):
            r = np.maximum(A[a] / A[b], A[b] / A[a])
        np.maximum.at(res, a, r)
        np.maximum.at(res, b, r)
    out.values[:] = res
    out.mark_na(np.isinf(res), "no_neighbour", "kenar komşusu olmayan yüz")
    apply_face_invalid(out, g)
    return out.finalize()


def squish(mesh, geom, **_):
    """Cell squish [FUG-6.3.3.4 Eq. 6-3 vectors; F63-UG]: max over faces of 1 - A_i.f_i/(|A_i||f_i|)."""
    ev = OrthogonalQualityEvaluator(mesh, geom)
    cos_fo, cos_fn, _ = ev.face_terms()
    m = mesh
    r = np.full(m.n_cells, -np.inf)
    np.maximum.at(r, m.owner, 1.0 - cos_fo)
    if m.n_internal:
        np.maximum.at(r, m.neighbour, 1.0 - cos_fn[:m.n_internal])
    out = EvalOutput.empty(m.n_cells)
    out.values[:] = r
    apply_cell_invalid(out, geom)
    return out.finalize()


def face_squish(mesh, geom, **_):
    """Face squish [FUG-6.3.3.4 Eq. 6-3; F63-UG]: 1 - A.c/(|A||c|), c = vector between the adjacent cell
    centroids (internal and cyclic faces)."""
    _, _, cos_c = OrthogonalQualityEvaluator(mesh, geom).face_terms()
    out = EvalOutput.empty(mesh.n_faces)
    out.values[:] = 1.0 - cos_c
    out.mark_na(np.isnan(cos_c), "boundary_face", "sınır yüzü: komşu hücre merkezi yok")
    apply_face_invalid(out, geom)
    return out.finalize()


def dihedral_angle(mesh, geom, **_):
    """[FUG-6.3.3.4 Dihedral Angle]: angle between the normals of adjacent faces (faces only, 0..180).  Per
    boundary face: the largest angle to its edge-adjacent faces of the boundary surface (all zones)."""
    m, g = mesh, geom
    edges, (eo, ef) = m.boundary_edges
    res = np.full(m.n_faces, -np.inf)
    cnt = np.diff(eo)
    two = np.flatnonzero(cnt == 2)
    nh = g.face_areas / np.maximum(g.face_mag, VSMALL)[:, None]
    if len(two):
        a, b = ef[eo[two]], ef[eo[two] + 1]
        ang = np.degrees(np.arccos(np.clip(_dot(nh[a], nh[b]), -1, 1)))
        np.maximum.at(res, a, ang)
        np.maximum.at(res, b, ang)
    out = EvalOutput.empty(m.n_faces)
    out.values[:] = res
    out.mark_na(np.arange(m.n_faces) < m.n_internal, "internal_face", "iç yüz: dihedral açı yüzey ağı için tanımlı")
    out.mark_na(np.isinf(res), "no_neighbour", "kenar komşusu olmayan veya çoklu bağlı kenarlı yüz")
    apply_face_invalid(out, g)
    return out.finalize()
