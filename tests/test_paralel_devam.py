"""Çözüm hücresi: paralel koşuyu durdur / kaldığı yerden devam et (gereksiz decomposePar / reconstructPar yok).

Sahte OpenFOAM araçları gerçek dosya düzenini taklit eder: decomposePar processor*/constant/polyMesh ve istenen zaman
dizinlerini yazar, reconstructPar processor0'daki zamanı köke kopyalar, çözücü foamstudio.stop görünce o anki zamanı
yazıp çıkar (nazik durdurma)."""
import json
import os
import re
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_engines_common import CellType, MESHER, SOLVER, make_cell, make_ctx, settings, stub_fgmengine, write_exe  # noqa: E402

from workbench.engines.foamtools import write_minimal_polymesh  # noqa: E402
from workbench.engines.setup_oscar import OscarSetupEngine  # noqa: E402
from workbench.engines import solution_oscar as so  # noqa: E402
from workbench.engines.solution_oscar import OscarSolutionEngine  # noqa: E402

pytestmark = pytest.mark.skipif(not (SOLVER / "GUI" / "foamstudio" / "core" / "model.py").is_file(),
                                reason="solver başvuru kopyası yok")
stub_fgmengine()

FOAM_APP = r'''
import sys, re, json, os, pathlib, shutil, subprocess, time
a = sys.argv[1:]
here = pathlib.Path(__file__).resolve().parent
name = pathlib.Path(__file__).name
base = name[:-4] if name.endswith(".exe") else name
(here / "calls.jsonl").open("a").write(json.dumps({"tool": base, "argv": a}) + "\n")
case = pathlib.Path(a[a.index("-case") + 1]) if "-case" in a else pathlib.Path(".")

def times(d):
    out = []
    for p in d.iterdir() if d.is_dir() else []:
        try:
            out.append((float(p.name), p.name))
        except ValueError:
            pass
    return [n for _v, n in sorted(out)]

if base == "mpiexec":
    i = a.index("-n")
    sys.exit(subprocess.call(a[i + 2:]))
if base == "decomposePar":
    n = int(re.search(r"numberOfSubdomains\s+(\d+);", (case / "system" / "decomposeParDict").read_text()).group(1))
    for old in case.glob("processor*"):
        shutil.rmtree(old)
    sel = [a[a.index("-time") + 1]] if "-time" in a else (times(case)[-1:] if "-latestTime" in a else times(case))
    for k in range(n):
        pd = case / f"processor{k}"
        (pd / "constant" / "polyMesh").mkdir(parents=True)
        (pd / "constant" / "polyMesh" / "boundary").write_text("b")
        for t in sel:
            shutil.copytree(case / t, pd / t)
    sys.exit(0)
if base == "reconstructPar":
    p0 = case / "processor0"
    t = a[a.index("-time") + 1] if "-time" in a else times(p0)[-1]
    shutil.rmtree(case / t, ignore_errors=True)
    shutil.copytree(p0 / t, case / t)
    sys.exit(0)
if base == "renumberMesh":
    sys.exit(0)
if base == "simpleFoam":
    cd = (case / "system" / "controlDict").read_text()
    end = int(float(re.search(r"endTime\s+([-+.\deE]+);", cd).group(1)))
    start = int(float(re.search(r"startTime\s+([-+.\deE]+);", cd).group(1)))
    par = "-parallel" in a
    dirs = sorted(case.glob("processor*")) if par else [case]
    src = str(start) if (dirs[0] / str(start)).is_dir() else times(dirs[0])[0]
    fields = [p.name for p in (dirs[0] / src).iterdir() if p.is_file()] or ["U", "p"]

    def write(t):
        for d in dirs:
            (d / str(t)).mkdir(exist_ok=True)
            for f in fields:
                (d / str(t) / f).write_text("x")

    print("Create time\n")
    for i in range(start + 1, end + 1):
        r = 10 ** (-i / 30)
        print(f"Time = {i}\n\nsmoothSolver:  Solving for Ux, Initial residual = {r:g}, Final residual = {r / 10:g}, No Iterations 1")
        print(f"ExecutionTime = {0.1 * i:g} s  ClockTime = {i} s\n", flush=True)
        time.sleep(0.03)
        if (case / "foamstudio.stop").exists():
            write(i)
            print("End\n")
            sys.exit(0)
    write(end)
    print("End\n")
    sys.exit(0)
sys.exit(0)
'''


CORRECTED = Path(__file__).resolve().parents[1] / "bilesenler" / "mihad_corrected"


@pytest.fixture(params=["solver", "mihad_corrected"])
def solver_dir(tmp_path, request):
    d = tmp_path / request.param
    (d / "GUI").mkdir(parents=True)
    gui = CORRECTED if request.param == "mihad_corrected" else SOLVER
    os.symlink(gui / "GUI" / "foamstudio", d / "GUI" / "foamstudio")
    root = d / "openfoam"
    (root / "etc").mkdir(parents=True)
    (root / "etc" / "bashrc").write_text("export WM_PROJECT_VERSION=v2106\n")
    (root / "bin").mkdir()
    (root / "bin" / "libOpenFOAM.dll").write_text("")
    (root / "bin" / "msmpi.dll").write_text("")
    for app in ("simpleFoam", "decomposePar", "reconstructPar", "renumberMesh"):
        write_exe(root / "bin" / f"{app}.exe", FOAM_APP)
    write_exe(root / "mpi" / "bin" / "mpiexec.exe", FOAM_APP)
    return d


def tset(solver_dir):
    return settings(solver_dir=str(solver_dir), solver_python=sys.executable, mesher_dir=str(MESHER))


def calls(solver_dir):
    p = solver_dir / "openfoam" / "bin" / "calls.jsonl"
    return [json.loads(l) for l in p.read_text().splitlines()] if p.exists() else []


def tools(solver_dir, since=0):
    return [c["tool"] for c in calls(solver_dir)[since:]]


@pytest.fixture
def setup(tmp_path, solver_dir):
    case = tmp_path / "mesh" / "foamCase"
    write_minimal_polymesh(case, [("inlet", "patch", 10), ("outlet", "patch", 10), ("walls", "wall", 40)], 500)
    mesh = make_cell("A3", CellType.MESH, outputs={"foam_case": str(case), "patches": [
        {"name": "inlet", "type": "inlet"}, {"name": "outlet", "type": "outlet"}, {"name": "walls", "type": "wall"}]})
    cell = make_cell("A4", CellType.SETUP)
    ctx = make_ctx(cell, tmp_path / "A4", inputs=[mesh], tool_settings=tset(solver_dir))
    r = OscarSetupEngine().update(ctx)
    assert r.ok, r.message
    cell.outputs = r.outputs
    return cell


def solve(tmp_path, solver_dir, setup, nprocs, iterations=40, stop_at=None, extra=None):
    """Çözüm hücresini koştur; stop_at verilirse o iterasyon günlüğe düşünce kullanıcı Durdur'a basmış olur."""
    cancel = threading.Event()
    lines = []

    def log(line):
        lines.append(line)
        if stop_at is not None and line.strip() == f"Time = {stop_at}":
            cancel.set()

    st = {"run_mode": "parallel" if nprocs > 1 else "serial", "nprocs": nprocs, "iterations": iterations,
          "log_every": 1, **(extra or {})}
    cell = make_cell("A5", CellType.SOLUTION, settings=st)
    ctx = make_ctx(cell, tmp_path / "A5", inputs=[setup], tool_settings=tset(solver_dir), log=log, cancel=cancel)
    r = OscarSolutionEngine().update(ctx)
    return r, lines


def proc_time(case):
    return so.latest_time_dir(case / "processor0")


def test_stop_keeps_decomposed_case_and_resume_skips_decompose(tmp_path, solver_dir, setup):
    case = tmp_path / "A5" / "case"
    r, lines = solve(tmp_path, solver_dir, setup, 2, stop_at=3)
    assert not r.ok and r.message == "İptal edildi"
    # durdurmada birleştirme yok, parçalar yerinde
    assert tools(solver_dir).count("decomposePar") == 1 and "reconstructPar" not in tools(solver_dir)
    t_stop = proc_time(case)
    assert t_stop and 3 <= int(t_stop) < 40
    assert so.read_run_state(case)["durum"] == "durduruldu"
    n0 = len(calls(solver_dir))
    r, lines = solve(tmp_path, solver_dir, setup, 2)
    assert r.ok, r.message
    seq = tools(solver_dir, n0)
    assert "decomposePar" not in seq and "renumberMesh" not in seq
    assert seq.count("simpleFoam") == 1 and seq[-1] == "reconstructPar"
    cd = (case / "system" / "controlDict").read_text()
    assert float(re.search(r"startTime\s+(\S+);", cd).group(1)) == float(t_stop)
    assert float(re.search(r"endTime\s+(\S+);", cd).group(1)) == 40      # üst sınır toplam iterasyon
    assert r.outputs["latest_time"] == "40" and r.outputs["init_source_used"] == "devam"
    assert r.out_params["iterations_done"] == 40.0
    assert any("decomposePar / reconstructPar yok" in l for l in lines)
    assert (case / "log.simpleFoam.onceki").is_file()
    assert so.read_run_state(case)["durum"] == "tamam"


def test_resume_with_other_core_count_redistributes_once(tmp_path, solver_dir, setup):
    case = tmp_path / "A5" / "case"
    solve(tmp_path, solver_dir, setup, 2, stop_at=3)
    t_stop = proc_time(case)
    n0 = len(calls(solver_dir))
    r, _l = solve(tmp_path, solver_dir, setup, 3)
    assert r.ok, r.message
    c = calls(solver_dir)[n0:]
    assert [x["tool"] for x in c] == ["reconstructPar", "decomposePar", "simpleFoam", "reconstructPar"]
    assert c[0]["argv"][:2] == ["-time", t_stop] and c[1]["argv"][:3] == ["-force", "-time", t_stop]
    assert (case / "processor2").is_dir() and r.outputs["latest_time"] == "40"


def test_resume_serial_from_parallel(tmp_path, solver_dir, setup):
    case = tmp_path / "A5" / "case"
    solve(tmp_path, solver_dir, setup, 2, stop_at=3)
    t_stop = proc_time(case)
    n0 = len(calls(solver_dir))
    r, _l = solve(tmp_path, solver_dir, setup, 1)
    assert r.ok, r.message
    c = calls(solver_dir)[n0:]
    assert [x["tool"] for x in c] == ["reconstructPar", "simpleFoam"]
    assert c[0]["argv"][:2] == ["-time", t_stop] and "-parallel" not in c[1]["argv"]
    assert not list(case.glob("processor*")) and r.outputs["latest_time"] == "40"


def test_serial_stop_and_resume(tmp_path, solver_dir, setup):
    case = tmp_path / "A5" / "case"
    r, _l = solve(tmp_path, solver_dir, setup, 1, stop_at=3)
    assert not r.ok
    t_stop = so.latest_time_dir(case)
    assert int(t_stop) >= 3
    n0 = len(calls(solver_dir))
    r, _l = solve(tmp_path, solver_dir, setup, 1)
    assert r.ok and tools(solver_dir, n0) == ["simpleFoam"] and r.outputs["latest_time"] == "40"
    assert (case / t_stop).is_dir()          # vaka silinmedi


def test_changed_setup_starts_fresh(tmp_path, solver_dir, setup):
    solve(tmp_path, solver_dir, setup, 2, stop_at=3)
    model = Path(setup.outputs["case_dir"]) / "foamstudio.json"
    os.utime(model, ns=(model.stat().st_atime_ns, model.stat().st_mtime_ns + 5_000_000_000))
    n0 = len(calls(solver_dir))
    r, lines = solve(tmp_path, solver_dir, setup, 2)
    assert r.ok, r.message
    c = calls(solver_dir)[n0:]
    assert c[0]["tool"] == "decomposePar" and "-time" not in c[0]["argv"]
    assert any("baştan" in l for l in lines)


def test_resume_can_be_turned_off(tmp_path, solver_dir, setup):
    solve(tmp_path, solver_dir, setup, 2, stop_at=3)
    n0 = len(calls(solver_dir))
    r, _l = solve(tmp_path, solver_dir, setup, 2, extra={"resume_after_stop": False})
    assert r.ok and tools(solver_dir, n0)[0] == "decomposePar"


def test_completed_run_is_not_resumed(tmp_path, solver_dir, setup):
    r, _l = solve(tmp_path, solver_dir, setup, 2, iterations=5)
    assert r.ok
    n0 = len(calls(solver_dir))
    r, _l = solve(tmp_path, solver_dir, setup, 2, iterations=5)
    assert r.ok and tools(solver_dir, n0) == ["decomposePar", "simpleFoam", "reconstructPar"]


def test_stopped_parallel_result_reconstructed_only_when_needed_for_seed(tmp_path, solver_dir, setup):
    """Kurulum değişti + başlangıç alanı 'self': silinecek vakadaki parçalı sonuç ancak o zaman birleştirilir."""
    case = tmp_path / "A5" / "case"
    solve(tmp_path, solver_dir, setup, 2, stop_at=3, extra={"init_source": "self"})
    t_stop = proc_time(case)
    model = Path(setup.outputs["case_dir"]) / "foamstudio.json"
    os.utime(model, ns=(model.stat().st_atime_ns, model.stat().st_mtime_ns + 5_000_000_000))
    n0 = len(calls(solver_dir))
    r, lines = solve(tmp_path, solver_dir, setup, 2, extra={"init_source": "self"})
    assert tools(solver_dir, n0)[0] == "reconstructPar"
    assert any(f"Önceki sonuç saklandı: {so.PREV_DIR} (t={t_stop}" in l for l in lines)


def test_gui_gets_core_count(tmp_path, solver_dir, setup, monkeypatch):
    seen = {}
    monkeypatch.setattr(so, "launch_gui", lambda cmd, env=None, cwd=None: seen.update(env=env))
    monkeypatch.setattr(so, "foamstudio_command", lambda settings, case: ["fs", str(case)])
    (tmp_path / "A5" / "case").mkdir(parents=True)
    cell = make_cell("A5", CellType.SOLUTION, settings={"run_mode": "parallel", "nprocs": 6},
                     outputs={"case_dir": str(tmp_path / "A5" / "case")})
    OscarSolutionEngine().edit(make_ctx(cell, tmp_path / "A5", inputs=[setup], tool_settings=tset(solver_dir)))
    assert seen["env"]["MIHAD_CFD_CORES"] == "6"
    cell.settings = {"run_mode": "hpc", "nprocs": 64}
    OscarSolutionEngine().edit(make_ctx(cell, tmp_path / "A5", inputs=[setup], tool_settings=tset(solver_dir)))
    assert "MIHAD_CFD_CORES" not in seen["env"]


@pytest.mark.parametrize("solver_dir", ["mihad_corrected"], indirect=True)
@pytest.mark.parametrize("nprocs", [1, 2])
def test_only_last_two_results_stay_after_stops(tmp_path, solver_dir, setup, nprocs):
    """Her durdur / devam yeni bir zaman bırakır; diskte yalnız son iki sonuç kalır, devam noktası silinmez."""
    case = tmp_path / "A5" / "case"

    def results(folder):
        return sorted(float(d.name) for d in folder.iterdir() if d.name.replace(".", "").isdigit() and float(d.name) > 0)

    where = case / "processor1" if nprocs == 2 else case
    seen = []
    for stop_at in (3, 12, 21):
        solve(tmp_path, solver_dir, setup, nprocs, stop_at=stop_at)
        seen.append(results(where)[-1])
        assert results(where) == seen[-2:]
    assert re.search(r"purgeWrite\s+2;", (case / "system" / "controlDict").read_text())
    r, lines = solve(tmp_path, solver_dir, setup, nprocs)
    assert r.ok, r.message
    assert r.outputs["init_source_used"] == "devam" and r.outputs["latest_time"] == "40"
    assert results(where) == [seen[-1], 40.0]
    assert any("Eski sonuçlar silindi" in l for l in lines)


@pytest.mark.parametrize("solver_dir", ["mihad_corrected"], indirect=True)
def test_linked_source_uses_latest_when_recorded_time_was_deleted(tmp_path, solver_dir):
    case = tmp_path / "prev"
    for t in ("0", "300", "400"):
        (case / t).mkdir(parents=True)
        (case / t / "U").write_text("x")
    prev = make_cell("B5", CellType.SOLUTION, outputs={"case_dir": str(case), "latest_time": "200"})
    ctx = make_ctx(make_cell("C5", CellType.SOLUTION), tmp_path / "C5", inputs=[prev], tool_settings=tset(solver_dir))
    assert OscarSolutionEngine()._linked_source(ctx) == (case, "400")


@pytest.mark.parametrize("solver_dir", ["mihad_corrected"], indirect=True)
@pytest.mark.parametrize("nprocs", [1, 2])
def test_old_results_are_deleted_while_solver_runs(tmp_path, solver_dir, setup, nprocs, monkeypatch):
    """Spreyli çözücüde purgeWrite çalışmaz; sahte çözücü de silmez. Eski kayıtlar koşu bitmeden silinmelidir."""
    exe = solver_dir / "openfoam" / "bin" / "simpleFoam.exe"
    src = exe.read_text()
    assert "        time.sleep(0.03)\n" in src
    exe.write_text(src.replace("        time.sleep(0.03)\n", "        time.sleep(0.03)\n        if i % 5 == 0: write(i)\n"))
    mod = so.load_foamstudio(tset(solver_dir)).retention
    real = mod.Watcher
    monkeypatch.setattr(mod, "Watcher", lambda w: real(w, interval=0.02, settle=0.05))
    r, lines = solve(tmp_path, solver_dir, setup, nprocs)
    assert r.ok, r.message
    during = [l for l in lines if "Koşu sırasında eski sonuçlar silindi" in l]
    assert during and "5, 10" in during[0]
    case = tmp_path / "A5" / "case"
    where = case / "processor1" if nprocs == 2 else case
    assert sorted(float(d.name) for d in where.iterdir() if d.name.isdigit() and d.name != "0") == [35.0, 40.0]
