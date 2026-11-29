"""Tasarım Keşfi izleme çekirdeği (docs/DX_IZLEME.md): olaylar, run/ kayıtları, keep, en_iyi, sürdürme, durdurma."""
import json
import threading

import pytest
from core_support import *  # noqa: F401,F403

from workbench.core import dx
from workbench.core.states import CellState
from workbench.engines import default_registry


# --------------------------------------------------------------------------- yardımcılar

@pytest.fixture
def fprj(tmp_path):
    """Sahte gerçekçi motorlarla akış zinciri (A1..A5) + optimizasyon hücresi (B1)."""
    p = Project()
    p.save(tmp_path / "izleme.wbpj")
    reg = default_registry(fake=True)
    u = Updater(p, reg, log=lambda lvl, t: None, settings=WorkbenchSettings())
    p.engines = reg
    s = p.add_system("fluid_flow")
    p.set_cell_settings(s.cells[0], {"pcad": "boru.pcad"})
    pin = p.expose_parameter(s.cells[0], "D", "D", 40.0, "mm")
    pout = p.expose_parameter(s.cells[4], "pressure_drop", "dp", 0.0, "Pa", direction="output")
    o = p.add_system("direct_opt")
    events = []
    p.listeners.append(lambda e, d: events.append(dict(d)) if e == "dx_progress" else None)
    return p, u, o.cells[0], pin.id, pout.id, events


def scan_settings(pin, pout, **kw):
    st = {"objective": pout, "variables": {pin: [30, 80]}, "method": "scan", "scan_levels": 4, "max_evals": 10}
    st.update(kw)
    return st


def opt_dirs(p):
    return sorted(d.name for d in p.dir.iterdir() if d.name.startswith("dp_opt"))


def geom_with_x(prj):
    prj.add_system("geometry")
    prj.set_cell_settings("A1", {"pcad": "g.pcad"})
    prj.expose_parameter("A1", "x", "x", 0.0)
    prj.expose_parameter("A1", "y", "y", 0.0, direction="output")


def count_evaluate(upd):
    calls = []
    orig = upd.evaluate

    def wrapped(*a, **k):
        calls.append(a[0] if a else k.get("values"))
        return orig(*a, **k)
    upd.evaluate = wrapped
    return calls


# --------------------------------------------------------------------------- olaylar

def test_event_sequence_and_fields(fprj):
    p, u, uid, pin, pout, ev = fprj
    p.set_cell_settings(uid, scan_settings(pin, pout))
    assert u.update_cell(uid)
    phases = [e["phase"] for e in ev]
    assert phases[0] == "start" and phases[-1] == "end"
    assert phases.count("eval_start") == phases.count("eval_end") == 4
    assert all(e["dx_cell"] == uid and e["run_id"] == ev[0]["run_id"] for e in ev)
    assert all(e["cell"] == uid for e in ev if e["phase"] != "stage")
    assert {e["cell"] for e in ev if e["phase"] == "stage"} == {"A1", "A2", "A3", "A4", "A5"}
    s = ev[0]
    assert s["method"] == "scan" and s["max_evals"] == 10 and s["keep"] == "best"
    assert s["objective"] == {"pid": pout, "name": "dp", "unit": "Pa", "goal": "min"}
    assert s["variables"][pin]["lo"] == 30 and s["variables"][pin]["hi"] == 80 and s["variables"][pin]["unit"] == "mm"
    assert s["constraints"] == [] and s["run_dir"].endswith("run") and s["started_at"] > 0
    # her değerlendirme: eval_start, stage..., eval_end (iç içe geçmez)
    cur = None
    for e in ev[1:-1]:
        if e["phase"] == "eval_start":
            assert cur is None
            cur = e["eval"]
            assert set(e) >= {"inputs", "dp_name", "eval_dir", "cached"} and e["cached"] is False
            assert e["dp_name"] == f"opt{cur}" and e["eval_dir"].endswith(f"dp_opt{cur}")
        elif e["phase"] == "stage":
            assert e["eval"] == cur and e["state"] in ("pending", "running", "uptodate", "failed")
            assert set(e) >= {"cell", "cell_type", "message", "log"}
        else:
            assert e["phase"] == "eval_end" and e["eval"] == cur
            assert set(e) >= {"row", "best", "elapsed_s", "mean_eval_s", "eta_s"}
            cur = None
    st1 = [e for e in ev if e["phase"] == "stage" and e["eval"] == 1]
    assert [e["cell_type"] for e in st1 if e["state"] == "running"] == \
        ["geometry", "mesh", "setup", "solution", "results"]
    sol = [e for e in st1 if e["cell_type"] == "solution" and e["state"] == "running"][0]
    assert sol["log"].endswith("log.simpleFoam") and "dp_opt1" in sol["log"]
    row = [e for e in ev if e["phase"] == "eval_end"][0]["row"]
    assert set(row) >= {"eval", "ok", "feasible", "score", "objective", "duration_s", "dp_name", "eval_dir",
                        "message", "violations", pin, pout}
    assert row["objective"] == row[pout] and row["ok"] is True
    last = [e for e in ev if e["phase"] == "eval_end"][-1]
    assert last["eta_s"] == 0 and last["mean_eval_s"] > 0
    end = ev[-1]
    assert end["status"] == "done" and end["best"][pin] == pytest.approx(30 + 50 / 3)
    assert end["best_dp"] == p.cells[uid].outputs["best_design_point"]
    assert end["best_dir"].endswith("en_iyi") and end["report"].endswith("rapor.html")
    assert end["csv"].endswith("history.csv")


def test_run_records(fprj):
    p, u, uid, pin, pout, ev = fprj
    p.set_cell_settings(uid, scan_settings(pin, pout, constraints=[{"pid": pin, "op": "<=", "value": 70}]))
    assert u.update_cell(uid)
    rd = dx.run_dir(p, uid)
    status = json.loads((rd / "status.json").read_text(encoding="utf-8"))
    assert status["status"] == "done" and status["evaluations"] == 4 and status["phase"] == "end"
    assert status["best"][pin] == pytest.approx(30 + 50 / 3) and status["eta_s"] == 0
    assert status["run_dir"].startswith("@files/")                # disk kayıtları proje-göreli
    assert {"method", "objective", "variables", "constraints", "signature", "updated_at", "elapsed_s"} <= set(status)
    lines = (rd / "history.jsonl").read_text(encoding="utf-8").splitlines()
    rows = [json.loads(x) for x in lines]
    assert [r["eval"] for r in rows] == [1, 2, 3, 4]
    assert rows[-1]["feasible"] is False and rows[-1]["violations"][pin] == pytest.approx(10)
    assert all(r["eval_dir"] == "" or r["eval_dir"].startswith("@files/") for r in rows)
    run = dx.read_run(p, uid)
    assert run["status"]["run_dir"] == str(rd) and len(run["history"]) == 4
    csv = (rd / "history.csv").read_text(encoding="utf-8-sig").splitlines()
    assert csv[0].split(";")[:5] == ["eval", "ok", "feasible", "score", "objective"]
    assert f"{pin} D [mm]" in csv[0] and f"{pout} dp [Pa]" in csv[0] and len(csv) == 5
    html = (rd / "rapor.html").read_text(encoding="utf-8")
    assert html.startswith("<!DOCTYPE html>") and html.count("<svg") >= 2
    for txt in ("Problem tanımı", "En iyi nokta", "Değerlendirme geçmişi", "En iyi dosyalar", "en_iyi",
                p.cells[uid].outputs["best_design_point"]):
        assert txt in html
    assert "http://" not in html.replace('xmlns="http://www.w3.org/2000/svg"', "")   # harici bağımlılık yok
    # outputs uyumluluğu
    out = p.cells[uid].outputs
    assert len(out["history"]) == 4 and out["evaluations"] == 4 and out["best"]["eval"] == 2
    assert out["report"] == str(rd / "rapor.html")


# --------------------------------------------------------------------------- keep / en_iyi / best_paths / apply_best

def test_keep_best_and_best_paths_and_apply(fprj):
    p, u, uid, pin, pout, ev = fprj
    p.set_cell_settings(uid, scan_settings(pin, pout))
    assert u.update_cell(uid)
    assert opt_dirs(p) == ["dp_opt2"]                    # yalnız en iyinin dizini kalır
    rows = p.cells[uid].outputs["history"]
    assert [bool(r["eval_dir"]) for r in rows] == [False, True, False, False]
    bp = dx.best_paths(p, uid)
    best_root = dx.best_dir(p, uid)
    assert bp["dir"] == str(best_root) and best_root.is_dir()
    for k in ("geometry_pcad", "geometry_step", "mesh_case", "setup_case", "solution_case", "solution_log",
              "results_dir"):
        assert bp[k].startswith(str(best_root)), k
    assert bp["solution_log"].endswith("log.simpleFoam")
    # kaydet/aç: yollar proje-göreli saklanır
    p.save()
    raw = json.loads(p.path.read_text(encoding="utf-8"))
    cell = [c for c in raw["cells"] if c["type"] == "optimization"][0]
    assert cell["outputs"]["best_dir"].startswith("@files/")
    q = Project.load(p.path)
    assert dx.best_paths(q, uid) == bp
    # apply_best: DP0 en iyi değere, zincir güncelleme gerekli
    a1 = p.system_cells("A")[0].uid
    name = dx.apply_best(p, uid)
    assert name == p.cells[uid].outputs["best_design_point"]
    assert p.parameters[pin].value == pytest.approx(30 + 50 / 3)
    assert p.cells[a1].state == CellState.UPDATE_REQUIRED


@pytest.mark.parametrize("keep,expected", [("all", ["dp_opt1", "dp_opt2", "dp_opt3", "dp_opt4"]), ("none", [])])
def test_keep_all_none(fprj, keep, expected):
    p, u, uid, pin, pout, ev = fprj
    p.set_cell_settings(uid, scan_settings(pin, pout, keep=keep))
    assert u.update_cell(uid)
    assert opt_dirs(p) == expected
    bp = dx.best_paths(p, uid)
    if keep == "none":
        assert "dir" not in bp and "solution_log" not in bp and not dx.best_dir(p, uid).exists()
    else:
        assert bp["dir"].endswith("en_iyi")


def test_bad_keep_is_attention(fprj):
    p, u, uid, pin, pout, ev = fprj
    p.set_cell_settings(uid, scan_settings(pin, pout, keep="bazen"))
    assert not u.update_cell(uid)
    assert p.cells[uid].state == CellState.ATTENTION


def test_apply_best_without_dp(prj, upd):
    geom_with_x(prj)
    o = prj.add_system("direct_opt")
    uid = o.cells[0]
    prj.set_cell_settings(uid, {"objective": "P2", "variables": {"P1": [0, 4]}, "method": "scan", "scan_levels": 5,
                                "insert_best": False})
    assert upd.update_cell(uid)
    assert dx.apply_best(prj, uid) == ""
    assert prj.parameters["P1"].value == 2.0 and prj.cells["A1"].state == CellState.UPDATE_REQUIRED


# --------------------------------------------------------------------------- sürdürme / durdurma / hata

def _opt(prj, method="nelder-mead-py", **kw):
    geom_with_x(prj)
    o = prj.add_system("direct_opt")
    st = {"objective": "P2", "variables": {"P1": [-5, 5]}, "method": method, "max_evals": 25, "tol": 1e-6}
    st.update(kw)
    prj.set_cell_settings(o.cells[0], st)
    return o.cells[0]


def test_stop_then_resume_uses_cache(prj, upd):
    uid = _opt(prj)
    ref_calls = count_evaluate(upd)
    ev = []
    cancel = threading.Event()

    def on(e, d):
        if e == "dx_progress":
            ev.append(dict(d))
            if d["phase"] == "eval_end" and d["eval"] == 4:
                cancel.set()
    prj.listeners.append(on)
    assert not upd.update_cell(uid, cancel=cancel)
    assert prj.cells[uid].state == CellState.INTERRUPTED
    assert ev[-1]["phase"] == "end" and ev[-1]["status"] == "stopped"
    rd = dx.run_dir(prj, uid)
    assert json.loads((rd / "status.json").read_text(encoding="utf-8"))["status"] == "stopped"
    assert (rd / "rapor.html").is_file() and "Durduruldu" in (rd / "rapor.html").read_text(encoding="utf-8")
    assert len((rd / "history.jsonl").read_text().splitlines()) == 4 and len(ref_calls) == 4
    assert prj.cells[uid].outputs["best_design_point"]          # durdurulunca da en iyi DP eklenir
    # sürdür: ilk 4 önbellekten, kalan bütçe yeni noktalara
    ev.clear()
    ref_calls.clear()
    assert upd.update_cell(uid, cancel=threading.Event())
    starts = [e for e in ev if e["phase"] == "eval_start"]
    assert [e["cached"] for e in starts[:4]] == [True] * 4 and not any(e["cached"] for e in starts[4:])
    assert ev[0]["cached_available"] == 4
    total = prj.cells[uid].outputs["evaluations"]
    assert len(ref_calls) == total - 4 and total > 4
    assert abs(prj.cells[uid].outputs["best"]["P1"] - 2.0) < 1e-2
    rows = [json.loads(x) for x in (rd / "history.jsonl").read_text().splitlines()]
    assert len(rows) == total and [r["eval"] for r in rows] == list(range(1, total + 1))
    # aynı problem: tümü önbellekten, hiç çözüm yok
    ref_calls.clear()
    assert upd.update_cell(uid, cancel=threading.Event())
    assert ref_calls == [] and prj.cells[uid].outputs["evaluations"] == total
    # sıfırdan başlat: run/ -> run_<zaman>/ arşivi, hepsi yeniden çözülür
    prj.set_cell_settings(uid, {"restart": True})
    assert upd.update_cell(uid, cancel=threading.Event())
    assert len(ref_calls) == total
    arch = [d for d in rd.parent.iterdir() if d.name.startswith("run_")]
    assert len(arch) == 1 and (arch[0] / "history.jsonl").is_file()
    assert "restart" not in prj.cells[uid].settings               # tek seferlik
    ref_calls.clear()
    assert upd.update_cell(uid, cancel=threading.Event())
    assert ref_calls == []


def test_changed_problem_archives_and_reevaluates(prj, upd):
    uid = _opt(prj, method="scan", scan_levels=3)
    calls = count_evaluate(upd)
    assert upd.update_cell(uid)
    assert len(calls) == 3
    prj.set_cell_settings(uid, {"variables": {"P1": [0, 4]}})
    calls.clear()
    assert upd.update_cell(uid)
    assert len(calls) == 3
    rd = dx.run_dir(prj, uid)
    assert sorted(d.name[:4] for d in rd.parent.iterdir() if d.name.startswith("run")) == ["run", "run_"]


def test_failed_evaluation_is_recorded_and_optimization_continues(prj, upd, reg):
    uid = _opt(prj, method="scan", scan_levels=5, variables={"P1": [0, 4]})
    eng = reg.get(prj.cells["A1"].engine_id)
    orig = eng.update

    def flaky(ctx):
        if float(ctx.params.get("x", 0)) == 1.0:
            raise RuntimeError("sahte çökme")
        return orig(ctx)
    eng.update = flaky
    assert upd.update_cell(uid)
    out = prj.cells[uid].outputs
    bad = [r for r in out["history"] if not r["ok"]]
    assert len(bad) == 1 and "sahte çökme" in bad[0]["message"] and bad[0]["P1"] == 1.0
    assert out["evaluations"] == 5 and out["best"]["P1"] == 2.0
    rows = [json.loads(x) for x in (dx.run_dir(prj, uid) / "history.jsonl").read_text().splitlines()]
    assert rows[1]["ok"] is False and rows[1]["score"] == 1e30


def test_evaluate_exception_does_not_stop(prj, upd):
    uid = _opt(prj, method="scan", scan_levels=3, variables={"P1": [0, 4]})
    orig = upd.evaluate

    def boom(values, **k):
        if values["P1"] == 0.0:
            raise ValueError("kötü")
        return orig(values, **k)
    upd.evaluate = boom
    assert upd.update_cell(uid)
    h = prj.cells[uid].outputs["history"]
    assert [r["ok"] for r in h] == [False, True, True] and "kötü" in h[0]["message"]


def test_numpy_values_serialize(prj, upd):
    pytest.importorskip("scipy")
    uid = _opt(prj, method="nelder-mead", max_evals=12)
    assert upd.update_cell(uid)
    rd = dx.run_dir(prj, uid)
    rows = [json.loads(x) for x in (rd / "history.jsonl").read_text().splitlines()]
    assert rows and all(isinstance(r["P1"], float) for r in rows)
    json.loads((rd / "status.json").read_text(encoding="utf-8"))


def test_budget_status(prj, upd):
    uid = _opt(prj, method="scan", scan_levels=5, max_evals=3)
    ev = []
    prj.listeners.append(lambda e, d: ev.append(d) if e == "dx_progress" else None)
    assert upd.update_cell(uid)
    assert ev[-1]["status"] == "budget" and prj.cells[uid].outputs["evaluations"] == 3


def test_doe_progress_and_records(prj, upd):
    geom_with_x(prj)
    d = prj.add_system("doe")
    uid = d.cells[0]
    prj.set_cell_settings(uid, {"method": "full_factorial", "ranges": {"P1": [0, 4]}, "levels": 3})
    ev = []
    prj.listeners.append(lambda e, dd: ev.append(dict(dd)) if e == "dx_progress" else None)
    assert upd.update_cell(uid)
    phases = [e["phase"] for e in ev]
    assert phases[0] == "start" and phases[-1] == "end" and phases.count("eval_end") == 3
    assert ev[0]["objective"] is None and ev[0]["max_evals"] == 3
    assert [e["dp_name"] for e in ev if e["phase"] == "eval_start"] == prj.cells[uid].outputs["design_points"]
    assert any(e["phase"] == "stage" and e["state"] == "uptodate" for e in ev)
    assert ev[-1]["status"] == "done"
    rd = dx.run_dir(prj, uid)
    assert len((rd / "history.jsonl").read_text().splitlines()) == 3
    assert (rd / "rapor.html").is_file() and (rd / "history.csv").is_file()
    assert [r["P2"] for r in prj.cells[uid].outputs["table"]] == [5.0, 1.0, 5.0]
