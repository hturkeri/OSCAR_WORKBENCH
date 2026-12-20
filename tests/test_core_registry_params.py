import json
import math

import pytest
from core_support import *  # noqa: F401,F403

from workbench.core.params import ExpressionError, dp_dirname, expression_refs, safe_eval
from workbench.core.registry import (CONNECTION_RULES, DEFAULT_ENGINE_IDS, LEGACY_TEMPLATES, TEMPLATES, TOOLBOX, CellType,
                                     can_flow, multi_input)
from workbench.core.settings import WorkbenchSettings, default_config_path


def test_templates_and_toolbox():
    ids = [t for _, ts in TOOLBOX for t in ts]
    assert ids == ["fluid_flow_corrected", "geometry_mitcad", "mesh", "mihad_corrected",
                   "results", "external_data", "requirements", "swirler_designer", "doe", "direct_opt"]
    # araç kutusundan kaldırılanlar eski projeler için kayıtlı kalır
    assert set(LEGACY_TEMPLATES) == {"fluid_flow", "fluid_flow_private", "geometry", "oscar", "oscar_private"}
    assert set(LEGACY_TEMPLATES) <= set(TEMPLATES) and not set(LEGACY_TEMPLATES) & set(ids)
    assert set(ids) | set(LEGACY_TEMPLATES) == set(TEMPLATES)
    assert (TEMPLATES["mihad_corrected"].title, TEMPLATES["fluid_flow_corrected"].title) == ("MiHAD", "Akış Analizi (MiHAD)")
    for tid in ("fluid_flow_corrected", "mesh", "geometry_mitcad"):      # yeni sistemlerde CAD MitCad
        assert TEMPLATES[tid].engine_ids[CellType.GEOMETRY] == "mitcad", tid
    assert TEMPLATES["geometry"].engine_ids[CellType.GEOMETRY] == "persistcad"
    ff = TEMPLATES["fluid_flow"]
    assert ff.cells == [CellType.GEOMETRY, CellType.MESH, CellType.SETUP, CellType.SOLUTION, CellType.RESULTS]
    assert ff.engine_ids[CellType.MESH] == "polymesher"
    assert DEFAULT_ENGINE_IDS[CellType.OPTIMIZATION] == "direct_opt"
    assert TEMPLATES["doe"].is_dx and not ff.is_dx


def test_rules():
    assert can_flow(CellType.GEOMETRY, CellType.MESH)
    assert not can_flow(CellType.MESH, CellType.GEOMETRY)
    assert CONNECTION_RULES[CellType.EXTERNAL_DATA] == {CellType.GEOMETRY, CellType.MESH, CellType.SETUP}
    assert multi_input(CellType.RESULTS) and multi_input(CellType.SETUP) and not multi_input(CellType.MESH)


def test_safe_eval():
    assert safe_eval("P1*2+P2", {"P1": 3, "P2": 1}) == 7
    assert math.isclose(safe_eval("sqrt(P1)**2 + sin(0) + pi*0", {"P1": 4.0}), 4.0)
    assert expression_refs("P1 + P12*cos(P3)") == {"P1", "P12", "P3"}
    for bad in ["__import__('os')", "P1.real", "x+1", "[1,2]", "'a'", "P1 if P2 else 3", "lambda: 1"]:
        with pytest.raises(ExpressionError):
            safe_eval(bad, {"P1": 1, "P2": 1})
    with pytest.raises(ExpressionError):
        safe_eval("P1/0", {"P1": 1})
    with pytest.raises(ExpressionError):
        safe_eval("P9", {})


def test_dp_dirname():
    assert dp_dirname("DP0") == "dp0" and dp_dirname("dp12") == "dp12" and dp_dirname("opt3") == "dp_opt3"


def test_settings_roundtrip(tmp_path, monkeypatch):
    from workbench.core.settings import default_tool_dir
    s = WorkbenchSettings()
    assert s.persistcad_dir == default_tool_dir("persistcad_dir")   # gömülü bilesenler/persistcad ya da eski konum
    assert s.mesher_dir == default_tool_dir("mesher_dir")
    s.nprocs = 8
    s.keep_dp_files = False
    f = s.save(tmp_path / "s.json")
    assert json.loads(f.read_text())["nprocs"] == 8
    s2 = WorkbenchSettings.load(f)
    assert s2.nprocs == 8 and s2.keep_dp_files is False
    assert WorkbenchSettings.load(tmp_path / "yok.json") == WorkbenchSettings()
    monkeypatch.delenv("MTAGWB_SETTINGS", raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    assert default_config_path() == tmp_path / "cfg" / "MTAGWorkbench" / "settings.json"


def test_parameters_and_derived(prj):
    a = prj.add_system("geometry")
    p1 = prj.expose_parameter("A1", "D_out", "D_out", 10.0, "mm")
    p2 = prj.expose_parameter("A1", "L", "L", 2.0)
    assert (p1.id, p2.id) == ("P1", "P2")
    assert prj.expose_parameter("A1", "D_out", "D_out", 10.0) is p1
    d = prj.add_derived_parameter("area", "P1*P2 + 1")
    assert d.value == 21.0 and prj.dp0().values[d.id] == 21.0
    prj.set_parameter("P1", 5)
    assert d.value == 11.0
    with pytest.raises(ExpressionError):
        prj.add_derived_parameter("bad", "P99*2")
    d2 = prj.add_derived_parameter("twice", f"{d.id}*2")
    assert d2.value == 22.0
    with pytest.raises(ExpressionError):   # döngü
        prj.set_parameter_expression(d.id, f"{d2.id}+1")
    with pytest.raises(ValueError):
        prj.set_parameter(d.id, 3)
    # param bağlantısı (#7)
    pl = [l for l in prj.links.values() if l.kind == "param"]
    assert len(pl) == 1 and pl[0].src == "A1" and pl[0].dst == "PARAMS"
    prj.unexpose_parameter("P2")
    assert "P2" not in prj.dp0().values and d.value is None
    prj.unexpose_parameter("P1")
    assert not [l for l in prj.links.values() if l.kind == "param"]
    # P-id yeniden kullanılmaz
    assert prj.expose_parameter("A1", "k", "k", 1).id == "P5"
    assert a.id == "A"


def test_design_point_table(prj):
    prj.add_system("geometry")
    prj.expose_parameter("A1", "x", "x", 1.0)
    prj.expose_parameter("A1", "y", "y", 0.0, direction="output")
    dp1 = prj.add_design_point({"P1": 3.0})
    assert dp1.name == "DP1" and dp1.values == {"P1": 3.0, "P2": None}
    dp2 = prj.duplicate_design_point("DP1")
    assert dp2.name == "DP2" and dp2.values["P1"] == 3.0
    prj.set_dp_value("DP2", "P1", 4)
    assert dp2.values["P1"] == 4.0
    with pytest.raises(ValueError):
        prj.set_dp_value("DP2", "P2", 4)
    prj.set_dp_value("DP0", "P1", 7)            # DP0 = geçerli değer
    assert prj.parameters["P1"].value == 7.0
    prj.set_dp_retain("DP1", True)
    assert dp1.retain
    with pytest.raises(ValueError):
        prj.remove_design_point("DP0")
    prj.remove_design_point("DP1")
    assert [d.name for d in prj.design_points] == ["DP0", "DP2"]
    prj.set_current_design_point("DP2")
    assert prj.parameters["P1"].value == 4.0
