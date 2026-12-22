"""MiChem: strained premixed laminar flame solver that conserves total enthalpy exactly.

Fresh mixture flows against its own adiabatic equilibrium products in a
stagnation-point flow (similarity solution on the axis). Cantera supplies only
thermodynamics, kinetics and transport properties; the 1D boundary value
problem is discretised and solved here.

Unknowns at every grid point: axial mass flux m = rho*u [kg/m2/s], transverse
velocity gradient U = v/r [1/s], temperature T [K] and mass fractions Y_k.

    dm/dx       = -j rho U                                   (continuity)
    m dU/dx     = d/dx(mu dU/dx) - rho U^2 + rho_u a^2       (momentum)
    m dY_k/dx   = d/dx(lambda/cp dY_k/dx) + W_k wdot_k       (species, Le = 1)
    h(T, Y)     = h_u                                        (energy)

j = 2 (axisymmetric) or 1 (planar), a = K/j, so K = -du/dx in the fresh gas.

Energy. With unity Lewis numbers and both streams at the same total enthalpy,
the enthalpy transport equation  m dh/dx = d/dx(lambda/cp dh/dx)  has the exact
solution h = h_u. It is imposed as an algebraic constraint at every point, so
total (chemical + sensible) enthalpy cannot drift with the grid, unlike a
discretised temperature equation.

Inlets. Each inlet sits `inlet_peclet` (30) diffusion lengths away: the fresh
one upstream of the pinned flame, the product one beyond the stagnation plane.
That is far enough for the boundary not to feel the flame, and it fixes how
long the fresh gas travels before it burns. A preheated mixture with
low-temperature chemistry reacts on its own when given more distance
(n-dodecane/air, 660 K, 16.4 bar: flame speed 0.72 m/s up to 1.4 mm of approach
length, 0.85 m/s at 2.3 mm), so that length must be part of the definition.

Flame position. The flame is pinned: the reaction progress s (projection of
Y - Y_u on Y_eq - Y_u) equals 0.5 at x = 0, and the mass flux through that
point is the eigenvalue. This is the same problem as the unpinned one seen
from the flame, but the flame can neither walk across the grid nor attach to
an inlet, so the fine grid is in the right place from the first iteration.
"""
from dataclasses import dataclass, field
import time
import numpy as np
from scipy.linalg import lapack


class FlameSolveError(RuntimeError):
    pass


@dataclass
class FlameResult:
    grid: np.ndarray
    T: np.ndarray
    Y: np.ndarray                 # (points, species)
    mass_flux: np.ndarray         # rho*u [kg/m2/s]
    U: np.ndarray                 # transverse velocity gradient [1/s]
    density: np.ndarray
    cp_mass: np.ndarray
    viscosity: np.ndarray
    thermal_conductivity: np.ndarray
    enthalpy_mass: np.ndarray
    net_production_rates: np.ndarray  # (points, species) [kmol/m3/s]
    inlet_enthalpy: float
    equilibrium_T: float
    equilibrium_Y: np.ndarray
    stats: dict = field(default_factory=dict)

    @property
    def velocity(self):
        return self.mass_flux/self.density


class _Banded:
    """LU of a block-tridiagonal matrix kept in LAPACK band storage."""

    def __init__(self, n, points):
        self.n, self.points = n, points
        self.kl = self.ku = 2*n-1
        self.ab = np.zeros((2*self.kl+self.ku+1, n*points), order='F')
        self.lu = self.piv = None

    def set_blocks(self, lower, diag, upper):
        """lower[i] = dR_i/dx_{i-1}, diag[i] = dR_i/dx_i, upper[i] = dR_i/dx_{i+1}."""
        n, N = self.n, self.points
        self.ab[:] = 0.
        shift = self.kl+self.ku
        r = np.arange(n)[:, None]
        c = np.arange(n)[None, :]
        for offset, blocks, first in ((-1, lower, 1), (0, diag, 0), (1, upper, 0)):
            last = N if offset <= 0 else N-1
            pts = np.arange(first, last)
            rows = pts[:, None, None]*n+r[None]
            cols = (pts[:, None, None]+offset)*n+c[None]
            self.ab[shift+rows-cols, cols] = blocks[first:last]

    def factor(self, diagonal_shift=None):
        ab = self.ab
        if diagonal_shift is not None:
            ab = ab.copy(order='F')
            ab[self.kl+self.ku] += diagonal_shift
        self.lu, self.piv, info = lapack.dgbtrf(ab, self.kl, self.ku, overwrite_ab=ab is not self.ab)
        if info != 0:
            raise FlameSolveError(f'Singular Jacobian (dgbtrf info={info})')

    def solve(self, rhs):
        x, info = lapack.dgbtrs(self.lu, self.kl, self.ku, rhs.reshape(-1, 1), self.piv)
        if info != 0:
            raise FlameSolveError('Banded solve failed')
        return x[:, 0]


# -- worker processes ----------------------------------------------------------
# One flame can spread its two expensive loops over processes: the Jacobian
# columns and the per-point property evaluation. Every column and every point
# is computed by the same code on the same numbers whichever process runs it,
# so the solution is bit-identical to the serial one. Processes rather than
# threads because Cantera holds the interpreter lock; started with "spawn" so
# Windows and Linux behave alike.
_WORKER = None
_SHARED = ('p', 'W', 'K', 'n', 'j', 'a', 'rho_u', 'hu', 'Yu', 'Yeq', 'sw')


def _gas_recipe(gas):
    import os
    source = getattr(gas, 'source', '')
    if source and (os.path.isfile(source) or not os.path.dirname(source)):
        return dict(source=source, name=gas.name, transport=gas.transport_model)
    import pickle
    return dict(pickled=pickle.dumps(gas))


def _worker_start(recipe, shared):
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
        gas.transport_model = recipe['transport']
    flame = object.__new__(StrainedPremixedFlame)
    flame.__dict__.update(shared)
    flame.gas = gas
    flame.pool = None
    flame.timeout = None
    flame.counts = dict(property_points=0)
    _WORKER = flame


def _worker_columns(grid, ipin, x, P, R0, variables):
    _WORKER.grid, _WORKER.ipin = grid, ipin
    return variables, _WORKER._jacobian_columns(x, P, R0, variables)


def _worker_props(x, transport):
    P = _WORKER._props(x, transport=transport, local=True)
    return P


class StrainedPremixedFlame:
    IM, IU, IT, IY = 0, 1, 2, 3
    T_BOUNDS = (150., 6000.)
    Y_FLOOR = -1e-6

    def __init__(self, gas, strain_rate, *, axisymmetric=True, slope=0.06, curve=0.12,
                 ratio=3., max_points=1500, rtol=1e-5, atol=1e-10, timeout=None, log=None,
                 flame_speed_guess=0.4, inlet_peclet=30., workers=1):
        """`gas` holds the fresh mixture state (T, p, Y) and a transport model."""
        if not np.isfinite(strain_rate) or strain_rate <= 0:
            raise ValueError('strain_rate must be finite and positive [1/s]')
        import cantera as ct
        self.gas = gas
        self.j = 2. if axisymmetric else 1.
        self.strain_rate = float(strain_rate)
        self.a = self.strain_rate/self.j
        self.slope, self.curve, self.ratio = slope, curve, ratio
        self.max_points = max_points
        if not np.isfinite(inlet_peclet) or inlet_peclet < 10.:
            raise ValueError('inlet_peclet must be at least 10 diffusion lengths')
        # extend below / target / trim above
        self.inlet_peclet = (inlet_peclet/1.2, float(inlet_peclet), 1.5*inlet_peclet)
        self.rtol, self.atol = rtol, atol
        self.log = log or (lambda message: None)
        self.started = time.monotonic()
        self.timeout = timeout
        self.Tu, self.p, self.Yu = gas.T, gas.P, gas.Y.copy()
        self.hu, self.rho_u = gas.enthalpy_mass, gas.density
        self.W = gas.molecular_weights.copy()
        self.K = gas.n_species
        self.n = self.K+3
        eq = ct.Solution(thermo=gas.thermo_model, kinetics='none', species=gas.species())
        eq.TPY = self.Tu, self.p, self.Yu
        eq.equilibrate('HP', rtol=1e-10, max_steps=5000)
        self.Teq, self.Yeq, self.rho_b = eq.T, eq.Y.copy(), eq.density
        span = self.Yeq-self.Yu
        norm = float(span@span)
        if norm < 1e-16:
            raise FlameSolveError('Fresh mixture is already at equilibrium; there is no flame to solve')
        self.sw = span/norm       # s = sw.(Y-Yu): 0 fresh, 1 equilibrium
        self.s0_guess = flame_speed_guess
        if isinstance(workers, bool) or not isinstance(workers, int) or workers < 1:
            raise ValueError('workers must be an integer >= 1')
        self.workers = workers
        self.pool = None
        self.counts = dict(jacobians=0, newton_steps=0, time_steps=0, refinements=0, property_points=0)

    # -- properties ---------------------------------------------------------
    def _check_time(self):
        if self.timeout is not None and time.monotonic()-self.started > self.timeout:
            raise TimeoutError(f'Flame solve exceeded {self.timeout:g} s')

    def _props(self, x, previous=None, idx=None, transport=True, local=False):
        """rho, cp, h, lambda, mu, W*wdot at the points idx (all when None)."""
        if self.pool is not None and not local and previous is None and len(x) >= 8*self.workers:
            return self._props_parallel(x, transport)
        gas, N = self.gas, len(x)
        if previous is None:
            P = dict(rho=np.empty(N), cp=np.empty(N), h=np.empty(N), lam=np.empty(N),
                     mu=np.empty(N), w=np.empty((N, self.K)))
        else:
            P = {key: value.copy() for key, value in previous.items()}
        points = range(N) if idx is None else idx
        T, Y = x[:, self.IT], x[:, self.IY:]
        rho, cp, h, lam, mu, w = P['rho'], P['cp'], P['h'], P['lam'], P['mu'], P['w']
        p = self.p
        for i in points:
            gas.set_unnormalized_mass_fractions(Y[i])
            gas.TP = T[i], p
            rho[i] = gas.density
            cp[i] = gas.cp_mass
            h[i] = gas.enthalpy_mass
            w[i] = gas.net_production_rates
            if transport:
                lam[i] = gas.thermal_conductivity
                mu[i] = gas.viscosity
        w[list(points) if idx is not None else slice(None)] *= self.W
        self.counts['property_points'] += len(points)
        return P

    def _props_parallel(self, x, transport):
        bounds = np.linspace(0, len(x), self.workers+1).astype(int)
        parts = [self.pool.submit(_worker_props, x[a:b], transport) for a, b in zip(bounds[:-1], bounds[1:])]
        parts = [part.result() for part in parts]
        self.counts['property_points'] += len(x)
        return {key: np.concatenate([part[key] for part in parts]) for key in parts[0]}

    # -- residual -----------------------------------------------------------
    def _residual(self, x, P, x_old=None, rdt=0.):
        g, N, ip = self.grid, len(self.grid), self.ipin
        m, U, Y = x[:, self.IM], x[:, self.IU], x[:, self.IY:]
        rho, cp, lam, mu = P['rho'], P['cp'], P['lam'], P['mu']
        R = np.empty_like(x)
        dx = np.diff(g)
        dxc = 0.5*(g[2:]-g[:-2])
        rhoD = lam/cp
        rhoD_h = 0.5*(rhoD[1:]+rhoD[:-1])
        mu_h = 0.5*(mu[1:]+mu[:-1])
        up = m[1:-1] > 0
        # species
        dY = (Y[1:]-Y[:-1])/dx[:, None]
        flux = rhoD_h[:, None]*dY
        conv = np.where(up[:, None], dY[:-1], dY[1:])
        R[1:-1, self.IY:] = -m[1:-1, None]*conv+(flux[1:]-flux[:-1])/dxc[:, None]+P['w'][1:-1]
        # momentum
        dU = (U[1:]-U[:-1])/dx
        R[1:-1, self.IU] = (-m[1:-1]*np.where(up, dU[:-1], dU[1:])+(mu_h[1:]*dU[1:]-mu_h[:-1]*dU[:-1])/dxc
                            - rho[1:-1]*U[1:-1]**2+self.rho_u*self.a**2)
        if rdt:
            R[1:-1, self.IY:] -= rdt*rho[1:-1, None]*(Y[1:-1]-x_old[1:-1, self.IY:])
            R[1:-1, self.IU] -= rdt*rho[1:-1]*(U[1:-1]-x_old[1:-1, self.IU])
        # energy: total enthalpy is the fresh-mixture enthalpy everywhere
        R[:, self.IT] = (P['h']-self.hu)/cp
        # continuity, integrated away from the pinned point
        rhoU = rho*U
        step = self.j*0.5*(rhoU[1:]+rhoU[:-1])*dx
        R[:ip, self.IM] = m[:ip]-m[1:ip+1]-step[:ip]
        R[ip+1:, self.IM] = m[ip+1:]-m[ip:-1]+step[ip:]
        R[ip, self.IM] = (Y[ip]-self.Yu)@self.sw-0.5
        # fresh side: inflow carries Yu; U is the potential-flow value
        R[0, self.IY:] = max(m[0], 0.)*(Y[0]-self.Yu)-flux[0]
        R[0, self.IU] = U[0]-self.a
        # burned side: beyond the stagnation plane equilibrium products flow in
        R[-1, self.IY:] = min(m[-1], 0.)*(Y[-1]-self.Yeq)-flux[-1]
        R[-1, self.IU] = U[-1]-U[-2]
        return R

    # -- Jacobian -----------------------------------------------------------
    def _jacobian(self, x, P):
        """Finite differences, three colour groups; transport properties lagged."""
        self._check_time()
        N, n = len(x), self.n
        R0 = self._residual(x, P)
        lower = np.zeros((N, n, n))
        diag = np.zeros((N, n, n))
        upper = np.zeros((N, n, n))
        if self.pool is None:
            pieces = [(np.arange(n), self._jacobian_columns(x, P, R0, np.arange(n)))]
        else:
            # m and U columns are cheap (no property evaluation): keep them here.
            cheap = np.arange(self.IT)
            shares = [np.arange(self.IT+k, n, self.workers) for k in range(self.workers)]
            futures = [self.pool.submit(_worker_columns, self.grid, self.ipin, x, P, R0, share)
                       for share in shares if len(share)]
            pieces = [(cheap, self._jacobian_columns(x, P, R0, cheap))]+[f.result() for f in futures]
            self.counts['property_points'] += (n-self.IT)*N
        for variables, (d, lo, up) in pieces:
            diag[:, :, variables], lower[:, :, variables], upper[:, :, variables] = d, lo, up
        if self.band is None or self.band.points != N:
            self.band = _Banded(n, N)
        self.band.set_blocks(lower, diag, upper)
        self.jac_rho = P['rho'].copy()
        self.jac_age = 0
        self.factored_rdt = None
        self.counts['jacobians'] += 1

    def _jacobian_columns(self, x, P, R0, variables):
        """dR/dx for the given unknowns at every point: (diag, lower, upper), each (N, n, len(variables))."""
        N, n = len(x), self.n
        lower = np.zeros((N, n, len(variables)))
        diag = np.zeros((N, n, len(variables)))
        upper = np.zeros((N, n, len(variables)))
        for column, v in enumerate(variables):
            thermo = v >= self.IT
            for group in range(3):
                idx = np.arange(group, N, 3)
                if not len(idx):
                    continue
                xp = x.copy()
                base = x[idx, v]
                if v == self.IT:
                    delta = 1e-6*base
                elif v >= self.IY:
                    delta = np.maximum(1e-6*np.abs(base), 1e-10)
                elif v == self.IM:
                    delta = 1e-6*np.abs(base)+1e-7*self.rho_u
                else:
                    delta = 1e-6*np.abs(base)+1e-6*self.a
                xp[idx, v] = base+delta
                Pp = self._props(xp, P, idx, transport=False) if thermo else P
                dR = self._residual(xp, Pp)-R0
                diag[idx, :, column] = dR[idx]/delta[:, None]
                lo = idx[idx+1 < N]     # rows idx+1 depend on column idx
                lower[lo+1, :, column] = dR[lo+1]/delta[:len(lo), None]
                hi = idx[idx >= 1]
                upper[hi-1, :, column] = dR[hi-1]/delta[len(idx)-len(hi):, None]
        return diag, lower, upper

    def _factor(self, rdt):
        if self.factored_rdt == rdt:
            return
        shift = None
        if rdt:
            shift = np.zeros((len(self.grid), self.n))
            shift[1:-1, self.IU] = -rdt*self.jac_rho[1:-1]
            shift[1:-1, self.IY:] = -rdt*self.jac_rho[1:-1, None]
            shift = shift.ravel()
        self.band.factor(shift)
        self.factored_rdt = rdt

    # -- Newton -------------------------------------------------------------
    def _weights(self, x):
        w = self.rtol*np.mean(np.abs(x), axis=0)+self.atol
        w[self.IM] += self.rtol*self.rho_u*1e-3
        w[self.IT] = self.rtol*np.mean(x[:, self.IT])
        w[self.IU] += self.rtol*self.a
        return w

    def _norm(self, step, w):
        return float(np.sqrt(np.mean((step/w)**2)))

    def _bound_factor(self, x, step):
        """Largest fraction of the step that keeps T and Y inside their bounds.

        Mass fractions already resting on the floor do not limit the step; they
        are clipped back onto it in _advance.
        """
        f = 1.
        Y, dY = x[:, self.IY:], step[:, self.IY:]
        room = Y-self.Y_FLOOR
        mask = (Y+dY < self.Y_FLOOR) & (room > 1e-9)
        if mask.any():
            f = min(f, float(np.min(room[mask]/-dY[mask])))
        T, dT = x[:, self.IT], step[:, self.IT]
        for bound, mask in ((self.T_BOUNDS[0], T+dT < self.T_BOUNDS[0]), (self.T_BOUNDS[1], T+dT > self.T_BOUNDS[1])):
            if mask.any():
                f = min(f, float(np.min((bound-T[mask])/dT[mask]).clip(0., 1.)))
        # a single Newton update of T beyond a few hundred K is outside the linear range
        biggest = float(np.max(np.abs(dT)))
        if biggest > 400.:
            f = min(f, 400./biggest)
        return f

    def _advance(self, x, step):
        x1 = x+step
        np.maximum(x1[:, self.IY:], self.Y_FLOOR, out=x1[:, self.IY:])
        return x1

    def _newton(self, x, P, x_old=None, rdt=0., max_iterations=40):
        """Damped Newton. Returns (x, P) or None when it does not converge."""
        w = self._weights(x)
        shape = x.shape
        carried = None   # the accepted trial's Newton step is the next iteration's step
        for _ in range(max_iterations):
            self._check_time()
            if self.band is None or self.band.points != len(x) or self.jac_age > self.max_jac_age:
                self._jacobian(x, P)
                carried = None
            self._factor(rdt)
            self.jac_age += 1
            if carried is None:
                R = self._residual(x, P, x_old, rdt)
                step0 = -self.band.solve(R.ravel()).reshape(shape)
            else:
                step0, carried = carried, None
            s0 = self._norm(step0, w)
            if not np.isfinite(s0):
                return None
            if s0 < 1.:
                x = self._advance(x, step0)
                return x, self._props(x)
            fbound = self._bound_factor(x, step0)
            if fbound < 1e-10:
                return None
            accepted = False
            damp = 1.
            for _ in range(8):
                x1 = self._advance(x, fbound*damp*step0)
                P1 = self._props(x1)
                R1 = self._residual(x1, P1, x_old, rdt)
                step1 = -self.band.solve(R1.ravel()).reshape(shape)
                s1 = self._norm(step1, w)
                if np.isfinite(s1) and (s1 < 1. or s1 < s0):
                    accepted = True
                    break
                damp /= np.sqrt(2.)
            self.counts['newton_steps'] += 1
            if not accepted:
                if self.jac_age > 1:
                    self._jacobian(x, P)   # stale Jacobian: refresh and try again
                    continue
                return None
            x, P, carried = x1, P1, step1
            if s1 < 1.:
                return x, P
        return None

    # -- grid ---------------------------------------------------------------
    def _initial(self):
        """tanh progress profile at the pin on a grid stretched away from it."""
        gas = self.gas
        gas.TPY = self.Tu, self.p, self.Yu
        alpha_u = gas.thermal_conductivity/(gas.cp_mass*self.rho_u)
        delta = float(np.clip(3.*alpha_u/self.s0_guess, 2e-6, 2e-3))
        m_pin = self.rho_u*self.s0_guess
        U_b = self.a*np.sqrt(self.rho_u/self.rho_b)
        x_stag = m_pin/(self.j*self.rho_b*U_b)
        mixing = np.sqrt(alpha_u*(self.Teq/self.Tu)**1.7/U_b)
        right_end = 1.5*x_stag+6.*mixing
        left_end = 40.*delta

        def side(end):
            pts, pos, step = [], 0., delta/4.
            while pos < end:
                pos += step
                pts.append(pos)
                if pos > 8.*delta:
                    step *= 1.25
            return np.array(pts)
        left, right = side(left_end), side(right_end)
        grid = np.r_[-left[::-1], 0., right]
        ipin = len(left)
        s = 0.5*(1.+np.tanh(grid/delta))
        x = np.empty((len(grid), self.n))
        x[:, self.IY:] = self.Yu+s[:, None]*(self.Yeq-self.Yu)
        x[:, self.IT] = self.Tu+s*(self.Teq-self.Tu)
        self.grid, self.ipin = grid, ipin
        x = self._project_temperature(x)
        P = self._props(x)
        x[:, self.IU] = self.a*np.sqrt(self.rho_u/P['rho'])
        x[:, self.IM] = self._integrate_mass_flux(x, P, m_pin)
        return x, P

    def _integrate_mass_flux(self, x, P, m_pin):
        rhoU = P['rho']*x[:, self.IU]
        step = self.j*0.5*(rhoU[1:]+rhoU[:-1])*np.diff(self.grid)
        ip = self.ipin
        m = np.empty(len(self.grid))
        m[ip] = m_pin
        m[ip+1:] = m_pin-np.cumsum(step[ip:])
        m[:ip] = m_pin+np.cumsum(step[:ip][::-1])[::-1]
        return m

    def _project_temperature(self, x):
        """Pointwise Newton on h(T, Y) = h_u."""
        gas = self.gas
        x = x.copy()
        for i in range(len(x)):
            gas.set_unnormalized_mass_fractions(x[i, self.IY:])
            T = x[i, self.IT]
            for _ in range(50):
                gas.TP = T, self.p
                dT = (self.hu-gas.enthalpy_mass)/gas.cp_mass
                T = float(np.clip(T+np.clip(dT, -300., 300.), *self.T_BOUNDS))
                if abs(dT) < 1e-9*T:
                    break
            x[i, self.IT] = T
        return x

    def _refine(self, x):
        """Cantera-like slope / curvature / ratio criteria; returns new grid or None."""
        g = self.grid
        dx = np.diff(g)
        need = np.zeros(len(dx), bool)
        components = [self.IT, self.IU]+[self.IY+k for k in range(self.K)]
        for comp in components:
            f = x[:, comp]
            span = np.ptp(f)
            if span < (1e-4 if comp >= self.IY else 1e-3*max(abs(f).max(), 1e-30)):
                continue
            df = np.diff(f)
            need |= np.abs(df) > self.slope*span
            slope = df/dx
            sspan = np.ptp(slope)
            if sspan > 1e-12*max(abs(slope).max(), 1e-300):
                bend = np.abs(np.diff(slope)) > self.curve*sspan
                need[:-1] |= bend
                need[1:] |= bend
        ratio = dx[1:]/dx[:-1]
        need[1:] |= ratio > self.ratio
        need[:-1] |= ratio < 1./self.ratio
        need &= dx > 2e-9
        if not need.any():
            return None
        if len(g)+need.sum() > self.max_points:
            self.log(f'  Refinement stopped at the {self.max_points}-point limit')
            return None
        return np.sort(np.r_[g, 0.5*(g[1:]+g[:-1])[need]])

    def _regrid(self, x, new_grid):
        old = self.grid
        xn = np.column_stack([np.interp(new_grid, old, x[:, c]) for c in range(self.n)])
        self.grid = new_grid
        self.ipin = int(np.argmin(np.abs(new_grid)))
        self.band = None
        return xn

    def _extend(self, x, P):
        """Grow the domain when a boundary is not yet in uniform gas. Returns x or None."""
        g = self.grid
        m = x[:, self.IM]
        changed = False
        # Fresh side: the inlet sits a fixed number of diffusion lengths upstream of
        # the flame (Peclet number from inlet to pin). Fresh gas that reacts on its
        # own (low-temperature chemistry of a preheated mixture) would otherwise make
        # the result depend on how long the gas is given before it meets the flame.
        ip = self.ipin
        rhoD = P['lam']/P['cp']
        peclet = np.r_[0., np.cumsum((0.5*(m[1:ip+1]/rhoD[1:ip+1]+m[:ip]/rhoD[:ip])*np.diff(g[:ip+1]))[::-1])][::-1]
        if peclet[0] < self.inlet_peclet[0]:
            step = g[1]-g[0]
            extra = []
            pos, flux, pe = g[0], m[0], peclet[0]
            while pe < self.inlet_peclet[1] and len(extra) < 200:
                step *= 1.4
                pos -= step
                flux += self.j*self.rho_u*self.a*step
                pe += flux/rhoD[0]*step
                extra.append((pos, flux))
            extra = np.array(extra[::-1])
            block = np.tile(x[0], (len(extra), 1))
            block[:, self.IM] = extra[:, 1]
            g = np.r_[extra[:, 0], g]
            x = np.vstack([block, x])
            changed = True
        elif peclet[min(2, ip)] > self.inlet_peclet[2]:
            first = int(np.searchsorted(-peclet, -self.inlet_peclet[1]))-1
            first = max(first, 0)
            if first > 0:
                g, x, m = g[first:], x[first:], m[first:]
                changed = True
        # Burned side: the same rule, counted from the stagnation plane into the
        # equilibrium-product inflow.
        rhoD = P['lam'][-1]/P['cp'][-1]
        rhoU = P['rho'][-1]*x[-1, self.IU]
        m = x[:, self.IM]
        inflow = np.maximum(-m, 0.)
        peclet = np.r_[0., np.cumsum(0.5*(inflow[1:]+inflow[:-1])/rhoD*np.diff(g))]
        if peclet[-1] < self.inlet_peclet[0]:
            step = g[-1]-g[-2]
            extra = []
            pos, flux, pe = g[-1], m[-1], peclet[-1]
            while pe < self.inlet_peclet[1] and len(extra) < 200:
                step *= 1.4
                pos += step
                flux -= self.j*rhoU*step
                pe += max(-flux, 0.)/rhoD*step
                extra.append((pos, flux))
            extra = np.array(extra)
            block = np.tile(x[-1], (len(extra), 1))
            block[:, self.IM] = extra[:, 1]
            g = np.r_[g, extra[:, 0]]
            x = np.vstack([x, block])
            changed = True
        elif peclet[-3] > self.inlet_peclet[2]:
            last = int(np.searchsorted(peclet, self.inlet_peclet[1]))+1
            if last < len(g):
                g, x = g[:last], x[:last]
                changed = True
        if not changed:
            return None
        self.grid = g
        self.ipin = int(np.argmin(np.abs(g)))
        self.band = None
        return x

    # -- driver -------------------------------------------------------------
    def _steady(self, x, P):
        """Newton, with pseudo-time stepping whenever Newton does not converge."""
        dt = self.dt_start
        steps = 10
        while True:
            result = self._newton(x, P)
            if result is not None:
                return result
            self.band = None if self.band is not None and self.band.points != len(x) else self.band
            done = 0
            failures = 0
            while done < steps:
                self._check_time()
                result = self._newton(x, P, x_old=x, rdt=1./dt, max_iterations=12)
                if result is None:
                    failures += 1
                    dt *= 0.5
                    if dt < 1e-14:
                        raise FlameSolveError('Pseudo-time step underflow; no converged flame')
                    if self.jac_age > 0:
                        self._jacobian(x, P)
                    continue
                x, P = result
                done += 1
                self.counts['time_steps'] += 1
                dt = min(dt*1.5, 1e-2)
            self.log(f'  {done} pseudo-time steps, dt={dt:.3g} s, points={len(x)}')
            steps = min(steps+5, 40)

    def solve(self):
        if self.workers == 1:
            return self._solve()
        import multiprocessing
        from concurrent.futures import ProcessPoolExecutor
        shared = {key: getattr(self, key) for key in _SHARED}
        with ProcessPoolExecutor(max_workers=self.workers, mp_context=multiprocessing.get_context('spawn'),
                                 initializer=_worker_start, initargs=(_gas_recipe(self.gas), shared)) as pool:
            self.pool = pool
            try:
                return self._solve()
            finally:
                self.pool = None

    def _solve(self):
        self.band = None
        self.jac_age = 0
        self.max_jac_age = 12
        self.dt_start = 1e-6
        x, P = self._initial()
        for cycle in range(200):
            x, P = self._steady(x, P)
            extended = self._extend(x, P)
            if extended is not None:
                x = extended
                P = self._props(x)
                self.log(f'  Domain extended to [{self.grid[0]:.3e}, {self.grid[-1]:.3e}] m')
                continue
            new_grid = self._refine(x)
            if new_grid is None:
                break
            x = self._regrid(x, new_grid)
            P = self._props(x)
            self.counts['refinements'] += 1
            self.log(f'  Refined to {len(new_grid)} points')
        else:
            raise FlameSolveError('Grid refinement did not terminate')
        x = self._project_temperature(x)
        P = self._props(x)
        residual = self._residual(x, P)
        Y = x[:, self.IY:]
        s = (Y-self.Yu)@self.sw
        m = x[:, self.IM]
        stats = dict(self.counts)
        stats.update(points=len(x), seconds=time.monotonic()-self.started, workers=self.workers,
                     strain_rate_s_inv=self.strain_rate,
                     mass_flux_at_flame_kg_m2_s=float(m[self.ipin]),
                     reference_flame_speed_m_s=float(m[self.ipin]/self.rho_u),
                     consumption_speed_m_s=float(self._consumption_speed(P)),
                     max_enthalpy_error_J_kg=float(np.max(np.abs(P['h']-self.hu))),
                     max_relative_enthalpy_error=float(np.max(np.abs(P['h']-self.hu))/max(abs(self.hu), 1e5)),
                     max_mass_fraction_sum_error=float(np.max(np.abs(Y.sum(axis=1)-1.))),
                     min_mass_fraction=float(Y.min()),
                     burned_T_error_K=float(x[-1, self.IT]-self.Teq),
                     progress_fresh=float(s[0]), progress_burned=float(s[-1]),
                     species_residual_max=float(np.max(np.abs(residual[1:-1, self.IY:]))),
                     domain_m=[float(self.grid[0]), float(self.grid[-1])])
        return FlameResult(grid=self.grid.copy(), T=x[:, self.IT].copy(), Y=np.clip(Y, 0., None),
                           mass_flux=m.copy(), U=x[:, self.IU].copy(), density=P['rho'], cp_mass=P['cp'],
                           viscosity=P['mu'], thermal_conductivity=P['lam'], enthalpy_mass=P['h'],
                           net_production_rates=P['w']/self.W, inlet_enthalpy=self.hu,
                           equilibrium_T=self.Teq, equilibrium_Y=self.Yeq, stats=stats)

    def _consumption_speed(self, P):
        """Integral of the progress source across the flame over rho_u (C_b - C_u)."""
        source = P['w']@self.sw
        return np.trapezoid(source, self.grid)/self.rho_u if hasattr(np, 'trapezoid') else np.trapz(source, self.grid)/self.rho_u


def solve_strained_premixed_flame(gas, strain_rate, **options):
    """Solve the flame for the fresh state held by `gas`; see StrainedPremixedFlame."""
    return StrainedPremixedFlame(gas, strain_rate, **options).solve()
