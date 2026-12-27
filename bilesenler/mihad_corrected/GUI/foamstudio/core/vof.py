"""Volume of Fluid (VOF): two immiscible phases, liquid + gas, solved with interFoam.

Fluent: Models > Multiphase > Volume of Fluid.  The liquid is the first OpenFOAM phase, so its
volume fraction is the field ``alpha.liquid`` whatever the material is called.

The recommended settings come from the simplex injector validation (Re 2000, 3-D sector with the
real inlet port, 93 000 cells): Cd 0.421 (measured 0.41), pressure drop 8510 Pa (measured 8800).
interIsoFoam is not offered: it lost the air core of the same injector.

Pressures: interFoam solves p_rgh in Pa with an arbitrary level, so all values are gauge.
"""
from __future__ import annotations

from .dictio import Raw, fnum, uniform, write_foam_file
from .model import Controls, General, Initialization, Material, Methods, RunSettings
from .materials import FLUIDS

SOLVER = "interFoam"
LIQUID, GAS = "liquid", "gas"
ALPHA = f"alpha.{LIQUID}"

# Applied when the model is switched on; a value still unchanged goes back to the default when
# it is switched off.
RECOMMENDED = {
    "general": {"time": "transient"},
    "methods": {"p_v_coupling": "PISO", "gradient": "green-gauss-cell",
                "momentum": "second-order-upwind", "turbulence": "bounded-central",
                "transient_formulation": "first-order-implicit",
                "non_orthogonal": "limited-0.5"},
    "controls": {"p_tolerance": 1e-7, "p_rel_tol": 0.02, "other_tolerance": 1e-8,
                 "other_rel_tol": 0.01, "n_correctors": 3, "momentum_predictor": True},
    "run": {"adaptive": True, "time_step": 1e-5, "n_time_steps": 5000, "max_courant": 1.0,
            "max_delta_t": 1e-4},
    "init": {"method": "standard"},
}
_DEFAULTS = {"general": General, "methods": Methods, "controls": Controls, "run": RunSettings,
             "init": Initialization}


# ---------------------------------------------------------------------- #
# Switching the model on / off
# ---------------------------------------------------------------------- #
def blockers(m) -> list[str]:
    """Settings that cannot be combined with VOF."""
    out = []
    if m.models.fgm_on:
        out.append("the FGM species model")
    if m.models.energy:
        out.append("the Energy equation")
    if m.general.solver_type == "density-based":
        out.append("the density-based solver")
    if m.multi_region:
        out.append("solid (CHT) regions")
    return out


def material_names(m) -> list[str]:
    """Selectable phase materials: those of the case, then the database."""
    own = [x.name for x in m.materials if x.kind != "solid"]
    return own + [n for n in FLUIDS if n not in own]


def add_material(m, name: str):
    if name and not any(x.name == name for x in m.materials):
        m.materials.append(Material.from_db(name))


def enable(m, recommended: bool = True):
    m.models.multiphase = "vof"
    add_material(m, m.models.vof.liquid)
    add_material(m, m.models.vof.gas)
    if recommended:
        for part, values in RECOMMENDED.items():
            for key, value in values.items():
                setattr(getattr(m, part), key, value)


def disable(m):
    m.models.multiphase = "off"
    for part, values in RECOMMENDED.items():
        fresh = _DEFAULTS[part]()
        for key, value in values.items():
            if part != "general" and getattr(getattr(m, part), key) == value:
                setattr(getattr(m, part), key, getattr(fresh, key))
    # The time setting stays: only a transient coupling scheme fits a transient case.
    if m.transient and m.methods.p_v_coupling in ("SIMPLE", "SIMPLEC"):
        m.methods.p_v_coupling = "PIMPLE"


def phase(m, which: str) -> Material:
    """Material of the LIQUID or GAS phase."""
    name = m.models.vof.liquid if which == LIQUID else m.models.vof.gas
    mat = next((x for x in m.materials if x.name == name and x.kind != "solid"), None)
    if mat is None:
        raise ValueError(f"VOF: the material '{name}' of the {which} phase does not exist.")
    return mat


def phase_values(m) -> tuple[float, float, float, float]:
    """(rho, mu) of the liquid, then of the gas."""
    a, b = phase(m, LIQUID), phase(m, GAS)
    return a.density, a.mu, b.density, b.mu


def fraction(bc) -> float:
    """Liquid volume fraction of the flow that enters through an opening."""
    return bc.volume_fraction if bc.is_inlet else bc.backflow_volume_fraction


def mixture(m, alpha: float) -> tuple[float, float]:
    """(density, dynamic viscosity) of a liquid volume fraction."""
    r1, mu1, r2, mu2 = phase_values(m)
    return alpha * r1 + (1 - alpha) * r2, alpha * mu1 + (1 - alpha) * mu2


# ---------------------------------------------------------------------- #
# Check Case
# ---------------------------------------------------------------------- #
def check(w) -> list[tuple[str, str]]:
    m, v = w.m, w.m.models.vof
    msgs = [("error", f"VOF cannot be combined with {what}.") for what in blockers(m)]
    if m.general.time != "transient":
        msgs.append(("error", "VOF needs a transient run: set Time = Transient on the General "
                              "page."))
    if v.liquid == v.gas:
        msgs.append(("error", "VOF: the liquid and the gas use the same material."))
    for which in (LIQUID, GAS):
        try:
            mat = phase(m, which)
        except ValueError as exc:
            msgs.append(("error", str(exc)))
            continue
        if mat.density_method != "constant" or mat.viscosity_method != "constant":
            msgs.append(("error", f"VOF: material '{mat.name}' needs a constant density and "
                                  "viscosity."))
        elif mat.density <= 0 or mat.mu <= 0:
            msgs.append(("error", f"VOF: the density and viscosity of '{mat.name}' must be "
                                  "positive."))
    if not any(lv == "error" for lv, _ in msgs):
        r1, _, r2, _ = phase_values(m)
        if r1 <= r2:
            msgs.append(("warning", f"VOF: the liquid '{v.liquid}' is not denser than the gas "
                                    f"'{v.gas}'. Check the phase order."))
    if v.surface_tension < 0:
        msgs.append(("error", "VOF: the surface tension cannot be negative."))
    elif v.surface_tension == 0:
        msgs.append(("info", "VOF: surface tension is off (0 N/m)."))
    if m.models.viscous.near_wall == "enhanced" and m.models.viscous.model == "k-epsilon":
        msgs.append(("error", "VOF: Enhanced Wall Treatment is not available with interFoam."))
    if m.models.viscous.model == "k-omega":
        msgs.append(("warning", "VOF: k-omega models destroyed the air core of the validated "
                                "simplex injector. Realizable k-epsilon kept it."))
    if m.run.adaptive and m.run.max_courant > 1 or v.max_alpha_courant > 1:
        msgs.append(("warning", "VOF: a Courant limit above 1 made the injector validation run "
                                "diverge."))
    if not m.run.adaptive:
        msgs.append(("warning", "VOF: with a fixed time step the interface Courant number is not "
                                "limited. Adaptive time stepping is recommended."))
    for b in m.boundaries:
        if (b.is_inlet or b.is_outlet) and not 0 <= fraction(b) <= 1:
            msgs.append(("error", f"{b.name}: the liquid volume fraction must be between 0 and 1."))
        if b.is_wall and v.wall_adhesion and not 0 <= b.contact_angle <= 180:
            msgs.append(("error", f"{b.name}: the contact angle must be between 0 and 180 deg."))
    if not 0 <= m.init.volume_fraction <= 1:
        msgs.append(("error", "Initialization: the liquid volume fraction must be between 0 and "
                              "1."))
    return msgs


# ---------------------------------------------------------------------- #
# Dictionaries
# ---------------------------------------------------------------------- #
def transport_properties(m) -> dict:
    out: dict = {"phases": Raw(f"({LIQUID} {GAS})")}
    for which in (LIQUID, GAS):
        mat = phase(m, which)
        out[which] = {"transportModel": "Newtonian", "nu": fnum(mat.nu), "rho": fnum(mat.density)}
    out["sigma"] = fnum(m.models.vof.surface_tension)
    return out


def write_constant(w):
    write_foam_file(w.const_dir / "transportProperties", "transportProperties",
                    body=transport_properties(w.m), location="constant", version=w.version)
    w.write_gravity()
    for stale in ("thermophysicalProperties", "fvOptions"):
        (w.const_dir / stale).unlink(missing_ok=True)


def fv_schemes(w, body: dict) -> dict:
    """Two-phase version of the single-phase schemes in `body`."""
    me = w.m.methods
    div = {"default": "none",
           "div(rhoPhi,U)": w._conv(me.momentum, "U", vector=True),
           "div(phi,alpha)": "Gauss vanLeer",
           "div(phirb,alpha)": "Gauss linear"}
    for f in ("k", "epsilon", "omega", "nuTilda"):
        for flux in ("phi", "rhoPhi"):
            div[f"div({flux},{f})"] = w._conv(me.turbulence, f)
    div["div(((rho*nuEff)*dev2(T(grad(U)))))"] = "Gauss linear"
    div["div((muEff*dev(T(grad(U)))))"] = "Gauss linear"
    return {**body, "divSchemes": div}


def fv_solution(w) -> dict:
    c, v = w.m.controls, w.m.models.vof
    p = {"solver": "PCG", "tolerance": fnum(c.p_tolerance), "relTol": fnum(c.p_rel_tol)}
    p["preconditioner"] = {"preconditioner": "GAMG", "smoother": "DICGaussSeidel",
                           "tolerance": fnum(c.p_tolerance), "relTol": 0, "nVcycles": 1} \
        if c.p_solver == "GAMG" else "DIC"
    return {
        "solvers": {
            f'"{ALPHA}.*"': {"nAlphaCorr": int(v.alpha_correctors),
                             "nAlphaSubCycles": int(v.alpha_subcycles),
                             "cAlpha": fnum(v.compression), "MULESCorr": "no",
                             "nLimiterIter": 5, "solver": "smoothSolver",
                             "smoother": "symGaussSeidel", "tolerance": "1e-09", "relTol": 0},
            '"pcorr.*"': {"solver": "PCG", "preconditioner": "DIC", "tolerance": "1e-06",
                          "relTol": 0},
            "p_rgh": p,
            "p_rghFinal": {**p, "relTol": fnum(min(c.p_rel_tol, 1e-3))},
            '"(U|k|epsilon|omega|nuTilda).*"': {
                "solver": "smoothSolver", "smoother": "symGaussSeidel",
                "tolerance": fnum(c.other_tolerance), "relTol": fnum(c.other_rel_tol)},
        },
        "PIMPLE": {"momentumPredictor": "yes" if c.momentum_predictor else "no",
                   "nOuterCorrectors": w.outer_iterations, "nCorrectors": c.n_correctors,
                   "nNonOrthogonalCorrectors": w.m.methods.n_non_orth_correctors,
                   "pRefCell": 0, "pRefValue": 0},
        "relaxationFactors": {"equations": {'".*"': 1}},
    }


# ---------------------------------------------------------------------- #
# Boundary conditions that differ from the single-phase ones
# ---------------------------------------------------------------------- #
def boundary_entry(w, f: str, bc) -> dict | None:
    """Entry of field `f`, or None when the single-phase condition applies."""
    opening = bc.zone_type in ("pressure-inlet", "pressure-outlet")
    if f == ALPHA:
        a = uniform(fraction(bc))
        if bc.is_inlet and not opening:
            return {"type": "fixedValue", "value": a}
        if opening:
            return {"type": "inletOutlet", "inletValue": a, "value": a}
        if bc.is_wall and w.m.models.vof.wall_adhesion:
            return {"type": "constantAlphaContactAngle", "theta0": fnum(bc.contact_angle),
                    "limit": "gradient", "value": uniform(w.m.init.volume_fraction)}
        return {"type": "zeroGradient"}
    if f == "U" and opening:
        return {"type": "pressureInletOutletVelocity", "value": "uniform (0 0 0)"}
    if f == "U" and bc.zone_type == "mass-flow-inlet":
        rho, _ = mixture(w.m, fraction(bc))
        return {"type": "flowRateInletVelocity",
                "volumetricFlowRate": f"constant {fnum(bc.mass_flow / rho)}",
                "value": "uniform (0 0 0)"}
    if f == "p_rgh" and opening:
        p = uniform(bc.gauge_pressure)
        return {"type": "totalPressure", "p0": p, "value": p}
    return None
