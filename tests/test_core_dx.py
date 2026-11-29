"""Tasarım Keşfi: DOE üretimi ve doğrudan optimizasyon (#11)."""
import pytest
from core_support import *  # noqa: F401,F403

from workbench.core import dx
from workbench.core.states import CellState


def test_samplers():
    r = {"P1": (0.0, 1.0), "P2": (10.0, 20.0)}
    ff = dx.full_factorial(r, 3)
    assert len(ff) == 9 and {p["P1"] for p in ff} == {0.0, 0.5, 1.0}
    assert len(dx.full_factorial(r, {"P1": 2, "P2": 4})) == 8
    lhs = dx.latin_hypercube(r, 7, seed=42)
    assert len(lhs) == 7 and lhs == dx.latin_hypercube(r, 7, seed=42)
    assert lhs != dx.latin_hypercube(r, 7, seed=1)
    strata = sorted(int(p["P1"] * 7) for p in lhs)
    assert strata == list(range(7))                       # her tabakada bir örnek
    cc = dx.central_composite(r)
    assert len(cc) == 1 + 4 + 4 and cc[0] == {"P1": 0.5, "P2": 15.0}
    with pytest.raises(ValueError):
        dx.doe_points("yok", r)


def geom_with_x(prj):
    prj.add_system("geometry")
    prj.set_cell_settings("A1", {"pcad": "g.pcad"})
    prj.expose_parameter("A1", "x", "x", 0.0)
    prj.expose_parameter("A1", "y", "y", 0.0, direction="output")


def test_doe_cell(prj, upd):
    geom_with_x(prj)
    d = prj.add_system("doe")
    uid = d.cells[0]
    assert prj.cells[uid].state == CellState.UPDATE_REQUIRED
    prj.set_cell_settings(uid, {"method": "full_factorial", "ranges": {"P1": [0, 4]}, "levels": 5})
    assert upd.update_cell(uid) is True
    c = prj.cells[uid]
    assert c.state == CellState.UP_TO_DATE
    assert [r["P1"] for r in c.outputs["table"]] == [0.0, 1.0, 2.0, 3.0, 4.0]
    assert [r["P2"] for r in c.outputs["table"]] == [5.0, 2.0, 1.0, 2.0, 5.0]
    assert len(prj.design_points) == 6
    # tekrar: önceki DOE noktaları değiştirilir
    prj.set_cell_settings(uid, {"method": "lhs", "samples": 3, "seed": 3})
    upd.update_cell(uid)
    assert len(prj.design_points) == 4
    assert all(dp.source == c.cid for dp in prj.design_points[1:])
    assert prj.parameters["P1"].value == 0.0             # DP0 korunur
    # update_project DX hücrelerini çalıştırmaz (include_dx=False)
    n = len(prj.journal.lines)
    upd.update_project()
    assert len(prj.journal.lines) == n + 1


def test_doe_generate_only(prj):
    geom_with_x(prj)
    dps = dx.generate_doe(prj, method="ccd", ranges={"x": [0, 2]})
    assert [d.values["P1"] for d in dps] == [1.0, 0.0, 2.0, 0.0, 2.0]


def test_doe_missing_ranges(prj, upd):
    geom_with_x(prj)
    d = prj.add_system("doe")
    assert upd.update_cell(d.cells[0]) is False
    assert prj.cells[d.cells[0]].state == CellState.ATTENTION


@pytest.mark.parametrize("method", ["nelder-mead", "nelder-mead-py", "scan"])
def test_optimization_finds_minimum(prj, upd, method):
    geom_with_x(prj)
    o = prj.add_system("direct_opt")
    uid = o.cells[0]
    prj.set_cell_settings(uid, {"objective": "P2", "goal": "min", "variables": {"P1": [-5, 5]},
                                "method": method, "max_evals": 80, "tol": 1e-5, "scan_levels": 11})
    assert upd.update_cell(uid)
    out = prj.cells[uid].outputs
    assert abs(out["best"]["P1"] - 2.0) < (1e-2 if method != "scan" else 1e-9)
    assert abs(out["best"]["P2"] - 1.0) < 1e-3
    assert 0 < out["evaluations"] <= 121
    best_dp = prj.get_design_point(out["best_design_point"])
    assert abs(best_dp.values["P1"] - 2.0) < 1e-2
    assert prj.parameters["P1"].value == 0.0 and prj.cells["A1"].state == CellState.UPDATE_REQUIRED  # DP0 durumu geri yüklendi


def test_optimization_2d_with_constraint(prj, upd):
    prj.add_system("geometry")
    prj.set_cell_settings("A1", {"pcad": "g.pcad"})
    prj.expose_parameter("A1", "a", "a", 0.0)
    prj.expose_parameter("A1", "b", "b", 0.0)
    prj.expose_parameter("A1", "f", "f", 0.0, direction="output")
    prj.expose_parameter("A1", "value", "a+b", 0.0, direction="output")
    o = prj.add_system("direct_opt")
    prj.set_cell_settings(o.cells[0], {
        "objective": "P3", "variables": {"P1": [-2, 2], "P2": [-2, 2]}, "method": "nelder-mead-py",
        "max_evals": 200, "tol": 1e-6, "constraints": [{"pid": "P4", "op": ">=", "value": 0.75}]})
    assert upd.update_cell(o.cells[0])
    best = prj.cells[o.cells[0]].outputs["best"]
    # min (a-1)^2+(b+0.5)^2  s.t. a+b >= 0.75  -> a=1.125, b=-0.375
    assert best["P4"] >= 0.75 - 1e-9
    assert abs(best["P1"] - 1.125) < 0.05 and abs(best["P2"] + 0.375) < 0.05


def test_optimization_max_goal_and_bad_settings(prj, upd):
    geom_with_x(prj)
    o = prj.add_system("direct_opt")
    assert not upd.update_cell(o.cells[0])
    assert prj.cells[o.cells[0]].state == CellState.ATTENTION
    prj.set_cell_settings(o.cells[0], {"objective": "P2", "goal": "max", "variables": {"P1": [0, 3]},
                                       "method": "scan", "scan_levels": 4, "insert_best": False})
    assert upd.update_cell(o.cells[0])
    assert prj.cells[o.cells[0]].outputs["best"]["P1"] == 0.0     # (0-2)^2+1=5 en büyük
    assert len(prj.design_points) == 1


def test_pure_nelder_mead():
    x, fx = dx.nelder_mead(lambda u: (u[0] - 0.3) ** 2 + (u[1] - 0.7) ** 2, [0.5, 0.5], max_evals=300)
    assert abs(x[0] - 0.3) < 1e-3 and abs(x[1] - 0.7) < 1e-3 and fx < 1e-6


def test_stage_handler_keeps_root_cause_not_parent_stale_echo():
    """Gerçek koşumda bulundu: mesher hatası sonrası 3 alt hücrenin 'Üst hücre güncel değil' iletisi kök nedeni
    (msgs[-3:]) satır iletisinden siliyordu."""
    from types import SimpleNamespace
    mon = SimpleNamespace(emit=lambda *a, **k: None)
    msgs: list[str] = []
    cb = dx._stage_handler(mon, 1, {}, msgs)
    cb({"cell": "A2", "cell_type": "mesh", "state": "failed", "message": "polyMesher.exe bulunamadı"})
    for u, t in (("A3", "setup"), ("A4", "solution"), ("A5", "results")):
        cb({"cell": u, "cell_type": t, "state": "failed", "message": "Üst hücre güncel değil"})
    assert "; ".join(msgs[-3:]) == "A2: polyMesher.exe bulunamadı"
