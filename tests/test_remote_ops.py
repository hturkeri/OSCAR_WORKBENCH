"""remote_ops (MCP uzaktan işlem katmanı) testleri — Qt'siz (MIMARI_PLAN §8 A)."""
import json
import subprocess
import sys
import threading

import pytest
from core_support import *  # noqa: F401,F403
from core_support import ROOT

from workbench.core import remote_ops as ro
from workbench.core.registry import CellType
from workbench.core.remote_ops import OpContext, RemoteOpError
from workbench.core.states import CellState


# --------------------------------------------------------------------------- yardımcılar

@pytest.fixture
def ctx(prj, reg):
    prj.engines = reg
    return OpContext(engines=reg, settings=WorkbenchSettings())


def ex(prj, ctx, action, **args):
    return ro.execute(prj, action, args, ctx=ctx)


def res(prj, ctx, action, **args):
    return ex(prj, ctx, action, **args)["result"]


def err(prj, ctx, action, code, **args):
    with pytest.raises(RemoteOpError) as ei:
        ro.execute(prj, action, args, ctx=ctx)
    assert ei.value.code == code, (ei.value.code, ei.value.message_tr)
    assert ei.value.code in ro.ERROR_CODES
    return ei.value


@pytest.fixture
def ff(prj, ctx):
    """A = Akış Analizi (A1 geometri pcad ile karşılanmış)."""
    res(prj, ctx, "add_system", template_id="fluid_flow_corrected", **{"as": "ff"})
    res(prj, ctx, "set_cell_settings", cell="A1", settings={"pcad": "g.pcad"})
    return prj


# --------------------------------------------------------------------------- başvurular

def test_resolve_references(ff, ctx):
    p = ff
    res(p, ctx, "add_system", template_id="fluid_flow_corrected", share_from="A2", **{"as": "sh"})
    a2 = p.get_cell("A2")
    assert ro.resolve_cell(p, "A2") is a2
    assert ro.resolve_cell(p, "a2") is a2
    assert ro.resolve_cell(p, a2.cid) is a2
    assert ro.resolve_cell(p, "A:mesh") is a2
    assert ro.resolve_cell(p, "a#2") is a2
    al = dict(ctx.aliases)
    assert ro.resolve_cell(p, "$ff:mesh", al) is a2
    assert ro.resolve_cell(p, "$sh:mesh", al) is a2          # paylaşılan hücre (B'de görünür, sahibi A)
    assert ro.resolve_cell(p, "B:geometry", al).uid == "A1"
    assert ro.resolve_cell(p, "$sh#3", al).uid == "B3"
    s = p.systems["B"]
    assert ro.resolve_system(p, "b") is s and ro.resolve_system(p, s.sid) is s and ro.resolve_system(p, "$sh", al) is s
    for ref in ("Z9", "A:solution_x", "Q:mesh", "A#9", "$yok", "deadbeef:3"):
        with pytest.raises(RemoteOpError) as ei:
            ro.resolve_cell(p, ref, al)
        assert ei.value.code in ("not_found", "invalid")
    with pytest.raises(RemoteOpError) as ei:
        ro.resolve_cell(p, "A:bilinmez")
    assert ei.value.code == "invalid"
    with pytest.raises(RemoteOpError) as ei:
        ro.resolve_cell(p, "Z9")
    assert ei.value.code == "not_found"
    # belirsiz: aynı sistemde iki geometri hücresi
    sysA = p.systems["A"]
    extra = p._new_cell(sysA, 0, CellType.GEOMETRY, "persistcad")
    sysA.cell_ids.insert(1, extra.cid)
    p._reindex()
    with pytest.raises(RemoteOpError) as ei:
        ro.resolve_cell(p, "A:geometry")
    assert ei.value.code == "conflict" and len(ei.value.details["candidates"]) == 2


# --------------------------------------------------------------------------- yapı eylemleri

def test_add_system_variants(ff, ctx):
    p = ff
    r = res(p, ctx, "add_system", template_id="mesh", share_from="A1", title="Paylaşan")
    assert r["system"]["title"] == "Paylaşan" and r["links_added"][0]["kind"] == "share"
    assert r["system"]["cells"][0]["owned"] is False
    r = res(p, ctx, "add_system", template_id="mihad_corrected", transfer_from="A2")
    assert [l["kind"] for l in r["links_added"]] == ["transfer"]
    r = res(p, ctx, "add_system", template_id="swirler_designer", feed_to="A1", title="Swirler", **{"as": "sw"})
    assert r["system"]["title"] == "Swirler"
    assert any(l["kind"] == "transfer" and l["dst"] == "A1" for l in r["links_added"])
    r = res(p, ctx, "add_system", template_id="requirements", feed_to="$sw:swirler_design")
    assert r["links_added"] and r["links_added"][0]["src"].startswith(r["system"]["letter"])
    # konum verilmeyince çakışma yok
    rects = [(s.pos[0], s.pos[1], ro.system_height(p, s)) for s in p.systems.values()]
    for i, a in enumerate(rects):
        for b in rects[i + 1:]:
            overlap = a[0] < b[0] + 196 and b[0] < a[0] + 196 and a[1] < b[1] + b[2] and b[1] < a[1] + a[2]
            assert not overlap, (a, b)
    err(p, ctx, "add_system", "not_found", template_id="yok")
    err(p, ctx, "add_system", "invalid", template_id="mesh", share_from="A1", transfer_from="A1")
    err(p, ctx, "add_system", "invalid", template_id="mesh", bilinmeyen=1)
    err(p, ctx, "add_system", "invalid", template_id="mesh", pos=[1])
    err(p, ctx, "add_system", "rule", template_id="results", transfer_from="A1")


def test_connect_auto_kinds(prj, ctx):
    p = prj
    for t in ("geometry", "geometry", "results", "results", "doe"):
        res(p, ctx, "add_system", template_id=t)
    assert ro.auto_kind_order(p, "A1", "B1") == ["share", "transfer"]
    assert ro.auto_kind_order(p, "C1", "D1") == ["transfer", "share"]
    assert ro.auto_kind_order(p, "PARAMS", "E1") == ["dx"]
    assert ro.auto_kind_order(p, "A1", "C1") == ["transfer"]
    assert res(p, ctx, "connect", src="A1", dst="B1")["kind"] == "share"
    assert res(p, ctx, "connect", src="C1", dst="D1")["kind"] == "transfer"
    p.delete_link(next(l.id for l in p.links.values() if l.kind == "dx"))
    assert res(p, ctx, "connect", src="params", dst="E1")["kind"] == "dx"
    e = err(p, ctx, "connect", "rule", src="C1", dst="A1")
    assert "bağlantı kuralı yok" in e.message_tr
    err(p, ctx, "connect", "invalid", src="PARAMS", dst="E1", kind="transfer")
    err(p, ctx, "connect", "invalid", src="C1", dst="D1", kind="garip")
    err(p, ctx, "connect", "invalid", src="C1")


def test_disconnect(ff, ctx):
    p = ff
    res(p, ctx, "add_system", template_id="results")
    res(p, ctx, "add_system", template_id="mesh", share_from="A1")
    lk = res(p, ctx, "connect", src="A5", dst="B1")["link"]
    r = res(p, ctx, "disconnect", src="A5", dst="B1")
    assert r["removed"][0]["id"] == lk["id"] and lk["id"] not in p.links
    share = next(l for l in p.links.values() if l.kind == "share")
    r = res(p, ctx, "disconnect", src="A1", dst="C")             # share: dst sistem başvurusu
    assert r["removed"][0]["kind"] == "share" and share.id not in p.links
    lk = res(p, ctx, "connect", src="A5", dst="B1")["link"]
    res(p, ctx, "disconnect", link=lk["id"].lower())
    err(p, ctx, "disconnect", "not_found", link="L99")
    err(p, ctx, "disconnect", "not_found", src="A5", dst="B1")
    err(p, ctx, "disconnect", "invalid", link="L1", src="A1")
    err(p, ctx, "disconnect", "invalid")


def test_disconnect_conflict(prj, ctx):
    p = prj
    res(p, ctx, "add_system", template_id="geometry")
    res(p, ctx, "add_system", template_id="geometry")
    res(p, ctx, "connect", src="A1", dst="B1", kind="transfer")
    res(p, ctx, "add_system", template_id="mesh", share_from="A1")      # C paylaşır
    # A1 → B1 transfer ve A1 → C share: dst 'B1' yalnız transferi bulur
    assert len(res(p, ctx, "disconnect", src="A1", dst="B1")["removed"]) == 1
    # elle iki transfer bağı: belirsiz
    p._add_link("transfer", p.get_cell("A1").cid, p.get_cell("B1").cid)
    p._add_link("transfer", p.get_cell("A1").cid, p.get_cell("B1").cid)
    e = err(p, ctx, "disconnect", "conflict", src="A1", dst="B1")
    assert len(e.details["candidates"]) == 2


def test_delete_duplicate_modify(ff, ctx):
    p = ff
    res(p, ctx, "add_system", template_id="geometry", **{"as": "g"})
    r = ex(p, ctx, "delete_system", system="A")
    assert r["result"]["deleted"]["letter"] == "A"
    assert r["relettered"]["systems"] == {"B": "A"} and r["relettered"]["cells"] == {"B1": "A1"}
    assert res(p, ctx, "set_cell_settings", cell="$g:geometry", settings={"pcad": "x"})["cell"]["uid"] == "A1"
    r = res(p, ctx, "duplicate_system", system="$g", title="Kopya", **{"as": "k"})
    assert r["system"]["title"] == "Kopya" and r["system"]["letter"] == "B"
    r = res(p, ctx, "modify_system", system="$k", title="Yeni", pos=[500, 600])
    assert r["system"]["title"] == "Yeni" and r["system"]["pos"] == [500.0, 600.0]
    err(p, ctx, "delete_system", "not_found", system="Q")
    err(p, ctx, "duplicate_system", "not_found", system="$yok")
    err(p, ctx, "modify_system", "invalid", system="A")
    err(p, ctx, "delete_system", "invalid")


def test_replace_cell_source(ff, ctx):
    p = ff
    mesh = p.get_cell("A2").cid
    e = ex(p, ctx, "replace_cell_source", cell="A2", settings={"file": "ag.msh"}, **{"as": "ext"})
    r = e["result"]
    assert r["system"]["template_id"] == "external_data"
    ext = r["system"]["cells"][0]
    assert p.get_cell(ext["cid"]).settings == {"file": "ag.msh"}
    uid = p.get_cell(mesh).uid
    assert e["relettered"]["cells"]["A2"] == uid == "A1"            # A1 (geometri) bırakıldı, harfler kaydı
    assert any(l["kind"] == "transfer" and l["dst"] == uid for l in r["links_added"])
    assert p.get_cell(mesh).state != CellState.UNFULFILLED
    err(p, ctx, "replace_cell_source", "rule", cell="A1", template_id="results")
    err(p, ctx, "replace_cell_source", "not_found", cell="A2", template_id="yok")


def test_auto_layout_action(ff, ctx):
    p = ff
    res(p, ctx, "add_system", template_id="mihad_corrected", transfer_from="A2", pos=[0, 0])
    res(p, ctx, "add_system", template_id="doe", pos=[0, 0])
    r = ex(p, ctx, "auto_layout")
    pos = r["result"]["positions"]
    assert pos["A"] == [40.0, 40.0] and pos["B"] == [40.0 + 306.0, 40.0]
    assert pos["C"][1] > ro.system_height(p, p.systems["A"]) + 40
    assert r["changed"] is True
    r2 = ex(p, ctx, "auto_layout")
    assert r2["result"]["moved"] == 0 and r2["changed"] is False
    r3 = res(p, ctx, "auto_layout", systems=["A"])
    assert list(r3["positions"]) == ["A"]
    err(p, ctx, "auto_layout", "not_found", systems=["Q"])
    err(p, ctx, "auto_layout", "invalid", systems="A")


def test_next_free_pos(prj, ctx):
    assert ro.next_free_pos(prj) == (40.0, 40.0)
    res(prj, ctx, "add_system", template_id="fluid_flow_corrected", pos=[100, 100])
    assert ro.next_free_pos(prj) == (400.0, 100.0)
    x, y = ro.next_free_pos(prj, (100, 100))
    assert x == 100 and y >= 100 + ro.system_height(prj, prj.systems["A"])


# --------------------------------------------------------------------------- hücre / parametre / DP / ister

def test_set_local_update(ff, ctx):
    p = ff
    assert ro.describe_project(p)["local_update"] == "off"
    r = res(p, ctx, "set_local_update", on=True)
    assert set(r["changed_cells"]) == {"A2", "A4"} and r["state"] == "on"
    assert p.get_cell("A2").settings["yerel_yeniden_ag"] == "otomatik"
    assert p.get_cell("A4").settings["init_source"] == "auto"
    assert ro.describe_project(p)["local_update"] == "on"
    r = res(p, ctx, "set_local_update", on=False, cells=["A:solution"])
    assert r["changed_cells"] == ["A4"] and r["state"] == "mixed"
    err(p, ctx, "set_local_update", "rule", on=True, cells=["A1"])
    err(p, ctx, "set_local_update", "invalid")


def test_cell_settings_and_reset(ff, ctx):
    p = ff
    r = res(p, ctx, "set_cell_settings", cell="A2", settings={"n": 3})
    assert r["settings"] == {"n": 3}
    r = res(p, ctx, "set_cell_settings", cell="A2", settings={"m": 1}, replace=True)
    assert r["settings"] == {"m": 1}
    err(p, ctx, "set_cell_settings", "invalid", cell="A2", settings=[1])
    err(p, ctx, "set_cell_settings", "invalid", cell="A2")
    d = p.cell_dir("A2")
    (d / "f.txt").write_text("x")
    r = res(p, ctx, "reset_cell", cell="A2")
    assert p.get_cell("A2").settings == {} and not d.exists() and r["cell"]["uid"] == "A2"
    err(p, ctx, "reset_cell", "not_found", cell="A9")


def test_parameters(ff, ctx):
    p = ff
    r = res(p, ctx, "expose_parameter", cell="A3", key="x")        # değer motordan (sahte: 1.0)
    assert r["parameter"]["value"] == 1.0 and r["parameter"]["name"] == "x"
    pid = r["parameter"]["id"]
    out = res(p, ctx, "expose_parameter", cell="A5", key="y", value=0.0, direction="output")["parameter"]
    err(p, ctx, "expose_parameter", "invalid", cell="A3", key="olmayan")
    err(p, ctx, "expose_parameter", "invalid", cell="A3", key="z", direction="yan")
    assert res(p, ctx, "set_parameter", parameter="x", value=4.0)["parameter"]["value"] == 4.0
    e = err(p, ctx, "set_parameter", "rule", parameter=out["id"], value=1)
    assert "giriş parametresi değil" in e.message_tr
    err(p, ctx, "set_parameter", "invalid", parameter="x", value=True)
    d = res(p, ctx, "add_derived_parameter", name="iki", expression=f"{pid}*2", unit="m")["parameter"]
    assert d["value"] == 8.0
    err(p, ctx, "add_derived_parameter", "rule", name="bozuk", expression="P99+1")
    assert res(p, ctx, "set_parameter_expression", parameter="iki", expression=f"{pid}*3")["parameter"]["value"] == 12.0
    err(p, ctx, "set_parameter_expression", "rule", parameter=pid, expression="1")
    assert res(p, ctx, "rename_parameter", parameter="iki", name="uc")["parameter"]["name"] == "uc"
    err(p, ctx, "rename_parameter", "not_found", parameter="P77", name="a")
    assert res(p, ctx, "list_parameters")["parameters"][0]["id"] == pid
    err(p, ctx, "list_parameters", "invalid", x=1)
    assert res(p, ctx, "unexpose_parameter", parameter="uc")["removed"] == d["id"]
    err(p, ctx, "unexpose_parameter", "not_found", parameter="uc")


def test_available_parameters(ff, ctx):
    p = ff
    assert res(p, ctx, "available_parameters", cell="A3")["parameters"][0]["key"] == "x"
    err(p, ctx, "available_parameters", "not_found", cell="A9")
    p.engines = None
    r = ro.execute(p, "available_parameters", {"cell": "A3"}, ctx=OpContext())
    assert r["result"]["parameters"] == [] and r["warnings_tr"]
    err(p, OpContext(), "expose_parameter", "invalid", cell="A3", key="x")


def test_design_points(ff, ctx):
    p = ff
    res(p, ctx, "expose_parameter", cell="A3", key="x", value=1.0)
    dp = res(p, ctx, "add_design_point", values={"x": 3.0}, name="DP1")["design_point"]
    assert dp["name"] == "DP1" and dp["values"]["P1"] == 3.0
    err(p, ctx, "add_design_point", "rule", name="dp1")
    err(p, ctx, "add_design_point", "not_found", values={"yok": 1})
    assert res(p, ctx, "duplicate_design_point", name="DP1")["design_point"]["name"] == "DP2"
    err(p, ctx, "duplicate_design_point", "not_found", name="DP9")
    assert res(p, ctx, "set_design_point_value", name="DP2", parameter="P1", value=7)["design_point"]["values"]["P1"] == 7
    err(p, ctx, "set_design_point_value", "not_found", name="DP2", parameter="P9", value=7)
    assert res(p, ctx, "set_design_point_retain", name="DP2", retain=True)["design_point"]["retain"] is True
    err(p, ctx, "set_design_point_retain", "invalid", name="DP2", retain="evet")
    res(p, ctx, "set_current_design_point", name="DP2")
    assert p.parameters["P1"].value == 7
    err(p, ctx, "set_current_design_point", "not_found", name="DPX")
    assert [d["name"] for d in res(p, ctx, "list_design_points")["design_points"]] == ["DP0", "DP1", "DP2"]
    assert res(p, ctx, "remove_design_point", name="dp1")["removed"] == "DP1"
    err(p, ctx, "remove_design_point", "rule", name="DP0")


def test_requirements_actions(prj, ctx, tmp_path):
    p = prj
    res(p, ctx, "add_system", template_id="requirements")
    rec = res(p, ctx, "set_requirement", cell="A1", id="IST-001",
              fields={"tanim": "Basınç kaybı", "nicelik": "dp", "tur": "max", "sinir": 5.0})["requirement"]
    assert rec["id"] == "IST-001" and rec["sinir"] == 5.0
    err(p, ctx, "set_requirement", "invalid", cell="A1", id="IST-001", fields={"garip": 1})
    rec2 = res(p, ctx, "add_requirement", cell="A1", fields={"tanim": "Kütle", "tur": "min", "sinir": 1.0})
    assert rec2["requirement"]["id"] == "IST-002"
    assert len(res(p, ctx, "list_requirements", cell="A1")["requirements"]) == 2
    assert res(p, ctx, "remove_requirement", cell="A1", id="IST-002")["removed"] == "IST-002"
    err(p, ctx, "remove_requirement", "not_found", cell="A1", id="IST-002")
    r = res(p, ctx, "set_requirements", cell="A1", records=[{"id": "R1", "tur": "max", "sinir": 2}])
    assert [x["id"] for x in r["requirements"]] == ["R1"]
    err(p, ctx, "set_requirements", "rule", cell="A1", records=[{"id": "R1"}, {"id": "R1"}])
    res(p, ctx, "add_system", template_id="geometry")
    err(p, ctx, "add_requirement", "rule", cell="B1", fields={"tanim": "x"})
    err(p, ctx, "list_requirements", "rule", cell="B1")
    rep = res(p, ctx, "requirements_report", cell="A1", out_dir=str(tmp_path / "rapor"))
    assert rep["html"].endswith(".html") and rep["csv"].endswith(".csv")
    err(p, ctx, "requirements_report", "rule", cell="B1")
    d = res(p, ctx, "describe_cell", cell="A1")
    assert [x["id"] for x in d["requirements"]] == ["R1"]


# --------------------------------------------------------------------------- salt okunur ve dosya

def test_describe_levels_json(ff, ctx):
    p = ff
    res(p, ctx, "expose_parameter", cell="A3", key="x", value=1.0)
    for detail in ("brief", "normal", "full"):
        d = res(p, ctx, "describe", detail=detail)
        json.dumps(d)
        assert d["api_version"] == 1 and d["counts"]["systems"] == 1
    brief = res(p, ctx, "describe", detail="brief")
    assert set(brief["systems"][0]["cells"][0]) == {"uid", "cid", "type", "state", "owned"}
    assert "parameters" not in brief
    normal = res(p, ctx, "describe")
    assert "values" not in normal["design_points"][0] and normal["parameters"][0]["id"] == "P1"
    full = res(p, ctx, "describe", detail="full")
    assert full["design_points"][0]["values"] and "A1" in full["cells_detail"] and full["journal_tail"]
    err(p, ctx, "describe", "invalid", detail="hepsi")


def test_describe_cell(ff, ctx):
    p = ff
    d = res(p, ctx, "describe_cell", cell="A2",
            include=["settings", "outputs", "parameters", "links", "upstream", "available_parameters", "validation"])
    assert d["cell"]["uid"] == "A2" and d["upstream"] == ["A1"] and d["downstream"] == ["A3", "A4", "A5"]
    assert d["available_parameters"][0]["key"] == "x" and d["validation"] == []
    assert d["system"]["letter"] == "A"
    err(p, ctx, "describe_cell", "invalid", cell="A2", include=["garip"])
    err(p, ctx, "describe_cell", "not_found", cell="A8")


def test_list_templates_and_rules():
    t = ro.list_templates()
    ids = [x["id"] for g in t["groups"] for x in g["templates"]]
    assert "fluid_flow" in ids and "swirler_designer" in ids
    assert t["cell_types"]["geometry"]["root_capable"] is True
    r = ro.connection_rules()
    assert "mesh" in r["rules"]["geometry"] and "setup" in r["multi_input"]
    json.dumps(ro.action_schema())
    assert set(ro.action_schema()["actions"]) == set(ro.ACTIONS)


def test_list_templates_action_errors(prj, ctx):
    assert res(prj, ctx, "list_templates")["groups"]
    err(prj, ctx, "list_templates", "invalid", x=1)


def test_connection_options(ff, ctx):
    p = ff
    res(p, ctx, "add_system", template_id="geometry")
    res(p, ctx, "add_system", template_id="doe")
    p.delete_link(next(l.id for l in p.links.values() if l.kind == "dx"))
    r = res(p, ctx, "connection_options", cell="A1", include_blocked=True)
    tgt = {x["cell"]: x for x in r["as_source"]}
    assert tgt["B1"]["auto"] == "share" and tgt["B1"]["kinds"] == ["share", "transfer"]
    assert "mesh" in r["new_downstream_templates"] and r["blocked"]
    assert all(b["reason_tr"] for b in r["blocked"])
    r = res(p, ctx, "connection_options", cell="C1")
    assert r["as_target"] == [{"cell": "PARAMS", "kinds": ["dx"], "auto": "dx"}]
    r = res(p, ctx, "connection_options", template_id="mesh")
    assert "A1" in r["drop_targets"]["share"] and r["drop_targets"]["feed"] == []
    r = res(p, ctx, "connection_options", template_id="swirler_designer")
    assert "A1" in r["drop_targets"]["feed"]
    err(p, ctx, "connection_options", "invalid")
    err(p, ctx, "connection_options", "not_found", template_id="yok")


def test_validate_codes(prj, ctx):
    p = prj
    v = res(p, ctx, "validate")
    assert [i["code"] for i in v["issues"]] == ["empty_project"] and v["ok"]
    res(p, ctx, "add_system", template_id="fluid_flow_corrected")
    codes = {i["code"] for i in res(p, ctx, "validate")["issues"]}
    assert "unfulfilled" in codes
    unf = next(i for i in res(p, ctx, "validate")["issues"] if i["cell"] == "A1")
    assert "pcad" in unf["hint_tr"]
    res(p, ctx, "set_cell_settings", cell="A1", settings={"pcad": "a", "invalid": True})
    res(p, ctx, "expose_parameter", cell="A3", key="x", value=1.0)
    p._set_state(p.get_cell("A2"), CellState.FAILED, "kırık")
    p._set_state(p.get_cell("A3"), CellState.ATTENTION, "eksik")
    p._set_state(p.get_cell("A4"), CellState.INTERRUPTED, "")
    p._set_state(p.get_cell("A5"), CellState.REFRESH_REQUIRED, "")
    res(p, ctx, "add_system", template_id="doe", pos=[40, 40])            # A ile aynı konum
    res(p, ctx, "add_system", template_id="direct_opt")
    p.delete_link(next(l.id for l in p.links.values() if l.kind == "dx" and l.dst.startswith("C")))
    d = res(p, ctx, "add_derived_parameter", name="d", expression="P1*2")["parameter"]
    p.parameters[d["id"]].expression = "P1/0"
    v = res(p, ctx, "validate", deep=True)
    codes = {i["code"] for i in v["issues"]}
    for c in ("failed", "attention", "interrupted", "needs_update", "needs_refresh", "dx_unlinked",
              "derived_error", "overlap", "dp_stale", "engine_validate"):
        assert c in codes, c
    assert v["ok"] is False and v["counts"]["error"] >= 3 and v["states"]["A2"] == "failed"
    json.dumps(v)
    # dx_no_inputs: bağlı DX, giriş parametresi yok
    res(p, ctx, "unexpose_parameter", parameter="P1")
    assert "dx_no_inputs" in {i["code"] for i in res(p, ctx, "validate")["issues"]}
    err(p, ctx, "validate", "invalid", deep="evet")


def test_journal_and_plan_update(ff, ctx):
    p = ff
    j = res(p, ctx, "journal", tail=1)
    assert j["n_lines"] >= 2 and len(j["lines"]) == 1 and "set_cell_settings" in j["lines"][0]
    assert len(res(p, ctx, "journal", tail=0)["lines"]) == j["n_lines"]
    err(p, ctx, "journal", "invalid", tail=-1)
    pl = res(p, ctx, "plan_update", scope="cell", target="A3")
    assert pl["will_run"] == ["A1", "A2", "A3"] and pl["order"] == ["A1", "A2", "A3"]
    res(p, ctx, "add_system", template_id="mesh")
    pl = res(p, ctx, "plan_update")
    assert "A5" in pl["will_run"] and "B2" not in pl["order"]          # karşılanmamış hücre hedef değil
    pl = res(p, ctx, "plan_update", scope="system", target="B")
    assert pl["will_run"] == [] and [s["cell"] for s in pl["skipped"]] == ["B1", "B2"]
    err(p, ctx, "plan_update", "invalid", scope="hepsi")
    err(p, ctx, "plan_update", "invalid", scope="cell")
    err(p, ctx, "plan_update", "invalid", scope="project", target="A1")


def test_file_actions(ff, ctx, tmp_path):
    p = ff
    r = res(p, ctx, "save", path=str(tmp_path / "çıktı" / "yeni.wbpj"))
    assert r["path"].endswith("yeni.wbpj") and (tmp_path / "çıktı" / "yeni.wbpj").exists()
    r = res(p, ctx, "archive", path=str(tmp_path / "ar.wbpz"))
    assert (tmp_path / "ar.wbpz").exists()
    r = res(p, ctx, "export_journal", path=str(tmp_path / "g.py"))
    assert r["n_lines"] > 0 and "set_cell_settings" in (tmp_path / "g.py").read_text(encoding="utf-8")
    (tmp_path / "klasor.py").mkdir()
    err(p, ctx, "export_journal", "io_error", path=str(tmp_path / "klasor.py"))
    err(p, ctx, "archive", "invalid")
    adsiz = Project()
    err(adsiz, OpContext(), "save", "invalid")
    err(adsiz, OpContext(), "archive", "invalid", path=str(tmp_path / "x.wbpz"))


def test_unknown_action_and_envelope(ff, ctx):
    err(ff, ctx, "rm_rf", "invalid")
    r = ex(ff, ctx, "describe", detail="brief")
    assert set(r) == {"action", "changed", "result", "relettered", "warnings_tr"} and r["changed"] is False
    r = ex(ff, ctx, "set_cell_settings", cell="A2", settings={"a": 1})
    assert r["changed"] is True and r["relettered"] == {"systems": {}, "cells": {}}
    e = RemoteOpError("x", "rule", {"a": 1})
    assert RemoteOpError.from_dict(e.to_dict()).to_dict() == e.to_dict()


def test_every_action_tested():
    """Her ACTIONS eylemi bu dosyada en az bir kez çağrılıyor."""
    src = (ROOT / "tests" / "test_remote_ops.py").read_text(encoding="utf-8")
    missing = [a for a in ro.ACTIONS if f'"{a}"' not in src]
    assert not missing, missing


# --------------------------------------------------------------------------- apply_operations

def _six_steps(bad_step4=False):
    return [
        {"action": "add_system", "args": {"template_id": "fluid_flow_corrected", "as": "ff"}},
        {"action": "replace_cell_source", "args": {"cell": "$ff:mesh", "settings": {"file": "ag.msh"}, "as": "ext"}},
        {"action": "add_system", "args": {"template_id": "results", "title": "Karşılaştırma", "as": "cmp"}},
        {"action": "connect", "args": ({"src": "$cmp:results", "dst": "$ff:setup"} if bad_step4
                                       else {"src": "$ff:results", "dst": "$cmp:results"})},
        {"action": "expose_parameter", "args": {"cell": "$ff:setup", "key": "x", "value": 2.0}},
        {"action": "add_design_point", "args": {"values": {"x": 3.0}}},
    ]


def test_apply_operations_six_steps(prj, ctx):
    r = ro.apply_operations(prj, _six_steps(), ctx=ctx)
    assert r["ok"] and r["applied"] == 6 and not r["rolled_back"]
    assert set(r["aliases"]) == {"ff", "ext", "cmp"} and r["aliases"]["cmp"]["letter"] == "C"
    assert ctx.aliases["ff"] == r["aliases"]["ff"]["sid"]
    assert r["results"][3]["result"]["kind"] == "transfer"
    assert len(prj.systems) == 3 and len(prj.design_points) == 2
    assert prj.get_cell("A2").state != CellState.UNFULFILLED


def test_apply_operations_atomic_rollback(prj, ctx):
    res(prj, ctx, "add_system", template_id="geometry")
    before = json.dumps(prj.to_dict(), sort_keys=True)
    n_j = len(prj.journal.lines)
    dp0 = prj.dir / "dp0"
    dirs_before = set(x.name for x in dp0.iterdir()) if dp0.exists() else set()
    events = []
    prj.listeners.append(lambda e, d: events.append((e, d)))
    ops = _six_steps(bad_step4=True)
    # hücre dizini oluşturan salt okunur adım (motor bağlamı) — geri sarmada silinmeli
    ops.insert(3, {"action": "describe_cell", "args": {"cell": "$ff:setup", "include": ["available_parameters"]}})
    with pytest.raises(RemoteOpError) as ei:
        ro.apply_operations(prj, ops, ctx=ctx)
    e = ei.value
    assert e.code == "rule" and e.details["index"] == 4 and e.details["rolled_back"] is True
    assert len(e.details["results"]) == 4
    assert json.dumps(prj.to_dict(), sort_keys=True) == before
    assert len(prj.journal.lines) == n_j
    assert (set(x.name for x in dp0.iterdir()) if dp0.exists() else set()) == dirs_before
    assert events[-1][0] == "project_loaded" and events[-1][1]["remote"] is True and events[-1][1]["undo"] is True
    assert "ff" not in ctx.aliases


def test_apply_operations_dry_run(prj, ctx):
    res(prj, ctx, "add_system", template_id="geometry")
    before = json.dumps(prj.to_dict(), sort_keys=True)
    n_j = len(prj.journal.lines)
    events = []
    prj.listeners.append(lambda e, d: events.append(e))
    r = ro.apply_operations(prj, _six_steps(), dry_run=True, ctx=ctx)
    assert r["ok"] and r["dry_run"] and r["rolled_back"] and r["preview"]["counts"]["systems"] == 4
    assert json.dumps(prj.to_dict(), sort_keys=True) == before and len(prj.journal.lines) == n_j
    assert events == [] and prj._quiet == 0 and "ff" not in ctx.aliases


def test_apply_operations_non_atomic_and_limits(prj, ctx):
    r = ro.apply_operations(prj, _six_steps(bad_step4=True), atomic=False, ctx=ctx)
    assert r["ok"] is False and r["applied"] == 3 and r["rolled_back"] is False
    assert r["results"][-1]["ok"] is False and r["results"][-1]["error"]["code"] == "rule"
    assert len(prj.systems) == 3
    with pytest.raises(RemoteOpError) as ei:
        ro.apply_operations(prj, [{"action": "add_system", "args": {"template_id": "geometry"}},
                                  {"action": "reset_cell", "args": {"cell": "A1"}}], ctx=ctx)
    assert ei.value.code == "unsupported" and len(prj.systems) == 3
    for bad in ([{"action": "save", "args": {}}], [{"action": "archive", "args": {"path": "x"}}]):
        with pytest.raises(RemoteOpError) as ei:
            ro.apply_operations(prj, bad, ctx=ctx)
        assert ei.value.code == "unsupported"
    for bad in ([], "x", [{"args": {}}], [{"action": "yok"}], [{"action": "describe", "x": 1}],
                [{"action": "describe"}] * 201):
        with pytest.raises(RemoteOpError) as ei:
            ro.apply_operations(prj, bad, ctx=ctx)
        assert ei.value.code == "invalid"


def test_apply_operations_delete_relettering_aliases(prj, ctx):
    r = ro.apply_operations(prj, [
        {"action": "add_system", "args": {"template_id": "geometry", "as": "g1"}},
        {"action": "add_system", "args": {"template_id": "geometry", "as": "g2"}},
        {"action": "add_system", "args": {"template_id": "mesh", "as": "m"}},
        {"action": "delete_system", "args": {"system": "$g1"}},
        {"action": "connect", "args": {"src": "$g2:geometry", "dst": "$m:geometry"}},
        {"action": "set_cell_settings", "args": {"cell": "$g2#1", "settings": {"pcad": "a"}}},
    ], ctx=ctx)
    assert r["ok"] and r["relettered"]["systems"] == {"B": "A", "C": "B"}
    assert r["aliases"]["g2"]["letter"] == "A" and r["aliases"]["m"]["letter"] == "B"
    assert prj.get_cell("A1").settings == {"pcad": "a"}
    assert r["results"][4]["result"]["kind"] == "share"


# --------------------------------------------------------------------------- güncelleme

def test_run_update_scopes(ff, ctx, upd):
    p = ff
    res(p, ctx, "expose_parameter", cell="A3", key="x", value=1.0)
    res(p, ctx, "add_design_point", values={"x": 5.0})
    r = ro.run_update(p, upd, {"scope": "cell", "target": "A2"})
    assert r["ok"] and r["cells"]["A2"] == "uptodate" and r["cells"]["A3"] == "update"
    assert r["label_tr"].startswith("A2")
    r = ro.run_update(p, upd, {"scope": "system", "target": "A"})
    assert r["ok"] and set(r["cells"].values()) == {"uptodate"} and r["failed"] == []
    res(p, ctx, "set_parameter", parameter="x", value=2.0)
    r = ro.run_update(p, upd, {"scope": "project"})
    assert r["ok"] and not r["cancelled"] and r["elapsed_s"] >= 0
    r = ro.run_update(p, upd, {"scope": "design_points", "design_points": ["DP1"]})
    assert r["ok"] and r["design_points"] == {"DP1": True}
    res(p, ctx, "set_cell_settings", cell="A4", settings={"fail": True})
    r = ro.run_update(p, upd, {"scope": "project"})
    assert not r["ok"] and r["failed"][0]["cell"] == "A4"
    with pytest.raises(RemoteOpError):
        ro.run_update(p, upd, {"scope": "system"})
    with pytest.raises(RemoteOpError) as ei:
        ro.normalize_update_request(p, {"scope": "design_points", "design_points": ["DP9"]})
    assert ei.value.code == "not_found"
    n = ro.normalize_update_request(p, {"scope": "cell", "target": "a3"})
    assert n["target"] == p.get_cell("A3").cid and ro.normalize_update_request(p, n) == n


def test_run_update_cancel(ff, ctx, upd):
    p = ff
    res(p, ctx, "set_cell_settings", cell="A2", settings={"sleep": 5})
    cancel = threading.Event()
    out = {}
    t = threading.Thread(target=lambda: out.update(ro.run_update(p, upd, {"scope": "project"}, cancel)))
    t.start()
    import time
    time.sleep(0.3)
    cancel.set()
    t.join(10)
    assert out["cancelled"] is True and out["ok"] is False
    assert out["cells"]["A2"] in ("interrupted", "failed")


# --------------------------------------------------------------------------- kabul

def test_no_qt_imported():
    code = ("import sys; sys.path.insert(0, %r)\n"
            "import workbench.core.remote_ops, workbench.core.remote_channel\n"
            "bad = [m for m in sys.modules if m.startswith(('PySide6', 'PyQt5', 'shiboken6'))]\n"
            "assert not bad, bad\n") % str(ROOT)
    subprocess.run([sys.executable, "-c", code], check=True, cwd=str(ROOT))
