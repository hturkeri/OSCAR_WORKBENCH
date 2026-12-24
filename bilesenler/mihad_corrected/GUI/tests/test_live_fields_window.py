"""Live field end to end inside the real main window: dialog -> request to the solver channel -> live contours.

The solver side is `LiveWriter` (same memory layout as the oscarLiveFields function object); OpenFOAM is the fake
installation of mcp_servers/oscar/tests.
"""
from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_API", "pyside6")
GUI = Path(__file__).resolve().parents[1]
REPO = GUI.parents[2]
sys.path.insert(0, str(GUI))
pytest.importorskip("PySide6")
pytest.importorskip("pyvista")
pytest.importorskip("pyvistaqt")
from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

_spec = importlib.util.spec_from_file_location("_oscar_mcp_conftest_live", REPO / "mcp_servers" / "oscar" / "tests" /
                                               "conftest.py")
_cf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_cf)
sys.path.insert(0, str(GUI))       # that conftest puts the retired bilesenler/oscar/GUI first
write_box_mesh = _cf.write_box_mesh
fake_foam = _cf.fake_foam          # pytest fixture (fake OpenFOAM root)


def test_dialog_request_and_live_contours(tmp_path, monkeypatch, fake_foam):
    app = QApplication.instance() or QApplication([])
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path / "qs"))
    monkeypatch.setenv("FOAMSTUDIO_WINE", "0")
    from foamstudio.config import Settings
    from foamstudio.core import live_fields as lf
    from foamstudio.core.foamenv import FoamInstallation
    from foamstudio.ui.mainwindow import MainWindow
    inst = FoamInstallation.detect(fake_foam)
    w = MainWindow(Settings(), inst)
    w.live_monitor.timer.stop()                       # the test drives the polling itself
    try:
        assert not w.writer().live_lib                # fake installation has no liboscarLive
        lib = inst.bin_dir / ("liboscarLive.dll" if inst.windows_binaries else "liboscarLive.so")
        lib.write_bytes(b"")
        assert w.writer().live_lib
        case = tmp_path / "case"
        write_box_mesh(case, 3)
        w.open_case(case)
        app.processEvents()
        assert w._livefield_token() == w.model.live.token

        writer = lf.LiveWriter(w.model.live.token, ranks=1, run_id=os.getpid())
        try:
            w.live_field_setup()
            dialog = w._result_dialogs["live"]
            dialog.point.setValue([0.5, 0.5, 0.5])
            dialog.interval.setValue(20)
            w.live_monitor.tick()                     # attach: the solver channel is there
            assert "Solver running" in dialog.status_label.text()
            dialog.btns["Display"].click()
            # model updated for the next case write, and the running solver got the request
            assert w.model.live.interval == 20 and w.model.live.surfaces[0]["point"] == [0.5, 0.5, 0.5]
            assert w.dirty
            text = writer.take_request()
            assert "interval 20;" in text and "live_plane { type plane; point (0.5 0.5 0.5);" in text
            fo = w.writer().function_objects()["oscarLive"]
            assert fo["interval"] == 20 and "live_plane" in fo["surfaces"]

            points = np.array([[0, 0, 0.5], [1, 0, 0.5], [1, 1, 0.5], [0, 1, 0.5]], np.float32)
            surface = lf.LiveSurface("live_plane", points, np.array([4, 0, 1, 2, 3], np.int32), 1,
                                     {"U": np.array([[3.0, 4.0, 0.0]], np.float32)})
            writer.set_geometry([[surface]])
            writer.publish(20, 20.0)
            w.live_monitor.tick()
            assert w.graphics.live_active and w.gtabs.currentWidget() is w.graphics
            assert w.graphics._live_items[("U", "live_plane")][0].cell_data["_live"].tolist() == [5.0]
            surface.fields["U"] = np.array([[0.0, 0.0, 2.0]], np.float32)
            writer.publish(40, 40.0)
            w.live_monitor.tick()
            assert w.graphics._live_items[("U", "live_plane")][0].cell_data["_live"].tolist() == [2.0]
            # the user draws something else: live frames no longer take over the window
            w.graphics.show_mesh()
            writer.publish(60, 60.0)
            w.live_monitor.tick()
            assert not w.graphics.live_active
        finally:
            writer.close()
    finally:
        w.live_monitor.stop()
        for dialog in list(getattr(w, "_result_dialogs", {}).values()):
            dialog.reject()                           # leave no open dialog behind for other GUI tests
        w.dirty = False
        w.close()
        w.deleteLater()
        app.processEvents()


def test_normalized_progress_variable_live(tmp_path, monkeypatch):
    """FGM case: cNorm can be ticked, is requested by its field name and drawn on the fixed 0-1 scale."""
    app = QApplication.instance() or QApplication([])
    from types import SimpleNamespace
    from PySide6.QtCore import Qt
    from foamstudio.core import live_fields as lf
    from foamstudio.ui.graphics import GraphicsView
    from foamstudio.ui.live_view import LiveFieldDialog
    live = SimpleNamespace(enabled=True, interval=10, show=True, fields=["U", "C"], surfaces=[], display="")
    dlg = LiveFieldDialog(live, ["U", "p", "T"], [])
    assert "cNorm" not in [dlg.fields.item(i).data(Qt.UserRole) for i in range(dlg.fields.count())]   # no FGM
    dlg.close()
    dlg = LiveFieldDialog(live, ["U", "p", "T", "Zmean", "Zvar", "C", "ha"], [])
    view = GraphicsView()
    try:
        item = next(dlg.fields.item(i) for i in range(dlg.fields.count())
                    if dlg.fields.item(i).data(Qt.UserRole) == "cNorm")
        assert item.checkState() == Qt.Unchecked and "normalized progress variable" in item.text()
        item.setCheckState(Qt.Checked)
        assert set(dlg.params()["fields"]) == {"U", "C", "cNorm"}
        assert dlg.quantity.findData("cNorm") >= 0

        points = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]], np.float32)
        surface = lf.LiveSurface("live_plane", points, np.array([4, 0, 1, 2, 3], np.int32), 1,
                                 {"C": np.array([0.05], np.float32), "cNorm": np.array([0.4], np.float32)})
        frame = lf.LiveFrame(10, 10.0, 1, {"live_plane": surface})
        for key, item_key in (("cNorm", "live_plane"), (lf.LIVE_ALL, ("cNorm", "live_plane"))):
            assert view.show_live(frame, key=key)
            assert tuple(view._live_items[item_key][2].mapper.scalar_range) == (0.0, 1.0)
        assert view._live_items[("C", "live_plane")][2].mapper.scalar_range[0] == pytest.approx(0.05)
    finally:
        dlg.close()
        view.plotter.close()
        view.deleteLater()
        app.processEvents()
