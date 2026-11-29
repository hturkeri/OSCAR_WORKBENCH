import os
import sys
import threading
import time
import types
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_engines_common import CellType, make_cell, make_ctx, settings  # noqa: E402

from workbench.engines import default_registry  # noqa: E402
from workbench.engines.base import EngineCancelled  # noqa: E402
from workbench.engines.fake import fake_pressure_drop  # noqa: E402
from workbench.engines.foamtools import has_polymesh  # noqa: E402


def run_chain(tmp, geom=None, mesh=None, solu=None, reg=None, fake_settings=None):
    reg = reg or default_registry(fake=True)
    cells, res = [], {}
    spec = [("A1", CellType.GEOMETRY, "persistcad", geom), ("A2", CellType.MESH, "polymesher", mesh),
            ("A3", CellType.SETUP, "oscar_setup", None), ("A4", CellType.SOLUTION, "oscar_solution", solu),
            ("A5", CellType.RESULTS, "oscar_results", None)]
    for uid, t, eid, params in spec:
        cell = make_cell(uid, t, eid, settings=dict((fake_settings or {}).get(uid, {})))
        ctx = make_ctx(cell, tmp / uid, inputs=list(cells), params=params)
        r = reg.get(eid).update(ctx)
        assert r.ok, (uid, r.message)
        cell.outputs = r.outputs
        res[uid] = r
        cells.append(cell)
    return cells, res


def test_chain_outputs_and_contract(tmp_path):
    cells, res = run_chain(tmp_path)
    g, m, s, so, rr = (c.outputs for c in cells)
    assert Path(g["step"]).is_file() and "ISO-10303" in Path(g["step"]).read_text() and g["named_selections"]
    assert g["bodies"] and has_polymesh(m["foam_case"]) and m["patches"] and m["cells"] > 0
    assert Path(m["fluent_msh"]).is_file()
    assert Path(s["case_dir"]).is_dir() and s["solver"] == "simpleFoam"
    assert Path(so["log"]).is_file() and so["converged"] is True and so["latest_time"]
    assert rr["metrics"]["pressure_drop"] == pytest.approx(res["A4"].out_params["pressure_drop"])
    assert res["A5"].out_params["pressure_drop"] > 0
    assert res["A1"].out_params["volume_mm3"] > 0 and res["A2"].out_params["cells"] > 0


def test_pressure_drop_minimum_in_D(tmp_path):
    vals = {D: fake_pressure_drop(D, 1000.0, 5.0, 4.0) for D in (20, 35, 50, 51, 52, 70, 100)}
    best = min(vals, key=vals.get)
    assert best in (50, 51, 52) and vals[20] > vals[50] and vals[100] > vals[50]
    # zincir aynı değerleri üretir (belirlenimci)
    out = []
    for D in (30, 50, 80):
        _c, res = run_chain(tmp_path / str(D), geom={"D": D})
        out.append(res["A5"].out_params["pressure_drop"])
    assert out[1] < out[0] and out[1] < out[2]
    _c, again = run_chain(tmp_path / "again", geom={"D": 50})
    assert again["A5"].out_params["pressure_drop"] == out[1]


def test_params_flow_and_mass_flow(tmp_path):
    _c, a = run_chain(tmp_path / "a", geom={"D": 50})
    _c, b = run_chain(tmp_path / "b", geom={"D": 50}, mesh={"maxSize": 1.0})
    assert b["A2"].out_params["cells"] > a["A2"].out_params["cells"]
    _c, c = run_chain(tmp_path / "c", geom={"D": 50}, solu={"iterations": 100})
    assert c["A4"].out_params["iterations_done"] >= a["A4"].out_params["iterations_done"]


def test_fail_and_invalid_geometry(tmp_path):
    reg = default_registry(fake=True)
    cell = make_cell("A1", CellType.GEOMETRY, settings={"fail": "kasıtlı"})
    r = reg.get("persistcad").update(make_ctx(cell, tmp_path / "f"))
    assert not r.ok and "kasıtlı" in r.message
    cell = make_cell("A1", CellType.GEOMETRY, settings={"fail": True})
    assert not reg.get("persistcad").update(make_ctx(cell, tmp_path / "f2")).ok
    cell = make_cell("A1", CellType.GEOMETRY)
    r = reg.get("persistcad").update(make_ctx(cell, tmp_path / "f3", params={"D": 0}))
    assert not r.ok and "Geçersiz geometri" in r.message


def test_delay_env_and_cancel(tmp_path, monkeypatch):
    reg = default_registry(fake=True)
    monkeypatch.setenv("MTAGWB_FAKE_DELAY", "0.3")
    t0 = time.monotonic()
    assert reg.get("persistcad").update(make_ctx(make_cell("A1"), tmp_path / "d")).ok
    assert time.monotonic() - t0 >= 0.25
    ev = threading.Event()
    threading.Timer(0.1, ev.set).start()
    monkeypatch.setenv("MTAGWB_FAKE_DELAY", "5")
    t0 = time.monotonic()
    r = reg.get("persistcad").update(make_ctx(make_cell("A1"), tmp_path / "d2", cancel=ev))
    assert time.monotonic() - t0 < 2 and not r.ok
    assert "ptal" in r.message
    # hücre ayarı ortamı geçersiz kılar
    t0 = time.monotonic()
    assert reg.get("persistcad").update(make_ctx(make_cell("A1", settings={"delay": 0}), tmp_path / "d3")).ok
    assert time.monotonic() - t0 < 1


def test_edit_returns_none_and_available_parameters(tmp_path):
    reg = default_registry(fake=True)
    for eid in ("persistcad", "polymesher", "oscar_setup", "oscar_solution", "oscar_results"):
        eng = reg.get(eid)
        ctx = make_ctx(make_cell(), tmp_path / eid)
        assert eng.edit(ctx) is None and eng.collect_edit(ctx) is None
        assert isinstance(eng.available_parameters(ctx), list)
    keys = {p["key"] for p in reg.get("persistcad").available_parameters(make_ctx(make_cell(), tmp_path))}
    assert {"D", "L"} <= keys


def test_solution_warm_start_converges_faster(tmp_path):
    reg = default_registry(fake=True)
    cells, _res = run_chain(tmp_path)
    setup, first = cells[2], cells[3]
    cell = make_cell("B4", CellType.SOLUTION, "oscar_solution")
    ctx = make_ctx(cell, tmp_path / "B4", inputs=[setup, first], params={"iterations": 100})
    r2 = reg.get("oscar_solution").update(ctx)
    assert r2.ok and "önceki çözümden" in r2.message
    cold = make_ctx(make_cell("C4", CellType.SOLUTION), tmp_path / "C4", inputs=[setup], params={"iterations": 100})
    r1 = reg.get("oscar_solution").update(cold)
    assert r2.out_params["iterations_done"] < r1.out_params["iterations_done"]


def test_real_results_engine_reads_fake_solution(tmp_path):
    from workbench.engines.results_oscar import OscarResultsEngine
    cells, _res = run_chain(tmp_path, geom={"D": 50})
    ctx = make_ctx(make_cell("R", CellType.RESULTS, "oscar_results"), tmp_path / "R", inputs=[cells[3]],
                   tool_settings=settings())
    r = OscarResultsEngine().update(ctx)
    assert r.ok, r.message
    assert r.out_params["pressure_drop"] > 0 and r.out_params["mdot_inlet"] > 0


def test_registry_ids_and_env(monkeypatch):
    monkeypatch.delenv("MTAGWB_FAKE_ENGINES", raising=False)
    real = default_registry()
    fake = default_registry(fake=True)
    for eid in ("persistcad", "polymesher", "oscar_setup", "oscar_solution", "oscar_results", "external_data", "doe",
                "direct_opt"):
        assert eid in real and eid in fake
    assert real.get("persistcad").__class__.__name__ == "PersistCadEngine"
    assert fake.get("persistcad").__class__.__name__ == "FakeGeometry"
    monkeypatch.setenv("MTAGWB_FAKE_ENGINES", "1")
    assert default_registry().get("polymesher").__class__.__name__ == "FakeMesh"
    assert {e.engine_id for e in fake.for_cell_type(CellType.MESH)} >= {"polymesher"}


def test_dx_engines_are_placeholders(tmp_path):
    reg = default_registry(fake=True)
    r = reg.get("doe").update(make_ctx(make_cell("D1", CellType.DOE, "doe"), tmp_path))
    assert not r.ok and "çekirdek tarafından yürütülür" in r.message
    ctx = make_ctx(make_cell("D2", CellType.OPTIMIZATION, "direct_opt"), tmp_path)
    ctx.project = types.SimpleNamespace(run_optimization=lambda uid: None)
    assert reg.get("direct_opt").update(ctx).ok
    assert reg.get("dx_doe") is reg.get("doe") and reg.get("optimization") is reg.get("direct_opt")
    assert not reg.get("doe").accepts(make_cell())
