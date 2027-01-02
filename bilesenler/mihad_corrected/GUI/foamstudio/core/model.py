"""Case set-up data model (the GUI's equivalent of a Fluent .cas file).

All quantities are SI and use the Fluent conventions the user is used to:
pressures are *gauge* pressures relative to the operating pressure and are
given in Pa even for incompressible flows; the case writer converts them to
what OpenFOAM expects (kinematic or absolute pressure).
"""
from __future__ import annotations

import dataclasses
import json
import tempfile
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any
from uuid import uuid4

from .materials import FLUIDS, SOLIDS

PROJECT_FILE = "foamstudio.json"
# 2: retain_files varsayılanı 2 (önceden 0 = hepsini sakla); 3: write_format varsayılanı binary (önceden ascii)
SCHEMA_VERSION = 3


@dataclass
class General:
    solver_type: str = "pressure-based"     # pressure-based | density-based
    time: str = "steady"                    # steady | transient
    velocity_formulation: str = "absolute"
    gravity: bool = False
    g: list = field(default_factory=lambda: [0.0, -9.81, 0.0])
    operating_pressure: float = 101325.0
    operating_temperature: float = 288.16   # Boussinesq reference
    fgm_solver: str = "auto"                # auto | one of FGM_SOLVERS (species = fgm)


@dataclass
class Viscous:
    model: str = "k-omega"                  # laminar | k-epsilon | k-omega | spalart-allmaras | les
    ke_variant: str = "realizable"          # standard | rng | realizable
    kw_variant: str = "sst"                 # sst | standard
    les_model: str = "wale"                 # smagorinsky | wale | k-equation
    near_wall: str = "standard"             # standard | spalding | low-re | enhanced (FGM EWT)
    prt: float = 0.85

    def label(self) -> str:
        if self.model == "laminar":
            return "Laminar"
        if self.model == "k-epsilon":
            return {"standard": "Standard k-e", "rng": "RNG k-e",
                    "realizable": "Realizable k-e"}[self.ke_variant]
        if self.model == "k-omega":
            return "SST k-omega" if self.kw_variant == "sst" else "Standard k-omega"
        if self.model == "spalart-allmaras":
            return "Spalart-Allmaras"
        return {"smagorinsky": "LES Smagorinsky-Lilly", "wale": "LES WALE",
                "k-equation": "LES k-equation"}[self.les_model]

    @property
    def turbulent(self) -> bool:
        return self.model != "laminar"


# Single-region steady FGM spray solvers: same loop and equations, the second one keeps
# the density in rhoThermo instead of psiThermo.
SIMPLE_SPRAY_SOLVERS = ("simpleSprayFGMFOAM", "rhoSimpleSprayFGMFOAM")
FGM_SOLVERS = ("reactingFGMFoam", *SIMPLE_SPRAY_SOLVERS, "sprayFGMFoam",
               "chtMultiRegionSimpleSprayFGMFoam", "chtMultiRegionReactingFGMFoam")
FGM_SOLVER_INFO = {
    "reactingFGMFoam": ("transient", False, False, "Transient reacting gas (PIMPLE), no spray"),
    "simpleSprayFGMFOAM": ("steady", True, False, "Steady SIMPLE carrier + FGM spray (DPM)"),
    "rhoSimpleSprayFGMFOAM": ("steady", True, False,
                              "Steady SIMPLE + FGM spray (DPM), rhoThermo density"),
    "sprayFGMFoam": ("transient", True, False, "Transient PIMPLE carrier + FGM spray (DPM)"),
    "chtMultiRegionSimpleSprayFGMFoam": ("steady", True, True, "Multi-region CHT, steady spray"),
    "chtMultiRegionReactingFGMFoam": ("transient", False, True, "Multi-region CHT, transient gas"),
}
# OpenFOAM v2106's own conjugate heat transfer solvers (no FGM): (steady, transient)
STOCK_CHT_SOLVERS = ("chtMultiRegionSimpleFoam", "chtMultiRegionFoam")
FGM_CHT_SOLVERS = ("chtMultiRegionSimpleSprayFGMFoam", "chtMultiRegionReactingFGMFoam")
#: solvers that read constant/[<region>/]fgmIgnitionProperties (spark ignition)
IGNITION_SOLVERS = (*SIMPLE_SPRAY_SOLVERS, *FGM_CHT_SOLVERS)


STRAINED_FLAME = "strained-premixed"
DIFFUSION_FLAME = "diffusion"
FLAME_TYPES = (STRAINED_FLAME, DIFFUSION_FLAME)


@dataclass
class FGMModel:
    """Fluent: Species Model > Partially Premixed Combustion > FGM.

    The manifold is generated with MiChem (driven by fgm.py; Cantera supplies properties):
    either enthalpy-conserving strained premixed flames (fgmengine/laminar_flame.py) or
    diffusion flamelets in mixture-fraction space, steady up to extinction and then
    extinguishing (fgmengine/diffusion_flamelet.py). It is integrated with a Favre mixture-fraction PDF x delta(c) x delta(eta) PDF (pdf_table.py).
    """
    # --- Chemistry --------------------------------------------------------
    mechanism: str = "gri30.yaml"           # Cantera YAML (built-in name or file)
    fuel: str = "CH4:1"                     # stream compositions (mole fractions)
    oxidizer: str = "O2:1,N2:3.76"
    fuel_temperature: float = 300.0
    oxidizer_temperature: float = 300.0
    flame_type: str = STRAINED_FLAME         # strained-premixed | diffusion (both MiChem)
    # --- Flamelet ---------------------------------------------------------
    z_count: int = 32
    z_cluster_power: float = 3.0
    c_count: int = 101
    defect_number: int = 11                 # heat-loss/gain levels (eta in [-1, 1])
    temperature_rise: float = 500.0
    minimum_temperature: float = 0.0        # 0 = min(T_fuel, T_oxidizer)
    counterflow_k: float = 500.0            # premixed: strain rate K = -du/dx on the fresh side [1/s]
    diffusion_chi_min: float = 0.01         # diffusion: lowest scalar dissipation rate at Zst [1/s]
    heat_loss_source: bool = False          # premixed: progress source from flames with heat loss
    width: float = 0.04                     # unused (kept so that older projects load)
    slope: float = 0.06
    curve: float = 0.12
    flame_timeout: float = 600.0
    progress: str = "CO:1,CO2:1"            # C = sum(w_i Y_i)
    # --- PDF table --------------------------------------------------------
    mean_count: int = 51
    segregations: str = "0,0.01,0.05,0.1,0.25,0.5,0.9,1"
    extra_means: str = ""
    mean_grid_mode: str = "augmented"       # augmented | exact
    max_cpu: int = 4
    # --- Premix / closure -------------------------------------------------
    sct: float = 0.7
    variance_dissipation: float = 2.0
    progress_variance: bool = False         # burnt and unburnt gas in one cell: beta PDF of c in the source
    mixing_rate_constant: float = 0.0       # A in the burning-rate limit A*epsilon/k, 0 = no limit
    evaporation_enthalpy: float = 0.0       # heat of evaporation left out of the source's heat loss [J/kg fuel]
    pressure_tolerance: float = 0.05
    enforce_pressure_tolerance: bool = False
    # --- Files ------------------------------------------------------------
    manifold_dir: str = "fgm/manifold"      # relative to the case (or absolute)
    pdf_dir: str = "fgm/pdf"                # PDF table used by this case
    # Opt-in. Missing keys in existing projects preserve their original closure.
    pdf_model: str = "beta"
    match_scalar_diffusion: bool = False
    coupled_progress_source: bool = False

    def __post_init__(self):
        # Projects saved with the Cantera flamelet types open with MiChem premixed flames.
        if self.flame_type not in FLAME_TYPES:
            self.flame_type = STRAINED_FLAME


@dataclass
class Injection:
    """Fluent: Discrete Phase > Injections (cone / solid cone)."""
    name: str
    injection_type: str = "cone"            # cone
    material: str = "C7H16"                 # OpenFOAM liquidProperties name
    position: list = field(default_factory=lambda: [0.0, 0.0, 0.0])
    direction: list = field(default_factory=lambda: [1.0, 0.0, 0.0])
    inner_angle: float = 0.0                # half angles [deg]
    outer_angle: float = 10.0
    velocity: float = 30.0                  # m/s
    temperature: float = 300.0              # K
    mass_flow: float = 1e-4                 # kg/s
    start_time: float = 0.0                 # s
    duration: float = 1.0                   # s
    diameter_dist: str = "uniform"          # uniform | rosin-rammler
    diameter: float = 5e-5                  # m
    d_min: float = 1e-6
    d_max: float = 1.5e-4
    d_mean: float = 5e-5
    spread: float = 3.0
    parcels: int = 100                      # parcels per injector (steady) / per s x 1e-5 (transient)


@dataclass
class DPMModel:
    enabled: bool = False
    interaction: bool = True                # two-way coupling with the continuous phase
    unsteady_tracking: bool | None = None         # transient particles on a steady carrier
    particle_time_step: float = 1e-5        # s (unsteady tracking with SIMPLE)
    max_track_time: float = 0.02            # s (steady tracking)
    max_courant: float = 0.3
    drag: str = "sphereDrag"
    breakup: str = "none"                   # none | ReitzDiwakar | ReitzKHRT | TAB | PilchErdman | Madabhushi
    # breakup model -> {coefficient: value}; only values that differ from the defaults
    breakup_coeffs: dict = field(default_factory=dict)
    wall_interactions: dict = field(default_factory=dict)  # patch -> type, normal, tangent
    wall_interaction: str = "escape"        # escape | rebound | stick
    # Zones with wall_interactions type "wall-film" (core/wallfilm.py)
    film_splash: bool = True
    film_damping: bool = True               # a film as thick as the droplet hinders splashing
    film_max_splash: float = 0.75           # largest splashed share of one impact
    film_time_scale: float = 1.0            # film time / particle time (steady carrier only)
    evaporation: str = "liquidEvaporation"  # liquidEvaporation | liquidEvaporationBoil
    injections: list = field(default_factory=list)

    def boundary_interaction(self, bc) -> dict:
        """Particle boundary condition of one zone (MSH Boundary Conditions > DPM tab).

        Walls reflect (normal 1, tangent 1) and openings let particles escape
        unless the zone has its own entry in ``wall_interactions``.

        Periodic / symmetry / wedge / empty / processor zones always return
        ``none``: the particle tracking itself transfers the parcel to the
        neighbour cyclic face (or reflects it at a symmetry plane).  Any other
        type there would delete or bounce the parcel before that transfer."""
        if is_particle_constraint(bc):
            return {"type": "none", "normal": 1.0, "tangent": 1.0}
        is_wall = bc.zone_type == "wall" or bc.mesh_type == "wall"
        saved = self.wall_interactions.get(bc.name, {})
        return {"type": saved.get("type", "rebound" if is_wall else "escape"),
                "normal": float(saved.get("normal", 1.0)),
                "tangent": float(saved.get("tangent", 1.0))}


@dataclass
class IgnitionModel:
    """Fluent: Species > Spark Ignition (timed ignition of IGNITION_SOLVERS)."""
    enabled: bool = False
    start_time: float = 2e-5
    duration: float = 2e-5
    # Transient solvers: rise of the kernel state from unburnt to the target; 0 = half of duration.
    ramp_time: float = 0.0
    shape: str = "sphere"                   # sphere | box | cylinder
    centre: list = field(default_factory=lambda: [0.0, 0.0, 0.0])
    radius: float = 0.002
    box_min: list = field(default_factory=lambda: [0.0, 0.0, 0.0])
    box_max: list = field(default_factory=lambda: [0.001, 0.001, 0.001])
    point1: list = field(default_factory=lambda: [0.0, 0.0, 0.0])
    point2: list = field(default_factory=lambda: [0.001, 0.0, 0.0])
    mixture_fraction: float = 0.05          # Zmean lower bound in the kernel
    variance: float = 0.0
    progress: float = 1.0                   # normalized c
    energy_mode: str = "adiabatic"          # adiabatic | temperature
    temperature: float = 2000.0


@dataclass
class VOFModel:
    """Fluent: Multiphase > Volume of Fluid (liquid + gas, core/vof.py)."""
    liquid: str = "water-liquid"            # material names
    gas: str = "air"
    surface_tension: float = 0.072          # N/m (water / air)
    wall_adhesion: bool = False             # use the contact angles of the walls
    compression: float = 1.0                # interface compression factor (cAlpha)
    alpha_correctors: int = 2
    alpha_subcycles: int = 2
    max_alpha_courant: float = 1.0          # adaptive time step limit at the interface


@dataclass
class WSGGModel:
    """Fluent: Radiation (CO2 + H2O, one P1 equation per gray gas; core/radiation.py)."""
    min_absorption: float = 0.001           # 1/m, lower limit for every gas
    report: bool = True                     # net radiative loss in the solver log


@dataclass
class EmissionsModel:
    """NO and CO transport equations of an FGM solution (core/emissions.py)."""
    no: bool = False
    co: bool = False
    prompt_rate: str = "GRI211"             # GRI211 | GRI30, rate of CH + N2

    @property
    def enabled(self) -> bool:
        return self.no or self.co


@dataclass
class SootModel:
    """Fluent: Soot > Moss-Brookes (core/soot.py)"""
    enabled: bool = False
    radiation: bool = True                  # the soot radiates when WSGG is on
    report: bool = True                     # soot mass, maximum and outflow in the solver log
    sct: float = 1.0                        # turbulent Schmidt number
    relaxation: float = 0.9                 # steady state only
    inception_rate: float = 54.0            # 1/s
    growth_rate: float = 11700.0            # kg m/kmol-s for growth_exponent 1
    growth_exponent: float = 1.0            # of the C2H2 concentration (kmol/m3)
    collision_efficiency: float = 0.04      # OH
    oxidation_rate_o2: float = 0.0          # kg m/kmol-K^0.5-s, Lee et al.: 8903.51
    oxidation_scale: float = 0.015          # soot and OH do not meet: see fgmSoot/README.md


@dataclass
class Models:
    energy: bool = False
    viscous: Viscous = field(default_factory=Viscous)
    radiation: str = "off"                  # off | wsgg-p1
    wsgg: WSGGModel = field(default_factory=WSGGModel)
    soot: SootModel = field(default_factory=SootModel)
    multiphase: str = "off"                 # off | vof
    vof: VOFModel = field(default_factory=VOFModel)
    species: str = "off"                    # off | fgm (partially premixed, FGM)
    fgm: FGMModel = field(default_factory=FGMModel)
    dpm: DPMModel = field(default_factory=DPMModel)
    ignition: IgnitionModel = field(default_factory=IgnitionModel)
    emissions: EmissionsModel = field(default_factory=EmissionsModel)

    @property
    def fgm_on(self) -> bool:
        return self.species == "fgm"

    @property
    def radiation_on(self) -> bool:
        return self.radiation == "wsgg-p1"

    @property
    def vof_on(self) -> bool:
        return self.multiphase == "vof"


@dataclass
class Material:
    name: str = "air"
    kind: str = "fluid"
    density_method: str = "constant"        # constant | ideal-gas | incompressible-ideal-gas | boussinesq
    density: float = 1.225
    cp: float = 1006.43
    k: float = 0.0242
    viscosity_method: str = "constant"      # constant | sutherland
    mu: float = 1.7894e-05
    molweight: float = 28.966
    beta: float = 0.00343
    sutherland_as: float = 1.458e-06
    sutherland_ts: float = 110.4
    # Solids: Cp and k may depend on temperature.
    cp_method: str = "constant"             # constant | piecewise-linear | polynomial
    k_method: str = "constant"
    cp_points: list = field(default_factory=list)      # [[T, value], ...]
    k_points: list = field(default_factory=list)
    cp_coeffs: list = field(default_factory=list)      # value = c0 + c1 T + c2 T^2 + ...
    k_coeffs: list = field(default_factory=list)

    @staticmethod
    def from_db(name: str) -> "Material":
        if name not in FLUIDS:
            return Material(name=name, kind="solid", **SOLIDS[name])
        d = FLUIDS[name]
        return Material(name=name, density=d["density"], cp=d["cp"], k=d["k"], mu=d["mu"],
                        molweight=d["molweight"], beta=d["beta"],
                        sutherland_as=d["sutherland_as"], sutherland_ts=d["sutherland_ts"])

    @property
    def nu(self) -> float:
        return self.mu / self.density

    @property
    def prandtl(self) -> float:
        return self.cp * self.mu / self.k if self.k > 0 else 0.7

    @property
    def compressible(self) -> bool:
        return self.density_method in ("ideal-gas",)


@dataclass
class CellZone:
    name: str = "fluid"
    material: str = "air"
    energy_source: float = 0.0             # W/m3
    source_enabled: bool = False
    # --- multi-region (conjugate heat transfer) meshes: one cell zone per region ---
    region: str = ""                        # OpenFOAM region name ("" = single-region case)
    kind: str = "fluid"                     # fluid | solid
    material_assumed: bool = False          # solid material not confirmed by the user yet
    initial_temperature: float = 0.0        # solid: K; 0 = temperature of Initialization
    fixed_values: bool = False              # solid: hold the temperature below in the whole zone
    fixed_temperature: float = 300.0

    @property
    def is_solid(self) -> bool:
        return self.kind == "solid"


@dataclass
class BoundaryCondition:
    name: str
    zone_type: str = "wall"                 # wall | velocity-inlet | pressure-outlet | pressure-inlet
    # mass-flow-inlet | symmetry | empty | cyclic | wedge | constraint
    mesh_type: str = "patch"
    # Multi-region meshes: `name` is unique in the case, `patch` is the name inside the region.
    region: str = ""
    patch: str = ""
    # --- momentum ---
    vel_spec: str = "magnitude-normal"      # magnitude-normal | components
    vel_mag: float = 1.0
    vel_vec: list = field(default_factory=lambda: [1.0, 0.0, 0.0])
    velocity_ramp_time: float = 0.0         # seconds; 0 disables startup ramp (components)
    velocity_ramp_start: list = field(default_factory=lambda: [0.0, 0.0, 0.0])
    gauge_pressure: float = 0.0             # Pa (outlet static / inlet total)
    mass_flow: float = 1.0                  # kg/s
    wall_motion: str = "stationary"         # stationary | moving
    wall_velocity: list = field(default_factory=lambda: [0.0, 0.0, 0.0])
    shear: str = "no-slip"                  # no-slip | zero-shear
    # --- turbulence ---
    turb_spec: str = "intensity-viscosity-ratio"
    # intensity-viscosity-ratio | intensity-length-scale | intensity-hydraulic-diameter | values
    turb_intensity: float = 5.0             # %
    turb_viscosity_ratio: float = 10.0
    turb_length_scale: float = 0.01         # m
    hydraulic_diameter: float = 0.1         # m
    k_value: float = 1.0
    eps_value: float = 1.0
    omega_value: float = 1.0
    nutilda_value: float = 1e-4
    # --- thermal ---
    temperature: float = 300.0              # inlet total / outlet backflow temperature
    thermal_condition: str = "heat-flux"
    # heat-flux | temperature | convection | radiation | mixed | coupled
    heat_flux: float = 0.0                  # W/m2
    wall_temperature: float = 300.0
    htc: float = 10.0                       # W/m2K
    free_stream_temperature: float = 300.0
    wall_thickness: float = 0.0             # m (thin wall thermal resistance)
    wall_conductivity: float = 16.27        # W/m-K, used while wall_material is empty
    wall_material: str = ""                 # solid material of the layer
    wall_heat_generation: float = 0.0       # W/m3, in the layer
    external_emissivity: float = 1.0
    external_radiation_temperature: float = 300.0
    # --- radiation inside the domain (Fluent "Radiation" tab) ---
    internal_emissivity: float = 1.0
    radiation_temperature: float = 0.0      # opening: K seen through it; 0 = flow temperature
    # --- species (FGM, Fluent "Species" tab) ---
    mixture_fraction: float = 0.0           # Mean Mixture Fraction
    mixture_variance: float = 0.0           # Mixture Fraction Variance
    progress: float = 0.0                   # Progress Variable (normalized c, 0..1)
    # --- multiphase (VOF, Fluent "Multiphase" tab): liquid volume fraction ---
    volume_fraction: float = 1.0            # of the flow entering through an inlet
    backflow_volume_fraction: float = 0.0   # of the flow entering through an outlet
    contact_angle: float = 90.0             # wall, degrees, measured in the liquid

    @property
    def is_inlet(self) -> bool:
        return self.zone_type in ("velocity-inlet", "pressure-inlet", "mass-flow-inlet")

    @property
    def is_outlet(self) -> bool:
        return self.zone_type == "pressure-outlet"

    @property
    def is_wall(self) -> bool:
        return self.zone_type == "wall"

    @property
    def is_interface(self) -> bool:
        """Fluid/solid (or solid/solid) interface of a multi-region mesh."""
        return self.mesh_type == "mappedWall"

    @property
    def patch_name(self) -> str:
        return self.patch or self.name

    @property
    def is_constraint(self) -> bool:
        return self.zone_type in ("symmetry", "empty", "cyclic", "wedge", "constraint")


@dataclass
class Methods:
    p_v_coupling: str = "SIMPLE"            # SIMPLE | SIMPLEC | PISO | PIMPLE
    gradient: str = "green-gauss-cell"         # least-squares | green-gauss-cell | green-gauss-node
    pressure_gradient: str = "default"       # default | gauss-linear
    gradient_limiter: str = "none"          # none | cell-limited | cell-md-limited
    pressure: str = "linear"
    momentum: str = "second-order-upwind"
    turbulence: str = "first-order-upwind"
    energy: str = "second-order-upwind"
    transient_formulation: str = "first-order-implicit"   # first-order-implicit | second-order-implicit
    non_orthogonal: str = "corrected"       # corrected | limited-0.5 | limited-0.33 | uncorrected
    n_non_orth_correctors: int = 0
    # density-based flux scheme
    flux_scheme: str = "Kurganov"


@dataclass
class Controls:
    urf_pressure: float = 0.3
    urf_momentum: float = 0.7
    urf_density: float = 1.0
    urf_turbulence: float = 0.8
    urf_energy: float = 0.9
    urf_species: float = 0.9                # FGM: Zmean, Zvar, C (Fluent "Pdf"/"Progress")
    # linear solvers ("Advanced" in Fluent)
    p_solver: str = "GAMG"
    p_tolerance: float = 1e-6
    p_rel_tol: float = 0.05
    other_tolerance: float = 1e-7
    other_rel_tol: float = 0.1
    n_correctors: int = 2                   # PISO/PIMPLE pressure correctors
    momentum_predictor: bool = True
    # GAMG mergeLevels of the pressure solver; 1 = OpenFOAM default (nothing written).
    # Old project files lack the key and get 2 (WP3).
    p_merge_levels: int = 2
    # Conjugate heat transfer: fluid <-> solid energy exchanges per iteration / time step.
    cht_iterations: int = 3


@dataclass
class ResidualMonitor:
    print_console: bool = True
    plot: bool = True
    check_convergence: bool = True
    # Steady runs: keep iterating this many more iterations after the criteria are met and
    # average U, p, phi (and T, rho) over them, then stop. 0 = stop at convergence (SIMPLE
    # residualControl, the previous behaviour; also the value old project files get).
    average_iterations: int = 0
    criteria: dict = field(default_factory=lambda: {
        "continuity": 1e-3, "x-velocity": 1e-3, "y-velocity": 1e-3, "z-velocity": 1e-3,
        "energy": 1e-6, "k": 1e-3, "epsilon": 1e-3, "omega": 1e-3, "nut": 1e-3})


@dataclass
class ReportDefinition:
    name: str
    kind: str = "surface"                   # surface | volume | force
    operation: str = "area-weighted-average"
    quantity: str = "T"
    region: str = ""                        # volume reports of multi-region cases
    surfaces: list = field(default_factory=list)
    direction: list = field(default_factory=lambda: [1.0, 0.0, 0.0])
    plot: bool = True
    print_console: bool = True


@dataclass
class Initialization:
    method: str = "standard"                # standard | hybrid
    compute_from: str = "all-zones"
    gauge_pressure: float = 0.0
    velocity: list = field(default_factory=lambda: [0.0, 0.0, 0.0])
    k: float = 1.0
    epsilon: float = 1.0
    omega: float = 1.0
    nutilda: float = 1e-4
    temperature: float = 300.0
    mixture_fraction: float = 0.0           # FGM: Mean Mixture Fraction
    mixture_variance: float = 0.0
    progress: float = 0.0                   # FGM: normalized progress variable
    volume_fraction: float = 0.0            # VOF: liquid volume fraction
    patches: list = field(default_factory=list)   # setFields regions


@dataclass
class RunSettings:
    iterations: int = 200
    cores: int = 1
    reporting_interval: int = 1
    time_step: float = 1e-3
    n_time_steps: int = 100
    max_iter_per_step: int = 10
    adaptive: bool = False
    max_courant: float = 1.0
    max_delta_t: float = 1.0
    autosave_every: int = 100
    retain_files: int = 2                   # yalnız son N sonuç zamanı saklanır (0 = hepsi)
    write_format: str = "binary"            # binary | ascii (controlDict writeFormat)
    # Parallel set-up (WP1/2). Old project files lack these keys -> dataclass defaults apply.
    decomposition_method: str = "scotch"    # scotch | metis | hierarchical | simple
    decomposition_weight_field: str = ""    # optional volScalarField name -> decomposeParDict weightField
    renumber_method: str = "none"           # none | RCM | CM | spring (per processor, after decomposePar)
    # Debug kipi (core/debugmode.py). Eski proje dosyalarında yok -> "off".
    debug_level: str = "off"                # off | on | full
    debug_snapshot_every: int = 0           # full: son ara sonuç halkası aralığı (0 = kapalı)
    debug_snapshot_keep: int = 3            # full: halkada tutulacak ara sonuç sayısı


@dataclass
class LiveFields:
    """Canlı alan kanalı (core/live_fields.py): çözücü belleğinden grafiğe, dosyasız.

    Eski proje dosyalarında yok -> varsayılanlar. `surfaces` boşken kanal açık ama boştadır;
    GUI koşu sırasında yüzey / alan isteyebilir.
    """
    enabled: bool = True
    interval: int = 100                     # zaman adımı / iterasyon
    fields: list = field(default_factory=lambda: ["U", "p", "T"])
    # [{"name": "kesit", "type": "plane", "point": [x, y, z], "normal": [nx, ny, nz]} |
    #  {"name": "duvar", "type": "patch", "patches": ["wall"]}]
    surfaces: list = field(default_factory=list)
    token: str = field(default_factory=lambda: uuid4().hex[:12])
    show: bool = True                       # koşu başlayınca grafiği canlı kipe al
    display: str = ""                       # gösterilen büyüklük ("U", "U:x", "p" ...); boş = ilk alan


@dataclass
class Surface:
    name: str
    kind: str = "plane"                     # plane | line | point
    point: list = field(default_factory=lambda: [0.0, 0.0, 0.0])
    normal: list = field(default_factory=lambda: [0.0, 0.0, 1.0])
    point2: list = field(default_factory=lambda: [1.0, 0.0, 0.0])
    resolution: int = 100


@dataclass
class CaseModel:
    title: str = "untitled"
    general: General = field(default_factory=General)
    models: Models = field(default_factory=Models)
    materials: list = field(default_factory=lambda: [Material()])
    cell_zones: list = field(default_factory=lambda: [CellZone()])
    boundaries: list = field(default_factory=list)
    methods: Methods = field(default_factory=Methods)
    controls: Controls = field(default_factory=Controls)
    residuals: ResidualMonitor = field(default_factory=ResidualMonitor)
    reports: list = field(default_factory=list)
    init: Initialization = field(default_factory=Initialization)
    run: RunSettings = field(default_factory=RunSettings)
    surfaces: list = field(default_factory=list)
    live: LiveFields = field(default_factory=LiveFields)
    iteration_count: int = 0
    last_solver: str = ""
    managed: bool = True                    # False: case was not written by FoamStudio

    # --------------------------------------------------------------- #
    def material(self, name: str | None = None) -> Material:
        if name is None:
            zone = next((z for z in self.cell_zones if not z.is_solid), None)
            name = zone.material if zone else self.materials[0].name
        for m in self.materials:
            if m.name == name:
                return m
        return self.materials[0]

    @property
    def fluid(self) -> Material:
        return self.material()

    @property
    def mesh_regions(self) -> list[CellZone]:
        """Regions of a multi-region (conjugate heat transfer) case, fluids first."""
        return sorted((z for z in self.cell_zones if z.region), key=lambda z: z.is_solid)

    @property
    def multi_region(self) -> bool:
        return any(z.region for z in self.cell_zones)

    def cell_zone(self, name: str) -> CellZone | None:
        return next((z for z in self.cell_zones if z.name == name), None)

    def boundary(self, name: str) -> BoundaryCondition | None:
        for b in self.boundaries:
            if b.name == name:
                return b
        return None

    @property
    def transient(self) -> bool:
        return self.general.time == "transient" or self.general.solver_type == "density-based"

    @property
    def compressible(self) -> bool:
        """True when a thermo (rho*) solver is used."""
        return self.models.energy or self.general.solver_type == "density-based"

    # --------------------------------------------------------------- #
    def to_json(self) -> str:
        d = asdict(self)
        d["schema"] = SCHEMA_VERSION
        return json.dumps(d, indent=2)

    def save(self, case_dir: Path):
        target = Path(case_dir) / PROJECT_FILE
        # Keep the last readable model if writing or replacing the file fails.
        temp = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=target.parent,
                                           prefix=PROJECT_FILE + ".", suffix=".tmp", delete=False)
        try:
            with temp:
                temp.write(self.to_json())
            Path(temp.name).replace(target)
        finally:
            Path(temp.name).unlink(missing_ok=True)

    @staticmethod
    def load(case_dir: Path) -> "CaseModel":
        data = json.loads((Path(case_dir) / PROJECT_FILE).read_text(encoding="utf-8"))
        return CaseModel.from_dict(data)

    @staticmethod
    def from_dict(d: dict) -> "CaseModel":
        def build(cls, data):
            if data is None:
                return cls() if not _needs_name(cls) else None
            kwargs = {}
            for f in dataclasses.fields(cls):
                if f.name not in data:
                    continue
                kwargs[f.name] = data[f.name]
            return cls(**kwargs)

        m = CaseModel()
        m.title = d.get("title", m.title)
        m.general = build(General, d.get("general", {}))
        md = d.get("models", {})
        visc = build(Viscous, md.get("viscous", {}))
        sub = ("viscous", "wsgg", "soot", "vof", "fgm", "dpm", "ignition", "emissions")
        m.models = build(Models, {k: v for k, v in md.items() if k not in sub})
        m.models.viscous = visc
        m.models.wsgg = build(WSGGModel, md.get("wsgg", {}))
        m.models.soot = build(SootModel, md.get("soot", {}))
        m.models.vof = build(VOFModel, md.get("vof", {}))
        m.models.fgm = build(FGMModel, md.get("fgm", {}))
        dpm = dict(md.get("dpm", {}))
        inj = dpm.pop("injections", [])
        m.models.dpm = build(DPMModel, dpm)
        m.models.dpm.injections = [build(Injection, x) for x in inj]
        m.models.ignition = build(IgnitionModel, md.get("ignition", {}))
        m.models.emissions = build(EmissionsModel, md.get("emissions", {}))
        m.materials = [build(Material, x) for x in d.get("materials", [])] or [Material()]
        m.cell_zones = [build(CellZone, x) for x in d.get("cell_zones", [])] or [CellZone()]
        m.boundaries = [build(BoundaryCondition, x) for x in d.get("boundaries", [])]
        m.methods = build(Methods, d.get("methods", {}))
        m.controls = build(Controls, d.get("controls", {}))
        m.residuals = build(ResidualMonitor, d.get("residuals", {}))
        m.reports = [build(ReportDefinition, x) for x in d.get("reports", [])]
        m.init = build(Initialization, d.get("init", {}))
        m.run = build(RunSettings, d.get("run", {}))
        # Eski dosyalardaki 0 seçim değil varsayılandı; şema 2'de 0 bilinçli "keep all" demektir.
        schema = int(d.get("schema") or 1)
        if schema < 2 and not m.run.retain_files:
            m.run.retain_files = RunSettings.retain_files
        if schema < 3:                  # aynı gerekçe: eski dosyalardaki ascii varsayılandı
            m.run.write_format = RunSettings.write_format
        m.surfaces = [build(Surface, x) for x in d.get("surfaces", [])]
        m.live = build(LiveFields, d.get("live", {}))
        m.iteration_count = int(d.get("iteration_count", 0))
        m.last_solver = d.get("last_solver", "")
        m.managed = bool(d.get("managed", True))
        return m


def _needs_name(cls) -> bool:
    return any(f.name == "name" and f.default is dataclasses.MISSING
               for f in dataclasses.fields(cls))


# Mesh patch types whose particle behaviour belongs to the tracking algorithm.
PARTICLE_CONSTRAINT_MESH_TYPES = ("cyclic", "cyclicAMI", "cyclicACMI", "cyclicSlip",
                                  "processor", "processorCyclic", "symmetry",
                                  "symmetryPlane", "wedge", "empty")


def is_particle_constraint(bc) -> bool:
    """True when the spray patch interaction model must leave the zone alone."""
    return (bc.zone_type in ("symmetry", "empty", "cyclic", "wedge", "constraint")
            or bc.mesh_type in PARTICLE_CONSTRAINT_MESH_TYPES)


def guess_zone_type(name: str, mesh_type: str) -> str:
    """Fluent-like default zone type from the mesh patch type and name."""
    n = name.lower()
    if mesh_type in ("wall", "mappedWall"):
        return "wall"
    if mesh_type in ("symmetry", "symmetryPlane"):
        return "symmetry"
    if mesh_type == "empty":
        return "empty"
    if mesh_type in ("cyclic", "cyclicAMI", "cyclicACMI", "cyclicSlip"):
        return "cyclic"
    if mesh_type == "wedge":
        return "wedge"
    if mesh_type in ("processor", "processorCyclic"):
        return "constraint"
    if "inlet" in n or "inflow" in n or n.startswith("in") and len(n) <= 4:
        return "velocity-inlet"
    if "outlet" in n or "outflow" in n or n.startswith("out") and len(n) <= 5:
        return "pressure-outlet"
    if "sym" in n:
        return "symmetry"
    return "wall"
