import json
import os
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_engines_common import (CellType, MESHER, SOLVER, make_cell, make_ctx, settings, stub_fgmengine,  # noqa: E402
                                 write_exe)

from workbench.engines.base import EngineCancelled, EngineError  # noqa: E402
from workbench.engines.external_data import ExternalDataEngine, classify  # noqa: E402
from workbench.engines.foamtools import (has_polymesh, patches_of, read_boundary, read_counts,  # noqa: E402
                                         write_minimal_polymesh)
from workbench.engines.results_oscar import (OscarResultsEngine, collect_metrics, display_value, fo_names,  # noqa: E402
                                             parse_dat_last)
from workbench.engines.setup_oscar import OscarSetupEngine, apply_param, model_parameters  # noqa: E402
from workbench.engines.solution_oscar import OscarSolutionEngine  # noqa: E402

pytestmark = pytest.mark.skipif(not (SOLVER / "GUI" / "foamstudio" / "core" / "model.py").is_file(),
                                reason="solver başvuru kopyası yok")
stub_fgmengine()

FOAM_APP = '''
import sys, re, json, os, pathlib, subprocess
a = sys.argv[1:]
here = pathlib.Path(__file__).resolve().parent
name = pathlib.Path(__file__).name
(here / "calls.jsonl").open("a").write(json.dumps({"tool": name, "argv": a, "wm": os.environ.get("WM_PROJECT_DIR"),
                                                  "cwd": os.getcwd()}) + "\\n")
mode = (here / "mode.txt").read_text() if (here / "mode.txt").exists() else ""
case = pathlib.Path(a[a.index("-case") + 1]) if "-case" in a else pathlib.Path(".")
base = name[:-4] if name.endswith(".exe") else name
if base == "mpiexec":
    i = a.index("-n")
    sys.exit(subprocess.call(a[i + 2:]))
if base == "decomposePar":
    n = int(re.search(r"numberOfSubdomains\\s+(\\d+);", (case / "system" / "decomposeParDict").read_text()).group(1))
    for k in range(n):
        (case / f"processor{k}").mkdir(exist_ok=True)
    sys.exit(0)
if base in ("reconstructPar", "renumberMesh", "mapFields"):
    sys.exit(1 if base in mode else 0)
if base in ("simpleFoam", "rhoSimpleFoam"):
    if "FATAL" in mode:
        print("--> FOAM FATAL ERROR:\\nYanlis sinir kosulu\\n\\nFOAM exiting\\n")
        sys.exit(1)
    cd = (case / "system" / "controlDict").read_text()
    n = int(float(re.search(r"endTime\\s+([-+.\\deE]+);", cd).group(1)) - float(re.search(r"startTime\\s+([-+.\\deE]+);", cd).group(1)
            if "startTime" in cd else 0))
    n = max(1, n)
    print("Create time\\n")
    for i in range(1, n + 1):
        r = 10 ** (-i / 3)
        print(f"Time = {i}\\n\\nsmoothSolver:  Solving for Ux, Initial residual = {r:g}, Final residual = {r / 10:g}, No Iterations 1")
        print(f"GAMG:  Solving for p, Initial residual = {2 * r:g}, Final residual = {r / 5:g}, No Iterations 3")
        print(f"ExecutionTime = {0.1 * i:g} s  ClockTime = {i} s\\n")
        if "TRIGGER" in mode and i == 2:
            print("    Setting trigger 1")
    if "NOCONV" not in mode:
        print(f"SIMPLE solution converged in {n} iterations\\n")
    print("End\\n")
    t = case / str(n)
    t.mkdir(exist_ok=True)
    (t / "U").write_text("x")
    (t / "p").write_text("x")
    if "TRIGGER" in mode:
        bf = "boundaryField\\n{\\n    inlet { type calculated; value uniform %s; }\\n    outlet { type calculated; value uniform %s; }\\n}\\n"
        (t / "pMean").write_text("internalField uniform 0;\\n" + bf % (4.0, 0.25))
        (t / "phiMean").write_text("internalField uniform 0;\\n" + bf % ("-0.02", "0.02"))
    model = json.loads((case / "foamstudio.json").read_text())
    vals = {"p_inlet": 2.0, "p_outlet": 0.5, "mdot_inlet": -0.01}
    for rep in model["reports"]:
        for s in rep["surfaces"]:
            fo = rep["name"] if len(rep["surfaces"]) == 1 else rep["name"] + "__" + s
            d = case / "postProcessing" / fo / "0"
            d.mkdir(parents=True, exist_ok=True)
            (d / "surfaceFieldValue.dat").write_text("# Region type : patch\\n# Time  areaAverage(p)\\n0  1\\n%d  %r\\n" % (n, vals.get(rep["name"], 3.0)))
    sys.exit(0)
sys.exit(0)
'''

FOAM_GUI = '''
import json, sys, os, pathlib
a = sys.argv[1:]
pathlib.Path(__file__).with_name("gui_calls.json").write_text(json.dumps({"argv": a, "save_to": os.environ.get("DESIGNLOOP_SAVE_TO"),
                                                                         "root": os.environ.get("FOAMSTUDIO_FOAM_ROOT")}))
case = pathlib.Path(a[0])
m = json.loads((case / "foamstudio.json").read_text())
for b in m["boundaries"]:
    if b["name"] == "inlet":
        b["vel_mag"] = 12.5
json.dump({"format": "oscar-case-model/1", "saved": "2026-11-28 10:00:00", "case_dir": str(case), "solver": "simpleFoam",
           "model": m}, open(os.environ["DESIGNLOOP_SAVE_TO"], "w"))
'''


@pytest.fixture
def solver_dir(tmp_path):
    d = tmp_path / "solver"
    (d / "GUI").mkdir(parents=True)
    os.symlink(SOLVER / "GUI" / "foamstudio", d / "GUI" / "foamstudio")
    (d / "GUI" / "run_foamstudio.py").write_text(FOAM_GUI)
    root = d / "openfoam"
    (root / "etc").mkdir(parents=True)
    (root / "bin").mkdir()
    (root / "bin" / "libOpenFOAM.dll").write_text("")
    (root / "bin" / "msmpi.dll").write_text("")
    for app in ("simpleFoam", "decomposePar", "reconstructPar", "mapFields", "renumberMesh"):
        write_exe(root / "bin" / f"{app}.exe", FOAM_APP)
    write_exe(root / "mpi" / "bin" / "mpiexec.exe", FOAM_APP)
    return d


def tset(solver_dir):
    return settings(solver_dir=str(solver_dir), solver_python=sys.executable, mesher_dir=str(MESHER))


def fcalls(solver_dir):
    out = []
    for p in (solver_dir / "openfoam" / "bin" / "calls.jsonl", solver_dir / "openfoam" / "mpi" / "bin" / "calls.jsonl"):
        if p.exists():
            out += [json.loads(l) for l in p.read_text().splitlines()]
    return out


def mesh_cell(tmp_path, cells=500):
    case = tmp_path / "mesh" / "foamCase"
    write_minimal_polymesh(case, [("inlet", "patch", 10), ("outlet", "patch", 10), ("walls", "wall", 40)], cells)
    return make_cell("A3", CellType.MESH, outputs={"foam_case": str(case), "patches": [
        {"name": "inlet", "type": "inlet"}, {"name": "outlet", "type": "outlet"}, {"name": "walls", "type": "wall"}]})


def run_setup(tmp_path, solver_dir, params=None, settings_=None, mesh=None):
    cell = make_cell("A4", CellType.SETUP, settings=settings_)
    ctx = make_ctx(cell, tmp_path / "A4", inputs=[mesh or mesh_cell(tmp_path)], params=params, tool_settings=tset(solver_dir))
    r = OscarSetupEngine().update(ctx)
    cell.outputs = r.outputs
    return cell, ctx, r


# ------------------------------------------------------------------------------------------ Kurulum
def test_setup_writes_case_with_real_casewriter(tmp_path, solver_dir):
    cell, ctx, r = run_setup(tmp_path, solver_dir, params={"boundaries.inlet.velocity": 7.5, "run.iterations": 12,
                                                          "boundaries.nope.velocity": 1, "bogus": 2})
    assert r.ok, r.message
    case = Path(r.outputs["case_dir"])
    assert r.outputs["solver"] == "simpleFoam" and Path(r.outputs["model"]).name == "foamstudio.json"
    assert has_polymesh(case) and {p.name for p in (case / "0").iterdir()} >= {"U", "p", "k", "omega", "nut"}
    m = json.loads(Path(r.outputs["model"]).read_text())
    by = {b["name"]: b for b in m["boundaries"]}
    assert by["inlet"]["zone_type"] == "velocity-inlet" and by["inlet"]["vel_mag"] == 7.5      # mesher ipucu + parametre
    assert by["outlet"]["zone_type"] == "pressure-outlet" and by["walls"]["zone_type"] == "wall"
    assert m["run"]["iterations"] == 12
    assert {x["name"] for x in m["reports"]} == {"p_inlet", "mdot_inlet", "p_outlet"}
    cd = (case / "system" / "controlDict").read_text()
    assert "endTime" in cd and "p_inlet" in cd and "surfaceFieldValue" in cd
    assert "7.5" in (case / "0" / "U").read_text()
    assert any("boundaries.nope.velocity" in l for l in ctx.lines) and any("'bogus'" in l for l in ctx.lines)
    # yama türleri vakada: duvar -> wall
    types = {p["name"]: p["foam_type"] for p in read_boundary(case)}
    assert types["walls"] == "wall"


def test_setup_parameters_and_model_reuse(tmp_path, solver_dir):
    cell, ctx, r = run_setup(tmp_path, solver_dir)
    eng = OscarSetupEngine()
    ps = {p["key"]: p for p in eng.available_parameters(ctx)}            # settings'te model yok -> son çıktıdan
    assert ps["boundaries.inlet.velocity"]["unit"] == "m/s" and ps["boundaries.outlet.pressure"]["unit"] == "Pa"
    assert ps["run.iterations"]["value"] == 200
    # kullanıcı modelini ayara koyunca (collect_edit çıktısı gibi) update onu temel alır
    model = json.loads(Path(r.outputs["model"]).read_text())
    model["run"]["iterations"] = 33
    cell2, ctx2, r2 = run_setup(tmp_path / "x", solver_dir, settings_={"model": model}, mesh=mesh_cell(tmp_path / "x"))
    assert json.loads(Path(r2.outputs["model"]).read_text())["run"]["iterations"] == 33
    # SETUP -> SETUP
    ctx3 = make_ctx(make_cell("B4", CellType.SETUP), tmp_path / "B4", inputs=[cell, mesh_cell(tmp_path / "y")],
                    tool_settings=tset(solver_dir))
    r3 = eng.update(ctx3)
    assert r3.ok
    assert eng.accepts(make_cell(type=CellType.SETUP)) and not eng.accepts(make_cell(type=CellType.GEOMETRY))


def test_apply_param_paths():
    from foamstudio.core.model import BoundaryCondition, CaseModel
    m = CaseModel()
    m.boundaries = [BoundaryCondition("inlet", "velocity-inlet"), BoundaryCondition("a.b", "pressure-outlet")]
    apply_param(m, "boundaries.inlet.velocity", 3)
    apply_param(m, "boundaries.a.b.pressure", "10")
    apply_param(m, "run.iterations", 7.0)
    apply_param(m, "general.operating_pressure", 1e5)
    apply_param(m, "boundaries.inlet.vel_mag", 4)
    assert m.boundaries[0].vel_mag == 4.0 and m.boundaries[1].gauge_pressure == 10.0 and m.run.iterations == 7
    assert isinstance(m.run.iterations, int) and m.general.operating_pressure == 1e5
    for bad in ("boundaries.zz.velocity", "boundaries.inlet.zzz", "run.zzz", "boundaries.inlet"):
        with pytest.raises((KeyError, AttributeError)):
            apply_param(m, bad, 1)


def test_model_parameters_energy():
    m = {"models": {"energy": True}, "boundaries": [
        {"name": "in", "zone_type": "mass-flow-inlet", "mass_flow": 0.3, "temperature": 500},
        {"name": "out", "zone_type": "pressure-outlet"},
        {"name": "w", "zone_type": "wall", "thermal_condition": "temperature", "wall_temperature": 400}]}
    keys = {p["key"]: p for p in model_parameters(m)}
    assert keys["boundaries.in.mass_flow"]["value"] == 0.3 and keys["boundaries.in.temperature"]["unit"] == "K"
    assert "boundaries.w.wall_temperature" in keys and "boundaries.out.pressure" in keys


def test_setup_fails_without_mesh(tmp_path, solver_dir):
    ctx = make_ctx(make_cell("A4", CellType.SETUP), tmp_path / "A4", inputs=[], tool_settings=tset(solver_dir))
    r = OscarSetupEngine().update(ctx)
    assert not r.ok and "ağ yok" in r.message
    ctx = make_ctx(make_cell("A4", CellType.SETUP), tmp_path / "A4", inputs=[mesh_cell(tmp_path)],
                   tool_settings=settings(solver_dir=str(tmp_path / "yok")))
    r = OscarSetupEngine().update(ctx)
    assert not r.ok and "MiHAD CFD bulunamadı" in r.message
    assert OscarSetupEngine().validate(ctx)


def test_setup_edit_collect(tmp_path, solver_dir):
    cell, ctx, r = run_setup(tmp_path, solver_dir)
    eng = OscarSetupEngine()
    assert eng.collect_edit(ctx) is None
    proc = eng.edit(ctx)
    assert proc.wait(30) == 0
    g = json.load(open(solver_dir / "GUI" / "gui_calls.json")) if (solver_dir / "GUI" / "gui_calls.json").exists() else None
    assert g and g["argv"][0].endswith(os.path.join("A4", "case")) and "--no-launcher" in g["argv"]
    assert g["save_to"].endswith("edit_save.json") and g["root"].endswith("openfoam")
    upd = eng.collect_edit(ctx)
    assert upd["solver"] == "simpleFoam"
    assert {b["name"]: b for b in upd["model"]["boundaries"]}["inlet"]["vel_mag"] == 12.5
    cell.settings.update(upd)
    ps = {p["key"]: p for p in eng.available_parameters(ctx)}
    assert ps["boundaries.inlet.velocity"]["value"] == 12.5


def test_setup_edit_reuses_unchanged_case(tmp_path, solver_dir):
    """Çift tık hızlı yolu: girdiler değişmediyse vaka yeniden kurulmaz (ağ kopyası + alan yazımı atlanır)."""
    cell, ctx, r = run_setup(tmp_path, solver_dir)
    assert r.ok, r.message
    eng = OscarSetupEngine()
    case = Path(r.outputs["case_dir"])
    marker = case / "isaret.txt"
    marker.write_text("x")
    assert eng.reusable_case(ctx) is not None
    assert eng.edit(ctx).wait(30) == 0
    assert marker.exists()                                           # yeniden kurulmadı
    g = json.load(open(solver_dir / "GUI" / "gui_calls.json"))
    assert g["argv"][0] == str(case) and g["save_to"].endswith("edit_save.json")
    # hücre ayarı değişti -> yeniden kurulur
    cell.settings = {**(cell.settings or {}), "auto_reports": False}
    ctx.cell = cell
    assert eng.reusable_case(ctx) is None
    assert eng.edit(ctx).wait(30) == 0
    assert not marker.exists()
    # üst ağ dosyası değişti -> yeniden kurulur
    marker.write_text("x")
    assert eng.reusable_case(ctx) is not None
    owner = Path(ctx.inputs[0].outputs["foam_case"]) / "constant" / "polyMesh" / "owner"
    owner.write_text(owner.read_text() + "\n")
    assert eng.reusable_case(ctx) is None
    # parametre değişti -> yeniden kurulur
    eng.prepare_case(ctx)
    assert eng.reusable_case(ctx) is not None
    ctx.params = {"boundaries.inlet.velocity": 3.0}
    assert eng.reusable_case(ctx) is None


def test_setup_edit_uses_case_prepared_in_worker(tmp_path, solver_dir, monkeypatch):
    """Düzenle: vaka edit_prepare'de (işçi iş parçacığı) bir kez yazılır, edit() onu yeniden yazmadan açar."""
    cell, ctx, r = run_setup(tmp_path, solver_dir)
    eng = OscarSetupEngine()
    assert eng.edit_prepare_needed(ctx) is False                     # girdiler aynı: hazırlık gerekmez
    cell.settings = {**(cell.settings or {}), "auto_reports": False}
    ctx.cell = cell
    assert eng.edit_prepare_needed(ctx) is True
    calls = []
    real = eng.prepare_case
    monkeypatch.setattr(eng, "prepare_case", lambda *a, **k: calls.append(1) or real(*a, **k))
    eng.edit_prepare(ctx)
    assert eng.edit(ctx).wait(30) == 0 and calls == [1]
    # hazırlıktan sonra girdi değişirse eski hazırlık kullanılmaz
    eng.edit_prepare(ctx)
    ctx.params = {"boundaries.inlet.velocity": 3.0}
    assert eng.edit(ctx).wait(30) == 0 and len(calls) == 3


def test_setup_edit_prepare_error_is_reported_by_edit(tmp_path, solver_dir, monkeypatch):
    """Hazırlık hatası yutulmaz ve vaka ikinci kez denenmez: edit() aynı iletiyi verir. İptal hata sayılmaz."""
    cell, ctx, r = run_setup(tmp_path, solver_dir)
    eng = OscarSetupEngine()
    calls = []

    def fail(*_a, **_k):
        calls.append(1)
        raise EngineError("ağ okunamadı")
    monkeypatch.setattr(eng, "prepare_case", fail)
    eng.edit_prepare(ctx)
    with pytest.raises(EngineError, match="ağ okunamadı"):
        eng.edit(ctx)
    assert calls == [1]

    def cancelled(*_a, **_k):
        raise EngineCancelled()
    monkeypatch.setattr(eng, "prepare_case", cancelled)
    with pytest.raises(EngineCancelled):
        eng.edit_prepare(ctx)


def test_setup_edit_rebuilds_after_external_save(tmp_path, solver_dir):
    """MiHAD CFD'de dışarıdan kaydedilen model hızlı yolu kapatır; tam yol modeli hücreye alır."""
    cell, ctx, r = run_setup(tmp_path, solver_dir)
    eng = OscarSetupEngine()
    mf = Path(r.outputs["model"])
    data = json.loads(mf.read_text())
    data["run"]["iterations"] = 777
    mf.write_text(json.dumps(data))
    os.utime(mf, ns=(1, 1))
    assert eng.reusable_case(ctx) is None
    assert eng.edit(ctx).wait(30) == 0
    assert cell.settings["model"]["run"]["iterations"] == 777
    # yarıda kalan yazım (imzasız damga) hızlı yolla açılmaz
    rec = json.loads((ctx.workdir / ".written_stamp.json").read_text())
    rec.pop("sig")
    (ctx.workdir / ".written_stamp.json").write_text(json.dumps(rec))
    assert eng.reusable_case(ctx) is None


# ------------------------------------------------------------------------------------------ Çözüm
def run_solution(tmp_path, solver_dir, setup, params=None, settings_=None, extra_inputs=(), uid="A5"):
    cell = make_cell(uid, CellType.SOLUTION, settings=settings_)
    ctx = make_ctx(cell, tmp_path / uid, inputs=[setup, *extra_inputs], params=params, tool_settings=tset(solver_dir))
    r = OscarSolutionEngine().update(ctx)
    cell.outputs = r.outputs
    return cell, ctx, r


def test_solution_serial(tmp_path, solver_dir):
    setup, _c, _r = run_setup(tmp_path, solver_dir)
    cell, ctx, r = run_solution(tmp_path, solver_dir, setup, params={"iterations": 9})
    assert r.ok, r.message
    c = fcalls(solver_dir)
    assert c[-1]["tool"] == "simpleFoam.exe" and c[-1]["argv"] == ["-case", str(tmp_path / "A5" / "case")]
    assert c[-1]["wm"].endswith("openfoam") and c[-1]["cwd"] == str(tmp_path / "A5" / "case")
    o = r.outputs
    assert o["converged"] is True and o["latest_time"] == "9" and os.path.isfile(o["log"])
    assert r.out_params["iterations_done"] == 9.0 and r.out_params["converged"] == 1.0
    assert r.out_params["res_x_velocity"] == pytest.approx(10 ** (-9 / 3)) and r.out_params["res_continuity"] > 0
    # Kurulum vakası bozulmadı, çözüm kendi kopyasında
    assert not (tmp_path / "A4" / "case" / "9").exists()
    assert "controlDict" in os.listdir(tmp_path / "A5" / "case" / "system")
    # günlük seyreltilmiş ama ilk ve yakınsama satırları var
    assert any("solution converged" in l for l in ctx.lines)
    assert sum(1 for l in ctx.lines if l.startswith("Time = ")) < 9


def test_solution_failures(tmp_path, solver_dir):
    setup, _c, _r = run_setup(tmp_path, solver_dir)
    bin_ = solver_dir / "openfoam" / "bin"
    (bin_ / "mode.txt").write_text("FATAL")
    cell, ctx, r = run_solution(tmp_path, solver_dir, setup)
    assert not r.ok and "ölümcül" in r.message and "Yanlis" in r.message
    (bin_ / "mode.txt").write_text("NOCONV")
    cell, ctx, r = run_solution(tmp_path, solver_dir, setup, params={"iterations": 4})
    assert r.ok and r.outputs["converged"] is False and r.out_params["converged"] == 0.0
    # çözücü yok / vaka yok
    ctx = make_ctx(make_cell("A5", CellType.SOLUTION), tmp_path / "z", inputs=[], tool_settings=tset(solver_dir))
    assert "kurulmuş vaka yok" in OscarSolutionEngine().update(ctx).message
    ctx = make_ctx(make_cell("A5", CellType.SOLUTION), tmp_path / "z", inputs=[setup],
                   tool_settings=settings(solver_dir=str(tmp_path / "bos"), foam_root=str(tmp_path / "yok"),
                                          mesher_dir=str(MESHER)))
    r = OscarSolutionEngine().update(ctx)
    assert not r.ok


def test_solution_parallel_sequence(tmp_path, solver_dir):
    setup, _c, _r = run_setup(tmp_path, solver_dir)
    cell, ctx, r = run_solution(tmp_path, solver_dir, setup, params={"nprocs": 3, "iterations": 5})
    assert r.ok, r.message
    seq = [(x["tool"], x["argv"]) for x in fcalls(solver_dir)]
    names = [t for t, _a in seq]
    assert names.count("simpleFoam.exe") == 1 and "-parallel" in [a for t, a in seq if t == "simpleFoam.exe"][0]
    i_dec, i_mpi, i_rec = names.index("decomposePar.exe"), names.index("mpiexec.exe"), names.index("reconstructPar.exe")
    b = [t for t in names if t != "mpiexec.exe"]       # mpiexec kendi dizinine kaydeder; bin içi sıra:
    assert b == ["decomposePar.exe", "simpleFoam.exe", "reconstructPar.exe"] or b[0] == "decomposePar.exe" and b[-1] == "reconstructPar.exe"
    case = str(tmp_path / "A5" / "case")
    mp = seq[i_mpi][1]
    assert mp[:2] == ["-n", "3"] and mp[2].endswith("simpleFoam.exe") and mp[3:] == ["-parallel", "-case", case]
    assert seq[i_dec][1] == ["-force", "-case", case] and seq[i_rec][1] == ["-latestTime", "-case", case]
    assert "numberOfSubdomains 3" in (tmp_path / "A5" / "case" / "system" / "decomposeParDict").read_text() or \
        re.search(r"numberOfSubdomains\s+3;", (tmp_path / "A5" / "case" / "system" / "decomposeParDict").read_text())
    assert (tmp_path / "A5" / "case" / "processor2").is_dir()


def test_solution_from_previous_uses_mapfields(tmp_path, solver_dir, monkeypatch):
    """Bağlı çözüm hücresi + alan aktarımı (alan_aktarim) kullanılamıyor: eski mapFields yoluna düşülür."""
    monkeypatch.setitem(sys.modules, "workbench.engines.alan_aktarim", None)     # içe aktarma ImportError verir
    import workbench.engines.solution_oscar as so
    monkeypatch.setattr(so, "INIT_SOURCE_DEFAULT", "auto")     # init_source verilmemiş = Yerel Güncelleme açık gibi
    setup, _c, _r = run_setup(tmp_path, solver_dir)
    first, _ctx, r1 = run_solution(tmp_path, solver_dir, setup, uid="A5", params={"iterations": 4})
    cell, ctx, r2 = run_solution(tmp_path, solver_dir, setup, uid="B5", extra_inputs=[first], params={"iterations": 4})
    assert r2.ok
    mf = [x for x in fcalls(solver_dir) if x["tool"] == "mapFields.exe"]
    assert len(mf) == 1
    a = mf[0]["argv"]
    assert a[0] == r1.outputs["case_dir"] and a[1:3] == ["-sourceTime", "4"] and "-consistent" in a     # aynı ağ
    assert a[-2:] == ["-case", str(tmp_path / "B5" / "case")]
    assert (tmp_path / "B5" / "case" / "system" / "mapFieldsDict").is_file()
    # mapFields başarısız -> uyarıyla devam
    (solver_dir / "openfoam" / "bin" / "mode.txt").write_text("mapFields")
    cell, ctx, r3 = run_solution(tmp_path, solver_dir, setup, uid="C5", extra_inputs=[first], params={"iterations": 4})
    assert r3.ok and any("mapFields başarısız" in l for l in ctx.lines)
    # init_from_previous kapalı
    n0 = len(fcalls(solver_dir))
    cell, ctx, r4 = run_solution(tmp_path, solver_dir, setup, uid="D5", extra_inputs=[first], params={"iterations": 4},
                                 settings_={"init_from_previous": False})
    assert not [x for x in fcalls(solver_dir)[n0:] if x["tool"] == "mapFields.exe"]
    assert r4.outputs["init_source_used"] == "none" and r2.outputs["init_source_used"] == "linked"
    assert r2.out_params["init_mapped"] == 1.0 and r3.out_params["init_mapped"] == 0.0


def test_solution_validate(tmp_path, solver_dir):
    ctx = make_ctx(make_cell("A5", CellType.SOLUTION), tmp_path, tool_settings=tset(solver_dir))
    assert OscarSolutionEngine().validate(ctx) == []
    ctx = make_ctx(make_cell("A5", CellType.SOLUTION), tmp_path, tool_settings=tset(solver_dir), params={"nprocs": 4})
    assert OscarSolutionEngine().validate(ctx) == []         # msmpi var
    (solver_dir / "openfoam" / "bin" / "msmpi.dll").unlink()
    assert "MS-MPI" in OscarSolutionEngine().validate(ctx)[0]


# ------------------------------------------------------------------------------------------ Sonuçlar
def test_dat_parsing_and_display(tmp_path):
    p = tmp_path / "x.dat"
    p.write_text("# Time  sum(phi)\n0 (1 2 3)\n10 (3 4 12)\n\n")
    assert parse_dat_last(p) == [10.0, 3.0, 4.0, 12.0]
    model = {"materials": [{"name": "air", "density": 1.2}], "cell_zones": [{"material": "air"}], "general": {"operating_pressure": 1e5}}
    assert display_value({"operation": "mass-flow-rate"}, [-0.5], model, True) == pytest.approx(0.6)
    assert display_value({"quantity": "p", "operation": "area-weighted-average"}, [10.0], model, True) == pytest.approx(12.0)
    assert display_value({"quantity": "p", "operation": "area-weighted-average"}, [101000.0], model, False) == pytest.approx(1000.0)
    assert display_value({"quantity": "U", "operation": "max"}, [3, 4, 0], model, True) == pytest.approx(5.0)
    assert display_value({"kind": "force", "direction": [0, 2, 0]}, [1, 2, 3], model, True) == pytest.approx(2.0)
    assert fo_names({"name": "a b", "kind": "surface", "surfaces": ["x", "y"]}) == [("a_b__x", "x"), ("a_b__y", "y")]
    assert fo_names({"name": "f", "kind": "force", "surfaces": ["x", "y"]}) == [("f", None)]


def test_results_chain_with_real_setup_and_fake_solver(tmp_path, solver_dir):
    setup, _c, _r = run_setup(tmp_path, solver_dir)
    sol, _ctx, rs = run_solution(tmp_path, solver_dir, setup, params={"iterations": 6})
    assert rs.ok
    cell = make_cell("A6", CellType.RESULTS)
    ctx = make_ctx(cell, tmp_path / "A6", inputs=[sol], tool_settings=tset(solver_dir))
    eng = OscarResultsEngine()
    r = eng.update(ctx)
    assert r.ok, r.message
    rho = 1.225      # CaseModel varsayılan hava
    assert r.out_params["p_inlet"] == pytest.approx(2.0 * rho)         # kinematik basınç x yoğunluk
    assert r.out_params["p_outlet"] == pytest.approx(0.5 * rho)
    assert r.out_params["mdot_inlet"] == pytest.approx(0.01 * rho)     # içeri pozitif
    assert r.out_params["pressure_drop"] == pytest.approx(1.5 * rho)
    assert Path(r.outputs["report_csv"]).read_text().splitlines()[0] == "key,value"
    assert Path(r.outputs["foam_file"]).is_file()
    cell.outputs = r.outputs
    names = {p["key"] for p in eng.available_parameters(ctx)}
    assert {"p_inlet", "pressure_drop", "mdot_inlet"} <= names
    # türetilmiş ifade + ekstra çıkarım
    cell.settings = {"derived": {"dp_kPa": "pressure_drop/1000"}, "extract": [{"key": "p_raw", "fo": "p_inlet", "column": 1}]}
    r2 = eng.update(ctx)
    assert r2.out_params["dp_kPa"] == pytest.approx(1.5 * rho / 1000) and r2.out_params["p_raw"] == 2.0
    # karşılaştırma: ikinci Results girdisi
    other = make_cell("B6", CellType.RESULTS, outputs={"metrics": {"pressure_drop": 99.0, "extra": 1.0}})
    ctx2 = make_ctx(make_cell("C6", CellType.RESULTS), tmp_path / "C6", inputs=[sol, other], tool_settings=tset(solver_dir))
    r3 = eng.update(ctx2)
    rows = Path(r3.outputs["comparison_csv"]).read_text().splitlines()
    assert rows[0].startswith("cell,") and "pressure_drop" in rows[0]
    assert any(l.startswith("C6,") for l in rows) and any(l.startswith("B6,") for l in rows)
    # yalnız karşılaştırma (çözüm yok)
    ctx3 = make_ctx(make_cell("D6", CellType.RESULTS), tmp_path / "D6", inputs=[other], tool_settings=tset(solver_dir))
    assert eng.update(ctx3).ok
    assert not eng.update(make_ctx(make_cell("E6", CellType.RESULTS), tmp_path / "E6", inputs=[])).ok


def test_open_results_commands(tmp_path, solver_dir):
    setup, _c, _r = run_setup(tmp_path, solver_dir)
    sol, _ctx, rs = run_solution(tmp_path, solver_dir, setup, params={"iterations": 3})
    eng = OscarResultsEngine()
    cell = make_cell("A6", CellType.RESULTS, outputs={"case_dir": rs.outputs["case_dir"]})
    ctx = make_ctx(cell, tmp_path / "A6", inputs=[sol], tool_settings=tset(solver_dir))
    cmd = eng.viewer_command(ctx)
    assert cmd[1].endswith("run_foamstudio.py") and cmd[2] == rs.outputs["case_dir"] and cmd[3] == "--no-launcher"
    pv = write_exe(tmp_path / "pv" / "paraview", "")
    cell.settings = {"viewer": "paraview"}
    ctx.settings = settings(solver_dir=str(solver_dir), solver_python=sys.executable, paraview_exe=str(pv))
    cmd = eng.viewer_command(ctx)
    assert cmd[0] == str(pv) and cmd[1].endswith(".foam")
    eng.open_results(ctx)


# ------------------------------------------------------------------------------------------ Dış Veri
def test_external_data_kinds(tmp_path):
    eng = ExternalDataEngine()
    step = tmp_path / "a.STEP"
    step.write_text("x")
    for fn, key in (("g.step", "step"), ("m.pcad", "pcad"), ("x.msh", "fluent_msh")):
        f = tmp_path / fn
        f.write_text("x")
        assert classify(f)[0] == key
        cell = make_cell("B1", CellType.EXTERNAL_DATA, settings={"path": str(f)})
        r = eng.update(make_ctx(cell, tmp_path / ("w_" + fn)))
        assert r.ok and r.outputs[key] == str(tmp_path / ("w_" + fn) / fn) and r.outputs["kind"] == key
        cell.settings["copy"] = False
        assert eng.update(make_ctx(cell, tmp_path / "w2")).outputs[key] == str(f)
    assert classify(step)[0] == "step"
    bad = tmp_path / "x.dat"
    bad.write_text("x")
    cell = make_cell("B1", CellType.EXTERNAL_DATA, settings={"path": str(bad)})
    assert "Desteklenmeyen" in eng.update(make_ctx(cell, tmp_path / "w3")).message
    assert eng.validate(make_ctx(cell, tmp_path))
    assert eng.update(make_ctx(make_cell(settings={}), tmp_path / "w4")).message.startswith("Dış veri bulunamadı")
    assert not eng.accepts(make_cell(type=CellType.GEOMETRY))


def test_external_polymesh_dir(tmp_path):
    case = tmp_path / "ext" / "case"
    write_minimal_polymesh(case, [("a", "patch", 3), ("w", "wall", 9)], 123)
    eng = ExternalDataEngine()
    for src, copy in ((case, True), (case / "constant" / "polyMesh", True), (case, False), (case / "constant" / "polyMesh", False)):
        cell = make_cell("B1", CellType.EXTERNAL_DATA, settings={"path": str(src), "copy": copy})
        r = eng.update(make_ctx(cell, tmp_path / f"w{copy}{src.name}"))
        assert r.ok, r.message
        assert r.outputs["cells"] == 123 and has_polymesh(r.outputs["foam_case"])
        assert [p["name"] for p in r.outputs["patches"]] == ["a", "w"]
    # Setup, Dış Veri polyMesh'ini doğrudan alır
    ext = make_cell("B1", CellType.EXTERNAL_DATA, outputs=r.outputs)
    assert OscarSetupEngine().accepts(ext) and not OscarSetupEngine().accepts(
        make_cell(type=CellType.EXTERNAL_DATA, outputs={"step": "x"}))


def test_foamtools_boundary_and_counts(tmp_path):
    write_minimal_polymesh(tmp_path / "c", [("a", "patch", 3), ("w", "wall", 9)], 10)
    b = read_boundary(tmp_path / "c")
    assert b[1] == {"name": "w", "foam_type": "wall", "nFaces": 9, "startFace": 33}
    assert read_counts(tmp_path / "c")["nCells"] == 10
    assert patches_of(tmp_path / "c", {"a": "inlet"})[0]["type"] == "inlet"


# ------------------------------------------------------------------------------------------ Yakınsama sonrası ortalama
def _make_ewt(setup):
    mp = Path(setup.outputs["model"])
    d = json.loads(mp.read_text())
    m = d["model"] if "model" in d and "models" not in d else d
    m["models"]["viscous"].update({"model": "k-epsilon", "ke_variant": "realizable", "near_wall": "enhanced"})
    m["residuals"]["check_convergence"] = True
    mp.write_text(json.dumps(d))


def _fv_solution(case):
    return (case / "system" / "fvSolution").read_text()


def test_solution_ewt_default_average(tmp_path, solver_dir):
    setup, _c, _r = run_setup(tmp_path, solver_dir)
    _make_ewt(setup)
    cell, ctx, r = run_solution(tmp_path, solver_dir, setup, params={"iterations": 6})
    assert r.ok, r.message
    case = tmp_path / "A5" / "case"
    cd = (case / "system" / "controlDict").read_text()
    assert "convergenceTrigger" in cd and "convergenceEnd" in cd and "residualControl" not in _fv_solution(case)
    # tetik en başta değil ama ortalamadan önce; bitiş listenin sonunda
    assert cd.index("convergenceTrigger") < cd.index("convergenceAverage") < cd.index("convergenceEnd")
    fo_names_in_order = re.findall(r"^    (\w+)\s*$", cd[cd.index("functions"):], re.M)
    assert fo_names_in_order[-1] == "convergenceEnd"
    assert "maxDuration" in cd and re.search(r"duration\s+300;", cd)
    m = json.loads((case / "foamstudio.json").read_text())
    m = m.get("model", m)
    assert m["residuals"]["average_iterations"] == 300
    assert any("300 iterasyon" in l for l in ctx.lines)


def test_solution_average_param_zero_keeps_residual_control(tmp_path, solver_dir):
    setup, _c, _r = run_setup(tmp_path, solver_dir)
    _make_ewt(setup)
    cell, ctx, r = run_solution(tmp_path, solver_dir, setup, params={"iterations": 6, "average_iterations": 0})
    assert r.ok, r.message
    case = tmp_path / "A5" / "case"
    fv = _fv_solution(case)
    assert "residualControl" in fv and "epsilon" not in fv[fv.index("residualControl"):].split("}")[0]
    assert "convergenceTrigger" not in (case / "system" / "controlDict").read_text()
    assert any("ortalamasız durur" in l for l in ctx.lines)


def test_solution_non_ewt_unchanged(tmp_path, solver_dir):
    setup, _c, _r = run_setup(tmp_path, solver_dir)
    cell, ctx, r = run_solution(tmp_path, solver_dir, setup, params={"iterations": 6})
    assert r.ok, r.message
    case = tmp_path / "A5" / "case"
    assert "residualControl" in _fv_solution(case)
    assert "convergenceTrigger" not in (case / "system" / "controlDict").read_text()
    assert r.outputs["averaged_reports"] is False


def test_solution_reports_from_mean_fields(tmp_path, solver_dir, monkeypatch):
    import numpy as np
    from workbench.engines import foam_fallback as ff
    monkeypatch.setattr(ff, "_patch_areas_vec", lambda c, m, n: {
        "inlet": (np.array([1.0, 3.0]), np.array([0, 1])), "outlet": (np.array([2.0]), np.array([0]))})
    setup, _c, _r = run_setup(tmp_path, solver_dir)
    _make_ewt(setup)
    (solver_dir / "openfoam" / "bin" / "mode.txt").write_text("NOCONV TRIGGER")
    cell, ctx, r = run_solution(tmp_path, solver_dir, setup, params={"iterations": 6})
    assert r.ok, r.message
    assert r.outputs["converged"] is True and r.outputs["averaged_reports"] is True
    case = tmp_path / "A5" / "case"
    model = json.loads((case / "foamstudio.json").read_text())
    model = model.get("model", model)
    got = collect_metrics(case, model, "simpleFoam")
    reps = {x["name"]: x for x in model["reports"]}
    # anlık değerler 2.0 / 0.5 / -0.01 idi; ortalama alanlardan 4.0 / 0.25 / -0.02*2 yüz
    assert got["p_inlet"] == pytest.approx(display_value(reps["p_inlet"], [4.0], model, True))
    assert got["p_outlet"] == pytest.approx(display_value(reps["p_outlet"], [0.25], model, True))
    assert got["mdot_inlet"] == pytest.approx(display_value(reps["mdot_inlet"], [-0.04], model, True))
    assert (case / "postProcessing" / "p_inlet" / "6" / "surfaceFieldValue.dat").is_file()
