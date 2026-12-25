"""Arayüz testleri (offscreen, sahte motorlar): pencere, araç kutusu, bırakma hedefleri, bağlantılar,
sağ tık eylemleri, seçim/silme, geri al/ileri al, yerleşim."""
from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QEvent, QMimeData, QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import (QAction, QDragEnterEvent, QDragMoveEvent, QDropEvent, QFocusEvent, QKeyEvent,  # noqa: E402
                           QMouseEvent, QWheelEvent)
from PySide6.QtWidgets import QApplication, QMenu  # noqa: E402

from workbench.app import create_app  # noqa: E402
from workbench.engines import default_registry  # noqa: E402
from workbench.ui.mainwindow import MainWindow  # noqa: E402
from workbench.ui.schematic import MIME_TEMPLATE, CellItem, SystemItem  # noqa: E402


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


_MENUS = []


def keep(menu):
    _MENUS.append(menu)     # geçici QMenu çöp toplanmasın
    return menu


def find_action(menu: QMenu, name: str) -> QAction:
    for a in menu.actions():
        if a.objectName() == name:
            return a
        if a.menu() is not None:
            try:
                return find_action(a.menu(), name)
            except LookupError:
                pass
    raise LookupError(name)


def drop_on_view(view, tid, scene_pos):
    """Gerçek QDragEnter/Move/Drop olaylarıyla araç kutusundan bırakma."""
    md = QMimeData()
    md.setData(MIME_TEMPLATE, tid.encode())
    vp = view.viewport()
    pt = view.mapFromScene(scene_pos)
    ptf = QPointF(pt)
    QApplication.sendEvent(vp, QDragEnterEvent(pt, Qt.CopyAction, md, Qt.LeftButton, Qt.NoModifier))
    QApplication.sendEvent(vp, QDragMoveEvent(pt, Qt.CopyAction, md, Qt.LeftButton, Qt.NoModifier))
    tip = view.sc._drop_tip.text if view.sc._drop_tip is not None else ""
    QApplication.sendEvent(vp, QDropEvent(ptf, Qt.CopyAction, md, Qt.LeftButton, Qt.NoModifier))
    flush()
    return tip


def fluid(win, pos=(40, 40)):
    s = win.controller.add_system("fluid_flow", pos)
    flush()
    win.scene.rebuild()
    return s


# --------------------------------------------------------------------------- pencere
def test_window_opens(win):
    assert "MiHAD" in win.windowTitle()
    assert "ANSYS" not in win.windowTitle()
    menus = [a.text().replace("&", "") for a in win.menuBar().actions()]
    assert menus == ["Dosya", "Düzen", "Görünüm", "Araçlar", "Birimler", "Yardım"]
    names = {a.objectName() for a in win.toolbar.actions()}
    for n in ("actUpdateProject", "actRefreshProject", "actUpdateAllDPs", "actStop", "actSave"):
        assert n in names
    tree = win.toolbox.tree
    groups = [tree.topLevelItem(i).text(0) for i in range(tree.topLevelItemCount())]
    assert groups == ["Analiz Sistemleri", "Bileşen Sistemleri", "Tasarım Araçları", "Tasarım Keşfi"]
    assert tree.item_for("fluid_flow_corrected") is not None and tree.item_for("direct_opt") is not None
    for gone in ("fluid_flow", "fluid_flow_private", "geometry", "oscar", "oscar_private"):
        assert tree.item_for(gone) is None, gone
    assert win.tabs.tabText(0) == "Proje Şeması"


def test_toolbox_double_click_and_mime(win):
    tree = win.toolbox.tree
    it = tree.item_for("geometry_mitcad")
    tree.itemDoubleClicked.emit(it, 0)
    flush()
    p = win.controller.project
    assert len(p.systems) == 1 and next(iter(p.systems.values())).template_id == "geometry_mitcad"
    md = tree.mimeData([it])
    assert bytes(md.data(MIME_TEMPLATE)).decode() == "geometry_mitcad"
    assert "A" in win.scene.system_items


# --------------------------------------------------------------------------- bırakma (SPEC §5 #1–#3)
def test_drop_empty_area_creates_independent_system(win):
    drop_on_view(win.view, "fluid_flow", QPointF(300, 200))
    p = win.controller.project
    assert list(p.systems) == ["A"]
    assert p.systems["A"].cells == ["A1", "A2", "A3", "A4", "A5"]
    assert not p.links


def test_drop_share_target(win):
    fluid(win)
    sc = win.scene
    r = sc._cell_item_for("A2").sceneBoundingRect()
    sc.show_drop_targets("fluid_flow")
    kinds = {(d.kind, d.uid) for d in sc.drop_items}
    assert ("share", "A2") in kinds and ("transfer", "A2") in kinds
    sc.clear_drop_targets()
    tip = drop_on_view(win.view, "fluid_flow", r.center())
    assert tip == "B2'yi A2 ile paylaş"
    p = win.controller.project
    assert p.systems["B"].cells[:2] == ["A1", "A2"]
    share = [l for l in p.links.values() if l.kind == "share"]
    assert len(share) == 1 and share[0].src == "A2" and share[0].dst == "B"
    flush()
    li = [x for x in sc.link_items if x.kind == "share"]
    assert li and li[0].start_marker == "square" and li[0].end_marker == "square"


def test_drop_transfer_target(win):
    fluid(win)
    sc = win.scene
    r = sc._cell_item_for("A4").sceneBoundingRect()
    pos = QPointF(r.right() + 30, r.center().y())
    tip = drop_on_view(win.view, "results", pos)
    assert "veri aktar" in tip and tip.startswith("A4'ten")
    p = win.controller.project
    tr = [l for l in p.links.values() if l.kind == "transfer"]
    assert len(tr) == 1 and tr[0].src == "A4" and tr[0].dst == "B1"
    li = [x for x in sc.link_items if x.kind == "transfer"]
    assert li[0].start_marker == "circle" and li[0].end_marker == "arrow"
    # dirsekli yol: yalnız yatay/dikey parçalar
    path = li[0].path()
    for i in range(1, path.elementCount()):
        a, b = path.elementAt(i - 1), path.elementAt(i)
        assert abs(a.x - b.x) < 1e-6 or abs(a.y - b.y) < 1e-6


def test_drop_dx_system_links_parameter_set(win):
    fluid(win)
    drop_on_view(win.view, "doe", QPointF(200, 600))
    p = win.controller.project
    dx = [l for l in p.links.values() if l.kind == "dx"]
    assert len(dx) == 1 and dx[0].src == "PARAMS" and dx[0].dst == "B1"
    flush()
    assert win.scene.param_bar.isVisible()
    assert any(li.kind == "dx" for li in win.scene.link_items)


# --------------------------------------------------------------------------- hücreden hücreye (#4)
def test_cell_to_cell_drag_with_mouse(win):
    fluid(win)
    win.controller.add_system("results", (420, 40))
    flush()
    win.scene.rebuild()
    sc, view = win.scene, win.view
    src = sc._cell_item_for("A4")
    dst = sc._cell_item_for("B1")
    vp = view.viewport()
    p0 = QPointF(view.mapFromScene(src.sceneBoundingRect().center()))
    p1 = QPointF(view.mapFromScene(dst.sceneBoundingRect().center()))
    g0 = QPointF(vp.mapToGlobal(p0.toPoint()))
    QApplication.sendEvent(vp, QMouseEvent(QMouseEvent.MouseButtonPress, p0, g0, Qt.LeftButton, Qt.LeftButton,
                                           Qt.NoModifier))
    mid = (p0 + p1) / 2
    for q in (p0 + QPointF(12, 0), mid, p1):
        QApplication.sendEvent(vp, QMouseEvent(QMouseEvent.MouseMove, q, QPointF(vp.mapToGlobal(q.toPoint())),
                                               Qt.NoButton, Qt.LeftButton, Qt.NoModifier))
    assert dst.highlight == "ok"                     # geçerli hedef yeşil
    assert sc._cell_item_for("A2").highlight is None  # aynı sistem: vurgu yok
    QApplication.sendEvent(vp, QMouseEvent(QMouseEvent.MouseButtonRelease, p1, QPointF(vp.mapToGlobal(p1.toPoint())),
                                           Qt.LeftButton, Qt.NoButton, Qt.NoModifier))
    flush()
    links = [(l.kind, l.src, l.dst) for l in win.controller.project.links.values()]
    assert ("transfer", "A4", "B1") in links


def test_cell_to_cell_invalid_shows_red_and_message(win):
    fluid(win)
    win.controller.add_system("geometry", (420, 40))
    flush()
    sc = win.scene
    sc.rebuild()
    msgs = []
    sc.statusMessage.connect(msgs.append)
    sc.begin_link_drag("A5", QPointF(0, 0))
    sc.update_link_drag(sc._cell_item_for("B1").sceneBoundingRect().center())
    assert sc._cell_item_for("B1").highlight == "bad"
    assert msgs and "A5 → B1" in msgs[-1] and "bağlanabilir" not in msgs[-1]
    assert sc.end_link_drag(sc._cell_item_for("B1").sceneBoundingRect().center()) is None
    assert not any(l.kind == "transfer" for l in win.controller.project.links.values())


def test_cell_to_cell_same_type_shares(win):
    fluid(win)
    win.controller.add_system("mesh", (420, 40))
    flush()
    win.scene.rebuild()
    assert win.scene.end_link_drag(QPointF()) is None
    link = win.controller.connect_cells("A1", "B1")
    assert link and link.kind == "share"
    assert win.controller.project.systems["B"].cells[0] == "A1"


# --------------------------------------------------------------------------- sağ tık (#5, #6, #12)
def test_cell_context_menu_actions(win):
    fluid(win)
    sc = win.scene
    c = win.controller
    m = sc.cell_menu("A2")
    for n in ("act_edit", "act_update", "act_refresh", "act_reset", "act_replace_external", "act_delete_link",
              "act_manage_params", "act_properties"):
        find_action(m, n)
    assert [a.text() for a in m.actions() if a.menu()] == ["Yeni Sisteme Veri Aktar", "Yeniden Veri Al", "Değiştir"]
    find_action(m, "act_to_new_fluid_flow_corrected").trigger()
    flush()
    assert "B" in c.project.systems
    # Yeniden Veri Al: A3 Kurulum'a yeni Dış Veri sisteminden veri
    find_action(keep(sc.cell_menu("A3")), "act_from_new_external_data").trigger()
    flush()
    p = c.project
    ext = [s for s in p.systems.values() if s.template_id == "external_data"]
    assert ext and any(l.kind == "transfer" and l.dst == "A3" for l in p.links.values())
    # Bağlantıyı Sil
    lid = [l.id for l in p.links.values() if l.kind == "transfer" and l.dst == "A3"][0]
    m = sc.cell_menu("A3")
    acts = [a for a in m.findChildren(QAction) if a.objectName().startswith("act_delete_link")]
    acts[0].trigger()
    flush()
    assert lid not in p.links
    # Değiştir ▸ Dış Veri
    find_action(keep(sc.cell_menu("A1")), "act_replace_external").trigger()
    flush()
    assert any(s.template_id == "external_data" and any(l.src == s.cells[0] for l in p.links.values())
               for s in p.systems.values())


def test_system_menu_duplicate_rename_delete(win):
    fluid(win)
    sc, c = win.scene, win.controller
    find_action(keep(sc.system_menu("A")), "act_duplicate").trigger()
    flush()
    assert len(c.project.systems) == 2
    c.rename_system("B", "İkinci")
    flush()
    assert sc.system_items["B"].name_item.toPlainText() == "İkinci"
    find_action(keep(sc.system_menu("B")), "act_delete_system").trigger()
    flush()
    assert list(c.project.systems) == ["A"]


def test_name_item_inline_rename(win):
    fluid(win)
    it = win.scene.system_items["A"]
    it.name_item.start_edit()
    it.name_item.setPlainText("Yeni ad")
    it.name_item.clearFocus()
    it.name_item.focusOutEvent(QFocusEvent(QEvent.FocusOut))
    flush()
    assert win.controller.project.systems["A"].title == "Yeni ad"


def test_link_context_menu_delete(win):
    fluid(win)
    win.controller.add_system("results", (400, 40), transfer_from="A4")
    flush()
    win.scene.rebuild()
    li = [x for x in win.scene.link_items if x.kind == "transfer"][0]
    find_action(keep(win.scene.link_menu(li.link_id)), "act_delete").trigger()
    flush()
    assert not [l for l in win.controller.project.links.values() if l.kind == "transfer"]


# --------------------------------------------------------------------------- seçim, silme, geri al
def test_selection_delete_key_and_undo_redo(win):
    fluid(win)
    win.controller.add_system("results", (400, 40), transfer_from="A4")
    flush()
    sc, c = win.scene, win.controller
    sc.rebuild()
    sc.select_system("B")
    assert isinstance(sc.selectedItems()[0], SystemItem)
    assert win.props.kind == "system" and win.props.key == "B"
    win.view.setFocus()
    QApplication.sendEvent(win.view, QKeyEvent(QKeyEvent.KeyPress, Qt.Key_Delete, Qt.NoModifier))
    flush()
    assert list(c.project.systems) == ["A"]
    assert win.act_undo.isEnabled()
    win.act_undo.trigger()
    flush()
    assert list(c.project.systems) == ["A", "B"]
    assert any(l.kind == "transfer" for l in c.project.links.values())
    assert "B" in sc.system_items
    win.act_redo.trigger()
    flush()
    assert list(c.project.systems) == ["A"]


def test_multi_selection_delete(win):
    fluid(win)
    c = win.controller
    c.add_system("geometry", (400, 40))
    c.add_system("mesh", (400, 300))
    flush()
    sc = win.scene
    sc.rebuild()
    sc.system_items["B"].setSelected(True)
    sc.system_items["C"].setSelected(True)
    assert win.request_delete_selected()
    flush()
    assert list(c.project.systems) == ["A"]


def test_cell_selection_shows_properties_and_edit_settings(win):
    fluid(win)
    sc = win.scene
    sc.select_cell("A2")
    assert isinstance(sc.selectedItems()[0], CellItem)
    assert win.props.kind == "cell" and win.props.key == "A2"
    win.controller.set_cell_settings("A2", {"maxSize": 2.0})
    flush()
    tree = win.props.tree
    found = tree.findItems("maxSize", Qt.MatchRecursive | Qt.MatchExactly, 0)
    assert found
    found[0].setText(1, "3.5")
    flush()
    assert win.controller.project.cells["A2"].settings["maxSize"] == 3.5
    # Ağ hücresi: yerel yeniden ağlama satırı (varsayılan kapalı)
    yerel = win.props.tree.findItems("Yerel yeniden ağlama", Qt.MatchRecursive | Qt.MatchExactly, 0)
    assert yerel and any(i.text(1).startswith("kapalı") for i in yerel)
    win.controller.set_cell_settings("A2", {"yerel_yeniden_ag": "otomatik", "yerel_bolge_eksen": "x",
                                            "yerel_bolge_konumlar": [15, 36]})
    flush()
    bolge = win.props.tree.findItems("Tasarım bölgesi", Qt.MatchRecursive | Qt.MatchExactly, 0)
    assert bolge and bolge[0].text(1).startswith("sabit: x = 15, 36")


def test_move_and_auto_layout(win):
    fluid(win)
    c = win.controller
    c.add_system("results", (60, 60), transfer_from="A4")
    flush()
    sc = win.scene
    sc.rebuild()
    it = sc.system_items["B"]
    it.setPos(500, 300)
    sc.commit_moves({"B": (it.pos().x(), it.pos().y())})
    assert tuple(c.project.systems["B"].pos) == (500.0, 300.0)
    sc.auto_layout()
    pa, pb = c.project.systems["A"].pos, c.project.systems["B"].pos
    assert pb[0] > pa[0]          # akış aşağısı sağda
    win.act_undo.trigger()
    flush()
    assert tuple(c.project.systems["B"].pos) == (500.0, 300.0)


def test_zoom(win):
    v = win.view
    v.reset_zoom()
    v.zoom(1.15)
    assert abs(v.transform().m11() - 1.15) < 1e-6
    win.act_zoom_100.trigger()
    assert v.transform().m11() == 1.0


def test_param_row_and_bar(win):
    fluid(win)
    c = win.controller
    c.expose_parameter("A1", "D", "Çap", 50.0, "mm")
    c.expose_parameter("A5", "pressure_drop", "dp", 0.0, "Pa", direction="output")
    flush()
    sc = win.scene
    it = sc.system_items["A"]
    assert it.param_row is not None and it.param_dirs == (True, True)
    assert sc.param_bar.isVisible()
    pl = [li for li in sc.link_items if li.kind == "param"]
    assert len(pl) == 1 and pl[0].start_marker == "arrow" and pl[0].end_marker == "arrow"
    assert pl[0].sceneBoundingRect().bottom() >= sc.param_bar.sceneBoundingRect().top()
    sc.openParameters.emit()
    flush()
    assert win.tabs.currentWidget() is win.params_view


def test_external_data_double_click_chooses_file(win, tmp_path):
    c = win.controller
    s = c.add_system("external_data", (40, 40))
    flush()
    f = tmp_path / "parca.step"
    f.write_text("ISO-10303-21;\n")
    win.choose_file = lambda *a, **k: str(f)
    win.activate_cell(s.cells[0])
    assert c.project.cells[s.cells[0]].settings["path"] == str(f)


def test_geometry_double_click_creates_document_then_edits(win, tmp_path):
    fluid(win)
    asked = []
    win.choose_file = lambda *a, **k: asked.append(a) or str(tmp_path / "m.pcad")
    edited = []
    win.controller.edit_cell = lambda uid: edited.append(uid) or True
    win.scene.cellActivated.emit("A1")
    assert not asked and edited == ["A1"]          # dosya seçtirme diyaloğu artık açılmaz
    st = win.controller.project.cells["A1"].settings
    assert st["pcad"].endswith("geometri.pcad") and st["pcad_owned"] is True
    assert Path(st["pcad"]).is_file()


# ------------------------------------------------------------------ yakınlaştırma
def wheel(view, pos, delta, mods=Qt.NoModifier):
    vp = view.viewport()
    e = QWheelEvent(QPointF(pos), QPointF(vp.mapToGlobal(pos)), QPoint(0, 0), QPoint(0, delta), Qt.NoButton, mods,
                    Qt.NoScrollPhase, False)
    QApplication.sendEvent(vp, e)


@pytest.mark.parametrize("mods", [Qt.NoModifier, Qt.ControlModifier])
@pytest.mark.parametrize("fx, fy", [(0.5, 0.5), (0.02, 0.03), (0.97, 0.95), (0.3, 0.8)])
def test_wheel_zooms_about_cursor(win, fx, fy, mods):
    win.controller.add_system("mihad_corrected")
    flush()
    v = win.view
    v.reset_zoom()
    pos = QPoint(int(v.viewport().width() * fx), int(v.viewport().height() * fy))
    before = v.viewportTransform().inverted()[0].map(QPointF(pos))
    for delta in [120] * 6 + [-120] * 16 + [40] * 9:      # yaklaş, tüm şemadan küçük ölçeğe uzaklaş, dokunmatik yüzey
        wheel(v, pos, delta, mods)
        d = v.viewportTransform().map(before) - QPointF(pos)
        assert max(abs(d.x()), abs(d.y())) <= 0.51, (delta, d)
    assert v.transform().m11() == pytest.approx(1.15 ** (6 - 16 + 3), rel=1e-6)
    assert win.zoom_label.text() == f"{v.transform().m11() * 100:.0f}%"


def test_zoom_limits_and_shift_wheel(win):
    v = win.view
    c = v.viewport().rect().center()
    for _ in range(30):
        wheel(v, c, 120)
    assert v.transform().m11() == pytest.approx(4.0)
    x = v.horizontalScrollBar().value()
    wheel(v, c, -120, Qt.ShiftModifier)
    assert v.horizontalScrollBar().value() > x and v.transform().m11() == pytest.approx(4.0)
    for _ in range(40):
        wheel(v, c, -120)
    assert v.transform().m11() == pytest.approx(0.2)
    v.reset_zoom()
    assert v.transform().m11() == 1.0 and v.sceneRect() == win.view.sc.sceneRect()


# ------------------------------------------------------------------ koşan hücreye git
def visible_scene(view):
    return view.mapToScene(view.viewport().rect()).boundingRect()


def test_zoom_running_shows_running_cells(win):
    from workbench.core.states import CellState
    c, v = win.controller, win.view
    for _ in range(25):
        c.add_system("mihad_corrected")
    flush()
    for i, s in enumerate(c.project.systems.values()):      # gerçek projedeki gibi aşağı uzayan sütun
        s.pos = [346.0, 40.0 + 146.0 * i]
    win.scene.rebuild()
    v.zoom_fit()
    assert v.transform().m11() < 0.3
    assert not win.act_running.isEnabled() and win.run_status.isHidden()
    assert win.show_running() == []

    items = list(win.scene.system_items.values())
    last, first = items[-1], items[0]
    uid = last.cell_items[1].uid
    c.project._set_state(c.project.cells[uid], CellState.PENDING, "")
    flush()
    assert win.act_running.isEnabled() and not win.run_status.isHidden()
    assert uid in win.run_status.text()
    win.open_parameters()                                   # başka sekmedeyken de şemaya döner
    win.run_status.click()
    assert win.tabs.currentIndex() == 0
    assert v.transform().m11() > 1.0
    vis = visible_scene(v)
    block = last.sceneBoundingRect()
    assert vis.contains(block)
    assert abs(vis.center().y() - block.center().y()) < 30
    pos = v.viewport().rect().center() + QPoint(80, 40)     # tekerlek buradan imleç odaklı sürer
    before = v.viewportTransform().inverted()[0].map(QPointF(pos))
    wheel(v, pos, -120)
    d = v.viewportTransform().map(before) - QPointF(pos)
    assert max(abs(d.x()), abs(d.y())) <= 0.51

    c.project._set_state(first.cell_items[1].cell(), CellState.PENDING, "")
    flush()
    assert win.run_status.text().endswith("+1")
    win.act_running.trigger()
    vis = visible_scene(v)
    assert vis.contains(block) and vis.contains(first.sceneBoundingRect())

    for u in win.scene.running_cells():
        c.project._set_state(c.project.cells[u], CellState.UP_TO_DATE, "")
    flush()
    assert not win.act_running.isEnabled() and win.run_status.isHidden()
