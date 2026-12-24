"""Thermal conditions of external walls: thin layer, heat generation and external radiation.

externalWallHeatFluxTemperature knows a heat transfer coefficient h, one ambient temperature Ta, an
emissivity and conducting layers. The other inputs of the Wall dialog are reduced to these without
approximation:

* A layer (thickness t, conductivity k) that generates g [W/m3] is linear, so it is equivalent to one
  resistance and one temperature: 1/U = 1/h + t/k and T = Ta + g t/h + g t^2/(2 k).
* Free stream and radiation temperatures differ: the flux only depends on h Tf + eps sigma Tr^4, so
  the Ta with h Ta + eps sigma Ta^4 equal to it gives the same flux at every wall temperature.

Emissivity and layers are not combined: OpenFOAM v2106 weights the outer surface temperature the
wrong way round in that case (Ts tends to Ta when the layer becomes thin).
"""
from __future__ import annotations

from dataclasses import dataclass

SIGMA = 5.670374419e-08          # W/m2-K4

RADIATING = ("radiation", "mixed")


@dataclass
class External:
    """mode: 'fixed' (temperature), 'flux' or 'coefficient'"""
    mode: str
    temperature: float = 0.0
    flux: float = 0.0
    h: float = 0.0
    emissivity: float = 0.0
    layer: tuple[float, float] | None = None


def ambient_temperature(h: float, t_free: float, emissivity: float, t_rad: float) -> float:
    """Single temperature with the same external flux as t_free (convection) and t_rad (radiation)."""
    if h <= 0 or t_free == t_rad:
        return t_rad
    if emissivity <= 0:
        return t_free
    target = h * t_free + emissivity * SIGMA * t_rad ** 4
    lo, hi = sorted((t_free, t_rad))
    for _ in range(100):
        mid = 0.5 * (lo + hi)
        if h * mid + emissivity * SIGMA * mid ** 4 < target:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def external(bc, layer: tuple[float, float] | None) -> External:
    """Condition of an external wall; `layer` = (thickness, conductivity) or None."""
    cond = bc.thermal_condition
    generation = bc.wall_heat_generation if layer else 0.0
    t, k = layer or (0.0, 1.0)
    if cond in RADIATING:
        h = bc.htc if cond == "mixed" else 0.0
        return External("coefficient", h=h, emissivity=bc.external_emissivity,
                        temperature=ambient_temperature(h, bc.free_stream_temperature,
                                                        bc.external_emissivity,
                                                        bc.external_radiation_temperature))
    if cond == "temperature":
        if not layer:
            return External("fixed", temperature=bc.wall_temperature)
        return External("coefficient", h=k / t,
                        temperature=bc.wall_temperature + generation * t * t / (2 * k))
    if cond == "convection":
        if generation and bc.htc <= 0:
            return External("flux", flux=generation * t)
        if generation == 0:
            return External("coefficient", h=bc.htc, temperature=bc.free_stream_temperature,
                            layer=layer)
        return External("coefficient", h=1 / (1 / bc.htc + t / k),
                        temperature=bc.free_stream_temperature + generation * t / bc.htc
                        + generation * t * t / (2 * k))
    return External("flux", flux=bc.heat_flux + generation * t)


def check(bc, materials) -> list[tuple[str, str]]:
    msgs = []
    if not bc.is_wall:
        return msgs
    if bc.thermal_condition in RADIATING:
        if not 0 < bc.external_emissivity <= 1:
            msgs.append(("error", f"{bc.name}: the external emissivity must be between 0 and 1."))
        if bc.wall_thickness > 0:
            msgs.append(("warning", f"{bc.name}: the wall thickness is not used together with external "
                                    "radiation."))
    elif bc.wall_thickness > 0 and bc.wall_material:
        mat = next((m for m in materials if m.name == bc.wall_material), None)
        if mat is None:
            msgs.append(("error", f"{bc.name}: the wall material '{bc.wall_material}' does not exist."))
        elif mat.k_method != "constant":
            msgs.append(("error", f"{bc.name}: a thin wall needs a constant thermal conductivity; "
                                  f"'{mat.name}' depends on temperature."))
    if bc.wall_heat_generation and bc.thermal_condition not in RADIATING:
        if bc.thermal_condition == "coupled":
            msgs.append(("warning", f"{bc.name}: heat generation in a coupled wall is not solved. Use an "
                                    "energy source in the solid zone."))
        elif bc.wall_thickness <= 0:
            msgs.append(("warning", f"{bc.name}: the heat generation rate needs a wall thickness."))
    return msgs
