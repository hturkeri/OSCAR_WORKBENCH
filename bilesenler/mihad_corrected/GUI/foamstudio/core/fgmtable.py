"""Read-only access to a prepared FGM PDF table (``constant/table.npz``).

Only numpy is needed, so the GUI can convert Fluent-style boundary inputs
(temperature, mean mixture fraction, variance, normalized progress variable)
into the variables the FGM solvers transport (physical C and absolute
enthalpy ha) without Cantera.  The same conventions as the FGM library are
used:

* ``g = Zvar / (Z (1 - Z))`` (0 at the pure streams)
* ``c = (C - C_u) / (C_b - C_u)``
* the absolute enthalpy at a temperature follows from the T(eta) curve of the
  table at fixed (Z, g, c) - the solver performs the same inversion for fixed
  temperature boundaries at run time.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

AXES = ("Zmean", "Zseg", "c", "eta")


def pressures_match(table_pressure: float, operating_pressure: float) -> bool:
    """Allow nearest-Pa input rounding, not the solver's physical pressure range."""
    return (math.isfinite(table_pressure) and math.isfinite(operating_pressure)
            and table_pressure > 0 and operating_pressure > 0
            and math.isclose(table_pressure, operating_pressure, rel_tol=1e-8, abs_tol=0.5))


class TableError(ValueError):
    pass


def validate_zseg(axis) -> np.ndarray:
    """Mirror the solver's normalized variance contract without loading Cantera."""
    message = ("Normalized variance (Zseg) must be finite, strictly increasing, "
               "and include both endpoints 0 and 1.")
    try:
        g = np.asarray(axis, dtype=float)
    except (TypeError, ValueError, OverflowError) as exc:
        raise TableError(message) from exc
    if (g.ndim != 1 or g.size < 2 or not np.isfinite(g).all()
            or g[0] != 0 or g[-1] != 1 or np.any(np.diff(g) <= 0)):
        raise TableError(message)
    return g


def _bracket(axis: np.ndarray, x: float) -> tuple[int, float]:
    n = len(axis)
    if n == 1:
        return 0, 0.0
    if x <= axis[0]:
        return 0, 0.0
    if x >= axis[-1]:
        return n - 2, 1.0
    i = int(np.searchsorted(axis, x, side="right") - 1)
    i = min(max(i, 0), n - 2)
    d = axis[i + 1] - axis[i]
    return i, float((x - axis[i]) / d) if d > 0 else 0.0


@dataclass
class TableSummary:
    shape: tuple
    pressure: float
    t_min: float
    t_max: float
    fuel: str
    oxidizer: str
    progress: str
    mechanism: str
    z_st: float | None
    species: list
    columns: int


class FGMTable:
    def __init__(self, npz: str | Path, metadata: str | Path | None = None):
        self.path = Path(npz)
        if not self.path.is_file():
            raise TableError(f"FGM table not found: {self.path}")
        with np.load(self.path, allow_pickle=False) as a:
            self.axes = [validate_zseg(a[k]) if k == "Zseg" else np.asarray(a[k], dtype=float)
                         for k in AXES]
            self.names = [str(x) for x in a["columns"]]
            self.values = np.asarray(a["values"], dtype=float)
        shape = tuple(len(x) for x in self.axes)
        if self.values.shape != (*shape, len(self.names)):
            raise TableError("Inconsistent FGM table shape")
        self.meta: dict = {}
        mp = Path(metadata) if metadata else self.path.with_name("tableMetadata.json")
        if not mp.is_file():
            mp = self.path.with_name("metadata.json")
        if mp.is_file():
            try:
                self.meta = json.loads(mp.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                self.meta = {}
        self._idx = {n: i for i, n in enumerate(self.names)}

    # ------------------------------------------------------------------ #
    @staticmethod
    def find(case_dir: str | Path) -> "FGMTable | None":
        p = Path(case_dir) / "constant" / "table.npz"
        if p.is_file():
            try:
                return FGMTable(p)
            except (TableError, OSError, KeyError, ValueError):
                return None
        return None

    def col(self, name: str) -> int:
        if name not in self._idx:
            raise TableError(f"Field '{name}' missing in the FGM table")
        return self._idx[name]

    def at(self, z: float, g: float, c: float, eta: float) -> np.ndarray:
        """Multilinear interpolation of all table columns."""
        pts = (z, g, c, eta)
        idx_w = [_bracket(ax, float(x)) for ax, x in zip(self.axes, pts)]
        out = np.zeros(self.values.shape[4])
        for corner in range(16):
            w = 1.0
            sl = []
            for d in range(4):
                i, t = idx_w[d]
                bit = (corner >> d) & 1
                if len(self.axes[d]) == 1:
                    if bit:
                        w = 0.0
                        break
                    sl.append(0)
                    continue
                w *= t if bit else (1.0 - t)
                sl.append(i + bit)
            if w == 0.0:
                continue
            out += w * self.values[tuple(sl)]
        return out

    # ------------------------------------------------------------------ #
    @staticmethod
    def segregation(z: float, zvar: float) -> float:
        zz = min(max(z, 0.0), 1.0)
        vm = zz * (1.0 - zz)
        return float(min(max(zvar / vm, 0.0), 1.0)) if vm > 1e-14 else 0.0

    def progress_bounds(self, z: float, zvar: float = 0.0) -> tuple[float, float]:
        g = self.segregation(z, zvar)
        row = self.at(z, g, 0.0, 0.0)
        return float(row[self.col("C_u")]), float(row[self.col("C_b")])

    def physical_progress(self, z: float, zvar: float, c: float) -> float:
        """Physical (unnormalized) C for a normalized progress variable c."""
        cu, cb = self.progress_bounds(z, zvar)
        c = min(max(c, 0.0), 1.0)
        return cu + c * (cb - cu)

    def normalized(self, z: float, zvar: float, C: float) -> float:
        cu, cb = self.progress_bounds(z, zvar)
        if cb - cu <= 1e-14:
            return 0.0
        return float(min(max((C - cu) / (cb - cu), 0.0), 1.0))

    def temperature_range(self, z: float, zvar: float, c: float) -> tuple[float, float]:
        g = self.segregation(z, zvar)
        ti = self.col("T_K")
        ts = [self.at(z, g, c, e)[ti] for e in self.axes[3]]
        return float(min(ts)), float(max(ts))

    def enthalpy(self, T: float, z: float, zvar: float = 0.0, c: float = 0.0,
                 label: str = "") -> float:
        """Absolute enthalpy ha [J/kg] of a state given its temperature."""
        if not (0.0 <= z <= 1.0):
            raise TableError(f"{label}: mean mixture fraction must be in [0, 1]")
        if zvar < 0 or zvar > z * (1 - z) + 1e-14:
            raise TableError(f"{label}: mixture fraction variance must be in [0, Z(1-Z)] "
                             f"= [0, {z * (1 - z):.4g}]")
        g = self.segregation(z, zvar)
        ti, hi = self.col("T_K"), self.col("h_J_kg")
        rows = np.array([self.at(z, g, c, e) for e in self.axes[3]])
        ts, hs = rows[:, ti], rows[:, hi]
        if not math.isfinite(T) or not np.isfinite(ts).all() or not np.isfinite(hs).all():
            raise TableError(f"{label}: nonfinite temperature or enthalpy in the FGM lookup.")
        if np.any(np.diff(ts) < -1e-7):
            raise TableError(f"{label}: nonmonotone FGM temperature T(eta) at Z = {z:g}, c = {c:g}.")
        # FGMTable::enthalpyAtTemperature uses the first matching interval
        # in eta order and its left endpoint on a degenerate cooling branch.
        for i, (ta, tb) in enumerate(zip(ts, ts[1:])):
            if ta - 1e-6 <= T <= tb + 1e-6:
                fraction = min(max((T - ta) / (tb - ta), 0.0), 1.0) if tb - ta > 1e-10 else 0.0
                return float(hs[i] + fraction * (hs[i + 1] - hs[i]))
        raise TableError(f"{label}: T = {T:g} K is outside the FGM table range "
                         f"[{ts.min():.1f}, {ts.max():.1f}] K at Z = {z:g}, c = {c:g}. "
                         "Increase the temperature rise / lower the minimum temperature "
                         "of the flamelets or change the condition.")

    def temperature(self, z: float, zvar: float, c: float, eta: float = 0.0) -> float:
        g = self.segregation(z, zvar)
        return float(self.at(z, g, c, eta)[self.col("T_K")])

    def state(self, T: float, z: float, zvar: float, c: float, label: str = "") -> dict:
        """Fluent inputs -> transported FGM variables."""
        return {"Zmean": z, "Zvar": zvar, "C": self.physical_progress(z, zvar, c),
                "ha": self.enthalpy(T, z, zvar, c, label), "T": T}

    # ------------------------------------------------------------------ #
    @property
    def config(self) -> dict:
        return (self.meta.get("source_metadata") or {}).get("config", {})

    @property
    def species(self) -> list[str]:
        return [n[2:] for n in self.names if n.startswith("Y_")]

    def summary(self) -> TableSummary:
        cfg = self.config
        ti = self.col("T_K")
        tv = self.values[..., ti]
        return TableSummary(tuple(len(a) for a in self.axes), float(cfg.get("pressure", 0) or 0),
                            float(tv.min()), float(tv.max()), cfg.get("fuel", "?"),
                            cfg.get("oxidizer", "?"), cfg.get("progress", "?"),
                            str(cfg.get("mechanism", "?")),
                            (self.meta.get("source_metadata") or {}).get("Z_st"),
                            self.species, len(self.names))


def compatible_vapors(case_dir: str | Path) -> list[str]:
    """Liquids whose vapour lies on the table's fuel/oxidizer line (fgmCarrierThermo)."""
    p = Path(case_dir) / "constant" / "fgmCarrierThermo"
    if not p.is_file():
        return []
    import re
    m = re.search(r"compatibleVapors\s*\(([^)]*)\)", p.read_text(encoding="utf-8", errors="replace"))
    return m.group(1).split() if m else []


def stoichiometric_z(fuel: str, oxidizer: str) -> float | None:
    """Rough Bilger Zst from simple C/H/O compositions (display only)."""
    atoms = {"H2": (0, 2, 0), "CH4": (1, 4, 0), "C2H6": (2, 6, 0), "C3H8": (3, 8, 0),
             "C7H16": (7, 16, 0), "NC7H16": (7, 16, 0), "C12H26": (12, 26, 0),
             "CH3OH": (1, 4, 1), "C2H5OH": (2, 6, 1), "O2": (0, 0, 2), "N2": (0, 0, 0),
             "AR": (0, 0, 0), "CO": (1, 0, 1), "CO2": (1, 0, 2), "H2O": (0, 2, 1)}
    mw = {"C": 12.011, "H": 1.008, "O": 15.999, "N": 14.007, "AR": 39.95}

    def parse(s):
        out = {}
        for item in s.split(","):
            if ":" in item:
                k, v = item.split(":", 1)
                out[k.strip().upper()] = float(v)
        return out
    try:
        def elem(stream):
            x = parse(stream)
            tot = sum(x.values())
            c = h = o = mass = 0.0
            for sp, xi in x.items():
                if sp not in atoms:
                    return None
                a = atoms[sp]
                w = a[0] * mw["C"] + a[1] * mw["H"] + a[2] * mw["O"] + \
                    (28.014 if sp == "N2" else 39.95 if sp == "AR" else 0.0)
                c += xi * a[0] * mw["C"]
                h += xi * a[1] * mw["H"]
                o += xi * a[2] * mw["O"]
                mass += xi * w
            if mass <= 0 or tot <= 0:
                return None
            return c / mass, h / mass, o / mass
        f, ox = elem(fuel), elem(oxidizer)
        if f is None or ox is None:
            return None

        def beta(e):
            return 2 * e[0] / mw["C"] + 0.5 * e[1] / mw["H"] - e[2] / mw["O"]
        bf, bo = beta(f), beta(ox)
        if abs(bf - bo) < 1e-12:
            return None
        return float((0 - bo) / (bf - bo))
    except (ValueError, ZeroDivisionError):
        return None
