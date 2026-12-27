"""Gas radiation: WSGG CO2 + H2O with one P1 equation per gray gas (``wsggP1``).

Fluent: Models > Radiation.  The model is a separate library (``libfgmRadiation``, source and
validation: ``fgm/openfoam/src/fgmRadiation``), loaded through ``controlDict``.  The stock models
of OpenFOAM are not offered: fvDOM is wrong on rotational periodic sectors and wedges, and P1 with
the greyMean absorption breaks in gas without CO2 / H2O.

Files: ``constant/radiationProperties``, ``constant/boundaryRadiationProperties`` and the start
field ``G`` (incident radiation).  The solver writes ``G``, ``qr`` and ``a``.
"""
from __future__ import annotations

from .dictio import fnum, uniform, write_foam_file
from .model import SIMPLE_SPRAY_SOLVERS
from . import soot

WSGG = "wsgg-p1"
LIBRARY = "fgmRadiation"
FIELD = "G"
#: applications that solve the radiation model and provide CO2 and H2O
SOLVERS = SIMPLE_SPRAY_SOLVERS + ("sprayFGMFoam",)
SIGMA = 5.670374419e-8                      # W/m2-K4

FV_SOLVER = {"solver": "GAMG", "smoother": "GaussSeidel", "tolerance": "1e-10", "relTol": 0.1}


def incident(T: float) -> float:
    """Incident radiation of a black enclosure at T [W/m2]."""
    return 4 * SIGMA * T ** 4


# ---------------------------------------------------------------------- #
# Check Case
# ---------------------------------------------------------------------- #
def blockers(w) -> list[str]:
    """Why the case of the writer `w` cannot use the radiation model."""
    if not w.fgm:
        return ["Radiation needs CO2 and H2O: switch on Species > Partially Premixed Combustion "
                "(FGM)."]
    if w.multi_region:
        return ["Radiation is not available for meshes with solid (CHT) regions."]
    if w.solver not in SOLVERS:
        return [f"{w.solver} does not solve radiation. Select {', '.join(SOLVERS)} "
                "(General > FGM solver)."]
    if w.table is not None:
        missing = [s for s in ("CO2", "H2O") if s not in w.table.species]
        if missing:
            return [f"Radiation needs {' and '.join(missing)} in the FGM table."]
    return []


def check(w) -> list[tuple[str, str]]:
    m = w.m
    msgs = [("error", text) for text in blockers(w)]
    if w.radiation_lib is False:
        msgs.append(("error", f"{w.lib_name(LIBRARY)} is not in the MiHAD CFD installation. "
                              "Install it or switch radiation off."))
    if not m.models.wsgg.min_absorption > 0:
        msgs.append(("error", "Radiation: the minimum absorption coefficient must be positive."))
    zones = [b for b in m.boundaries if not b.is_constraint]
    for b in zones:
        if not 0 <= b.internal_emissivity <= 1:
            msgs.append(("error", f"{b.name}: the internal emissivity must be between 0 and 1."))
        if b.radiation_temperature < 0:
            msgs.append(("error", f"{b.name}: the radiation temperature cannot be negative."))
    adiabatic = [b.name for b in zones if b.is_wall and b.thermal_condition == "heat-flux"
                 and b.internal_emissivity > 0]
    if adiabatic:
        msgs.append(("warning", "Radiation leaves the gas through walls with zero heat flux "
                                f"({', '.join(adiabatic)}): they emit at the temperature of the "
                                "gas next to them and keep the net radiation. Set a wall "
                                "temperature, or internal emissivity 0 for a wall without any "
                                "heat loss."))
    if m.models.dpm.enabled:
        msgs.append(("info", "Radiation: the droplets do not take part."))
    return msgs


# ---------------------------------------------------------------------- #
# Files
# ---------------------------------------------------------------------- #
def properties(m) -> dict:
    s = m.models.wsgg
    return {"radiation": "on", "radiationModel": "wsggP1", "solverFreq": 1,
            "wsggP1Coeffs": {"minAbsorption": fnum(s.min_absorption),
                             **({"soot": "yes"} if soot.radiates(m) else {}),
                             "report": "yes" if s.report else "no"},
            "absorptionEmissionModel": "none", "scatterModel": "none", "sootModel": "none",
            "transmissivityModel": "none"}


def boundary_properties(w) -> dict:
    out = {}
    for patch in w.mesh_patches():
        bc = w.m.boundary(patch.name)
        if patch.is_constraint or (bc is not None and bc.is_constraint):
            continue
        e = fnum(bc.internal_emissivity if bc is not None else 1.0)
        out[patch.name] = {"type": "lookup", "emissivity": e, "absorptivity": e,
                           "transmissivity": 0}
    return out


def write_constant(w) -> None:
    for name, body in (("radiationProperties", properties(w.m)),
                       ("boundaryRadiationProperties", boundary_properties(w))):
        write_foam_file(w.const_dir / name, name, body=body, location=w._location("constant"),
                        version=w.version)


def boundary_entry(w, bc) -> dict:
    """Boundary condition of G."""
    if bc.internal_emissivity <= 0:         # reflects everything: no net flux
        return {"type": "zeroGradient"}
    if bc.is_inlet or bc.is_outlet:
        T = bc.radiation_temperature or bc.temperature
        return {"type": "MarshakRadiationFixedTemperature", "Trad": uniform(T),
                "value": uniform(incident(T))}
    T = bc.wall_temperature if bc.thermal_condition == "temperature" else w.m.init.temperature
    return {"type": "MarshakRadiation", "T": "T", "value": uniform(incident(T))}


# ---------------------------------------------------------------------- #
# Time directories
# ---------------------------------------------------------------------- #
def _names(directory) -> set[str]:
    # Listed, not tested with exists(): "g" and "G" are the same file name on Windows.
    return {p.name for p in directory.iterdir()} if directory.is_dir() else set()


def drop_segregation(directory) -> None:
    """Remove the table field `g` of a run without radiation; the solver names it Zseg when G
    exists and computes it again."""
    for name in _names(directory) & {"g", "g.gz"}:
        (directory / name).unlink()


def has_field(directory) -> bool:
    return bool(_names(directory) & {FIELD, FIELD + ".gz"})


def ensure_field(w, time_dir: str) -> bool:
    """Create G in the start time of a run that was solved without radiation."""
    directory = w.case / time_dir / w.region
    if not w.radiation_on or has_field(directory):
        return False
    drop_segregation(directory)
    (directory / FIELD).write_text(w.field_text(FIELD, time_dir=time_dir), encoding="utf-8",
                                   newline="\n")
    return True


def missing_in_processors(w) -> bool:
    """The decomposed start time was solved without radiation."""
    return bool(w.radiation_on and w.restart_time is not None and
                any(not has_field(p / w.restart_time / w.region)
                    for p in w.case.glob("processor[0-9]*") if p.is_dir()))
