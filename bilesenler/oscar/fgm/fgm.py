"""Generate a Z,c,enthalpy-defect manifold from Cantera premixed flames."""
from dataclasses import dataclass, asdict
from pathlib import Path
import argparse
import csv
import json
import time
import numpy as np
from fgm_legacy import Config as BaseConfig, resample
from output_files import output_directory
from parallel_utils import completed_map, worker_count
from equilibrium_report import compare_temperatures, write_report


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
    width: float = 0.0  # 0 = auto: 0.04 m at 1 atm, scaled with 1/pressure
    progress: str = 'CO:1,CO2:1'
    slope: float = 0.06
    curve: float = 0.12
    defect_number: int = 11
    minimum_temperature: float = 0.0
    temperature_rise: float = 500.0
    flame_type: str = 'counterflow-premixed'
    counterflow_k: float = 500.0
    max_cpu: int = 10

    def validate(self):
        worker_count(self.max_cpu, 1)
        if self.flame_type not in ('free', 'counterflow-premixed'):
            raise ValueError('flame_type must be free or counterflow-premixed')
        if not np.isfinite(self.counterflow_k) or self.counterflow_k <= 0:
            raise ValueError('counterflow_k must be finite and positive [1/s]')
        if not np.isfinite(self.width) or self.width < 0:
            raise ValueError('width must be finite and positive [m], or 0 for automatic')
        legacy = {k: v for k, v in asdict(self).items() if k in BaseConfig.__dataclass_fields__}
        legacy['width'] = self.resolved_width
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
    def resolved_width(self):
        """Flame thickness falls roughly as 1/p, so the 0.04 m used at 1 atm
        wastes most of the solve on grid refinement at combustor pressure."""
        if self.width:
            return self.width
        return float(np.clip(0.04*101325./self.pressure, 5e-4, 0.2))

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


COUNTERFLOW_START_MIN_RISE = 500.   # K, equilibrium minus fresh temperature
COUNTERFLOW_CYCLES = 4              # passes over the numerics, each with twice the time
COUNTERFLOW_WIDEN = 3.              # domain growth when the flame sits on the inlet
COUNTERFLOW_MAX_WIDENINGS = 5
PREHEAT_WIDTH_EXPONENT = 2.         # burning velocity grows about as Tu^2
STALL_LIMIT_FACTOR = 4.            # total time / time without a newly converged grid
INLET_ATTACHMENT_TOLERANCE = 1e-2   # (C(x=0)-C_inlet)/(C_burned-C_inlet)


@dataclass(frozen=True)
class FlameNumerics:
    """Solver settings only: mixture, pressure, K and the final refinement
    criteria are the same for every entry."""
    name: str
    start_points: int            # 0 = Cantera's own 5-point start
    share: float                 # of flame_timeout, for one attempt
    time_step: tuple = ()        # (first step [s], step counts); empty = Cantera's defaults
    jacobian_age: tuple = ()
    coarse_first: bool = False   # loose refinement and tolerances first, then the normal ones
    velocity_ratio: float = 0.   # >0: start from this mixture's own free flame, with
                                 # inlet velocity / burning velocity at least this
    guess_refinement: float = .7 # free-flame refinement relative to slope and curve


COUNTERFLOW_NUMERICS = (
    # On a coarse start grid a thin flame is one cell thick and creeps from node
    # to node; here it starts resolved and within about one thickness of its place.
    # Newton then mostly converges at once; a small change of the start helps if not.
    FlameNumerics('free-flame-start', 0, .3, velocity_ratio=4.),
    FlameNumerics('free-flame-start-narrow', 0, .3, velocity_ratio=3., guess_refinement=.8),
    FlameNumerics('free-flame-start-wide', 0, .3, velocity_ratio=6.),
    FlameNumerics('free-flame-start-fine', 0, .5, velocity_ratio=5., guess_refinement=.6),
    # Cheap for a thick burning flame, but can stall on thin or weak ones.
    FlameNumerics('uniform-65', 65, .15),
    FlameNumerics('cantera-5', 0, 1.),
    FlameNumerics('uniform-9', 9, 1.),
    FlameNumerics('uniform-17-small-steps', 17, .5, (1e-6, (10, 20, 50, 100)), (10, 10)),
    FlameNumerics('cantera-5-coarse-first', 0, .5, (1e-6, (20, 50, 100)), (5, 5), True),
    FlameNumerics('uniform-129-tiny-steps', 129, .5, (1e-7, (20, 50, 100, 200)), (10, 10), True),
)


class FlameAttemptRejected(RuntimeError):
    """Converged, but not usable as a flamelet at this Z."""


class InletAttachedFlame(FlameAttemptRejected):
    """Flame speed exceeds the inlet velocity K*width/2: the flame loses heat to
    the inlet and burned gas reaches it. A wider domain at the same K cures it."""


class FlameStartUnavailable(RuntimeError):
    """No free flame, or no place for it in the domain; use another start."""


def counterflow_mass_fluxes(k, width, rho_u, rho_b):
    """User's original two-inlet prescription; fluxes in kg/m2/s."""
    k_b = .5*k*np.sqrt(rho_u/rho_b)
    return k*width*rho_u/2, k_b*width*rho_b/2


def solve_reference_flame(config, gas, weights, z, target_h, c, eta, out, iz, log):
    """Solve one Z. Counterflow flames go through COUNTERFLOW_NUMERICS until one
    converges; no other flame's solution is used, not even as a starting guess."""
    import cantera as ct
    tu=gas.T
    inlet_y=gas.Y.copy()
    phi=float(gas.equivalence_ratio(config.fuel,config.oxidizer))
    eq=ct.Solution(config.mechanism)
    eq.TPY=tu,config.pressure,gas.Y
    eq.equilibrate('HP',rtol=1e-10,max_steps=2000)
    state=(phi,tu,inlet_y,eq)
    if config.flame_type!='counterflow-premixed':
        result=_attempt_flame(config,gas,weights,z,target_h,c,eta,state,config.resolved_width,
                              None,config.flame_timeout)
        return _finish_flame(result,out,iz,log)
    width=config.resolved_width
    if not config.width:
        # Inlet velocity is K*width/2; keep it above the burning velocity of preheated mixtures.
        width*=max(1.,tu/300.)**PREHEAT_WIDTH_EXPONENT
    burning=eq.T-tu>=COUNTERFLOW_START_MIN_RISE
    numerics=[n for n in COUNTERFLOW_NUMERICS if
              (not n.velocity_ratio or burning) and
              (n.start_points!=65 or (burning and width<=1.5*config.resolved_width))]
    widenings=trials=0
    last=''
    for cycle in range(COUNTERFLOW_CYCLES):
        index=0
        while index<len(numerics):
            setting=numerics[index]
            trials+=1
            gas.TPY=tu,config.pressure,inlet_y
            try:
                result=_attempt_flame(config,gas,weights,z,target_h,c,eta,state,width,
                                      setting,config.flame_timeout*setting.share*2**cycle)
            except InletAttachedFlame as exc:
                last=f'{type(exc).__name__}: {str(exc).strip()}'
                log(f'  Attempt {trials} ({setting.name}, width {width:.4g} m) rejected: {exc}')
                if widenings==COUNTERFLOW_MAX_WIDENINGS:
                    raise FlameAttemptRejected(f'{last} (after {trials} attempts, width up to {width:.4g} m)') from exc
                widenings+=1
                width*=COUNTERFLOW_WIDEN
                # The 65-point start is too coarse for the same flame in a wider domain.
                numerics=[n for n in numerics if n.start_points!=65]
                index=0
                continue
            except (ct.CanteraError,TimeoutError,FlameStartUnavailable) as exc:
                last=f'{type(exc).__name__}: {str(exc).strip()[-300:]}'
                log(f'  Attempt {trials} ({setting.name}, width {width:.4g} m) did not converge ({type(exc).__name__})')
                if isinstance(exc,FlameStartUnavailable):
                    # Too weak to burn on its own: none of these starts can work.
                    numerics=[n for n in numerics if not n.velocity_ratio]
                    index=0
                    continue
                index+=1
                continue
            result[1].update(numerics=setting.name,solve_attempts=trials)
            return _finish_flame(result,out,iz,log)
        # A flame close to the inlet is stiff; move it away for the next pass.
        if widenings<COUNTERFLOW_MAX_WIDENINGS:
            widenings+=1
            width*=COUNTERFLOW_WIDEN
    raise FlameAttemptRejected(f'No converged flame after {trials} attempts; last: {last}')


def _finish_flame(result, out, iz, log):
    values,summary,flame=result
    log(f"  Solved phi={summary['phi']:.5g}; equilibrium delta T raw={summary['delta_T_raw_K']:+.4f} K, corrected={summary['delta_T_corrected_K']:+.4f} K")
    if not np.isfinite(summary['phi']):
        summary['phi']=None  # Pure fuel has undefined/infinite equivalence ratio.
    flame.save(str(out/f'flame_z{iz:03d}_adiabatic.yaml'),name='flame',overwrite=True)
    return values,summary


def _limit_time(flame, limit):
    """Stop a solve that converges no new grid for `limit` seconds. A solve that
    keeps converging is not cut off, up to STALL_LIMIT_FACTOR times the limit."""
    started=time.monotonic()
    latest=[started]
    def interrupt(_):
        now=time.monotonic()
        if now-latest[0]>limit or now-started>STALL_LIMIT_FACTOR*limit:
            raise TimeoutError(f'No converged grid for {now-latest[0]:.0f} s, {now-started:.0f} s in total')
        return 0.
    def converged(_):
        latest[0]=time.monotonic()
        return 0.
    flame.set_interrupt(interrupt)
    flame.set_steady_callback(converged)


def _own_free_flame(config, gas, state, limit, refinement):
    """Free flame of the same mixture; only a starting guess for its counterflow flame."""
    import cantera as ct
    _,tu,inlet_y,_=state
    diffusivity=gas.thermal_conductivity/gas.density/gas.cp_mass
    guess=.2*(tu/300.)**1.6      # m/s; sets the domain to roughly 10 flame thicknesses
    for factor in (1.,2.,.5):
        gas.TPY=tu,config.pressure,inlet_y
        flame=ct.FreeFlame(gas,width=factor*45.*diffusivity/guess)
        flame.transport_model='unity-Lewis-number'
        flame.set_refine_criteria(ratio=3,slope=.15,curve=.25)
        _limit_time(flame,limit)
        try:
            flame.solve(loglevel=0,auto=True)
            # Slightly finer than the final criteria, so that the counterflow flame
            # needs few refinement passes; each one costs a slow steady solve.
            flame.set_refine_criteria(ratio=2,slope=refinement*config.slope,curve=refinement*config.curve)
            flame.solve(loglevel=0,auto=False)
        except (ct.CanteraError,TimeoutError):
            continue
        if flame.T[-1]-tu>=200:
            return flame
    raise FlameStartUnavailable('No free flame for the starting guess')


def locate_flame(u_u, u_b, rho_u, rho_b, burning_velocity, width):
    """Inviscid counterflow with a flame sheet: u is quadratic in each layer.

    Returns flame position, stagnation position, V at the flame, Lambda and the
    velocity and spread-rate profiles as functions of x.
    """
    def layers(length):
        flame=length*np.sqrt(1-burning_velocity/u_u)
        spread=u_u*flame/length**2
        pressure=rho_u*u_u**2/length**2           # -Lambda, the same in all layers
        start=burning_velocity*rho_u/rho_b
        curvature=(spread**2-pressure/rho_b)/start
        roots=np.roots([curvature,-2*spread,start])
        roots=roots[np.isreal(roots)].real
        roots=roots[roots>0]
        burned=roots.min() if len(roots) else np.inf
        return flame,burned,u_b*np.sqrt(rho_b/pressure),spread,pressure,start,curvature
    if not 0<burning_velocity<u_u:
        raise FlameStartUnavailable('Burning velocity exceeds the inlet velocity')
    low,high=0.,width/np.sqrt(1-burning_velocity/u_u)
    for _ in range(100):
        middle=.5*(low+high)
        if sum(layers(middle)[:3])>width:
            high=middle
        else:
            low=middle
    flame,burned,products,spread,pressure,start,curvature=layers(low)
    stagnation=flame+burned
    if not np.isfinite(stagnation) or abs(stagnation+products-width)>1e-3*width:
        raise FlameStartUnavailable('No stagnation plane inside the domain')
    def profiles(x):
        y=x-flame
        zone=[x<flame,x<stagnation]
        u=np.select(zone,[u_u*(1-(x/low)**2),start-2*spread*y+curvature*y**2],
                    -u_b*(1-((width-x)/products)**2))
        v=np.select(zone,[u_u*x/low**2,spread-curvature*y],u_b*(width-x)/products**2)
        return u,v
    return flame,stagnation,spread,-pressure,profiles


def _start_from_free_flame(config, gas, state, width, free):
    """Counterflow flame object on a grid that resolves the flame at its expected place."""
    import cantera as ct
    _,tu,inlet_y,eq=state
    gas.TPY=tu,config.pressure,inlet_y
    rho_u,rho_b=gas.density,eq.density
    mdot_u,mdot_b=counterflow_mass_fluxes(config.counterflow_k,width,rho_u,rho_b)
    position,stagnation,_,pressure,profiles=locate_flame(
        mdot_u/rho_u,mdot_b/rho_b,rho_u,rho_b,float(free.velocity[0]),width)
    gradient=np.gradient(free.T,free.grid)
    thickness=np.ptp(free.T)/gradient.max()
    offset=free.grid-free.grid[np.argmax(gradient)]
    reach=8*thickness
    if position<1.5*reach or position+1.5*reach>width:
        raise FlameStartUnavailable('Flame too thick for the domain')
    points=[]
    for x in np.unique(np.r_[np.linspace(-reach,reach,33),offset[abs(offset)<reach]]):
        if not points or x-points[-1]>thickness/200:
            points.append(x)
    core=position+np.array(points)
    def stretch(distance):
        steps=[]
        x,step=0.,thickness/3
        while x+1.3*step<distance:
            x+=step
            steps.append(x)
            step=min(1.4*step,width/25)
        return np.array(steps)
    grid=np.r_[0.,(core[0]-stretch(core[0]))[::-1],core,core[-1]+stretch(width-core[-1]),width]
    flame=ct.CounterflowPremixedFlame(gas,grid=grid)
    _set_counterflow_inlets(flame,state,mdot_u,mdot_b)
    flame.set_initial_guess(equilibrate=False)
    # Behind the flame the free-flame state relaxes to the imposed products.
    blend=np.clip((grid-position-.3*reach)/max(stagnation-position,reach),0.,1.)
    def own(values):
        return np.interp(grid-position,offset,values)
    z=grid/width
    flame.flame.set_profile('T',z,own(free.T)*(1-blend)+eq.T*blend)
    for k,name in enumerate(gas.species_names):
        flame.flame.set_profile(name,z,own(free.Y[k])*(1-blend)+eq.Y[k]*blend)
    u,v=profiles(grid)
    flux=np.where(grid<position,rho_u,rho_b)*u
    flame.flame.set_profile('velocity',z,np.where(grid<stagnation,flux/own(free.density),u))
    flame.flame.set_profile('spreadRate',z,v)
    flame.flame.set_profile('Lambda',z,np.full(len(z),pressure))
    return flame


def _set_counterflow_inlets(flame, state, mdot_u, mdot_b):
    _,tu,inlet_y,eq=state
    flame.reactants.T=tu
    flame.reactants.Y=inlet_y
    flame.products.T=eq.T
    flame.products.Y=eq.Y
    flame.reactants.mdot=mdot_u
    flame.products.mdot=mdot_b


def _attempt_flame(config, gas, weights, z, target_h, c, eta, state, width, numerics, limit):
    """One solve with one set of numerics (None = Cantera defaults, free flame)."""
    import cantera as ct
    phi,tu,inlet_y,eq=state
    counterflow=numerics is not None
    if counterflow:
        free=None
        if numerics.velocity_ratio:
            free=_own_free_flame(config,gas,state,.3*limit,numerics.guess_refinement)
            # An explicit width is kept while it leaves the flame off the inlet.
            ratio=1.5 if config.width else numerics.velocity_ratio
            if not config.width:
                width=min(width,config.resolved_width*numerics.velocity_ratio/4)
            width=max(width,2*ratio*float(free.velocity[0])/config.counterflow_k)
            gas.TPY=tu,config.pressure,inlet_y
        mdot_u,mdot_b=counterflow_mass_fluxes(config.counterflow_k,width,gas.density,eq.density)
        if free is not None:
            flame=_start_from_free_flame(config,gas,state,width,free)
        else:
            flame=(ct.CounterflowPremixedFlame(gas,grid=np.linspace(0.,width,numerics.start_points))
                   if numerics.start_points else ct.CounterflowPremixedFlame(gas,width=width))
            _set_counterflow_inlets(flame,state,mdot_u,mdot_b)
            flame.set_initial_guess(equilibrate=False)
        if numerics.time_step:
            flame.set_time_step(numerics.time_step[0],list(numerics.time_step[1]))
        if numerics.jacobian_age:
            flame.set_max_jac_age(*numerics.jacobian_age)
    else:
        flame=ct.FreeFlame(gas,width=width)
    flame.transport_model='unity-Lewis-number'
    _limit_time(flame,limit)
    if counterflow and numerics.coarse_first:
        flame.flame.set_steady_tolerances(default=(1e-3,1e-7))
        flame.flame.set_transient_tolerances(default=(1e-3,1e-8))
        flame.set_refine_criteria(ratio=5,slope=max(.25,config.slope),curve=max(.35,config.curve))
        flame.solve(loglevel=0,auto=True)
        flame.flame.set_steady_tolerances(default=(1e-4,1e-9))      # Cantera's defaults
        flame.flame.set_transient_tolerances(default=(1e-4,1e-11))
    flame.set_refine_criteria(ratio=3,slope=config.slope,curve=config.curve)
    flame.solve(loglevel=0,auto=not (counterflow and numerics.velocity_ratio))
    flame.set_interrupt(lambda _:0.)
    if not np.isfinite(flame.T).all() or (not counterflow and flame.T.max()-tu<200):
        raise FlameAttemptRejected('Temperature rise <200 K or nonfinite solution; numerical acceptance criterion only')
    progress=sum(w*flame.Y[i] for i,w in weights.items())
    source=sum(w*gas.molecular_weights[i]*flame.net_production_rates[i] for i,w in weights.items())
    raw=np.column_stack([flame.T,flame.density,flame.cp_mass,flame.viscosity,
        flame.thermal_conductivity,source,source,flame.enthalpy_mass,progress,
        np.full(len(progress),progress[0]),np.full(len(progress),progress[-1]),flame.Y.T])
    degenerate=counterflow and np.ptp(progress)<=1e-8
    if counterflow and not degenerate:
        fresh=sum(w*inlet_y[i] for i,w in weights.items())
        attachment=abs(progress[0]-fresh)/max(abs(progress[-1]-fresh),1e-12)
        if attachment>INLET_ATTACHMENT_TOLERANCE:
            raise InletAttachedFlame(f'Flame attached to the inlet (burned progress at the inlet {attachment:.3g})')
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
        overshoot=0.
    else:
        overshoot=float((progress.max()-progress[-1])/abs(progress[-1]-progress[0]))
        try:
            _,table,span=resample(progress,raw,len(c))
        except ValueError as exc:
            # A property of the converged flame: other numerics cannot change it.
            raise FlameAttemptRejected(f'{exc} (largest excess {overshoot:.3g} of the burned value)') from exc
    correction=correct_table_enthalpy(gas,table,target_h,config.pressure,weights,span)
    error=float(np.max(abs(table[:,7]-target_h)))
    if error>max(1e-3,abs(target_h)*1e-8):
        raise FlameAttemptRejected(f'Enthalpy correction failed: {error:g} J/kg')
    values=heat_loss_slices(gas,table,target_h,config.pressure,weights,span,eta,
        config.resolved_minimum_temperature,frozen=degenerate,temperature_rise=config.temperature_rise)
    summary=dict(Z=float(z),phi=phi,reference_eta=0.,inlet_T_K=float(tu),domain_width_m=float(width),
        flame_type=config.flame_type,inlet_velocity_m_s=float(flame.velocity[0]),
        Tmax_K=float(table[:,0].max()),
        raw_Tmax_K=float(flame.T.max()),grid_points=len(flame.grid),inlet_h_J_kg=float(target_h),
        max_temperature_correction_K=correction,corrected_max_h_error_J_kg=error,
        relative_h_drift=float(np.max(abs(flame.enthalpy_mass-target_h)))/max(abs(target_h),1e5),
        progress_unburned=float(progress[0]),progress_burned=float(progress[-1]),
        progress_overshoot=overshoot)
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
    return values,summary,flame


def _flame_job(job):
    import cantera as ct
    config, iz, zi, weights, hf, ho, c, defects, out = job
    gas = ct.Solution(config.mechanism)
    gas.transport_model = 'unity-Lewis-number'
    target_h = set_inlet(gas, config, zi, 0., hf, ho)
    messages = [f'Z={zi:.8g}, Tu={gas.T:.3f} K']
    started = time.monotonic()
    try:
        values, summary = solve_reference_flame(config, gas, weights, zi,
            target_h, c, defects, out, iz, messages.append)
        reason = ''
    except (ct.CanteraError, TimeoutError, FlameAttemptRejected) as exc:
        values, summary = None, None
        reason = f'{type(exc).__name__}: {str(exc).strip()}'
        messages.append(f'  Failed: {reason[-500:]}')
    return iz, values, summary, reason, time.monotonic()-started, messages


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
    defects = defect_grid(config.defect_number)
    columns = ['T_K', 'rho_kg_m3', 'cp_J_kg_K', 'mu_Pa_s', 'lambda_W_m_K',
               'omega_c_kg_m3_s', 'omega_C_kg_m3_s', 'h_J_kg', 'C', 'C_u', 'C_b']
    columns += ['Y_' + s for s in gas.species_names]
    columns += ['h_ad_J_kg', 'h_min_J_kg', 'h_max_J_kg']
    data = np.empty((len(z), len(c), len(defects), len(columns)))
    summaries = []
    attempts = [dict(index=i,Z=float(zi),status='pending',reason='',seconds=0.,retry_count=0,
                     numerics='',width_m=None,left_Z=None,right_Z=None) for i,zi in enumerate(z)]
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
    counterflow=config.flame_type=='counterflow-premixed'
    order=sorted(range(1,len(z)-1),key=lambda i:abs(z[i]-z_st))
    workers = worker_count(config.max_cpu, len(order))
    log(f'Laminar CPU workers: {workers} (requested maximum: {config.max_cpu})')
    jobs = [(config, iz, z[iz], weights, hf, ho, c, defects, out) for iz in order]
    # Flame cost varies ~100x with Z; collect as completed so no worker idles
    # behind a slow stoichiometric flame.
    results = completed_map(_flame_job, jobs, workers)
    for trial, (iz, values, summary, reason, seconds, messages) in enumerate(results, 1):
        log(f'Finished attempt {trial}/{len(order)}: Z={z[iz]:.8g}')
        for message in messages:
            log(message)
        attempts[iz]['seconds'] = seconds
        if values is None:
            attempts[iz].update(status='failed',reason=reason)
        else:
            data[iz] = values
            successful.append(iz)
            summaries.append(summary)
            attempts[iz].update(status='solved', retry_count=summary.get('solve_attempts', 1)-1,
                                numerics=summary.get('numerics', ''), width_m=summary['domain_width_m'])
    failed=[a for a in attempts if a['status']=='failed']
    if counterflow and failed:
        raise RuntimeError(f'{len(failed)} of {len(order)} counterflow flames have no solution; they are not interpolated '
                           'from neighbours, so no manifold was written. Previous output preserved. '
                           + ' | '.join(f"Z={a['Z']:.6g}: {a['reason'][-300:]}" for a in failed))
    if not successful:
        raise RuntimeError('No accepted flame at any Z; cannot interpolate a burning manifold. Previous output preserved. Check logs, mesh, timeout and chemistry.')
    # A burning manifold also needs a solved interior flame with progress.
    if config.flame_type == 'counterflow-premixed' and not any(
        0. < row['Z'] < 1. and not row['progress_degenerate'] for row in summaries
    ):
        raise RuntimeError('No nondegenerate interior counterflow flame (0 < Z < 1). '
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
        Z_st=z_st, flame_domain_width_m=config.resolved_width, flame_attempts=attempts, accepted_Z_range=[float(z[min(successful)]),float(z[max(successful)])],
        acceptance=('Counterflow: numerical convergence and monotone progress, or degenerate progress with constant composition, and no burned gas at the reactant inlet. Every interior Z is solved; numerics and domain width may differ per flame (flames[].numerics, domain_width_m). Hot products are imposed; convergence does not demonstrate a self-sustained flame.'
                    if config.flame_type=='counterflow-premixed' else
                    'Numerical convergence, temperature rise >=200 K, monotone progress. Not experimental flammability limits.'),
        counterflow_mass_flux_definition='K_b=0.5*K*sqrt(rho_u/rho_b); mdot_u=K*width*rho_u/2; mdot_b=K_b*width*rho_b/2; densities at fresh / HP-equilibrium inlets.',
        mesh='Piecewise power clustering about Zst; z_count includes 0,Zst,1; interior nodes are solved, Z=0 and Z=1 are the pure stream states.',
        progress_definition='C=sum(w_i Y_i); c=(C-C_u)/(C_b-C_u)',
        enthalpy_definition='eta<=0: h=h_ad+eta*(h_ad-h_min); eta>0: h=h_ad+eta*(h_max-h_ad). h_min=h(Tmin,Y_ad); h_max=h(Tmax(Z),Y_ad); h_ad=Z*h_fuel+(1-Z)*h_oxidizer.',
        maximum_temperature_definition='Solved nodes: Tmax(Z)=max_c(T_ad(Z,c))+temperature_rise. Interpolated nodes: h_max is interpolated from anchors (Tmax not independently reset).',
        minimum_temperature_K=config.resolved_minimum_temperature,
        degenerate_enthalpy='If h_ad=h_min, heat-loss levels coincide; inverse lookup at h=h_ad selects eta=0.',
        stream_enthalpies_J_kg=dict(fuel=float(hf), oxidizer=float(ho)),
        enthalpy_correction='Fixed-Y HP projection using piecewise loss/gain enthalpy bounds. Recomputed T,rho,cp,mu,lambda; progress sources remain at the corrected adiabatic reference. Total thermochemical h includes formation, excludes kinetic energy. YAML and flame speeds remain raw solved flame quantities.',
        transport='unity-Lewis-number',
        scope='Fixed-composition and fixed-volumetric-source heat-loss/gain extension of Le=1 adiabatic flames; not full nonadiabatic flame generation.',
        tail_closure='Unsolved Z: interpolate Y,h,omega_C and h bounds at fixed c,eta between nearest accepted anchors/pure streams; recover T,rho,cp,mu,lambda by HP; renormalize omega_c. Interior gaps use two accepted flames. Not extinction limits. Free flames only: every interior counterflow Z is a converged flame of its own, or generation fails.',
        source_enthalpy_policy='adiabatic-volumetric-frozen',
        source_endpoint_policy='zero-at-c0-c1',
        source_definition='Interior c: adiabatic omega_C=sum(w_i MW_i wdot_i); omega_c=omega_C/(C_b-C_u). Both volumetric sources are zero at c=0 and c=1 and held fixed across heat loss/gain. Coordinate-gradient terms excluded.')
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
