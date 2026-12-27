"""Conjugate heat transfer: multi-region (fluid + solid) cases.

A multi-region mesh has one ``constant/<region>/polyMesh`` per region and a
``constant/regionProperties`` (written by polyMesher). Every region is one cell zone of the
:class:`CaseModel`; its boundary zones carry ``region`` and ``patch``. The same
:class:`CaseWriter` writes a fluid region from a view of the model that holds only the zones of
that region; :class:`SolidWriter` writes the solids.

=====================================  =============================================
model                                  application
=====================================  =============================================
energy, steady                         chtMultiRegionSimpleFoam   (OpenFOAM v2106)
energy, transient                      chtMultiRegionFoam         (OpenFOAM v2106)
FGM, steady (with or without spray)    chtMultiRegionSimpleSprayFGMFoam
FGM, transient (no spray)              chtMultiRegionReactingFGMFoam
=====================================  =============================================
"""
from __future__ import annotations

import copy
import re
from dataclasses import replace

from . import decomposition, polymesh, solidprops, wallthermal
from .casewriter import CaseWriter
from .dictio import Raw, fnum, uniform, write_foam_file
from .materials import SOLIDS
from .model import (CaseModel, BoundaryCondition, CellZone, Material, FGM_CHT_SOLVERS,
                    FGM_SOLVERS, guess_zone_type)

#: assigned to new solid regions until the user chooses the material (an assumption, not data)
DEFAULT_SOLID = "steel"
#: runTimeControl trigger numbers: regions 2, 3, ... then "every region converged"
CONVERGED_TRIGGER = 100

CONSTRAINT_ZONES = {"empty": "empty", "cyclic": "cyclic", "cyclicAMI": "cyclic",
                    "cyclicACMI": "cyclic", "cyclicSlip": "cyclic", "wedge": "wedge",
                    "processor": "constraint", "processorCyclic": "constraint"}


# ====================================================================== #
# Mesh -> model
# ====================================================================== #
def leave_multi_region(model: CaseModel) -> None:
    """The new mesh has a single region: keep the settings, drop the region information."""
    for b in model.boundaries:
        b.region = b.patch = ""
        if b.thermal_condition == "coupled":
            b.thermal_condition = "heat-flux"
    model.cell_zones = [z for z in model.cell_zones if not z.is_solid]
    for z in model.cell_zones:
        z.region = ""


def sync_zones(model: CaseModel, info: polymesh.MeshInfo, hints: dict | None = None) -> list[str]:
    """Match cell zones, boundary zones and materials to a multi-region mesh.

    `hints`: {(region, patch): zone type} of the mesher. Existing settings are kept by
    (region, patch), then by name. Returns notes for the console / log."""
    notes = []
    hints = hints or {}
    solids = {r.name for r in info.regions if r.kind == "solid"}
    if not model.models.energy:
        model.models.energy = True
        notes.append("Energy equation switched on (fluid and solid regions exchange heat).")
    if model.general.fgm_solver in FGM_SOLVERS and model.general.fgm_solver not in FGM_CHT_SOLVERS:
        model.general.fgm_solver = "auto"
        notes.append("FGM solver set to Automatic (multi-region CHT solver).")

    by_patch = {(b.region, b.patch_name): b for b in model.boundaries if b.region}
    by_name = {b.name: b for b in model.boundaries if not b.region}
    boundaries, renamed = [], {}
    for pt in info.patches:
        key, solid = (pt.region, pt.patch), pt.region in solids
        b = by_patch.get(key) or (None if solid else by_name.get(pt.patch))
        if b is None:
            kind = hints.get(key) or guess_zone_type(pt.patch, pt.type)
            b = BoundaryCondition(pt.name, kind, pt.type)
        elif b.name != pt.name:
            renamed[b.name] = pt.name
        known = b.region == pt.region and b.is_interface    # the user may have uncoupled it
        b.name, b.region, b.patch, b.mesh_type = pt.name, pt.region, pt.patch, pt.type
        if pt.type in CONSTRAINT_ZONES:
            b.zone_type = CONSTRAINT_ZONES[pt.type]
        elif b.zone_type in ("empty", "cyclic", "wedge", "constraint"):
            b.zone_type = guess_zone_type(pt.patch, pt.type)
        if (solid and not b.is_constraint) or b.is_interface:
            b.zone_type = "wall"
        if b.is_interface:
            if not known:
                b.thermal_condition = "coupled"
        elif b.thermal_condition == "coupled":
            b.thermal_condition = "heat-flux"
        boundaries.append(b)
    model.boundaries = boundaries
    interactions = model.models.dpm.wall_interactions
    model.models.dpm.wall_interactions = {renamed.get(k, k): v for k, v in interactions.items()}
    for rep in model.reports:
        rep.surfaces = [renamed.get(s, s) for s in rep.surfaces]

    old = {z.region or z.name: z for z in model.cell_zones}
    fluid_material = model.fluid.name
    single = next((z for z in model.cell_zones if not z.is_solid and not z.region), None)
    zones = []
    for r in info.regions:
        z = old.get(r.name)
        if z is None or z.kind != r.kind:
            if r.kind == "fluid":
                z = replace(single, name=r.name) if single else CellZone(r.name, fluid_material)
            else:
                add_solid(model, DEFAULT_SOLID)
                z = CellZone(r.name, DEFAULT_SOLID, material_assumed=True)
                notes.append(f"Solid region {r.name}: material '{DEFAULT_SOLID}' assigned as an "
                             "assumption. Select the real material under Cell Zone Conditions.")
        z.name = z.region = r.name
        z.kind = r.kind
        zones.append(z)
    model.cell_zones = zones
    return notes


def add_solid(model: CaseModel, name: str) -> None:
    if all(m.name != name for m in model.materials):
        model.materials.append(Material.from_db(name))


def solid_names(model: CaseModel) -> list[str]:
    """Selectable solid materials: those of the case, then the database."""
    own = [m.name for m in model.materials if m.kind == "solid"]
    return own + [n for n in SOLIDS if n not in own]


def assign_solid(model: CaseModel, zone: CellZone, name: str) -> None:
    """The user chose the material of a solid region."""
    add_solid(model, name)
    zone.material, zone.material_assumed = name, False


# ====================================================================== #
# Region writers
# ====================================================================== #
def region_model(model: CaseModel, zone: CellZone) -> CaseModel:
    """View of the model with one region; boundary zones have their mesh patch names."""
    view = copy.copy(model)
    view.boundaries = [replace(b, name=b.patch_name) for b in model.boundaries
                       if b.region == zone.region]
    view.cell_zones = [zone]
    view.reports = []           # written once, by the whole-case writer
    names = {b.name: b.patch_name for b in model.boundaries if b.region == zone.region}
    dpm = replace(model.models.dpm, wall_interactions={
        names[k]: v for k, v in model.models.dpm.wall_interactions.items() if k in names})
    view.models = replace(model.models, dpm=dpm)
    return view


def interface_zones(boundaries: list[BoundaryCondition], info: polymesh.MeshInfo | None
                    ) -> list[tuple[BoundaryCondition, BoundaryCondition]]:
    """Boundary zones of both sides of every interface, each interface once."""
    zones = {(b.region, b.patch_name): b for b in boundaries}
    pairs = []
    for p in (info.patches if info else []):
        key, other = (p.region, p.patch), _neighbour(p)
        if p.type == "mappedWall" and key < other and key in zones and other in zones:
            pairs.append((zones[key], zones[other]))
    return pairs


def _neighbour(p) -> tuple[str, str]:
    return str(p.entries.get("sampleRegion", "")), str(p.entries.get("samplePatch", ""))


def shadow(model: CaseModel, info: polymesh.MeshInfo | None,
           zone: BoundaryCondition) -> BoundaryCondition | None:
    """Zone on the other side of a two-sided wall."""
    for a, b in interface_zones(model.boundaries, info):
        if zone is a or zone is b:
            return b if zone is a else a
    return None


def set_interface(model: CaseModel, info: polymesh.MeshInfo | None,
                  zone: BoundaryCondition) -> BoundaryCondition | None:
    """`zone` was edited: Coupled and its thin layer belong to both sides. Returns the changed
    shadow zone."""
    other = shadow(model, info, zone)
    if other is None:
        return None
    if zone.thermal_condition == "coupled":
        other.thermal_condition = "coupled"
        other.wall_thickness = zone.wall_thickness
        other.wall_conductivity = zone.wall_conductivity
        other.wall_material = zone.wall_material
        return other
    if other.thermal_condition == "coupled":
        other.thermal_condition, other.heat_flux = "heat-flux", 0.0
        return other
    return None


def _place_layers(w: CaseWriter, writers: list[CaseWriter]) -> None:
    """Write a layer where the coupled condition of the solver needs it.

    turbulentTemperatureCoupledBaffleMixed replaces the conductance of the neighbour by that of
    the layer, so both sides need the same layer; with one side only the two heat fluxes differ.
    fgmCoupledTemperature adds the resistance to its own side, so it is written on one side;
    on both sides it would count twice."""
    both = w.solver not in FGM_CHT_SOLVERS
    for a, b in interface_zones([b for r in writers for b in r.m.boundaries], w.mesh):
        if not a.thermal_condition == b.thermal_condition == "coupled":
            continue
        thickness, conductivity = w.wall_layer(a) or w.wall_layer(b) or (0.0, 0.0)
        a.wall_material = b.wall_material = ""
        a.wall_thickness, a.wall_conductivity = thickness, conductivity
        b.wall_thickness, b.wall_conductivity = (thickness, conductivity) if both else (0.0, 0.0)


def region_writers(w: CaseWriter) -> list[CaseWriter]:
    infos = {r.name: r.info for r in w.mesh.regions} if w.mesh is not None else {}
    out = []
    for zone in w.m.mesh_regions:
        names = {b.patch_name: b.name for b in w.m.boundaries if b.region == zone.region}
        area = w.patch_area
        cls = SolidWriter if zone.is_solid else type(w)
        r = cls(region_model(w.m, zone), w.case, infos.get(zone.region), w.version,
                {p: w.patch_areas[n] for p, n in names.items() if n in w.patch_areas}, w.windows,
                (lambda p, names=names: area(names.get(p, p))) if area is not None else None)
        r.region = zone.region
        r.live_lib = w.live_lib
        r.restart_time = w.restart_time
        if zone.is_solid:
            r.case_solver = w.solver
        elif w._table_loaded:   # one FGM table for the case: do not read it again
            r._table, r._table_loaded = w._table, True
            r._table_error, r.table_stale = w._table_error, w.table_stale
        out.append(r)
    _place_layers(w, out)
    return out


class SolidWriter(CaseWriter):
    """Heat conduction in one solid region (solidThermo, isotropic)."""

    kappa_method = "solidThermo"
    case_solver = ""
    fgm = False
    energy_field = "h"

    @property
    def solver(self) -> str:
        return self.case_solver

    @property
    def zone(self) -> CellZone:
        return self.m.cell_zones[0]

    @property
    def mat(self) -> Material:
        return self.m.material(self.zone.material)

    def field_names(self) -> list[str]:
        return ["T", "p"]

    def internal_value(self, f: str):
        if f == "T" and self.zone.initial_temperature > 0:
            return self.zone.initial_temperature
        return super().internal_value(f)

    def _bc_p(self, bc, tv, T):
        return {"type": "calculated", "value": uniform(self.internal_value("p"))}

    def write_constant(self):
        c, loc = self.const_dir, self._location("constant")
        c.mkdir(parents=True, exist_ok=True)
        write_foam_file(c / "thermophysicalProperties", "thermophysicalProperties",
                        body=self.thermophysical_properties(), location=loc, version=self.version)
        self.write_radiation_off()
        options = self.fv_options()
        if options:
            write_foam_file(c / "fvOptions", "fvOptions", body=options, location=loc,
                            version=self.version)
        else:
            (c / "fvOptions").unlink(missing_ok=True)

    def thermophysical_properties(self) -> dict:
        mat = self.mat
        if self.steady:
            mat = solidprops.constant_cp(mat, self.internal_value("T"))
        return solidprops.thermophysical_properties(mat, fnum)

    def fv_options(self) -> dict:
        if not self.zone.fixed_values:
            return super().fv_options()
        return {"fixedTemperature": {"type": "fixedTemperatureConstraint", "selectionMode": "all",
                                     "mode": "uniform",
                                     "temperature": f"constant {fnum(self.zone.fixed_temperature)}"}}

    def fv_schemes(self) -> dict:
        body = super().fv_schemes()
        body["divSchemes"] = {"default": "none"}
        body.pop("wallDist", None)
        return body

    def fv_solution(self) -> dict:
        # One symmetric equation: solve it tightly, conduction is the slow part of a CHT run.
        h = {"solver": "PCG", "preconditioner": "DIC",
             "tolerance": fnum(min(self.m.controls.other_tolerance, 1e-10)), "relTol": 0.01}
        solvers = {"h": h}
        if not self.steady:
            solvers["hFinal"] = {**h, "relTol": 0}
        return {"solvers": solvers,
                "SIMPLE" if self.steady else "PIMPLE":
                    {"nNonOrthogonalCorrectors": self.m.methods.n_non_orth_correctors},
                "relaxationFactors": {"equations": {'"h.*"': 1}}}

    def function_objects(self) -> dict:
        return derived_functions(["wallHeatFlux"])


# ====================================================================== #
# Files of the whole case
# ====================================================================== #
def write_constant(w: CaseWriter) -> None:
    c = w.case / "constant"
    c.mkdir(parents=True, exist_ok=True)
    regions = w.m.mesh_regions
    names = {kind: " ".join(z.region for z in regions if z.kind == kind) for kind in ("fluid", "solid")}
    write_foam_file(c / "regionProperties", "regionProperties", location="constant", version=w.version,
                    body={"regions": Raw(f"( fluid ({names['fluid']}) solid ({names['solid']}) )")})
    w.write_gravity()
    # Files of an earlier single-region set-up; the regions have their own.
    for stale in ("thermophysicalProperties", "turbulenceProperties", "transportProperties", "fgmProperties",
                  "sprayCloudProperties", "fgmIgnitionProperties", "radiationProperties", "fvOptions"):
        (c / stale).unlink(missing_ok=True)
    for r in w.region_writers():
        r.write_constant()
        if r.spray:
            carrier = c / "fgmCarrierThermo"
            if not carrier.is_file():
                raise ValueError("constant/fgmCarrierThermo is missing: prepare the FGM table again.")
            target = r.const_dir / "fgmCarrierThermo"
            data = carrier.read_bytes()
            if not target.is_file() or target.read_bytes() != data:
                target.write_bytes(data)


def write_system(w: CaseWriter, end_time: float | None = None) -> None:
    s = w.case / "system"
    s.mkdir(parents=True, exist_ok=True)

    def write(name, body, region=""):
        write_foam_file(s / region / name, name, body=body, version=w.version,
                        location=f"system/{region}" if region else "system")

    write("controlDict", w.control_dict(end_time))
    # No top-level mesh: only the iteration controls below are read by the solvers.
    write("fvSchemes", {k: {} for k in ("ddtSchemes", "gradSchemes", "divSchemes",
                                        "laplacianSchemes", "interpolationSchemes", "snGradSchemes")})
    if w.steady:
        extra = w.cht_iterations - 1
        write("fvSolution", {"SIMPLE": {"energyCoupling": {"iterations": extra}} if extra else {}})
    else:
        write("fvSolution", {"PIMPLE": {"nOuterCorrectors": w.cht_iterations}})
    decompose = decomposition.decompose_par_dict(w.decomposition_method, w.m.run.cores)
    write("decomposeParDict", decompose)
    for r in w.region_writers():
        r.write_numerics()
        write("decomposeParDict", decompose, r.region)


def derived_functions(names: list[str]) -> dict:
    """wallHeatFlux / yPlus at write times, plus the final write of a region."""
    lib = Raw("(utilityFunctionObjects)")
    fos = {name: {"type": name, "libs": Raw("(fieldFunctionObjects)"), "executeControl": "writeTime",
                  "writeControl": "writeTime", "log": "false"} for name in names}
    fos["writeFinal"] = {"type": "writeObjects", "libs": lib, "writeControl": "onEnd",
                         "writeOption": "autoWrite", "objects": Raw('(".*")')}
    if names:
        fos["writeFinalDerived"] = {"type": "writeObjects", "libs": lib, "writeControl": "onEnd",
                                    "writeOption": "anyWrite",
                                    "objects": Raw("(" + " ".join(names) + ")")}
    return fos


def convergence_functions(writers: list[CaseWriter]) -> dict:
    """The CHT solvers have no residualControl: the same criteria as function objects.

    One runTimeControl per region (solids first), each started by the trigger of the previous
    one, so the run ends only when the last region has converged as well."""
    fluid = next((r for r in writers if not isinstance(r, SolidWriter)), None)
    if fluid is None or not fluid.steady or not fluid.residual_control():
        return {}
    if fluid.fgm and fluid.m.models.ignition.enabled:       # no convergence stop with ignition
        return {}
    lib = Raw("(utilityFunctionObjects)")
    energy = max(float(fluid.m.residuals.criteria.get("energy", 1e-6)), 0.0)
    out, trigger = {}, 1
    chain = [r for r in writers if isinstance(r, SolidWriter)] + \
            [r for r in writers if not isinstance(r, SolidWriter)]
    stages = []
    for r in chain:
        if isinstance(r, SolidWriter):
            conds = {"res_h": {"type": "equationInitialResidual", "fields": Raw("(h)"),
                               "value": fnum(energy), "mode": "minimum", "groupID": 1,
                               "log": "false"}} if energy >= 1e-20 else {}
        else:
            conds = r.residual_conditions()
        if conds:
            stages.append((r, conds))
    for i, (r, conds) in enumerate(stages):
        last = i == len(stages) - 1
        start = {"triggerStart": trigger, "controlMode": "trigger"} if i else {}
        trigger = CONVERGED_TRIGGER if last else i + 2
        out[f"convergenceTrigger_{r.region}"] = {
            "type": "runTimeControl", "libs": lib, "region": r.region, **start,
            "conditions": conds, "satisfiedAction": "setTrigger", "trigger": trigger}
    if not stages:
        return {}
    n = fluid.average_iterations()
    if n:
        for name, fo in fluid.averaging_functions(n, CONVERGED_TRIGGER).items():
            out[name] = {**fo, "region": fluid.region}
    else:
        out["convergenceEnd"] = {
            "type": "runTimeControl", "libs": lib, "region": fluid.region,
            "triggerStart": CONVERGED_TRIGGER, "controlMode": "trigger",
            "conditions": {"converged": {"type": "maxDuration", "duration": 0}},
            "satisfiedAction": "end"}
    return out


def function_objects(w: CaseWriter) -> dict:
    """Case-wide 'functions': the reports, then the objects of every region."""
    writers = w.region_writers()
    fos = {}
    main = next((r.region for r in writers if not isinstance(r, SolidWriter)), "")
    for r in writers:
        for name, fo in r.function_objects().items():
            if name == "foamstudioStop" or name.startswith("convergence"):
                continue
            if name == "oscarLive" and r.region != main:
                continue        # one live channel per case
            key = name if r.region == main else f"{name}_{re.sub(r'[^A-Za-z0-9_]', '_', r.region)}"
            fos[key] = {**fo, "region": r.region}
    # A report of the wall heat flux needs the value of the current iteration.
    if any(rep.quantity == "wallHeatFlux" for rep in w.m.reports):
        for name, fo in fos.items():
            if fo["type"] == "wallHeatFlux":
                fo["executeControl"] = "timeStep"
    fos.update(w.report_functions())
    fos["foamstudioStop"] = w.stop_function()
    fos.update(convergence_functions(writers))
    return fos


# ====================================================================== #
# Check Case
# ====================================================================== #
def check(w: CaseWriter) -> list[tuple[str, str]]:
    m = w.m
    msgs: list[tuple[str, str]] = []
    writers = w.region_writers()
    solids = [r for r in writers if isinstance(r, SolidWriter)]
    fluids = [r for r in writers if not isinstance(r, SolidWriter)]
    if not m.models.energy:
        msgs.append(("error", "A multi-region (fluid + solid) case needs the Energy equation."))
    if not fluids:
        msgs.append(("error", "The mesh has no fluid region."))
    if m.general.solver_type == "density-based":
        msgs.append(("error", "The conjugate heat transfer solvers are pressure-based."))
    if w.fgm and len(fluids) > 1:
        msgs.append(("error", "The FGM set-up supports one fluid region; the mesh has "
                              f"{len(fluids)} ({', '.join(r.region for r in fluids)})."))
    if m.methods.p_v_coupling == "SIMPLEC" and w.steady and not w.fgm:
        msgs.append(("warning", "chtMultiRegionSimpleFoam uses the standard SIMPLE scheme; SIMPLEC "
                                "has no effect."))
    for r in fluids:
        msgs += r.check()
    temperatures = _case_temperatures(m)
    for r in solids:
        mat, zone = r.mat, r.zone
        if mat.kind != "solid" or mat.name != zone.material:
            msgs.append(("error", f"Solid region {r.region}: select a solid material under Cell Zone "
                                  "Conditions."))
            continue
        t_range = min(temperatures), max(temperatures)
        found = solidprops.check(mat, *t_range)
        msgs += found
        if not w.steady and mat.cp_method != "constant" and all(lv != "error" for lv, _ in found):
            error = solidprops.cp_flux_error(mat, *t_range)
            if error > 0.005:
                msgs.append(("warning", f"Solid material '{mat.name}': with a temperature-dependent Cp the "
                                        f"wall heat fluxes can be off by up to {error:.1%} between "
                                        f"{t_range[0]:g} and {t_range[1]:g} K (OpenFOAM enthalpy boundary "
                                        "condition)."))
        if zone.fixed_values and zone.fixed_temperature <= 0:
            msgs.append(("error", f"Solid region {r.region}: the fixed temperature must be positive."))
        if zone.fixed_values and zone.source_enabled and zone.energy_source:
            msgs.append(("warning", f"Solid region {r.region}: the energy source has no effect while the "
                                    "temperature is fixed."))
        if zone.material_assumed:
            msgs.append(("warning", f"Solid region {r.region}: the material '{mat.name}' (k = "
                                    f"{solidprops.describe(mat, 'k')}) is an assumption. Select "
                                    "the real material under Cell Zone Conditions."))
        for b in r.m.boundaries:
            msgs += wallthermal.check(b, m.materials)
            if not (b.is_wall or b.is_constraint):
                msgs.append(("error", f"{b.patch_name} is a boundary of the solid {r.region}: only wall "
                                      "and symmetry types are possible."))
    msgs += _check_interfaces(w)
    for rep in m.reports:
        solid = {r.region for r in solids}
        zones = [b for b in m.boundaries if b.name in rep.surfaces]
        if rep.quantity == "wallHeatFlux" and w.fgm and any(b.region not in solid for b in zones):
            msgs.append(("error", f"Report {rep.name}: with FGM the wall heat flux is available on the "
                                  "solid side of the interface only."))
        flow = rep.kind == "force" or rep.operation in ("mass-flow-rate", "mass-weighted-average")
        if (flow and any(b.region in solid for b in zones)) or \
                (rep.operation == "mass-weighted-average" and rep.region in solid):
            msgs.append(("error", f"Report {rep.name}: flow quantities do not exist in a solid region."))
    return list(dict.fromkeys(msgs))


def _case_temperatures(m: CaseModel) -> list[float]:
    """Temperatures entered in the case: the range in which the solid properties are needed."""
    out = [m.init.temperature]
    for z in m.mesh_regions:
        if z.is_solid:
            out += [z.initial_temperature] if z.initial_temperature > 0 else []
            out += [z.fixed_temperature] if z.fixed_values and z.fixed_temperature > 0 else []
    for b in m.boundaries:
        if b.is_inlet:
            out.append(b.temperature)
        elif b.is_wall:
            c = b.thermal_condition
            if c == "temperature":
                out.append(b.wall_temperature)
            if c in ("convection", "mixed"):
                out.append(b.free_stream_temperature)
            if c in wallthermal.RADIATING:
                out.append(b.external_radiation_temperature)
    return out


def _check_interfaces(w: CaseWriter) -> list[tuple[str, str]]:
    msgs = []
    patches = {(p.region, p.patch): p for p in (w.mesh.patches if w.mesh else [])}
    zones = {(b.region, b.patch_name): b for b in w.m.boundaries}
    mapped = [p for p in patches.values() if p.type == "mappedWall"]
    if patches and not mapped:
        msgs.append(("error", "The regions are not connected: the mesh has no mappedWall interface."))
    for p in mapped:
        key = _neighbour(p)
        other = patches.get(key)
        if other is None:
            msgs.append(("error", f"Interface {p.name}: neighbour {key[0]}/{key[1]} is not in the mesh."))
            continue
        if other.n_faces != p.n_faces:
            msgs.append(("warning", f"Interface {p.name} / {other.name}: {p.n_faces} and {other.n_faces} "
                                    "faces. A one-to-one interface conserves heat exactly."))
        a, b = zones.get((p.region, p.patch)), zones.get(key)
        if a is None or b is None or (p.region, p.patch) > key:
            continue
        if (a.thermal_condition == "coupled") != (b.thermal_condition == "coupled"):
            msgs.append(("error", f"Interface {a.name} / {b.name}: select Coupled on both sides."))
        elif a.thermal_condition != "coupled":
            msgs.append(("warning", f"Interface {a.name} / {b.name} is not coupled: no heat passes from one "
                                    "region to the other."))
        elif w.wall_layer(a) and w.wall_layer(b) and w.wall_layer(a) != w.wall_layer(b):
            msgs.append(("error", f"Interface {a.name} / {b.name}: the two sides have different wall "
                                  "layers. Enter the total thickness and conductivity on one side."))
    return msgs
