"""Link between FoamStudio and the FGM table generator (Cantera based).

The generator is the user's *fgm-studio* code (``fgm.py`` laminar flamelet
manifold, ``pdf_table.py`` Favre beta-PDF integration and
``openfoam/tools/prepare_*.py``).  A copy is bundled in
``foamstudio/fgmengine``; File > Preferences can point to another fgm-studio
folder so that the latest development version is used.

The generator needs a Python with Cantera, NumPy and SciPy.  It is started as
a separate process so that the GUI stays responsive (the flamelets are
computed in parallel worker processes by fgm.py itself).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path

from .fgmtable import TableError, validate_zseg
from .model import FGMModel, STRAINED_FLAME, DIFFUSION_FLAME, FLAME_TYPES

BUNDLED_ENGINE = Path(__file__).resolve().parents[1] / "fgmengine"
HELPER = "foamstudio_fgm.py"
RESULT_TAG = "FOAMSTUDIO_RESULT "

# keys of fgm.Config (fgm-studio) taken from FGMModel
_CONFIG_KEYS = ("mechanism", "fuel", "oxidizer", "fuel_temperature", "oxidizer_temperature",
                "z_count", "z_cluster_power", "flame_timeout", "c_count", "progress",
                "slope", "curve", "defect_number", "minimum_temperature", "temperature_rise",
                "flame_type", "counterflow_k", "diffusion_chi_min", "heat_loss_source", "max_cpu")


def valid_engine(p: str | os.PathLike | None) -> bool:
    if not p:
        return False
    p = Path(p)
    # laminar_flame.py, diffusion_flamelet.py: MiHAD Corrected only generates with the MiChem
    # flame solvers, so an fgm-studio checkout without them is not a usable engine.
    return all((p / f).is_file() for f in ("fgm.py", "pdf_table.py", "laminar_flame.py",
                                           "diffusion_flamelet.py",
                                           "openfoam/tools/prepare_table.py"))


def find_fgm_studio() -> Path | None:
    """A fgm-studio checkout next to FoamStudio / the OpenFOAM package or in Downloads,
    Desktop, Documents (first match)."""
    roots = []
    app = Path(__file__).resolve().parents[2]
    for base in (app, app.parent, app.parent.parent):
        roots.append(base)
    home = Path.home()
    for sub in ("", "Downloads", "Desktop", "Documents", "Desktop/projeler", "source", "repos"):
        roots.append(home / sub if sub else home)
    seen = set()
    for r in roots:
        try:
            if r in seen or not r.is_dir():
                continue
            seen.add(r)
            for d in sorted(r.iterdir()):
                if d.is_dir() and d.name.lower().startswith("fgm-studio") and valid_engine(d):
                    return d
        except OSError:
            continue
    return None


def engine_dir(user: str | None = None) -> Path:
    """User fgm-studio folder if valid, else an auto-detected fgm-studio checkout,
    otherwise the copy bundled with FoamStudio."""
    if user and valid_engine(user):
        return Path(user)
    auto = find_fgm_studio()
    return auto if auto is not None else BUNDLED_ENGINE


def helper_script() -> Path:
    return BUNDLED_ENGINE / HELPER


def python_candidates(user: str | None, engine: Path) -> list[list[str]]:
    """Interpreters to try, as argv prefixes, in order of preference."""
    out: list[list[str]] = []
    if user:
        out.append([user])
    bundled = Path(sys.executable).parent / "runtime/python/python.exe"
    if bundled.is_file():
        out.insert(0, [str(bundled)])
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe" and (exe.parent / "python.exe").exists():
        exe = exe.parent / "python.exe"
    if not getattr(sys, "frozen", False):
        out.append([str(exe)])
    dirs = [engine, engine.parent]
    auto = find_fgm_studio()
    if auto is not None:
        dirs.insert(0, auto)
    for d in dirs:
        for rel in (".venv/Scripts/python.exe", ".venv/bin/python", "venv/Scripts/python.exe"):
            p = d / rel
            if p.exists():
                out.append([str(p)])
    if shutil.which("py"):
        out.append(["py", "-3.12"])
        out.append(["py", "-3"])
    for name in ("python3", "python"):
        w = shutil.which(name)
        if w:
            out.append([w])
    seen, uniq = set(), []
    for c in out:
        k = tuple(c)
        if k not in seen:
            seen.add(k)
            uniq.append(c)
    return uniq


def _no_window() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0)


def run_helper(python: list[str], args: list[str], engine: Path | None = None,
               timeout: float = 120) -> dict:
    """Run the helper synchronously and return its JSON result (raises on error)."""
    cmd = list(python) + ["-u", str(helper_script())]
    if engine is not None:
        cmd += ["--engine", str(engine)]
    cmd += list(args)
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=timeout, env=env, creationflags=_no_window())
    res = None
    for line in r.stdout.splitlines():
        if line.startswith(RESULT_TAG):
            res = json.loads(line[len(RESULT_TAG):])
    if r.returncode != 0 or res is None:
        tail = (r.stderr or r.stdout).strip().splitlines()[-6:]
        raise RuntimeError("\n".join(tail) or f"exit code {r.returncode}")
    return res


def probe(python: list[str], engine: Path) -> dict | None:
    try:
        return run_helper(python, ["check"], engine, timeout=90)
    except (OSError, RuntimeError, subprocess.SubprocessError, ValueError):
        return None


def find_python(user: str | None, engine: Path) -> tuple[list[str] | None, dict | None, list[str]]:
    """First interpreter that can import Cantera/SciPy: (argv, info, tried)."""
    tried = []
    for cand in python_candidates(user, engine):
        tried.append(" ".join(cand))
        info = probe(cand, engine)
        if info:
            return cand, info, tried
    return None, None, tried


# ---------------------------------------------------------------------- #
def resolve(case_dir: Path, p: str) -> Path:
    q = Path(p).expanduser()
    return q if q.is_absolute() else Path(case_dir) / q


def config_dict(fgm: FGMModel, pressure: float) -> dict:
    d = {k: getattr(fgm, k) for k in _CONFIG_KEYS}
    if d["flame_type"] not in FLAME_TYPES:
        d["flame_type"] = STRAINED_FLAME
    d["pressure"] = float(pressure)
    d["z_count"] = int(d["z_count"])
    d["c_count"] = int(d["c_count"])
    d["defect_number"] = int(d["defect_number"])
    d["max_cpu"] = max(1, int(d["max_cpu"]))
    d["heat_loss_source"] = bool(d["heat_loss_source"]) and d["flame_type"] == STRAINED_FLAME
    return d


def validate(fgm: FGMModel, pressure: float) -> list[str]:
    """Cheap checks done before a (possibly long) table generation."""
    err = []
    if fgm.pdf_model not in ("beta", "three-delta"):
        err.append("Unsupported mixture-fraction PDF.")
    if not 0 < fgm.sct < float("inf"):
        err.append("Turbulent Schmidt number must be finite and positive.")
    if not 0 <= fgm.evaporation_enthalpy < float("inf"):
        err.append("Heat of evaporation must be finite and not negative.")
    if not 0 <= fgm.mixing_rate_constant < float("inf"):
        err.append("Mixing-limited burning constant must be finite and not negative.")
    if fgm.progress_variance and fgm.mixing_rate_constant > 0:
        err.append("Use either burnt and unburnt gas in one cell or the mixing-limited burning constant, "
                   "not both.")
    if fgm.z_count < 3:
        err.append("Number of mixture fraction points must be >= 3.")
    if fgm.c_count < 3:
        err.append("Number of progress variable points must be >= 3.")
    if fgm.defect_number < 3:
        err.append("Number of heat loss/gain levels must be >= 3.")
    if fgm.mean_count < 3:
        err.append("Number of mean mixture fraction points must be >= 3.")
    if not (200 <= fgm.fuel_temperature <= 2500 and 200 <= fgm.oxidizer_temperature <= 2500):
        err.append("Stream temperatures must be within 200 ... 2500 K.")
    if pressure <= 0:
        err.append("Operating pressure must be positive.")
    if fgm.flame_type == DIFFUSION_FLAME:
        if not 0 < fgm.diffusion_chi_min < float("inf"):
            err.append("Lowest scalar dissipation rate must be finite and positive.")
    else:
        if not 0 < fgm.counterflow_k < float("inf"):
            err.append("Strain rate must be finite and positive.")
        if fgm.heat_loss_source and fgm.defect_number < 8:
            err.append("Progress source with heat loss needs at least 8 heat loss/gain levels (16 recommended).")
    if not (0 < fgm.slope <= 1 and 0 < fgm.curve <= 1):
        err.append("Grid refinement slope and curvature must be within (0, 1].")
    if not fgm.flame_timeout > 0:
        err.append("Time limit per flamelet must be positive.")
    try:
        validate_zseg(fgm.segregations.split(","))
    except TableError as exc:
        err.append(str(exc))
    for name, s in (("fuel", fgm.fuel), ("oxidizer", fgm.oxidizer), ("progress", fgm.progress)):
        try:
            items = [x for x in s.split(",") if x.strip()]
            if not items:
                raise ValueError
            for it in items:
                k, v = it.rsplit(":", 1)
                if not k.strip() or float(v) < 0:
                    raise ValueError
        except ValueError:
            err.append(f"Invalid {name} composition '{s}' (use SPECIES:value,...).")
    return err


def write_config(fgm: FGMModel, pressure: float, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(config_dict(fgm, pressure), indent=2), encoding="utf-8")
    return path


def manifold_cmd(python: list[str], engine: Path, cfg: Path, out: Path) -> tuple[str, list[str]]:
    return python[0], python[1:] + ["-u", str(engine / "fgm.py"), "--config", str(cfg),
                                    "--output", str(out), "--overwrite"]


def pdf_cmd(python: list[str], engine: Path, fgm: FGMModel, manifold: Path,
            out: Path) -> tuple[str, list[str]]:
    args = python[1:] + ["-u", str(engine / "pdf_table.py"), str(manifold), "--output", str(out),
                         "--mean-count", str(int(fgm.mean_count)),
                         "--segregations", fgm.segregations.replace(" ", ""),
                         "--max-cpu", str(max(1, int(fgm.max_cpu))),
                         "--mean-grid-mode", fgm.mean_grid_mode, "--overwrite"]
    if fgm.pdf_model == "three-delta":
        args += ["--pdf-model", fgm.pdf_model]
    elif fgm.pdf_model != "beta":
        raise ValueError("Unsupported mixture-fraction PDF")
    if fgm.extra_means.strip():
        args += ["--extra-means", fgm.extra_means.replace(" ", "")]
    return python[0], args


def prepare_cmd(python: list[str], engine: Path, pdf: Path, constant: Path,
                liquid: str = "", carrier: bool = False) -> tuple[str, list[str]]:
    args = python[1:] + ["-u", str(helper_script()), "--engine", str(engine), "prepare",
                         "--pdf", str(pdf), "--constant", str(constant)]
    if liquid:
        args += ["--liquid", liquid]
    if carrier or liquid:
        args += ["--carrier"]
    return python[0], args


def pdf_ready(pdf: Path) -> bool:
    return (pdf / "table.npz").is_file() and (pdf / "metadata.json").is_file()


def manifold_ready(d: Path) -> bool:
    return (d / "manifold.npz").is_file() and (d / "metadata.json").is_file()


def table_pressure(pdf: Path) -> float | None:
    try:
        meta = json.loads((pdf / "metadata.json").read_text(encoding="utf-8"))
        return float(meta["source_metadata"]["config"]["pressure"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def table_flame_type(d: Path) -> str | None:
    """Flamelet type a manifold or PDF table folder was generated with (None: unknown)."""
    try:
        meta = json.loads((Path(d) / "metadata.json").read_text(encoding="utf-8"))
        meta = meta.get("source_metadata", meta)
        return str(meta["config"]["flame_type"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def existing_table_note(manifold: Path, pdf: Path) -> str:
    """Tells the user when the table on disk predates the MiChem flame solver."""
    for label, d in (("PDF table", pdf), ("manifold", manifold)):
        kind = table_flame_type(d)
        if kind is None:
            continue
        if kind == STRAINED_FLAME:
            return f"Existing {label}: generated with MiChem (premixed flamelets)."
        if kind == DIFFUSION_FLAME:
            return f"Existing {label}: generated with MiChem (diffusion flamelets)."
        return (f"Existing {label} was generated with Cantera flamelets ({kind}). "
                "It stays in use until Calculate FGM is run again with MiChem.")
    return "No table has been generated for this case yet."


def case_table_stamp(case_dir: Path) -> dict:
    p = Path(case_dir) / "constant" / "foamstudio_fgm.json"
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def write_case_table_stamp(case_dir: Path, pdf: Path, liquid: str, carrier: bool = False):
    p = Path(case_dir) / "constant" / "foamstudio_fgm.json"
    src = pdf / "table.npz"
    stamp = {"pdf": str(pdf), "liquid": liquid, "carrier": bool(carrier or liquid),
             "mtime": src.stat().st_mtime if src.exists() else 0}
    p.write_text(json.dumps(stamp, indent=2), encoding="utf-8")


def needs_prepare(case_dir: Path, pdf: Path, liquid: str, carrier: bool = False) -> bool:
    """True when constant/fgmTable is missing or stale w.r.t. the PDF table / liquid."""
    c = Path(case_dir) / "constant"
    if not (c / "fgmTable").is_file() or not (c / "table.npz").is_file():
        return True
    if (liquid or carrier) and not (c / "fgmCarrierThermo").is_file():
        return True
    st = case_table_stamp(case_dir)
    src = pdf / "table.npz"
    if not st:
        return False if not src.exists() else True
    if src.exists() and abs(st.get("mtime", 0) - src.stat().st_mtime) > 1e-3:
        return True
    if Path(st.get("pdf", "")) != pdf and src.exists():
        return True
    if liquid and st.get("liquid", "") != liquid:
        return True
    return False


def fgm_settings_dict(fgm: FGMModel) -> dict:
    return asdict(fgm)


def supports_coupled_source(executable: Path) -> bool:
    """Older v2106 solvers silently ignore this optional dictionary entry."""
    try:
        binary = executable.read_bytes()
    except OSError:
        return False
    return (b"coupledProgressSource" in binary and
            b"FGM progress source: consistent outer-iteration state" in binary)


def missing_burning_options(fgm: FGMModel, executable: Path) -> list[str]:
    """fgmProperties entries that are switched on but unknown to this solver build."""
    wanted = [key for key, value in (("progressVariance", fgm.progress_variance),
                                     ("mixingRateConstant", fgm.mixing_rate_constant),
                                     ("evaporationEnthalpy", fgm.evaporation_enthalpy)) if value > 0]
    if not wanted:
        return []
    try:
        binary = executable.read_bytes()
    except OSError:
        return []                            # a missing solver is reported on its own
    return [key for key in wanted if key.encode() not in binary]
