"""MiChem: laminar diffusion flamelets in mixture-fraction space, from near equilibrium to mixing.

Fuel and oxidizer do not arrive premixed: they meet by diffusion and burn where
they meet. Seen from the mixture fraction Z (0 oxidizer, 1 fuel) with unity
Lewis numbers, such a flame obeys (Peters' flamelet equations)

    dY_k/dt = chi(Z)/2 d2Y_k/dZ2 + W_k wdot_k / rho
    h(Z)    = (1-Z) h_oxidizer + Z h_fuel
    chi(Z)  = chi_st f(Z)/f(Z_st),   f(Z) = exp(-2 erfcinv(2Z)^2)

chi [1/s] is the scalar dissipation rate, the rate at which the two streams are
mixed; f is its shape in a counterflow / mixing layer. Cantera supplies only
thermodynamics and reaction rates; the equations are discretised and solved here.

Energy. With unity Lewis numbers, constant pressure and no heat loss the total
enthalpy obeys the same equation without a source, whose solution between the
two streams is the straight line above. It is imposed at every point instead of
solving a temperature equation, so total enthalpy cannot drift: T follows from
h(T, Y) = h(Z).

One call (`solve_family`) gives every state a table needs at each Z, ordered
from fully burnt to unburnt:

1. Steady flamelets, from the lowest scalar dissipation rate `chi_min` (closest
   to equilibrium) upwards. The first one is solved at a moderate chi
   (START_CHI) from the equilibrium composition; from there the others follow
   one another down to chi_min and up to extinction, each started from its
   neighbour, with the step in chi cut until no temperature changes by more
   than `snapshot_dT`. Downwards the ladder ends early where no steady flamelet
   follows the previous one any more (a fuel stream that holds oxidizer starts
   to react on its own side at very low chi); the flamelet reached is then the
   burnt end of the family.
2. At the highest chi that still has a burning steady flamelet the flame
   extinguishes. From the last burning flamelet the unsteady equations are
   integrated at the chi just above it until the flame is out; the states it
   passes through are the partially burnt states between burning and mixing.
   A mixture that has no extinction (very hot streams) never jumps: step 1
   then simply runs on until hardly anything reacts. A flame can also jump
   without going out, e.g. when a fuel stream that holds oxidizer stops
   reacting on its own side while the main flame burns on: the states passed
   are kept ('transition') and step 1 continues from the new steady flamelet.
3. The frozen mixture of the two streams.

Numerics. Second-order differences on the given Z grid, backward Euler in time,
damped Newton with a block-tridiagonal Jacobian (chemistry block by finite
differences at fixed enthalpy, diffusion exact). Steady flamelets are converged
with Newton alone; time steps are only taken where Newton does not converge and
in step 2, where the time step is limited by the change it causes (`step_dT`).
"""
from dataclasses import dataclass, field
import time
import numpy as np
from scipy.special import erfcinv
from laminar_flame import FlameSolveError, _Banded, _gas_recipe


def dissipation_shape(z):
    """f(Z) = exp(-2 erfcinv(2Z)^2): chi(Z) in a counterflow / mixing layer; 0 at Z = 0 and 1."""
    z = np.asarray(z, dtype=float)
    inside = (z > 0.) & (z < 1.)
    f = np.zeros_like(z)
    f[inside] = np.exp(-2.*erfcinv(2.*z[inside])**2)
    return f


def flamelet_grid(z_st, finest=0.015, growth=0.12, coarsest=0.0125, finest_limit=0.004):
    """Z grid of the flamelet equations: finest at Z_st, growing smoothly towards both streams.

    Cell size = finest*min(Z_st, 1-Z_st) at Z_st (at most `finest_limit`), plus
    `growth` times the distance from Z_st, at most `coarsest`. Z_st is a grid point.
    """
    if not 0. < z_st < 1.:
        raise ValueError('z_st must lie between 0 and 1')
    first = min(finest*min(z_st, 1.-z_st), finest_limit)

    def side(length):
        pos, points = 0., []
        while pos < length:
            pos += min(first+growth*pos, coarsest)
            points.append(pos)
        if len(points) > 1 and points[-1]-length > 0.5*(points[-1]-points[-2]):
            points.pop()      # the last cell would be a sliver: let the one before reach the end
        points = np.array(points)
        return points*(length/points[-1])
    grid = np.r_[z_st-side(z_st)[::-1], z_st, z_st+side(1.-z_st)]
    grid[0], grid[-1] = 0., 1.
    return grid


@dataclass
class FlameletState:
    kind: str                 # 'steady', 'transition', 'extinguishing', 'mixing'
    chi_st: float             # scalar dissipation rate at Z_st [1/s]
    time: float               # s since the last steady flamelet ('transition', 'extinguishing')
    T: np.ndarray             # (points,)
    Y: np.ndarray             # (points, species)


@dataclass
class FlameletFamily:
    z: np.ndarray
    enthalpy: np.ndarray      # h(Z) [J/kg], the same for every state
    mixing_T: np.ndarray
    states: list              # FlameletState, from the lowest chi to the frozen mixture
    stats: dict = field(default_factory=dict)


# -- worker processes: chemistry Jacobian blocks of a share of the points --------
_WORKER = None


def _worker_start(recipe, pressure):
    global _WORKER
    import cantera as ct
    if 'pickled' in recipe:
        import pickle
        gas = pickle.loads(recipe['pickled'])
    else:
        try:
            gas = ct.Solution(recipe['source'], recipe['name'])
        except Exception:
            gas = ct.Solution(recipe['source'])
    _WORKER = (gas, pressure, gas.molecular_weights.copy())


def _worker_blocks(Y, T):
    gas, pressure, W = _WORKER
    return _chemistry_blocks(gas, pressure, W, Y, T)


def _chemistry_blocks(gas, pressure, W, Y, T):
    """d(W wdot/rho)/dY at fixed enthalpy and pressure for each point: (points, K, K).

    h is linear in the mass fractions, so fixed h means dT = -h_k dY_k / cp.
    """
    K = Y.shape[1]
    blocks = np.empty((len(Y), K, K))
    for i in range(len(Y)):
        y = Y[i].copy()
        gas.set_unnormalized_mass_fractions(y)
        gas.TP = T[i], pressure
        slope = -gas.partial_molar_enthalpies/W/gas.cp_mass
        base = gas.net_production_rates*W/gas.density
        for k in range(K):
            delta = max(1e-6*abs(y[k]), 1e-10)
            y[k] += delta
            gas.set_unnormalized_mass_fractions(y)
            gas.TP = T[i]+slope[k]*delta, pressure
            blocks[i, :, k] = (gas.net_production_rates*W/gas.density-base)/delta
            y[k] = Y[i, k]
    return blocks


class DiffusionFlamelet:
    T_BOUNDS = (150., 6000.)
    MAX_JACOBIAN_AGE = 20
    MIN_CHI_FACTOR = 1.01     # chi of extinction is located to this factor
    MAX_CHI = 1e9             # 1/s; a ladder without extinction stops here at the latest
    OUT = 0.02                # "nothing reacts any more": progress below this share of its largest value
    PROGRESS_PER_K = 1./2000. # a change of the progress variable by this share of its largest value counts as 1 K
    START_CHI = 1.            # 1/s; the first flamelet is solved here when chi_min is lower
    MAX_TIME_STEPS = 3000     # per march; beyond it there is no steady flamelet to be found this way
    STEADY_STEP_K = 200.      # temperature change per time step on the way to a steady flamelet
    EXTINCT = 0.5             # a jump is an extinction when the temperature rise falls below this share

    def __init__(self, gas, z, fuel_Y, fuel_h, oxidizer_Y, oxidizer_h, pressure, z_st, *,
                 progress=None, rtol=1e-5, atol=1e-10, workers=1, timeout=None, log=None):
        """`gas`: a Cantera Solution of the mechanism (its state is overwritten).

        z: grid from 0 (oxidizer) to 1 (fuel). progress: weight of each species in
        the progress variable C; it only limits the step during the extinction and
        decides when the flame counts as out (default: sum of CO, CO2, H2O, H2).
        """
        z = np.asarray(z, dtype=float)
        if z.ndim != 1 or len(z) < 5 or z[0] != 0. or z[-1] != 1. or np.any(np.diff(z) <= 0.):
            raise ValueError('z must increase strictly from 0 to 1 and hold at least 5 points')
        if not 0. < z_st < 1.:
            raise ValueError('z_st must lie between 0 and 1')
        self.gas, self.z, self.p = gas, z, float(pressure)
        self.K = gas.n_species
        self.W = gas.molecular_weights.copy()
        self.Yo, self.Yf = np.asarray(oxidizer_Y, float), np.asarray(fuel_Y, float)
        self.h = (1.-z)*oxidizer_h+z*fuel_h
        self.shape = dissipation_shape(z)/float(dissipation_shape(np.array([z_st]))[0])
        d = np.diff(z)
        self.A = np.r_[0., 2./(d[:-1]*(d[:-1]+d[1:])), 0.]     # weight of point i-1 in d2/dZ2 at i
        self.B = np.r_[0., 2./(d[1:]*(d[:-1]+d[1:])), 0.]      # weight of point i+1
        if progress is None:
            progress = np.array([1. if name in ('CO', 'CO2', 'H2O', 'H2') else 0. for name in gas.species_names])
        self.progress = np.asarray(progress, float)
        self.rtol, self.atol = rtol, atol
        if isinstance(workers, bool) or not isinstance(workers, int) or workers < 1:
            raise ValueError('workers must be an integer >= 1')
        self.workers = workers
        self.pool = None
        self.timeout = timeout
        self.started = time.monotonic()
        self.log = log or (lambda message: None)
        self.counts = dict(jacobians=0, newton_steps=0, time_steps=0, rejected_time_steps=0,
                           property_points=0, steady_flamelets=0, chi_cuts=0, transitions=0)
        self.band = _Banded(self.K, len(z))
        self.Jc = None
        self.jac_age = 0
        self.factored = None
        self.Ymix = (1.-z)[:, None]*self.Yo+z[:, None]*self.Yf
        self.Tmix = self._temperature(self.Ymix, np.full(len(z), 300.))

    # -- properties ---------------------------------------------------------
    def _check_time(self):
        if self.timeout is not None and time.monotonic()-self.started > self.timeout:
            raise TimeoutError(f'Diffusion flamelets exceeded {self.timeout:g} s')

    def _temperature(self, Y, guess):
        return self._props(Y, guess)['T']

    def _props(self, Y, guess):
        """T from h(T, Y) = h(Z), then rho and the species sources W wdot / rho [1/s]."""
        gas, p, N = self.gas, self.p, len(Y)
        T, rho, S = np.empty(N), np.empty(N), np.empty((N, self.K))
        lo, hi = self.T_BOUNDS
        for i in range(N):
            gas.set_unnormalized_mass_fractions(Y[i])
            t = guess[i]
            for _ in range(60):
                gas.TP = t, p
                dT = (self.h[i]-gas.enthalpy_mass)/gas.cp_mass
                t = min(max(t+min(max(dT, -300.), 300.), lo), hi)
                if abs(dT) < 1e-10*t:
                    break
            gas.TP = t, p
            T[i] = t
            rho[i] = gas.density
            S[i] = gas.net_production_rates
        S *= self.W/rho[:, None]
        self.counts['property_points'] += N
        return dict(T=T, rho=rho, S=S)

    # -- residual and Jacobian ------------------------------------------------
    def _residual(self, Y, P, chi, Y_old=None, rdt=0.):
        R = np.zeros_like(Y)
        half = 0.5*chi*self.shape[1:-1, None]
        R[1:-1] = half*(self.A[1:-1, None]*Y[:-2]-(self.A+self.B)[1:-1, None]*Y[1:-1]
                        + self.B[1:-1, None]*Y[2:])+P['S'][1:-1]
        if rdt:
            R[1:-1] -= rdt*(Y[1:-1]-Y_old[1:-1])
        return R

    def _jacobian(self, Y, P):
        self._check_time()
        N = len(Y)
        inner = np.arange(1, N-1)
        if self.pool is None:
            blocks = _chemistry_blocks(self.gas, self.p, self.W, Y[inner], P['T'][inner])
        else:
            bounds = np.linspace(0, len(inner), self.workers+1).astype(int)
            parts = [self.pool.submit(_worker_blocks, Y[inner[a:b]], P['T'][inner[a:b]])
                     for a, b in zip(bounds[:-1], bounds[1:]) if b > a]
            blocks = np.concatenate([part.result() for part in parts])
        self.Jc = np.zeros((N, self.K, self.K))
        self.Jc[inner] = blocks
        self.jac_age = 0
        self.factored = None
        self.counts['jacobians'] += 1
        self.counts['property_points'] += len(inner)*(self.K+1)

    def _factor(self, chi, rdt):
        if self.factored == (chi, rdt):
            return
        N, K = len(self.z), self.K
        eye = np.eye(K)
        half = 0.5*chi*self.shape
        diag = self.Jc-((half*(self.A+self.B)+rdt)[:, None, None]*eye)
        diag[0] = diag[-1] = eye
        lower = (half*self.A)[:, None, None]*eye
        upper = (half*self.B)[:, None, None]*eye
        self.band.set_blocks(lower, diag, upper)
        self.band.factor()
        self.factored = (chi, rdt)

    # -- Newton -------------------------------------------------------------
    def _weights(self, Y):
        return self.rtol*np.mean(np.abs(Y), axis=0)+self.atol

    @staticmethod
    def _norm(step, w):
        return float(np.sqrt(np.mean((step/w)**2)))

    def _projected(self, Y, step):
        """The part of a Newton step that keeps every mass fraction at or above zero.

        Mass fractions never go negative here: a radical pushed below zero by the
        linearisation would turn its own consumption into production and hold the
        iteration there. A species resting at zero that the step would push further
        down does not move and does not count as unconverged.
        """
        return np.maximum(Y+step, 0.)-Y

    def _newton(self, Y, P, chi, Y_old=None, rdt=0., max_iterations=30):
        """Damped Newton on the steady (rdt = 0) or backward Euler equations. (Y, P) or None."""
        w = self._weights(Y)
        carried = None
        for _ in range(max_iterations):
            self._check_time()
            if self.Jc is None or self.jac_age > self.MAX_JACOBIAN_AGE:
                self._jacobian(Y, P)
                carried = None
            try:
                self._factor(chi, rdt)
            except FlameSolveError:
                return None
            self.jac_age += 1
            if carried is None:
                step0 = self._projected(Y, -self.band.solve(
                    self._residual(Y, P, chi, Y_old, rdt).ravel()).reshape(Y.shape))
            else:
                step0, carried = carried, None
            s0 = self._norm(step0, w)
            if not np.isfinite(s0):
                return None
            if s0 < 1.:
                Y = Y+step0
                return Y, self._props(Y, P['T'])
            accepted = False
            damp = 1.
            for _ in range(8):
                Y1 = Y+damp*step0
                P1 = self._props(Y1, P['T'])
                step1 = self._projected(Y1, -self.band.solve(
                    self._residual(Y1, P1, chi, Y_old, rdt).ravel()).reshape(Y.shape))
                s1 = self._norm(step1, w)
                if np.isfinite(s1) and (s1 < 1. or s1 < s0):
                    accepted = True
                    break
                damp /= np.sqrt(2.)
            self.counts['newton_steps'] += 1
            if not accepted:
                if self.jac_age > 1:
                    self._jacobian(Y, P)     # stale Jacobian: refresh and try again
                    carried = None
                    continue
                return None
            Y, P, carried = Y1, P1, step1
            if s1 < 1.:
                return Y, P
        return None

    # -- time integration ------------------------------------------------------
    def _change(self, Y, P, Y1, P1, step_dT):
        """Size of a step in units of the allowed one (temperature and progress)."""
        dT = float(np.max(np.abs(P1['T']-P['T'])))
        C, C1 = Y@self.progress, Y1@self.progress
        return max(dT/step_dT, float(np.max(np.abs(C1-C)))/(step_dT*self.PROGRESS_PER_K*self.progress_scale))

    def _march(self, Y, P, chi, step_dT, record=None, dt=None, try_every=0):
        """Backward Euler at fixed chi until the solution is steady. Returns (Y, P, time).

        The time step follows the change it causes: about half of step_dT per step.
        `record(time, Y, P)` is called after every accepted step. Steady is decided by
        Newton on the steady equations, tried whenever the solution has stopped moving
        and, with try_every, after every so many steps.
        """
        dt = dt or 0.01/max(chi, 1.)
        t, quiet, since, taken = 0., 0, 0, 0
        while True:
            self._check_time()
            taken += 1
            if taken > self.MAX_TIME_STEPS:
                raise FlameSolveError(f'No steady flamelet at chi_st = {chi:g} 1/s within {self.MAX_TIME_STEPS} time steps')
            result = self._newton(Y, P, chi, Y_old=Y, rdt=1./dt, max_iterations=10)
            if result is None:
                self.counts['rejected_time_steps'] += 1
                dt *= 0.3
                if dt < 1e-13:
                    raise FlameSolveError('Time step underflow in the flamelet equations')
                if self.jac_age > 0:
                    self._jacobian(Y, P)
                continue
            Y1, P1 = result
            change = self._change(Y, P, Y1, P1, step_dT)
            if change > 1.:
                self.counts['rejected_time_steps'] += 1
                dt *= max(0.2, 0.5/change)
                continue
            Y, P = Y1, P1
            t += dt
            self.counts['time_steps'] += 1
            if record is not None:
                record(t, Y, P)
            quiet = quiet+1 if change < 0.02 else 0
            since += 1
            dt *= float(np.clip(0.5/max(change, 1e-12), 0.5, 2.))
            if quiet >= 5 or (try_every and since >= try_every):
                since = 0
                # hardly moving while the step keeps doubling: steady, or slow drift
                result = self._newton(Y, P, chi)
                if result is not None and self._change(Y, P, *result, step_dT) <= 1.:
                    return (*result, t)
                quiet = 0

    def _steady(self, Y, P, chi, step_dT):
        """Steady flamelet at chi starting from (Y, P): Newton, time steps where it fails."""
        result = self._newton(Y, P, chi)
        if result is not None:
            return result
        # Not recorded, so the steps may be large: only where the flame ends up matters.
        Y, P, _ = self._march(Y, P, chi, self.STEADY_STEP_K, try_every=10)
        return Y, P

    # -- driver -------------------------------------------------------------
    def _equilibrium(self):
        """HP equilibrium of every mixture: the limit of chi -> 0, used as the first iterate."""
        gas = self.gas
        Y = self.Ymix.copy()
        for i in range(1, len(self.z)-1):
            try:
                gas.TPY = self.Tmix[i], self.p, self.Ymix[i]
                gas.equilibrate('HP')
                Y[i] = gas.Y
            except Exception:       # CanteraError: no equilibrium found; start this point unburnt
                continue
        return Y

    def _rise(self, P):
        return float(np.max(P['T']-self.Tmix))

    def _progress(self, Y):
        return float(np.max((Y-self.Ymix)@self.progress))

    def solve_family(self, chi_min=0.01, snapshot_dT=40., chi_growth=2.):
        if self.workers == 1:
            return self._solve_family(chi_min, snapshot_dT, chi_growth)
        import multiprocessing
        from concurrent.futures import ProcessPoolExecutor
        with ProcessPoolExecutor(max_workers=self.workers, mp_context=multiprocessing.get_context('spawn'),
                                 initializer=_worker_start, initargs=(_gas_recipe(self.gas), self.p)) as pool:
            self.pool = pool
            try:
                return self._solve_family(chi_min, snapshot_dT, chi_growth)
            finally:
                self.pool = None

    def _solve_family(self, chi_min, snapshot_dT, chi_growth):
        if not np.isfinite(chi_min) or chi_min <= 0.:
            raise ValueError('chi_min must be finite and positive [1/s]')
        if not snapshot_dT > 0. or not chi_growth > self.MIN_CHI_FACTOR:
            raise ValueError('snapshot_dT must be positive and chi_growth above 1.01')
        step_dT = 0.5*snapshot_dT

        def keep(chi, Y, P):
            self.counts['steady_flamelets'] += 1
            self.log(f'  chi_st = {chi:.4g} 1/s: Tmax = {P["T"].max():.1f} K')
            return FlameletState('steady', chi, 0., P['T'].copy(), Y.copy())
        # First flamelet: from equilibrium, at a moderate chi where that is a short way.
        starts = [chi_min] if chi_min >= self.START_CHI else list(np.geomspace(self.START_CHI, chi_min, max(
            2, int(np.ceil(np.log10(self.START_CHI/chi_min)))+1)))
        equilibrium = self._equilibrium()
        self.progress_scale = max(self._progress(equilibrium), 1e-12)
        reasons = []
        for chi in starts:
            self.Jc = None
            try:
                Y, P = self._steady(equilibrium, self._props(equilibrium, np.maximum(self.Tmix, 1500.)), chi, step_dT)
            except FlameSolveError as exc:
                reasons.append(str(exc))
                continue
            if self._rise(P) >= 200.:
                break
            reasons.append(f'chi_st = {chi:g} 1/s: the largest temperature rise is {self._rise(P):.0f} K')
        else:
            raise FlameSolveError('No burning flamelet found ('+'; '.join(reasons)+')')
        chi_start = float(chi)
        self.progress_scale = max(self._progress(Y), 1e-12)
        first = keep(chi, Y, P)
        # Downwards to chi_min: towards equilibrium, as far as a steady flamelet follows the previous one.
        lower = []
        Yd, Pd, factor = Y, P, chi_growth
        while chi > chi_min*(1.+1e-9):
            self._check_time()
            trial = max(chi/factor, chi_min)
            before = self.counts['jacobians']
            fresh = self.Jc is None or self.jac_age > self.MAX_JACOBIAN_AGE
            result = self._newton(Yd, Pd, trial)
            if result is not None and self._change(Yd, Pd, *result, snapshot_dT) <= 1.:
                Yd, Pd = result
                chi = trial
                lower.append(keep(chi, Yd, Pd))
                factor = min(factor**1.5, chi_growth)
                continue
            if self.counts['jacobians'] > before+fresh:
                self.Jc = None
            if factor > self.MIN_CHI_FACTOR:
                factor = max(np.sqrt(factor), self.MIN_CHI_FACTOR)
                self.counts['chi_cuts'] += 1
                continue
            self.log(f'  No steady flamelet follows below chi_st = {chi:.5g} 1/s (asked for: {chi_min:g}): '
                     'the burnt side of the table is the flamelet at this chi')
            break
        chi_first = float(chi)
        states = lower[::-1]+[first]
        self.Jc = None
        burnt_progress = self._progress(Yd)
        chi, factor = chi_start, chi_growth
        chi_quench = chi_extinction = None
        extinguished = False
        while True:
            self._check_time()
            if self._progress(Y) < self.OUT*burnt_progress or chi*factor > self.MAX_CHI:
                break
            trial = chi*factor
            before = self.counts['jacobians']
            fresh = self.Jc is None or self.jac_age > self.MAX_JACOBIAN_AGE
            result = self._newton(Y, P, trial)
            if result is not None and self._change(Y, P, *result, snapshot_dT) <= 1.:
                Y, P = result
                chi = trial
                states.append(keep(chi, Y, P))
                factor = min(factor**1.5, chi_growth)
                continue
            if self.counts['jacobians'] > before+fresh:
                self.Jc = None      # refreshed at an iterate of the rejected trial: of no use here
            if factor > self.MIN_CHI_FACTOR:
                factor = max(np.sqrt(factor), self.MIN_CHI_FACTOR)
                self.counts['chi_cuts'] += 1
                continue
            # Smallest step and still no nearby steady flamelet: follow the flame in time.
            passed = []
            rise = self._rise(P)
            Y1, P1, duration = self._march(Y, P, trial, step_dT,
                record=lambda t, y, p: passed.append((t, p['T'].copy(), y.copy())))
            jumped = self._change(Y, P, Y1, P1, snapshot_dT) > 1.
            extinguished = jumped and self._rise(P1) < self.EXTINCT*rise
            if jumped:
                # the last recorded step is the steady state itself
                kind = 'extinguishing' if extinguished else 'transition'
                states += [FlameletState(kind, trial, t, T, y) for t, T, y in passed[:-1]]
            if extinguished:
                chi_quench, chi_extinction = chi, trial
                states.append(FlameletState('extinguishing', trial, duration, P1['T'].copy(), Y1.copy()))
                Y, P = Y1, P1
                self.log(f'  Extinction between chi_st = {chi_quench:.5g} and {chi_extinction:.5g} 1/s; '
                         f'{len(passed)} states recorded over {duration:.3g} s until Tmax = {P["T"].max():.1f} K')
                break
            # a steady flamelet after all: next to where it started, or after a jump that left it burning
            if jumped:
                self.counts['transitions'] += 1
                self.log(f'  Jump without extinction between chi_st = {chi:.5g} and {trial:.5g} 1/s '
                         f'(largest temperature change {np.max(np.abs(P1["T"]-P["T"])):.0f} K); '
                         f'{len(passed)} states recorded over {duration:.3g} s')
            Y, P, chi = Y1, P1, trial
            states.append(keep(chi, Y, P))
        states.append(FlameletState('mixing', 0., 0., self.Tmix.copy(), self.Ymix.copy()))
        final = self._props(Y, P['T'])
        stats = dict(self.counts)
        stats.update(points=len(self.z), seconds=time.monotonic()-self.started, workers=self.workers,
                     chi_min_s_inv=float(chi_min), chi_first_s_inv=chi_first, chi_start_s_inv=chi_start,
                     chi_last_steady_s_inv=float(chi_quench or chi),
                     chi_extinction_s_inv=None if chi_extinction is None else float(chi_extinction),
                     extinction=bool(extinguished), states=len(states),
                     Tmax_first_K=float(states[0].T.max()), last_rise_K=self._rise(final),
                     last_progress_share=self._progress(Y)/burnt_progress,
                     max_mass_fraction_sum_error=float(max(np.max(np.abs(s.Y.sum(axis=1)-1.)) for s in states)),
                     snapshot_dT_K=float(snapshot_dT))
        return FlameletFamily(z=self.z.copy(), enthalpy=self.h.copy(), mixing_T=self.Tmix.copy(),
                              states=states, stats=stats)
