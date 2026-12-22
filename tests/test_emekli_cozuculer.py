"""Etkin tek CFD çözücüsü MiHAD Corrected: diğer çözücüler (MiHAD CFD / OSCAR, OSCAR Private) emekli.

Emekli = yeni işte sunulmaz ve MCP'den eklenemez; eski projeler açılır, düzenlenir, güncellenir.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from core_support import prj  # noqa: E402,F401
from workbench.core import registry as R  # noqa: E402
from workbench.core import remote_ops as ro  # noqa: E402
from workbench.core.project import Project  # noqa: E402
from workbench.core.registry import CellType as C  # noqa: E402
from workbench.core.states import CellState  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def fake_reg():
    from workbench.engines import default_registry
    return default_registry(fake=True)


def _project(reg):
    p = Project()
    p.engines = reg
    return p


def _load(path, reg):
    p = Project.load(path)
    p.engines = reg
    return p


def test_only_corrected_is_offered():
    offered = {t.id for t in R.toolbox_templates()}
    assert not offered & set(R.RETIRED_SOLVER_TEMPLATES)
    assert set(R.RETIRED_SOLVER_TEMPLATES) <= set(R.LEGACY_TEMPLATES) and set(R.RETIRED_SOLVER_TEMPLATES.values()) <= offered
    for t in R.toolbox_templates():                 # sunulan hiçbir hücre emekli motor kullanmaz (Sonuçlar dahil)
        assert not [e for e in t.engine_ids.values() if R.is_retired_engine(e)], t.id
    for tid in R.RETIRED_SOLVER_TEMPLATES:
        t = R.TEMPLATES[tid]
        assert t.retired and R.is_retired_engine(t.engine_ids[C.SOLUTION])


@pytest.mark.parametrize("tid", sorted(R.RETIRED_SOLVER_TEMPLATES))
def test_remote_add_is_refused_with_replacement(prj, tid):
    ctx = ro.OpContext(engines=None, settings=None)
    for action, args in (("add_system", {"template_id": tid}),
                         ("replace_cell_source", {"cell": "A1", "template_id": tid})):
        if action == "replace_cell_source":
            ro.execute(prj, "add_system", {"template_id": "mesh"}, ctx=ctx)
        n = len(prj.systems)
        with pytest.raises(ro.RemoteOpError) as ei:
            ro.execute(prj, action, args, ctx=ctx)
        assert ei.value.code == "rule" and R.RETIRED_SOLVER_TEMPLATES[tid] in ei.value.message_tr
        assert len(prj.systems) == n


def test_list_templates_marks_retired():
    info = {t["id"]: t for g in ro.list_templates()["groups"] for t in g["templates"]}
    assert info["oscar"]["retired"] and info["oscar"]["replaced_by"] == "mihad_corrected"
    assert not info["mihad_corrected"]["retired"] and not info["geometry"]["retired"]


def test_old_projects_open_update_and_duplicate(tmp_path, fake_reg):
    """Emekli çözücülerle kaydedilmiş proje: motorlar aynen kalır, güncellenir, çoğaltılır."""
    from workbench.core.update import Updater
    p = _project(fake_reg)
    p.add_system("fluid_flow")
    p.add_system("fluid_flow_private", pos=(300, 0))
    p.set_cell_settings("A1", {"pcad": "a.pcad"})
    p.set_cell_settings("B1", {"pcad": "a.pcad"})
    p.save(tmp_path / "eski.wbpj")
    q = _load(tmp_path / "eski.wbpj", fake_reg)
    assert [c.engine_id for c in q.system_cells("A")][2:] == ["oscar_setup", "oscar_solution", "oscar_results"]
    assert [c.engine_id for c in q.system_cells("B")][2:] == ["oscar_private_" + x for x in ("setup", "solution", "results")]
    assert Updater(q, engines=fake_reg).update_project()
    assert {c.state for c in q.cells.values()} == {CellState.UP_TO_DATE}
    assert q.duplicate_system("A").template_id == "fluid_flow"


@pytest.mark.parametrize("name", ["boru/boru_ornek", "boru/proje", "catal/catal", "swirler/swirler_ornek"])
def test_shipped_old_projects_still_load(tmp_path, name):
    import shutil
    from workbench.engines import default_registry
    f = tmp_path / "p.wbpj"
    shutil.copyfile(ROOT / "ornekler" / (name + ".wbpj"), f)
    reg = default_registry()
    p = _load(f, reg)
    solver_cells = [c for c in p.cells.values() if c.type in (C.SETUP, C.SOLUTION, C.RESULTS)]
    assert solver_cells and all(R.is_retired_engine(c.engine_id) and reg.get(c.engine_id) for c in solver_cells)


def test_demo_mode_updates_corrected_without_binaries(tmp_path, fake_reg, monkeypatch):
    """Sahte motor kipi (run_windows_demo.bat) MiHAD Corrected ikilileri olmadan da çalışır."""
    import workbench.core.settings as wset
    from workbench.core.update import Updater
    from workbench.engines.base import EngineContext, EngineError
    monkeypatch.setattr(wset, "bundled_dir", lambda name: tmp_path / "yok" / name)
    p = _project(fake_reg)
    p.add_system("fluid_flow_corrected")
    p.set_cell_settings("A1", {"mitcad": "a.mitcad"})
    p.save(tmp_path / "demo.wbpj")
    assert Updater(p, engines=fake_reg).update_project()
    with pytest.raises(EngineError):                # gerçek motorda eksik çözücü hâlâ açık hata verir
        EngineContext(project=p, cell=p.get_cell("A4"), workdir=tmp_path, inputs=[], params={}, log=print,
                      cancel=None, settings=None)


def test_case_opens_in_its_own_solver(tmp_path, monkeypatch, fake_reg):
    """DX "Vakayı Aç" / ağ vakası: emekli hücrenin vakası MiHAD CFD'de, gerisi MiHAD Corrected'da açılır."""
    from workbench.core.settings import WorkbenchSettings, active_solver_dir
    from workbench.ui.controller import ProjectController
    c = ProjectController.__new__(ProjectController)
    p = _project(fake_reg)
    p.add_system("oscar")
    p.add_system("mihad_corrected", pos=(300, 0))
    st = WorkbenchSettings()
    monkeypatch.setattr(ProjectController, "project", p, raising=False)
    monkeypatch.setattr(ProjectController, "settings", st, raising=False)
    old, new = (p.get_cell(u).dirname for u in ("A2", "B2"))
    assert c._case_settings(tmp_path / "x_files" / "dp1" / old / "case") is st
    for case in (tmp_path / "x_files" / "dp1" / new / "case", tmp_path / "ag" / "foamCase"):
        s = c._case_settings(case)
        assert s.solver_dir == str(active_solver_dir()) and s is not st
    assert Path(st.solver_dir).name == "oscar"      # kullanıcının ayarı değişmedi


def test_unshared_old_results_keeps_its_solver(fake_reg):
    p = _project(fake_reg)
    p.add_system("fluid_flow")
    p.add_system("results", pos=(300, 0))
    p.connect("A5", "B1", "share")
    p.delete_link(next(l.id for l in p.links.values() if l.kind == "share"))
    assert p.system_cells("B")[0].engine_id == "oscar_results"
    assert p.system_cells(p.add_system("results", pos=(600, 0)))[0].engine_id == "oscar_corrected_results"


def test_schematic_header_marks_retired():
    from workbench.ui import model
    assert model.system_header("oscar") == "Emekli · MiHAD CFD Çözücü"
    assert model.system_header("mihad_corrected") == "MiHAD"
