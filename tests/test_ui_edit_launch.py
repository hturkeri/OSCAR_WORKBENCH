"""Hücreye çift tık -> ilgili yazılım: üst hücreler önce güncellenir, sonra engine.edit çağrılır;
motorların komutları (persistCAD, polyMesher, FoamStudio, sistem uygulaması)."""
from __future__ import annotations

import os
import threading
from pathlib import Path
from types import SimpleNamespace as NS

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from workbench.app import create_app  # noqa: E402
from workbench.core.registry import CellType  # noqa: E402
from workbench.engines import base, default_registry  # noqa: E402
from workbench.ui.mainwindow import MainWindow  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return create_app([])


@pytest.fixture
def win(app, tmp_path, monkeypatch):
    monkeypatch.setenv("MTAGWB_SETTINGS", str(tmp_path / "settings.json"))
    w = MainWindow(engines=default_registry(fake=True))
    w.confirm = False
    w.show()
    QApplication.processEvents()
    yield w
    w.controller.stop()
    w.controller.wait(10000)
    w.close()
    w.deleteLater()
    QApplication.processEvents()


def test_double_click_updates_upstream_then_opens(win, monkeypatch):
    c = win.controller
    s = c.add_system("fluid_flow", (40, 40))
    c.set_cell_settings(s.cells[0], {"pcad": "boru.pcad"})
    mesh = s.cells[1]
    opened = []
    eng = c.engine_for(c.project.cells[mesh])
    monkeypatch.setattr(eng, "edit", lambda ctx: opened.append(ctx.cell.uid) or None, raising=False)
    win.activate_cell(mesh)
    assert c.wait(20000)
    QApplication.processEvents()
    assert str(c.project.cells[s.cells[0]].state).endswith("uptodate")   # geometri önce güncellendi
    assert opened == [mesh]


def test_edit_error_is_reported(win, monkeypatch):
    c = win.controller
    s = c.add_system("geometry", (40, 40))
    c.set_cell_settings(s.cells[0], {"pcad": "x.pcad"})
    eng = c.engine_for(c.project.cells[s.cells[0]])

    def boom(ctx):
        raise base.EngineError("persistcad.exe bulunamadı")
    monkeypatch.setattr(eng, "edit", boom, raising=False)
    got = []
    c.editError.connect(lambda u, m: got.append((u, m)))
    win.activate_cell(s.cells[0])
    QApplication.processEvents()
    assert got and "persistcad.exe" in got[0][1]


# --------------------------------------------------------------------------- motor komutları
def _ctx(tmp_path, settings, cell_type, settings_cell=None, inputs=(), outputs=None):
    cell = NS(uid="A1", type=cell_type, settings=settings_cell or {}, outputs=outputs or {}, cid="x:0")
    wd = tmp_path / "wd"
    wd.mkdir(exist_ok=True)
    return NS(cell=cell, inputs=list(inputs), workdir=wd, settings=settings, params={}, log=lambda s: None,
              cancel=threading.Event(), project=None)


def test_geometry_from_scdoc_opens_system_app(tmp_path, monkeypatch):
    from workbench.engines import geometry_persistcad as g
    scdoc = tmp_path / "swirler.scdoc"
    scdoc.write_bytes(b"PK")
    up = NS(type=CellType.EXTERNAL_DATA, settings={"path": str(scdoc)}, outputs={"step": "x.step"})
    seen = []
    monkeypatch.setattr(g, "open_with_system", lambda p: seen.append(p))
    ctx = _ctx(tmp_path, {"persistcad_dir": str(tmp_path)}, CellType.GEOMETRY, inputs=[up])
    assert g.PersistCadEngine().edit(ctx) is None
    assert seen == [str(scdoc)]


def test_persistcad_env_adds_msys(tmp_path, monkeypatch):
    from workbench.engines import geometry_persistcad as g
    (tmp_path / "msys64" / "clang64" / "bin").mkdir(parents=True)
    ctx = _ctx(tmp_path, {"persistcad_dir": str(tmp_path), "msys_dir": str(tmp_path / "msys64")}, CellType.GEOMETRY)
    env = g.PersistCadEngine()._env(ctx)
    assert str(tmp_path / "msys64" / "clang64" / "bin") in env["PATH"].split(os.pathsep)


def test_external_data_opens_file(tmp_path, monkeypatch):
    from workbench.engines import external_data as ed
    f = tmp_path / "a.step"
    f.write_text("x")
    seen = []
    monkeypatch.setattr(ed, "open_with_system", lambda p: seen.append(p))
    ctx = _ctx(tmp_path, {}, CellType.EXTERNAL_DATA, settings_cell={"path": str(f)})
    assert ed.ExternalDataEngine().edit(ctx) is None and seen == [str(f)]


def test_foamstudio_command_prefers_oscar_env(tmp_path, monkeypatch):
    from workbench.engines import oscar_common as oc
    solver = tmp_path / "solver"
    (solver / "GUI").mkdir(parents=True)
    (solver / "GUI" / "run_foamstudio.py").write_text("")
    env_py = solver / "build" / "oscar-setup-env" / "bin" / "python"
    env_py.parent.mkdir(parents=True)
    env_py.write_text("")
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    cmd = oc.foamstudio_command({"solver_dir": str(solver), "solver_python": ""}, tmp_path / "case")
    assert cmd[0] == str(env_py) and cmd[1].endswith("run_foamstudio.py") and cmd[-1] == "--no-launcher"


def test_foamstudio_command_clear_error(tmp_path, monkeypatch):
    from workbench.engines import oscar_common as oc
    solver = tmp_path / "solver"
    (solver / "GUI").mkdir(parents=True)
    (solver / "GUI" / "run_foamstudio.py").write_text("")
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    monkeypatch.setattr("importlib.util.find_spec", lambda m: None)
    with pytest.raises(base.EngineError, match="FoamStudio için Python"):
        oc.foamstudio_command({"solver_dir": str(solver), "solver_python": ""}, tmp_path / "case")


def test_solution_edit_opens_case(tmp_path, monkeypatch):
    from workbench.engines import solution_oscar as so
    case = tmp_path / "case"
    case.mkdir()
    up = NS(type=CellType.SETUP, outputs={"case_dir": str(case)}, settings={})
    launched = []
    monkeypatch.setattr(so, "foamstudio_command", lambda s, c: ["fs", str(c)])
    monkeypatch.setattr(so, "launch_gui", lambda cmd, env=None, cwd=None: launched.append(cmd))
    ctx = _ctx(tmp_path, {"solver_dir": str(tmp_path)}, CellType.SOLUTION, inputs=[up])
    assert so.OscarSolutionEngine().edit(ctx) is None and launched == [["fs", str(case)]]
