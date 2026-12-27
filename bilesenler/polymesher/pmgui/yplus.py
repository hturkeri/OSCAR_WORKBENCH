"""First cell height and y+ for enhanced wall treatment (EWT).  numpy only; no Qt.

Two questions, one module:

* **Before meshing** - :func:`suggest`: which first layer height ``h1`` (and how many layers) gives the wanted y+ for a
  flow (speed, length, gas state)?  An estimate from smooth-wall friction correlations.
* **After meshing / solving** - :func:`check_case`: how high are the first cells really, and which y+ did the solver
  get?  With a solution the answer is measured, and :func:`check_case` also returns the ``h1`` for the next mesh.

y+ belongs to the centre of the wall cell (OpenFOAM and Fluent both use it), and the centre of a first layer of height
``h1`` lies at ``h1 / 2``:  ``y+ = u_tau (h1 / 2) / nu``, so ``h1 = 2 y+ nu / u_tau``.

The wall law here is the one of the solver (``fgmEnhancedWallTreatment/ewtLaws.H``: Kader blending of ``u+ = y+`` and the
log law, kappa 0.41, E 9.8).  Description: docs/yplus_ewt.md.

Command line::

    python -m pmgui.yplus oner --hiz 60 --boy 0.02 --sicaklik 470 --basinc 370000 [--yplus 1] [--tur kanal|plaka]
    python -m pmgui.yplus denetle <vaka> [--zaman 0.04] [--yplus 1] [--json]
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys

import numpy as np

KAPPA, E_WALL = 0.41, 9.8          # ewtLaws.H defaults
REY_STAR = 200.0                   # border of the viscosity-affected region of the two-layer model
CELLS_REY = 10                     # cells wanted inside Re_y < REY_STAR (EWT practice)
K_PLUS_LOG = 1.0 / math.sqrt(0.09)  # k / u_tau^2 in the log layer (C_mu 0.09)
YP_SUBLAYER, YP_LOG = 5.0, 30.0    # viscous sublayer / start of the log layer
BANDS = (("y+ <= 1", 0.0, 1.0), ("1-5", 1.0, YP_SUBLAYER), ("5-30", YP_SUBLAYER, YP_LOG), ("> 30", YP_LOG, math.inf))
R_AIR = 287.05
MAX_WALK = 80


class YPlusError(ValueError):
    """Input or case that cannot be evaluated (Turkish message)."""


# ------------------------------------------------------------------------------------------------ wall law
def u_plus(yp, kappa=KAPPA, e=E_WALL):
    """u+(y+) of the solver's EWT law (vectorised)."""
    y = np.maximum(np.asarray(yp, float), 0.0)
    g = -0.01 * y ** 4 / (1 + 5 * y)
    turb = np.log(np.maximum(e * y, 1.0)) / kappa
    with np.errstate(divide="ignore", under="ignore"):
        ig = np.where(g > -1e-14, -np.inf, 1.0 / np.where(g == 0, -1e-300, g))
        return np.exp(g) * y + np.exp(ig) * turb


def y_plus_from_re(re_wall, kappa=KAPPA, e=E_WALL):
    """Inverse of Re = U y / nu = y+ u+(y+) (vectorised bisection on the monotone law)."""
    re_wall = np.maximum(np.asarray(re_wall, float), 0.0)
    lo = np.zeros_like(re_wall)
    hi = np.maximum(1.0, np.sqrt(re_wall))
    for _ in range(60):
        low = hi * u_plus(hi, kappa, e) < re_wall
        if not np.any(low):
            break
        hi = np.where(low, 2 * hi, hi)
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        below = mid * u_plus(mid, kappa, e) < re_wall
        lo, hi = np.where(below, mid, lo), np.where(below, hi, mid)
    return 0.5 * (lo + hi)


# ------------------------------------------------------------------------------------------------ estimate
def air(temperature, pressure):
    """(rho, mu) of air: ideal gas and Sutherland's law (1.716e-5 Pa s at 273.15 K, S = 110.4 K)."""
    if not (temperature > 0 and pressure > 0):
        raise YPlusError("Sıcaklık ve basınç sıfırdan büyük olmalı.")
    mu = 1.716e-5 * (temperature / 273.15) ** 1.5 * (273.15 + 110.4) / (temperature + 110.4)
    return pressure / (R_AIR * temperature), mu


def friction_velocity(speed, length, nu, kind="duct"):
    """(u_tau, Re, name of the correlation).  duct: length = hydraulic diameter, Darcy f of Petukhov (laminar
    64/Re below Re 2300); plate: length = distance from the leading edge, local c_f of Schlichting (laminar Blasius
    below Re 5e5)."""
    if not (speed > 0 and length > 0 and nu > 0):
        raise YPlusError("Hız, boy ve viskozite sıfırdan büyük olmalı.")
    re_l = speed * length / nu
    if kind == "duct":
        if re_l < 2300:
            f, name = 64 / re_l, "laminer kanal (64/Re)"
        else:
            f, name = (0.790 * math.log(re_l) - 1.64) ** -2, "Petukhov, pürüzsüz kanal"
        return speed * math.sqrt(f / 8), re_l, name
    if kind == "plate":
        if re_l < 5e5:
            cf, name = 0.664 / math.sqrt(re_l), "laminer düz plaka (Blasius)"
        else:
            cf, name = (2 * math.log10(re_l) - 0.65) ** -2.3, "Schlichting, düz plaka"
        return speed * math.sqrt(cf / 2), re_l, name
    raise YPlusError(f"Bilinmeyen akış türü: {kind} (duct | plate).")


def first_height(target, u_tau, nu):
    return 2.0 * target * nu / u_tau


def layers_for(target, growth, n_min=CELLS_REY):
    """Smallest layer count (>= n_min) whose stack covers Re_y < 200, taken as y+ = 200 / sqrt(k+) with the log-layer
    k+ = 1 / sqrt(C_mu) (about 110)."""
    need = REY_STAR / math.sqrt(K_PLUS_LOG)
    n, h, total = 0, 2.0 * target, 0.0
    while (total < need or n < n_min) and n < 200:
        total += h
        h *= max(growth, 1.0)
        n += 1
    return n


def suggest(speed, length, kind="duct", target=1.0, growth=1.2, temperature=None, pressure=None, rho=None, mu=None):
    """First layer height [m] and layer count for a target y+.  Gas: rho + mu, or air at temperature + pressure."""
    if not target > 0:
        raise YPlusError("Hedef y+ sıfırdan büyük olmalı.")
    if rho is None or mu is None:
        if temperature is None or pressure is None:
            raise YPlusError("Gaz için sıcaklık ve basınç (hava) ya da yoğunluk ve viskozite verin.")
        rho, mu = air(temperature, pressure)
    if not (rho > 0 and mu > 0):
        raise YPlusError("Yoğunluk ve viskozite sıfırdan büyük olmalı.")
    nu = mu / rho
    ut, re_l, name = friction_velocity(speed, length, nu, kind)
    n = layers_for(target, growth)
    h1 = first_height(target, ut, nu)
    total = h1 * n if growth <= 1 + 1e-12 else h1 * (growth ** n - 1) / (growth - 1)
    return {"h1_m": h1, "layers": n, "total_m": total, "growth": growth, "target_yplus": target, "u_tau_m_s": ut,
            "reynolds": re_l, "rho_kg_m3": rho, "mu_Pa_s": mu, "nu_m2_s": nu, "correlation": name, "estimate": True}


# ------------------------------------------------------------------------------------------------ OpenFOAM fields
_LIST = re.compile(rb"\s*(?:List<\w+>)?\s*(\d+)\s*(?:\(|\{)")


def _skip(b, i):
    """Skip white space and comments."""
    m = re.compile(rb"(?:\s+|//[^\n]*\n|/\*.*?\*/)*", re.S).match(b, i)
    return m.end()


def _value(b, i, width, ftype, n_default):
    """Field value starting at i ('uniform ..' / 'nonuniform List<..> N(..)') -> (array (n, width) or None, end index
    after ';').  Values this reader does not need (words, tables) come back as None."""
    if b.startswith(b"nonuniform", i):
        m = _LIST.match(b, i + 10)
        if not m:
            raise YPlusError("alan dosyası okunamadı (liste başı bulunamadı)")
        n, s = int(m.group(1)), m.end()
        k = 3 if re.search(rb"List<vector>", b[i:s]) else 1 if re.search(rb"List<scalar>", b[i:s]) else width
        if ftype is not None:
            if n == 0:
                return np.zeros((0, width)), b.index(b";", s) + 1
            size = n * k * ftype.itemsize
            a = np.frombuffer(b, ftype, n * k, s).astype(float).reshape(n, k)
            return a, b.index(b";", s + size) + 1
        e = b.index(b";", s)
        a = np.array(b[s:e].replace(b"(", b" ").replace(b")", b" ").split(), dtype=float)
        if a.size != n * k:
            raise YPlusError("alan dosyası okunamadı (eksik değer)")
        return a.reshape(n, k), e + 1
    e = b.index(b";", i)
    if b.startswith(b"uniform", i):
        a = np.array(b[i + 7:e].replace(b"(", b" ").replace(b")", b" ").split(), dtype=float)
        return np.broadcast_to(a, (n_default, a.size)), e + 1
    return None, e + 1


def read_field(path, n_cells, patch_sizes, width=1):
    """(internal values, {patch: values}) of a volScalarField / volVectorField file, ascii or binary.  Patches without a
    'value' entry are left out."""
    with open(path, "rb") as f:
        b = f.read()
    j = b.index(b"}", b.index(b"FoamFile")) if b"FoamFile" in b[:4096] else 0
    head = b[:j]
    ftype = None
    if re.search(rb"format\s+binary", head):
        ftype = np.dtype("<f4" if b"scalar=32" in head else "<f8")
    try:
        i = b.index(b"internalField", j) + len(b"internalField")
        internal, i = _value(b, _skip(b, i), width, ftype, n_cells)
        out = {}
        i = b.index(b"boundaryField", i) + len(b"boundaryField")
        i = b.index(b"{", i) + 1
        while True:
            i = _skip(b, i)
            if b[i:i + 1] in (b"}", b""):
                break
            e = b.index(b"{", i)
            name = b[i:e].strip().strip(b'"').decode("latin-1")
            i = e + 1
            depth = 1
            while depth:
                i = _skip(b, i)
                if b[i:i + 1] == b"}":
                    depth -= 1
                    i += 1
                    continue
                m = re.compile(rb"[^\s;{}]+").match(b, i)
                key, i = m.group(0), _skip(b, m.end())
                if b[i:i + 1] == b"{":
                    depth += 1
                    i += 1
                    continue
                v, i = _value(b, i, width, ftype, patch_sizes.get(name, 0))
                if key == b"value" and depth == 1 and v is not None:
                    out[name] = v
    except (ValueError, AttributeError, IndexError) as ex:
        if isinstance(ex, YPlusError):
            raise YPlusError(f"{path}: {ex}") from ex
        raise YPlusError(f"{path}: alan dosyası okunamadı ({ex})") from ex
    return internal, out


# ------------------------------------------------------------------------------------------------ mesh measures
def wall_heights(mesh, geom, patch):
    """Per face of a wall patch: distance of the owner cell centre from the face plane [m]."""
    f = np.arange(patch.start, patch.stop)
    n = geom.face_areas[f] / np.maximum(geom.face_mag[f], 1e-300)[:, None]
    return np.einsum("ij,ij->i", geom.face_centres[f] - geom.cell_centres[mesh.owner[f]], n)


def _cells_below_rey(mesh, geom, patch, k, nu):
    """Per wall face: number of cells of the column above it with Re_y = y sqrt(k) / nu < 200.  The column goes from
    each cell through its face most opposite to the wall; nu is the wall value (an estimate in strongly heated
    layers)."""
    offs, cfaces = mesh.cell_faces
    f0 = np.arange(patch.start, patch.stop)
    nrm = -geom.face_areas[f0] / np.maximum(geom.face_mag[f0], 1e-300)[:, None]   # into the fluid
    cell = mesh.owner[f0].copy()
    came = f0.copy()
    count = np.zeros(len(f0), int)
    alive = np.isfinite(nu)
    for _ in range(MAX_WALK):
        idx = np.flatnonzero(alive)
        if not idx.size:
            break
        c = cell[idx]
        y = np.einsum("ij,ij->i", geom.cell_centres[c] - geom.face_centres[f0[idx]], nrm[idx])
        inside = (y > 0) & (y * np.sqrt(np.maximum(k[c], 0)) / nu[idx] < REY_STAR)
        alive[idx[~inside]] = False
        idx, c = idx[inside], c[inside]
        if not idx.size:
            break
        count[idx] += 1
        size = offs[c + 1] - offs[c]
        row = np.repeat(np.arange(len(c)), size)
        start = np.concatenate([[0], np.cumsum(size)[:-1]])
        fc = cfaces[np.arange(size.sum()) - np.repeat(start, size) + np.repeat(offs[c], size)]
        sign = np.where(mesh.owner[fc] == c[row], 1.0, -1.0)
        d = sign * np.einsum("ij,ij->i", geom.face_areas[fc], nrm[idx][row]) / np.maximum(geom.face_mag[fc], 1e-300)
        d[fc == came[idx][row]] = -2
        best = np.maximum.reduceat(d, start)
        pick = np.full(len(c), -1)
        hit = np.flatnonzero(d == best[row])
        pick[row[hit]] = fc[hit]
        ok = pick < mesh.n_internal
        alive[idx[~ok]] = False
        idx, c, pick = idx[ok], c[ok], pick[ok]
        o = mesh.owner[pick]
        cell[idx] = np.where(o == c, mesh.neighbour[pick], o)
        came[idx] = pick
    return count


def _wpct(v, w, qs):
    """Area-weighted percentiles."""
    o = np.argsort(v)
    c = np.cumsum(w[o])
    return [float(v[o][min(np.searchsorted(c, q / 100 * c[-1]), len(v) - 1)]) for q in qs]


# ------------------------------------------------------------------------------------------------ case
def _times(d):
    out = {}
    if os.path.isdir(d):
        for e in os.listdir(d):
            try:
                t = float(e)
            except ValueError:
                continue
            if t > 0 and os.path.isfile(os.path.join(d, e, "U")):
                out[e] = t
    return out


def _parts(case, time):
    """[(polyMesh parent dir, time name or None)]: the case itself or, when the newest result is only in the
    processor folders, every processor folder."""
    root = _times(case)
    procs = sorted((d for d in os.listdir(case) if re.fullmatch(r"processor\d+", d)), key=lambda s: int(s[9:]))
    ptimes = _times(os.path.join(case, procs[0])) if procs else {}
    if time is not None:
        want = float(time)
        for src, ps in ((root, [case]), (ptimes, [os.path.join(case, p) for p in procs])):
            hit = [n for n, t in src.items() if math.isclose(t, want, rel_tol=1e-9)]
            if hit:
                return [(p, hit[0]) for p in ps]
        raise YPlusError(f"{time} zamanında U alanı yok. Olanlar: {', '.join(sorted({*root, *ptimes}, key=float)) or 'yok'}.")
    best_r = max(root, key=root.get) if root else None
    best_p = max(ptimes, key=ptimes.get) if ptimes else None
    if best_p is not None and (best_r is None or ptimes[best_p] > root[best_r]):
        return [(os.path.join(case, p), best_p) for p in procs]
    return [(case, best_r)]


def case_root(path):
    p = os.path.abspath(path)
    if os.path.basename(p) == "polyMesh":
        p = os.path.dirname(p)
    if os.path.basename(p) == "constant":
        p = os.path.dirname(p)
    return p


def _is_ewt(case):
    try:
        with open(os.path.join(case, "constant", "turbulenceProperties"), encoding="latin-1") as f:
            m = re.search(r"^\s*RASModel\s+(\w+)", f.read(), re.M)
    except OSError:
        return None, None
    return (m.group(1), "EWT" in m.group(1)) if m else (None, None)


def _patch_report(name, y, area, yp, cells, target):
    h = 2 * y
    r = {"patch": name, "faces": int(len(y)), "area_m2": float(area.sum())}
    p1, p50, p99 = _wpct(h, area, (1, 50, 99))
    r["h1_um"] = {"p1": p1 * 1e6, "p50": p50 * 1e6, "p99": p99 * 1e6}
    near = np.abs(h - p50) <= 0.1 * p50
    r["h1_within_10pct_area"] = float(area[near].sum() / area.sum())
    if yp is None:
        return r
    a, b, c = _wpct(yp, area, (50, 95, 99))
    r["yplus"] = {"p50": a, "p95": b, "p99": c, "max": float(yp.max())}
    r["yplus_bands_area"] = {n: float(area[(yp > lo if lo else yp >= 0) & (yp <= hi)].sum() / area.sum())
                             for n, lo, hi in BANDS}
    # u_tau / nu = y+ / y on every face: the height that gives the target y+ there
    need = 2 * target * y[yp > 0] / yp[yp > 0]
    if need.size:
        r["h1_for_target_um"] = _wpct(need, area[yp > 0], (1,))[0] * 1e6   # 99 % of the area at or below the target
    if cells is not None:
        ok = cells >= 0
        if ok.any():
            r["cells_rey200"] = {"p10": _wpct(cells[ok].astype(float), area[ok], (10,))[0],
                                 "p50": _wpct(cells[ok].astype(float), area[ok], (50,))[0],
                                 "area_ge_10": float(area[ok][cells[ok] >= CELLS_REY].sum() / area[ok].sum())}
    return r


def verdict(rep, target=1.0):
    """(state, Turkish sentence) of a report with y+: 'resolved' | 'sublayer' | 'buffer' | 'log'."""
    if "yplus" not in rep:
        return None, ""
    p95, b = rep["yplus"]["p95"], rep["yplus_bands_area"]
    if p95 <= max(target, 1.0):
        return "resolved", "duvara kadar çözümlü (y+ ≤ 1)"
    if p95 <= YP_SUBLAYER:
        return "sublayer", "ilk hücre viskoz alt tabakada (y+ ≤ 5): kabul edilebilir"
    if b["> 30"] > 0.5:
        return "log", "ilk hücre logaritmik bölgede: EWT duvar fonksiyonu gibi çalışıyor"
    return "buffer", "ilk hücre ara bölgede (y+ 5-30): EWT burada harman formülüne dayanır, duvar çözümlü değildir"


def check_case(path, time=None, target=1.0, patches=None, nu=None, u_tau=None, log=lambda s: None):
    """First cell heights of the wall patches of an OpenFOAM case and, with a solution, the y+ the solver got.

    y+ comes from the solver's ``yPlus`` field; without it from U and ``nu`` with the EWT law; without a solution from
    ``u_tau`` and ``nu`` (estimates); otherwise only the heights are reported."""
    from .meshio_poly import read_openfoam_polymesh
    from .quality_geometry import QualityGeometry
    if not target > 0:
        raise YPlusError("Hedef y+ sıfırdan büyük olmalı.")
    case = case_root(path)
    if not os.path.isdir(case):
        raise YPlusError(f"Klasör yok: {case}")
    if os.path.isfile(os.path.join(case, "faces")):   # a bare polyMesh folder
        parts = [(case, None)]
    else:
        parts = _parts(case, time)
    model, ewt = _is_ewt(case)
    acc, source, seen = {}, None, set()
    for d, t in parts:
        mesh = read_openfoam_polymesh(d)
        geom = QualityGeometry(mesh)
        log(f"ağ okundu: {d} ({mesh.n_cells} hücre)")
        sizes = {p.name: p.size for p in mesh.patches}
        fld = {}
        if t is not None:
            for name, w in (("U", 3), ("k", 1), ("yPlus", 1)):
                fn = os.path.join(d, t, name)
                if os.path.isfile(fn):
                    fld[name] = read_field(fn, mesh.n_cells, sizes, w)
        for p in mesh.patches:
            if p.type != "wall":
                continue
            seen.add(p.name)
            if not p.size or (patches and p.name not in patches):
                continue
            f = np.arange(p.start, p.stop)
            y, area = wall_heights(mesh, geom, p), geom.face_mag[f]
            own = mesh.owner[f]
            speed = None
            if "U" in fld:
                n = geom.face_areas[f] / np.maximum(area, 1e-300)[:, None]
                du = fld["U"][0][own] - fld["U"][1].get(p.name, np.zeros((1, 3)))
                speed = np.linalg.norm(du - np.einsum("ij,ij->i", du, n)[:, None] * n, axis=1)
            yp, src, nuw = None, None, None
            v = fld["yPlus"][1].get(p.name) if "yPlus" in fld else None
            if v is not None and len(v) == p.size:
                yp, src = np.array(v[:, 0]), "solver"
            elif speed is not None and nu:
                yp, src = y_plus_from_re(speed * y / nu), "U + nu"
            elif u_tau and nu:
                yp, src = y * u_tau / nu, "u_tau (tahmin)"
            source = source or src
            cells = None
            if yp is not None and "k" in fld:
                if nu:
                    nuw = np.full(p.size, float(nu))
                elif ewt and speed is not None:       # EWT law: U y / nu = y+ u+
                    with np.errstate(divide="ignore", invalid="ignore"):
                        nuw = np.where(yp > 0, speed * y / (yp * u_plus(yp)), np.nan)
                        nuw[~(nuw > 0)] = np.nan
                if nuw is not None:
                    cells = _cells_below_rey(mesh, geom, p, fld["k"][0][:, 0], nuw)
                    cells[~np.isfinite(nuw)] = -1
            acc.setdefault(p.name, []).append((y, area, yp, cells))
    if patches and set(patches) - seen:
        raise YPlusError(f"Duvar yaması yok: {', '.join(sorted(set(patches) - seen))}. Olanlar: {', '.join(sorted(seen))}.")
    if not acc:
        raise YPlusError("Ağda duvar (type wall) yaması yok.")

    def cat(items, j):
        xs = [it[j] for it in items]
        return None if any(x is None for x in xs) else np.concatenate(xs)
    reps = [_patch_report(n, *(cat(it, j) for j in range(4)), target) for n, it in acc.items()]
    every = [x for it in acc.values() for x in it]
    total = _patch_report("tüm duvarlar", *(cat(every, j) for j in range(4)), target)
    for r in (*reps, total):
        s, txt = verdict(r, target)
        if s:
            r["state"], r["verdict_tr"] = s, txt
    out = {"case": case, "time": parts[0][1], "parallel_parts": len(parts) if len(parts) > 1 else 0,
           "turbulence_model": model, "ewt": ewt, "yplus_source": source, "target_yplus": target,
           "patches": reps, "all_walls": total}
    need = [r["h1_for_target_um"] for r in reps if "h1_for_target_um" in r]
    if need:
        out["h1_next_um"] = min(need)   # one height for all walls: the strictest patch decides
    return out


# ------------------------------------------------------------------------------------------------ text
def fmt_um(um):
    return f"{um:.3g} µm" if um < 1000 else f"{um / 1000:.3g} mm"


def suggest_text(s):
    return (f"h1 = {fmt_um(s['h1_m'] * 1e6)}, {s['layers']} katman (büyüme {s['growth']:g}), toplam "
            f"{fmt_um(s['total_m'] * 1e6)}.\nu_tau ≈ {s['u_tau_m_s']:.3g} m/s, Re = {s['reynolds']:.3g} "
            f"({s['correlation']}). Bu bir tahmindir; çözümden sonra denetleyin.")


def report_text(r):
    L = []
    if r["time"] is not None:
        L.append(f"Çözüm zamanı {r['time']}" + (f", {r['parallel_parts']} parça" if r["parallel_parts"] else "") +
                 (f", model {r['turbulence_model']}" if r["turbulence_model"] else ""))
    if r["yplus_source"] is None:
        L.append("Çözüm yok: yalnız ilk katman yükseklikleri ölçüldü.")
    for p in [*r["patches"], r["all_walls"]]:
        h = p["h1_um"]
        s = (f"{p['patch']}: h1 medyan {fmt_um(h['p50'])} (%1-%99: {fmt_um(h['p1'])} - {fmt_um(h['p99'])}), alanın "
             f"%{100 * p['h1_within_10pct_area']:.0f}'i medyana ±%10")
        if "yplus" in p:
            y = p["yplus"]
            s += f"; y+ medyan {y['p50']:.2g}, %95 {y['p95']:.2g}, en büyük {y['max']:.2g}: {p['verdict_tr']}"
        if "cells_rey200" in p:
            s += f"; Re_y < 200 içinde medyan {p['cells_rey200']['p50']:.0f} hücre (istenen {CELLS_REY})"
        L.append(s)
    if "h1_next_um" in r:
        L.append(f"y+ ≤ {r['target_yplus']:g} için h1 = {fmt_um(r['h1_next_um'])} (en sıkı yamanın alanının %99'u). "
                 "Kaba ağdaki u_tau'dan hesaplanır; yeni çözümde yeniden denetleyin.")
    if r["ewt"] is False and r["yplus_source"]:
        L.append("Not: bu vaka EWT kullanmıyor; eşikler EWT içindir.")
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m pmgui.yplus", description="EWT için ilk hücre yüksekliği ve y+")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("oner", help="hedef y+ için h1 tahmini")
    a.add_argument("--hiz", type=float, required=True, help="m/s")
    a.add_argument("--boy", type=float, required=True, help="m: kanalda hidrolik çap, plakada hücum kenarından uzaklık")
    a.add_argument("--tur", choices=("kanal", "plaka"), default="kanal")
    a.add_argument("--sicaklik", type=float, help="K (hava)")
    a.add_argument("--basinc", type=float, help="Pa (hava)")
    a.add_argument("--rho", type=float, help="kg/m3")
    a.add_argument("--mu", type=float, help="Pa s")
    a.add_argument("--buyume", type=float, default=1.2)
    c = sub.add_parser("denetle", help="biten ağda / çözümde h1 ve y+")
    c.add_argument("vaka")
    c.add_argument("--zaman")
    c.add_argument("--nu", type=float, help="m2/s (yPlus alanı yoksa)")
    c.add_argument("--yama", nargs="*")
    for p in (a, c):
        p.add_argument("--yplus", type=float, default=1.0, help="hedef y+ (varsayılan 1)")
        p.add_argument("--json", action="store_true")
    o = ap.parse_args(argv)
    try:
        if o.cmd == "oner":
            r = suggest(o.hiz, o.boy, "duct" if o.tur == "kanal" else "plate", o.yplus, o.buyume, o.sicaklik, o.basinc,
                        o.rho, o.mu)
            txt = suggest_text(r)
        else:
            r = check_case(o.vaka, o.zaman, o.yplus, o.yama, o.nu)
            txt = report_text(r)
    except (YPlusError, OSError, ValueError) as ex:
        print(f"HATA: {ex}", file=sys.stderr)
        return 2
    print(json.dumps(r, ensure_ascii=False, indent=1) if o.json else txt)
    return 0


if __name__ == "__main__":
    sys.exit(main())
