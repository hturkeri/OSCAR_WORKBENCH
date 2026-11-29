"""Arayüz testleri (offscreen, sahte motorlar): Parametreleri Yönet, Parametre Kümesi / DP tablosu,
DOE/Optimizasyon görünümleri, QThread güncellemesi, Durdur, kaydet/aç/arşiv."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from workbench.app import create_app  # noqa: E402
from workbench.engines import default_registry  # noqa: E402
from workbench.ui.mainwindow import MainWindow, main  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return create_app([])


@pytest.fixture
def win(app, tmp_path, monkeypatch):
    monkeypatch.setenv("MTAGWB_SETTINGS", str(tmp_path / "settings.json"))
    w = MainWindow(engines=default_registry(fake=True))
    w.confirm = False
    w.resize(1400, 900)
    w.show()
    QApplication.processEvents()
    yield w
    w.controller.stop()
    w.controller.wait(10000)
    w.close()
    w.deleteLater()
    QApplication.processEvents()


def flush():
    for _ in range(3):
        QApplication.processEvents()


def ready_fluid(win, pos=(40, 40)):
    c = win.controller
    s = c.add_system("fluid_flow", pos)
    c.set_cell_settings(s.cells[0], {"pcad": "boru.pcad"})
    flush()
    return s


def states(win):
    return {u: str(c.state) for u, c in win.controller.project.cells.items()}


# --------------------------------------------------------------------------- güncelleme (QThread)
def test_update_project_in_thread_all_uptodate(win):
    ready_fluid(win)
    c = win.controller
    c.add_system("fluid_flow", (400, 40), share_from="A2")
    flush()
    assert set(states(win).values()) == {"update"}
    assert win.act_update.isEnabled()
    c.update_project()
    assert c.busy and win.act_stop.isEnabled() and not win.act_update.isEnabled()
    assert c.wait(60000)
    flush()
    assert set(states(win).values()) == {"uptodate"}
    assert win.act_update.isEnabled() and not win.act_stop.isEnabled()
    # İlerleme paneli hücre satırları ve Mesajlar
    assert win.progress.table.rowCount() >= 7
    assert win.messages.table.rowCount() > 0
    # hücre satırları ✓ çiziyor
    from workbench.ui.icons import norm_state
    assert all(norm_state(ci.cell().state) == "uptodate" for it in win.scene.system_items.values()
               for ci in it.cell_items)


def test_update_stop(win, monkeypatch):
    monkeypatch.setenv("MTAGWB_FAKE_DELAY", "0.5")
    ready_fluid(win)
    c = win.controller
    c.update_project()
    QApplication.processEvents()
    win.act_stop.trigger()
    assert c.wait(30000)
    flush()
    st = states(win)
    assert "uptodate" not in st.values() or list(st.values()).count("uptodate") < 5
    assert any(v in ("interrupted", "update", "refresh") for v in st.values())


def test_cell_menu_update_and_reset(win):
    ready_fluid(win)
    c = win.controller
    m = win.scene.cell_menu("A2")
    [a for a in m.actions() if a.objectName() == "act_update"][0].trigger()
    assert c.wait(30000)
    flush()
    st = states(win)
    assert st["A1"] == st["A2"] == "uptodate" and st["A3"] == "update"
    m = win.scene.cell_menu("A2")
    [a for a in m.actions() if a.objectName() == "act_reset"][0].trigger()
    flush()
    assert states(win)["A2"] == "update"


# --------------------------------------------------------------------------- parametreler
def test_manage_parameters_dialog(win):
    ready_fluid(win)
    dlg = win.manage_parameters("A1", exec_=False)
    keys = [d["key"] for d in dlg.items]
    assert "D" in keys and "L" in keys
    dlg.set_checked("D")
    dlg.set_checked("volume_mm3")
    dlg.accept()
    flush()
    p = win.controller.project
    by_key = {x.key: x for x in p.parameters.values()}
    assert by_key["D"].direction == "input" and by_key["volume_mm3"].direction == "output"
    assert win.scene.system_items["A"].param_row is not None
    # tekrar aç: işaretli gelir, işareti kaldırınca kaldırılır
    dlg = win.manage_parameters("A1", exec_=False)
    dlg.set_checked("volume_mm3", False)
    dlg.accept()
    assert {x.key for x in p.parameters.values()} == {"D"}


def test_parameters_view_and_dp_table(win):
    ready_fluid(win)
    c = win.controller
    c.expose_parameter("A1", "D", "Çap", 50.0, "mm")
    c.expose_parameter("A5", "pressure_drop", "dp", 0.0, "Pa", direction="output")
    pv = win.open_parameters()
    assert win.tabs.tabText(win.tabs.currentIndex()) == "Parametre Kümesi"
    t = pv.table
    rows = {t.item(r, 0).text(): r for r in range(t.rowCount()) if t.item(r, 0)}
    assert "P1" in rows and "P2" in rows and "Girdi Parametreleri" in rows
    # değer düzenle (P1)
    t.item(rows["P1"], 2).setText("55")
    flush()
    assert c.project.parameters["P1"].value == 55.0
    assert states(win)["A1"] == "update"
    # türetilmiş
    c.add_derived_parameter("iki kat", "P1*2", "mm")
    flush()
    assert c.project.parameters["P3"].value == 110.0
    # DP tablosu: ekle, düzenle, veriyi sakla, çoğalt, sil, geçerli yap
    dp = pv.dp
    dp.btn_add.click()
    flush()
    assert [d.name for d in c.project.design_points] == ["DP0", "DP1"]
    col = [k for k, _ in dp.columns].index("P1")
    dp.table.item(1, col).setText("60")
    flush()
    assert c.project.design_points[1].values["P1"] == 60.0
    rcol = [k for k, _ in dp.columns].index("retain")
    dp.table.item(1, rcol).setCheckState(Qt.Checked)
    flush()
    assert c.project.design_points[1].retain
    dp.table.selectRow(1)
    dp.btn_dup.click()
    flush()
    assert len(c.project.design_points) == 3
    dp.table.clearSelection()
    dp.table.selectRow(2)
    dp.btn_del.click()
    flush()
    assert len(c.project.design_points) == 2
    dp.table.selectRow(1)
    dp.btn_cur.click()
    flush()
    assert c.project.parameters["P1"].value == 60.0
    # Ctrl+Z parametre/DP işlemleri için de çalışır
    win.act_undo.trigger()
    flush()
    assert c.project.parameters["P1"].value == 55.0


def test_update_design_points(win):
    ready_fluid(win)
    c = win.controller
    c.expose_parameter("A1", "D", "Çap", 50.0, "mm")
    c.expose_parameter("A5", "pressure_drop", "dp", 0.0, "Pa", direction="output")
    c.dp_op("DP", "add_design_point", {"P1": 40.0})
    pv = win.open_parameters()
    pv.dp.btn_upd_all.click()
    assert c.wait(60000)
    flush()
    dps = c.project.design_points
    assert all(d.state == "uptodate" for d in dps)
    assert isinstance(dps[1].values["P2"], float) and dps[1].values["P2"] != dps[0].values["P2"]
    col = [k for k, _ in pv.dp.columns].index("P2")
    assert pv.dp.table.item(1, col).text() != ""


# --------------------------------------------------------------------------- DX görünümleri
def test_doe_view_generate_points(win):
    ready_fluid(win)
    c = win.controller
    c.expose_parameter("A1", "D", "Çap", 50.0, "mm")
    s = c.add_system("doe", (40, 500))
    flush()
    uid = s.cells[0]
    win.scene.cellActivated.emit(uid)
    view = win.tabs.currentWidget()
    assert view.objectName() == "doeView"
    view.ranges.item(0, 2).setText("40")
    view.ranges.item(0, 3).setText("60")
    view.ranges.item(0, 4).setText("3")
    assert "3" in view.count.text()
    view.btn_gen.click()
    flush()
    names = [d.name for d in c.project.design_points]
    assert names == ["DP0", "DP1", "DP2", "DP3"]
    assert sorted(d.values["P1"] for d in c.project.design_points[1:]) == [40.0, 50.0, 60.0]
    assert view.results.rowCount() == 3
    assert c.project.cells[uid].settings["ranges"] == {"P1": [40.0, 60.0]}


def test_optimization_view_runs(win):
    ready_fluid(win)
    c = win.controller
    c.expose_parameter("A1", "D", "Çap", 50.0, "mm")
    c.expose_parameter("A5", "pressure_drop", "dp", 0.0, "Pa", direction="output")
    s = c.add_system("direct_opt", (40, 500))
    flush()
    view = win.open_dx_view(s.cells[0])
    assert view.objectName() == "optimizationView"
    view.objective.setCurrentIndex(view.objective.findData("P2"))
    view.method.setCurrentIndex(view.method.findData("nelder-mead-py"))
    view.max_evals.setValue(8)
    view.vars.item(0, 2).setText("40")
    view.vars.item(0, 3).setText("60")
    view.add_constraint("P1", ">=", 41)
    view.btn_run.click()
    assert c.wait(120000)
    flush()
    out = c.project.cells[s.cells[0]].outputs
    assert out.get("evaluations", 0) >= 1
    assert view.history.rowCount() == out["evaluations"]
    assert len(view.chart.values) == out["evaluations"]
    assert c.project.cells[s.cells[0]].settings["constraints"][0]["op"] == ">="
    assert view.chart.grab().width() > 0


# --------------------------------------------------------------------------- dosya
def test_save_open_archive(win, tmp_path):
    ready_fluid(win)
    c = win.controller
    c.rename_system("A", "Kaydedilen")
    c.expose_parameter("A1", "D", "Çap", 50.0, "mm")
    path = tmp_path / "deneme.wbpj"
    assert win.save_as(str(path))
    assert path.exists() and "deneme.wbpj" in win.windowTitle()
    win.archive(str(tmp_path / "deneme.wbpz"))
    assert (tmp_path / "deneme.wbpz").exists()
    win.new_project()
    flush()
    assert not c.project.systems and not win.scene.system_items
    assert win.open_project(str(path))
    flush()
    assert c.project.systems["A"].title == "Kaydedilen"
    assert "A" in win.scene.system_items and win.scene.system_items["A"].param_row is not None
    assert str(path) in win._extra()["recent"][0]
    win.restore_archive(str(tmp_path / "deneme.wbpz"), str(tmp_path / "acilan"))
    flush()
    assert c.project.systems["A"].title == "Kaydedilen"


def test_options_dialog_apply(win):
    from workbench.ui.options_dialog import OptionsDialog
    s = win.controller.settings
    dlg = OptionsDialog(s, win)
    dlg.editors["mesher_dir"].setText("/opt/mesher")
    dlg.editors["nprocs"].setValue(4)
    dlg.apply()
    assert s.mesher_dir == "/opt/mesher" and s.nprocs == 4


def test_script_and_journal(win, tmp_path):
    script = tmp_path / "betik.py"
    script.write_text("s = wb.add_system('geometry', (10, 10))\nwb.rename_system(s.id, 'Betikten')\n",
                      encoding="utf-8")
    assert win.run_script(str(script))
    assert win.controller.wait(30000)
    flush()
    p = win.controller.project
    assert [s.title for s in p.systems.values()] == ["Betikten"]
    assert "Betikten" in [it.name_item.toPlainText() for it in win.scene.system_items.values()]
    j = tmp_path / "gunluk.py"
    win.save_journal(str(j))
    assert "add_system" in j.read_text(encoding="utf-8")


def test_main_batch_mode(tmp_path, monkeypatch):
    script = tmp_path / "b.py"
    script.write_text("wb.add_system('fluid_flow')\nassert len(wb.systems) == 1\n", encoding="utf-8")
    assert main(["-B", "-R", str(script), "--fake"]) == 0


def test_edit_subprocess_then_collect(win):
    """Düzenle: engine.edit alt süreç döndürür; süreç bitince collect_edit ayarları hücreye yazılır."""
    import subprocess
    import sys
    import time
    ready_fluid(win)
    c = win.controller
    c.update_project()
    assert c.wait(60000)
    eng = c.engine_for(c.project.cells["A2"])
    calls = []
    eng.edit = lambda ctx: subprocess.Popen([sys.executable, "-c", "pass"])
    eng.collect_edit = lambda ctx: calls.append(ctx.cell.uid) or {"maxSize": 1.25}
    try:
        win.scene.cellActivated.emit("A2")
        t0 = time.monotonic()
        while not calls and time.monotonic() - t0 < 20:
            QApplication.processEvents()
            time.sleep(0.02)
        flush()
        assert calls == ["A2"]
        st = states(win)
        assert c.project.cells["A2"].settings["maxSize"] == 1.25
        assert st["A2"] == "update" and st["A3"] == "refresh" and st["A1"] == "uptodate"
    finally:
        del eng.edit, eng.collect_edit
