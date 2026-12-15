"""vekil-bo: GP/edinim çekirdeği (surrogate), analitik kısıtlı problem, DX entegrasyonu (sahte motorlar)."""
import json
import math
import sys
import threading

import numpy as np
import pytest
from core_support import *  # noqa: F401,F403

from workbench.core import dx, dx_bo
from workbench.core import surrogate as sg
from workbench.core.states import CellState


# --------------------------------------------------------------------------- çekirdek

def test_maximin_lhs_is_latin_and_deterministic():
    a = sg.maximin_lhs(10, 3, seed=4)
    assert a.shape == (10, 3) and np.all((a >= 0) & (a <= 1))
    for j in range(3):                                   # her sütunda her aralıkta tam bir nokta
        assert sorted(np.floor(a[:, j] * 10).astype(int)) == list(range(10))
    assert np.array_equal(a, sg.maximin_lhs(10, 3, seed=4))


def test_gp_interpolates_smooth_function():
    X = np.linspace(0, 1, 12)[:, None]
    f = lambda x: np.sin(6 * x[:, 0])
    gp = sg.GP(seed=0).fit(X, f(X))
    Xt = np.linspace(0.02, 0.98, 30)[:, None]
    mu, sd = gp.predict(Xt)
    assert np.max(np.abs(mu - f(Xt))) < 0.05
    assert np.all(sd < 0.2)
    _, sd_far = gp.predict(np.array([[3.0]]))           # veriden uzakta belirsizlik büyük
    assert sd_far[0] > 5 * sd.max()


def test_expected_improvement_and_pof():
    ei = sg.expected_improvement(np.array([0.0, 1.0]), np.array([1.0, 1e-9]), best=0.5)
    assert ei[0] > 0 and ei[1] == pytest.approx(0.0, abs=1e-9)
    assert sg.prob_feasible(np.array([0.0]), np.array([1.0]), "<=", 0.0)[0] == pytest.approx(0.5)
    assert sg.prob_feasible(np.array([3.0]), np.array([1.0]), ">=", 0.0)[0] > 0.99


def test_snap_absolute_grid():
    assert dx_bo.snap(6.6000000001, 0.1, 2.9, 8.7) == 6.6
    assert dx_bo.snap(2.87, 0.1, 2.9, 8.7) == 2.9
    assert dx_bo.snap(57.27, 0.05, 53.25, 57.25) == 57.25


# --------------------------------------------------------------------------- analitik kısıtlı problem

def _branin(u):
    x1, x2 = 15 * u[0] - 5, 15 * u[1]
    return (x2 - 5.1 / (4 * math.pi ** 2) * x1 ** 2 + 5 / math.pi * x1 - 6) ** 2 \
        + 10 * (1 - 1 / (8 * math.pi)) * math.cos(x1) + 10


def _con(u):                       # kısıt: c(u) <= 0  ->  u0 + u1 >= 0.9 (Branin'in 2 minimumunu dışarıda bırakır)
    return 0.9 - (u[0] + u[1])


def _bo_loop(seed, n_init=8, n_iter=22):
    grid = 0.01
    snap = lambda u: np.round(np.asarray(u) / grid) * grid
    X = [snap(u) for u in sg.maximin_lhs(n_init, 2, seed)]
    for it in range(n_iter):
        A = np.array(X)
        y = np.array([_branin(u) for u in A])
        c = np.array([_con(u) for u in A])
        m = sg.fit_models(A, y, [(c, "<=", 0.0)], c <= 0, seed + it)
        cand = sg.propose(m, 2, seed + it, A, n_pool=2000)
        for u in cand:
            u = snap(u)
            if not any(np.abs(u - x).max() < 1e-9 for x in X):
                X.append(u)
                break
    A = np.array(X)
    feas = [(_branin(u), tuple(u)) for u in A if _con(u) <= 0]
    return min(feas), A


def test_constrained_branin_on_grid_and_determinism():
    (best, u), A = _bo_loop(seed=3, n_iter=14)
    # kısıtlı optimum (u0+u1>=0.9 bölgesinde, ızgara 0.01): f ≈ 0.398 (x1=9.42, x2=2.47 minimumu u=(0.961,0.165))
    assert best < 0.6, best
    assert _con(u) <= 0
    assert np.allclose(A * 100, np.round(A * 100))               # hep ızgarada
    (_, _), A1 = _bo_loop(seed=3, n_iter=4)
    (_, _), A2 = _bo_loop(seed=3, n_iter=4)
    assert np.array_equal(A1, A2) and np.array_equal(A1, A[:len(A1)])   # aynı tohum -> aynı aday dizisi


# --------------------------------------------------------------------------- DX entegrasyonu

def _geom(prj):
    prj.add_system("geometry")
    prj.set_cell_settings("A1", {"pcad": "g.pcad"})
    prj.expose_parameter("A1", "x", "x", 0.0)
    prj.expose_parameter("A1", "y", "y", 0.0, direction="output")
    prj.expose_parameter("A1", "x2", "x2", 0.0, direction="output")


PREFILTER = r'''
import json, sys
for line in sys.stdin:
    r = json.loads(line)
    x = r["values"]["x"]
    ok = x >= 0.0                                   # "imal edilemez": x < 0
    print(json.dumps({"id": r["id"], "feasible": ok, "values": {"x": round(x * 20) / 20},
                      "violations": [] if ok else [{"id": "T-01", "value": x, "limit": ">= 0"}]}), flush=True)
'''


@pytest.fixture
def bo_cell(prj, tmp_path):
    _geom(prj)
    script = tmp_path / "onsuzgec.py"
    script.write_text(PREFILTER, encoding="utf-8")
    o = prj.add_system("direct_opt")
    st = {"method": "vekil-bo", "objective": "y", "goal": "min", "variables": {"x": [-5, 5]},
          "steps": {"x": 0.05}, "constraints": [{"pid": "x2", "op": ">=", "value": 5.0}],
          "initial": 4, "batch": 2, "seed": 1, "max_evals": 14, "stall_rounds": 3, "stall_tol": 1e-3,
          "prefilter": {"cmd": [sys.executable, str(script)]}}
    prj.set_cell_settings(o.cells[0], st)
    return o.cells[0]


def test_vekil_bo_end_to_end(prj, upd, bo_cell):
    calls = []
    orig = upd.evaluate

    def wrapped(values, **k):
        calls.append(dict(values))
        return orig(values, **k)
    upd.evaluate = wrapped
    assert upd.update_cell(bo_cell)
    out = prj.cells[bo_cell].outputs
    assert prj.cells[bo_cell].state == CellState.UP_TO_DATE
    xs = [v["P1"] for v in calls]
    assert all(x >= 0 for x in xs)                                  # ön süzgeçten geçmeyen hiç çözülmedi
    assert all(abs(x * 20 - round(x * 20)) < 1e-9 for x in xs)      # ızgara 0.05
    assert len(set(xs)) == len(xs)                                  # aynı nokta iki kez çözülmez
    best = out["best"]
    assert best["feasible"] and abs(best["P1"] - 2.5) <= 0.1        # kısıtlı optimum x = 2.5 (x2 >= 5)
    rd = dx.run_dir(prj, bo_cell)
    pre = [json.loads(x) for x in (rd / "prefilter.jsonl").read_text(encoding="utf-8").splitlines()]
    assert any(not r["feasible"] and r["violations"][0]["id"] == "T-01" for r in pre)
    assert out["status"] in ("done", "budget")
    # sürdür: aynı problem -> bütün noktalar önbellekten, hiç yeni çözüm yok
    calls.clear()
    assert upd.update_cell(bo_cell, cancel=threading.Event())
    assert calls == []
    assert prj.cells[bo_cell].outputs["best"]["P1"] == best["P1"]


def test_vekil_bo_unlimited_budget_stops_on_stall(prj, upd, bo_cell):
    prj.set_cell_settings(bo_cell, {"max_evals": None, "stall_rounds": 2, "stall_tol": 0.5})
    assert upd.update_cell(bo_cell)
    out = prj.cells[bo_cell].outputs
    assert out["status"] == "done" and out["best"]["feasible"]
    assert out["evaluations"] < 40
