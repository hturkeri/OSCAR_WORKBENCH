"""Data-preparation step of the quality pipeline: geometry cache shared by all metrics of one mesh.

:class:`QualityGeometry` is built once per :class:`~pmgui.meshio_poly.PolyMesh` and holds face centres / area
vectors and cell centres / volumes computed EXACTLY like OpenFOAM v1912 (primitiveMeshFaceCentresAndAreas.C,
primitiveMeshCellCentresAndVols.C), so OpenFOAM-family metrics reproduce checkMesh.  Further per-face statistics
that need a pass over the face-vertex incidences (edge lengths, corner angles, flatness, concavity, node
distances to cell centres, face-tet decomposition quality) are computed lazily in one chunked pass and cached.

Thread safety: the object is safe to share between threads; lazily computed members are guarded by a lock and
are deterministic.  There is no module-level mutable state.
"""
from __future__ import annotations

import threading

import numpy as np

from .meshio_poly import PolyMesh

ROOTVSMALL = 1.0e-150
VSMALL = 1.0e-300
SMALL = 1.0e-15
GREAT = 1.0e15


def _dot(a, b):
    return np.einsum("ij,ij->i", a, b)


def _norm(a):
    return np.sqrt(np.einsum("ij,ij->i", a, a))


def _xs(t):
    """(x, y, z) tuple -> (n, 3) array."""
    return np.stack(t, 1)


def _tc(a, b):
    """cross product of SoA tuples."""
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _td(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _tsub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _tn(a):
    return np.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])


def _cross(a, b):
    """Row-wise cross product of (n, 3) arrays (several times faster than np.cross for long arrays)."""
    a0, a1, a2 = a[:, 0], a[:, 1], a[:, 2]
    b0, b1, b2 = b[:, 0], b[:, 1], b[:, 2]
    out = np.empty(a.shape if a.ndim == 2 else (len(b), 3))
    out[:, 0] = a1 * b2 - a2 * b1
    out[:, 1] = a2 * b0 - a0 * b2
    out[:, 2] = a0 * b1 - a1 * b0
    return out


class QualityGeometry:
    """Geometry cache (data preparation).  ``chunk_faces`` bounds the memory of face-vertex passes."""

    def __init__(self, mesh: PolyMesh, chunk_faces: int = 300_000, face_centre: str = "openfoam"):
        self.mesh = mesh
        self.chunk_faces = int(chunk_faces)
        self.face_centre_mode = face_centre
        self._lock = threading.RLock()
        self._memo = {}
        self._X = tuple(np.ascontiguousarray(mesh.points[:, k]) for k in range(3))
        self._compute_basic()

    # --------------------------------------------------------------------------------------------- caching
    def memo(self, key, fn):
        """Cache fn() under key (metric arrays, derived fields).  Deterministic, thread safe."""
        with self._lock:
            if key not in self._memo:
                self._memo[key] = fn()
            return self._memo[key]

    def _chunks(self):
        m = self.mesh
        nf, offs, sz = m.n_faces, m.face_offsets, m.face_sizes
        for f0 in range(0, nf, self.chunk_faces):
            f1 = min(nf, f0 + self.chunk_faces)
            a0, a1 = int(offs[f0]), int(offs[f1])
            nodes = m.face_nodes[a0:a1]
            sizes = sz[f0:f1]
            loffs = offs[f0:f1] - a0
            fid = np.repeat(np.arange(f1 - f0), sizes)
            nxt = np.arange(1, a1 - a0 + 1)
            nxt[loffs + sizes - 1] = loffs
            prv = np.arange(-1, a1 - a0 - 1)
            prv[loffs] = loffs + sizes - 1
            yield f0, f1, nodes, sizes, loffs, fid, nxt, prv

    # --------------------------------------------------------------------------------------------- basic
    def _compute_basic(self):
        m = self.mesh
        nf = m.n_faces
        pts = m.points
        fc = np.empty((nf, 3))
        sf = np.empty((nf, 3))
        rad = np.empty(nf)
        X = self._X
        for f0, f1, nodes, sizes, loffs, fid, nxt, prv in self._chunks():
            if f1 == f0:
                continue
            P = tuple(c[nodes] for c in X)
            est = tuple(np.add.reduceat(c, loffs) / sizes for c in P)
            Q = tuple(c[nxt] for c in P)
            E = tuple(c[fid] for c in est)
            EP = _tsub(E, P)
            n = _tc(_tsub(Q, P), EP)
            rad[f0:f1] = np.maximum.reduceat(_tn(EP), loffs)
            sumN = _xs(tuple(np.add.reduceat(c, loffs) for c in n))
            if self.face_centre_mode == "vertex_mean":
                fc[f0:f1] = _xs(est)
                sf[f0:f1] = 0.5 * sumN
                continue
            a = _tn(n)
            sumA = np.add.reduceat(a, loffs)
            sumAc = _xs(tuple(np.add.reduceat(a * (P[k] + Q[k] + E[k]), loffs) for k in range(3)))
            ok = sumA >= ROOTVSMALL
            with np.errstate(invalid="ignore", divide="ignore"):
                fc[f0:f1] = np.where(ok[:, None], sumAc / (3.0 * sumA[:, None]), _xs(est))
            sf[f0:f1] = np.where(ok[:, None], 0.5 * sumN, 0.0)
        self.face_centres = fc
        self.face_areas = sf
        self.face_radius = rad  # largest vertex distance from the vertex mean (degeneracy scale)
        self.face_mag = _norm(sf) if nf else np.zeros(0)
        nc = m.n_cells
        nfc = np.maximum(m.cell_n_faces, 1).astype(np.float64)
        own, nei, ni = m.owner, m.neighbour, m.n_internal
        cest = np.stack([m._cell_sum(fc[:, k]) for k in range(3)], 1) / nfc[:, None] if nc else np.zeros((0, 3))
        pyr_o = _dot(sf, fc - cest[own]) if nf else np.zeros(0)
        pyr_n = _dot(sf[:ni], cest[nei] - fc[:ni]) if ni else np.zeros(0)
        pc_o = 0.75 * fc + 0.25 * cest[own] if nf else np.zeros((0, 3))
        pc_n = 0.75 * fc[:ni] + 0.25 * cest[nei] if ni else np.zeros((0, 3))
        vol3 = np.bincount(own, pyr_o, nc) + (np.bincount(nei, pyr_n, nc) if ni else 0.0)
        cc = np.empty((nc, 3))
        for k in range(3):
            s = np.bincount(own, pyr_o * pc_o[:, k], nc)
            if ni:
                s += np.bincount(nei, pyr_n * pc_n[:, k], nc)
            cc[:, k] = s
        big = np.abs(vol3) > VSMALL
        cc[big] /= vol3[big, None]
        cc[~big] = cest[~big]
        self.cell_centres_estimate = cest
        self.cell_centres = cc
        self.cell_volumes = vol3 / 3.0
        self.coupled_cc = self._coupled_neighbour_centres()

    # --------------------------------------------------------------------------------------------- coupling
    def _coupled_neighbour_centres(self):
        """For boundary faces of cyclic patches: the neighbour cell centre transformed into this side's frame
        (as OpenFOAM swapBoundaryCellPositions).  NaN for non-coupled boundary faces.  Rotational transforms use
        the declared axis/centre and the angle fitted from the paired face centres; otherwise a translation
        fitted from the paired face centres."""
        m = self.mesh
        nb = m.n_faces - m.n_internal
        out = np.full((nb, 3), np.nan)
        self.coupled_patches = []
        self.coupled_info = {}
        names = {p.name: k for k, p in enumerate(m.patches)}
        for p in m.patches:
            if "cyclic" not in p.type or "neighbourPatch" not in p.extra:
                continue
            q = m.patches[names[p.extra["neighbourPatch"]]] if p.extra["neighbourPatch"] in names else None
            if q is None or q.size != p.size:
                continue
            fa = self.face_centres[p.start:p.stop]
            fb = self.face_centres[q.start:q.stop]
            ccb = self.cell_centres[m.owner[q.start:q.stop]]
            T = _fit_transform(fa, fb, p.extra)
            out[p.start - m.n_internal:p.stop - m.n_internal] = T(ccb)
            self.coupled_patches.append(p.name)
            self.coupled_info[p.name] = {"neighbourPatch": q.name, "residual": float(np.max(_norm(T(fb) - fa)))
                                         if p.size else 0.0}
        return out

    @property
    def is_coupled_face(self):
        m = self.mesh
        c = np.zeros(m.n_faces, bool)
        c[m.n_internal:] = np.isfinite(self.coupled_cc[:, 0])
        return c

    def neighbour_centres(self):
        """(face ids, neighbour centre) for internal + coupled faces."""
        m = self.mesh
        ni = m.n_internal
        cpl = np.flatnonzero(np.isfinite(self.coupled_cc[:, 0])) + ni
        ids = np.concatenate([np.arange(ni), cpl])
        nc = np.concatenate([self.cell_centres[m.neighbour], self.coupled_cc[cpl - ni]])
        return ids, nc

    # --------------------------------------------------------------------------------------------- face pass
    def face_stats(self):
        """Per-face statistics from passes over the face-vertex incidences, computed lazily by group:

        edges/angles group: min_edge, max_edge (edge lengths); min_angle, max_angle (3-D interior corner angles in
          degrees, 0..360; a corner is reflex when (e_next x e_prev) points against the face normal); of_flatness (OpenFOAM faceFlatness, 1
          for triangles); of_concavity (OpenFOAM faceConcavity max sin, maxDeg 10)
        node-distance group: own_node_dmax/dmin, nei_node_dmax/dmin (node distances to the owner / neighbour
          cell centre; neighbour NaN on non-coupled boundary faces)
        centre-tet group: own_tet_q, nei_tet_q (minimum oriented quality of the face-centre decomposition tets
          (p_i, p_i+1, x_f, C) as checkFaceTets, sign normalised so that positive = valid)"""
        return _LazyStats(self)

    def _group_edges(self):
        m = self.mesh
        nf = m.n_faces
        out = {k: np.empty(nf) for k in ("min_edge", "max_edge", "min_angle", "max_angle", "of_flatness",
                                         "of_concavity")}
        maxsin = np.sin(np.deg2rad(10.0))
        X = self._X
        for f0, f1, nodes, sizes, loffs, fid, nxt, prv in self._chunks():
            if f1 == f0:
                continue
            P = tuple(c[nodes] for c in X)
            e = tuple(c[nxt] - c for c in P)           # edge to the next vertex
            L = _tn(e)
            out["min_edge"][f0:f1] = np.minimum.reduceat(L, loffs)
            out["max_edge"][f0:f1] = np.maximum.reduceat(L, loffs)
            fmag = self.face_mag[f0:f1]
            with np.errstate(invalid="ignore", divide="ignore"):
                nh = self.face_areas[f0:f1] / (fmag + VSMALL)[:, None]
            N = tuple(nh[:, k][fid] for k in range(3))
            u = tuple(-c[prv] for c in e)               # edge to the previous vertex
            cr = _tc(e, u)
            # 3-D corner angle; reflex (> 180) when e x u points against the face normal
            ang = np.degrees(np.arctan2(_tn(cr), _td(e, u)))
            ang = np.where(_td(cr, N) < 0, 360.0 - ang, ang)
            out["min_angle"][f0:f1] = np.minimum.reduceat(ang, loffs)
            out["max_angle"][f0:f1] = np.maximum.reduceat(ang, loffs)
            # OpenFOAM faceFlatness: |S| / sum |triangle(p_i, p_i+1, x_f) areas| for faces with > 3 vertices
            FC = tuple(self.face_centres[f0:f1, k][fid] for k in range(3))
            tri = 0.5 * _tn(_tc(e, _tsub(FC, P)))
            sumA = np.add.reduceat(tri, loffs)
            fl = np.ones(f1 - f0)
            big = (sizes > 3) & (fmag > ROOTVSMALL)
            fl[big] = fmag[big] / (sumA[big] + ROOTVSMALL)
            out["of_flatness"][f0:f1] = fl
            # OpenFOAM faceConcavity (ePrev = p[fp0]-p[fp0-1], e10 = p[fp0+1]-p[fp0])
            eu = tuple(c / (L + VSMALL) for c in e)
            ep = tuple(c[prv] for c in eu)
            en = _tc(ep, eu)
            men = _tn(en)
            cand = (L[prv] > SMALL) & (L > SMALL) & ~(men < maxsin)
            with np.errstate(invalid="ignore", divide="ignore"):
                conc = cand & (_td(en, N) / np.where(men > 0, men, 1.0) < SMALL)
            out["of_concavity"][f0:f1] = np.maximum.reduceat(np.where(conc, men, 0.0), loffs)
        return out

    def _nei_cc_faces(self):
        nf = self.mesh.n_faces
        ncc = np.full((nf, 3), np.nan)
        ids, cc = self.neighbour_centres()
        ncc[ids] = cc
        return ncc

    def _group_nodes(self, tets=False):
        m = self.mesh
        nf = m.n_faces
        keys = ("own_tet_q", "nei_tet_q") if tets else ("own_node_dmax", "own_node_dmin", "nei_node_dmax",
                                                         "nei_node_dmin")
        out = {k: np.full(nf, np.nan) for k in keys}
        ncc_all = self._nei_cc_faces()
        X = self._X
        cc = self.cell_centres
        for f0, f1, nodes, sizes, loffs, fid, nxt, prv in self._chunks():
            if f1 == f0:
                continue
            P = tuple(c[nodes] for c in X)
            own = m.owner[f0:f1]
            C = tuple(cc[own, k][fid] for k in range(3))
            FC = tuple(self.face_centres[f0:f1, k][fid] for k in range(3))
            if tets:
                Q = tuple(c[nxt] for c in P)
                out["own_tet_q"][f0:f1] = np.minimum.reduceat(-_tet_quality_t(P, Q, FC, C), loffs)
            else:
                d = _tn(_tsub(P, C))
                out["own_node_dmax"][f0:f1] = np.maximum.reduceat(d, loffs)
                out["own_node_dmin"][f0:f1] = np.minimum.reduceat(d, loffs)
            ncc = ncc_all[f0:f1]
            has = np.isfinite(ncc[:, 0])
            if has.any():
                sel = has[fid]
                Cn = tuple(ncc[:, k][fid[sel]] for k in range(3))
                Ps = tuple(c[sel] for c in P)
                lo_sel = np.flatnonzero(has)
                cnt = sizes[has]
                lo2 = np.zeros(len(cnt), np.int64)
                np.cumsum(cnt[:-1], out=lo2[1:])
                if tets:
                    Qs = tuple(c[nxt][sel] for c in P)
                    FCs = tuple(c[sel] for c in FC)
                    out["nei_tet_q"][f0 + lo_sel] = np.minimum.reduceat(_tet_quality_t(Ps, Qs, FCs, Cn), lo2)
                else:
                    dn = _tn(_tsub(Ps, Cn))
                    out["nei_node_dmax"][f0 + lo_sel] = np.maximum.reduceat(dn, lo2)
                    out["nei_node_dmin"][f0 + lo_sel] = np.minimum.reduceat(dn, lo2)
        return out

    @property
    def points(self):
        return self.mesh.points

    # --------------------------------------------------------------------------------------------- helpers
    def degenerate_faces(self, rel=1e-12):
        """Faces whose area vector vanishes: |S| <= rel * r^2, r = largest vertex distance from the vertex mean
        (collinear / coincident vertices), or non-finite."""
        def f():
            r = self.face_radius
            return (self.face_mag <= rel * r * r) | ~np.isfinite(self.face_mag) | (r <= 0)
        return self.memo("degenerate_faces", f)

    def invalid_cells(self):
        """(mask, reason codes) of cells with non-positive / non-finite volume or a degenerate face.
        code 1 = negative or zero volume, 2 = degenerate (zero-area) face, 3 = non-finite geometry."""
        def f():
            m = self.mesh
            v = self.cell_volumes
            code = np.zeros(m.n_cells, np.int8)
            deg = self.degenerate_faces()
            hasdeg = m._cell_sum(deg.astype(float)) > 0
            code[hasdeg] = 2
            code[v <= 0] = 1
            code[~np.isfinite(v) | ~np.isfinite(self.cell_centres).all(1)] = 3
            return code
        return self.memo("invalid_cells", f)


class _LazyStats(dict):
    _GROUPS = {"edges": ("min_edge", "max_edge", "min_angle", "max_angle", "of_flatness", "of_concavity"),
               "nodes": ("own_node_dmax", "own_node_dmin", "nei_node_dmax", "nei_node_dmin"),
               "tets": ("own_tet_q", "nei_tet_q")}

    def __init__(self, geom):
        super().__init__()
        self._g = geom

    def __missing__(self, key):
        for grp, keys in self._GROUPS.items():
            if key in keys:
                fn = {"edges": self._g._group_edges, "nodes": lambda: self._g._group_nodes(False),
                      "tets": lambda: self._g._group_nodes(True)}[grp]
                d = self._g.memo("face_stats_" + grp, fn)
                self.update(d)
                return d[key]
        raise KeyError(key)


def _tet_quality_t(a, b, c, d):
    """OpenFOAM tetrahedron::quality() on SoA tuples: signed volume / (8/(9 sqrt 3) R^3 + ROOTVSMALL), with R from
    tetrahedron::circumRadius() (same algebra as OpenFOAM, GREAT for |denominator| < ROOTVSMALL)."""
    A, B, C = _tsub(b, a), _tsub(c, a), _tsub(d, a)
    lam = _td(C, C) - _td(A, C)
    mu = _td(B, B) - _td(A, B)
    ba = _tc(B, A)
    ca = _tc(C, A)
    den = _td(C, ba)
    with np.errstate(invalid="ignore", divide="ignore"):
        x = tuple(0.5 * A[k] + (lam * ba[k] - mu * ca[k]) / (2.0 * den) for k in range(3))
        R = _tn(x)
    R = np.where((np.abs(den) < ROOTVSMALL) | ~np.isfinite(R), GREAT, np.minimum(R, GREAT))
    vol6 = _td(_tc(A, B), C)
    return (vol6 / 6.0) / (8.0 / (9.0 * np.sqrt(3.0)) * R ** 3 + ROOTVSMALL)


def _tet_quality(a, b, c, d):
    """_tet_quality_t on (n, 3) arrays."""
    T = lambda v: (v[:, 0], v[:, 1], v[:, 2])
    return _tet_quality_t(T(a), T(b), T(c), T(d))


def _fit_transform(fa, fb, extra):
    """Transform mapping side-B positions onto side A (fitted from paired face centres)."""
    def parse_vec(s):
        return np.array([float(x) for x in s.strip("() ").split()])
    if len(fa) == 0:
        return lambda x: x
    cands = []
    t = (fa - fb).mean(0)
    cands.append((np.max(_norm(fb + t - fa)), lambda x, t=t: x + t))
    if "rotationAxis" in extra:
        ax = parse_vec(extra["rotationAxis"])
        ax = ax / np.linalg.norm(ax)
        c0 = parse_vec(extra.get("rotationCentre", "(0 0 0)"))
        # fitted angle: mean signed angle between projected radius vectors
        ra = fa - c0
        rb = fb - c0
        ra -= np.outer(ra @ ax, ax)
        rb -= np.outer(rb @ ax, ax)
        s = _dot(_cross(rb, ra), np.tile(ax, (len(ra), 1)))
        cth = _dot(rb, ra)
        th = float(np.arctan2(s.sum(), cth.sum()))
        K = np.array([[0, -ax[2], ax[1]], [ax[2], 0, -ax[0]], [-ax[1], ax[0], 0]])
        Rm = np.eye(3) + np.sin(th) * K + (1 - np.cos(th)) * K @ K
        f = lambda x, Rm=Rm, c0=c0: (x - c0) @ Rm.T + c0
        cands.append((np.max(_norm(f(fb) - fa)), f))
    cands.sort(key=lambda t: t[0])
    return cands[0][1]
