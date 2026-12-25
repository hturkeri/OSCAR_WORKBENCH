"""Generate a Z,c,enthalpy-defect manifold from laminar premixed flames or diffusion flamelets."""
from dataclasses import dataclass, asdict
from pathlib import Path
import argparse
import csv
import json
import time
import numpy as np
from fgm_legacy import Config as BaseConfig, resample
from output_files import output_directory
from parallel_utils import JobQueue, completed_map, ordered_map, worker_count
from equilibrium_report import compare_temperatures, write_report


STRAINED = 'strained-premixed'   # MiChem flame solver (laminar_flame.py), total enthalpy conserved exactly
DIFFUSION = 'diffusion'          # MiChem diffusion flamelets (diffusion_flamelet.py): steady + extinguishing
FLAME_TYPES = ('free', 'counterflow-premixed', STRAINED, DIFFUSION)
# Diffusion flamelets (see diffusion_manifold).
DIFFUSION_SNAPSHOT_K = 40.       # largest temperature change between two neighbouring flamelet states
DIFFUSION_TIME_FACTOR = 10.      # time limit of the whole flamelet family, in units of flame_timeout


@dataclass
class Config:
    mechanism: str = 'gri30.yaml'
    fuel: str = 'CH4:1'
    oxidizer: str = 'O2:1,N2:3.76'
    fuel_temperature: float = 300.0
    oxidizer_temperature: float = 300.0
    pressure: float = 101325.0
    z_count: int = 32
    z_cluster_power: float = 3.0
    flame_timeout: float = 600.0
    c_count: int = 101
    width: float = 0.04
    progress: str = 'CO:1,CO2:1'
    slope: float = 0.06
    curve: float = 0.12
    defect_number: int = 11
    minimum_temperature: float = 0.0
    temperature_rise: float = 500.0
    flame_type: str = 'counterflow-premixed'
    counterflow_k: float = 500.0
    diffusion_chi_min: float = 0.01
    heat_loss_source: bool = False
    max_cpu: int = 10

    def validate(self):
        worker_count(self.max_cpu, 1)
        if self.flame_type not in FLAME_TYPES:
            raise ValueError('flame_type must be one of: '+', '.join(FLAME_TYPES))
        if not np.isfinite(self.counterflow_k) or self.counterflow_k <= 0:
            raise ValueError('counterflow_k must be finite and positive [1/s]')
        if not np.isfinite(self.diffusion_chi_min) or self.diffusion_chi_min <= 0:
            raise ValueError('diffusion_chi_min must be finite and positive [1/s]')
        if not isinstance(self.heat_loss_source, bool):
            raise ValueError('heat_loss_source must be true or false')
        if self.heat_loss_source and self.flame_type != STRAINED:
            raise ValueError(f'heat_loss_source needs flame_type {STRAINED}')
        if self.heat_loss_source and isinstance(self.defect_number, int) and self.defect_number < 8:
            raise ValueError('heat_loss_source needs defect_number >= 8 to resolve extinction on the eta axis')
        legacy = {k: v for k, v in asdict(self).items() if k in BaseConfig.__dataclass_fields__}
        BaseConfig(**legacy).validate()
        if isinstance(self.z_count, bool) or not isinstance(self.z_count,int) or self.z_count < 3:
            raise ValueError('z_count must be an integer >= 3, including Z=0, Zst and Z=1')
        if not np.isfinite(self.z_cluster_power) or not 1 <= self.z_cluster_power <= 6:
            raise ValueError('z_cluster_power must be in [1,6]')
        if not np.isfinite(self.flame_timeout) or self.flame_timeout <= 0:
            raise ValueError('flame_timeout must be finite and positive [s]')
        for key in ('fuel_temperature', 'oxidizer_temperature'):
            if not np.isfinite(getattr(self, key)) or not 200 <= getattr(self, key) <= 2500:
                raise ValueError(f'{key} must be in 200..2500 K')
        if isinstance(self.defect_number, bool) or not isinstance(self.defect_number, int) or self.defect_number < 3:
            raise ValueError('defect_number must be an integer >= 3 (including -1, 0 and 1)')
        if not np.isfinite(self.temperature_rise) or self.temperature_rise <= 0:
            raise ValueError('temperature_rise must be finite and positive [K]')
        if not np.isfinite(self.minimum_temperature) or (self.minimum_temperature != 0 and
                not 200 <= self.minimum_temperature <= min(self.fuel_temperature, self.oxidizer_temperature)):
            raise ValueError('minimum_temperature: 0=auto, otherwise 200..min(Tfuel,Toxidizer) K')

    @property
    def resolved_minimum_temperature(self):
        return self.minimum_temperature or min(self.fuel_temperature, self.oxidizer_temperature)

    @classmethod
    def from_dict(cls, values):
        values = dict(values)
        if any(key in values for key in ('phi_min','phi_max','phi_count')):
            raise ValueError('Phi-grid config is obsolete. Replace phi_min/phi_max/phi_count with z_count (>=3). Z now covers [0,1].')
        if 'enthalpy_defects' in values:
            raise ValueError('Old J/kg enthalpy_defects config: replace with defect_number (integer >=3). New eta spans [-1,1].')
        if 'temperature' in values:
            old = values.pop('temperature')
            values.setdefault('fuel_temperature', old)
            values.setdefault('oxidizer_temperature', old)
        return cls(**values)


def stream_enthalpies(gas, config):
    gas.TPX = config.fuel_temperature, config.pressure, config.fuel
    hf = gas.enthalpy_mass
    gas.TPX = config.oxidizer_temperature, config.pressure, config.oxidizer
    return hf, gas.enthalpy_mass


def set_inlet(gas, config, z, defect, hf, ho):
    """Adiabatic mass/enthalpy mixing; compositions in config are mole ratios."""
    gas.set_mixture_fraction(float(z), config.fuel, config.oxidizer)
    target = z * hf + (1-z) * ho - defect
    set_conserved_enthalpy(gas, target, config.pressure)
    return target


def set_conserved_enthalpy(gas, target, pressure):
    gas.HP = target, pressure
    tolerance = max(1e-6, abs(target)*1e-11)
    for _ in range(8):
        residual = gas.enthalpy_mass-target
        if abs(residual) <= tolerance:
            return
        gas.TP = gas.T-residual/gas.cp_mass, pressure
    raise ValueError('HP projection did not converge to requested enthalpy tolerance')


def correct_table_enthalpy(gas, table, target, pressure, weights, span):
    """Fixed-Y HP projection at final c nodes; recompute thermochemistry/transport.

    Total thermochemical enthalpy includes formation enthalpy, excludes u^2/2
    as in the low-Mach FreeFlame energy model. This is a tabulation correction,
    not a new converged flame solution.
    """
    original_t = table[:, 0].copy()
    for row in table:
        gas.TPY = row[0], pressure, row[11:]
        set_conserved_enthalpy(gas, target, pressure)
        source = sum(w * gas.molecular_weights[i] * gas.net_production_rates[i] for i, w in weights.items())
        row[:8] = [gas.T, gas.density, gas.cp_mass, gas.viscosity, gas.thermal_conductivity,
                   source/span, source, gas.enthalpy_mass]
        row[11:] = gas.Y
        row[8] = sum(w * gas.Y[i] for i, w in weights.items())
    return float(np.max(abs(table[:, 0]-original_t)))


def defect_grid(count):
    """Exactly count nodes, always including -1, 0, 1; even counts favor gain."""
    left = (count-1)//2
    return np.r_[np.linspace(-1.,0.,left+1), np.linspace(0.,1.,count-left)[1:]]


HEAT_LOSS_FINE_ETA = -0.6      # below this heat loss every flame of practice is out
HEAT_LOSS_STEP = 0.05          # largest eta step from one flame to the next
HEAT_LOSS_TIME_STEPS = 30      # pseudo-time steps before a flame counts as extinguished
HEAT_LOSS_EXTINCT = 0.01       # ... or its peak source, as a share of the adiabatic one


def heat_loss_grid(count):
    """Eta axis for heat_loss_source: -1, then count-3 even steps from -0.6 to 0, then 0.5 and 1.

    The source falls to nothing between eta = 0 and about -0.4, which the even
    spacing of defect_grid does not resolve.
    """
    return np.r_[-1., np.linspace(HEAT_LOSS_FINE_ETA, 0., count-3), .5, 1.]


def heat_loss_sources(config, gas, weights, flame, inlet_t, inlet_y, eta, adiabatic, log):
    """omega_C(c, eta) for eta <= 0 from flames that lose heat. Returns (len(c), n) and a summary.

    `adiabatic` is omega_C at the c nodes of the adiabatic flame `flame`. Each step
    solves the same strained flame with more heat loss (laminar_flame.py, heat_loss = -eta),
    starting from the previous one. Beyond extinction the source is zero.
    """
    from laminar_flame import StrainedPremixedFlame, FlameSolveError
    levels = [float(e) for e in eta if e < 0.][::-1]
    c_count, peak = len(adiabatic), float(np.max(adiabatic))
    sources = {e: np.zeros(c_count) for e in levels}
    info = dict(extinction_eta=None, extinction='', flames=0)
    profile, at = flame, 0.
    cold = config.resolved_minimum_temperature
    for level in levels:
        start = at
        steps = max(1, int(np.ceil((start-level)/HEAT_LOSS_STEP-1e-9)))
        for step in range(1, steps+1):
            at = start+(level-start)*step/steps
            gas.TPY = inlet_t, config.pressure, inlet_y
            reason = ''
            try:
                profile = StrainedPremixedFlame(gas, config.counterflow_k, rtol=STRAINED_TOLERANCES[0],
                    slope=max(config.slope, .1), curve=max(config.curve, .2), timeout=config.flame_timeout,
                    initial=profile, max_time_steps=HEAT_LOSS_TIME_STEPS,
                    heat_loss=-at, cold_temperature=min(cold, inlet_t)).solve()
                info['flames'] += 1
                C = sum(w*profile.Y[:, i] for i, w in weights.items())
                raw = sum(w*gas.molecular_weights[i]*profile.net_production_rates[:, i] for i, w in weights.items())
                source = resample(C, raw[:, None], c_count)[1][:, 0]
                if source.max() < HEAT_LOSS_EXTINCT*peak:
                    reason = 'source below %g of the adiabatic flame' % HEAT_LOSS_EXTINCT
            except (FlameSolveError, TimeoutError, ValueError) as exc:
                reason = f'no burning flame: {exc}'
            if reason:
                break
        if reason:
            info.update(extinction_eta=at, extinction=reason)
            break
        # A flame that loses heat is never given a faster source than the adiabatic one.
        sources[level] = np.minimum(source, adiabatic)
    gas.TPY = inlet_t, config.pressure, inlet_y
    log(f"  Heat loss: {info['flames']} flames, " + (f"out at eta={info['extinction_eta']:.3f} "
        f"({info['extinction']})" if reason else f'still burning at eta={at:.3f}'))
    return np.column_stack([sources[float(e)] for e in eta if e < 0.]), info


def heat_loss_slices(gas, adiabatic, h_ad, pressure, weights, span, eta, t_min, frozen=False,
                     temperature_rise=500.):
    """Fixed Y and adiabatic chemistry source; only thermo/transport vary with eta."""
    h_min = np.empty(len(adiabatic))
    h_max = np.empty(len(adiabatic))
    t_max = float(adiabatic[:,0].max()) + temperature_rise
    for j, row in enumerate(adiabatic):
        gas.TPY = t_min, pressure, row[11:]
        h_min[j] = gas.enthalpy_mass
        gas.TP = t_max, pressure
        h_max[j] = gas.enthalpy_mass
    if np.any(h_min > h_ad + 1e-3):
        raise ValueError('Minimum temperature exceeds the adiabatic temperature at a table node')
    h_min = np.minimum(h_min, h_ad)
    if np.any(h_max <= h_ad):
        raise ValueError('Heat-gain maximum enthalpy must exceed adiabatic enthalpy')
    result = np.empty((len(adiabatic),len(eta),adiabatic.shape[1]+3))
    for ih, level in enumerate(eta):
        target = h_ad + level*((h_ad-h_min) if level <= 0 else (h_max-h_ad))
        table = adiabatic.copy()
        for j in range(len(table)):
            correct_table_enthalpy(gas,table[j:j+1],target[j],pressure,weights,span)
        # Heat transfer changes thermo/transport only, not the prescribed
        # volumetric progress sources (physical C and normalized c).
        table[:,5:7] = adiabatic[:,5:7]
        # Prescribed endpoint closure for physical C and normalized c.
        table[[0,-1],5:7] = 0.
        if frozen:
            table[:,5:7] = 0.
        if np.max(abs(table[:,7]-target)) > max(1e-3,abs(h_ad)*1e-8):
            raise ValueError('Heat-loss enthalpy projection failed')
        result[:,ih,:-3] = table
        result[:,ih,-3] = h_ad
        result[:,ih,-2] = h_min
        result[:,ih,-1] = h_max
    return result


def clustered_z_grid(count, z_st, power=3.):
    """Exact size; endpoints and stoichiometry included; density peaks at Zst."""
    if isinstance(count,bool) or not isinstance(count,int) or count<3:
        raise ValueError('Z grid count must be an integer >=3')
    if not np.isfinite([z_st,power]).all() or not 0<z_st<1 or not 1<=power<=6:
        raise ValueError('Invalid Zst or clustering power')
    left=(count-1)//2
    right=count-1-left
    lean=z_st*(1-np.linspace(1.,0.,left+1)**power)
    rich=z_st+(1-z_st)*np.linspace(0.,1.,right+1)**power
    z=np.r_[lean,rich[1:]]
    if np.any(np.diff(z)<=0):
        raise ValueError('Z mesh has numerically duplicate nodes; reduce count or power')
    return z


def interpolate_enthalpy_slice(gas, low, high, fraction, pressure, weights):
    """Mix Y and h at fixed (c,eta); recover T, rho and transport by HP.

    Volumetric omega_C is interpolated as a closure, then renormalized using
    interpolated C_b-C_u. No new reacting flame is claimed here.
    """
    if not 0<=fraction<=1 or low.shape!=high.shape:
        raise ValueError('Invalid interpolation bracket')
    result=(1-fraction)*low+fraction*high
    for index in np.ndindex(result.shape[:-1]):
        row=result[index]
        gas.TPY=row[0],pressure,row[11:-3]
        set_conserved_enthalpy(gas,row[7],pressure)
        row[:5]=[gas.T,gas.density,gas.cp_mass,gas.viscosity,gas.thermal_conductivity]
        row[7]=gas.enthalpy_mass
        row[11:-3]=gas.Y
        row[8]=sum(w*gas.Y[i] for i,w in weights.items())
        span=row[10]-row[9]
        row[5]=row[6]/span if span>1e-12 else 0.
    return result


class FlameAttemptRejected(RuntimeError):
    pass


def counterflow_mass_fluxes(k, width, rho_u, rho_b):
    """User's original two-inlet prescription; fluxes in kg/m2/s."""
    k_b = .5*k*np.sqrt(rho_u/rho_b)
    return k*width*rho_u/2, k_b*width*rho_b/2


def solve_reference_flame(config, gas, weights, z, target_h, c, eta, out, iz, log, restart=None):
    import cantera as ct
    tu=gas.T
    phi=float(gas.equivalence_ratio(config.fuel,config.oxidizer))
    eq=ct.Solution(config.mechanism)
    eq.TPY=tu,config.pressure,gas.Y
    eq.equilibrate('HP',rtol=1e-10,max_steps=2000)
    counterflow=config.flame_type=='counterflow-premixed'
    inlet_y=gas.Y.copy()
    if counterflow:
        mdot_u,mdot_b=counterflow_mass_fluxes(config.counterflow_k,config.width,gas.density,eq.density)
        flame=ct.CounterflowPremixedFlame(gas,width=config.width)
        flame.reactants.T=tu
        flame.reactants.Y=inlet_y
        flame.products.T=eq.T
        flame.products.Y=eq.Y
        flame.reactants.mdot=mdot_u
        flame.products.mdot=mdot_b
        flame.set_initial_guess(equilibrate=False)
    else:
        flame=ct.FreeFlame(gas,width=config.width)
    flame.transport_model='unity-Lewis-number'
    if counterflow:
        if restart is not None:
            flame.set_initial_guess(data=str(restart),group='flame')
    flame.set_refine_criteria(ratio=3,slope=config.slope,curve=config.curve)
    started=time.monotonic()
    def interrupt(_):
        if time.monotonic()-started>config.flame_timeout:
            raise TimeoutError(f'Flame solve exceeded {config.flame_timeout:g} s')
        return 0.
    flame.set_interrupt(interrupt)
    flame.solve(loglevel=0,auto=True)
    flame.set_interrupt(lambda _:0.)
    if not np.isfinite(flame.T).all() or (not counterflow and flame.T.max()-tu<200):
        raise FlameAttemptRejected('Temperature rise <200 K or nonfinite solution; numerical acceptance criterion only')
    progress=sum(w*flame.Y[i] for i,w in weights.items())
    source=sum(w*gas.molecular_weights[i]*flame.net_production_rates[i] for i,w in weights.items())
    raw=np.column_stack([flame.T,flame.density,flame.cp_mass,flame.viscosity,
        flame.thermal_conductivity,source,source,flame.enthalpy_mass,progress,
        np.full(len(progress),progress[0]),np.full(len(progress),progress[-1]),flame.Y.T])
    degenerate=counterflow and np.ptp(progress)<=1e-8
    if degenerate:
        # c is undefined for a nonreacting stream; repeat its state, without
        # manufacturing a progress source by division by a tiny span.
        if z not in (0.,1.) and np.max(np.abs(flame.Y-inlet_y[:,None]))>1e-6:
            raise FlameAttemptRejected('Degenerate progress but nonconstant composition; choose different progress species')
        table=np.tile(raw[0],(len(c),1))
        if z in (0.,1.):
            table[:,11:]=inlet_y
            table[:,8:11]=sum(w*inlet_y[i] for i,w in weights.items())
        span=1.
    else:
        try:
            _,table,span=resample(progress,raw,len(c))
        except ValueError as exc:
            raise FlameAttemptRejected(str(exc)) from exc
    correction=correct_table_enthalpy(gas,table,target_h,config.pressure,weights,span)
    error=float(np.max(abs(table[:,7]-target_h)))
    if error>max(1e-3,abs(target_h)*1e-8):
        raise FlameAttemptRejected(f'Enthalpy correction failed: {error:g} J/kg')
    values=heat_loss_slices(gas,table,target_h,config.pressure,weights,span,eta,
        config.resolved_minimum_temperature,frozen=degenerate,temperature_rise=config.temperature_rise)
    summary=dict(Z=float(z),phi=phi,reference_eta=0.,inlet_T_K=float(tu),
        flame_type=config.flame_type,inlet_velocity_m_s=float(flame.velocity[0]),
        Tmax_K=float(table[:,0].max()),
        raw_Tmax_K=float(flame.T.max()),grid_points=len(flame.grid),inlet_h_J_kg=float(target_h),
        max_temperature_correction_K=correction,corrected_max_h_error_J_kg=error,
        relative_h_drift=float(np.max(abs(flame.enthalpy_mass-target_h)))/max(abs(target_h),1e5),
        progress_unburned=float(progress[0]),progress_burned=float(progress[-1]))
    if counterflow:
        summary.update(counterflow_K_s_inv=config.counterflow_k,
            mdot_reactants_kg_m2_s=float(mdot_u),mdot_products_kg_m2_s=float(mdot_b),
            progress_degenerate=bool(degenerate),
            max_species_change_from_fresh=float(np.max(np.abs(flame.Y-inlet_y[:,None]))),
            product_boundary_temperature_error_K=float(flame.products.T-eq.T),
            product_boundary_species_error=float(np.max(np.abs(flame.products.Y-eq.Y))),
            reactant_boundary_species_error=float(np.max(np.abs(flame.reactants.Y-inlet_y))),
            equilibrium_check='Imposed product inlet boundary, not independent flame equilibrium verification')
    else:
        summary['flame_speed_m_s']=float(flame.velocity[0])
    summary.update(compare_temperatures(eq.T,flame.T[-1],table[-1,0]))
    log(f"  Solved phi={phi:.5g}; equilibrium delta T raw={summary['delta_T_raw_K']:+.4f} K, corrected={summary['delta_T_corrected_K']:+.4f} K")
    if not np.isfinite(phi):
        summary['phi']=None  # Pure fuel has undefined/infinite equivalence ratio.
    flame.save(str(out/f'flame_z{iz:03d}_adiabatic.yaml'),name='flame',overwrite=True)
    return values,summary


STRAINED_SPEED_GUESSES = (0.4, 0.1, 1.5, 0.03)   # m/s, starting profiles tried in turn
STRAINED_TOLERANCES = (1e-5, 1e-4)               # Newton relative tolerance, second pass looser
# Starting profiles (see strained_start_plan). None of these changes what a flame
# converges to; they only decide where its iteration starts.
STRAINED_WARM_DZ = 0.1            # neighbour used as starting profile up to |dZ| = this share of Zst
STRAINED_CHAIN_LENGTH = 8         # flames in a row started from their neighbour before a cold start
STRAINED_WARM_TIME_STEPS = 100    # pseudo-time steps granted to a start from the neighbour
# Second solve from another start (see _strained_results).
STRAINED_SELF_HEATING_K = 0.5     # fresh gas warming on its own ahead of the flame: check the branch
STRAINED_BRANCH_TOLERANCE = 0.03  # relative flame speed difference that counts as another solution
STRAINED_BRANCH_FLOOR = 0.02      # plus this share of sqrt(alpha_u K), the speed scale of a non-flame


def strained_start_plan(z, z_st):
    """Where each interior flame starts: {index: index of its starting neighbour, or None (cold)}.

    The flame nearest stoichiometry starts cold. Going outwards on each side, a
    flame starts from its neighbour on the stoichiometric side while the Z step
    is small (STRAINED_WARM_DZ); every STRAINED_CHAIN_LENGTH-th flame, and every
    flame behind a large step, starts cold. The plan depends on the Z mesh only,
    not on the number of CPUs, so a table does not change with max_cpu.
    """
    interior = range(1, len(z)-1)
    centre = min(interior, key=lambda i: abs(z[i]-z_st))
    plan = {centre: None}
    for step in (-1, 1):
        run = 0
        i = centre+step
        while 0 < i < len(z)-1:
            run += 1
            if abs(z[i]-z[i-step]) <= STRAINED_WARM_DZ*z_st and run % STRAINED_CHAIN_LENGTH:
                plan[i] = i-step
            else:
                plan[i] = None
                run = 0
            i += step
    return plan


def strained_solutions_differ(speed, other, diffusion_speed):
    """Two converged flames of one mixture count as different solutions (reference flame speeds)."""
    return abs(speed-other) > (STRAINED_BRANCH_TOLERANCE*max(abs(speed), abs(other))
                               + STRAINED_BRANCH_FLOOR*diffusion_speed)


def solve_strained_flame(config, gas, weights, z, target_h, c, eta, out, iz, log, start=None):
    """Flame from laminar_flame.py: h = h_inlet is part of the equations, not a correction.

    Every numerical setting is tried before the flame is given up. Nothing in
    the answer is taken from neighbouring Z: a neighbouring flame may serve as
    the starting profile of the iteration (`start`), and the flame is then
    converged on its own equations to the same tolerance as from a cold start.
    If that start does not converge the cold starts follow.
    """
    from laminar_flame import StrainedPremixedFlame, FlameSolveError
    start = start or {}
    tu, inlet_y = gas.T, gas.Y.copy()
    phi = float(gas.equivalence_ratio(config.fuel, config.oxidizer))
    diffusion_speed = float(np.sqrt(gas.thermal_conductivity/(gas.cp_mass*gas.density)*config.counterflow_k))
    # Flames already fill the cores when there are at least as many flames as cores;
    # only spare cores go to the per-flame workers (Jacobian columns, properties).
    inner = max(1, worker_count(config.max_cpu, 10**9)//max(1, config.z_count-2))
    options = dict(slope=config.slope, curve=config.curve, workers=inner, timeout=config.flame_timeout)
    flame = None
    used = dict(start='cold', start_Z=None, speed_guess_m_s=None, warm_start_failed=False)
    if start.get('source') is not None:
        try:
            with np.load(start['source']) as data:
                profile = {key: data[key] for key in ('grid', 'mass_flux', 'U', 'T', 'Y')}
            flame = StrainedPremixedFlame(gas, config.counterflow_k, rtol=STRAINED_TOLERANCES[0], initial=profile,
                max_time_steps=STRAINED_WARM_TIME_STEPS, **options).solve()
            used.update(start='neighbour', start_Z=float(start['source_Z']), rtol=STRAINED_TOLERANCES[0])
        except (FlameSolveError, TimeoutError, OSError, KeyError, ValueError) as exc:
            used['warm_start_failed'] = True
            log(f"  Not converged from the flame at Z={start['source_Z']:.8g} as starting profile: {exc}; cold start follows")
    for rtol in STRAINED_TOLERANCES:
        if flame is not None:
            break
        for guess in start.get('guesses', STRAINED_SPEED_GUESSES):
            gas.TPY = tu, config.pressure, inlet_y
            try:
                flame = StrainedPremixedFlame(gas, config.counterflow_k, rtol=rtol, flame_speed_guess=guess,
                    **options).solve()
            except (FlameSolveError, TimeoutError) as exc:
                log(f'  Not converged with speed guess {guess:g} m/s, rtol {rtol:g}: {exc}')
                continue
            used.update(speed_guess_m_s=guess, rtol=rtol)
            break
    if flame is None:
        raise FlameAttemptRejected('MiChem: flame did not converge with any numerical setting')
    stats = flame.stats
    progress = sum(w*flame.Y[:, i] for i, w in weights.items())
    source = sum(w*gas.molecular_weights[i]*flame.net_production_rates[:, i] for i, w in weights.items())
    raw = np.column_stack([flame.T, flame.density, flame.cp_mass, flame.viscosity,
        flame.thermal_conductivity, source, source, flame.enthalpy_mass, progress,
        np.full(len(progress), progress[0]), np.full(len(progress), progress[-1]), flame.Y])
    raw[:, 11:] /= raw[:, 11:].sum(axis=1, keepdims=True)
    degenerate = np.ptp(progress) <= 1e-8
    if degenerate:
        table = np.tile(raw[0], (len(c), 1))
        span = 1.
    else:
        try:
            _, table, span = resample(progress, raw, len(c))
        except ValueError as exc:
            raise FlameAttemptRejected(str(exc)) from exc
    # Recomputes properties and sources at the c nodes; h already equals target_h
    # on the flame grid, so the temperature change here is interpolation error only.
    correction = correct_table_enthalpy(gas, table, target_h, config.pressure, weights, span)
    error = float(np.max(abs(table[:, 7]-target_h)))
    if error > max(1e-3, abs(target_h)*1e-8):
        raise FlameAttemptRejected(f'Enthalpy projection failed: {error:g} J/kg')
    values = heat_loss_slices(gas, table, target_h, config.pressure, weights, span, eta,
        config.resolved_minimum_temperature, frozen=degenerate, temperature_rise=config.temperature_rise)
    heat_loss = {}
    if config.heat_loss_source and not degenerate:
        lossy, heat_loss = heat_loss_sources(config, gas, weights, flame, tu, inlet_y, eta, table[:, 6], log)
        lossy[[0, -1]] = 0.
        n = lossy.shape[1]
        values[:, :n, 6] = lossy
        values[:, :n, 5] = lossy/span
    summary = dict(Z=float(z), phi=phi if np.isfinite(phi) else None, reference_eta=0., inlet_T_K=float(tu),
        flame_type=config.flame_type, flame_solver='MiChem (laminar_flame.StrainedPremixedFlame)',
        inlet_velocity_m_s=float(flame.velocity[0]), Tmax_K=float(table[:, 0].max()),
        raw_Tmax_K=float(flame.T.max()), grid_points=len(flame.grid), inlet_h_J_kg=float(target_h),
        max_temperature_correction_K=correction, corrected_max_h_error_J_kg=error,
        relative_h_drift=stats['max_relative_enthalpy_error'],
        flame_h_error_J_kg=stats['max_enthalpy_error_J_kg'],
        progress_unburned=float(progress[0]), progress_burned=float(progress[-1]),
        strain_rate_s_inv=config.counterflow_k,
        consumption_speed_m_s=stats['consumption_speed_m_s'],
        reference_flame_speed_m_s=stats['reference_flame_speed_m_s'],
        flame_domain_m=stats['domain_m'], solve_seconds=stats['seconds'],
        newton_steps=stats['newton_steps'], pseudo_time_steps=stats['time_steps'],
        progress_degenerate=bool(degenerate), convection=stats['convection'],
        inlet_peclet=stats['inlet_peclet'], approach_length_m=stats['approach_length_m'],
        fresh_gas_self_heating_K=stats['fresh_gas_self_heating_K'],
        strain_diffusion_speed_m_s=diffusion_speed, **used, branch_check=None, multi_solution=False)
    if heat_loss:
        summary['heat_loss'] = heat_loss
    summary.update(compare_temperatures(flame.equilibrium_T, flame.T[-1], table[-1, 0]))
    origin = (f"started from Z={used['start_Z']:.8g}" if used['start'] == 'neighbour'
              else f"cold start, speed guess {used['speed_guess_m_s']:g} m/s")
    log(f"  MiChem solved phi={phi:.5g} ({origin}): {len(flame.grid)} points, {stats['seconds']:.1f} s, "
        f"S_ref = {stats['reference_flame_speed_m_s']:.5g} m/s, inlet {stats['approach_length_m']*1e3:.4g} mm "
        f"(Pe {stats['inlet_peclet'][0]:.2f}) upstream, "
        f"max |h-h_in|/|h_in| on flame grid = {stats['max_relative_enthalpy_error']:.2e}")
    np.savez_compressed(out/f"flame_z{iz:03d}_adiabatic{start.get('tag', '')}.npz", grid=flame.grid, T=flame.T, Y=flame.Y,
        mass_flux=flame.mass_flux, U=flame.U, density=flame.density, enthalpy_mass=flame.enthalpy_mass,
        net_production_rates=flame.net_production_rates, species=np.array(gas.species_names))
    return values, summary


def _flame_job(job, start=None):
    import cantera as ct
    config, iz, zi, weights, hf, ho, c, defects, out = job
    gas = ct.Solution(config.mechanism)
    gas.transport_model = 'unity-Lewis-number'
    target_h = set_inlet(gas, config, zi, 0., hf, ho)
    messages = [f'Z={zi:.8g}, Tu={gas.T:.3f} K']
    started = time.monotonic()
    try:
        if config.flame_type == STRAINED:
            values, summary = solve_strained_flame(config, gas, weights, zi,
                target_h, c, defects, out, iz, messages.append, start)
        else:
            values, summary = solve_reference_flame(config, gas, weights, zi,
                target_h, c, defects, out, iz, messages.append)
        reason = ''
    except (ct.CanteraError, TimeoutError, FlameAttemptRejected) as exc:
        values, summary = None, None
        reason = f'{type(exc).__name__}: {str(exc).strip()}'
        messages.append(f'  Failed: {reason[-500:]}')
    return iz, values, summary, reason, time.monotonic()-started, messages


def _strained_job(task):
    role, job, start = task
    return role, _flame_job(job, start)


def _strained_results(jobs, z, z_st, out, workers):
    """Solve the MiChem flames in the order of strained_start_plan; yield one result per flame.

    A flame whose fresh gas warms on its own ahead of the flame (low-temperature
    chemistry; STRAINED_SELF_HEATING_K) is solved a second time from another
    start, because that is the kind of flame whose solution was seen to depend
    on the start (before the inlets were placed exactly; see laminar_flame.py):
      started from its neighbour -> also from a cold start;
      started cold               -> also from its neighbour on the stoichiometric
                                    side when that is within STRAINED_WARM_DZ,
                                    otherwise from the remaining speed guesses.
    If the two flame speeds differ (strained_solutions_differ) the flame is
    recorded as multi_solution. Accepted is then the solution continued from
    the stoichiometric side, i.e. from mixtures that burn on their own; when no
    such neighbour exists, the cold start with the first speed guess that
    converges in the order of STRAINED_SPEED_GUESSES. Other flames are solved once.
    """
    plan = strained_start_plan(z, z_st)
    centre = min(plan, key=lambda i: abs(z[i]-z_st))
    queue = JobQueue()
    released, held, deferred = {}, {}, {}

    def name(i, tag=''):
        return out/f'flame_z{i:03d}_adiabatic{tag}.npz'

    def submit(i, role, source, **more):
        usable = source is not None and released.get(source)
        queue.add((role, jobs[i], dict(source=name(source) if usable else None,
                                       source_Z=float(z[source]) if usable else None, **more)))

    def release(i, solved):
        released[i] = solved
        for child, parent in plan.items():
            if parent == i:
                submit(child, 'flame', i)
        if i in deferred:
            submit(deferred.pop(i), 'check', i, tag='.check', guesses=())

    for i in sorted((i for i, parent in plan.items() if parent is None), key=lambda i: abs(z[i]-z_st)):
        submit(i, 'flame', None)
    for role, result in completed_map(_strained_job, queue, workers):
        iz, values, summary, reason, seconds, messages = result
        if role == 'flame':
            if values is None or summary['fresh_gas_self_heating_K'] <= STRAINED_SELF_HEATING_K:
                release(iz, values is not None)
                yield result
                continue
            neighbour = iz+(1 if iz < centre else -1)
            continued = (summary['start'] == 'cold' and iz != centre and not summary['warm_start_failed']
                         and released.get(neighbour, True) and abs(z[neighbour]-z[iz]) <= STRAINED_WARM_DZ*z_st)
            rest = () if summary['start'] != 'cold' else STRAINED_SPEED_GUESSES[
                STRAINED_SPEED_GUESSES.index(summary['speed_guess_m_s'])+1:]
            if summary['start'] == 'cold' and not continued and not rest:
                release(iz, True)
                yield result
                continue
            held[iz] = result
            messages.append(f"  Fresh gas warms by {summary['fresh_gas_self_heating_K']:.2f} K on its own ahead of the "
                            'flame: solving again from another start')
            if summary['start'] == 'neighbour':
                release(iz, True)
                submit(iz, 'check', None, tag='.check')
            elif continued:
                # children wait: the continued solution may replace this one
                if neighbour in released:
                    submit(iz, 'check', neighbour, tag='.check', guesses=())
                else:
                    deferred[neighbour] = iz
            else:
                release(iz, True)
                submit(iz, 'check', None, tag='.check', guesses=rest)
            continue
        _, first_values, first, _, first_seconds, first_messages = held.pop(iz)
        messages = first_messages+['  Second solve:']+messages[1:]
        check = dict(status='not converged', start=None, start_Z=None, speed_guess_m_s=None,
                     reference_flame_speed_m_s=None, consumption_speed_m_s=None)
        accepted_values, accepted = first_values, first
        if values is not None:
            differ = strained_solutions_differ(first['reference_flame_speed_m_s'],
                summary['reference_flame_speed_m_s'], first['strain_diffusion_speed_m_s'])
            other = summary
            if differ and summary['start'] == 'neighbour':
                accepted_values, accepted, other = values, summary, first
                name(iz, '.check').replace(name(iz))
            check = dict(status='different' if differ else 'same',
                         **{key: other[key] for key in ('start', 'start_Z', 'speed_guess_m_s',
                            'reference_flame_speed_m_s', 'consumption_speed_m_s')})
            accepted['multi_solution'] = bool(differ)
            messages.append(
                f"  Two starts: S_ref = {first['reference_flame_speed_m_s']:.5g} and "
                f"{summary['reference_flame_speed_m_s']:.5g} m/s: "+(
                    'MULTI-SOLUTION; accepted: '+('continued from the stoichiometric side'
                        if accepted['start'] == 'neighbour' else 'first cold start in the fixed order')
                    if differ else 'same solution'))
        else:
            messages.append('  Second solve did not converge; the first one stands')
        if name(iz, '.check').exists():
            name(iz, '.check').unlink()
        accepted['branch_check'] = check
        if iz not in released:
            release(iz, True)
        yield iz, accepted_values, accepted, '', first_seconds+seconds, messages


def diffusion_node(gas, config, weights, z, target_h, c, eta, Y_states, T_states):
    """Table of one Z node from the states of a diffusion flamelet family: (values, summary).

    Y_states, T_states: composition and temperature of every state at this Z,
    ordered from the lowest scalar dissipation rate (burnt) to the frozen mixture.
    C_b is the progress variable of the first state, C_u that of the mixture.
    States are kept while C falls from one to the next, so c identifies a state;
    between them composition is interpolated linearly in C. Temperature,
    properties and the progress source are then evaluated at h = h(Z) from that
    composition, exactly as for the premixed flames.
    """
    vector = np.zeros(gas.n_species)
    for i, w in weights.items():
        vector[i] = w
    C = Y_states@vector
    last = len(C)-1
    keep = [0]
    for j in range(1, last):
        if C[j] < C[keep[-1]]-1e-9:
            keep.append(j)
    while keep and C[keep[-1]] <= C[last]+1e-9:
        keep.pop()
    order = (keep+[last])[::-1]             # unburnt first
    progress = C[order]
    span = float(progress[-1]-progress[0])
    degenerate = len(order) < 2 or span <= 1e-8
    table = np.zeros((len(c), 11+gas.n_species))
    if degenerate:
        span = 1.
        table[:, 0] = T_states[last]
        table[:, 9:11] = C[last]
        table[:, 11:] = Y_states[last]
    else:
        at = progress[0]+c*span
        table[:, 0] = np.interp(at, progress, T_states[order])
        table[:, 9], table[:, 10] = progress[0], progress[-1]
        for k in range(gas.n_species):
            table[:, 11+k] = np.interp(at, progress, Y_states[order, k])
    interpolated_t = table[:, 0].copy()
    correct_table_enthalpy(gas, table, target_h, config.pressure, weights, span)
    error = float(np.max(abs(table[:, 7]-target_h)))
    if error > max(1e-3, abs(target_h)*1e-8):
        raise FlameAttemptRejected(f'Enthalpy projection failed: {error:g} J/kg')
    values = heat_loss_slices(gas, table, target_h, config.pressure, weights, span, eta,
        config.resolved_minimum_temperature, frozen=degenerate, temperature_rise=config.temperature_rise)
    gas.TPY = T_states[last], config.pressure, Y_states[last]
    phi = float(gas.equivalence_ratio(config.fuel, config.oxidizer))
    gas.equilibrate('HP')
    summary = dict(Z=float(z), phi=phi if np.isfinite(phi) else None, reference_eta=0.,
        inlet_T_K=float(T_states[last]), flame_type=config.flame_type,
        flame_solver='MiChem (diffusion_flamelet.DiffusionFlamelet)',
        Tmax_K=float(table[:, 0].max()), raw_Tmax_K=float(T_states.max()), inlet_h_J_kg=float(target_h),
        max_temperature_correction_K=float(np.max(abs(table[:, 0]-interpolated_t))),
        corrected_max_h_error_J_kg=error, relative_h_drift=0.,
        progress_unburned=float(C[last]), progress_burned=float(C[0]),
        states_available=len(C), states_used=len(order), progress_degenerate=bool(degenerate),
        min_progress_source_kg_m3_s=float(table[:, 6].min()), max_progress_source_kg_m3_s=float(table[:, 6].max()))
    summary.update(compare_temperatures(gas.T, T_states[0], table[-1, 0]))
    return values, summary


_DIFFUSION = None


def _diffusion_node_start(config, weights, hf, ho, c, defects, family_file):
    global _DIFFUSION
    import cantera as ct
    gas = ct.Solution(config.mechanism)
    gas.transport_model = 'unity-Lewis-number'
    with np.load(family_file) as data:
        family = {key: data[key] for key in ('Z', 'T', 'Y')}
    _DIFFUSION = (config, gas, weights, hf, ho, c, defects, family)


def _diffusion_node_job(job):
    iz, z = job
    config, gas, weights, hf, ho, c, defects, family = _DIFFUSION
    grid = family['Z']
    hi = int(np.clip(np.searchsorted(grid, z), 1, len(grid)-1))
    t = (z-grid[hi-1])/(grid[hi]-grid[hi-1])
    Y = (1-t)*family['Y'][:, hi-1]+t*family['Y'][:, hi]
    T = (1-t)*family['T'][:, hi-1]+t*family['T'][:, hi]
    started = time.monotonic()
    try:
        values, summary = diffusion_node(gas, config, weights, z, z*hf+(1-z)*ho, c, defects, Y, T)
        reason = ''
    except Exception as exc:        # CanteraError, FlameAttemptRejected, ValueError: reported per node
        values, summary = None, None
        reason = f'{type(exc).__name__}: {str(exc).strip()}'
    return iz, values, summary, reason, time.monotonic()-started


def diffusion_manifold(config, gas, weights, hf, ho, z, z_st, c, defects, data, attempts, out, log):
    """Fill data[1:-1] from one family of diffusion flamelets. Returns (summaries, metadata).

    The family (diffusion_flamelet.py) holds, on its own Z grid, the steady
    flamelets from diffusion_chi_min up to extinction, the states the flame
    passes through while it extinguishes, and the frozen mixture. Its states
    are interpolated linearly in Z onto the table nodes; diffusion_node turns
    them into the c axis of each node.
    """
    from diffusion_flamelet import DiffusionFlamelet, flamelet_grid
    from laminar_flame import FlameSolveError
    gas.TPX = config.fuel_temperature, config.pressure, config.fuel
    fuel_y = gas.Y.copy()
    gas.TPX = config.oxidizer_temperature, config.pressure, config.oxidizer
    oxidizer_y = gas.Y.copy()
    vector = np.zeros(gas.n_species)
    for i, w in weights.items():
        vector[i] = w
    grid = flamelet_grid(z_st)
    workers = worker_count(config.max_cpu, 10**9)
    log(f'Diffusion flamelets: {len(grid)} Z points, lowest chi_st = {config.diffusion_chi_min:g} 1/s, '
        f'CPU workers: {workers} (requested maximum: {config.max_cpu})')
    try:
        family = DiffusionFlamelet(gas, grid, fuel_y, hf, oxidizer_y, ho, config.pressure, z_st, progress=vector,
            workers=workers, timeout=DIFFUSION_TIME_FACTOR*config.flame_timeout, log=log).solve_family(
            chi_min=config.diffusion_chi_min, snapshot_dT=DIFFUSION_SNAPSHOT_K)
    except (FlameSolveError, TimeoutError) as exc:
        raise RuntimeError(f'MiChem diffusion flamelets: {exc}. No table written. Previous output preserved.') from exc
    stats = family.stats
    steady = [state for state in family.states if state.kind == 'steady']
    log(f"  {stats['steady_flamelets']} steady flamelets from chi_st = {stats['chi_first_s_inv']:.4g} 1/s, "
        f"{stats['states']} states in all, {stats['seconds']:.1f} s; "
        +(f"extinction at chi_st = {stats['chi_last_steady_s_inv']:.5g} 1/s" if stats['extinction']
          else f"no extinction up to chi_st = {stats['chi_last_steady_s_inv']:.5g} 1/s"))
    family_file = out/'diffusion_flamelets.npz'
    np.savez_compressed(family_file, Z=family.z, enthalpy=family.enthalpy, mixing_T=family.mixing_T,
        kind=np.array([state.kind for state in family.states]),
        chi_st=np.array([state.chi_st for state in family.states]),
        time=np.array([state.time for state in family.states]),
        T=np.array([state.T for state in family.states]), Y=np.array([state.Y for state in family.states]),
        species=np.array(gas.species_names))
    jobs = [(iz, float(z[iz])) for iz in range(1, len(z)-1)]
    summaries, failed = [], []
    node_workers = worker_count(config.max_cpu, len(jobs))
    for iz, values, summary, reason, seconds in ordered_map(_diffusion_node_job, jobs, node_workers,
            _diffusion_node_start, (config, weights, hf, ho, c, defects, str(family_file))):
        attempts[iz]['seconds'] = seconds
        if values is None:
            attempts[iz].update(status='failed', reason=reason)
            failed.append(f'{z[iz]:.6g} ({reason[-200:]})')
            continue
        data[iz] = values
        summaries.append(summary)
        attempts[iz].update(status='solved', start='diffusion flamelet family')
    if failed:
        raise RuntimeError('MiChem diffusion flamelets: table nodes not built at Z = '+'; '.join(failed)+
                           '. No table written. Previous output preserved.')
    log(f'Table nodes built from the flamelet states: {len(summaries)}')
    metadata = dict(
        flame_solver=('MiChem (diffusion_flamelet.DiffusionFlamelet): laminar diffusion flamelets in mixture-fraction '
                      'space, unity Lewis. dY/dt = chi(Z)/2 d2Y/dZ2 + W wdot/rho with chi(Z) = chi_st f(Z)/f(Z_st), '
                      'f = exp(-2 erfcinv(2Z)^2); h(Z) = (1-Z) h_oxidizer + Z h_fuel imposed at every point. '
                      'Steady flamelets from diffusion_chi_min upwards, each started from the previous one, with chi '
                      'steps cut until no temperature changes by more than '
                      f'{DIFFUSION_SNAPSHOT_K:g} K; at extinction the unsteady equations are integrated from the last '
                      'burning flamelet, at the chi just above it, until the flame is out; the frozen mixture closes '
                      'the family.'),
        acceptance=('Every steady flamelet is converged by Newton on the steady equations. The family must contain a '
                    'burning flamelet at diffusion_chi_min (temperature rise >= 200 K). Not experimental extinction limits.'),
        counterflow_mass_flux_definition='Not used: diffusion flamelets are solved in mixture-fraction space.',
        mesh=('Table: piecewise power clustering about Zst; z_count includes 0, Zst, 1. Flamelets: own Z grid, finest at '
              'Zst (diffusion_flamelet.flamelet_grid); states interpolated linearly in Z onto the table nodes.'),
        progress_definition=('C=sum(w_i Y_i); c=(C-C_u)/(C_b-C_u). C_u(Z): frozen mixture of the two streams. '
                             'C_b(Z): steady diffusion flamelet at diffusion_chi_min.'),
        enthalpy_correction=('Composition at the c nodes is interpolated linearly in C between flamelet states; T, rho, cp, '
                             'mu, lambda and the progress sources are evaluated from it at h(Z) (fixed-Y HP projection). '
                             'Heat loss/gain: piecewise enthalpy bounds, sources remain at the adiabatic reference. '
                             'Total thermochemical h includes formation, excludes kinetic energy.'),
        scope='Fixed-composition and fixed-volumetric-source heat-loss/gain extension of Le=1 adiabatic diffusion flamelets; not full nonadiabatic flamelet generation.',
        tail_closure=('Between burning and mixing: states of the unsteady extinguishing flamelet at the scalar dissipation '
                      'rate just above extinction (per Z ordered by falling C; states where C does not fall are skipped). '
                      'Without extinction the steady flamelets themselves run on until hardly anything reacts.'),
        source_definition=('Interior c: omega_C=sum(w_i MW_i wdot_i) at the tabulated state (chemistry only); '
                           'omega_c=omega_C/(C_b-C_u). Both volumetric sources are zero at c=0 and c=1 and held fixed '
                           'across heat loss/gain. Diffusion of C in mixture-fraction space is not part of the source.'),
        diffusion_flamelets=dict(statistics=stats, file=family_file.name,
            snapshot_dT_K=DIFFUSION_SNAPSHOT_K,
            steady=[dict(chi_st_s_inv=float(state.chi_st), Tmax_K=float(state.T.max())) for state in steady]))
    return summaries, metadata


def generate(config, output='output/fgm_v2', log=print, overwrite=False):
    config.validate()
    with output_directory(output, 'manifold', overwrite) as stage:
        _generate(config, stage, log)
    log(f'Completed: {Path(output).resolve()}')
    return Path(output)


def keep_mechanism_copy(mechanism, out):
    """Copy a file mechanism next to the manifold (same file name). The table steps that follow
    (PDF table, solver table preparation) need its species thermo; the stored path alone breaks
    when the case folder is rebuilt or moved and the original file is gone."""
    import shutil
    src = Path(str(mechanism))
    if not src.is_file():
        return None   # Cantera data-path name such as gri30.yaml
    dst = Path(out) / src.name
    if dst.resolve() != src.resolve():
        shutil.copy2(src, dst)
    return dst


def _generate(config, output, log):
    import cantera as ct
    config.validate()
    out = Path(output)
    out.mkdir(parents=True, exist_ok=True)
    if any(out.glob('manifold.*')) or (out / 'metadata.json').exists():
        raise FileExistsError('Choose a new output directory; existing library will not be overwritten')
    gas = ct.Solution(config.mechanism)
    keep_mechanism_copy(config.mechanism, out)
    gas.transport_model = 'unity-Lewis-number'
    hf, ho = stream_enthalpies(gas, config)
    weights = {}
    for term in config.progress.split(','):
        name, value = term.strip().split(':')
        i = gas.species_index(name)
        if i in weights:
            raise ValueError('Duplicate progress species')
        weights[i] = float(value)
    if not weights or not all(np.isfinite(w) and w >= 0 for w in weights.values()) or sum(weights.values()) <= 0:
        raise ValueError('Progress weights must be finite, nonnegative and nonzero')
    gas.TP = config.oxidizer_temperature, config.pressure
    gas.set_equivalence_ratio(1.,config.fuel,config.oxidizer)
    z_st = float(gas.mixture_fraction(config.fuel,config.oxidizer))
    z = clustered_z_grid(config.z_count,z_st,config.z_cluster_power)
    log(f'Z mesh: {len(z)} nodes including 0, Zst={z_st:.8g}, 1')
    c = np.linspace(0., 1., config.c_count)
    defects = heat_loss_grid(config.defect_number) if config.heat_loss_source else defect_grid(config.defect_number)
    columns = ['T_K', 'rho_kg_m3', 'cp_J_kg_K', 'mu_Pa_s', 'lambda_W_m_K',
               'omega_c_kg_m3_s', 'omega_C_kg_m3_s', 'h_J_kg', 'C', 'C_u', 'C_b']
    columns += ['Y_' + s for s in gas.species_names]
    columns += ['h_ad_J_kg', 'h_min_J_kg', 'h_max_J_kg']
    data = np.empty((len(z), len(c), len(defects), len(columns)))
    summaries = []
    attempts = [dict(index=i,Z=float(zi),status='pending',reason='',seconds=0.,retry_count=0,
                     left_Z=None,right_Z=None,start='',multi_solution=False) for i,zi in enumerate(z)]
    # The pure streams are boundary states, not candidates for a propagating flame.
    for iz in (0,len(z)-1):
        target_h=set_inlet(gas,config,z[iz],0.,hf,ho)
        C=sum(w*gas.Y[i] for i,w in weights.items())
        row=[gas.T,gas.density,gas.cp_mass,gas.viscosity,gas.thermal_conductivity,
             0.,0.,gas.enthalpy_mass,C,C,C,*gas.Y]
        table=np.tile(row,(len(c),1))
        data[iz]=heat_loss_slices(gas,table,target_h,config.pressure,weights,1.,
            defects,config.resolved_minimum_temperature,frozen=True,temperature_rise=config.temperature_rise)
        attempts[iz]['status']='pure_stream'
    successful=[]
    diffusion_metadata={}
    if config.flame_type == DIFFUSION:
        # One flamelet family serves every Z node; the per-Z flame loop below has nothing to do.
        summaries, diffusion_metadata = diffusion_manifold(config, gas, weights, hf, ho, z, z_st, c, defects,
                                                           data, attempts, out, log)
        successful=list(range(1,len(z)-1))
    candidates=(() if config.flame_type == DIFFUSION else
                range(len(z)) if config.flame_type=='counterflow-premixed' else range(1,len(z)-1))
    order=sorted(candidates,key=lambda i:abs(z[i]-z_st))
    workers = worker_count(config.max_cpu, len(order))
    if order:
        log(f'Laminar CPU workers: {workers} (requested maximum: {config.max_cpu})')
    jobs = [(config, iz, z[iz], weights, hf, ho, c, defects, out) for iz in order]
    if not jobs:
        results = ()
    elif config.flame_type == STRAINED:
        results = _strained_results({job[1]: job for job in jobs}, z, z_st, out, workers)
    else:
        results = ordered_map(_flame_job, jobs, workers)
    for trial, (iz, values, summary, reason, seconds, messages) in enumerate(results, 1):
        log(f'Finished attempt {trial}/{len(order)}: Z={z[iz]:.8g}')
        for message in messages:
            log(message)
        attempts[iz]['seconds'] = seconds
        if values is None:
            attempts[iz].update(status='pure_stream_fallback' if iz in (0,len(z)-1) else 'failed',
                                reason=reason)
        else:
            data[iz] = values
            successful.append(iz)
            summaries.append(summary)
            attempts[iz]['status'] = 'solved'
            if config.flame_type == STRAINED:
                attempts[iz].update(start='cold' if summary['start'] == 'cold' else f"Z={summary['start_Z']:.8g}",
                                    multi_solution=summary['multi_solution'])
    if config.flame_type=='counterflow-premixed' and successful:
        for iz in order:
            if attempts[iz]['status'] not in ('failed','pure_stream_fallback'):
                continue
            nearest=min(successful,key=lambda j:abs(z[j]-z[iz]))
            gas=ct.Solution(config.mechanism)
            gas.transport_model='unity-Lewis-number'
            target_h=set_inlet(gas,config,z[iz],0.,hf,ho)
            log(f'Retry Z={z[iz]:.8g} from converged Z={z[nearest]:.8g}')
            started=time.monotonic()
            attempts[iz]['retry_count']=1
            try:
                data[iz],summary=solve_reference_flame(config,gas,weights,z[iz],target_h,c,defects,out,iz,log,
                    restart=out/f'flame_z{nearest:03d}_adiabatic.yaml')
            except (ct.CanteraError,TimeoutError,FlameAttemptRejected) as exc:
                attempts[iz]['reason']+=f'; retry: {type(exc).__name__}: {str(exc).strip()}'
                log(f'  Retry failed: {str(exc).strip()[-500:]}')
            else:
                successful.append(iz)
                summaries.append(summary)
                attempts[iz]['status']='solved'
            attempts[iz]['seconds']+=time.monotonic()-started
    if config.flame_type == STRAINED:
        failed = [f'{z[i]:.6g}' for i in order if attempts[i]['status'] == 'failed']
        if failed:
            raise RuntimeError('MiChem: flames not converged at Z = '+', '.join(failed)+
                '. No table written: flames are never filled in from neighbouring Z. Previous output preserved.')
    if not successful:
        raise RuntimeError('No accepted flame at any Z; cannot interpolate a burning manifold. Previous output preserved. Check logs, mesh, timeout and chemistry.')
    # Pure streams and frozen states can seed retries and bound interpolation.
    # A burning manifold also needs a solved interior flame with progress.
    if config.flame_type == 'counterflow-premixed' and not any(
        0. < row['Z'] < 1. and not row['progress_degenerate'] for row in summaries
    ):
        raise RuntimeError('No nondegenerate interior counterflow flame (0 < Z < 1) after retries. '
                           'Previous output preserved. Check logs, timeout and progress species.')
    # Use original successful anchors only: no chained interpolation.
    anchors=sorted(set([0,*successful,len(z)-1]))
    for iz in range(1,len(z)-1):
        if attempts[iz]['status']!='failed':
            continue
        right=next(i for i in anchors if i>iz)
        left=max(i for i in anchors if i<iz)
        fraction=(z[iz]-z[left])/(z[right]-z[left])
        data[iz]=interpolate_enthalpy_slice(gas,data[left],data[right],fraction,config.pressure,weights)
        attempts[iz].update(status='interpolated',left_Z=float(z[left]),right_Z=float(z[right]))
        log(f'Filled Z={z[iz]:.8g} from [{z[left]:.8g}, {z[right]:.8g}] using Y,h interpolation and HP')
    summaries.sort(key=lambda row:row['Z'])
    with (out/'flame_attempts.csv').open('w',newline='',encoding='utf-8') as stream:
        writer=csv.DictWriter(stream,fieldnames=list(attempts[0]))
        writer.writeheader(); writer.writerows(attempts)
    if not np.isfinite(data).all() or np.max(abs(data[..., 11:11+gas.n_species].sum(axis=-1)-1)) > 1e-6:
        raise ValueError('Invalid table or species mass fractions')
    np.savez_compressed(out / 'manifold.npz', Z=z, c=c, eta=defects,
                        values=data, columns=np.array(columns))
    with (out / 'manifold.csv').open('w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(['Z', 'c', 'eta', *columns])
        for iz, zi in enumerate(z):
            for ic, ci in enumerate(c):
                for ih, hi in enumerate(defects):
                    writer.writerow([zi, ci, hi, *data[iz, ic, ih]])
    meta = dict(schema='fgm-manifold-4', config=asdict(config), cantera_version=ct.__version__,
        axes=['Z', 'c', 'eta'], shape=list(data.shape), columns=columns, flames=summaries,
        Z_st=z_st, flame_attempts=attempts, accepted_Z_range=[float(z[min(successful)]),float(z[max(successful)])],
        flame_solver=('MiChem (laminar_flame.StrainedPremixedFlame): fresh mixture against its HP-equilibrium products in a '
                      'stagnation flow, strain K=-du/dx in the fresh gas (counterflow_k), unity Lewis, h(T,Y)=h_inlet '
                      'imposed at every grid point. Inlets sit 30 diffusion lengths from the flame / stagnation plane '
                      '(placed exactly; achieved values per flame: inlet_peclet, approach_length_m). Convection: central '
                      'differences blended smoothly to upwind where the cell Peclet number exceeds about 2. '
                      'A flame may start its iteration from the converged neighbour on the stoichiometric side '
                      '(per flame: start, start_Z); nothing of the neighbour is kept, every flame is converged on its own '
                      'equations. Flames whose fresh gas warms on its own ahead of the flame are solved from two starts; '
                      'multi_solution marks those where the two differ (branch_check holds the other one). Accepted then: '
                      'the solution continued from the stoichiometric side, else the first cold start in the fixed order.'
                      if config.flame_type==STRAINED else 'Cantera 1D'),
        acceptance=('Counterflow requires at least one converged interior flame (0 < Z < 1) with nondegenerate monotone progress. '
                    'Degenerate nodes use fresh stream closure at pure endpoints and require constant composition elsewhere. '
                    'Hot products are imposed. Convergence does not demonstrate a self-sustained flame.'
                    if config.flame_type=='counterflow-premixed' else
                    'Numerical convergence, temperature rise >=200 K, monotone progress. Not experimental flammability limits.'),
        counterflow_mass_flux_definition='K_b=0.5*K*sqrt(rho_u/rho_b); mdot_u=K*width*rho_u/2; mdot_b=K_b*width*rho_b/2; densities at fresh / HP-equilibrium inlets.',
        mesh='Piecewise power clustering about Zst; z_count includes 0,Zst,1; counterflow attempts all nodes including endpoints; free flame attempts interior nodes.',
        progress_definition='C=sum(w_i Y_i); c=(C-C_u)/(C_b-C_u)',
        enthalpy_definition='eta<=0: h=h_ad+eta*(h_ad-h_min); eta>0: h=h_ad+eta*(h_max-h_ad). h_min=h(Tmin,Y_ad); h_max=h(Tmax(Z),Y_ad); h_ad=Z*h_fuel+(1-Z)*h_oxidizer.',
        maximum_temperature_definition='Solved nodes: Tmax(Z)=max_c(T_ad(Z,c))+temperature_rise. Interpolated nodes: h_max is interpolated from anchors (Tmax not independently reset).',
        minimum_temperature_K=config.resolved_minimum_temperature,
        degenerate_enthalpy='If h_ad=h_min, heat-loss levels coincide; inverse lookup at h=h_ad selects eta=0.',
        stream_enthalpies_J_kg=dict(fuel=float(hf), oxidizer=float(ho)),
        enthalpy_correction='Fixed-Y HP projection using piecewise loss/gain enthalpy bounds. Recomputed T,rho,cp,mu,lambda; progress sources remain at the corrected adiabatic reference. Total thermochemical h includes formation, excludes kinetic energy. YAML and flame speeds remain raw solved flame quantities.',
        transport='unity-Lewis-number',
        scope='Fixed-composition and fixed-volumetric-source heat-loss/gain extension of Le=1 adiabatic flames; not full nonadiabatic flame generation.',
        tail_closure='Unsolved Z: interpolate Y,h,omega_C and h bounds at fixed c,eta between nearest accepted anchors/pure streams; recover T,rho,cp,mu,lambda by HP; renormalize omega_c. Interior gaps use two accepted flames. Not extinction limits.',
        source_enthalpy_policy='adiabatic-volumetric-frozen',
        source_endpoint_policy='zero-at-c0-c1',
        source_definition='Interior c: adiabatic omega_C=sum(w_i MW_i wdot_i); omega_c=omega_C/(C_b-C_u). Both volumetric sources are zero at c=0 and c=1 and held fixed across heat loss/gain. Coordinate-gradient terms excluded.')
    meta.update(diffusion_metadata)
    if config.heat_loss_source:
        meta.update(
            source_enthalpy_policy='heat-loss-flames',
            source_definition='Interior c: omega_C=sum(w_i MW_i wdot_i); omega_c=omega_C/(C_b-C_u). eta=0: adiabatic flame; '
                'eta<0: strained flame with h(T,Y)=h_ad+eta*(h_ad-h(Tmin,Y)) at every point, never above the adiabatic source, '
                'zero beyond extinction at the given strain rate; eta>0: adiabatic value. Zero at c=0 and c=1. '
                'Coordinate-gradient terms excluded.',
            enthalpy_correction='Fixed-Y HP projection of the adiabatic composition using piecewise loss/gain enthalpy bounds. '
                'Recomputed T,rho,cp,mu,lambda. Progress sources come from flames with heat loss (source_definition).',
            scope='Composition of Le=1 adiabatic flames at every eta; progress source of flames with heat loss.')
    write_report(out, summaries)
    (out / 'metadata.json').write_text(json.dumps(meta, indent=2), encoding='utf-8')
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config')
    parser.add_argument('--max-cpu', type=int, help='Maximum worker processes (overrides config)')
    parser.add_argument('--output', default='output/fgm_v2')
    parser.add_argument('--overwrite', action='store_true', help='Replace existing generated files after successful computation')
    args = parser.parse_args()
    cfg = Config.from_dict(json.loads(Path(args.config).read_text(encoding='utf-8-sig'))) if args.config else Config()
    if args.max_cpu is not None:
        cfg.max_cpu = args.max_cpu
    generate(cfg, args.output, overwrite=args.overwrite)


if __name__ == '__main__':
    import multiprocessing
    multiprocessing.freeze_support()
    main()
