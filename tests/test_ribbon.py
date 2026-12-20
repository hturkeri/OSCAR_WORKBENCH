"""Şerit (ribbon) menü: sayfalar, gruplar, düğmeler, daraltma ve simgeler."""
from __future__ import annotations

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QToolButton  # noqa: E402

from workbench.app import create_app  # noqa: E402
from workbench.engines import default_registry  # noqa: E402
from workbench.ui import icons, model  # noqa: E402
from workbench.ui.mainwindow import MainWindow  # noqa: E402

ICON_DIR = os.path.join(os.path.dirname(icons.__file__), "resources", "icons")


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


def test_pages_and_groups(win):
    rb = win.ribbon
    assert [p.title for p in rb.pages] == ["Proje", "Sistemler", "Görünüm", "Araçlar", "Yardım"]
    assert [g.title for g in rb.page("project").groups] == ["Dosya", "Güncelleme", "Düzen", "Şema", "Parametreler"]
    assert [g.title for g in rb.page("systems").groups] == [g for g, _ in model.toolbox_groups()]
    assert rb.set_current_page("view") and rb.current_page().name == "view"
    assert rb.stack.currentIndex() == 2
    assert not rb.set_current_page("yok")


def test_every_ribbon_button_has_icon_and_text(win):
    rb = win.ribbon
    buttons = [b for bs in rb.buttons.values() for b in bs]
    assert len(buttons) >= 40
    for b in buttons:
        assert not b.icon().isNull(), b.objectName()
        assert b.text().strip(), b.objectName()
        assert b.toolTip().strip(), b.objectName()
    # eski araç çubuğundaki eylemler şeritte durur (canlı MCP "toolbar" kapsamı bunu okur)
    names = {a.objectName() for a in win.toolbar.actions()}
    for n in ("actSave", "actUpdateProject", "actRefreshProject", "actUpdateAllDPs", "actStop", "actUndo",
              "actRedo", "actLayout", "actFit", "actParams", "actOptions", "actAbout"):
        assert n in names


def test_ribbon_label_is_independent_of_action_text(win):
    b = win.ribbon.button("actUpdateAllDPs")
    assert b.text() == "Tasarım\nNoktaları"
    assert win.act_update_dps.text() == "Tüm Tasarım Noktalarını Güncelle"
    win.act_update_dps.setEnabled(False)          # eylem değişince şerit yazısı korunur
    QApplication.processEvents()
    assert b.text() == "Tasarım\nNoktaları" and not b.isEnabled()
    win.act_update_dps.setEnabled(True)
    assert "F5" in win.ribbon.button("actUpdateProject").toolTip()


def test_systems_page_adds_system(win):
    win.ribbon.set_current_page("systems")
    QApplication.processEvents()
    b = win.ribbon.button("actAdd_fluid_flow_corrected")
    assert b is not None and b.isVisible()
    for gone in ("fluid_flow", "fluid_flow_private", "geometry", "oscar", "oscar_private"):
        assert win.ribbon.button(f"actAdd_{gone}") is None, gone      # araç kutusundan kaldırıldı
    QTest.mouseClick(b, Qt.LeftButton)
    p = win.controller.project
    assert [s.template_id for s in p.systems.values()] == ["fluid_flow_corrected"]
    win.ribbon.button("actAdd_mesh").click()
    assert len(p.systems) == 2
    win._busy(True)                                # güncelleme sürerken sistem eklenmez
    assert not b.isEnabled()
    win._busy(False)
    assert b.isEnabled()


def test_panel_toggle_buttons(win):
    b = win.ribbon.button(win.dock_toolbox.toggleViewAction().objectName() or "Araç Kutusu")
    assert b is not None and b.isCheckable() and b.isChecked()
    b.click()
    QApplication.processEvents()
    assert not win.dock_toolbox.isVisible()
    b.click()
    QApplication.processEvents()
    assert win.dock_toolbox.isVisible()


def test_collapse_and_peek(win):
    rb = win.ribbon
    assert not rb.is_collapsed() and rb.stack.isVisible()
    rb.act_collapse.trigger()
    assert rb.is_collapsed() and not rb.stack.isVisible()
    assert win._extra().get("ribbon_collapsed") is True
    assert rb.act_collapse.text() == "Şeridi Genişlet"
    # daraltılmışken sekmeye tık: sayfa geçici açılır; bir düğmeye basınca kapanır
    QTest.mouseClick(rb.tabbar, Qt.LeftButton, pos=rb.tabbar.tabRect(1).center())
    assert rb.stack.isVisible() and rb.stack.currentIndex() == 1 and rb.is_collapsed()
    rb.button("actAdd_geometry_mitcad").click()
    assert not rb.stack.isVisible()
    assert len(win.controller.project.systems) == 1
    # şeridin dışına tık da kapatır
    QTest.mouseClick(rb.tabbar, Qt.LeftButton, pos=rb.tabbar.tabRect(0).center())
    assert rb.stack.isVisible()
    QTest.mouseClick(win.view.viewport(), Qt.LeftButton, pos=QPoint(5, 5))
    assert not rb.stack.isVisible()
    # sekmeye çift tık genişletir
    QTest.mouseDClick(rb.tabbar, Qt.LeftButton, pos=rb.tabbar.tabRect(0).center())
    assert not rb.is_collapsed() and rb.stack.isVisible()
    assert win._extra().get("ribbon_collapsed") is False


def test_menu_buttons(win):
    b_open = win.ribbon.button("actOpen")
    assert b_open.menu() is win.recent_menu and b_open.popupMode() == QToolButton.MenuButtonPopup
    b_units = win.ribbon.button("actUnitsMenu")
    assert b_units.menu() is win.units_menu and b_units.popupMode() == QToolButton.InstantPopup


def test_icon_pack_has_ribbon_icons_in_both_themes():
    from PySide6.QtSvg import QSvgRenderer
    names = set(icons.ACTION_PACK_ICONS.values()) | set(icons.RIBBON_CELL_PACK_ICONS.values())
    for theme in ("light", "dark"):
        for n in sorted(names):
            path = os.path.join(ICON_DIR, theme, f"{n}.svg")
            assert os.path.isfile(path), path
            assert QSvgRenderer(path).isValid(), path


def test_icon_generator_matches_files():
    import importlib.util
    spec = importlib.util.spec_from_file_location("serit_uret", os.path.join(ICON_DIR, "serit_simgeleri_uret.py"))
    gen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gen)
    for theme, (ink, hi) in gen.THEMES.items():
        for name, (a, b) in gen.ICONS.items():
            with open(os.path.join(ICON_DIR, theme, f"{name}.svg"), encoding="utf-8") as f:
                assert f.read() == gen.svg(a, b, ink, hi), f"{theme}/{name}: üreteci yeniden çalıştırın"
