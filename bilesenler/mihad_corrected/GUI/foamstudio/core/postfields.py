"""Fluent-named derived quantities computed from OpenFOAM fields.

Every quantity is described by (category, label, unit, function).  The
functions take a dict-like array accessor ``get(name)`` returning a numpy
array (cell or point data) or None, and a context with material data.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class PostContext:
    incompressible: bool = True
    rho: float = 1.225
    nu: float = 1.5e-5
    operating_pressure: float = 101325.0
    cp: float = 1006.0
    fgm: bool = False
    phases: tuple | None = None             # VOF: rho, mu of the liquid, then of the gas


def _mag(u):
    return np.linalg.norm(u, axis=1)


def _rho(get, ctx):
    r = get("rho")
    if r is not None:
        return r
    r = get("fgm_rho_kg_m3")
    if r is not None:
        return r
    if ctx.phases:
        return _mix(get, ctx, 0)
    return None if ctx.fgm else ctx.rho


def _mix(get, ctx, i):
    """VOF mixture density (i = 0) or viscosity (i = 1)."""
    a = get("alpha.liquid")
    return None if a is None else a * ctx.phases[i] + (1 - a) * ctx.phases[i + 2]


def _p_static(get, ctx):
    p = get("p")
    if p is None:
        return None
    if ctx.incompressible:
        return p * ctx.rho
    if ctx.phases:                          # interFoam pressures are gauge
        return p
    return p - ctx.operating_pressure


def _p_abs(get, ctx):
    p = get("p")
    if p is None:
        return None
    if ctx.incompressible:
        return p * ctx.rho + ctx.operating_pressure
    if ctx.phases:
        return p + ctx.operating_pressure
    return p


def _p_dyn(get, ctx):
    u = get("U")
    if u is None:
        return None
    rho = _rho(get, ctx)
    return None if rho is None else 0.5 * rho * _mag(u) ** 2


def _p_total(get, ctx):
    ps, pd = _p_static(get, ctx), _p_dyn(get, ctx)
    if ps is None or pd is None:
        return None
    return ps + pd


def _comp(i):
    def f(get, ctx):
        u = get("U")
        return None if u is None else u[:, i]
    return f


def _field(name, scale=1.0):
    def f(get, ctx):
        a = get(name)
        if a is None:
            return None
        if a.ndim > 1:
            return _mag(a) * scale
        return a * scale
    return f


def _mu_t(get, ctx):
    nut = get("nut")
    if nut is None:
        return None
    rho = _rho(get, ctx)
    return None if rho is None else nut * rho


def _visc_ratio(get, ctx):
    nut = get("nut")
    if nut is None:
        return None
    if ctx.fgm:
        mu = get("fgm_mu_Pa_s")
        if mu is None:
            mu = get("thermo_mu")
        if mu is None:
            mu = get("thermo:mu")
        rho = _rho(get, ctx)
        return None if mu is None or rho is None else nut * rho / mu
    if ctx.phases:
        rho, mu = _rho(get, ctx), _mix(get, ctx, 1)
        return None if rho is None or mu is None else nut * rho / mu
    return nut / ctx.nu


def _vel_mag(get, ctx):
    u = get("U")
    return None if u is None else _mag(u)


QUANTITIES = [
    # category, key, label, unit, function, needs
    ("Pressure", "static-pressure", "Static Pressure", "Pa", _p_static, ("p",)),
    ("Pressure", "total-pressure", "Total Pressure", "Pa", _p_total, ("p", "U")),
    ("Pressure", "dynamic-pressure", "Dynamic Pressure", "Pa", _p_dyn, ("U",)),
    ("Pressure", "absolute-pressure", "Absolute Pressure", "Pa", _p_abs, ("p",)),
    ("Pressure", "p_rgh", "p_rgh (OpenFOAM)", "Pa", _field("p_rgh"), ("p_rgh",)),
    ("Pressure", "p-raw", "p (OpenFOAM field)", "", _field("p"), ("p",)),
    ("Density", "density", "Density", "kg/m3", _field("rho"), ("rho",)),
    ("Phases", "vof-liquid", "Volume Fraction (liquid)", "", _field("alpha.liquid"),
     ("alpha.liquid",)),
    ("Density", "density-vof", "Density (VOF mixture)", "kg/m3", _rho, ("alpha.liquid",)),
    ("Velocity", "velocity-magnitude", "Velocity Magnitude", "m/s", _vel_mag, ("U",)),
    ("Velocity", "x-velocity", "X Velocity", "m/s", _comp(0), ("U",)),
    ("Velocity", "y-velocity", "Y Velocity", "m/s", _comp(1), ("U",)),
    ("Velocity", "z-velocity", "Z Velocity", "m/s", _comp(2), ("U",)),
    ("Temperature", "temperature", "Static Temperature", "K", _field("T"), ("T",)),
    ("Turbulence", "tke", "Turbulent Kinetic Energy (k)", "m2/s2", _field("k"), ("k",)),
    ("Turbulence", "epsilon", "Turbulent Dissipation Rate (Epsilon)", "m2/s3",
     _field("epsilon"), ("epsilon",)),
    ("Turbulence", "omega", "Specific Dissipation Rate (Omega)", "1/s", _field("omega"),
     ("omega",)),
    ("Turbulence", "nutilda", "Modified Turbulent Viscosity", "m2/s", _field("nuTilda"),
     ("nuTilda",)),
    ("Turbulence", "mu-t", "Turbulent Viscosity", "kg/m-s", _mu_t, ("nut",)),
    ("Turbulence", "visc-ratio", "Turbulent Viscosity Ratio", "", _visc_ratio, ("nut",)),
    ("Turbulence", "yplus", "Wall Yplus", "", _field("yPlus"), ("yPlus",)),
    ("Wall Fluxes", "wall-heat-flux", "Total Surface Heat Flux", "W/m2", _field("wallHeatFlux"),
     ("wallHeatFlux",)),
    ("Wall Fluxes", "yplus-w", "Wall Yplus", "", _field("yPlus"), ("yPlus",)),
    ("Radiation", "incident-radiation", "Incident Radiation", "W/m2", _field("G"), ("G",)),
    ("Radiation", "absorption-coef", "Absorption Coefficient", "1/m", _field("a"), ("a", "G")),
    ("Wall Fluxes", "radiation-heat-flux", "Radiation Heat Flux", "W/m2", _field("qr"), ("qr",)),
    ("Soot", "soot-volume-fraction", "Soot Volume Fraction", "", _field("sootFv"), ("sootFv",)),
    ("Soot", "soot", "Mass Fraction of Soot", "", _field("Ysoot"), ("Ysoot",)),
    ("Soot", "soot-diameter", "Mean Soot Particle Diameter", "m", _field("sootDiameter"),
     ("sootDiameter",)),
    ("Emissions", "emis-no", "Mass Fraction of NO (transported)", "", _field("YNO_emis"), ("YNO_emis",)),
    ("Emissions", "emis-hcn", "Mass Fraction of HCN (transported)", "", _field("YHCN_emis"),
     ("YHCN_emis",)),
    ("Emissions", "emis-co", "Mass Fraction of CO (transported)", "", _field("YCO_emis"), ("YCO_emis",)),
    # FGM / partially premixed combustion (Fluent "Pdf" and "Premixed Combustion")
    ("Pdf", "fmean", "Mean Mixture Fraction", "", _field("Zmean"), ("Zmean",)),
    ("Pdf", "fvar", "Mixture Fraction Variance", "", _field("Zvar"), ("Zvar",)),
    ("Pdf", "fseg", "Normalized Mixture Fraction Variance", "", _field("g"), ("g",)),
    ("Pdf", "fseg-rad", "Normalized Mixture Fraction Variance", "", _field("Zseg"), ("Zseg",)),
    ("Pdf", "enthalpy", "Enthalpy (absolute)", "J/kg", _field("ha"), ("ha",)),
    ("Pdf", "heat-loss", "Heat Loss/Gain Parameter (eta)", "", _field("eta"), ("eta",)),
    ("Premixed Combustion", "progress", "Progress Variable", "", _field("cNorm"), ("cNorm",)),
    ("Premixed Combustion", "progress-phys", "Unnormalized Progress Variable (C)", "",
     _field("C"), ("C",)),
    ("Premixed Combustion", "reaction-rate", "Progress Source (omega_C)", "kg/m3-s",
     _field("fgm_omega_C_kg_m3_s"), ("fgm_omega_C_kg_m3_s",)),
    ("Wall Film", "film-thickness", "Film Thickness", "m", _field("wallFilmThickness"), ("wallFilmThickness",)),
    ("Wall Film", "film-temperature", "Film Temperature", "K", _field("wallFilmTemperature"), ("wallFilmTemperature",)),
    ("Wall Film", "film-evaporation", "Film Evaporation Rate", "kg/m2-s", _field("wallFilmEvaporation"), ("wallFilmEvaporation",)),
    ("Discrete Phase", "dpm-mass-source", "DPM Mass Source", "kg/m3-s", _field("massSource"),
     ("massSource",)),
]


def _species_quantity(name: str) -> tuple:
    sp = name[len("fgm_Y_"):]
    return ("Species", f"species:{name}", f"Mass fraction of {sp}", "", _field(name), (name,))


def available_quantities(field_names: set[str]) -> list[tuple]:
    out = []
    for q in QUANTITIES:
        if all(n in field_names for n in q[5]):
            out.append(q)
    for n in sorted(field_names):
        if n.startswith("fgm_Y_"):
            out.append(_species_quantity(n))
    return out


def categories(field_names: set[str]) -> dict[str, list[tuple]]:
    cats: dict[str, list[tuple]] = {}
    for q in available_quantities(field_names):
        cats.setdefault(q[0], []).append(q)
    return cats


def quantity(key: str):
    for q in QUANTITIES:
        if q[1] == key:
            return q
    if key.startswith("species:"):
        return _species_quantity(key[len("species:"):])
    return None


def compute(ds, key: str, ctx: PostContext, point_data: bool = True):
    """Evaluate quantity *key* on a pyvista dataset.  Returns (array, is_point)."""
    q = quantity(key)
    if q is None:
        return None, point_data
    use_point = point_data

    def get(name):
        arrs = ds.point_data if use_point else ds.cell_data
        if name in arrs:
            return np.asarray(arrs[name])
        return None

    arr = q[4](get, ctx)
    if arr is None and use_point:
        use_point = False
        arr = q[4](get, ctx)
    if arr is None:
        return None, use_point
    arr = np.asarray(arr, dtype=float)
    if arr.ndim == 0:
        n = ds.n_points if use_point else ds.n_cells
        arr = np.full(n, float(arr))
    return arr, use_point
