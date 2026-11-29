"""Durum yayılımı, Updater (#13), tasarım noktaları (#8)."""
import threading
import time

from core_support import *  # noqa: F401,F403

from workbench.core.states import CellState

S = CellState


def build(prj):
    prj.add_system("fluid_flow")
    prj.set_cell_settings("A1", {"pcad": "g.pcad"})
    prj.add_system("oscar", transfer_from="A2")
    return prj


def test_update_project_order_and_outputs(prj, upd, reg):
    build(prj)
    prj.expose_parameter("A1", "x", "x", 3.0)
    prj.expose_parameter("A1", "y", "y", 0.0, direction="output")
    prj.add_derived_parameter("y2", "P2*2")
    assert upd.update_project()
    assert all(c.state == S.UP_TO_DATE for c in prj.cells.values())
    order = [u for e in reg.engines.values() for u, _ in e.calls]
    assert set(order) == set(prj.cells)
    assert prj.cells["A1"].outputs["value"] == 3.0
    assert prj.cells["A5"].outputs["value"] == 3.0     # zincir boyunca aktarım
    assert prj.cells["B1"].outputs["from"] == ["A2"]
    assert prj.parameters["P2"].value == 2.0          # (3-2)^2+1
    assert prj.parameters["P3"].value == 4.0
    assert prj.dp0().state == "uptodate" and prj.dp0().values["P2"] == 2.0
    assert (prj.cell_dir("A1") / "out.txt").exists()
    n = reg.total_calls()
    assert upd.update_project() and reg.total_calls() == n   # güncel: tekrar çalışmaz


def test_propagation(prj, upd):
    build(prj)
    p = prj.expose_parameter("A2", "h", "h", 1.0)
    upd.update_project()
    prj.set_cell_settings("A3", {"solver": "x"})
    assert prj.cells["A3"].state == S.UPDATE_REQUIRED
    assert prj.cells["A4"].state == S.REFRESH_REQUIRED and prj.cells["A5"].state == S.REFRESH_REQUIRED
    assert prj.cells["A2"].state == S.UP_TO_DATE and prj.cells["B1"].state == S.UP_TO_DATE
    prj.set_parameter(p.id, 2.0)
    assert prj.cells["A2"].state == S.UPDATE_REQUIRED and prj.cells["B1"].state == S.REFRESH_REQUIRED
    assert prj.dp0().state == "update"
    upd.refresh_project()
    assert prj.cells["B1"].state == S.UPDATE_REQUIRED
    assert upd.update_cell("B3")
    assert prj.cells["B3"].state == S.UP_TO_DATE and prj.cells["A3"].state == S.UPDATE_REQUIRED
    assert prj.cells["B1"].outputs["value"] == 2.0


def test_shared_cell_downstream(prj, upd):
    prj.add_system("fluid_flow")
    prj.set_cell_settings("A1", {"pcad": "g.pcad"})
    prj.add_system("fluid_flow", share_from="A2")
    upd.update_project()
    prj.mark_changed("A1")
    assert prj.cells["B3"].state == S.REFRESH_REQUIRED


def test_attention_failed_and_skip(prj, upd, reg):
    build(prj)
    prj.set_cell_settings("A2", {"invalid": True})
    assert not upd.update_project()
    assert prj.cells["A1"].state == S.UP_TO_DATE
    assert prj.cells["A2"].state == S.ATTENTION and "eksik" in prj.cells["A2"].message
    assert prj.cells["A3"].state != S.UP_TO_DATE and not reg.engines["oscar_setup"].calls
    prj.set_cell_settings("A2", {"invalid": False, "fail": True})
    assert not upd.update_project()
    assert prj.cells["A2"].state == S.FAILED and prj.cells["A2"].message == "sahte hata"
    prj.set_cell_settings("A2", {"fail": False, "raise": True})
    assert not upd.update_cell("A2")
    assert prj.cells["A2"].state == S.FAILED and "patladı" in prj.cells["A2"].message
    assert any(lvl == "error" for lvl, _ in upd.logs)
    prj.set_cell_settings("A2", {"raise": False})
    assert upd.update_project()


def test_missing_engine(prj, upd):
    prj.add_system("geometry")
    prj.set_cell_settings("A1", {"pcad": "x"})
    prj.cells["A1"].engine_id = "yok"
    assert not upd.update_project()
    assert prj.cells["A1"].state == S.FAILED


def test_cancel_interrupted(prj, upd):
    build(prj)
    prj.set_cell_settings("A2", {"sleep": 5})
    ev = threading.Event()
    t = threading.Thread(target=lambda: upd.update_project(cancel=ev))
    t.start()
    time.sleep(0.2)
    ev.set()
    t.join(5)
    assert not t.is_alive()
    assert prj.cells["A2"].state == S.INTERRUPTED
    assert prj.cells["A3"].state == S.UPDATE_REQUIRED


def test_unfulfilled_skipped(prj, upd):
    prj.add_system("fluid_flow")
    assert upd.update_project()          # hiçbir hücre güncellenebilir değil -> hedef yok
    assert prj.cells["A1"].state == S.UNFULFILLED


def test_design_points(prj, upd, reg):
    prj.add_system("fluid_flow")
    prj.set_cell_settings("A1", {"pcad": "g.pcad"})
    prj.expose_parameter("A1", "x", "x", 1.0)
    prj.expose_parameter("A5", "value", "v", 0.0, direction="output")
    prj.expose_parameter("A1", "y", "y", 0.0, direction="output")
    prj.add_derived_parameter("v10", "P2*10")
    upd.update_project()
    snapshot = {u: (c.state, dict(c.outputs)) for u, c in prj.cells.items()}
    dp1 = prj.add_design_point({"P1": 4.0}, retain=True)
    dp2 = prj.add_design_point({"P1": 6.0})
    res = upd.update_design_points(["DP1", "DP2"], keep_files=False)
    assert res == {"DP1": True, "DP2": True}
    assert dp1.values["P2"] == 4.0 and dp1.values["P3"] == 5.0 and dp1.values["P4"] == 40.0
    assert dp2.values["P2"] == 6.0 and dp2.state == "uptodate"
    # DP0 bozulmadı
    assert prj.parameters["P2"].value == 1.0 and prj.dp0().values["P2"] == 1.0
    assert {u: (c.state, c.outputs) for u, c in prj.cells.items()} == snapshot
    # dizinler: retain=True korunur, diğeri silinir
    assert (prj.dir / "dp1" / "FFF" / "geometry" / "out.txt").exists()
    assert not (prj.dir / "dp2").exists()
    dirs = {d for _, d in reg.engines["persistcad"].calls}
    assert {"dp0", "dp1", "dp2"} <= dirs
    # DP0 dahil tümü
    prj.set_parameter("P1", 2.0)
    res = upd.update_design_points()
    assert res["DP0"] and prj.parameters["P3"].value == 1.0


def test_design_point_failure(prj, upd):
    prj.add_system("geometry")
    prj.set_cell_settings("A1", {"pcad": "g.pcad"})
    prj.expose_parameter("A1", "x", "x", 1.0)
    upd.update_project()
    prj.add_design_point({"P1": 2.0})
    prj.set_cell_settings("A1", {"fail": True})
    upd.update_project()
    prj.set_cell_settings("A1", {"fail": False})
    upd.update_project()
    prj.cells["A1"].settings["fail"] = True          # yalnız DP çalışmasında başarısız
    r = upd.update_design_points(["DP1"])
    assert r == {"DP1": False} and prj.get_design_point("DP1").state == "failed"
    assert prj.cells["A1"].state == S.UP_TO_DATE


def test_updater_journal_lines(prj, upd):
    build(prj)
    upd.update_project()
    upd.update_cell("A2")
    assert prj.journal.lines[-2:] == ["update_project()", 'update_cell("A2")'.replace('"', "'")]
    assert not any("set_cell_settings" in l and "invalid" in l for l in prj.journal.lines)


def test_listener_events(prj, upd):
    ev = []
    prj.listeners.append(lambda e, d: ev.append((e, d)))
    build(prj)
    upd.update_project()
    names = {e for e, _ in ev}
    assert {"system_added", "link_added", "cell_state", "design_points", "parameters"} <= names
    st = [d for e, d in ev if e == "cell_state" and d["cell"] == "A1"]
    assert [d["state"] for d in st][-2:] == ["pending", "uptodate"]
