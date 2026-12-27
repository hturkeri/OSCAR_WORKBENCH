"""NO and CO emission of an FGM solution (function object ``fgmEmissions``).

Fluent: Models > Species > NOx.  Passive transport equations of NO, HCN and CO on the flow of the
FGM solver; nothing is fed back.  The rates come from the FGM table of the case, so no other table
is needed.  Source, method and validation: ``fgm/openfoam/src/fgmEmissions``.

Steady solvers: solved at every save and at the end.  Transient solvers: one step per time step.
The solver writes ``YNO_emis``, ``YHCN_emis``, ``YCO_emis`` and
``postProcessing/fgmEmissions/<time>/fgmEmissions.dat``.
"""
from __future__ import annotations

from pathlib import Path

LIBRARY = "fgmEmissions"
NAME = "fgmEmissions"
#: Species of the table each equation needs
NEEDED = {"no": ("O2", "O", "H", "OH", "H2O", "CO", "N2"), "co": ("O2", "OH", "H2O", "CO")}
COLUMNS = ("time", "patch", "flow", "fuel", "einox", "eico", "ppm_no", "ppm_co", "o2_dry")


def active(w) -> bool:
    return w.m.models.emissions.enabled and not blockers(w)


def blockers(w) -> list[str]:
    """Why the case of the writer `w` cannot use the emission model."""
    e = w.m.models.emissions
    if not w.fgm:
        return ["Emissions need the composition of the FGM table: switch on Species > Partially "
                "Premixed Combustion (FGM)."]
    if w.multi_region:
        return ["Emissions are not available for meshes with solid (CHT) regions."]
    if w.table is not None:
        needed = {s for key in ("no", "co") if getattr(e, key) for s in NEEDED[key]}
        missing = sorted(needed - set(w.table.species))
        if missing:
            return [f"Emissions need {', '.join(missing)} in the FGM table."]
    return []


def check(w) -> list[tuple[str, str]]:
    e = w.m.models.emissions
    msgs = [("error", text) for text in blockers(w)]
    if w.emissions_lib is False:
        msgs.append(("error", f"{w.lib_name(LIBRARY)} is not in the MiHAD CFD installation. "
                              "Install it or switch emissions off."))
    if e.no and w.table is not None and not {"CH", "CH2"} & set(w.table.species):
        msgs.append(("warning", "Emissions: the FGM table has neither CH nor CH2, so prompt NO "
                                "is left out."))
    if e.no and not w.m.models.radiation_on:
        msgs.append(("info", "Emissions: thermal NO is very sensitive to temperature. Without "
                             "radiation NO is overestimated."))
    return msgs


def function_objects(w, raw) -> dict:
    if not active(w):
        return {}
    e = w.m.models.emissions
    # Steady: writing solves first; the last iteration is seldom a multiple of the write interval
    when = "onEnd" if w.steady else "timeStep"
    body = {"type": "fgmEmissions", "libs": raw(f'("{w.lib_name(LIBRARY)}")'),
            "executeControl": when, "writeControl": "writeTime",
            "NO": "yes" if e.no else "no", "CO": "yes" if e.co else "no"}
    if e.no:
        body["routes"] = {"promptRate": e.prompt_rate}
    return {NAME: body}


def read_report(case: Path) -> list[dict]:
    """Rows of the newest time, one per outlet ([] = not calculated yet)."""
    rows: dict[str, list[dict]] = {}
    for path in Path(case).glob(f"postProcessing/{NAME}/*/*.dat"):
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            cells = line.split()
            if line.startswith("#") or len(cells) != len(COLUMNS):
                continue
            try:
                row = {k: v if k in ("time", "patch") else float(v) for k, v in zip(COLUMNS, cells)}
                float(row["time"])
            except ValueError:                      # cut line of a running solver
                continue
            same = [r for r in rows.setdefault(row["time"], []) if r["patch"] != row["patch"]]
            rows[row["time"]] = same + [row]
    return rows[max(rows, key=float)] if rows else []
