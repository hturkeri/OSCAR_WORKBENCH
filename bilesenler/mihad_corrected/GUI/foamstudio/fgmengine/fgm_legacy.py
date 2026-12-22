"""Adiabatic premixed flamelet library, parameterized by phi and progress c."""
from dataclasses import dataclass, asdict
from pathlib import Path
import argparse
import csv
import json
import numpy as np


@dataclass
class Config:
    mechanism: str = "gri30.yaml"
    fuel: str = "CH4:1"
    oxidizer: str = "O2:1,N2:3.76"
    temperature: float = 300.0
    pressure: float = 101325.0
    phi_min: float = 0.7
    phi_max: float = 1.3
    phi_count: int = 7
    c_count: int = 101
    width: float = 0.04
    progress: str = "CO2:1,H2O:1,CO:1"
    slope: float = 0.06
    curve: float = 0.12

    def validate(self):
        for key in ("phi_count", "c_count"):
            if isinstance(getattr(self, key), bool) or not isinstance(getattr(self, key), int):
                raise ValueError(f"{key} must be an integer")
        for key in ("temperature", "pressure", "phi_min", "phi_max", "width", "slope", "curve"):
            value = getattr(self, key)
            if not np.isfinite(value) or value <= 0:
                raise ValueError(f"{key} must be finite and positive")
        if self.phi_max < self.phi_min or self.phi_count < 1 or self.c_count < 3:
            raise ValueError("Invalid phi range, phi_count or c_count")
        if self.phi_min == self.phi_max and self.phi_count != 1:
            raise ValueError("Use phi_count=1 for a single equivalence ratio")
        if self.slope > 1 or self.curve > 1:
            raise ValueError("slope and curve must be <= 1")


PROGRESS_FOLD_TOLERANCE = 1e-3
PROGRESS_OVERSHOOT_TOLERANCE = 5e-2


def resample(progress, values, count):
    """Keep spatial order; reject folded progress coordinates instead of sorting them."""
    span = progress[-1] - progress[0]
    if span <= 1e-8:
        raise ValueError("Progress variable has no positive burned/unburned span")
    c = (progress - progress[0]) / span
    # CO+CO2 can pass its equilibrium value behind the flame front (up to ~1 % at
    # pressure) and relax back. One c cannot hold that tail: the rise up to c=1 is
    # kept and c=1 is the burned end state itself. Real folds are still rejected.
    if c.max() > 1 + PROGRESS_OVERSHOOT_TOLERANCE:
        raise ValueError("Nonmonotonic progress variable: choose different progress weights")
    if c.max() > 1:
        first = int(np.argmax(c >= 1))
        c = np.r_[c[:first], 1.]
        values = np.vstack([values[:first], values[-1:]])
    if np.max(np.maximum.accumulate(c) - c) > PROGRESS_FOLD_TOLERANCE:
        raise ValueError("Nonmonotonic progress variable: choose different progress weights")
    c = np.maximum.accumulate(c)
    keep = np.r_[True, np.diff(c) > 1e-12]
    target = np.linspace(0, 1, count)
    return target, np.column_stack([np.interp(target, c[keep], col[keep]) for col in values.T]), span


def generate(config, output="output/fgm", log=print):
    import cantera as ct
    config.validate()
    out = Path(output)
    out.mkdir(parents=True, exist_ok=True)
    if (out / "metadata.json").exists():
        raise FileExistsError("Output already contains a library; choose a new directory")
    gas = ct.Solution(config.mechanism)
    weights = {}
    for term in config.progress.split(","):
        name, weight = term.strip().split(":")
        weights[gas.species_index(name)] = float(weight)
    if not weights or not all(np.isfinite(w) and w >= 0 for w in weights.values()) or sum(weights.values()) <= 0:
        raise ValueError("Progress weights must be finite, nonnegative and nonzero")
    names = ["T_K", "rho_kg_m3", "cp_J_kg_K", "mu_Pa_s", "lambda_W_m_K", "omega_c_kg_m3_s"]
    names += ["Y_" + s for s in gas.species_names]
    phi_grid = np.linspace(config.phi_min, config.phi_max, config.phi_count)
    tables, summaries = [], []
    for number, phi in enumerate(phi_grid):
        log(f"Flame {number + 1}/{len(phi_grid)}: phi={phi:.4f}")
        gas.TP = config.temperature, config.pressure
        gas.set_equivalence_ratio(float(phi), config.fuel, config.oxidizer)
        flame = ct.FreeFlame(gas, width=config.width)
        flame.transport_model = "mixture-averaged"
        flame.set_refine_criteria(ratio=3, slope=config.slope, curve=config.curve)
        flame.solve(loglevel=0, auto=True)
        if flame.T.max() - config.temperature < 200:
            raise ValueError(f"phi={phi}: solution does not show a sustained flame")
        progress = sum(w * flame.Y[i] for i, w in weights.items())
        source = sum(w * gas.molecular_weights[i] * flame.net_production_rates[i] for i, w in weights.items())
        values = np.column_stack([flame.T, flame.density, flame.cp_mass, flame.viscosity,
                                  flame.thermal_conductivity, source, flame.Y.T])
        c, table, span = resample(progress, values, config.c_count)
        table[:, 5] /= span
        if not np.isfinite(table).all() or np.max(abs(table[:, 6:].sum(axis=1) - 1)) > 1e-6:
            raise ValueError("Invalid manifold values or species normalization")
        tables.append(table)
        summaries.append(dict(phi=float(phi), flame_speed_m_s=float(flame.velocity[0]),
                              Tmax_K=float(flame.T.max()), grid_points=len(flame.grid),
                              progress_unburned=float(progress[0]), progress_burned=float(progress[-1])))
        flame.save(str(out / f"flame_{number:03d}.yaml"), name="flame", overwrite=True)
    data = np.stack(tables)
    np.savez_compressed(out / "manifold.npz", phi=phi_grid, c=c, values=data, columns=np.array(names))
    with (out / "manifold.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["phi", "c"] + names)
        for phi, table in zip(phi_grid, data):
            writer.writerows([float(phi), float(ci), *row] for ci, row in zip(c, table))
    metadata = dict(config=asdict(config), cantera_version=ct.__version__, flames=summaries,
                    axes=["phi", "c"], shape=list(data.shape), columns=names,
                    definition="c=(sum(w_i*Y_i)-C_u)/(C_b-C_u); omega_c=sum(w_i*MW_i*wdot_i)/(C_b-C_u)",
                    scope="Adiabatic premixed mixture-averaged flamelets; no presumed PDF integration; no enthalpy axis")
    (out / "metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    log(f"Completed: {out.resolve()}")
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", help="JSON configuration; omitted keys use defaults")
    parser.add_argument("--output", default="output/fgm")
    args = parser.parse_args()
    cfg = Config(**json.loads(Path(args.config).read_text(encoding="utf-8-sig"))) if args.config else Config()
    generate(cfg, args.output)
