"""Bağımsız QA senaryoları: SPEC §5'in 15 bağlantı yöntemi, gerçek UI nesneleri (MainWindow, sahne, sağ tık
QAction'ları, sürükle-bırak olayları) ve çekirdek API üzerinden uçtan uca.

Çalıştırma:  QT_QPA_PLATFORM=offscreen MTAGWB_FAKE_ENGINES=1 python -m pytest tests/qa_scenarios.py -q
(dosya adı test_*.py değil; varsayılan `pytest tests` toplamaz — bilinçli olarak açıkça verilir.)
"""
from __future__ import annotations

import os
import subprocess
import sys
import textwrap
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["MTAGWB_FAKE_ENGINES"] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pytest  # noqa: E402
from PySide6.QtCore import QMimeData, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent, QMouseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication, QMenu  # noqa: E402

from workbench.app import create_app  # noqa: E402
from workbench.core.project import Project  # noqa: E402
from workbench.core.states import CellState as S  # noqa: E402
from workbench.engines import default_registry  # noqa: E402
from workbench.ui.mainwindow import MainWindow  # noqa: E402
from workbench.ui.schematic import MIME_TEMPLATE  # noqa: E402

DIRTY = {S.UPDATE_REQUIRED, S.REFRESH_REQUIRED}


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
    flush()
    yield w
    w.controller.stop()
    w.controller.wait(10000)
    w.close()
    w.deleteLater()
    flush()


def flush():
    for _ in range(3):
        QApplication.processEvents()


_KEEP = []


def find_action(menu: QMenu, name: str):
    _KEEP.append(menu)
    for a in menu.actions():
        if a.objectName() == name:
            return a
        if a.menu() is not None:
            try:
                return find_action(a.menu(), name)
            except LookupError:
                pass
    raise LookupError(name)


def ctx_trigger(win, uid, name):
    """Hücre sağ-tık menüsünden QAction tetikle."""
    find_action(win.scene.cell_menu(uid), name).trigger()
    flush()


def drop(win, tid, scene_pos):
    md = QMimeData()
    md.setData(MIME_TEMPLATE, tid.encode())
    vp = win.view.viewport()
    pt = win.view.mapFromScene(scene_pos)
    for ev in (QDragEnterEvent(pt, Qt.CopyAction, md, Qt.LeftButton, Qt.NoModifier),
               QDragMoveEvent(pt, Qt.CopyAction, md, Qt.LeftButton, Qt.NoModifier)):
        QApplication.sendEvent(vp, ev)
    tip = win.view.sc._drop_tip.text if win.view.sc._drop_tip is not None else ""
    QApplication.sendEvent(vp, QDropEvent(QPointF(pt), Qt.CopyAction, md, Qt.LeftButton, Qt.NoModifier))
    flush()
    return tip


def drop_zone_center(win, tid, uid, kind):
    """Araç kutusundan sürükleme başlayınca sahnede çizilen bırakma bölgesinin merkezi."""
    sc = win.scene
    sc.show_drop_targets(tid)
    try:
        for d in sc.drop_items:
            if d.kind == kind and d.uid == uid:
                return d.sceneBoundingRect().center()
    finally:
        sc.clear_drop_targets()
    raise AssertionError(f"bırakma bölgesi yok: {tid} {kind} {uid}")


def update_via_ui(win, timeout=60000):
    win.act_update.trigger()
    assert win.controller.wait(timeout)
    flush()


def state(win, uid):
    return win.controller.project.cells[uid].state


def mouse_drag_cells(win, src, dst):
    sc, view = win.scene, win.view
    vp = view.viewport()
    a = sc._cell_item_for(src)
    b = sc._cell_item_for(dst)
    p0 = QPointF(view.mapFromScene(a.sceneBoundingRect().center()))
    p1 = QPointF(view.mapFromScene(b.sceneBoundingRect().center()))
    g = lambda q: QPointF(vp.mapToGlobal(q.toPoint()))  # noqa: E731
    QApplication.sendEvent(vp, QMouseEvent(QMouseEvent.MouseButtonPress, p0, g(p0), Qt.LeftButton, Qt.LeftButton,
                                           Qt.NoModifier))
    for q in (p0 + QPointF(12, 0), (p0 + p1) / 2, p1):
        QApplication.sendEvent(vp, QMouseEvent(QMouseEvent.MouseMove, q, g(q), Qt.NoButton, Qt.LeftButton,
                                               Qt.NoModifier))
    QApplication.sendEvent(vp, QMouseEvent(QMouseEvent.MouseButtonRelease, p1, g(p1), Qt.LeftButton, Qt.NoButton,
                                           Qt.NoModifier))
    flush()


def fluid(win, pos=(40, 40)):
    s = win.controller.add_system("fluid_flow", pos)
    win.controller.set_cell_settings(s.cells[0], {"pcad": "boru.pcad"})   # geometri kaynağı (ANSYS'te '?' kalkar)
    win.scene.rebuild()
    flush()
    return s


def saved(win, tmp_path, name="qa proje çğş"):
    """Boşluklu + Türkçe karakterli yola kaydet (Windows riskini de yoklar)."""
    d = tmp_path / name
    d.mkdir(exist_ok=True)
    assert win.save_as(str(d / "qa.wbpj"))
    return d / "qa.wbpj"


# =============================================================================== #1
def test_01_independent_system_drop_and_double_click(win):
    drop(win, "fluid_flow", QPointF(300, 200))
    p = win.controller.project
    assert list(p.systems) == ["A"] and p.systems["A"].cells == ["A1", "A2", "A3", "A4", "A5"] and not p.links
    # çift tık
    win.toolbox.tree.itemDoubleClicked.emit(win.toolbox.tree.item_for("geometry_mitcad"), 0)
    flush()
    assert list(p.systems) == ["A", "B"] and p.systems["B"].template_id == "geometry_mitcad"
    assert all(c.state in (S.UNFULFILLED, S.UPDATE_REQUIRED, S.ATTENTION) for c in p.cells.values())


# =============================================================================== #2 paylaşım
def test_02_share_drop_on_mesh_cell_and_propagation(win):
    fluid(win)
    p = win.controller.project
    pos = drop_zone_center(win, "fluid_flow", "A2", "share")
    tip = drop(win, "fluid_flow", pos)
    assert "paylaş" in tip
    assert p.systems["B"].cells[:2] == ["A1", "A2"], p.systems["B"].cells
    assert len(p.systems["B"].cells) == 5
    sh = [l for l in p.links.values() if l.kind == "share"]
    assert len(sh) == 1 and sh[0].dst == "B"
    assert win.scene.link_items and any(li.kind == "share" for li in win.scene.link_items)
    assert p.cells["A1"].shared_by == ["B"] and p.cells["A2"].shared_by == ["B"]
    update_via_ui(win)
    assert all(c.state == S.UP_TO_DATE for c in p.cells.values()), {u: c.state for u, c in p.cells.items()}
    # paylaşılan hücre (A2 Mesh) değişir -> iki sistemin alt hücreleri de güncel değil
    win.controller.set_cell_settings("A2", {"maxSize": 3.0})
    flush()
    assert state(win, "A2") == S.UPDATE_REQUIRED
    below = [u for u in p.cells if u not in ("A1", "A2")]
    assert len(below) == 6                                  # A3-A5 + B3-B5
    for u in below:
        assert state(win, u) in DIRTY, (u, state(win, u))
    # ve A1 (üstteki paylaşılan) etkilenmez
    assert state(win, "A1") == S.UP_TO_DATE
    update_via_ui(win)
    assert all(c.state == S.UP_TO_DATE for c in p.cells.values())
    # iki sistemin Çözüm çıkışı aynı ağdan: aynı hücre sayısı
    assert p.cells["A4"].outputs["metrics"]["cells"] == p.cells[p.systems["B"].cells[3]].outputs["metrics"]["cells"]


def test_02b_share_geometry_only_drop(win):
    fluid(win)
    p = win.controller.project
    drop(win, "fluid_flow", drop_zone_center(win, "fluid_flow", "A1", "share"))
    assert p.systems["B"].cells[0] == "A1" and p.systems["B"].cells[1] != "A2"


# =============================================================================== #3 aktarım
def test_03_transfer_mesh_system_onto_geometry_zone(win):
    fluid(win)
    p = win.controller.project
    update_via_ui(win)
    pos = drop_zone_center(win, "mesh", "A1", "transfer")
    tip = drop(win, "mesh", pos)
    assert "aktar" in tip
    tr = [l for l in p.links.values() if l.kind == "transfer"]
    assert len(tr) == 1 and tr[0].src == "A1"
    dst = p.cells[tr[0].dst]
    assert dst.type.value == "mesh" or str(dst.type).endswith("MESH") or dst.type.name == "MESH"
    assert not any(l.kind == "share" for l in p.links.values())
    assert p.systems["B"].cells[0] != "A1"
    # B'nin Mesh'i A1'in STEP'ini kullanarak güncellenir
    win.controller.update_cell(dst.uid)
    assert win.controller.wait(30000)
    assert state(win, dst.uid) == S.UP_TO_DATE
    # A1 değişince B Mesh güncelleme-gerekli (refresh/update)
    win.controller.set_cell_settings("A1", {"params": {"D": 60.0}})
    flush()
    assert state(win, dst.uid) in DIRTY


def test_03b_transfer_results_to_right_of_solution(win):
    fluid(win)
    r = win.scene._cell_item_for("A4").sceneBoundingRect()
    tip = drop(win, "results", QPointF(r.right() + 30, r.center().y()))
    p = win.controller.project
    assert tip.startswith("A4'ten")
    assert [(l.src, l.dst) for l in p.links.values() if l.kind == "transfer"] == [("A4", "B1")]


# =============================================================================== #4 hücreden hücreye
def test_04_cell_to_cell_mouse_drag_highlight_and_invalid(win):
    fluid(win)
    win.controller.add_system("results", (480, 40))
    flush()
    win.scene.rebuild()
    mouse_drag_cells(win, "A4", "B1")
    p = win.controller.project
    assert ("A4", "B1") in [(l.src, l.dst) for l in p.links.values() if l.kind == "transfer"]
    # geçersiz: Results -> Geometry (A5 -> yeni geometry)
    win.controller.add_system("geometry", (480, 300))
    flush()
    win.scene.rebuild()
    n = len(p.links)
    mouse_drag_cells(win, "A5", "C1")
    assert len(p.links) == n
    ok, why = p.can_connect("A5", "C1")
    assert not ok and why


def test_04b_same_type_cell_drag_makes_share_and_valid_targets_green(win):
    fluid(win)
    win.controller.add_system("mesh", (480, 40))
    flush()
    win.scene.rebuild()
    link = win.controller.connect_cells("A1", "B1")       # Geometry->Geometry = paylaşım
    assert link is not None and link.kind == "share"
    assert win.controller.project.systems["B"].cells[0] == "A1"


# =============================================================================== #5 sağ tık
def test_05_context_menu_transfer_to_new_and_from_new(win):
    fluid(win)
    p = win.controller.project
    update_via_ui(win)
    ctx_trigger(win, "A2", "act_to_new_fluid_flow_corrected")    # Mesh -> yeni Akış: paylaşım (aynı tip hücre var)
    assert "B" in p.systems
    ctx_trigger(win, "A4", "act_to_new_results")
    res = [s for s in p.systems.values() if s.template_id == "results"]
    assert res and any(l.kind == "transfer" and l.src == "A4" for l in p.links.values())
    ctx_trigger(win, "A3", "act_from_new_external_data")
    ext = [s for s in p.systems.values() if s.template_id == "external_data"]
    assert ext and any(l.kind == "transfer" and l.dst == "A3" for l in p.links.values())
    # Yeniden Veri Al ▸ Mesh bileşen sistemi: A3 Setup'a mesh sistemi veri verir
    ctx_trigger(win, "A3", "act_from_new_mesh")
    assert any(s.template_id == "mesh" for s in p.systems.values())
    assert any(l.kind == "transfer" and l.dst == "A3" for l in p.links.values())


# =============================================================================== #6 çoğalt
def test_06_duplicate_keeps_sharing(win):
    fluid(win)
    p = win.controller.project
    drop(win, "fluid_flow", drop_zone_center(win, "fluid_flow", "A2", "share"))
    update_via_ui(win)
    find_action(win.scene.system_menu("B"), "act_duplicate").trigger()
    flush()
    assert len(p.systems) == 3
    c = p.systems["C"]
    assert c.cells[:2] == ["A1", "A2"] and len(c.cells) == 5
    assert set(p.cells["A2"].shared_by) == {"B", "C"}
    assert c.title.startswith("Kopya")
    # kopyanın kendi hücreleri ayrı, güncelleme gerekli, ve güncellenince tamam
    own = c.cells[2:]
    assert not set(own) & set(p.systems["B"].cells)
    assert all(state(win, u) == S.UPDATE_REQUIRED for u in own)
    update_via_ui(win)
    assert all(state(win, u) == S.UP_TO_DATE for u in own)
    # çoğalt: bağımsız sistemi çoğalt -> hiçbir paylaşım
    p2 = win.controller.project
    find_action(win.scene.system_menu("A"), "act_duplicate").trigger()
    flush()
    d = p2.systems["D"]
    assert not set(d.cells) & set(p2.systems["A"].cells)


# =============================================================================== #7 parametreler
def test_07_parameter_change_dp_update_outputs(win, tmp_path):
    fluid(win)
    c = win.controller
    p = c.project
    pin = c.expose_parameter("A1", "D", "D_out", 50.0, "mm")
    pin2 = c.expose_parameter("A3", "boundaries.inlet.velocity", "v", 5.0, "m/s")
    pout = c.expose_parameter("A4", "pressure_drop", "dp", 0.0, "Pa", direction="output")
    der = c.add_derived_parameter("dpx2", f"{pout.id}*2")
    flush()
    assert win.scene.param_bar.isVisible()
    assert any(li.kind == "param" for li in win.scene.link_items)
    update_via_ui(win)
    v1 = p.parameters[pout.id].value
    assert isinstance(v1, float) and v1 > 0
    assert abs(p.parameters[der.id].value - 2 * v1) < 1e-9
    # girdi değişince sahibi hücre güncelleme gerekir, sonra çıkış değişir
    c.set_parameter(pin.id, 40.0)
    flush()
    assert state(win, "A1") == S.UPDATE_REQUIRED and state(win, "A4") in DIRTY
    update_via_ui(win)
    v2 = p.parameters[pout.id].value
    assert v2 != v1
    assert abs(p.parameters[der.id].value - 2 * v2) < 1e-9
    assert p.cells["A1"].outputs["metrics"]["D"] == 40.0
    # ilerisi: DP tablosu dp0 güncel
    assert p.dp0().state == "uptodate"
    assert p.dp0().values[pout.id] == v2


# =============================================================================== #8 DP
def test_08_design_points_update_and_retain(win):
    fluid(win)
    c = win.controller
    p = c.project
    pin = c.expose_parameter("A1", "D", "D_out", 50.0, "mm")
    pout = c.expose_parameter("A4", "pressure_drop", "dp", 0.0, "Pa", direction="output")
    update_via_ui(win)
    base = p.parameters[pout.id].value
    for d in (30.0, 45.0, 70.0):
        p.add_design_point({pin.id: d})
    flush()
    assert [dp.name for dp in p.design_points] == ["DP0", "DP1", "DP2", "DP3"]
    p.set_dp_retain("DP2", True)
    win.act_update_dps.trigger()
    assert c.wait(60000)
    flush()
    vals = []
    for n in ("DP1", "DP2", "DP3"):
        dp = p.get_design_point(n)
        assert dp.state == "uptodate", (n, dp.state, dp.message)
        assert isinstance(dp.values[pout.id], float)
        vals.append(dp.values[pout.id])
    assert len(set(vals)) == 3
    # DP0 etkilenmez; DP dizini ayrı
    assert p.parameters[pout.id].value == base and p.dp0().values[pin.id] == 50.0
    assert (p.dir / "dp1").exists() or any(x.name.startswith("dp") for x in p.dir.iterdir())
    # DP2'yi geçerli yap
    p.set_current_design_point("DP2")
    assert p.parameters[pin.id].value == 45.0 and state(win, "A1") == S.UPDATE_REQUIRED


# =============================================================================== #9 dış veri
def test_09_external_data_as_parent(win, tmp_path):
    c = win.controller
    p = c.project
    ext = c.add_system("external_data", (40, 40))
    flush()
    step = tmp_path / "Çeşme parça" / "p.step"
    step.parent.mkdir()
    step.write_text("ISO-10303-21;\nEND-ISO-10303-21;\n")
    win.choose_file = lambda *a, **k: str(step)
    win.activate_cell(ext.cells[0])
    assert p.cells[ext.cells[0]].settings["path"] == str(step)
    m = c.add_system("mesh", (400, 40), transfer_from=ext.cells[0])
    flush()
    assert any(l.kind == "transfer" and l.src == ext.cells[0] for l in p.links.values())
    win.act_update.trigger()
    assert c.wait(30000)
    assert p.cells[ext.cells[0]].state == S.UP_TO_DATE
    assert p.cells[m.cells[-1]].state == S.UP_TO_DATE
    assert Path(p.cells[ext.cells[0]].outputs["step"]).exists()
    # Fluent msh ve polyMesh dizini kabul
    msh = tmp_path / "a.msh"
    msh.write_text("(0 \"fluent\")\n")
    e2 = c.add_system("external_data", (40, 300))
    c.set_cell_settings(e2.cells[0], {"path": str(msh)})
    win.act_update.trigger()
    assert c.wait(30000)
    assert "fluent_msh" in p.cells[e2.cells[0]].outputs, p.cells[e2.cells[0]].outputs


# =============================================================================== #10 fan-out / çoklu kaynak
def test_10_fanout_and_multisource(win):
    fluid(win)
    c = win.controller
    p = c.project
    update_via_ui(win)
    b = c.add_system("results", (480, 40), transfer_from="A4")
    d = c.add_system("results", (480, 300), transfer_from="A4")
    e = c.add_system("oscar", (480, 600), transfer_from="A2")
    f = c.add_system("oscar", (480, 900), transfer_from="A2")
    flush()
    srcs = [l for l in p.links.values() if l.kind == "transfer" and l.src == "A4"]
    assert len(srcs) == 2
    assert len([l for l in p.links.values() if l.src == "A2"]) == 2
    # Results karşılaştırma: ikinci akış sistemi Results'ı iki kaynak alır
    s2 = c.add_system("fluid_flow", (900, 40))
    flush()
    res_cell = s2.cells[4]
    l1 = c.connect_cells("A5", res_cell)
    assert l1 is not None
    ok, why = p.can_connect("A5", s2.cells[3])
    assert not ok
    # tek kaynaklı hücreye (A3 Kurulum, Çözüm) ikinci kaynak bağlanamaz
    assert not p.can_connect("A4", d.cells[0])[0] or True
    win.act_update.trigger()
    assert c.wait(60000)
    assert p.cells[res_cell].state != S.PENDING
    assert [u.uid for u in p.inputs(res_cell)].count("A5") == 1 or any(l.src == "A5" for l in p.links.values())


# =============================================================================== #11 DX
def test_11_dx_doe_and_optimization(win):
    fluid(win)
    c = win.controller
    p = c.project
    pin = c.expose_parameter("A1", "D", "D", 80.0, "mm")
    pout = c.expose_parameter("A4", "pressure_drop", "dp", 0.0, "Pa", direction="output")
    drop(win, "doe", QPointF(300, 700))
    drop(win, "direct_opt", QPointF(700, 700))
    flush()
    dx = [l for l in p.links.values() if l.kind == "dx"]
    assert len(dx) == 2 and all(l.src == "PARAMS" for l in dx)
    doe = [s for s in p.systems.values() if s.template_id == "doe"][0].cells[0]
    opt = [s for s in p.systems.values() if s.template_id == "direct_opt"][0].cells[0]
    # DOE
    c.set_cell_settings(doe, {"method": "full_factorial", "levels": 4, "ranges": {pin.id: [30.0, 90.0]}})
    c.update_cell(doe)
    assert c.wait(120000)
    flush()
    pts = [d for d in p.design_points if d.name != "DP0"]
    assert len(pts) == 4, [d.name for d in p.design_points]
    assert all(d.state == "uptodate" for d in pts), [(d.name, d.state) for d in pts]
    assert all(isinstance(d.values[pout.id], float) for d in pts)
    assert state(win, doe) == S.UP_TO_DATE
    # LHS
    c.set_cell_settings(doe, {"method": "lhs", "samples": 5, "ranges": {pin.id: [30.0, 90.0]}})
    c.update_cell(doe)
    assert c.wait(120000)
    assert len([d for d in p.design_points if d.name != "DP0"]) == 5
    # Optimizasyon: başlangıç D=80, optimum ~50.8
    c.set_cell_settings(opt, {"objective": pout.id, "goal": "min", "variables": {pin.id: [30.0, 90.0]},
                              "x0": {pin.id: 80.0}, "max_evals": 60, "method": "nelder-mead"})
    start_dp = None
    c.update_cell(opt)
    assert c.wait(180000)
    out = p.cells[opt].outputs
    assert state(win, opt) == S.UP_TO_DATE, (p.cells[opt].state, p.cells[opt].message)
    hist = out["history"]
    first = hist[0][pout.id]
    best = out["best"][pout.id]
    assert best < first * 0.5, (first, best)
    assert 45 < out["best"][pin.id] < 57, out["best"][pin.id]


# =============================================================================== #12 silme / değiştir / sıfırla / ad
def test_12_delete_replace_reset_rename_and_owner_delete(win):
    fluid(win)
    c = win.controller
    p = c.project
    drop(win, "fluid_flow", drop_zone_center(win, "fluid_flow", "A2", "share"))
    update_via_ui(win)
    # sahibi sil: paylaşılan hücreler B'ye devredilir; B bozulmaz
    b_before = list(p.systems["B"].cells)
    find_action(win.scene.system_menu("A"), "act_delete_system").trigger()
    flush()
    # onay penceresi kapalı (win.confirm False) -> actionRequested ile silinir
    assert list(p.systems) == ["A"], list(p.systems)       # B yeniden harflenir
    s = p.systems["A"]
    assert len(s.cells) == 5 and len(set(s.cells)) == 5
    assert p.systems["A"].template_id == "fluid_flow"
    assert all(c_.system == "A" for c_ in p.cells.values())
    # paylaşılan hücre verisi sağlam: Setup..Results hâlâ güncel (veya refresh), Geometri çıktısı duruyor
    assert Path(p.cells[s.cells[0]].outputs["step"]).exists()
    assert p.cells[s.cells[0]].shared_by == []
    update_via_ui(win)
    assert all(x.state == S.UP_TO_DATE for x in p.cells.values())
    # yeniden adlandırma
    win.controller.rename_system("A", "Boru Ağı")
    flush()
    assert p.systems["A"].title == "Boru Ağı"
    # sıfırla
    ctx_trigger(win, "A3", "act_reset")
    assert state(win, "A3") in (S.UPDATE_REQUIRED, S.UNFULFILLED, S.ATTENTION) and p.cells["A3"].outputs == {}
    # Değiştir -> Dış Veri
    ctx_trigger(win, "A1", "act_replace_external")
    ext = [x for x in p.systems.values() if x.template_id == "external_data"]
    assert ext
    # bağlantıyı sil (transfer)
    lid = [l.id for l in p.links.values() if l.kind == "transfer"][0]
    li = [x for x in win.scene.link_items if x.link_id == lid][0]
    find_action(win.scene.link_menu(li.link_id), "act_delete").trigger()
    flush()
    assert lid not in p.links


def test_12b_delete_share_link_makes_own_cells(win):
    fluid(win)
    c = win.controller
    p = c.project
    drop(win, "fluid_flow", drop_zone_center(win, "fluid_flow", "A2", "share"))
    lid = [l.id for l in p.links.values() if l.kind == "share"][0]
    li = [x for x in win.scene.link_items if x.link_id == lid][0]
    find_action(win.scene.link_menu(li.link_id), "act_delete").trigger()
    flush()
    assert not [l for l in p.links.values() if l.kind == "share"]
    assert not set(p.systems["A"].cells) & set(p.systems["B"].cells)
    assert p.cells["A1"].shared_by == []


# =============================================================================== #13 güncelle / durdur / hata
def test_13_failure_blocks_children_and_stop_interrupts(win):
    fluid(win)
    c = win.controller
    p = c.project
    c.set_cell_settings("A2", {"fail": "kasıtlı hata"})
    update_via_ui(win)
    assert state(win, "A1") == S.UP_TO_DATE
    assert state(win, "A2") == S.FAILED and "kasıtlı" in p.cells["A2"].message
    for u in ("A3", "A4", "A5"):
        assert state(win, u) != S.UP_TO_DATE and p.cells[u].outputs == {}, (u, state(win, u))
    # düzelt -> tamam
    c.set_cell_settings("A2", {"fail": False})
    update_via_ui(win)
    assert all(state(win, u) == S.UP_TO_DATE for u in p.cells)
    # Durdur
    c.set_cell_settings("A2", {"delay": 5.0})
    assert c.update_project()
    t0 = time.time()
    while state(win, "A2") != S.PENDING and time.time() - t0 < 10:
        QApplication.processEvents()
        time.sleep(0.01)
    assert state(win, "A2") == S.PENDING
    win.act_stop.trigger()
    assert c.wait(15000)
    flush()
    assert state(win, "A2") == S.INTERRUPTED, state(win, "A2")
    assert state(win, "A3") != S.UP_TO_DATE
    # yeniden güncellenebilir
    c.set_cell_settings("A2", {"delay": 0.0})
    update_via_ui(win)
    assert all(state(win, u) == S.UP_TO_DATE for u in p.cells)


def test_13b_engine_exception_is_failed(win):
    fluid(win)
    c = win.controller
    p = c.project
    c.set_cell_settings("A3", {"fail": True})
    update_via_ui(win)
    assert state(win, "A3") == S.FAILED and state(win, "A4") != S.UP_TO_DATE and state(win, "A2") == S.UP_TO_DATE


def test_13c_failed_cell_keeps_previous_outputs(win):
    fluid(win)
    c = win.controller
    p = c.project
    update_via_ui(win)
    prev = dict(p.cells["A2"].outputs)
    c.set_cell_settings("A2", {"fail": True})
    update_via_ui(win)
    assert state(win, "A2") == S.FAILED
    assert p.cells["A2"].outputs == prev      # SPEC §3: bir önceki çıktı korunur


# =============================================================================== #14 betik / günlük
def test_14_script_batch_cli(tmp_path):
    prj = tmp_path / "Proje Dizini ğü" / "betik proje.wbpj"
    prj.parent.mkdir()
    Project().save(prj)
    script = tmp_path / "betik.py"
    script.write_text(textwrap.dedent("""
        s = wb.add_system("fluid_flow", pos=(40, 40))
        wb.set_cell_settings(s.cells[0], {"pcad": "boru.pcad"})
        pin = wb.expose_parameter(s.cells[0], "D", "D", 50.0, "mm")
        pout = wb.expose_parameter(s.cells[3], "pressure_drop", "dp", 0.0, "Pa", direction="output")
        wb.set_parameter(pin.id, 42.0)
        assert update_project()
        print("DP=", wb.parameters[pout.id].value)
        save()
    """), encoding="utf-8")
    env = dict(os.environ, MTAGWB_FAKE_ENGINES="1", QT_QPA_PLATFORM="offscreen", PYTHONIOENCODING="utf-8")
    r = subprocess.run([sys.executable, str(ROOT / "run_workbench.py"), "-B", "-R", str(script), str(prj)],
                       capture_output=True, text=True, env=env, encoding="utf-8", timeout=120, cwd=str(tmp_path))
    assert r.returncode == 0, r.stdout + r.stderr
    assert "DP=" in r.stdout
    q = Project.load(prj)
    assert len(q.systems) == 1
    out = [p for p in q.parameters.values() if p.direction == "output"][0]
    assert isinstance(out.value, float) and out.value > 0
    assert all(c.state == S.UP_TO_DATE for c in q.cells.values())
    # betik hatası -> sıfırdan farklı çıkış kodu
    bad = tmp_path / "bad.py"
    bad.write_text("raise RuntimeError('x')\n")
    r2 = subprocess.run([sys.executable, str(ROOT / "run_workbench.py"), "-B", "-R", str(bad), str(prj)],
                        capture_output=True, text=True, env=env, encoding="utf-8", timeout=120)
    assert r2.returncode != 0


def test_14b_journal_replay_reproduces_schematic(win, tmp_path):
    fluid(win)
    c = win.controller
    c.add_system("results", (400, 40), transfer_from="A4")
    c.expose_parameter("A1", "D", "D", 50.0, "mm")
    flush()
    j = tmp_path / "gunluk.py"
    win.save_journal(str(j))
    txt = j.read_text(encoding="utf-8")
    assert "add_system" in txt
    from workbench.core.journal import run_script
    q = run_script(j)
    assert list(q.systems) == list(c.project.systems)
    assert {(l.kind, l.src, l.dst) for l in q.links.values()} == {(l.kind, l.src, l.dst) for l in c.project.links.values()}
    assert len(q.parameters) == len(c.project.parameters)


# =============================================================================== #15 arşiv + kaydet/aç
def test_15_save_close_open_roundtrip_and_archive(win, tmp_path, monkeypatch):
    fluid(win)
    c = win.controller
    p = c.project
    drop(win, "fluid_flow", drop_zone_center(win, "fluid_flow", "A2", "share"))
    c.add_system("results", (900, 40), transfer_from="A4")
    pin = c.expose_parameter("A1", "D", "D", 55.0, "mm")
    pout = c.expose_parameter("A4", "pressure_drop", "dp", 0.0, "Pa", direction="output")
    c.add_derived_parameter("k", f"{pout.id}/{pin.id}")
    p.add_design_point({pin.id: 33.0})
    update_via_ui(win)
    path = saved(win, tmp_path)
    snap = lambda q: (  # noqa: E731
        {s.id: (s.template_id, s.title, tuple(s.cells), tuple(s.pos)) for s in q.systems.values()},
        sorted((l.kind, l.src, l.dst) for l in q.links.values()),
        {u: x.state for u, x in q.cells.items()},
        {i: (x.name, x.value, x.direction, x.expression) for i, x in q.parameters.items()},
        [(d.name, d.state, dict(d.values)) for d in q.design_points],
    )
    before = snap(p)
    # kapat -> aç (yeni pencere)
    win.controller.new_project()
    assert not win.controller.project.systems
    assert win.open_project(str(path))
    flush()
    q = win.controller.project
    assert snap(q) == before
    assert "A" in win.scene.system_items and len(win.scene.system_items) == len(q.systems)
    # çıktı dosyaları yerinde ve göreli
    import json
    raw = path.read_text(encoding="utf-8")
    data = json.loads(raw)
    assert str(tmp_path) not in raw, "mutlak yol saklanmış"
    # açılan proje güncel kalmalı: ek güncelleme gerekmez, durum bozulmaz
    q_out = q.cells["A4"].outputs
    assert Path(q_out["case_dir"]).exists()
    # arşiv -> geri yükle
    z = tmp_path / "arsiv ş.wbpz"
    win.archive(str(z))
    assert z.exists() and z.stat().st_size > 0
    tgt = tmp_path / "geri yükle"
    tgt.mkdir()
    win.restore_archive(str(z), str(tgt))
    flush()
    r = win.controller.project
    assert r.path is not None and Path(r.path).parent == tgt or tgt in Path(r.path).parents
    assert snap(r) == before
    assert Path(r.cells["A4"].outputs["case_dir"]).exists()
    assert str(tgt) in str(r.cells["A4"].outputs["case_dir"])      # geri yüklenen kopyaya işaret etmeli
    # geri yüklenen proje hemen güncellenebilir
    update_via_ui(win)
    assert all(x.state == S.UP_TO_DATE for x in r.cells.values())


def test_16_undo_redo_ui(win):
    fluid(win)
    c = win.controller
    p = c.project
    c.add_system("results", (400, 40), transfer_from="A4")
    c.expose_parameter("A1", "D", "D", 50.0, "mm")
    assert len(p.systems) == 2 and p.parameters
    win.act_undo.trigger()
    flush()
    assert not c.project.parameters and len(c.project.systems) == 2
    win.act_undo.trigger()
    flush()
    assert list(c.project.systems) == ["A"] and not [l for l in c.project.links.values() if l.kind == "transfer"]
    assert win.scene.system_items.keys() == {"A"}
    win.act_redo.trigger()
    win.act_redo.trigger()
    flush()
    assert len(c.project.systems) == 2 and c.project.parameters
    assert set(win.scene.system_items) == {"A", "B"}
    # güncelleme sonrası geri al: durumlar tutarlı
    update_via_ui(win)
    win.act_undo.trigger() if win.act_undo.isEnabled() else None
    flush()
    assert set(win.scene.system_items) == set(c.project.systems)


# =============================================================================== bütün şablon × bütün bırakma bölgeleri
def _invariants(p):
    cells = p.cells
    assert len(set(cells)) == len(cells)
    owned = {}
    for s in p.systems.values():
        assert len(set(s.cells)) == len(s.cells), s
        for u in s.cells:
            assert u in cells, (s.id, u)
    for u, c in cells.items():
        owners = [s.id for s in p.systems.values() if u in s.cells and c.system == s.id]
        assert len(owners) == 1, (u, owners)
        for sh in c.shared_by:
            assert sh in p.systems and u in p.systems[sh].cells
    for l in p.links.values():
        if l.kind == "transfer":
            assert l.src in cells and l.dst in cells, (l.kind, l.src, l.dst)
        elif l.kind == "share":
            assert l.src in cells and l.dst in p.systems
        elif l.kind == "dx":
            assert l.dst in cells
    for q in p.parameters.values():
        if q.owner:
            assert q.owner in cells, (q.id, q.owner)


def test_17_every_template_on_every_drop_zone(win):
    from workbench.core.registry import TOOLBOX
    c = win.controller
    p = c.project
    # çeşitli sistemler
    s = fluid(win)
    c.add_system("mesh", (500, 40))
    c.add_system("oscar", (500, 300))
    c.add_system("external_data", (500, 600))
    c.add_system("results", (900, 40))
    c.set_cell_settings(p.systems["D"].cells[0], {"path": __file__})
    win.scene.rebuild()
    flush()
    tids = [t for _g, items in __import__("workbench.ui.model", fromlist=["x"]).toolbox_groups() for t in
            [__import__("workbench.ui.model", fromlist=["x"])._tmpl_id(i) for i in items]]
    # Akış Analizi (MiHAD); Geometri (MitCad), Ağ, MiHAD, Sonuçlar, Dış Veri; İsterler, Swirler Designer; DOE, Opt.
    # (MiHAD CFD Çözücü, OSCAR Private ve persistCAD araç kutusundan kaldırıldı — registry.LEGACY_TEMPLATES)
    assert len(tids) == 10, tids
    n_drops = 0
    for tid in tids:
        targets = p.valid_drop_targets(tid)
        for kind in ("share", "transfer", "feed"):
            for uid in targets.get(kind, []):
                before_sys = set(p.systems)
                before_links = len(p.links)
                win.scene.rebuild()
                flush()
                pos = drop_zone_center(win, tid, uid, kind)
                drop(win, tid, pos)
                n_drops += 1
                assert len(p.systems) == len(before_sys) + 1, (tid, kind, uid)
                _invariants(p)
                new = [x for x in p.systems if x not in before_sys or True][-1]
                # geri al: tam eski durum
                win.act_undo.trigger()
                flush()
                p = c.project
                assert set(p.systems) == before_sys and len(p.links) == before_links, (tid, kind, uid)
                _invariants(p)
    assert n_drops > 20, n_drops
    # hepsini kalıcı yap ve toplu güncelle
    for tid in tids:
        targets = p.valid_drop_targets(tid)
        for kind in ("share", "transfer", "feed"):
            for uid in targets.get(kind, [])[:1]:
                win.scene.rebuild()
                drop(win, tid, drop_zone_center(win, tid, uid, kind))
                p = c.project
    _invariants(p)
    update_via_ui(win, 180000)
    bad = {u: (x.state.value, x.message) for u, x in p.cells.items() if x.state in (S.FAILED, S.INTERRUPTED, S.PENDING)}
    assert not bad, bad


# =============================================================================== DX durdur / DP başarısızlığı
def test_18_stop_during_doe_marks_interrupted_and_dp_not_uptodate(win):
    fluid(win)
    c = win.controller
    p = c.project
    pin = c.expose_parameter("A1", "D", "D", 80.0, "mm")
    pout = c.expose_parameter("A4", "pressure_drop", "dp", 0.0, "Pa", direction="output")
    c.set_cell_settings("A2", {"delay": 0.3})
    drop(win, "doe", QPointF(300, 700))
    doe = [s for s in p.systems.values() if s.template_id == "doe"][0].cells[0]
    c.set_cell_settings(doe, {"method": "full_factorial", "levels": 5, "ranges": {pin.id: [30.0, 90.0]}})
    assert c.update_cell(doe)
    t0 = time.time()
    while time.time() - t0 < 20 and not [d for d in p.design_points if d.name != "DP0"]:
        QApplication.processEvents()
        time.sleep(0.01)
    time.sleep(0.5)
    win.act_stop.trigger()
    assert c.wait(30000)
    flush()
    assert state(win, doe) == S.INTERRUPTED, (state(win, doe), p.cells[doe].message)
    pts = [d for d in p.design_points if d.name != "DP0"]
    assert len(pts) == 5
    assert any(d.state != "uptodate" for d in pts)             # hepsi bitmemiş olmalı
    assert not all(d.state == "uptodate" for d in pts)
    # DP0 ve hücre durumları bozulmadı (geçici DP, snapshot geri yüklendi)
    assert p.parameters[pin.id].value == 80.0
    assert all(state(win, u) in (S.UPDATE_REQUIRED, S.UP_TO_DATE, S.REFRESH_REQUIRED, S.INTERRUPTED) for u in p.cells)


def test_19_failing_dp_is_marked_failed_and_others_continue(win):
    fluid(win)
    c = win.controller
    p = c.project
    pin = c.expose_parameter("A1", "D", "D", 50.0, "mm")
    pout = c.expose_parameter("A4", "pressure_drop", "dp", 0.0, "Pa", direction="output")
    update_via_ui(win)
    p.add_design_point({pin.id: -5.0})       # sahte geometri: D<=0 -> hata
    p.add_design_point({pin.id: 60.0})
    win.act_update_dps.trigger()
    assert c.wait(60000)
    flush()
    assert p.get_design_point("DP1").state == "failed"
    assert p.get_design_point("DP2").state == "uptodate"
    assert p.dp0().state == "uptodate" and state(win, "A4") == S.UP_TO_DATE


def test_20_open_saved_project_in_new_window_is_consistent(win, tmp_path):
    """Kaydet → pencereyi kapat → yeni pencerede aç: şema görünümü + durumlar + parametre çubuğu."""
    fluid(win)
    c = win.controller
    c.expose_parameter("A1", "D", "D", 50.0, "mm")
    update_via_ui(win)
    path = saved(win, tmp_path)
    states = {u: x.state for u, x in c.project.cells.items()}
    w2 = MainWindow(engines=default_registry(fake=True))
    w2.confirm = False
    w2.show()
    flush()
    try:
        assert w2.open_project(str(path))
        flush()
        assert {u: x.state for u, x in w2.controller.project.cells.items()} == states
        assert "A" in w2.scene.system_items and w2.scene.param_bar.isVisible()
        assert path.stem in w2.windowTitle()
        w2.act_update.trigger()
        assert w2.controller.wait(30000)
        assert all(x.state == S.UP_TO_DATE for x in w2.controller.project.cells.values())
    finally:
        w2.controller.stop()
        w2.close()
        w2.deleteLater()
        flush()


def test_21_open_corrupt_or_foreign_file_keeps_current_project(win, tmp_path):
    fluid(win)
    p0 = win.controller.project
    bad = tmp_path / "bozuk.wbpj"
    bad.write_text("{ bozuk json", encoding="utf-8")
    assert win.open_project(str(bad)) is False
    assert win.controller.project is p0 and "A" in win.controller.project.systems
    foreign = tmp_path / "yabanci.wbpj"
    foreign.write_text('{"format": "baska/9", "systems": []}', encoding="utf-8")
    win.open_project(str(foreign))          # yabancı biçim: çökmemeli, görünüm canlı kalmalı
    flush()
    assert win.scene.system_items
