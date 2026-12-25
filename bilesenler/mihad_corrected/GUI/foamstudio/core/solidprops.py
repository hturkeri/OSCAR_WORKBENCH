"""Temperature-dependent Cp and thermal conductivity of solids.

OpenFOAM v2106 has polynomials (hPolynomial / polynomial transport, 8 coefficients) but no tables
for solidThermo. A piecewise-linear table is therefore written as a least-squares polynomial; the
deviation at the table points is shown in the dialog and in Check Case.

A temperature-dependent Cp costs accuracy: the enthalpy condition of OpenFOAM (mixedEnergy) blends
h(T) of the cell and of the other side linearly, so the wall heat flux is off by up to half the
relative change of Cp between the two temperatures, on any mesh. A steady solution does not depend
on Cp, so steady cases get a constant one; Check Case gives the estimate for transient cases.
"""
from __future__ import annotations

from dataclasses import replace

import numpy as np

from .model import Material

METHODS = [("constant", "constant"), ("piecewise-linear", "piecewise-linear"),
           ("polynomial", "polynomial")]
N_COEFFS = 8
FIT_DEGREE = 3
LABELS = {"cp": "Cp", "k": "thermal conductivity"}
UNITS = {"cp": "J/kg-K", "k": "W/m-K"}


def points(mat: Material, prop: str) -> list[tuple[float, float]]:
    return sorted((float(t), float(v)) for t, v in getattr(mat, f"{prop}_points"))


def coefficients(mat: Material, prop: str) -> list[float]:
    """c0, c1, ... of value = c0 + c1 T + c2 T^2 + ... (T in K). ValueError: incomplete input."""
    method = getattr(mat, f"{prop}_method")
    if method == "constant":
        return [float(getattr(mat, prop))]
    if method == "polynomial":
        c = [float(x) for x in getattr(mat, f"{prop}_coeffs")]
        if not c or len(c) > N_COEFFS:
            raise ValueError(f"{mat.name}: enter 1 to {N_COEFFS} polynomial coefficients for "
                             f"{LABELS[prop]}.")
        return c
    pts = points(mat, prop)
    if len(pts) < 2 or len({t for t, _ in pts}) != len(pts):
        raise ValueError(f"{mat.name}: enter at least two different temperatures for "
                         f"{LABELS[prop]}.")
    t, v = np.array(pts).T
    fit = np.polynomial.Polynomial.fit(t, v, min(len(pts) - 1, FIT_DEGREE))
    return [float(c) for c in fit.convert().coef]


def evaluate(mat: Material, prop: str, temperature):
    return np.polynomial.polynomial.polyval(temperature, coefficients(mat, prop))


def fit_deviation(mat: Material, prop: str) -> float:
    """Largest relative difference between a piecewise-linear table and the written polynomial."""
    if getattr(mat, f"{prop}_method") != "piecewise-linear":
        return 0.0
    t, v = np.array(points(mat, prop)).T
    return float(np.max(np.abs(evaluate(mat, prop, t) - v) / np.maximum(np.abs(v), 1e-30)))


def varies(mat: Material) -> bool:
    return mat.cp_method != "constant" or mat.k_method != "constant"


def describe(mat: Material, prop: str) -> str:
    method = getattr(mat, f"{prop}_method")
    return f"{getattr(mat, prop):g} {UNITS[prop]}" if method == "constant" else method


def constant_cp(mat: Material, temperature: float) -> Material:
    """The material of a steady case: Cp(temperature)."""
    if mat.cp_method == "constant":
        return mat
    return replace(mat, cp_method="constant", cp=float(evaluate(mat, "cp", temperature)))


def cp_flux_error(mat: Material, t_min: float, t_max: float) -> float:
    """Largest relative error of a wall heat flux caused by Cp(T), see above."""
    lo, hi = (float(evaluate(mat, "cp", t)) for t in (t_min, t_max))
    return abs(hi - lo) / (hi + lo)


def thermophysical_properties(mat: Material, fnum) -> dict:
    """heSolidThermo dictionary; needs a checked material."""
    if not varies(mat):
        transport, thermo = "constIso", "hConst"
        thermodynamics = {"Cp": fnum(mat.cp), "Hf": 0}
        conduction = {"kappa": fnum(mat.k)}
    else:
        def coeffs(prop):
            c = coefficients(mat, prop)
            return "(" + " ".join(fnum(x) for x in c + [0.0] * (N_COEFFS - len(c))) + ")"
        transport, thermo = "polynomial", "hPolynomial"
        thermodynamics = {"Hf": 0, "Sf": 0, f"CpCoeffs<{N_COEFFS}>": coeffs("cp")}
        conduction = {f"kappaCoeffs<{N_COEFFS}>": coeffs("k")}
    return {"thermoType": {"type": "heSolidThermo", "mixture": "pureMixture",
                           "transport": transport, "thermo": thermo,
                           "equationOfState": "rhoConst", "specie": "specie",
                           "energy": "sensibleEnthalpy"},
            # molWeight only has to be positive: rho, Cp and kappa are given directly
            "mixture": {"specie": {"molWeight": 50},
                        "equationOfState": {"rho": fnum(mat.density)},
                        "thermodynamics": thermodynamics, "transport": conduction}}


def check(mat: Material, t_min: float, t_max: float) -> list[tuple[str, str]]:
    """`t_min`..`t_max`: temperatures given in the case (boundaries, initial values)."""
    if mat.density <= 0:
        return [("error", f"Solid material '{mat.name}': the density must be positive.")]
    msgs = []
    for prop, label in LABELS.items():
        try:
            coefficients(mat, prop)
        except ValueError as exc:
            msgs.append(("error", f"Solid material {exc}"))
            continue
        lo, hi = t_min, t_max
        if getattr(mat, f"{prop}_method") == "piecewise-linear":
            t = [x for x, _ in points(mat, prop)]
            if t_min < t[0] or t_max > t[-1]:
                msgs.append(("warning", f"Solid material '{mat.name}': the {label} table covers "
                                        f"{t[0]:g}-{t[-1]:g} K, the case has {t_min:g}-{t_max:g} K. "
                                        "The polynomial is extrapolated."))
            lo, hi = min(lo, t[0]), max(hi, t[-1])
            deviation = fit_deviation(mat, prop)
            if deviation > 0.02:
                msgs.append(("warning", f"Solid material '{mat.name}': the polynomial written for "
                                        f"{label} differs from the table by up to {deviation:.1%}."))
        if np.min(evaluate(mat, prop, np.linspace(lo, hi, 101))) <= 0:
            msgs.append(("error", f"Solid material '{mat.name}': {label} must be positive between "
                                  f"{lo:g} and {hi:g} K."))
    return msgs
