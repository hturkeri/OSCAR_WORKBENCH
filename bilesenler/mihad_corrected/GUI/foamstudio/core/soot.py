"""Soot: Moss-Brookes two-equation model (``fgmSoot``), solved beside the FGM solvers.

Fluent: Models > Soot.  The model is a separate library (``libfgmSoot``, source, equations and
validation: ``fgm/openfoam/src/fgmSoot``) that ``controlDict`` loads as a function object.  It
transports the soot mass fraction ``Ysoot`` and the particle number ``nSoot`` and derives
``sootFv`` (volume fraction) and ``sootDiameter``.  The gas does not lose the carbon of the soot.
With radiation (WSGG) switched on the soot radiates too.
"""
from __future__ import annotations

from .dictio import fnum
from .model import SIMPLE_SPRAY_SOLVERS

LIBRARY = "fgmSoot"
NAME = "soot"
#: applications with the FGM table fields on one gas mesh
SOLVERS = SIMPLE_SPRAY_SOLVERS + ("sprayFGMFoam", "reactingFGMFoam")
#: table columns used by the rates
SPECIES = ("C2H2", "OH", "O2")
#: operating pressure [Pa] above which the default growth constants are questioned
PRESSURE_LIMIT = 2e5
#: (attribute of SootModel, entry of fgmSoot)
CONSTANTS = (("inception_rate", "inceptionRate"), ("growth_rate", "growthRate"),
             ("growth_exponent", "growthExponent"),
             ("collision_efficiency", "collisionEfficiencyOH"),
             ("oxidation_rate_o2", "oxidationRateO2"), ("oxidation_scale", "oxidationScale"))


def blockers(w) -> list[str]:
    """Why the case of the writer `w` cannot use the soot model."""
    if not w.fgm:
        return ["The soot model needs acetylene and OH: switch on Species > Partially Premixed "
                "Combustion (FGM)."]
    if w.multi_region:
        return ["The soot model is not available for meshes with solid (CHT) regions."]
    if w.solver not in SOLVERS:
        return [f"The soot model does not work with {w.solver}. Select {', '.join(SOLVERS)} "
                "(General > FGM solver)."]
    if w.table is not None:
        missing = [s for s in SPECIES if s not in w.table.species]
        if missing:
            return [f"The soot model needs {', '.join(missing)} in the FGM table: generate the "
                    "table with a mechanism that contains it."]
    return []


def value_problem(s) -> str:
    """Invalid setting of a SootModel ('' = none)."""
    if any(not getattr(s, attribute) >= 0 for attribute, _ in CONSTANTS):
        return "The soot model constants cannot be negative."
    if not s.sct > 0:
        return "The turbulent Schmidt number of the soot must be positive."
    if not 0 < s.relaxation <= 1:
        return "The under-relaxation factor of the soot must be above 0 and at most 1."
    return ""


def radiates(m) -> bool:
    """The soot takes part in the WSGG radiation."""
    return m.models.soot.enabled and m.models.soot.radiation


def check(w) -> list[tuple[str, str]]:
    msgs = [("error", text) for text in blockers(w)]
    problem = value_problem(w.m.models.soot)
    if problem:
        msgs.append(("error", problem))
    if w.soot_lib is False:
        msgs.append(("error", f"{w.lib_name(LIBRARY)} is not in the MiHAD CFD installation. "
                              "Install it or switch the soot model off."))
    if w.m.general.operating_pressure > PRESSURE_LIMIT and w.m.models.soot.growth_exponent == 1:
        msgs.append(("warning", "Soot: the default growth constants gave 5 times too much soot in a "
                                "methane flame at 3 atm. Use growth constant 30.7 and C2H2 exponent "
                                "0.4 at this pressure."))
    if not w.radiation_on:
        msgs.append(("info", "Soot: radiation is off, so the soot does not cool the flame."))
    msgs.append(("info", "Soot: the constants were fitted to methane flames. For other fuels use "
                         "the result to compare designs, not as an absolute amount."))
    return msgs


def function_object(w) -> dict:
    s = w.m.models.soot
    return {"type": "fgmSoot", "libs": f"({LIBRARY})",
            "pdf": "threeDelta" if w.m.models.fgm.pdf_model == "three-delta" else "beta",
            **{entry: fnum(getattr(s, attribute)) for attribute, entry in CONSTANTS},
            "Sct": fnum(s.sct),
            "relaxation": fnum(s.relaxation if w.steady else 1.0),
            "report": "yes" if s.report else "no"}
