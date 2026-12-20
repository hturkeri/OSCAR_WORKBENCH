"""Headless test: build cases with CaseWriter and run them with the real binaries."""
import os, sys, subprocess, shutil, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("FOAMSTUDIO_WINE", "1")
from foamstudio.core.foamenv import FoamInstallation, to_native_path
from foamstudio.core.model import CaseModel, BoundaryCondition, ReportDefinition, guess_zone_type
from foamstudio.core.casewriter import CaseWriter
from foamstudio.core import polymesh
from foamstudio.core.logparse import SolverLogParser

inst = FoamInstallation.detect(os.environ.get("FOAM_ROOT") or Path(__file__).resolve().parents[2] / "openfoam")

def run(case, app, *args, log=None, timeout=170):
    prog, a = inst.command(app, list(args) + ["-case", to_native_path(case)])
    t = time.time()
    r = subprocess.run([prog] + a, env=inst.environment(), cwd=case, capture_output=True,
                       text=True, errors="replace", timeout=timeout)
    out = r.stdout + r.stderr
    if log:
        (Path(case) / log).write_text(out)
    print(f"  {app}: exit={r.returncode}  ({time.time()-t:.1f}s)")
    return r.returncode, out

def make_case(name, two_d=True, cells=(40, 20, 1), size=(1.0, 0.1, 0.01)):
    case = Path("/tmp/fs_tests") / name
    shutil.rmtree(case, ignore_errors=True)
    case.mkdir(parents=True)
    m = CaseModel(title=name)
    w = CaseWriter(m, case)
    w.write_minimal_controldict()
    names = {"xmin": ("inlet", "patch"), "xmax": ("outlet", "patch"),
             "ymin": ("bottomWall", "wall"), "ymax": ("topWall", "wall"),
             "zmin": ("front", "wall"), "zmax": ("back", "wall")}
    w.write_block_mesh((0, 0, 0), size, cells, names, two_d=two_d)
    rc, out = run(case, "blockMesh", log="log.blockMesh")
    assert rc == 0, out[-2000:]
    info = polymesh.read_mesh_info(case)
    m.boundaries = [BoundaryCondition(p.name, guess_zone_type(p.name, p.type), p.type)
                    for p in info.patches]
    return case, m, info

def solve(case, m, info, n_iter=30):
    w = CaseWriter(m, case, info)
    w.apply_recommended_controls()
    msgs = w.check()
    for lv, t in msgs: print("   check:", lv, t)
    m.run.iterations = n_iter
    m.run.n_time_steps = n_iter
    w.write_all()
    rc, out = run(case, w.solver, log="log." + w.solver)
    p = SolverLogParser()
    its, reps, fatal = [], [], None
    for ln in out.splitlines():
        for ev in p.feed(ln):
            if ev[0] == "iteration": its.append(ev[1])
            elif ev[0] == "report": reps.append(ev[1])
            elif ev[0] == "fatal": fatal = ev[1]
    for ev in p.close():
        if ev[0] == "fatal": fatal = ev[1]
    print(f"   solver={w.solver} iterations parsed={len(its)} reports={len(reps)}")
    if its:
        print("   last residuals:", {k: f"{v:.2e}" for k, v in its[-1].residuals.items()})
    if reps:
        print("   last report:", reps[-1])
    if fatal:
        print("   FATAL:", fatal[:1500])
    return rc, out, its, reps

def matrix():
    results = []
    def case(name, setup, n=8, cells=(20, 10, 1), size=(1.0, 0.1, 0.01), two_d=True):
        c, m, info = make_case(name, two_d=two_d, cells=cells, size=size)
        for b in m.boundaries:
            if b.name == "inlet": b.vel_mag = 1.0
        m.init.velocity = [1.0, 0, 0]
        setup(m)
        rc, out, its, reps = solve(c, m, info, n_iter=n)
        results.append((name, rc, len(its)))
    def sa(m): m.models.viscous.model = "spalart-allmaras"
    def ke_std(m): m.models.viscous.model = "k-epsilon"; m.models.viscous.ke_variant = "standard"
    def ke_rng(m):
        m.models.viscous.model = "k-epsilon"; m.models.viscous.ke_variant = "rng"
        for b in m.boundaries:
            if b.name == "inlet": b.turb_spec = "intensity-length-scale"; b.turb_length_scale = 0.01
    def kw_std(m): m.models.viscous.model = "k-omega"; m.models.viscous.kw_variant = "standard"
    def sst_lowre(m):
        m.models.viscous.model = "k-omega"; m.models.viscous.near_wall = "low-re"
        m.models.energy = True
        for b in m.boundaries:
            if b.name == "bottomWall": b.thermal_condition = "convection"; b.htc = 50; b.wall_thickness = 0.002; b.wall_conductivity = 0.5; b.free_stream_temperature = 350
    def les(m):
        m.general.time = "transient"; m.models.viscous.model = "les"; m.models.viscous.les_model = "wale"
        m.run.time_step = 1e-3; m.methods.p_v_coupling = "PISO"
    def les_keq(m):
        m.general.time = "transient"; m.models.viscous.model = "les"; m.models.viscous.les_model = "k-equation"
        m.run.time_step = 1e-3; m.methods.p_v_coupling = "PIMPLE"; m.run.max_iter_per_step = 2
    def pin_pout(m):
        m.models.viscous.model = "k-epsilon"
        for b in m.boundaries:
            if b.name == "inlet": b.zone_type = "pressure-inlet"; b.gauge_pressure = 2.0
            if b.name == "topWall": b.zone_type = "symmetry"
            if b.name == "bottomWall": b.wall_motion = "moving"; b.wall_velocity = [0.5, 0, 0]
    def mfi_inc(m):
        for b in m.boundaries:
            if b.name == "inlet": b.zone_type = "mass-flow-inlet"; b.mass_flow = 0.001
            if b.name == "topWall": b.shear = "zero-shear"
    def central(m):
        m.general.solver_type = "density-based"; m.models.energy = True
        m.models.viscous.model = "laminar"; m.materials[0].density_method = "ideal-gas"
        m.run.time_step = 1e-6; m.run.n_time_steps = 20
        for b in m.boundaries:
            if b.name == "inlet": b.vel_mag = 50
        m.init.velocity = [50, 0, 0]
    def boussinesq(m):
        m.general.time = "transient"; m.general.gravity = True; m.models.energy = True
        m.models.viscous.model = "laminar"; m.materials[0].density_method = "boussinesq"
        m.run.time_step = 1e-3; m.methods.p_v_coupling = "PIMPLE"; m.run.max_iter_per_step = 2
        for b in m.boundaries:
            if b.name == "bottomWall": b.thermal_condition = "temperature"; b.wall_temperature = 320
        m.init.temperature = 300; m.general.operating_temperature = 300
    def incgas(m):
        m.models.energy = True; m.materials[0].density_method = "incompressible-ideal-gas"
        m.models.viscous.model = "k-omega"; m.methods.p_v_coupling = "SIMPLEC"
        m.methods.momentum = "quick"; m.methods.gradient = "green-gauss-node"; m.methods.gradient_limiter = "cell-limited"
    for name, fn in (("sa", sa), ("ke_std", ke_std), ("ke_rng", ke_rng), ("kw_std", kw_std),
                     ("sst_lowre_thinwall", sst_lowre), ("les_wale", les), ("les_keqn", les_keq),
                     ("pin_pout_sym_moving", pin_pout), ("mfi_inc_slip", mfi_inc),
                     ("rhoCentral", central), ("boussinesq", boussinesq), ("incgas_simplec", incgas)):
        try:
            case(name, fn)
        except Exception as exc:
            results.append((name, f"EXC {exc}", 0))
    print("\n==== MATRIX ====")
    for r in results: print(f"  {r[0]:<24} exit={r[1]}  iterations={r[2]}")

if __name__ == "__main__":
    if sys.argv[1:] == ["matrix"]:
        matrix(); sys.exit(0)
    which = sys.argv[1:] or ["inc"]
    for t in which:
        print("=== test", t)
        if t == "inc":       # incompressible k-omega SST, 2D channel, reports
            case, m, info = make_case("inc")
            for b in m.boundaries:
                if b.name == "inlet": b.vel_mag = 2.0
            m.models.viscous.model = "k-omega"
            m.materials[0] = m.materials[0].from_db("air")
            m.init.velocity = [2.0, 0, 0]
            m.reports = [ReportDefinition("outlet-p", "surface", "area-weighted-average", "p", ["outlet"]),
                         ReportDefinition("mdot-in", "surface", "mass-flow-rate", "phi", ["inlet", "outlet"]),
                         ReportDefinition("wall-force", "force", "force", "", ["bottomWall", "topWall"])]
            solve(case, m, info)
        if t == "heat":      # rhoSimpleFoam, heated wall, k-epsilon realizable
            case, m, info = make_case("heat")
            m.models.energy = True
            m.models.viscous.model = "k-epsilon"
            for b in m.boundaries:
                if b.name == "inlet": b.vel_mag = 2.0; b.temperature = 300
                if b.name == "bottomWall": b.thermal_condition = "heat-flux"; b.heat_flux = 5000
                if b.name == "topWall": b.thermal_condition = "convection"; b.htc = 20; b.free_stream_temperature = 290
            m.init.velocity = [2.0, 0, 0]; m.init.temperature = 300
            m.reports = [ReportDefinition("outlet-T", "surface", "mass-weighted-average", "T", ["outlet"])]
            m.cell_zones[0].source_enabled = True; m.cell_zones[0].energy_source = 1e4
            solve(case, m, info)
        if t == "buoy":      # buoyantSimpleFoam closed cavity, laminar, fixed T walls
            case, m, info = make_case("buoy", cells=(30, 30, 1), size=(0.1, 0.1, 0.01))
            m.models.energy = True
            m.general.gravity = True
            m.models.viscous.model = "laminar"
            m.materials[0].density_method = "ideal-gas"
            for b in m.boundaries:
                b.zone_type = "wall"
                if b.name == "inlet": b.thermal_condition = "temperature"; b.wall_temperature = 310
                if b.name == "outlet": b.thermal_condition = "temperature"; b.wall_temperature = 290
            solve(case, m, info)
        if t == "trans":     # pimpleFoam laminar transient
            case, m, info = make_case("trans")
            m.general.time = "transient"
            m.models.viscous.model = "laminar"
            m.methods.p_v_coupling = "PIMPLE"
            m.run.time_step = 0.002; m.run.max_iter_per_step = 3
            for b in m.boundaries:
                if b.name == "inlet": b.vel_mag = 0.1
            solve(case, m, info, n_iter=10)
        if t == "rhot":      # rhoPimpleFoam turbulent transient with mass flow inlet
            case, m, info = make_case("rhot")
            m.general.time = "transient"
            m.models.energy = True
            m.materials[0].density_method = "ideal-gas"
            m.materials[0].viscosity_method = "sutherland"
            m.models.viscous.model = "k-omega"
            m.methods.p_v_coupling = "PIMPLE"
            m.run.time_step = 1e-4; m.run.max_iter_per_step = 2
            for b in m.boundaries:
                if b.name == "inlet": b.zone_type = "mass-flow-inlet"; b.mass_flow = 0.002; b.temperature = 350
            m.init.temperature = 300
            solve(case, m, info, n_iter=10)
