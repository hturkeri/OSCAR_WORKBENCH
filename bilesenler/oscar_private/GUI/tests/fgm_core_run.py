"""FGM matrix: FoamStudio CaseWriter + real (Windows) FGM solvers.

Usage:  FOAMSTUDIO_WINE=1 FOAM_ROOT=<FGM package> FGM_PDF=<pdf dir> FGM_PDF_SPRAY=<pdf dir> \
        python tests/fgm_core_run.py [case ...]

The PDF tables are produced with the bundled engine (fgm.py + pdf_table.py), see
tests/README or run them with the GUI.
"""
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("FOAMSTUDIO_WINE", "1")
from foamstudio.core.foamenv import FoamInstallation, to_native_path  # noqa: E402
from foamstudio.core.model import CaseModel, BoundaryCondition, Injection, guess_zone_type  # noqa
from foamstudio.core.casewriter import CaseWriter  # noqa: E402
from foamstudio.core import polymesh, fgmlink  # noqa: E402
from foamstudio.core.logparse import SolverLogParser  # noqa: E402

inst = FoamInstallation.detect(os.environ.get("FOAM_ROOT", ""))   # elle çalıştırılan betik: FOAM_ROOT verilmeli
PDF = Path(os.environ.get("FGM_PDF", "/tmp/fgmtest/pdf"))
PDF_SPRAY = Path(os.environ.get("FGM_PDF_SPRAY", "/tmp/fgmtest/meoh_pdf"))
ROOT = Path("/tmp/fs_fgm")


def run(case, app, *args, log=None, timeout=600):
    prog, a = inst.command(app, list(args) + ["-case", to_native_path(case)])
    t = time.time()
    r = subprocess.run([prog] + a, env=inst.environment(), cwd=case, capture_output=True,
                       text=True, errors="replace", timeout=timeout)
    out = r.stdout + r.stderr
    if log:
        (Path(case) / log).write_text(out)
    print(f"  {app}: exit={r.returncode}  ({time.time() - t:.1f}s)")
    return r.returncode, out


def make_case(name, cells=(30, 8, 1), size=(0.1, 0.01, 0.001)):
    case = ROOT / name
    shutil.rmtree(case, ignore_errors=True)
    case.mkdir(parents=True)
    m = CaseModel(title=name)
    w = CaseWriter(m, case)
    w.write_minimal_controldict()
    names = {"xmin": ("inlet", "patch"), "xmax": ("outlet", "patch"),
             "ymin": ("bottomWall", "wall"), "ymax": ("topWall", "wall"),
             "zmin": ("front", "empty"), "zmax": ("back", "empty")}
    w.write_block_mesh((0, 0, 0), size, cells, names, two_d=True)
    rc, out = run(case, "blockMesh", log="log.blockMesh")
    assert rc == 0, out[-2000:]
    info = polymesh.read_mesh_info(case)
    m.boundaries = [BoundaryCondition(p.name, guess_zone_type(p.name, p.type), p.type)
                    for p in info.patches]
    return case, m, info


def prepare_table(case, pdf, liquid="", carrier=False):
    prog, args = fgmlink.prepare_cmd([sys.executable], fgmlink.BUNDLED_ENGINE, pdf,
                                     case / "constant", liquid, carrier)
    r = subprocess.run([prog] + args, capture_output=True, text=True)
    print("  prepare:", r.returncode, r.stdout.strip().splitlines()[-1][:200])
    assert r.returncode == 0, r.stdout + r.stderr
    fgmlink.write_case_table_stamp(case, pdf, liquid)


def fgm_base(m, solver="auto", time="transient"):
    m.models.species = "fgm"
    m.models.energy = True
    m.general.fgm_solver = solver
    m.general.time = time
    m.models.viscous.model = "laminar"
    for b in m.boundaries:
        if b.name == "inlet":
            b.vel_mag = 2.0
            b.temperature = 300.0
            b.mixture_fraction = 0.04
            b.progress = 0.0
        if b.name == "outlet":
            b.temperature = 1800.0
            b.mixture_fraction = 0.04
            b.progress = 1.0
    m.init.velocity = [2.0, 0, 0]
    m.init.temperature = 1800.0
    m.init.mixture_fraction = 0.04
    m.init.progress = 1.0
    m.run.time_step = 2e-6


def solve(case, m, info, n=10, expect_ok=True):
    w = CaseWriter(m, case, info, windows=inst.windows_binaries)
    w.apply_recommended_controls()
    for lv, t in w.check():
        print("   check:", lv, t)
    m.run.iterations = n
    m.run.n_time_steps = n
    w.write_all()
    rc, out = run(case, w.solver, log="log." + w.solver)
    p = SolverLogParser(transient=not w.steady)
    its, fatal = [], None
    for ln in out.splitlines():
        for ev in p.feed(ln):
            if ev[0] == "iteration":
                its.append(ev[1])
            elif ev[0] == "fatal":
                fatal = ev[1]
    for ev in p.close():
        if ev[0] == "fatal":
            fatal = ev[1]
    print(f"   solver={w.solver} iterations parsed={len(its)}")
    if its:
        print("   last residuals:", {k: f"{v:.2e}" for k, v in its[-1].residuals.items()})
    tl = [ln for ln in out.splitlines() if "T gas min/max" in ln or "FGM bounded" in ln
          or "parcels" in ln.lower() and "Current number" in ln]
    for ln in tl[-3:]:
        print("   ", ln.strip())
    if fatal:
        print("   FATAL:", fatal[:1500])
    return rc, out, its


CASES = {}


def case(fn):
    CASES[fn.__name__] = fn
    return fn


@case
def reacting_laminar():
    c, m, info = make_case("reacting_laminar")
    fgm_base(m, "auto", "transient")
    prepare_table(c, PDF)
    return solve(c, m, info, 10)


@case
def reacting_kepsilon_ewt():
    c, m, info = make_case("reacting_ewt")
    fgm_base(m, "reactingFGMFoam", "transient")
    m.models.viscous.model = "k-epsilon"
    m.models.viscous.ke_variant = "realizable"
    m.models.viscous.near_wall = "enhanced"
    for b in m.boundaries:
        if b.name == "bottomWall":
            b.thermal_condition = "temperature"
            b.wall_temperature = 600.0
    prepare_table(c, PDF)
    return solve(c, m, info, 8)


@case
def simple_gas_ke():
    c, m, info = make_case("simple_gas")
    fgm_base(m, "simpleSprayFGMFOAM", "steady")
    m.models.viscous.model = "k-epsilon"
    m.models.viscous.ke_variant = "standard"
    m.init.temperature = 300.0          # cold start (steady SIMPLE, single-pressure table)
    m.init.progress = 0.0
    prepare_table(c, PDF, carrier=True)
    return solve(c, m, info, 15)


@case
def simple_spray():
    c, m, info = make_case("simple_spray")
    fgm_base(m, "simpleSprayFGMFOAM", "steady")
    m.models.viscous.model = "k-epsilon"
    for b in m.boundaries:
        if b.name == "inlet":
            b.temperature = 600.0
            b.mixture_fraction = 0.0
            b.vel_mag = 10.0
        if b.name == "outlet":
            b.temperature = 600.0
            b.mixture_fraction = 0.0
            b.progress = 0.0
    m.init.temperature = 600.0
    m.init.mixture_fraction = 0.0
    m.init.progress = 0.0
    m.init.velocity = [10.0, 0, 0]
    m.models.dpm.enabled = True
    m.models.dpm.injections = [Injection("injection-0", material="CH3OH",
                                         position=[0.002, 0.005, 0.0005], direction=[1, 0, 0],
                                         velocity=10, mass_flow=1e-7, diameter=2e-5,
                                         outer_angle=3, parcels=20, temperature=300)]
    prepare_table(c, PDF_SPRAY, "CH3OH")
    return solve(c, m, info, 10)


@case
def simple_spray_ignition():
    c, m, info = make_case("simple_spray_ign")
    fgm_base(m, "simpleSprayFGMFOAM", "steady")
    for b in m.boundaries:
        if b.name == "inlet":
            b.temperature = 600.0
            b.mixture_fraction = 0.05
            b.vel_mag = 10.0
        if b.name == "outlet":
            b.temperature = 600.0
            b.progress = 0.0
    m.init.temperature = 600.0
    m.init.mixture_fraction = 0.05
    m.init.progress = 0.0
    m.init.velocity = [10.0, 0, 0]
    m.models.dpm.enabled = True
    m.models.dpm.unsteady_tracking = True
    m.models.dpm.particle_time_step = 1e-5
    m.models.dpm.breakup = "ReitzDiwakar"
    m.models.dpm.injections = [Injection("injection-0", material="CH3OH",
                                         position=[0.002, 0.005, 0.0005], direction=[1, 0, 0],
                                         velocity=10, mass_flow=1e-6, diameter=2e-5,
                                         diameter_dist="rosin-rammler", d_min=5e-6, d_max=4e-5,
                                         d_mean=2e-5, spread=3,
                                         outer_angle=3, parcels=100000, temperature=300)]
    ig = m.models.ignition
    ig.enabled = True
    ig.start_time = 2e-5
    ig.duration = 2e-5
    ig.shape = "sphere"
    ig.centre = [0.05, 0.005, 0.0005]
    ig.radius = 0.003
    ig.mixture_fraction = 0.1
    ig.progress = 1.0
    prepare_table(c, PDF_SPRAY, "CH3OH")
    return solve(c, m, info, 6)


@case
def transient_spray():
    c, m, info = make_case("transient_spray")
    fgm_base(m, "auto", "transient")
    m.models.viscous.model = "k-epsilon"
    for b in m.boundaries:
        if b.name == "inlet":
            b.temperature = 600.0
            b.mixture_fraction = 0.0
            b.vel_mag = 10.0
        if b.name == "outlet":
            b.temperature = 600.0
            b.mixture_fraction = 0.0
            b.progress = 0.0
        if b.name == "topWall":
            b.zone_type = "pressure-outlet"     # second opening
            b.temperature = 600.0
    m.init.temperature = 600.0
    m.init.mixture_fraction = 0.0
    m.init.progress = 0.0
    m.init.velocity = [10.0, 0, 0]
    m.run.time_step = 1e-5
    m.models.dpm.enabled = True
    m.models.dpm.breakup = "ReitzKHRT"
    m.models.dpm.wall_interaction = "rebound"
    m.models.dpm.injections = [Injection("fuel", material="CH3OH",
                                         position=[0.002, 0.005, 0.0005], direction=[1, 0, 0],
                                         velocity=20, mass_flow=1e-6, diameter=2e-5,
                                         outer_angle=5, parcels=200, temperature=300,
                                         duration=1e-3)]
    prepare_table(c, PDF_SPRAY, "CH3OH")
    return solve(c, m, info, 8)


if __name__ == "__main__":
    names = sys.argv[1:] or list(CASES)
    results = []
    for n in names:
        print(f"== {n}")
        try:
            rc, out, its = CASES[n]()
            results.append((n, rc, len(its)))
        except Exception as exc:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            results.append((n, f"EXC {exc}", 0))
    print("\nSUMMARY")
    for r in results:
        print("  ", r)
