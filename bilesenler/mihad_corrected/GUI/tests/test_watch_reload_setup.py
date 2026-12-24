"""A window left open across runs takes the set-up of the next run from disk.

Cold run watched with "droplets off" -> MiHAD Workbench rewrites the case as a spray run and starts it
again -> the same window must draw the parcels and must not write its old set-up over the running case.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from test_live_fields_window import QApplication, QSettings, fake_foam, write_box_mesh  # noqa: F401


@pytest.fixture
def window(tmp_path, monkeypatch, fake_foam):  # noqa: F811
    app = QApplication.instance() or QApplication([])
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path / "qs"))
    monkeypatch.setenv("FOAMSTUDIO_WINE", "0")
    from foamstudio.config import Settings
    from foamstudio.core.foamenv import FoamInstallation
    from foamstudio.core.model import CaseModel
    from foamstudio.ui.mainwindow import MainWindow
    case = tmp_path / "case"
    write_box_mesh(case, 3)
    cold = CaseModel(title="case")
    cold.live.droplets = False
    cold.save(case)
    w = MainWindow(Settings(), FoamInstallation.detect(fake_foam))
    w.live_monitor.timer.stop()
    w._job_scan.stop()
    w.open_case(case)
    monkeypatch.setattr(w.runner, "attach", lambda *a, **k: None)
    yield w
    w.live_monitor.stop()
    w._live_write_timer.stop()
    w.solver_running = False
    w.dirty = False
    w.close()
    w.deleteLater()
    app.processEvents()


def rewrite_as_spray(w):
    from foamstudio.core.model import CaseModel
    m = CaseModel.load(w.case_dir)
    m.live.droplets = True
    m.live.interval = 7
    m.run.iterations = 4321
    m.save(w.case_dir)


def write_parcels(w):
    import pyvista as pv
    d = w.case_dir / "postProcessing" / "liveDroplets"
    d.mkdir(parents=True)
    pv.PolyData([[0.1, 0.2, 0.3], [0.4, 0.5, 0.6]]).save(d / "sprayCloud_00000010.vtp")


def job():
    return SimpleNamespace(meta={}, watch={"phase": "prepare"}, owner={"app": "mihad"}, title="Solution",
                           job_id="j", state="running", cancel_requested=False, active=lambda: True)


def test_next_run_shows_droplets(window):
    w = window
    write_parcels(w)
    w._update_live_droplets()
    assert w.graphics._live_droplets is None            # cold run: droplets are off
    rewrite_as_spray(w)
    assert w._attach_job(job(), own=False)
    assert w.model.live.droplets and w.model.live.interval == 7 and w.model.run.iterations == 4321
    w._update_live_droplets()
    assert len(w.graphics._live_droplets) == 2


def test_case_written_after_the_job_was_found(window):
    w = window
    assert w._attach_job(job(), own=False)
    assert not w.model.live.droplets
    rewrite_as_spray(w)
    w._on_watch_changed({"phase": "solver", "solver": "simpleSprayFGMFOAM"})
    assert w.model.live.droplets


def test_unsaved_edits_are_kept(window):
    w = window
    w.model.run.iterations = 99
    w.dirty = True
    rewrite_as_spray(w)
    assert w._attach_job(job(), own=False)
    assert w.dirty and w.model.run.iterations == 99
    assert w.model.live.droplets and w.model.live.interval == 7


def test_live_field_settings_do_not_rewrite_solver_files(window):
    w = window
    assert w._attach_job(job(), own=False)
    live = w.model.live
    w._livefield_apply({"enabled": True, "interval": 5, "show": True, "droplets": True, "fields": ["U"],
                        "surfaces": live.surfaces or [{"name": "live_plane", "type": "plane",
                                                       "point": [0, 0, 0], "normal": [0, 0, 1]}],
                        "draw": {}})
    assert w.dirty and w.model.live.droplets
    assert not w._live_write_timer.isActive()
    w.set_dirty()                                       # solver settings still reach the running solver
    assert w._live_write_timer.isActive()
