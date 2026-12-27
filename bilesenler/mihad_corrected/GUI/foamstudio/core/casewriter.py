"""Translate a :class:`CaseModel` (Fluent terminology) into OpenFOAM v2106 files.

Mapping summary
---------------
==========================  =================================================
Fluent                       OpenFOAM
==========================  =================================================
Pressure-based, steady       simpleFoam / rhoSimpleFoam / buoyantSimpleFoam
Pressure-based, transient    pimpleFoam / rhoPimpleFoam / buoyantPimpleFoam
Density-based                rhoCentralFoam
Energy off                   incompressible solver, kinematic p = p_gauge/rho
Energy on                    heRhoThermo solver, absolute p = p_op + p_gauge
Gravity + Energy             buoyant* solver with p_rgh
Multiphase > VOF             interFoam (liquid + gas), see :mod:`.vof`
velocity-inlet               surfaceNormalFixedValue / fixedValue
mass-flow-inlet              flowRateInletVelocity (massFlowRate)
pressure-inlet               totalPressure + pressureInletOutletVelocity
pressure-outlet              fixedValue p + inletOutlet U/T/k/eps/omega
wall (heat flux, h, T)       externalWallHeatFluxTemperature / fixedValue
==========================  =================================================

Multi-region (fluid + solid) meshes are written by :mod:`.cht`, one writer per region.
"""
from __future__ import annotations

import math
import re
import shutil
from pathlib import Path

from .dictio import Raw, fnum, vec, uniform, write_foam_file, foam_file
from .model import (CaseModel, BoundaryCondition, Material, FGM_SOLVERS, FGM_SOLVER_INFO,
                    SIMPLE_SPRAY_SOLVERS, FGM_CHT_SOLVERS, IGNITION_SOLVERS,
                    STOCK_CHT_SOLVERS)
from . import polymesh
from . import decomposition
from . import debugmode
from . import wallthermal
from . import emissions
from . import radiation
from . import soot
from . import vof
from . import wallfilm
from .meshreplace import result_paths
from ..fgmengine.liquid_names import clean_liquid_name
from .fgmtable import FGMTable, TableError, pressures_match

#: transient spark ignition: highest estimated speed of the gas leaving the kernel [m/s]
IGNITION_SPEED_LIMIT = 50.0
SPRAY_SOLVERS = (*SIMPLE_SPRAY_SOLVERS, "sprayFGMFoam", "chtMultiRegionSimpleSprayFGMFoam")
STEADY_SOLVERS = ("simpleFoam", "rhoSimpleFoam", "buoyantSimpleFoam", *SIMPLE_SPRAY_SOLVERS,
                  "chtMultiRegionSimpleSprayFGMFoam", "chtMultiRegionSimpleFoam")
TAB_COEFFS = {"solveOscillationEq": "yes", "y0": 0, "yDot0": 0, "Cmu": 10, "Comega": 8,
              "WeCrit": 12, "SMDCalculationMethod": "method2"}
BREAKUP_COEFFS = {
    "ReitzDiwakar": {"solveOscillationEq": "yes", "Cbag": 6, "Cb": 0.785, "Cstrip": 0.5,
                     "Cs": 10},
    "ReitzKHRT": {"solveOscillationEq": "yes", "B0": 0.61, "B1": 40, "Ctau": 1, "CRT": 0.1,
                  "msLimit": 0.2, "WeberLimit": 6},
    "TAB": TAB_COEFFS,
    "PilchErdman": {"solveOscillationEq": "no", "B1": 0.375, "B2": 0.2274},
    # Liquid jet in crossflow; values of Lambert et al., ILASS-Europe 2019
    "Madabhushi": {"C0": 3.44, "CdColumn": 1.48, "CdDisc": 1.2, "ligamentFactor": 0.4,
                   "B0": 2.44, "B1": 10},
}
# Madabhushi is not one of OpenFOAM's breakup models: a cloud function and a drag force of
# this library (fgm/openfoam/src/madabhushiBreakup) do the work.
MADABHUSHI = "Madabhushi"
MADABHUSHI_LIBRARY = "madabhushiBreakup"
# Published coefficient sets offered in the Discrete Phase dialog: model -> {label: changes
# from BREAKUP_COEFFS}. Both were compared with the ECN Spray G experiment (gasoline
# direct injection, 200 bar, 6 bar gas); they are not general defaults.
BREAKUP_PRESETS = {
    "ReitzDiwakar": {"Literature, GDI spray (SAE 2018-01-0281)":
                     {"Cbag": 12, "Cb": 1.0, "Cstrip": 0.5, "Cs": 4.1}},
    "ReitzKHRT": {"Literature, GDI spray, B1 = 5 (10.3389/fmech.2022.880635)": {"B1": 5}},
    MADABHUSHI: {"Original model, no ligament factor": {"ligamentFactor": 1}},
}


def breakup_coefficients(model: str, overrides: dict | None = None) -> dict:
    """Coefficients of a breakup model: the defaults with the user's changes applied."""
    coeffs = dict(BREAKUP_COEFFS[model])
    for key, value in (overrides or {}).items():
        if key not in coeffs or isinstance(coeffs[key], str):
            raise ValueError(f"Unknown {model} breakup coefficient: {key}")
        value = float(value)
        # initial state, not a model constant; B1 = 0 switches the wave shedding off
        may_be_zero = key in ("y0", "yDot0") or (model, key) == (MADABHUSHI, "B1")
        if not math.isfinite(value) or value < 0 or (value == 0 and not may_be_zero):
            raise ValueError(f"{model} breakup coefficient {key} must be a positive number")
        coeffs[key] = value
    return coeffs
OPENFOAM_LIQUIDS = ("C7H16", "C12H26", "C10H22", "C8H18", "IC8H18", "C6H14", "C9H20", "C13H28",
                    "C14H30", "C16H34", "CH3OH", "C2H5OH", "C3H8", "C2H6", "C6H6", "C7H8",
                    "C8H10", "H2O", "NH3", "nC3H8O", "iC3H8O", "C4H10O", "C3H6O", "C2H6O",
                    "MB", "N2H4", "aC10H7CH3", "bC10H7CH3", "CH4N2O", "N2", "Ar")

CMU = 0.09
STOP_FILE = "foamstudio.stop"
R_UNIVERSAL = 8314.462618


class CaseWriter:
    def __init__(self, model: CaseModel, case_dir: Path, mesh: polymesh.MeshInfo | None = None,
                 version: str = "v2106", patch_areas: dict | None = None,
                 windows: bool = True, patch_area=None):
        self.m = model
        self.case = Path(case_dir)
        self.mesh = mesh
        self.version = version
        self.patch_areas = patch_areas or {}
        self.patch_area = patch_area
        self.windows = windows
        # Kurulumda liboscarLive varsa çağıran True yapar (inst.has_lib("oscarLive")); yoksa controlDict'e
        # canlı alan fonksiyon objesi yazılmaz.
        self.live_lib = False
        # libfgmRadiation in the installation: True / False, None = not known
        self.radiation_lib: bool | None = None
        # libmadabhushiBreakup, likewise
        self.madabhushi_lib: bool | None = None
        # libfgmSoot, likewise
        self.soot_lib: bool | None = None
        self.emissions_lib: bool | None = None
        self._table: FGMTable | None = None
        self._table_loaded = False
        self._table_error = ""
        self.restart_time: str | None = None
        # Multi-region cases: region written by this object ("" = the whole case).
        self.region = ""

    @property
    def multi_region(self) -> bool:
        return self.m.multi_region

    @property
    def _whole_multi_region(self) -> bool:
        return self.multi_region and not self.region

    @property
    def const_dir(self) -> Path:
        return self.case / "constant" / self.region

    @property
    def system_dir(self) -> Path:
        return self.case / "system" / self.region

    def _location(self, folder: str) -> str:
        return f"{folder}/{self.region}" if self.region else folder

    # ================================================================== #
    # Solver selection
    # ================================================================== #
    # ---- FGM (Fluent: Species > Partially Premixed Combustion > FGM) ----
    @property
    def fgm(self) -> bool:
        return self.m.models.fgm_on

    @property
    def vof_on(self) -> bool:
        return self.m.models.vof_on and not self.fgm

    @property
    def radiation_on(self) -> bool:
        """The solver computes radiation (see radiation.blockers for the other cases)."""
        return self.m.models.radiation == radiation.WSGG and self.fgm and \
            not self.multi_region and self.solver in radiation.SOLVERS

    @property
    def soot_on(self) -> bool:
        return self.m.models.soot.enabled and self.fgm and not self.multi_region and \
            self.solver in soot.SOLVERS

    def fgm_solver(self) -> str:
        s = self.m.general.fgm_solver
        if s in FGM_SOLVERS:
            return s
        if self.multi_region:
            return FGM_CHT_SOLVERS[0 if self.m.general.time == "steady" else 1]
        if self.m.general.time == "steady":
            return "simpleSprayFGMFOAM"
        return "sprayFGMFoam" if self.m.models.dpm.enabled else "reactingFGMFoam"

    @property
    def spray(self) -> bool:
        return self.fgm and self.solver in SPRAY_SOLVERS

    @property
    def cht(self) -> bool:
        return self.solver.startswith("chtMultiRegion")

    @property
    def table(self) -> FGMTable | None:
        """FGM table of the case (constant/table.npz).  When the selected PDF table is newer
        than the prepared copy (it is re-prepared before the next run) the PDF table itself
        is used - both hold the same Favre-averaged values."""
        if not self._table_loaded:
            from . import fgmlink
            self._table_loaded = True
            self.table_stale = False
            pdf = fgmlink.resolve(self.case, self.m.models.fgm.pdf_dir)
            liquid = self.liquid if self.m.models.dpm.enabled else ""
            try:
                if (pdf / "table.npz").is_file() != (pdf / "metadata.json").is_file():
                    raise TableError("Incomplete PDF directory. Both table.npz and metadata.json are required.")
                if fgmlink.pdf_ready(pdf) and fgmlink.needs_prepare(self.case, pdf, liquid,
                                                                     self.spray):
                    self._table = FGMTable(pdf / "table.npz", pdf / "metadata.json")
                    self.table_stale = True
                else:
                    self._table = FGMTable.find(self.case)
            except (TableError, OSError, KeyError, ValueError) as exc:
                # Never substitute an older prepared table for an invalid selection.
                self._table_error = f"Cannot use the selected FGM table: {exc}"
        return self._table

    table_stale = False

    def require_table(self) -> FGMTable:
        t = self.table
        if t is None:
            if self._table_error:
                raise TableError(self._table_error)
            raise TableError("No FGM table in constant/ - generate it (Species > Flamelet "
                             "Generated Manifold > Calculate FGM / PDF) or import a PDF table.")
        return t

    @property
    def unsteady_particles(self) -> bool:
        """Transient particle tracking on the steady SIMPLE carrier (hybrid spray)."""
        if not self.spray or not self.steady:
            return False
        ig = self.m.models.ignition
        tracking = self.m.models.dpm.unsteady_tracking
        if tracking is None:
            tracking = self.solver in SIMPLE_SPRAY_SOLVERS
        return tracking or (ig.enabled and self.solver in IGNITION_SOLVERS)

    @property
    def madabhushi(self) -> bool:
        """The spray breaks up as a liquid jet in crossflow."""
        dpm = self.m.models.dpm
        return self.spray and dpm.enabled and bool(dpm.injections) and dpm.breakup == MADABHUSHI

    @property
    def liquid(self) -> str:
        inj = self.m.models.dpm.injections
        return clean_liquid_name(inj[0].material) if (self.spray and inj) else ""

    def lib_name(self, name: str) -> str:
        return f"lib{name}." + ("dll" if self.windows else "so")

    @property
    def decomposition_method(self) -> str:
        """decomposeParDict yöntemi. Windows çalışma ortamındaki metisDecomp kukla (dummy) derlemedir:
        orada METIS yerine aynı türden çizge ayrıştırıcı Scotch yazılır."""
        m = decomposition.normalise_method(self.m.run.decomposition_method)
        return "scotch" if (self.windows and m == "metis") else m

    @property
    def solver(self) -> str:
        g = self.m.general
        if self.fgm:
            return self.fgm_solver()
        if self.vof_on:
            return vof.SOLVER
        if g.solver_type == "density-based":
            return "rhoCentralFoam"
        steady = g.time == "steady"
        if self.multi_region:
            return STOCK_CHT_SOLVERS[0 if steady else 1]
        if not self.m.models.energy:
            return "simpleFoam" if steady else "pimpleFoam"
        if g.gravity:
            return "buoyantSimpleFoam" if steady else "buoyantPimpleFoam"
        return "rhoSimpleFoam" if steady else "rhoPimpleFoam"

    @property
    def outer_iterations(self) -> int:
        """Transient runs: PIMPLE outer iterations per time step."""
        return 1 if self.m.methods.p_v_coupling == "PISO" else max(1, self.m.run.max_iter_per_step)

    @property
    def cht_iterations(self) -> int:
        """Fluid <-> solid passes per steady iteration / per time step."""
        return max(1, int(self.m.controls.cht_iterations)) if self.steady else self.outer_iterations

    @property
    def incompressible(self) -> bool:
        return self.solver in ("simpleFoam", "pimpleFoam")

    @property
    def buoyant(self) -> bool:
        # OpenFOAM's CHT solvers and interFoam solve p_rgh, with or without gravity.
        return self.solver.startswith("buoyant") or self.solver in STOCK_CHT_SOLVERS or self.vof_on

    @property
    def steady(self) -> bool:
        return self.solver in STEADY_SOLVERS

    @property
    def energy_field(self) -> str:
        if self.fgm:
            return "ha"
        return "e" if self.solver == "rhoCentralFoam" else "h"

    @property
    def pressure_field(self) -> str:
        return "p_rgh" if self.buoyant else "p"

    def turbulence_fields(self) -> list[str]:
        v = self.m.models.viscous
        if v.model == "laminar":
            return []
        if v.model == "k-epsilon":
            return ["k", "epsilon", "nut"]
        if v.model == "k-omega":
            return ["k", "omega", "nut"]
        if v.model == "spalart-allmaras":
            return ["nuTilda", "nut"]
        return ["k", "nut"]          # LES

    def field_names(self) -> list[str]:
        if self.fgm:
            f = ["U", "p", "T", "Zmean", "Zvar", "C", "ha"] + self.turbulence_fields() + ["alphat"]
            if self.spray:
                f.append("Ydefault.carrier")
            if self.radiation_on:
                f.append(radiation.FIELD)
            return f
        if self.vof_on:
            return ["U", "p", "p_rgh", vof.ALPHA] + self.turbulence_fields()
        f = ["U", "p"]
        if self.buoyant:
            f.append("p_rgh")
        if not self.incompressible:
            f.append("T")
        f += self.turbulence_fields()
        if not self.incompressible and self.m.models.viscous.turbulent:
            f.append("alphat")
        return f

    # ================================================================== #
    # Helpers: material and reference quantities
    # ================================================================== #
    @property
    def mat(self) -> Material:
        if self.vof_on:
            return vof.phase(self.m, vof.LIQUID)
        return self.m.fluid

    # FGM state of a boundary zone / of the initial field (Fluent inputs)
    def fgm_bc_state(self, bc: BoundaryCondition | None) -> tuple[float, float, float, float]:
        if bc is None:
            i = self.m.init
            return i.temperature, i.mixture_fraction, i.mixture_variance, i.progress
        return bc.temperature, bc.mixture_fraction, bc.mixture_variance, bc.progress

    def fgm_property(self, name: str, bc: BoundaryCondition | None = None,
                     T: float | None = None) -> float | None:
        t = self.table
        if t is None:
            return None
        TT, z, v, c = self.fgm_bc_state(bc)
        TT = T if T is not None else TT
        try:
            g = t.segregation(z, v)
            h = t.enthalpy(TT, z, v, c)
            # eta at this enthalpy -> property by 1-D interpolation along eta
            import numpy as np
            rows = np.array([t.at(z, g, c, e) for e in t.axes[3]])
            hs = rows[:, t.col("h_J_kg")]
            ps = rows[:, t.col(name)]
            o = np.argsort(hs)
            return float(np.interp(h, hs[o], ps[o]))
        except (TableError, ValueError):
            return None

    def density_at(self, T: float | None = None, p_gauge: float = 0.0,
                   bc: BoundaryCondition | None = None) -> float:
        if self.fgm:
            r = self.fgm_property("rho_kg_m3", bc, T)
            if r is None or not math.isfinite(r) or r <= 0:
                raise TableError("PDF table density is unavailable or invalid; generate/import a valid PDF table.")
            return r
        if self.vof_on and bc is not None:
            return vof.mixture(self.m, vof.fraction(bc))[0]
        mat = self.mat
        if mat.density_method in ("ideal-gas", "incompressible-ideal-gas") or \
                self.solver == "rhoCentralFoam":
            T = T if T else self.m.init.temperature
            p = self.m.general.operating_pressure + (p_gauge if mat.density_method == "ideal-gas" else 0)
            return p * mat.molweight / (R_UNIVERSAL * max(T, 1.0))
        return mat.density

    def nu_ref(self, T: float | None = None, bc: BoundaryCondition | None = None) -> float:
        if self.fgm:
            mu = self.fgm_property("mu_Pa_s", bc, T)
            rho = self.fgm_property("rho_kg_m3", bc, T)
            if mu is None or rho is None or not math.isfinite(mu) or not math.isfinite(rho) or mu <= 0 or rho <= 0:
                raise TableError("PDF table viscosity/density is unavailable or invalid; generate/import a valid PDF table.")
            return mu / rho
        if self.vof_on and bc is not None:
            rho, mu = vof.mixture(self.m, vof.fraction(bc))
            return mu / rho
        mat = self.mat
        mu = mat.mu
        if mat.viscosity_method == "sutherland" and mat.sutherland_as > 0:
            TT = T or self.m.init.temperature
            mu = mat.sutherland_as * TT ** 1.5 / (TT + mat.sutherland_ts)
        return mu / self.density_at(T)

    def p_value(self, gauge: float) -> float:
        """OpenFOAM pressure value for a Fluent gauge pressure [Pa]."""
        if self.incompressible:
            return gauge / self.mat.density
        if self.vof_on:
            return gauge
        return self.m.general.operating_pressure + gauge

    def ref_velocity(self, bc: BoundaryCondition | None = None) -> float:
        if bc is not None:
            if bc.zone_type == "velocity-inlet":
                return bc.vel_mag if bc.vel_spec == "magnitude-normal" else \
                    math.sqrt(sum(c * c for c in bc.vel_vec))
            if bc.zone_type == "mass-flow-inlet":
                area = self.patch_areas.get(bc.name)
                if area is None and self.patch_area is not None:
                    area = self.patch_area(bc.name)
                if area:
                    return bc.mass_flow / (self.density_at(bc.temperature, bc=bc) * area)
        # fall back to the inlets / initial velocity
        for b in self.m.boundaries:
            if b.zone_type == "velocity-inlet":
                return self.ref_velocity(b)
        u = math.sqrt(sum(c * c for c in self.m.init.velocity))
        return u if u > 0 else 1.0

    def initialize_properties_from_inlet(self) -> str | None:
        """Initialize temperature and turbulence from the selected/first inlet."""
        inlets = [b for b in self.m.boundaries if b.is_inlet]
        if not inlets:
            return None
        initial = self.m.init
        inlet = next((b for b in inlets if b.name == initial.compute_from), inlets[0])
        initial.temperature = inlet.temperature
        if not self.m.models.viscous.turbulent:
            return inlet.name
        try:
            values = self.turbulence_values(inlet)
        except TableError:
            if not self.fgm:
                raise
            # Model/initialization pages refresh before the first PDF is generated.
            # Keep turbulence unchanged until table properties are available;
            # solver validation and field writing still require valid PDF data.
            return inlet.name
        initial.k = values["k"]
        initial.epsilon = values["epsilon"]
        initial.omega = values["omega"]
        initial.nutilda = values["nuTilda"]
        return inlet.name

    def turbulence_values(self, bc: BoundaryCondition) -> dict:
        """k, epsilon, omega, nuTilda and mixing length for a boundary zone."""
        U = max(abs(self.ref_velocity(bc)), 1e-6)
        I = bc.turb_intensity / 100.0
        nu = self.nu_ref(bc.temperature, bc if self.fgm or self.vof_on else None)
        out = {"I": I, "L": None}
        if bc.turb_spec == "values":
            out.update(k=bc.k_value, epsilon=bc.eps_value, omega=bc.omega_value,
                       nuTilda=bc.nutilda_value)
            return out
        k = max(1.5 * (U * I) ** 2, 1e-12)
        if bc.turb_spec == "intensity-viscosity-ratio":
            r = max(bc.turb_viscosity_ratio, 1e-6)
            eps = CMU * k * k / (nu * r)
            omg = k / (nu * r)
            nut_t = r * nu
        else:
            L = bc.turb_length_scale if bc.turb_spec == "intensity-length-scale" \
                else 0.07 * bc.hydraulic_diameter
            L = max(L, 1e-9)
            out["L"] = L
            eps = CMU ** 0.75 * k ** 1.5 / L
            omg = k ** 0.5 / (CMU ** 0.25 * L)
            nut_t = math.sqrt(1.5) * U * I * L
        out.update(k=k, epsilon=eps, omega=omg, nuTilda=max(nut_t, 1e-12))
        return out

    # ================================================================== #
    # Solver dependent recommended controls (applied when the solver family
    # changes, like Fluent resets defaults when models are switched on)
    # ================================================================== #
    @staticmethod
    def recommended_controls(solver: str, coupling: str = "SIMPLE") -> dict:
        if solver in (*SIMPLE_SPRAY_SOLVERS, "chtMultiRegionSimpleSprayFGMFoam"):
            return dict(urf_pressure=0.3, urf_momentum=0.5, urf_energy=0.5,
                        urf_turbulence=0.5, urf_density=0.7, urf_species=0.5,
                        momentum_predictor=True)
        if solver in ("reactingFGMFoam", "sprayFGMFoam", "chtMultiRegionReactingFGMFoam"):
            return dict(urf_pressure=1.0, urf_momentum=1.0, urf_energy=1.0,
                        urf_turbulence=1.0, urf_density=1.0, urf_species=1.0,
                        momentum_predictor=True)
        if solver == "chtMultiRegionSimpleFoam":
            return dict(urf_pressure=0.3, urf_momentum=0.7, urf_energy=0.9,
                        urf_turbulence=0.7, urf_density=1.0, momentum_predictor=True)
        if solver in ("chtMultiRegionFoam", vof.SOLVER):
            return dict(urf_pressure=1.0, urf_momentum=1.0, urf_energy=1.0,
                        urf_turbulence=1.0, urf_density=1.0, momentum_predictor=True)
        if solver.startswith("buoyant"):
            return dict(urf_pressure=0.7, urf_momentum=0.3, urf_energy=0.5,
                        urf_turbulence=0.7, urf_density=1.0, momentum_predictor=False)
        if solver in ("rhoSimpleFoam", "rhoPimpleFoam"):
            return dict(urf_pressure=0.3, urf_momentum=0.7, urf_energy=0.7,
                        urf_turbulence=0.7, urf_density=1.0, momentum_predictor=True)
        if coupling == "SIMPLEC":
            return dict(urf_pressure=1.0, urf_momentum=0.9, urf_energy=0.9,
                        urf_turbulence=0.9, urf_density=1.0, momentum_predictor=True)
        return dict(urf_pressure=0.3, urf_momentum=0.7, urf_energy=0.9,
                    urf_turbulence=0.8, urf_density=1.0, momentum_predictor=True)

    def apply_recommended_controls(self):
        for k, v in self.recommended_controls(self.solver, self.m.methods.p_v_coupling).items():
            setattr(self.m.controls, k, v)

    # ================================================================== #
    # Validation (Fluent "Check Case")
    # ================================================================== #
    def check(self) -> list[tuple[str, str]]:
        if self._whole_multi_region:
            from . import cht
            return cht.check(self)
        msgs: list[tuple[str, str]] = []
        m = self.m
        if not polymesh.has_mesh(self.case, self.region):
            msgs.append(("error", "No mesh has been read (File > Import > Mesh)."))
        if m.models.viscous.near_wall == "enhanced" and not self.ewt:
            msgs.append(("error", "Enhanced Wall Treatment requires standard or realizable k-epsilon."))
        if self.vof_on:
            msgs += vof.check(self)
        mat = self.m.fluid
        if not self.vof_on and \
                mat.density_method in ("ideal-gas", "incompressible-ideal-gas", "boussinesq") \
                and not m.models.energy:
            msgs.append(("error", f"Density method '{mat.density_method}' of material "
                                  f"'{mat.name}' requires the Energy equation."))
        if m.models.energy:
            for b in m.boundaries:
                msgs += wallthermal.check(b, m.materials)
        if m.general.solver_type == "density-based" and not m.models.energy:
            msgs.append(("error", "The density-based solver requires the Energy equation."))
        if m.general.solver_type == "density-based" and mat.density_method != "ideal-gas":
            msgs.append(("error", "The density-based solver requires an ideal-gas material."))
        if m.general.time == "steady" and m.methods.p_v_coupling == "PISO":
            msgs.append(("warning", "PISO is a transient scheme; SIMPLE will be used for the "
                                    "steady run."))
        if m.general.gravity and not m.models.energy and not self.vof_on:
            msgs.append(("info", "Gravity without the energy equation has no effect on "
                                 "incompressible flow (hydrostatic pressure is absorbed in p)."))
        if mat.density_method == "boussinesq" and not m.general.gravity:
            msgs.append(("warning", "Boussinesq density is only meaningful with gravity."))
        n_in = sum(1 for b in m.boundaries if b.is_inlet)
        n_out = sum(1 for b in m.boundaries if b.is_outlet or b.zone_type == "pressure-inlet")
        if n_in == 0 and n_out == 0:
            msgs.append(("info", "Closed domain: pressure level fixed with pRefCell/pRefValue."))
        if m.init.method == "hybrid" and not self.incompressible:
            msgs.append(("warning", "Hybrid initialization (potentialFoam) is only available for "
                                    "incompressible flow; standard initialization will be used."))
        if self.mesh:
            names = {p.name for p in self.mesh.patches}
            missing = [b.name for b in m.boundaries if b.name not in names]
            if missing:
                msgs.append(("warning", "Boundary conditions for zones not in mesh: "
                             + ", ".join(missing)))
        if m.models.emissions.enabled:
            msgs += emissions.check(self)
        if m.models.radiation == radiation.WSGG:
            msgs += radiation.check(self)
        elif m.models.radiation != "off":
            msgs.append(("warning", f"Unknown radiation model '{m.models.radiation}': radiation "
                                    "is off."))
        if m.models.soot.enabled:
            msgs += soot.check(self)
        if self.fgm:
            if m.models.vof_on:
                msgs.append(("error", "VOF cannot be combined with the FGM species model."))
            msgs += self.check_fgm()
        elif m.models.dpm.enabled:
            msgs.append(("error", "The Discrete Phase (spray) model needs the Partially Premixed "
                                  "Combustion (FGM) species model and an FGM spray solver."))
        return msgs

    def fgm_pressure_warnings(self, *, include_initial: bool = True) -> list[str]:
        """Check prescribed static pressures, not an unknown flow or restart field."""
        if not self.fgm or self.table is None:
            return []
        props = self.fgm_thermophysical_properties()
        ref = float(props["referencePressure"])
        tol = float(props["relativePressureTolerance"])
        if not math.isfinite(ref) or ref <= 0:
            return ["Invalid single-pressure FGM reference pressure. Check the PDF metadata."]
        if not math.isfinite(tol) or tol < 0:
            return ["Invalid FGM relativePressureTolerance. Expected a finite nonnegative value."]
        span = ref * tol
        action = ("The solver will stop if this limit is exceeded."
                  if self.m.models.fgm.enforce_pressure_tolerance else
                  "Pressure-based stopping is off. Check table applicability.")
        values = []
        if include_initial:
            values.append(("Initialization", self.m.init.gauge_pressure))
            # totalPressure starts with value=p0. Only that initial patch value
            # is known, not the later flow-dependent static inlet pressure.
            values.extend((f"Inlet {b.name} (initial patch value only)", b.gauge_pressure)
                          for b in self.m.boundaries if b.zone_type == "pressure-inlet")
        values.extend((f"Outlet {b.name}", b.gauge_pressure) for b in self.m.boundaries
                      if b.zone_type == "pressure-outlet")
        warnings = []
        for name, gauge in values:
            # Match the precision used in 0/p and thermophysicalProperties.
            absolute = float(fnum(self.p_value(gauge)))
            if not math.isfinite(absolute) or absolute <= 0:
                warnings.append(f"{name}: invalid absolute pressure {absolute:g} Pa.")
                continue
            if not ref - span <= absolute <= ref + span:
                error = abs(absolute - ref) / ref
                warnings.append(f"{name}: configured pressure {absolute:.10g} Pa absolute "
                                f"(gauge {gauge:.10g} Pa) differs from FGM reference {ref:.10g} Pa "
                                f"by {error:.6%}. FGM tolerance is {tol:.6%}. "
                                f"{action}")
        return warnings

    def _fgm_closure_errors(self) -> list[str]:
        f, v = self.m.models.fgm, self.m.models.viscous
        errors = []
        if f.pdf_model not in ("beta", "three-delta"):
            errors.append("Unknown mixture-fraction PDF.")
        if (f.coupled_progress_source or f.match_scalar_diffusion) and self.solver != "reactingFGMFoam":
            errors.append("The coupled source and matched diffusivity options require reactingFGMFoam.")
        if f.match_scalar_diffusion and (v.model != "k-epsilon" or v.ke_variant != "standard"
                                           or v.near_wall != "standard" or not 0 < f.sct < float("inf")):
            errors.append("Matched diffusivity requires standard k-epsilon, standard walls and positive finite Sct.")
        return errors

    def check_madabhushi(self, transient_particles: bool) -> list[tuple[str, str]]:
        msgs: list[tuple[str, str]] = []
        if self.madabhushi_lib is False:
            msgs.append(("error", f"{self.lib_name(MADABHUSHI_LIBRARY)} is not in the MiHAD CFD "
                                  "installation. Install it or choose another breakup model."))
        if not transient_particles:
            msgs.append(("error", "The Madabhushi breakup model needs Unsteady Particle Tracking "
                                  "(Discrete Phase Model dialog)."))
        if wallfilm.walls(self):
            msgs.append(("warning", "Madabhushi breakup with a wall film is not tested: drops that "
                                    "splash from the unbroken jet still count as jet."))
        for j in self.m.models.dpm.injections:
            if j.diameter_dist != "uniform":
                msgs.append(("error", f"Injection {j.name}: the Madabhushi model starts from the "
                                      "unbroken jet. Use a uniform diameter equal to the hole "
                                      "diameter."))
            else:
                msgs.append(("info", f"Injection {j.name}: Madabhushi breakup takes the drop "
                                     f"diameter ({j.diameter * 1e3:.4g} mm) as the diameter of "
                                     "the injector hole. Keep the cells around the jet smaller "
                                     "than that; on a coarse mesh the jet bends too early."))
            if j.inner_angle > 0:
                msgs.append(("warning", f"Injection {j.name}: the Madabhushi model describes a "
                                        "round liquid jet in crossflow, not the sheet of a "
                                        "hollow-cone injector."))
        return msgs

    def check_fgm(self) -> list[tuple[str, str]]:
        msgs: list[tuple[str, str]] = []
        m = self.m
        s = self.solver
        mode, spray_ok, cht, _ = FGM_SOLVER_INFO[s]
        msgs.extend(("error", text) for text in self._fgm_closure_errors())
        if m.general.solver_type == "density-based":
            msgs.append(("error", "The FGM solvers are pressure-based: select Pressure-Based on "
                                  "the General page."))
        want = "steady" if self.steady else "transient"
        if m.general.time != want:
            msgs.append(("error", f"{s} is a {want} solver: set Time = "
                                  f"{want.capitalize()} on the General page (or choose another "
                                  "FGM solver)."))
        if cht and not self.multi_region:
            msgs.append(("error", f"{s} needs a multi-region (fluid + solid) mesh. Define the "
                                  "regions in polyMesher (cfg: region <name> fluid|solid volumes "
                                  "...) or choose another FGM solver."))
        elif self.multi_region and not cht:
            msgs.append(("error", f"{s} solves the gas only, but the mesh has solid regions: "
                                  "select Automatic or a chtMultiRegion... solver in the Species "
                                  "dialog."))
        if m.models.dpm.enabled and not spray_ok:
            msgs.append(("error", f"{s} has no discrete phase: " + (
                "with solid regions only the steady solver (chtMultiRegionSimpleSprayFGMFoam) "
                "tracks droplets. Select Steady under General." if self.multi_region else
                "select sprayFGMFoam (transient) or simpleSprayFGMFOAM (steady) to use the DPM "
                "injections.")))
        if self.spray and m.models.dpm.enabled:
            inj = m.models.dpm.injections
            if not inj:
                msgs.append(("warning", "Discrete phase is on but no injection is defined."))
            transient_p = (not self.steady) or self.unsteady_particles
            for j in inj:
                d = j.d_mean if j.diameter_dist == "rosin-rammler" else j.diameter
                drop = 700.0 * math.pi / 6.0 * d ** 3          # ~liquid density 700 kg/m3
                # A jet is one drop wide: its parcels are parts of a drop, which
                # libfgmLagrangian injects as well.
                if transient_p and j.parcels > 0 and not self.madabhushi:
                    per_parcel = j.mass_flow * max(j.duration, 1e-30) / j.parcels
                    if per_parcel < drop:
                        msgs.append(("warning", f"Injection {j.name}: one parcel carries "
                                     f"{per_parcel:.3g} kg, less than one {d * 1e6:.3g} um "
                                     "droplet - OpenFOAM will not inject. Reduce the number "
                                     "of parcels or increase mass flow / duration."))
            if self.madabhushi:
                msgs += self.check_madabhushi(transient_p)
            mats = {clean_liquid_name(i.material) for i in inj}
            if len(mats) > 1:
                msgs.append(("error", "All injections must use the same liquid material "
                                      f"(single-component FGM spray): {', '.join(sorted(mats))}."))
            msgs += wallfilm.check(self)
            vap = [] if (self.table is not None and self.table_stale) else \
                self.compatible_vapors()
            clean = {clean_liquid_name(v) for v in vap}
            if vap and self.liquid and self.liquid not in vap and self.liquid not in clean:
                msgs.append(("error", f"Liquid '{self.liquid}' is not on the fuel/oxidizer line "
                                      f"of the FGM table. Compatible vapours: {' '.join(vap)}. "
                                      "Regenerate the table with this fuel."))
        t = self.table
        if t is None:
            msgs.append(("error", self._table_error or "No FGM table in constant/: use Species > Flamelet Generated "
                                  "Manifold > Calculate FGM / PDF (or Import PDF Table)."))
        else:
            import numpy as np
            if t.meta.get("pdf_model", "beta") != m.models.fgm.pdf_model:
                msgs.append(("error", "The selected PDF differs from the FGM table. Recalculate or import the matching table."))
            for column in ("T_K", "rho_kg_m3", "cp_J_kg_K", "mu_Pa_s", "lambda_W_m_K", "h_J_kg"):
                if column not in t.names:
                    msgs.append(("error", f"Required thermophysical property {column} is missing from the PDF table."))
                    continue
                values = t.values[..., t.col(column)]
                if not np.isfinite(values).all() or (column != "h_J_kg" and np.any(values <= 0)):
                    msgs.append(("error", f"Invalid thermophysical property {column} in the PDF table."))
            if self.table_stale:
                msgs.append(("info", "The FGM PDF table is copied to constant/fgmTable (and the "
                                     "spray carrier thermo is written) before the next "
                                     "initialization / calculation."))
            pt = t.summary().pressure
            po = m.general.operating_pressure
            msgs.extend(("warning", msg) for msg in self.fgm_pressure_warnings())
            if pt and not pressures_match(pt, po):
                msgs.append(("error", f"The FGM table was generated at {pt:.12g} Pa but the "
                                      f"operating pressure is {po:.12g} Pa. Set the operating "
                                      "pressure to the table pressure or regenerate the table."))
            for b in m.boundaries:
                if b.is_inlet or b.is_outlet:
                    try:
                        t.enthalpy(b.temperature, b.mixture_fraction, b.mixture_variance,
                                   b.progress, b.name)
                    except TableError as exc:
                        msgs.append(("error", str(exc)))
                elif b.is_wall and b.thermal_condition == "temperature":
                    try:
                        self.fgm_wall_state(b)
                    except TableError as exc:
                        msgs.append(("error", str(exc)))
            try:
                i = m.init
                t.enthalpy(i.temperature, i.mixture_fraction, i.mixture_variance, i.progress,
                           "Initialization")
            except TableError as exc:
                msgs.append(("error", str(exc)))
        for b in m.boundaries:
            if b.is_wall and b.thermal_condition in ("convection", "radiation", "mixed"):
                msgs.append(("error", f"{b.name}: {b.thermal_condition} walls are not available with "
                                      "the FGM thermo; use a temperature or an adiabatic (zero heat "
                                      "flux) wall."))
            elif b.is_wall and b.thermal_condition != "coupled" and b.wall_thickness > 0:
                msgs.append(("warning", f"{b.name}: the wall thickness has no effect on a gas wall "
                                        "with the FGM thermo."))
            elif b.is_wall and b.thermal_condition == "heat-flux" and b.heat_flux != 0:
                msgs.append(("error", f"{b.name}: a non-zero wall heat flux is not available with "
                                      "the FGM thermo; use a wall temperature or q = 0."))
        if self.steady and m.methods.p_v_coupling == "SIMPLEC":
            msgs.append(("warning", f"{s} supports the standard SIMPLE scheme only: SIMPLE is "
                                    "used instead of SIMPLEC."))
        ig = m.models.ignition
        if ig.enabled and s not in IGNITION_SOLVERS:
            msgs.append(("error", "Spark ignition (timed FGM ignition) is available with "
                                  f"{', '.join(IGNITION_SOLVERS)} only."))
        elif ig.enabled and not self.steady:
            speed = self.ignition_expansion_speed()
            if ig.ramp_time > ig.duration:
                msgs.append(("error", "Spark ignition: the rise time is longer than the duration."))
            elif speed > IGNITION_SPEED_LIMIT:
                msgs.append(("warning", f"Spark ignition: the kernel heats up in {self.ignition_ramp:g} s and "
                                        f"pushes gas out at about {speed:.0f} m/s (estimate). The pressure "
                                        "can leave the range of the table. Use a rise time of at least "
                                        f"{self.ignition_ramp * speed / IGNITION_SPEED_LIMIT:.2g} s."))
        if m.models.viscous.near_wall == "enhanced" and not (
                m.models.viscous.model == "k-epsilon" and
                m.models.viscous.ke_variant in ("standard", "realizable")):
            msgs.append(("error", "Enhanced Wall Treatment needs the standard or realizable "
                                  "k-epsilon model."))
        if m.models.viscous.model == "les" and self.steady:
            msgs.append(("error", "LES needs a transient FGM solver (reactingFGMFoam or "
                                  "sprayFGMFoam)."))
        return msgs

    def compatible_vapors(self) -> list[str]:
        from .fgmtable import compatible_vapors
        return compatible_vapors(self.case)

    # ================================================================== #
    # Top level writers
    # ================================================================== #
    def write_all(self, write_fields: bool = True, end_time: float | None = None):
        self.case.mkdir(parents=True, exist_ok=True)
        self.apply_patch_types()
        self.write_constant()
        self.write_system(end_time=end_time)
        if write_fields:
            self.write_fields("0")
        (self.case / f"{self.case.name}.foam").touch()

    def apply_patch_types(self) -> list[str]:
        if self._whole_multi_region:
            changed = [name for w in self.region_writers() for name in w.apply_patch_types()]
            if changed and self.mesh is not None:
                self.mesh.patches = polymesh.region_patches(self.case)
            return changed
        if not polymesh.has_mesh(self.case, self.region):
            return []
        types = {}
        for b in self.m.boundaries:
            if b.zone_type == "wall":
                types[b.name] = "wall"
            elif b.zone_type == "symmetry":
                types[b.name] = "symmetry"
            elif b.is_inlet or b.is_outlet:
                types[b.name] = "patch"
        changed = polymesh.set_patch_types(self.case, types, self.region)
        if changed and self.mesh is not None:
            self.mesh.patches = polymesh.read_boundary(self.case, self.region)
        return changed

    def region_writers(self) -> list["CaseWriter"]:
        """One writer per region of a multi-region case, fluids first ([] otherwise)."""
        if not self._whole_multi_region:
            return []
        from . import cht
        return cht.region_writers(self)

    # ------------------------------------------------------------------ #
    def write_minimal_controldict(self):
        """Enough for mesh converters / utilities to start."""
        path = self.case / "system" / "controlDict"
        if path.exists():
            return
        body = {"application": self.solver, "startFrom": "latestTime", "startTime": 0,
                "stopAt": "endTime", "endTime": 1, "deltaT": 1, "writeControl": "timeStep",
                "writeInterval": 1, "writeFormat": "ascii", "writePrecision": 8,
                "writeCompression": "off", "timeFormat": "general", "timePrecision": 8,
                "runTimeModifiable": "true"}
        write_foam_file(path, "controlDict", body=body, location="system", version=self.version)
        for name, writer in (("fvSchemes", self.fv_schemes), ("fvSolution", self.fv_solution)):
            p = self.case / "system" / name
            if not p.exists():
                write_foam_file(p, name, body=writer(), location="system", version=self.version)

    # ================================================================== #
    # constant/
    # ================================================================== #
    def write_constant(self):
        if self._whole_multi_region:
            from . import cht
            cht.write_constant(self)
            return
        if self.fgm:
            errors = self._fgm_closure_errors()
            if errors:
                raise ValueError(" ".join(errors))
        c = self.const_dir
        loc = self._location("constant")
        c.mkdir(parents=True, exist_ok=True)
        write_foam_file(c / "turbulenceProperties", "turbulenceProperties",
                        body=self.turbulence_properties(), location=loc,
                        version=self.version)
        if self.fgm:
            self.write_constant_fgm(c)
            return
        for stale in ("fgmProperties", "sprayCloudProperties", "fgmIgnitionProperties"):
            if (c / stale).exists():
                (c / stale).unlink()
        if self.vof_on:
            vof.write_constant(self)
            return
        if self.incompressible:
            write_foam_file(c / "transportProperties", "transportProperties",
                            body={"transportModel": "Newtonian",
                                  "nu": fnum(self.mat.nu)},
                            location="constant", version=self.version)
        else:
            write_foam_file(c / "thermophysicalProperties", "thermophysicalProperties",
                            body=self.thermophysical_properties(), location=loc,
                            version=self.version)
        if self.region:
            self.write_radiation_off()
        gpath = c / "g"
        if not self.region and (self.buoyant or self.m.general.gravity):
            write_foam_file(gpath, "g", cls="uniformDimensionedVectorField",
                            body={"dimensions": Raw("[0 1 -2 0 0 0 0]"),
                                  "value": Raw(vec(self.m.general.g))},
                            location="constant", version=self.version)
        fvopt = c / "fvOptions"
        opts = self.fv_options()
        if opts:
            write_foam_file(fvopt, "fvOptions", body=opts, location=loc,
                            version=self.version)
        elif fvopt.exists():
            fvopt.unlink()

    def write_radiation_off(self):
        write_foam_file(self.const_dir / "radiationProperties", "radiationProperties",
                        body={"radiation": "off", "radiationModel": "none"},
                        location=self._location("constant"), version=self.version)

    def write_constant_fgm(self, c: Path):
        loc, ver = self._location("constant"), self.version
        write_foam_file(c / "thermophysicalProperties", "thermophysicalProperties",
                        body=self.fgm_thermophysical_properties(), location=loc, version=ver)
        f = self.m.models.fgm
        write_foam_file(c / "fgmProperties", "fgmProperties",
                        body={"table": Raw('"constant/fgmTable"'), "Sct": fnum(f.sct),
                              "varianceDissipation": fnum(f.variance_dissipation),
                              **({"coupledProgressSource": "yes"} if f.coupled_progress_source else {}),
                              **({"progressVariance": "yes"} if f.progress_variance else {}),
                              **({"mixingRateConstant": fnum(f.mixing_rate_constant)}
                                 if f.mixing_rate_constant > 0 else {}),
                              **({"evaporationEnthalpy": fnum(f.evaporation_enthalpy)}
                                 if self.spray and f.evaporation_enthalpy > 0 else {})},
                        location=loc, version=ver)
        if self.radiation_on:
            radiation.write_constant(self)
        else:
            self.write_radiation_off()
        if not self.region:
            self.write_gravity()
        if self.spray:
            write_foam_file(c / "sprayCloudProperties", "sprayCloudProperties",
                            body=self.spray_cloud_properties(), location=loc, version=ver)
        elif (c / "sprayCloudProperties").exists():
            (c / "sprayCloudProperties").unlink()
        ig = c / "fgmIgnitionProperties"
        if self.solver in IGNITION_SOLVERS:
            write_foam_file(ig, "fgmIgnitionProperties", body=self.ignition_properties(),
                            location=loc, version=ver)
        elif ig.exists():
            ig.unlink()
        for stale in ("transportProperties",):
            if (c / stale).exists():
                (c / stale).unlink()
        fvopt = c / "fvOptions"
        opts = self.fv_options()
        if opts:
            write_foam_file(fvopt, "fvOptions", body=opts, location=loc, version=ver)
        elif fvopt.exists():
            fvopt.unlink()

    def write_gravity(self):
        """constant/g for solvers that always read it (zero without gravity)."""
        g = self.m.general.g if self.m.general.gravity else [0.0, 0.0, 0.0]
        write_foam_file(self.case / "constant" / "g", "g", cls="uniformDimensionedVectorField",
                        body={"dimensions": Raw("[0 1 -2 0 0 0 0]"), "value": Raw(vec(g))},
                        location="constant", version=self.version)

    def fgm_thermophysical_properties(self) -> dict:
        body = {"referencePressure": fnum(self.require_table().summary().pressure),
                "relativePressureTolerance": fnum(self.m.models.fgm.pressure_tolerance),
                "enforcePressureTolerance": "yes" if self.m.models.fgm.enforce_pressure_tolerance else "no",
                "dpdt": "no" if self.steady else "yes"}
        if self.spray:
            body["liquids"] = {self.liquid or "C7H16": ""}
            body["solids"] = {}
        return body

    def spray_cloud_properties(self) -> dict:
        d = self.m.models.dpm
        active = d.enabled and bool(d.injections)
        transient = (not self.steady) or self.unsteady_particles
        coef = 1 if (transient or not d.interaction) else 0.5
        sol: dict = {"active": "true" if active else "false",
                     "coupled": "true" if d.interaction else "false",
                     "transient": "yes" if transient else "no"}
        if self.steady and transient:
            sol["allowSteadyCarrierTransient"] = "true"
        sol["cellValueSourceCorrection"] = "off"
        sol["maxCo"] = fnum(d.max_courant)
        if not transient:
            sol["calcFrequency"] = 1
            sol["maxTrackTime"] = fnum(d.max_track_time)
        src = {"rho": f"explicit {coef}", "U": f"semiImplicit {coef}",
               "Yi": f"explicit {coef}", "h": f"semiImplicit {coef}",
               "radiation": f"explicit {coef}"}
        sol["sourceTerms"] = {"resetOnStartup": "true", "schemes": src} if not transient \
            else {"schemes": src}
        # Runtime field names differ between native Windows builds.
        sol["interpolationSchemes"] = {"rho": "cell", "U": "cellPoint",
                                       "thermo:mu": "cell", "thermo_mu": "cell", "T": "cell",
                                       "Cp": "cell", "kappa": "cell", "fgm_cp_J_kg_K": "cell",
                                       "fgm_lambda_W_m_K": "cell", "p": "cell"}
        sol["integrationSchemes"] = {"U": "Euler", "T": "analytical"}
        liq = self.liquid or "C7H16"
        t0 = d.injections[0].temperature if d.injections else 300.0
        inj: dict = {}
        for i, j in enumerate(d.injections):
            inj[re.sub(r"\W", "_", j.name) or f"injection{i}"] = self.injection_dict(j, transient)
        sub: dict = {"particleForces": {d.drag or "sphereDrag": ""},
                     "injectionModels": inj,
                     "dispersionModel": "none",
                     "patchInteractionModel": "standardWallInteraction",
                     "heatTransferModel": "RanzMarshall",
                     "compositionModel": "singlePhaseMixture",
                     "phaseChangeModel": d.evaporation,
                     **wallfilm.sub_models(self, Raw, fnum),
                     "atomizationModel": "none",
                     "breakupModel": "none" if d.breakup == MADABHUSHI else d.breakup,
                     "stochasticCollisionModel": "none",
                     "radiation": "off",
                     "standardWallInteractionCoeffs": {"type": d.wall_interaction},
                     "RanzMarshallCoeffs": {"BirdCorrection": "true"},
                     "singlePhaseMixtureCoeffs": {"phases": Raw(f"(liquid {{ {liq} 1; }})")},
                     f"{d.evaporation}Coeffs": {"enthalpyTransfer": "enthalpyDifference",
                                                "activeLiquids": Raw(f"({liq})")}}
        # v2106 localInteraction uses e for normal restitution and mu for
        # tangential velocity removal: Un_after=-e*Un, Ut_after=(1-mu)*Ut.
        patches = []
        for boundary in self.m.boundaries:
            settings = d.boundary_interaction(boundary)
            kind = settings["type"]
            if kind == "none":
                # Cyclic / symmetry / wedge / empty zones.  OpenFOAM v2106 applies
                # the patch interaction model to every non-processor patch, so an
                # "escape" entry (or the ".*" fallback below) would delete the
                # parcel at a periodic face.  "none" hands it back to the particle
                # tracking, which moves it to the neighbour cyclic face and
                # rotates its velocity.
                patches.append(f'"{re.escape(boundary.name)}" {{ type none; }}')
                continue
            if kind == wallfilm.KEY:
                kind = "stick"              # the film takes the droplet first
            if kind not in ("escape", "rebound", "stick"):
                raise ValueError(f"Invalid particle interaction for {boundary.name}: {kind}")
            normal = float(settings.get("normal", 1.0))
            tangent = float(settings.get("tangent", 1.0))
            if not all(math.isfinite(v) and 0 <= v <= 1 for v in (normal, tangent)):
                raise ValueError(f"Particle wall coefficients must be between 0 and 1: {boundary.name}")
            # Quote exact names as regex literals; the final fallback covers all
            # remaining patches required by localInteraction (including outlets).
            name = re.escape(boundary.name)
            coeffs = f"type {kind};"
            if kind == "rebound":
                coeffs += f" e {fnum(normal)}; mu {fnum(1 - tangent)};"
            patches.append(f'"{name}" {{ {coeffs} }}')
        if patches:
            patches.append('".*" { type escape; }')
            sub["patchInteractionModel"] = "localInteraction"
            sub.pop("standardWallInteractionCoeffs")
            sub["localInteractionCoeffs"] = {"patches": Raw("(\n" + "\n".join(patches) + "\n)")}
        functions: dict = {}
        if d.breakup == MADABHUSHI:
            values = breakup_coefficients(MADABHUSHI, d.breakup_coeffs.get(MADABHUSHI))
            sub["particleForces"] = {"madabhushiDrag": {
                key: values.pop(key) for key in ("CdColumn", "CdDisc")}}
            functions["madabhushi"] = {"type": "madabhushiBreakup", **values}
        elif d.breakup in BREAKUP_COEFFS:
            sub[f"{d.breakup}Coeffs"] = breakup_coefficients(d.breakup,
                                                             d.breakup_coeffs.get(d.breakup))
            if BREAKUP_COEFFS[d.breakup]["solveOscillationEq"] == "yes":
                sub["TABCoeffs"] = dict(TAB_COEFFS)
        return {"solution": sol,
                "constantProperties": {"T0": fnum(t0), "rho0": 1000, "Cp0": 4187,
                                       "constantVolume": "false"},
                "subModels": sub, "cloudFunctions": functions}

    def injection_dict(self, j, transient: bool) -> dict:
        n = [float(x) for x in j.direction]
        nm = math.sqrt(sum(x * x for x in n)) or 1.0
        n = [x / nm for x in n]
        if j.diameter_dist == "rosin-rammler":
            size = {"type": "RosinRammler",
                    "RosinRammlerDistribution": {"minValue": fnum(j.d_min),
                                                 "maxValue": fnum(j.d_max),
                                                 ("d" if self.version.lstrip("v") == "2106" else "lambda"): fnum(j.d_mean), "n": fnum(j.spread)}}
        else:
            size = {"type": "fixedValue", "fixedValueDistribution": {"value": fnum(j.diameter)}}
        duration = max(j.duration, 1e-12)
        return {"type": "coneInjection", "SOI": fnum(j.start_time),
                "massFlowRate": f"constant {fnum(j.mass_flow)}",
                "massTotal": fnum(j.mass_flow if transient and self.solver in SIMPLE_SPRAY_SOLVERS
                                  else j.mass_flow * duration),
                "parcelBasisType": "mass",
                "positionAxis": Raw(f"(({vec(j.position)} {vec(n)}))"),
                "duration": fnum(duration), "parcelsPerInjector": int(max(1, j.parcels)),
                "flowRateProfile": "constant 1", "Umag": f"constant {fnum(j.velocity)}",
                "thetaInner": f"constant {fnum(j.inner_angle)}",
                "thetaOuter": f"constant {fnum(j.outer_angle)}",
                "sizeDistribution": size}

    @property
    def ignition_ramp(self) -> float:
        """Rise time of the ignition kernel in transient cases [s]."""
        ig = self.m.models.ignition
        return ig.ramp_time if ig.ramp_time > 0 else 0.5 * ig.duration

    def ignition_expansion_speed(self) -> float:
        """Estimated speed of the gas leaving the kernel in a transient case [m/s].

        Burnt gas takes about six times the volume of the fresh gas; the kernel volume over its
        surface times that ratio must leave within the rise time."""
        ig = self.m.models.ignition
        if ig.shape == "box":
            sides = [abs(b - a) for a, b in zip(ig.box_min, ig.box_max)]
            size = 0.5 / sum(1 / max(s, 1e-30) for s in sides)
        else:
            size = ig.radius / (2 if ig.shape == "cylinder" else 3)
        return 6 * size / max(self.ignition_ramp, 1e-30)

    def ignition_properties(self) -> dict:
        ig = self.m.models.ignition
        if not ig.enabled:
            return {"enabled": "false"}
        if ig.shape == "box":
            region = {"type": "box", "min": Raw(vec(ig.box_min)), "max": Raw(vec(ig.box_max))}
        elif ig.shape == "cylinder":
            region = {"type": "cylinder", "point1": Raw(vec(ig.point1)),
                      "point2": Raw(vec(ig.point2)), "radius": fnum(ig.radius)}
        else:
            region = {"type": "sphere", "centre": Raw(vec(ig.centre)), "radius": fnum(ig.radius)}
        energy = {"mode": "adiabatic"} if ig.energy_mode == "adiabatic" else \
            {"mode": "temperature", "value": fnum(ig.temperature)}
        ramp = {} if self.steady else {"rampTime": fnum(self.ignition_ramp)}
        return {"enabled": "true", "startTime": fnum(ig.start_time),
                "duration": fnum(ig.duration), **ramp, "mixtureFraction": fnum(ig.mixture_fraction),
                "variance": fnum(ig.variance), "normalizedProgress": fnum(ig.progress),
                "energy": energy, "region": region}

    def turbulence_properties(self) -> dict:
        body = self._turbulence_model()
        # Turbulence equations with the mixture density (rhoPhi), as in the VOF validation.
        return {"density": "variable", **body} if self.vof_on else body

    def _turbulence_model(self) -> dict:
        v = self.m.models.viscous
        if v.near_wall == "enhanced" and v.model == "k-epsilon" and \
                v.ke_variant in ("standard", "realizable"):
            name = "fgmEWTKEpsilon" if v.ke_variant == "standard" else "fgmEWTRealizableKEpsilon"
            return {"simulationType": "RAS",
                    "RAS": {"RASModel": name, "turbulence": "on", "printCoeffs": "on",
                            f"{name}Coeffs": {"Prt": fnum(v.prt), "ReYStar": 200,
                                              "deltaReY": 20, "kappaEWT": 0.41}}}
        if v.model == "laminar":
            return {"simulationType": "laminar"}
        if v.model == "les":
            name = {"smagorinsky": "Smagorinsky", "wale": "WALE", "k-equation": "kEqn"}[v.les_model]
            return {"simulationType": "LES",
                    "LES": {"LESModel": name, "turbulence": "on", "printCoeffs": "on",
                            "delta": "cubeRootVol",
                            "cubeRootVolCoeffs": {"deltaCoeff": 1}}}
        if v.model == "k-epsilon":
            name = {"standard": "kEpsilon", "rng": "RNGkEpsilon",
                    "realizable": "realizableKE"}[v.ke_variant]
        elif v.model == "k-omega":
            name = "kOmegaSST" if v.kw_variant == "sst" else "kOmega"
        else:
            name = "SpalartAllmaras"
        ras = {"RASModel": name, "turbulence": "on", "printCoeffs": "on"}
        if self.fgm and self.m.models.fgm.match_scalar_diffusion:
            ras[name + "Coeffs"] = {"Prt": fnum(self.m.models.fgm.sct)}
        return {"simulationType": "RAS", "RAS": ras}

    def thermophysical_properties(self) -> dict:
        mat = self.mat
        central = self.solver == "rhoCentralFoam"
        eos = {"constant": "rhoConst", "ideal-gas": "perfectGas",
               "incompressible-ideal-gas": "incompressiblePerfectGas",
               "boussinesq": "Boussinesq"}[mat.density_method]
        if central:
            eos = "perfectGas"
        transport = "sutherland" if (mat.viscosity_method == "sutherland" and
                                     mat.sutherland_as > 0) else "const"
        thermo_type = {"type": "hePsiThermo" if central else "heRhoThermo",
                       "mixture": "pureMixture", "transport": transport, "thermo": "hConst",
                       "equationOfState": eos, "specie": "specie",
                       "energy": "sensibleInternalEnergy" if central else "sensibleEnthalpy"}
        mixture: dict = {"specie": {"molWeight": fnum(mat.molweight)},
                         "thermodynamics": {"Cp": fnum(mat.cp), "Hf": 0}}
        if eos == "rhoConst":
            mixture["equationOfState"] = {"rho": fnum(mat.density)}
        elif eos == "incompressiblePerfectGas":
            mixture["equationOfState"] = {"pRef": fnum(self.m.general.operating_pressure)}
        elif eos == "Boussinesq":
            mixture["equationOfState"] = {"rho0": fnum(mat.density),
                                          "T0": fnum(self.m.general.operating_temperature),
                                          "beta": fnum(mat.beta)}
        if transport == "const":
            mixture["transport"] = {"mu": fnum(mat.mu), "Pr": fnum(mat.prandtl)}
        else:
            mixture["transport"] = {"As": fnum(mat.sutherland_as), "Ts": fnum(mat.sutherland_ts)}
        body = {"thermoType": thermo_type, "mixture": mixture}
        if not self.steady and not central:
            body["dpdt"] = "yes"
        return body

    def fv_options(self) -> dict:
        out = {}
        if not self.m.models.energy:
            return out
        zones = set(self.mesh.cell_zones) if self.mesh else set()
        for i, cz in enumerate(self.m.cell_zones):
            if not cz.source_enabled or cz.energy_source == 0:
                continue
            entry = {"type": "scalarSemiImplicitSource", "volumeMode": "specific"}
            if cz.name in zones:
                entry["selectionMode"] = "cellZone"
                entry["cellZone"] = cz.name
            else:
                entry["selectionMode"] = "all"
            entry["sources"] = {self.energy_field: {"explicit": fnum(cz.energy_source),
                                                    "implicit": 0}}
            out[f"energySource_{i}"] = entry
        return out

    # ================================================================== #
    # system/
    # ================================================================== #
    def write_system(self, end_time: float | None = None):
        if self._whole_multi_region:
            from . import cht
            cht.write_system(self, end_time)
            return
        s = self.case / "system"
        s.mkdir(parents=True, exist_ok=True)
        write_foam_file(s / "controlDict", "controlDict", body=self.control_dict(end_time),
                        location="system", version=self.version)
        self.write_numerics()
        cores = self.m.run.cores
        run = self.m.run
        if cores > 1 or not (s / "decomposeParDict").exists():
            write_foam_file(s / "decomposeParDict", "decomposeParDict",
                            body=decomposition.decompose_par_dict(
                                self.decomposition_method, cores, run.decomposition_weight_field),
                            location="system", version=self.version)
        rn = decomposition.renumber_mesh_dict(run.renumber_method)
        if rn is not None:
            write_foam_file(s / "renumberMeshDict", "renumberMeshDict", body=rn,
                            location="system", version=self.version)

    def write_numerics(self):
        s, loc = self.system_dir, self._location("system")
        s.mkdir(parents=True, exist_ok=True)
        write_foam_file(s / "fvSchemes", "fvSchemes", body=self.fv_schemes(),
                        location=loc, version=self.version)
        write_foam_file(s / "fvSolution", "fvSolution", body=self.fv_solution(),
                        location=loc, version=self.version)

    def renumber_after_decompose(self) -> bool:
        """True when processor meshes should be renumbered (renumberMesh -parallel) after decomposePar.

        Only for a fresh decomposition: renumbering reorders cells/faces, so existing processor
        solutions (restart) and Lagrangian clouds stored in the start time must not be touched.
        """
        if self.restart_time is not None or self.m.run.cores < 2 or self.multi_region:
            return False
        if decomposition.renumber_mesh_dict(self.m.run.renumber_method) is None:
            return False
        tdir = self.latest_time_dir()
        return not (tdir is not None and (self.case / str(tdir) / "lagrangian").exists())

    def restart_field_signature(self):
        """Settings that affect Eulerian fields or existing parcel composition."""
        from dataclasses import asdict
        data = asdict(self.m)
        models = data["models"]
        models.pop("wsgg")                  # radiationProperties only, no field
        models.pop("soot")                  # its fields start from zero when they are missing
        models.pop("emissions")             # controlDict only
        dpm = models.pop("dpm")
        # Injection rate, position, cone, size and timing affect NEW parcels only.
        # A liquid change also changes the meaning of already stored parcels.
        models["spray_restart"] = {
            "enabled": dpm["enabled"],
            "liquids": sorted({clean_liquid_name(j["material"]) for j in dpm["injections"]})}
        return {key: data[key] for key in
                ("general", "models", "materials", "cell_zones", "boundaries")}

    def ensure_carrier_restart_templates(self) -> list[str]:
        """Restore missing time-zero templates without touching restart solutions."""
        if not self.spray or self.restart_time is None:
            return []
        value = self.internal_value("Ydefault.carrier")
        pending = []
        for processor in sorted(self.case.glob("processor*")):
            if not processor.is_dir() or not re.fullmatch(r"processor\d+", processor.name):
                continue
            region = next((z.region for z in self.m.mesh_regions), "")
            target = processor / "0" / region / "Ydefault.carrier"
            if target.is_file() or target.with_name(target.name + ".gz").is_file():
                continue
            patches = polymesh.read_boundary(processor, region)
            if not patches:
                raise ValueError(f"Cannot read processor boundary: {processor.name}")
            boundary = {}
            for patch in patches:
                boundary[patch.name] = {"type": patch.type if patch.is_constraint else "calculated",
                                        "value": Raw(uniform(value))}
            pending.append((target, boundary))
        for target, boundary in pending:
            target.parent.mkdir(parents=True, exist_ok=True)
            write_foam_file(target, "Ydefault.carrier", cls="volScalarField",
                            body={"dimensions": Raw("[0 0 0 0 0 0 0]"),
                             "internalField": Raw(uniform(value)), "boundaryField": boundary},
                            location="0", version=self.version)
        return [str(target) for target, _ in pending]

    def region_args(self) -> list[str]:
        """Option of the mesh / decomposition utilities for a multi-region case."""
        return ["-allRegions"] if self.multi_region else []

    def parallel_restart_time(self, cores: int) -> str | None:
        """Find a complete common checkpoint without modifying processor data."""
        processors = sorted(p for p in self.case.glob("processor*")
                            if p.is_dir() and re.fullmatch(r"processor\d+", p.name))
        if not processors:
            return None
        if {p.name for p in processors} != {f"processor{i}" for i in range(cores)}:
            raise ValueError("The existing processor folders do not match the selected core count. "
                             "Use the original core count to continue this decomposed case.")
        common = None
        names = {}
        # Ydefault.carrier is a time-0 template, not an evolved checkpoint field.
        # Carrier fractions are rebuilt from the FGM table (NO_WRITE).
        parts = self.region_writers() or [self]
        # A laminar FGM run reads alphat at the start only and never writes it.
        # G may be missing when radiation was switched on later (radiation.missing_in_processors).
        skip = {"Ydefault.carrier", radiation.FIELD}
        if self.fgm and self.m.models.viscous.model == "laminar":
            skip.add("alphat")
        required = [Path(w.region) / f for w in parts for f in w.field_names()
                    if f not in skip]
        for processor in processors:
            available = {}
            if not all((polymesh.polymesh_dir(processor, w.region) / "boundary").is_file()
                       for w in parts):
                raise ValueError(f"Missing processor mesh: {processor.name}")
            for directory in processor.iterdir():
                if not directory.is_dir():
                    continue
                try:
                    value = float(directory.name)
                except ValueError:
                    continue
                if not math.isfinite(value):
                    continue
                if self.spray and value > 0:
                    # Without injection history OpenFOAM silently starts its parcel
                    # counter at zero, duplicating the cumulative injection target.
                    history = (directory / parts[0].region /
                               "uniform/lagrangian/sprayCloud/sprayCloudOutputProperties")
                    if not any(p.is_file() and p.stat().st_size > 0 for p in
                               (history, history.with_name(history.name + ".gz"))):
                        continue
                if all(any((directory / f"{f}{suffix}").is_file() and
                           (directory / f"{f}{suffix}").stat().st_size > 0
                           for suffix in ("", ".gz")) for f in required):
                    available[value] = directory.name
            if common is None:
                common = set(available)
                names = available
            else:
                common &= set(available)
        if not common:
            raise ValueError("No complete common checkpoint exists in all processor folders.")
        return names[max(common)]

    def _has_solution(self, time_dir: Path) -> bool:
        regions = self.m.mesh_regions
        if regions:
            return all((time_dir / z.region / "T").exists() for z in regions)
        return (time_dir / "U").exists() or (time_dir / "p").exists()

    def latest_time(self) -> float:
        if self.restart_time is not None:
            return float(self.restart_time)
        best = 0.0
        if not self.case.is_dir():
            return best
        for d in self.case.iterdir():
            if not d.is_dir():
                continue
            try:
                t = float(d.name)
            except ValueError:
                continue
            if self._has_solution(d):
                best = max(best, t)
        return best

    def latest_time_dir(self) -> str | None:
        if self.restart_time is not None:
            return self.restart_time
        best, name = -1.0, None
        if not self.case.is_dir():
            return None
        for d in self.case.iterdir():
            if not d.is_dir():
                continue
            try:
                t = float(d.name)
            except ValueError:
                continue
            if self._has_solution(d) and t > best:
                best, name = t, d.name
        return name

    @staticmethod
    def fo_names(rep) -> list[tuple[str, str | None]]:
        """Function object names used for a report definition: [(fo_name, surface)]."""
        safe = re.sub(r"\W", "_", rep.name)
        if rep.kind in ("force", "volume") or len(rep.surfaces) <= 1:
            return [(safe, rep.surfaces[0] if rep.kind == "surface" and rep.surfaces else None)]
        return [(f"{safe}__{s}".replace(":", "_"), s) for s in rep.surfaces]

    def control_dict(self, end_time: float | None = None) -> dict:
        run = self.m.run
        t0 = self.latest_time()
        if self.steady:
            dt = self.m.models.dpm.particle_time_step if self.unsteady_particles else 1
            end = end_time if end_time is not None else t0 + run.iterations * dt
            wc, wi = "timeStep", max(1, run.autosave_every)
        else:
            dt = run.time_step
            end = end_time if end_time is not None else t0 + run.time_step * run.n_time_steps
            if run.adaptive:
                wc, wi = "adjustableRunTime", run.time_step * max(1, run.autosave_every)
            else:
                wc, wi = "timeStep", max(1, run.autosave_every)
        body = {
            "application": self.solver,
            "startFrom": "startTime" if self.restart_time is not None else "latestTime",
            "startTime": fnum(float(self.restart_time)) if self.restart_time is not None else 0,
            "stopAt": "endTime",
            "endTime": fnum(end),
            "deltaT": fnum(dt),
            "writeControl": wc,
            "writeInterval": fnum(wi),
            "purgeWrite": int(run.retain_files),
            "writeFormat": run.write_format,
            "writePrecision": Raw(decomposition.transfer_write_precision()) if self.fgm else 8,
            "writeCompression": "off",
            "timeFormat": "general",
            "timePrecision": 8,
            "runTimeModifiable": "true",
        }
        if not self.steady:
            body["adjustTimeStep"] = "yes" if run.adaptive else "no"
            body["maxCo"] = fnum(run.max_courant)
            body["maxDeltaT"] = fnum(run.max_delta_t)
            if self.vof_on:
                body["maxAlphaCo"] = fnum(self.m.models.vof.max_alpha_courant)
        libs = []
        if self.cht and self.fgm:
            body["nCouplingCorrectors"] = self.cht_iterations
            libs.append(self.lib_name("fgmThermalCoupling"))
        # The interface condition of the region walls lives in the turbulence library.
        if self.m.models.viscous.turbulent or self.cht:
            # decomposePar / reconstructPar (Windows derlemesinde genericPatchFields yok) duvar fonksiyonu
            # sınır türlerini (kqRWallFunction ...) ancak türbülans kütüphanesi yüklüyse okuyabilir.
            libs.append(self.lib_name("incompressibleTurbulenceModels" if self.incompressible or self.vof_on
                                      else "compressibleTurbulenceModels"))
        if self.vof_on and self.m.models.vof.wall_adhesion:
            libs.append(self.lib_name("twoPhaseProperties"))      # contact angle patches
        if self.ewt:
            libs.append(self.lib_name("fgmEnhancedWallTreatment"))
        if self.radiation_on:
            libs.append(self.lib_name(radiation.LIBRARY))
        if self.madabhushi:
            libs.append(self.lib_name(MADABHUSHI_LIBRARY))
        if self.windows and self.m.run.cores > 1 and self.decomposition_method == "scotch":
            # Windows derlemesinde decomposePar scotchDecomp'u kendiliğinden yüklemez ("Unknown decompositionMethod
            # type scotch"); controlDict libs'i decomposePar / redistributePar da okur.
            libs.append(self.lib_name("scotchDecomp"))
        if libs:
            body["libs"] = Raw("(" + " ".join(f'"{n}"' for n in libs) + ")")
        dbg = getattr(run, "debug_level", "off")
        snap = debugmode.snapshot_controls(dbg, getattr(run, "debug_snapshot_every", 0),
                                           getattr(run, "debug_snapshot_keep", 3))
        if snap:
            body["writeControl"] = "timeStep"
            body.update(snap)
        switches = debugmode.debug_switches(dbg)
        if switches:
            body["DebugSwitches"] = switches
        fos = self.function_objects()
        if fos:
            body["functions"] = fos
        return body

    def report_target(self, surface: str) -> tuple[str, str]:
        """(mesh patch, region) of a surface selected in a report definition."""
        bc = self.m.boundary(surface)
        return (bc.patch_name, bc.region) if bc is not None and bc.region else (surface, "")

    def report_functions(self) -> dict:
        fos: dict = {}
        rho_inc = self.mat.density
        for rep in self.m.reports:
            safe = re.sub(r"\W", "_", rep.name)
            if rep.kind == "force":
                if not rep.surfaces:
                    continue
                targets = [self.report_target(s) for s in rep.surfaces]
                region = targets[0][1]
                fo = {"type": "forces", "libs": Raw("(forces)"),
                      **({"region": region} if region else {}), "writeControl": "timeStep",
                      "writeInterval": 1, "log": "true",
                      "patches": Raw("(" + " ".join(p for p, r in targets if r == region) + ")"),
                      "CofR": Raw("(0 0 0)")}
                if self.incompressible:
                    fo["rho"] = "rhoInf"
                    fo["rhoInf"] = fnum(rho_inc)
                else:
                    fo["rho"] = "rho"
                fos[safe] = fo
                continue
            if rep.kind == "volume":
                op = {"volume-average": "volAverage", "volume-integral": "volIntegrate",
                      "max": "max", "min": "min",
                      "mass-weighted-average": "weightedVolAverage"}.get(rep.operation, "volAverage")
                region = rep.region or next((z.region for z in self.m.mesh_regions), "")
                fo = {"type": "volFieldValue", "libs": Raw("(fieldFunctionObjects)"),
                      **({"region": region} if region else {}), "writeControl": "timeStep", "writeInterval": 1, "log": "true",
                      "writeFields": "false", "regionType": "all", "operation": op,
                      "fields": Raw(f"({self.foam_field_for_report(rep.quantity)})")}
                if op == "weightedVolAverage":
                    fo["weightField"] = "rho"
                fos[safe] = fo
                continue
            # surface report: one function object per surface
            op, fieldname, weight = self.surface_operation(rep)
            for surf in rep.surfaces:
                patch, region = self.report_target(surf)
                fo = {"type": "surfaceFieldValue", "libs": Raw("(fieldFunctionObjects)"),
                      **({"region": region} if region else {}),
                      "writeControl": "timeStep", "writeInterval": 1, "log": "true",
                      "writeFields": "false", "regionType": "patch", "name": patch,
                      "operation": op, "fields": Raw(f"({fieldname})")}
                if weight:
                    fo["weightField"] = weight
                # OpenFOAM uses the name as a folder: ':' of a region-qualified zone is not allowed.
                fos[f"{safe}__{surf}".replace(":", "_") if len(rep.surfaces) > 1 else safe] = fo
        return fos

    def function_objects(self) -> dict:
        if self._whole_multi_region:
            from . import cht
            return cht.function_objects(self)
        fos = {soot.NAME: soot.function_object(self)} if self.soot_on else {}
        fos.update(self.report_functions())
        conv = self.convergence_functions()
        conv_end = conv.pop("convergenceEnd", None)
        fos.update(conv)
        derived = []
        if self.m.models.energy and not self.fgm:
            derived.append("wallHeatFlux")
        if self.m.models.viscous.turbulent:
            derived.append("yPlus")
        for fo_type in derived:
            # Evaluated at write times only: yPlus/wallHeatFlux are post-processing
            # fields (nothing in the solver reads them); evaluating them every iteration cost
            # 12-15 % of the iteration time (WP0) and still ~4.5 % after the WP10 speed-up (WP8).
            fos[fo_type] = {"type": fo_type, "libs": Raw("(fieldFunctionObjects)"),
                            "executeControl": "writeTime", "writeControl": "writeTime",
                            "log": "false"}
        fos.update(emissions.function_objects(self, Raw))
        fos["foamstudioStop"] = self.stop_function()
        # Fluent always writes the data at the end of a calculation; OpenFOAM
        # only writes on writeInterval multiples -> force a final write.
        fos["writeFinal"] = {"type": "writeObjects", "libs": Raw("(utilityFunctionObjects)"),
                             "writeControl": "onEnd", "writeOption": "autoWrite",
                             "objects": Raw('(".*")')}
        if derived:
            fos["writeFinalDerived"] = {"type": "writeObjects",
                                        "libs": Raw("(utilityFunctionObjects)"),
                                        "writeControl": "onEnd", "writeOption": "anyWrite",
                                        "objects": Raw("(" + " ".join(derived) + ")")}
        fos.update(debugmode.function_objects(
            getattr(self.m.run, "debug_level", "off"), self.field_names(),
            transient=not self.steady, fgm=self.fgm, raw=Raw,
            compressible=not self.incompressible))
        fos.update(self.live_function_object())
        if conv_end:
            # Last in the list: when it fires (writeAndEnd) OpenFOAM re-runs the whole function
            # object list once ("one more execute"); everything listed before it is then complete.
            fos["convergenceEnd"] = conv_end
        return fos

    @staticmethod
    def stop_function() -> dict:
        """GUI "Interrupt": the solver writes and stops when this file appears."""
        return {"type": "abort", "libs": Raw("(utilityFunctionObjects)"),
                "file": Raw('"$FOAM_CASE/' + STOP_FILE + '"'), "action": "writeNow"}

    def foam_field_for_report(self, f: str) -> str:
        return {"h": self.energy_field}.get(f, f)

    def surface_operation(self, rep) -> tuple[str, str, str | None]:
        f = self.foam_field_for_report(rep.quantity)
        op = rep.operation
        if op == "mass-flow-rate":
            return "sum", "rhoPhi" if self.vof_on else "phi", None
        if op == "volume-flow-rate":
            return "sum", "phi", None
        mapping = {"area-weighted-average": "areaAverage", "integral": "areaIntegrate",
                   "max": "max", "min": "min", "sum": "sum", "facet-average": "average",
                   "uniformity-index": "uniformity", "area": "areaIntegrate"}
        if op == "mass-weighted-average":
            return "weightedAverage", f, "rhoPhi" if self.vof_on else "phi"
        return mapping.get(op, "areaAverage"), f, None

    # ------------------------------------------------------------------ #
    def _conv(self, scheme: str, field: str, vector: bool = False) -> str:
        base = {
            "first-order-upwind": "Gauss upwind",
            "second-order-upwind": f"Gauss linearUpwind grad({field})",
            "quick": "Gauss QUICK",
            "bounded-central": "Gauss limitedLinearV 1" if vector else "Gauss limitedLinear 1",
            "central": "Gauss linear",
        }.get(scheme, "Gauss upwind")
        return ("bounded " if self.steady else "") + base

    def fv_schemes(self) -> dict:
        me = self.m.methods
        if self.steady:
            ddt = "steadyState"
        else:
            ddt = "backward" if me.transient_formulation == "second-order-implicit" else "Euler"
        grad = {"least-squares": "leastSquares", "green-gauss-cell": "Gauss linear",
                "green-gauss-node": "Gauss pointLinear"}.get(me.gradient, "Gauss linear")
        if me.gradient_limiter == "cell-limited":
            grad = f"cellLimited {grad} 1"
        elif me.gradient_limiter == "cell-md-limited":
            grad = f"cellMDLimited {grad} 1"
        lap_corr = {"corrected": "corrected", "limited-0.5": "limited corrected 0.5",
                    "limited-0.33": "limited corrected 0.33",
                    "uncorrected": "uncorrected"}.get(me.non_orthogonal, "corrected")
        div = {"default": "Gauss linear",
               "div(phi,U)": self._conv(me.momentum, "U", vector=True)}
        for f in ("k", "epsilon", "omega", "nuTilda"):
            div[f"div(phi,{f})"] = self._conv(me.turbulence, f)
        if self.fgm:
            for f in ("Zmean", "Zvar", "C"):
                div[f"div(phi,{f})"] = self._conv(me.energy, f)
        if not self.incompressible:
            e = self.energy_field
            div[f"div(phi,{e})"] = self._conv(me.energy, e)
            div["div(phi,K)"] = self._conv(me.energy, "K")
            div["div(phi,Ekp)"] = self._conv(me.energy, "Ekp")
            div["div(phiv,p)"] = "Gauss linear"
            div["div(((rho*nuEff)*dev2(T(grad(U)))))"] = "Gauss linear"
        else:
            div["div((nuEff*dev2(T(grad(U)))))"] = "Gauss linear"
            div["div(nonlinearStress)"] = "Gauss linear"
        body = {
            "ddtSchemes": {"default": ddt},
            "gradSchemes": {"default": grad},
            "divSchemes": div,
            "laplacianSchemes": {"default": f"Gauss linear {lap_corr}"},
            "interpolationSchemes": {"default": "linear"},
            "snGradSchemes": {"default": lap_corr},
            "wallDist": {"method": "meshWave"},
        }
        if me.pressure_gradient == "gauss-linear":
            body["gradSchemes"][f"grad({self.pressure_field})"] = "Gauss linear"
        elif me.pressure_gradient != "default":
            raise ValueError("Unsupported pressure gradient scheme")
        if self.solver == "rhoCentralFoam":
            body["fluxScheme"] = me.flux_scheme
            body["interpolationSchemes"] = {"default": "linear",
                                            "reconstruct(rho)": "vanLeer",
                                            "reconstruct(U)": "vanLeerV",
                                            "reconstruct(T)": "vanLeer"}
            body["divSchemes"] = {"default": "none",
                                  "div(tauMC)": "Gauss linear",
                                  "div(phi,k)": self._conv(me.turbulence, "k"),
                                  "div(phi,epsilon)": self._conv(me.turbulence, "epsilon"),
                                  "div(phi,omega)": self._conv(me.turbulence, "omega"),
                                  "div(phi,nuTilda)": self._conv(me.turbulence, "nuTilda"),
                                  "div(((rho*nuEff)*dev2(T(grad(U)))))": "Gauss linear"}
        return vof.fv_schemes(self, body) if self.vof_on else body

    def fv_solution(self) -> dict:
        if self.vof_on:
            return vof.fv_solution(self)
        c = self.m.controls
        me = self.m.methods
        pf = self.pressure_field
        p_solver = {"solver": c.p_solver, "tolerance": fnum(c.p_tolerance),
                    "relTol": fnum(c.p_rel_tol)}
        if c.p_solver == "GAMG":
            p_solver["smoother"] = "GaussSeidel"
            # WP3: mergeLevels 2 = fewer, coarser levels: -12..-17 % pressure cost (callgrind),
            # same tolerance; smoother and every other GAMG setting unchanged. p only (not Phi).
            if int(getattr(c, "p_merge_levels", 1)) > 1:
                p_solver["mergeLevels"] = int(c.p_merge_levels)
        else:
            p_solver["solver"] = "PCG"
            p_solver["preconditioner"] = "DIC"
        other = {"solver": "smoothSolver", "smoother": "symGaussSeidel",
                 "tolerance": fnum(c.other_tolerance), "relTol": fnum(c.other_rel_tol)}
        eqs = "(U|k|epsilon|omega|nuTilda|h|e|Zmean|Zvar|C|ha)" if self.fgm else \
            "(U|k|epsilon|omega|nuTilda|h|e)"
        solvers: dict = {
            f'"({pf}|p)"' if pf != "p" else "p": p_solver,
            f'"{eqs}"': other,
            '"rho.*"': {"solver": "diagonal"},
            "Phi": {"solver": "GAMG", "smoother": "DIC", "tolerance": "1e-06", "relTol": "0.01"},
        }
        if self.radiation_on:
            solvers[radiation.FIELD] = dict(radiation.FV_SOLVER)
        if not self.steady:
            pfin = dict(p_solver)
            pfin["relTol"] = 0
            # WP3 measured mergeLevels 2 at relTol 0.05 only; the tight pFinal solve (relTol 0)
            # needs more cycles on coarser levels (prototype), so it keeps the default hierarchy.
            pfin.pop("mergeLevels", None)
            ofin = dict(other)
            ofin["relTol"] = 0
            solvers[f'"({pf}|p)Final"' if pf != "p" else "pFinal"] = pfin
            solvers[f'"{eqs}Final"'] = ofin
        if self.solver == "rhoCentralFoam":
            solvers['"(rho|rhoU|rhoE)"'] = {"solver": "diagonal"}
        body: dict = {"solvers": solvers}

        p_ref_value = 0 if self.incompressible else self.m.general.operating_pressure
        algo = {"nNonOrthogonalCorrectors": me.n_non_orth_correctors,
                "momentumPredictor": "yes" if c.momentum_predictor else "no",
                "pRefCell": 0, "pRefValue": fnum(p_ref_value)}
        crit = self.residual_control()
        if self.fgm:
            algo["transonic"] = "no"
        if self.steady:
            algo["consistent"] = "yes" if (me.p_v_coupling == "SIMPLEC" and not self.fgm) \
                else "no"
            if crit and not (self.fgm and self.m.models.ignition.enabled) \
                    and not self.average_iterations() and not self.cht:
                algo["residualControl"] = crit
            body["SIMPLE"] = algo
        elif self.solver != "rhoCentralFoam":
            # The CHT solvers iterate over all regions instead (see cht.py).
            n_outer = 1 if self.cht else self.outer_iterations
            algo["nOuterCorrectors"] = n_outer
            algo["nCorrectors"] = c.n_correctors
            if n_outer > 1 and crit:
                algo["residualControl"] = {k: {"tolerance": v, "relTol": 0}
                                           for k, v in crit.items()}
            body["PIMPLE"] = algo
        body["potentialFlow"] = {"nNonOrthogonalCorrectors": 3}

        fields = {}
        eqn = {}
        if self.steady or (self.solver != "rhoCentralFoam" and me.p_v_coupling != "PISO"):
            fields[pf] = fnum(c.urf_pressure)
            if self.buoyant:
                fields["p"] = fnum(c.urf_pressure)
            if not self.incompressible:
                fields["rho"] = fnum(c.urf_density)
            eqn["U"] = fnum(c.urf_momentum)
            eqn['"(k|epsilon|omega|nuTilda)"'] = fnum(c.urf_turbulence)
            if not self.incompressible:
                eqn[self.energy_field] = fnum(c.urf_energy)
            if self.fgm:
                eqn['"(Zmean|Zvar|C)"'] = fnum(c.urf_species)
            if not self.steady:
                eqn['".*Final"'] = 1
                fields[f"{pf}Final"] = 1
            body["relaxationFactors"] = {"fields": fields, "equations": eqn}
        return body

    def residual_control(self) -> dict:
        r = self.m.residuals
        if not r.check_convergence:
            return {}
        c = r.criteria
        out = {self.pressure_field: fnum(c.get("continuity", 1e-3))}
        out["U"] = fnum(max(c.get("x-velocity", 1e-3), c.get("y-velocity", 1e-3),
                            c.get("z-velocity", 1e-3)))
        if not self.incompressible:
            out[self.energy_field] = fnum(c.get("energy", 1e-6))
        if self.fgm:
            out["Zmean"] = fnum(c.get("fmean", 1e-5))
            out["Zvar"] = fnum(c.get("fvar", 1e-5))
            out["C"] = fnum(c.get("premixc", 1e-5))
        for f in self.turbulence_fields():
            if f == "nut":
                continue
            key = {"nuTilda": "nut"}.get(f, f)
            if f == "k" and self.m.models.viscous.model == "les":
                continue
            if f == "epsilon" and self.ewt:
                # fgmEWT overwrites epsilon in the inner layer (blendEpsilon) after the
                # equation is solved, so the next initial residual keeps a constant floor
                # (~0.036 on B1c) and a criterion on it can never be met (WP0, WP9).
                continue
            out[f] = fnum(c.get(key, 1e-3))
        return out

    def average_iterations(self) -> int:
        """Iterations to run and average after the residual criteria are met (steady only)."""
        n = int(getattr(self.m.residuals, "average_iterations", 0) or 0)
        if n <= 0 or not self.steady or not self.residual_control():
            return 0
        if self.fgm and self.m.models.ignition.enabled:     # no convergence stop with ignition
            return 0
        return n

    def live_function_object(self) -> dict:
        """Canlı alan kanalı (çözücü belleği -> GUI grafiği, dosyasız): `oscarLiveFields`."""
        live = getattr(self.m, "live", None)
        if live is None or not live.enabled or not self.live_lib or not live.token:
            return {}
        from . import live_fields
        surfaces = {}
        for spec in live.surfaces:
            name = re.sub(r"\W", "_", str(spec.get("name") or "surface"))
            surfaces[name] = {k: Raw(v) for k, v in live_fields.surface_items(spec).items()}
        return {"oscarLive": {"type": "oscarLiveFields",
                              "libs": Raw('("' + self.lib_name("oscarLive") + '")'),
                              # Tırnaklı: belirteç onaltılıktır (uuid4().hex) ve rakamla başlayınca ("24c7...") OpenFOAM
                              # onu sayı (label) okur -> "Wrong token type - expected word". v2106 tırnaklı dizgiyi word'e çevirir.
                              "token": Raw(f'"{live.token}"'), "interval": max(1, int(live.interval)),
                              "fields": Raw("(" + " ".join(live.fields) + ")"),
                              "surfaces": surfaces}}

    def convergence_functions(self) -> dict:
        """Function objects that replace SIMPLE residualControl when average_iterations > 0.

        convergenceTrigger  runTimeControl: all residual criteria met (initial residual of the
                            first solve of the iteration, as residualControl) -> setTrigger 1
        convergenceAverage  fieldAverage, active from the trigger (U, p, phi [+ T, rho])
        convergenceEnd      runTimeControl: N iterations after the trigger -> write and end
        Order matters: trigger first, so the same time step already feeds the average.
        """
        n = self.average_iterations()
        if not n:
            return {}
        conds = self.residual_conditions()
        if not conds:
            return {}
        return {
            "convergenceTrigger": {"type": "runTimeControl", "libs": Raw("(utilityFunctionObjects)"),
                                   "conditions": conds, "satisfiedAction": "setTrigger", "trigger": 1},
            **self.averaging_functions(n, 1)}

    def residual_conditions(self) -> dict:
        """runTimeControl conditions equivalent to SIMPLE residualControl."""
        conds = {}
        for name, tol in self.residual_control().items():
            tol = float(tol)
            if tol < 1e-20:           # criterion switched off in the dialog (stored as 1e-30)
                continue
            conds["res_" + re.sub(r"\W", "_", name)] = {
                "type": "equationInitialResidual", "fields": Raw("(" + name + ")"),
                "value": fnum(tol), "mode": "minimum", "groupID": 1, "log": "false"}
        return conds

    def averaging_functions(self, n: int, trigger: int) -> dict:
        """Average n iterations after `trigger`, then write and end."""
        flds = ["U", "p", "phi"] + ([] if self.incompressible else ["T", "rho"])
        body = " ".join(f"{f} {{ mean on; prime2Mean off; base iteration; }}" for f in flds)
        return {
            "convergenceAverage": {"type": "fieldAverage", "libs": Raw("(fieldFunctionObjects)"),
                                   "triggerStart": trigger, "controlMode": "trigger",
                                   "writeControl": "writeTime",
                                   "fields": Raw("( " + body + " )")},
            "convergenceEnd": {"type": "runTimeControl", "libs": Raw("(utilityFunctionObjects)"),
                               "triggerStart": trigger, "controlMode": "trigger",
                               "conditions": {"averaged": {"type": "maxDuration", "duration": n}},
                               "satisfiedAction": "end"},
        }

    # ================================================================== #
    # Fields (0/ directory)
    # ================================================================== #
    FIELD_INFO = {
        "U": ("volVectorField", "[0 1 -1 0 0 0 0]"),
        "p": ("volScalarField", None),
        "p_rgh": ("volScalarField", "[1 -1 -2 0 0 0 0]"),
        vof.ALPHA: ("volScalarField", "[0 0 0 0 0 0 0]"),
        "T": ("volScalarField", "[0 0 0 1 0 0 0]"),
        "k": ("volScalarField", "[0 2 -2 0 0 0 0]"),
        "epsilon": ("volScalarField", "[0 2 -3 0 0 0 0]"),
        "omega": ("volScalarField", "[0 0 -1 0 0 0 0]"),
        "nut": ("volScalarField", "[0 2 -1 0 0 0 0]"),
        "nuTilda": ("volScalarField", "[0 2 -1 0 0 0 0]"),
        "alphat": ("volScalarField", "[1 -1 -1 0 0 0 0]"),
        "Zmean": ("volScalarField", "[0 0 0 0 0 0 0]"),
        "Zvar": ("volScalarField", "[0 0 0 0 0 0 0]"),
        "C": ("volScalarField", "[0 0 0 0 0 0 0]"),
        "ha": ("volScalarField", "[0 2 -2 0 0 0 0]"),
        "Ydefault.carrier": ("volScalarField", "[0 0 0 0 0 0 0]"),
        radiation.FIELD: ("volScalarField", "[1 0 -3 0 0 0 0]"),
    }

    # ---- FGM state helpers ------------------------------------------------
    def fgm_state(self, T: float, z: float, zvar: float, c: float, label: str) -> dict:
        """Fluent inputs (T, fmean, fvar, normalized c) -> transported FGM variables."""
        return self.require_table().state(T, z, zvar, c, label)

    def fgm_init_state(self) -> dict:
        i = self.m.init
        return self.fgm_state(i.temperature, i.mixture_fraction, i.mixture_variance, i.progress,
                              "Initialization")

    def fgm_bc(self, bc: BoundaryCondition, T: float | None = None) -> dict:
        return self.fgm_state(bc.temperature if T is None else T, bc.mixture_fraction,
                              bc.mixture_variance, bc.progress, bc.name)

    def fgm_wall_state(self, bc: BoundaryCondition) -> dict:
        """Fixed-temperature wall: ha at the wall temperature for the initial composition
        (the FGM thermo re-evaluates it from the local composition at run time)."""
        i = self.m.init
        return self.fgm_state(bc.wall_temperature, i.mixture_fraction, i.mixture_variance,
                              i.progress, bc.name)

    def internal_value(self, f: str):
        i = self.m.init
        if self.fgm and f in ("Zmean", "Zvar", "C", "ha", "Ydefault.carrier"):
            if f == "Ydefault.carrier":
                n = len(self.table.species) if self.table else 50
                return 1.0 / max(n, 1)
            return self.fgm_init_state()[f]
        return {
            "U": list(i.velocity),
            "p": self.p_value(i.gauge_pressure),
            "p_rgh": self.p_value(i.gauge_pressure),
            vof.ALPHA: i.volume_fraction,
            "T": i.temperature,
            "k": max(i.k, 1e-12),
            "epsilon": max(i.epsilon, 1e-12),
            "omega": max(i.omega, 1e-12),
            "nut": 0.0,
            "nuTilda": max(i.nutilda, 0.0),
            "alphat": 0.0,
            radiation.FIELD: radiation.incident(i.temperature),
        }[f]

    def dimensions(self, f: str) -> str:
        cls, dims = self.FIELD_INFO[f]
        if f == "p":
            return "[0 2 -2 0 0 0 0]" if self.incompressible else "[1 -1 -2 0 0 0 0]"
        return dims

    def mesh_patches(self) -> list[polymesh.Patch]:
        if polymesh.has_mesh(self.case, self.region):
            return polymesh.read_boundary(self.case, self.region)
        return [polymesh.Patch(b.name, b.mesh_type) for b in self.m.boundaries]

    def boundary_field(self, f: str) -> str:
        out = ["boundaryField\n{\n"]
        for pt in self.mesh_patches():
            bc = self.m.boundary(pt.name)
            if bc is None:
                bc = BoundaryCondition(pt.name, "wall" if pt.type == "wall" else
                                       ("empty" if pt.type == "empty" else "wall"), pt.type)
            entry = self.patch_entry(f, bc, pt)
            out.append(f"    {pt.name}\n    {{\n")
            for k, v in entry.items():
                out.append(f"        {k:<16}{v};\n" if len(k) < 16 else f"        {k} {v};\n")
            out.append("    }\n")
        out.append("}\n")
        return "".join(out)

    def field_text(self, f: str, internal=None, time_dir: str = "0") -> str:
        cls, _ = self.FIELD_INFO[f]
        iv = self.internal_value(f) if internal is None else internal
        body = (f"dimensions      {self.dimensions(f)};\n\n"
                f"internalField   {uniform(iv)};\n\n" + self.boundary_field(f))
        return foam_file(f, cls=cls, body=body, location=self._location(time_dir),
                         version=self.version)

    def write_fields(self, time_dir: str = "0"):
        if self._whole_multi_region:
            for w in self.region_writers():
                w.write_fields(time_dir)
            return
        d = self.case / time_dir / self.region
        d.mkdir(parents=True, exist_ok=True)
        wanted = set(self.field_names())
        if self.radiation_on:
            radiation.drop_segregation(d)
        for f in self.field_names():
            (d / f).write_text(self.field_text(f), encoding="utf-8", newline="\n")
        # remove stale fields of models that were switched off
        for stale in ("p_rgh", "T", "k", "epsilon", "omega", "nut", "nuTilda", "alphat",
                      "Zmean", "Zvar", "C", "ha", "Ydefault.carrier", vof.ALPHA,
                      radiation.FIELD, "qr"):
            if stale not in wanted and (d / stale).exists():
                (d / stale).unlink()

    def update_boundary_conditions(self, time_dir: str) -> list[str]:
        """Apply changed boundary conditions to an existing time directory.

        The internal field (the current solution) is kept; only the
        ``boundaryField`` block is replaced.  Missing fields (e.g. after
        switching turbulence model) are created from the initial values.
        """
        if self._whole_multi_region:
            return [f"{w.region}/{f}" for w in self.region_writers()
                    for f in w.update_boundary_conditions(time_dir)]
        d = self.case / time_dir / self.region
        d.mkdir(parents=True, exist_ok=True)
        changed = []
        if self.radiation_on:
            radiation.drop_segregation(d)
        for f in self.field_names():
            path = d / f
            if not path.exists():
                path.write_text(self.field_text(f), encoding="utf-8", newline="\n")
                changed.append(f + " (new)")
                continue
            data = path.read_bytes()
            idx = data.rfind(b"\nboundaryField")
            if idx < 0:
                continue
            head = data[:idx + 1]
            # keep dimensions in sync with the solver (e.g. after toggling energy)
            new = head + self.boundary_field(f).encode() + \
                b"\n// ************************************************************************* //\n"
            path.write_bytes(new)
            changed.append(f)
        return changed

    def remove_results(self, include_zero: bool = False):
        """Remove old solution data, including partitions, within this case only."""
        for path in result_paths(self.case, include_zero):
            if path.is_dir():
                shutil.rmtree(path)
            else:
                path.unlink()

    # ------------------------------------------------------------------ #
    def patch_entry(self, f: str, bc: BoundaryCondition, pt: polymesh.Patch) -> dict:
        """Dictionary entries for field *f* on boundary zone *bc*."""
        ztype = bc.zone_type
        # constraint types follow the mesh patch type
        if pt.type in polymesh.CONSTRAINT_TYPES:
            ptype = "symmetry" if pt.type in ("symmetry", "symmetryPlane") else pt.type
            if pt.type == "symmetryPlane":
                ptype = "symmetryPlane"
            return {"type": ptype}
        if ztype == "symmetry":
            return {"type": "symmetry"}
        if ztype in ("empty", "cyclic", "wedge", "constraint"):
            return {"type": pt.type}

        if self.vof_on and (entry := vof.boundary_entry(self, f, bc)) is not None:
            return entry
        if f == radiation.FIELD:
            return radiation.boundary_entry(self, bc)
        tv = self.turbulence_values(bc) if (bc.is_inlet or bc.is_outlet) else {}
        T_in = bc.temperature
        if self.fgm and f in ("T", "Zmean", "Zvar", "C", "ha", "Ydefault.carrier"):
            return self._bc_fgm(f, bc)
        if f == "Ydefault.carrier":
            return {"type": "calculated", "value": uniform(self.internal_value(f))}
        meth = getattr(self, f"_bc_{f}")
        return meth(bc, tv, T_in)

    # ---- FGM fields --------------------------------------------------------
    def _bc_fgm(self, f: str, bc: BoundaryCondition) -> dict:
        init = self.fgm_init_state()
        if f == "Ydefault.carrier":
            return {"type": "calculated", "value": uniform(self.internal_value(f))}
        if bc.is_inlet or bc.is_outlet:
            st = self.fgm_bc(bc)
            if f == "T":
                if bc.is_inlet:
                    return {"type": "fixedValue", "value": uniform(bc.temperature)}
                return {"type": "calculated", "value": uniform(bc.temperature)}
            val = st[f]
            if bc.is_inlet:
                return {"type": "fixedValue", "value": uniform(val)}
            return {"type": "inletOutlet", "inletValue": uniform(val), "value": uniform(val)}
        # walls
        if bc.thermal_condition == "coupled" and f in ("T", "ha"):
            if f == "T":
                return self.coupled_temperature(bc)
            ha = uniform(init["ha"])
            return {"type": "fgmCoupledEnthalpy", "refValue": ha, "refGradient": "uniform 0",
                    "valueFraction": "uniform 0.5", "value": ha}
        fixed_t = bc.thermal_condition == "temperature"
        if f == "T":
            if fixed_t:
                return {"type": "fixedValue", "value": uniform(bc.wall_temperature)}
            return {"type": "calculated", "value": uniform(self.m.init.temperature)}
        if f == "ha":
            if fixed_t:
                # table-updated by FGMThermo from the wall temperature and local composition
                return {"type": "fixedValue", "value": uniform(self.fgm_wall_state(bc)["ha"])}
            return {"type": "zeroGradient"}
        return {"type": "zeroGradient"}

    # ---- U -------------------------------------------------------------
    def _bc_U(self, bc, tv, T):
        z = bc.zone_type
        if z == "velocity-inlet":
            if bc.vel_spec == "magnitude-normal":
                return {"type": "surfaceNormalFixedValue",
                        "refValue": f"uniform {fnum(-abs(bc.vel_mag))}",
                        "value": "uniform (0 0 0)"}
            if bc.velocity_ramp_time > 0:
                return {"type": "uniformFixedValue",
                        "uniformValue": "table ((0 " + vec(bc.velocity_ramp_start) + ") ("
                                        + fnum(bc.velocity_ramp_time) + " " + vec(bc.vel_vec) + "))",
                        "value": uniform(bc.velocity_ramp_start)}
            return {"type": "fixedValue", "value": uniform(bc.vel_vec)}
        if z == "mass-flow-inlet":
            e = {"type": "flowRateInletVelocity",
                 "massFlowRate": f"constant {fnum(bc.mass_flow)}",
                 "value": "uniform (0 0 0)"}
            if self.incompressible:
                e["rhoInlet"] = fnum(self.mat.density)
            else:
                e["rho"] = "rho"
                e["rhoInlet"] = fnum(self.density_at(T, bc=bc))
            return e
        if z == "pressure-inlet":
            return {"type": "pressureInletOutletVelocity", "value": "uniform (0 0 0)"}
        if z == "pressure-outlet":
            return {"type": "inletOutlet", "inletValue": "uniform (0 0 0)",
                    "value": "uniform (0 0 0)"}
        # wall
        if bc.shear == "zero-shear":
            return {"type": "slip"}
        if bc.wall_motion == "moving":
            return {"type": "fixedValue", "value": uniform(bc.wall_velocity)}
        return {"type": "noSlip"}

    # ---- pressure ------------------------------------------------------
    def _bc_p(self, bc, tv, T):
        z = bc.zone_type
        if self.buoyant:
            g = bc.gauge_pressure if z in ("pressure-outlet", "pressure-inlet") \
                else self.m.init.gauge_pressure
            return {"type": "calculated", "value": uniform(self.p_value(g))}
        if z == "pressure-outlet":
            return {"type": "fixedValue", "value": uniform(self.p_value(bc.gauge_pressure))}
        if z == "pressure-inlet":
            pv = self.p_value(bc.gauge_pressure)
            return {"type": "totalPressure", "p0": uniform(pv), "value": uniform(pv)}
        return {"type": "zeroGradient"}

    def _bc_p_rgh(self, bc, tv, T):
        z = bc.zone_type
        if z == "pressure-outlet":
            return {"type": "fixedValue", "value": uniform(self.p_value(bc.gauge_pressure))}
        if z == "pressure-inlet":
            pv = self.p_value(bc.gauge_pressure)
            return {"type": "prghTotalPressure", "p0": uniform(pv), "value": uniform(pv)}
        return {"type": "fixedFluxPressure", "value": uniform(self.p_value(self.m.init.gauge_pressure))}

    # ---- temperature ---------------------------------------------------
    kappa_method = "fluidThermo"

    def wall_layer(self, bc) -> tuple[float, float] | None:
        """(thickness, conductivity) of the thin layer of a wall."""
        mat = next((m for m in self.m.materials if m.name == bc.wall_material), None)
        k = mat.k if mat else bc.wall_conductivity
        return (bc.wall_thickness, k) if bc.wall_thickness > 0 and k > 0 else None

    @staticmethod
    def _layer_entries(layer) -> dict:
        if layer is None:
            return {}
        return {"thicknessLayers": f"({fnum(layer[0])})", "kappaLayers": f"({fnum(layer[1])})"}

    def coupled_temperature(self, bc) -> dict:
        """Region interface: equal temperature and heat flux on both sides."""
        kind = "fgmCoupledTemperature" if self.solver in FGM_CHT_SOLVERS else \
            "turbulentTemperatureCoupledBaffleMixed"
        return {"type": f"compressible::{kind}", "Tnbr": "T", "kappaMethod": self.kappa_method,
                **self._layer_entries(self.wall_layer(bc)), "value": uniform(self.internal_value("T"))}

    def _bc_T(self, bc, tv, T):
        z = bc.zone_type
        if bc.is_inlet:
            return {"type": "fixedValue", "value": uniform(T)}
        if z == "pressure-outlet":
            return {"type": "inletOutlet", "inletValue": uniform(T), "value": uniform(T)}
        if bc.thermal_condition == "coupled":
            return self.coupled_temperature(bc)
        ext = wallthermal.external(bc, self.wall_layer(bc))
        if ext.mode == "fixed":
            return {"type": "fixedValue", "value": uniform(ext.temperature)}
        if ext.mode == "coefficient":
            return {"type": "externalWallHeatFluxTemperature", "mode": "coefficient",
                    "h": uniform(ext.h), "Ta": f"constant {fnum(ext.temperature)}",
                    **({"emissivity": fnum(ext.emissivity)} if ext.emissivity > 0 else {}),
                    "kappaMethod": self.kappa_method, **self._layer_entries(ext.layer),
                    "value": uniform(self.m.init.temperature)}
        if ext.flux != 0.0:
            return {"type": "externalWallHeatFluxTemperature", "mode": "flux",
                    "q": uniform(ext.flux), "kappaMethod": self.kappa_method,
                    "value": uniform(self.m.init.temperature)}
        return {"type": "zeroGradient"}

    # ---- turbulence ----------------------------------------------------
    def _inlet_outlet(self, val):
        return {"type": "inletOutlet", "inletValue": uniform(val), "value": uniform(val)}

    @property
    def ewt(self) -> bool:
        v = self.m.models.viscous
        return (v.near_wall == "enhanced" and v.model == "k-epsilon"
                and v.ke_variant in ("standard", "realizable"))

    def _bc_k(self, bc, tv, T):
        if self.ewt and bc.zone_type == "wall":
            return {"type": "zeroGradient"}
        if bc.is_inlet:
            if tv.get("L") is not None:
                return {"type": "turbulentIntensityKineticEnergyInlet",
                        "intensity": fnum(tv["I"]), "value": uniform(tv["k"])}
            return {"type": "fixedValue", "value": uniform(tv["k"])}
        if bc.is_outlet:
            return self._inlet_outlet(tv["k"])
        if self.m.models.viscous.near_wall == "low-re" and self.m.models.viscous.model == "k-omega":
            return {"type": "fixedValue", "value": "uniform 1e-10"}
        return {"type": "kqRWallFunction", "value": uniform(max(self.m.init.k, 1e-12))}

    def _bc_epsilon(self, bc, tv, T):
        if self.ewt and bc.zone_type == "wall":
            return {"type": "zeroGradient"}
        if bc.is_inlet:
            if tv.get("L") is not None:
                return {"type": "turbulentMixingLengthDissipationRateInlet",
                        "mixingLength": fnum(tv["L"]), "value": uniform(tv["epsilon"])}
            return {"type": "fixedValue", "value": uniform(tv["epsilon"])}
        if bc.is_outlet:
            return self._inlet_outlet(tv["epsilon"])
        return {"type": "epsilonWallFunction", "value": uniform(max(self.m.init.epsilon, 1e-12))}

    def _bc_omega(self, bc, tv, T):
        if bc.is_inlet:
            if tv.get("L") is not None:
                return {"type": "turbulentMixingLengthFrequencyInlet",
                        "mixingLength": fnum(tv["L"]), "value": uniform(tv["omega"])}
            return {"type": "fixedValue", "value": uniform(tv["omega"])}
        if bc.is_outlet:
            return self._inlet_outlet(tv["omega"])
        return {"type": "omegaWallFunction", "value": uniform(max(self.m.init.omega, 1e-12))}

    def _bc_nuTilda(self, bc, tv, T):
        if bc.is_inlet:
            return {"type": "fixedValue", "value": uniform(tv["nuTilda"])}
        if bc.is_outlet:
            return self._inlet_outlet(tv["nuTilda"])
        return {"type": "fixedValue", "value": "uniform 0"}

    def _bc_nut(self, bc, tv, T):
        if bc.zone_type != "wall":
            return {"type": "calculated", "value": "uniform 0"}
        if self.ewt:
            return {"type": "fgmEWTNutWallFunction", "value": "uniform 0"}
        v = self.m.models.viscous
        if v.model in ("spalart-allmaras", "les"):
            wf = "nutLowReWallFunction" if v.near_wall == "low-re" else "nutUSpaldingWallFunction"
        else:
            wf = {"standard": "nutkWallFunction", "spalding": "nutUSpaldingWallFunction",
                  "low-re": "nutLowReWallFunction"}.get(v.near_wall, "nutkWallFunction")
        return {"type": wf, "value": "uniform 0"}

    def transfer_libraries(self) -> list[str]:
        """Utilities do not link the solver's compressible wall functions."""
        if self.fgm and any(self._bc_alphat(bc, None, None)["type"] == "compressible::alphatWallFunction"
                            for bc in self.m.boundaries):
            return ["-lib", self.lib_name("compressibleTurbulenceModels")]
        return []

    def _bc_alphat(self, bc, tv, T):
        if bc.zone_type == "wall" and self.ewt:
            return {"type": "fgmEWTAlphatWallFunction", "Prt": fnum(self.m.models.viscous.prt),
                    "value": "uniform 0"}
        if bc.zone_type == "wall" and self.fgm and not self.m.models.viscous.turbulent:
            return {"type": "calculated", "value": "uniform 0"}
        if bc.zone_type == "wall":
            matched = self.fgm and self.m.models.fgm.match_scalar_diffusion
            prt = self.m.models.fgm.sct if matched else self.m.models.viscous.prt
            return {"type": "compressible::alphatWallFunction",
                    "Prt": fnum(prt), "value": "uniform 0"}
        return {"type": "calculated", "value": "uniform 0"}

    # ================================================================== #
    # Patch (setFields)
    # ================================================================== #
    def write_set_fields_dict(self, regions: list[dict]) -> Path:
        """regions: [{'shape': 'box'|'sphere'|'cylinder', 'field': 'T', 'value': 400,
        'min':[..], 'max':[..], 'centre':[..], 'radius': r, 'p1':[..], 'p2':[..]}]

        In a multi-region case call it on the writer of the patched region."""
        lines = ["defaultFieldValues\n(\n);\n\nregions\n(\n"]
        for r in regions:
            fld = r["field"]
            val = r["value"]
            if fld in ("p", "p_rgh"):
                val = self.p_value(val)
            if fld == "C" and self.fgm:          # normalized c -> physical C
                i = self.m.init
                val = self.require_table().physical_progress(i.mixture_fraction,
                                                             i.mixture_variance, float(val))
            if fld == "U":
                fv = f"volVectorFieldValue U {vec(val)}"
            else:
                fv = f"volScalarFieldValue {fld} {fnum(val)}"
            shape = r.get("shape", "box")
            if shape == "box":
                sel = f"boxToCell\n    {{\n        box {vec(r['min'])} {vec(r['max'])};\n"
            elif shape == "sphere":
                sel = (f"sphereToCell\n    {{\n        origin {vec(r['centre'])};\n"
                       f"        radius {fnum(r['radius'])};\n")
            else:
                sel = (f"cylinderToCell\n    {{\n        point1 {vec(r['p1'])};\n"
                       f"        point2 {vec(r['p2'])};\n        radius {fnum(r['radius'])};\n")
            lines.append(f"    {sel}        fieldValues\n        (\n            {fv}\n"
                         f"        );\n    }}\n")
        lines.append(");\n")
        path = self.system_dir / "setFieldsDict"
        write_foam_file(path, "setFieldsDict", body="".join(lines),
                        location=self._location("system"),
                        version=self.version)
        return path

    # ================================================================== #
    # Box mesh generator (blockMesh)
    # ================================================================== #
    def write_block_mesh(self, p0, p1, cells, names: dict, two_d: bool = False,
                         grading=(1, 1, 1)) -> Path:
        x0, y0, z0 = p0
        x1, y1, z1 = p1
        nx, ny, nz = cells
        if two_d:
            nz = 1
        verts = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
                 (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
        faces = {"xmin": "(0 4 7 3)", "xmax": "(1 2 6 5)", "ymin": "(0 1 5 4)",
                 "ymax": "(3 7 6 2)", "zmin": "(0 3 2 1)", "zmax": "(4 5 6 7)"}
        groups: dict[str, list[str]] = {}
        types: dict[str, str] = {}
        for side, face in faces.items():
            nm, tp = names.get(side, (side, "wall"))
            if two_d and side in ("zmin", "zmax"):
                nm, tp = "frontAndBack", "empty"
            groups.setdefault(nm, []).append(face)
            types[nm] = tp
        b = ["scale 1;\n\nvertices\n(\n"]
        for v in verts:
            b.append(f"    {vec(v)}\n")
        b.append(");\n\nblocks\n(\n")
        b.append(f"    hex (0 1 2 3 4 5 6 7) ({nx} {ny} {nz}) simpleGrading "
                 f"({fnum(grading[0])} {fnum(grading[1])} {fnum(grading[2])})\n);\n\n")
        b.append("edges\n(\n);\n\nboundary\n(\n")
        for nm, fl in groups.items():
            b.append(f"    {nm}\n    {{\n        type {types[nm]};\n        faces\n        (\n")
            for fc in fl:
                b.append(f"            {fc}\n")
            b.append("        );\n    }\n")
        b.append(");\n\nmergePatchPairs\n(\n);\n")
        path = self.case / "system" / "blockMeshDict"
        write_foam_file(path, "blockMeshDict", body="".join(b), location="system",
                        version=self.version)
        return path
