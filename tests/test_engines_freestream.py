"""Dış akış (serbest akım + forceCoeffs) desteği: workbench/engines/freestream.py ve Kurulum/Çözüm/Sonuçlar bağları."""
import json
import math
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_engines_common import CellType, MESHER, SOLVER, make_cell, make_ctx, settings  # noqa: E402

from workbench.engines import freestream as fsx  # noqa: E402
from workbench.engines.foamtools import write_minimal_polymesh  # noqa: E402
from workbench.engines.results_oscar import OscarResultsEngine  # noqa: E402
from workbench.engines.setup_oscar import OscarSetupEngine  # noqa: E402
from workbench.engines.solution_oscar import OscarSolutionEngine  # noqa: E402

HAVE_FS = (SOLVER / "GUI" / "foamstudio" / "core" / "model.py").is_file()


def test_directions_and_velocity():
    d = fsx.directions(0)
    assert d["drag"] == [1.0, 0.0, 0.0] and d["lift"] == [0.0, 0.0, 1.0]
    d = fsx.directions(90)
    assert d["drag"] == pytest.approx([0, 0, 1]) and d["lift"] == pytest.approx([-1, 0, 0])
    u = fsx.velocity({"speed": 10, "aoa_deg": 30})
    assert u == pytest.approx([10 * math.cos(math.radians(30)), 0, 5.0])
    assert fsx.spec_from_settings({}) is None
    s = fsx.spec_from_settings({"freestream": {"speed": 15, "patches": ["far"]}}, {"freestream.aoa_deg": 12, "x": 1})
    assert s["aoa_deg"] == 12.0 and s["speed"] == 15 and s["bc"] == "freestream"


def test_inject_functions_idempotent(tmp_path):
    (tmp_path / "system").mkdir()
    cd = tmp_path / "system" / "controlDict"
    cd.write_text("application simpleFoam;\nfunctions\n{\n    a { type x; }\n}\n")
    assert not fsx.inject_functions(tmp_path)                       # dosya yok: dokunma
    fsx.write_functions(tmp_path, [fsx.force_coeffs_entry({"patches": ["walls"], "Aref": 2, "lRef": 3}, None, 1.2)])
    fsx.inject_functions(tmp_path)
    txt = cd.read_text()
    assert txt.count('#include "workbenchFunctions"') == 1 and txt.index("#include") < txt.index("a { type")
    cd.write_text("application simpleFoam;\n")                     # functions bloğu yok
    fsx.inject_functions(tmp_path)
    assert 'functions\n{\n    #include "workbenchFunctions"\n}' in cd.read_text()
    body = (tmp_path / "system" / "workbenchFunctions").read_text()
    assert "FoamFile" not in body and "Aref            2;" in body and "rhoInf          1.2;" in body


pytestmark_fs = pytest.mark.skipif(not HAVE_FS, reason="solver başvuru kopyası yok")


@pytest.fixture
def solver_dir(tmp_path):
    from test_engines_oscar import solver_dir as _sd  # noqa: F401 - aynı sahte OpenFOAM
    import test_engines_oscar as t
    return t.solver_dir.__wrapped__(tmp_path) if hasattr(t.solver_dir, "__wrapped__") else _make_solver(tmp_path)


def _make_solver(tmp_path):
    import test_engines_oscar as t
    from test_engines_common import write_exe
    d = tmp_path / "solver"
    (d / "GUI").mkdir(parents=True)
    os.symlink(SOLVER / "GUI" / "foamstudio", d / "GUI" / "foamstudio")
    (d / "GUI" / "run_foamstudio.py").write_text(t.FOAM_GUI)
    root = d / "openfoam"
    (root / "etc").mkdir(parents=True)
    (root / "bin").mkdir()
    (root / "bin" / "libOpenFOAM.dll").write_text("")
    for app in ("simpleFoam", "decomposePar", "reconstructPar", "mapFields", "renumberMesh"):
        write_exe(root / "bin" / f"{app}.exe", t.FOAM_APP)
    return d


def _tset(d):
    return settings(solver_dir=str(d), solver_python=sys.executable, mesher_dir=str(MESHER))


@pytest.mark.skipif(not HAVE_FS, reason="solver başvuru kopyası yok")
def test_freestream_setup_solution_results(tmp_path):
    sd = _make_solver(tmp_path)
    case = tmp_path / "mesh" / "foamCase"
    write_minimal_polymesh(case, [("inlet", "patch", 10), ("far", "patch", 10), ("outlet", "patch", 10),
                                  ("walls", "wall", 40)], 400)
    mesh = make_cell("A1", CellType.EXTERNAL_DATA, outputs={"foam_case": str(case), "patches": []})
    st = {"auto_reports": False,
          "freestream": {"speed": 15.0, "aoa_deg": 0.0, "patches": ["inlet", "far", "outlet"]},
          "force_coeffs": {"patches": ["walls"], "Aref": 0.2, "lRef": 0.3, "CofR": [0.6, 0, 0]}}
    cell = make_cell("B1", CellType.SETUP, settings=st)
    ctx = make_ctx(cell, tmp_path / "B1", inputs=[mesh], params={"freestream.aoa_deg": 12.0}, tool_settings=_tset(sd))
    eng = OscarSetupEngine()
    keys = {p["key"] for p in eng.available_parameters(ctx)}
    assert {"freestream.speed", "freestream.aoa_deg"} <= keys
    r = eng.update(ctx)
    assert r.ok, r.message
    cell.outputs = r.outputs
    c = Path(r.outputs["case_dir"])
    U = (c / "0" / "U").read_text()
    a = math.radians(12)
    assert "freestreamVelocity" in U and f"{15 * math.sin(a):.6f}"[:6] in U
    assert "freestreamPressure" in (c / "0" / "p").read_text()
    assert "noSlip" in U
    fc = (c / "system" / "workbenchFunctions").read_text()
    assert "forceCoeffs" in fc and f"{-math.sin(a):.6f}"[:7] in fc and "magUInf         15;" in fc
    assert '#include "workbenchFunctions"' in (c / "system" / "controlDict").read_text()
    assert not any("freestream.aoa_deg" in l and "uygulanamadı" in l for l in ctx.lines)

    # Çözüm controlDict'i yeniden yazar: #include geri gelmeli
    sol = make_cell("B2", CellType.SOLUTION)
    sctx = make_ctx(sol, tmp_path / "B2", inputs=[cell], params={"iterations": 4}, tool_settings=_tset(sd))
    rs = OscarSolutionEngine().update(sctx)
    assert rs.ok, rs.message
    sol.outputs = rs.outputs
    sc = Path(rs.outputs["case_dir"])
    assert '#include "workbenchFunctions"' in (sc / "system" / "controlDict").read_text()
    assert (sc / "system" / "workbenchFunctions").is_file()

    # Sonuçlar: coefficient.dat sütunları başlık adından
    d = sc / "postProcessing" / "forceCoeffs" / "0"
    d.mkdir(parents=True)
    (d / "coefficient.dat").write_text(
        "# Force coefficients\n# dragDir : (1 0 0)\n#\n"
        "# Time\tCd\tCs\tCl\tCmRoll\tCmPitch\tCmYaw\tCd(f)\tCd(r)\tCs(f)\tCs(r)\tCl(f)\tCl(r)\n"
        "1\t0.2\t0\t0.5\t0\t-0.01\t0\t0\t0\t0\t0\t0\t0\n"
        "4\t0.1\t0.001\t0.8\t0\t-0.05\t0\t0\t0\t0\t0\t0\t0\n")
    res = make_cell("B3", CellType.RESULTS, settings={"extract": fsx.coefficient_extract(), "derived": {"L_D": "Cl/Cd"}})
    rr = OscarResultsEngine().update(make_ctx(res, tmp_path / "B3", inputs=[sol], tool_settings=_tset(sd)))
    assert rr.ok, rr.message
    p = rr.out_params
    assert p["Cd"] == pytest.approx(0.1) and p["Cl"] == pytest.approx(0.8) and p["Cm"] == pytest.approx(-0.05)
    assert p["Cs"] == pytest.approx(0.001) and p["L_D"] == pytest.approx(8.0)


@pytest.mark.skipif(not HAVE_FS, reason="solver başvuru kopyası yok")
def test_setup_without_freestream_unchanged(tmp_path):
    sd = _make_solver(tmp_path)
    case = tmp_path / "mesh" / "foamCase"
    write_minimal_polymesh(case, [("inlet", "patch", 10), ("outlet", "patch", 10), ("walls", "wall", 40)], 300)
    mesh = make_cell("A1", CellType.MESH, outputs={"foam_case": str(case), "patches": [
        {"name": "inlet", "type": "inlet"}, {"name": "outlet", "type": "outlet"}, {"name": "walls", "type": "wall"}]})
    cell = make_cell("B1", CellType.SETUP)
    r = OscarSetupEngine().update(make_ctx(cell, tmp_path / "B1", inputs=[mesh], tool_settings=_tset(sd)))
    assert r.ok, r.message
    c = Path(r.outputs["case_dir"])
    assert not (c / "system" / "workbenchFunctions").exists()
    assert "#include" not in (c / "system" / "controlDict").read_text()
    assert "freestream" not in (c / "0" / "U").read_text()
