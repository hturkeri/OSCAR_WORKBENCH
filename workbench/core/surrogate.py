"""Vekil model tabanlı (Bayesçi) optimizasyon çekirdeği: Qt'siz, yalnız numpy + scipy.

Pahalı değerlendirmeler (CFD, saatler) için: az sayıda değerlendirmeyle kısıtlı optimum. Parçalar:

* ``maximin_lhs``: [0,1]^d'de maksimin Latin hiperküp (tohumlu, deterministik).
* ``GP``: Gaussian process regresyonu, Matern-5/2 ARD çekirdeği, sabit ortalama, gürültü (nugget). Hiperparametreler
  log marjinal olabilirliğin L-BFGS-B ile maksimizasyonundan (tohumlu yeniden başlatmalar).
* ``expected_improvement`` / ``prob_feasible``: edinim fonksiyonları (en küçükleme yönünde).
* ``acquisition``: amaç GP'si EI × kısıtların sağlanma olasılığı; uygun nokta yoksa yalnız sağlanma olasılığı.
* ``propose``: edinim fonksiyonunun en büyüğü (geniş rastgele havuz + en iyi noktaların çevresi + diferansiyel evrim),
  sıralı aday listesi döndürür. Izgaraya oturtma ve uygunluk (ön süzgeç) çağıranın işidir.
* ``kriging_believer``: toplu (batch) öneri için GP'ye tahmin değerini gözlem gibi ekler.

Bütün rastgelelik ``numpy.random.default_rng(seed)`` üzerindendir: aynı veri ve aynı tohum aynı adayları verir.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Sequence

import numpy as np
from scipy.linalg import cho_factor, cho_solve
from scipy.optimize import differential_evolution, minimize
from scipy.stats import norm

SQ5 = math.sqrt(5.0)


# --------------------------------------------------------------------------- örnekleme

def maximin_lhs(n: int, d: int, seed: int = 0, tries: int = 200) -> np.ndarray:
    """n x d maksimin LHS ([0,1]); ``tries`` rastgele LHS içinden en küçük ikili uzaklığı en büyük olan."""
    rng = np.random.default_rng(seed)
    best, best_d = None, -1.0
    for _ in range(max(1, tries)):
        u = (np.argsort(rng.random((n, d)), axis=0) + rng.random((n, d))) / n
        if n > 1:
            diff = u[:, None, :] - u[None, :, :]
            dist = np.sqrt((diff ** 2).sum(-1))
            dmin = dist[np.triu_indices(n, 1)].min()
        else:
            dmin = 0.0
        if dmin > best_d:
            best, best_d = u, dmin
    return best


# --------------------------------------------------------------------------- Gaussian process

def _matern52(X1: np.ndarray, X2: np.ndarray, ls: np.ndarray, var: float) -> np.ndarray:
    d = np.sqrt(np.maximum((((X1[:, None, :] - X2[None, :, :]) / ls) ** 2).sum(-1), 0.0))
    return var * (1.0 + SQ5 * d + 5.0 / 3.0 * d * d) * np.exp(-SQ5 * d)


@dataclass
class GP:
    """Matern-5/2 ARD GP. Girdiler [0,1]^d, çıktı içeride standartlaştırılır."""
    noise_floor: float = 1e-6
    restarts: int = 4
    seed: int = 0
    X: np.ndarray = field(default=None, repr=False)
    y: np.ndarray = field(default=None, repr=False)
    theta: np.ndarray = field(default=None, repr=False)       # log [ls_1..ls_d, var, noise]

    def _unpack(self, th: np.ndarray):
        d = self.X.shape[1]
        return np.exp(th[:d]), float(np.exp(th[d])), float(np.exp(th[d + 1])) + self.noise_floor

    def _nll(self, th: np.ndarray) -> float:
        ls, var, noise = self._unpack(th)
        K = _matern52(self.X, self.X, ls, var) + noise * np.eye(len(self.X))
        try:
            c = cho_factor(K, lower=True)
        except np.linalg.LinAlgError:
            return 1e25
        a = cho_solve(c, self._ys)
        return float(0.5 * self._ys @ a + np.log(np.diag(c[0])).sum() + 0.5 * len(self.X) * math.log(2 * math.pi))

    def fit(self, X: Sequence, y: Sequence) -> "GP":
        self.X = np.asarray(X, float)
        y = np.asarray(y, float)
        self._mu, self._sd = float(y.mean()), float(y.std()) or 1.0
        self._ys = (y - self._mu) / self._sd
        self.y = y
        d = self.X.shape[1]
        rng = np.random.default_rng(self.seed)
        lo = np.r_[np.full(d, math.log(0.03)), math.log(0.05), math.log(1e-8)]
        hi = np.r_[np.full(d, math.log(5.0)), math.log(20.0), math.log(0.5)]
        starts = [np.r_[np.full(d, math.log(0.3)), 0.0, math.log(1e-4)]]
        starts += [lo + rng.random(d + 2) * (hi - lo) for _ in range(max(0, self.restarts - 1))]
        best = None
        for s in starts:
            r = minimize(self._nll, s, method="L-BFGS-B", bounds=list(zip(lo, hi)), options={"maxiter": 200})
            if best is None or r.fun < best.fun:
                best = r
        self.theta = best.x
        ls, var, noise = self._unpack(self.theta)
        K = _matern52(self.X, self.X, ls, var) + noise * np.eye(len(self.X))
        self._c = cho_factor(K, lower=True)
        self._alpha = cho_solve(self._c, self._ys)
        return self

    def predict(self, Xs: Sequence) -> tuple[np.ndarray, np.ndarray]:
        """(ortalama, standart sapma), gerçek ölçekte."""
        Xs = np.atleast_2d(np.asarray(Xs, float))
        ls, var, _noise = self._unpack(self.theta)
        Ks = _matern52(Xs, self.X, ls, var)
        mu = Ks @ self._alpha
        v = cho_solve(self._c, Ks.T)
        s2 = np.maximum(var - (Ks * v.T).sum(1), 1e-12)
        return self._mu + self._sd * mu, self._sd * np.sqrt(s2)

    def lengthscales(self) -> np.ndarray:
        return self._unpack(self.theta)[0]


def kriging_believer(gp: GP, x: Sequence[float]) -> GP:
    """Tahmini gözlem gibi ekleyip hiperparametreleri koruyarak yeniden koşullandır (toplu öneri için)."""
    x = np.atleast_2d(np.asarray(x, float))
    mu, _ = gp.predict(x)
    g = GP(noise_floor=gp.noise_floor, restarts=gp.restarts, seed=gp.seed)
    g.X = np.vstack([gp.X, x])
    g.y = np.r_[gp.y, mu]
    g._mu, g._sd = gp._mu, gp._sd
    g._ys = (g.y - g._mu) / g._sd
    g.theta = gp.theta
    ls, var, noise = g._unpack(g.theta)
    K = _matern52(g.X, g.X, ls, var) + noise * np.eye(len(g.X))
    g._c = cho_factor(K, lower=True)
    g._alpha = cho_solve(g._c, g._ys)
    return g


# --------------------------------------------------------------------------- edinim

def expected_improvement(mu: np.ndarray, sd: np.ndarray, best: float, xi: float = 0.0) -> np.ndarray:
    """En küçükleme yönünde EI."""
    sd = np.maximum(sd, 1e-12)
    z = (best - mu - xi) / sd
    return (best - mu - xi) * norm.cdf(z) + sd * norm.pdf(z)


def prob_feasible(mu: np.ndarray, sd: np.ndarray, op: str, lim: float) -> np.ndarray:
    sd = np.maximum(sd, 1e-12)
    if op in ("<=", "<"):
        return norm.cdf((lim - mu) / sd)
    if op in (">=", ">"):
        return norm.cdf((mu - lim) / sd)
    raise ValueError(f"Kısıt işleci desteklenmiyor: {op}")


@dataclass
class Models:
    """Amaç (en küçüklenecek, işaret çağıranda) + kısıt GP'leri ve mevcut en iyi uygun değer."""
    objective: GP | None
    constraints: list[tuple[GP, str, float]]
    best: float | None                     # en iyi uygun amaç değeri (None: henüz uygun nokta yok)


def acquisition(models: Models, X: np.ndarray) -> np.ndarray:
    X = np.atleast_2d(X)
    pf = np.ones(len(X))
    for gp, op, lim in models.constraints:
        m, s = gp.predict(X)
        pf *= prob_feasible(m, s, op, lim)
    if models.best is None or models.objective is None:
        return pf
    m, s = models.objective.predict(X)
    return expected_improvement(m, s, models.best) * pf


def propose(models: Models, d: int, seed: int, X_known: np.ndarray, n_pool: int = 4000,
            n_out: int = 16, de: bool = True) -> np.ndarray:
    """Edinim fonksiyonuna göre sıralı aday listesi ([0,1]^d, en iyi önce).

    Havuz: rastgele noktalar + bilinen noktaların (en iyi 5 edinim değerli) çevresinde Gauss pertürbasyonlar
    + (de=True ise) diferansiyel evrim sonucu. Bilinen noktalara 1e-6'dan yakın adaylar elenir.
    """
    rng = np.random.default_rng(seed)
    pool = [rng.random((n_pool, d))]
    if len(X_known):
        a_known = acquisition(models, X_known)
        top = X_known[np.argsort(-a_known)[:5]]
        for x in top:
            pool.append(np.clip(x + 0.05 * rng.standard_normal((n_pool // 10, d)), 0, 1))
    P = np.vstack(pool)
    if de:
        # vektörel: fonksiyon (d, S) dizisi alır, S uzunluğunda değer döndürür (tek tek çağırmaktan ~50x hızlı)
        r = differential_evolution(lambda U: -acquisition(models, np.atleast_2d(U.T)), [(0.0, 1.0)] * d,
                                   seed=seed, maxiter=60, popsize=12, tol=1e-8, polish=False,
                                   vectorized=True, updating="deferred")
        P = np.vstack([P, r.x[None, :]])
    a = acquisition(models, P)
    order = np.argsort(-a, kind="stable")
    out: list[np.ndarray] = []
    for i in order:
        x = P[i]
        if len(X_known) and np.min(np.abs(X_known - x).max(1)) < 1e-6:
            continue
        if any(np.abs(o - x).max() < 1e-3 for o in out):
            continue
        out.append(x)
        if len(out) >= n_out:
            break
    return np.array(out)


def fit_models(X: np.ndarray, obj: np.ndarray | None, cons: Sequence[tuple[np.ndarray, str, float]],
               feasible: np.ndarray, seed: int) -> Models:
    """X: değerlendirilmiş (başarılı) noktalar; obj: en küçüklenecek değerler; cons: (değerler, işleç, sınır)."""
    cgps = [(GP(seed=seed + 1 + i).fit(X, v), op, lim) for i, (v, op, lim) in enumerate(cons)]
    ogp = GP(seed=seed).fit(X, obj) if obj is not None else None
    best = float(np.min(obj[feasible])) if obj is not None and feasible.any() else None
    return Models(ogp, cgps, best)

