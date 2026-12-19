"""Yerel Güncelleme kipi: ağ (yalnız değişen bölge) + çözüm (önceki sonuçtan başlat) tek anahtarı."""
from __future__ import annotations

import json
import os

import pytest
from core_support import *  # noqa: F401,F403

from workbench.core import yerel_guncelleme as yg
from workbench.core.project import Project
from workbench.core.states import CellState
from workbench.engines.mesh_polymesher import yerel_setting
from workbench.engines.solution_oscar import init_geometry_follow_of, init_source_of


def _cells(p, t):
    return [c for c in p.cells.values() if yg.cell_type_name(c) == t]


def test_default_is_normal_behaviour(prj):
    prj.add_system("fluid_flow")
    mesh, sol = _cells(prj, "mesh")[0], _cells(prj, "solution")[0]
    assert yerel_setting(mesh.settings)[0] == "kapali" and init_source_of(sol.settings) == "none"
    assert yg.cell_on(mesh) is False and yg.cell_on(sol) is False
    assert yg.cell_on(_cells(prj, "geometry")[0]) is None
    assert prj.local_update_state() == "off"


def test_toggle_all_and_new_systems(prj):
    prj.add_system("fluid_flow")
    for c in prj.cells.values():
        c.state = CellState.UP_TO_DATE
    changed = prj.set_local_update(True)
    assert sorted(changed) == ["A2", "A4"]
    mesh, sol = prj.get_cell("A2"), prj.get_cell("A4")
    assert yerel_setting(mesh.settings)[0] == "otomatik"
    assert init_source_of(sol.settings) == "auto" and init_geometry_follow_of(sol.settings) == "auto"
    assert prj.local_update_state() == "on"
    # kip girdiyi değiştirmez: hücreler güncel kalır
    assert all(c.state == CellState.UP_TO_DATE for c in prj.cells.values())
    assert "set_local_update(True)" in "\n".join(prj.journal.lines)
    # sonradan eklenen sistem de açık başlar
    prj.add_system("fluid_flow")
    assert yg.cell_on(prj.get_cell("B2")) and yg.cell_on(prj.get_cell("B4"))
    # ikinci kez açmak bir şey değiştirmez
    assert prj.set_local_update(True) == []
    # kapat: olağan davranış
    prj.set_local_update(False)
    assert yerel_setting(mesh.settings)[0] == "kapali" and init_source_of(sol.settings) == "none"
    assert prj.local_update_state() == "off"
    prj.add_system("fluid_flow")
    assert yg.cell_on(prj.get_cell("C2")) is False and yg.cell_on(prj.get_cell("C4")) is False


def test_single_cell_and_mixed_state(prj):
    prj.add_system("fluid_flow")
    prj.set_local_update(True, ["A2"])
    assert prj.local_update_state() == "mixed"
    assert not prj.options.get(yg.PROJECT_KEY)        # tek hücre: yeni sistemlerin varsayılanı değişmez
    with pytest.raises(ValueError):
        prj.set_local_update(True, ["A1"])


def test_keeps_user_choice_of_source(prj):
    prj.add_system("fluid_flow")
    sol = prj.get_cell("A4")
    prj.set_cell_settings("A4", {"init_source": "self", "init_geometry_follow": "off"})
    prj.set_local_update(False)
    assert sol.settings["init_source"] == "none" and sol.settings["init_geometry_follow"] == "off"
    prj.set_cell_settings("A4", {"init_source": "linked"})
    prj.set_local_update(True)
    assert sol.settings["init_source"] == "linked" and sol.settings["init_geometry_follow"] == "off"


def test_empty_project_flag_persists(tmp_path):
    p = Project()
    assert p.local_update_state() == "off"
    p.set_local_update(True)
    assert p.local_update_state() == "on"           # uygun hücre yok: proje varsayılanı
    p.save(tmp_path / "a.wbpj")
    data = json.loads((tmp_path / "a.wbpj").read_text(encoding="utf-8"))
    assert data["options"] == {yg.PROJECT_KEY: True}
    q = Project.load(tmp_path / "a.wbpj") if hasattr(Project, "load") else None
    if q is not None:
        assert q.options.get(yg.PROJECT_KEY) is True
        q.add_system("fluid_flow")
        assert q.local_update_state() == "on"


def test_legacy_init_from_previous():
    assert init_source_of({"init_from_previous": True}) == "auto"
    assert init_source_of({"init_from_previous": False}) == "none"


# --------------------------------------------------------------------------- arayüz
def test_toolbar_toggle_context_menu_badge_and_undo(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from test_ui_schematic import find_action, fluid, keep
    from workbench.app import create_app
    from workbench.engines import default_registry
    from workbench.ui.mainwindow import MainWindow
    create_app([])
    monkeypatch.setenv("MTAGWB_SETTINGS", str(tmp_path / "settings.json"))
    w = MainWindow(engines=default_registry(fake=True))
    w.confirm = False
    fluid(w)
    p = w.controller.project
    a = w.act_local_update
    assert a.isCheckable() and not a.isChecked() and a in w.toolbar.actions()
    assert a.text() == "Yerel Güncelleme"
    mesh = next(c.uid for c in p.cells.values() if yg.cell_type_name(c) == "mesh")
    sol = next(c.uid for c in p.cells.values() if yg.cell_type_name(c) == "solution")
    a.trigger()
    assert a.isChecked() and p.local_update_state() == "on"
    assert p.cells[mesh].settings["yerel_yeniden_ag"] == "otomatik"
    # sağ tık: hücre başına anahtar
    m = keep(w.scene.cell_menu(sol))
    ca = find_action(m, "act_local_update")
    assert ca.text() == yg.SOLUTION_LABEL and ca.isChecked()
    ca.trigger()
    assert p.cells[sol].settings["init_source"] == "none" and p.local_update_state() == "mixed"
    assert a.isChecked() and a.text().endswith("(kısmi)")
    ma = find_action(keep(w.scene.cell_menu(mesh)), "act_local_update")
    assert ma.text() == yg.MESH_LABEL and ma.isChecked()
    # kısmi durumda araç çubuğu: hepsini açar
    a.trigger()
    assert p.local_update_state() == "on" and a.isChecked()
    # şema rozeti çizilebiliyor (hata yok) ve ipucu
    from workbench.ui.schematic import CellItem
    items = [it for it in w.scene.items() if isinstance(it, CellItem) and it.uid == mesh]
    assert items
    from PySide6.QtGui import QImage, QPainter
    img = QImage(400, 40, QImage.Format_ARGB32)
    img.fill(0)
    pt = QPainter(img)
    items[0].paint(pt, None)
    pt.end()
    items[0].hoverEnterEvent(None)
    assert "yalnız değişen bölge" in items[0].toolTip()
    # geri al: kip eski haline döner
    a.trigger()
    assert p.local_update_state() == "off" and not a.isChecked()
    w.controller.undo()
    assert p.local_update_state() == "on" and a.isChecked()
    w.controller.dirty = False
