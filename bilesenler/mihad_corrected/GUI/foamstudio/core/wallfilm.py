"""Liquid film of spray droplets on walls (surfaceFilmModel ``fgmWallFilm``).

Fluent: Boundary Conditions > wall > DPM > wall-film.  Droplets that hit such a wall stick, spread,
splash or rebound; the liquid left on the wall flows with the gas shear and gravity and evaporates
into the FGM mixture.  Equations and validation: ``fgm/openfoam/src/fgmLagrangian/WALL_FILM.md``.

The solver writes ``wallFilmThickness``, ``wallFilmMass``, ``wallFilmVelocity``,
``wallFilmTemperature`` and ``wallFilmEvaporation`` as wall values.
"""
from __future__ import annotations

import re

MODEL = "fgmWallFilm"
KEY = "wall-film"


def walls(w) -> list:
    dpm = w.m.models.dpm
    return [b for b in w.m.boundaries if dpm.boundary_interaction(b)["type"] == KEY]


def _wall_temperature(bc):
    if bc.thermal_condition == "temperature":
        return bc.wall_temperature
    if bc.thermal_condition == "heat-flux" and not bc.heat_flux:
        return "adiabatic"
    return "patch"                          # temperature the solver finds for the wall


def sub_models(w, raw, fnum) -> dict:
    """Entries of ``subModels`` in sprayCloudProperties."""
    zones = walls(w)
    if not zones:
        return {"surfaceFilmModel": "none"}
    bad = [b.name for b in zones if not b.is_wall]
    if bad:
        raise ValueError("Wall film needs a wall zone: " + ", ".join(bad))
    d = w.m.models.dpm
    entries = []
    for b in zones:
        t = _wall_temperature(b)
        t = t if isinstance(t, str) else fnum(t)
        entries.append(f'"{re.escape(b.name)}" {{ wallTemperature {t}; }}')
    return {"surfaceFilmModel": MODEL,
            f"{MODEL}Coeffs": {"patches": raw("{\n" + "\n".join(entries) + "\n}"),
                               "splash": "yes" if d.film_splash else "no",
                               "filmDamping": "yes" if d.film_damping else "no",
                               "maxSplashFraction": fnum(d.film_max_splash),
                               "timeScale": fnum(d.film_time_scale if w.steady else 1)}}


def check(w) -> list[tuple[str, str]]:
    zones = walls(w)
    if not zones or not w.spray:
        return []
    d = w.m.models.dpm
    msgs = []
    bad = [b.name for b in zones if not b.is_wall]
    if bad:
        msgs.append(("error", "Wall film needs a wall zone: " + ", ".join(bad) + "."))
    if w.steady and not w.unsteady_particles:
        msgs.append(("error", "Wall film needs Unsteady Particle Tracking (Models > Discrete "
                              "Phase)."))
    if not d.interaction:
        msgs.append(("warning", "Wall film: Interaction with Continuous Phase is off, so the "
                                "vapour of the film is lost."))
    if not 0 <= d.film_max_splash <= 1 or not d.film_time_scale >= 1:
        msgs.append(("error", "Wall film: Max. Splashed Fraction must be between 0 and 1 and Film "
                              "Time Scale at least 1."))
    coupled = [b.name for b in zones if b.thermal_condition == "coupled"]
    if coupled:
        msgs.append(("warning", "Wall film: the metal does not feel the cooling by the film on "
                                + ", ".join(coupled) + "."))
    return msgs
