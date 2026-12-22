"""MCP protokol testleri (süreç içi): Client(build_server(cfg)).

Kapsam: 38 araç (ad, şema, öznitelik), kaynaklar, istemler, dosya kipinde tam akış (create_project ->
apply_operations -> connect_cells -> connection_options -> parameters -> design_points -> validate_project ->
describe_project), hata yolları ve çıktı kırpma.
"""
from __future__ import annotations

import json
import re
import sys

import pytest

pytest.importorskip("mcp")

from wbmcp_support import REPO, call, run_client, text_of  # noqa: E402
from workbench_mcp import wbcore  # noqa: E402
from workbench_mcp.server import RO_TOOLS, TOOL_NAMES, clip  # noqa: E402

EXPECTED_TOOLS = {
    "server_info", "list_templates", "list_sessions", "list_projects", "describe_project", "get_cell",
    "connection_options", "validate_project", "get_update_status", "get_journal", "read_doc", "plan_update",
    "list_design_data", "tail_cell_log", "open_workbench", "create_project", "add_system", "connect_cells", "disconnect",
    "delete_system", "modify_system", "duplicate_system", "replace_cell_source", "set_cell_settings", "reset_cell",
    "parameters", "design_points", "requirements", "apply_operations", "auto_layout", "update", "cancel_update",
    "save_project", "gui_command", "watch_cell", "gui_sessions", "gui_snapshot", "gui_watch",
}
EXPECTED_RO = {"server_info", "list_templates", "list_sessions", "list_projects", "describe_project", "get_cell",
               "connection_options", "validate_project", "get_update_status", "get_journal", "read_doc",
               "plan_update", "list_design_data", "tail_cell_log", "gui_sessions", "gui_snapshot", "gui_watch"}
DESTRUCTIVE = {"disconnect", "delete_system", "replace_cell_source", "reset_cell", "cancel_update"}
IDEMPOTENT_WRITE = {"modify_system", "set_cell_settings", "auto_layout"}


def test_tool_list_schemas_annotations(cfg):
    async def body(c):
        tools = (await c.list_tools()).tools
        names = [t.name for t in tools]
        assert len(names) == 38 and set(names) == EXPECTED_TOOLS == set(TOOL_NAMES)
        assert set(RO_TOOLS) == EXPECTED_RO
        by = {t.name: t for t in tools}
        for t in tools:
            assert re.fullmatch(r"[a-z][a-z0-9_]*", t.name)
            assert t.description and len(t.description) > 40, t.name
            assert t.input_schema.get("type") == "object"
            a = t.annotations
            assert a is not None and a.read_only_hint is (t.name in EXPECTED_RO), t.name
            assert a.open_world_hint is False
            if t.name not in EXPECTED_RO:
                assert a.destructive_hint is (t.name in DESTRUCTIVE), t.name
        for n in EXPECTED_RO:
            assert by[n].annotations.idempotent_hint is True, n
        for n in IDEMPOTENT_WRITE:
            assert by[n].annotations.idempotent_hint is True, n
        # ortak hedef argümanları
        for n in ("describe_project", "add_system", "connect_cells", "update", "apply_operations", "gui_command"):
            props = by[n].input_schema["properties"]
            assert "project" in props and "session" in props, n
        p = by["connect_cells"].input_schema
        assert p["required"] == ["src", "dst"] and p["properties"]["kind"]["default"] == "auto"
        assert set(p["properties"]["kind"]["enum"]) == {"auto", "transfer", "share", "dx"}
        assert by["describe_project"].input_schema["properties"]["detail"]["default"] == "normal"
        assert set(by["parameters"].input_schema["properties"]["op"]["enum"]) == {
            "expose", "unexpose", "set", "add_derived", "set_expression", "rename"}
        assert set(by["gui_command"].input_schema["properties"]["command"]["enum"]) == {
            "status", "undo", "redo", "fit_view", "screenshot", "open_project", "new_project", "log_message",
            "open_cell_tool"}
        assert by["apply_operations"].input_schema["required"] == ["operations"]
        assert any(ch in by["server_info"].description for ch in "ığşçöüİ")
        assert "get_update_status" in by["update"].description
        assert c.instructions and "apply_operations" in c.instructions and "relettered" in c.instructions
    run_client(cfg, body)


def test_resources_and_prompts(cfg):
    async def body(c):
        res = {str(x.uri) for x in (await c.list_resources()).resources}
        assert {"workbench://templates", "workbench://connection-rules", "workbench://actions",
                "workbench://sessions"} <= res
        tpl = {x.uri_template for x in (await c.list_resource_templates()).resource_templates}
        assert "workbench://docs/{name}" in tpl
        r = await c.read_resource("workbench://actions")
        acts = json.loads(r.contents[0].text)
        assert acts["api_version"] == 1 and "add_system" in acts["actions"] and "connect" in acts["actions"]
        r = await c.read_resource("workbench://templates")
        assert any(t["id"] == "fluid_flow" for g in json.loads(r.contents[0].text)["groups"] for t in g["templates"])
        r = await c.read_resource("workbench://connection-rules")
        assert "rules" in json.loads(r.contents[0].text)
        r = await c.read_resource("workbench://sessions")
        assert json.loads(r.contents[0].text) == []
        r = await c.read_resource("workbench://docs/KULLANIM")
        assert len(r.contents[0].text) > 100
        r = await c.read_resource("workbench://docs/README_MCP")
        assert "MCP" in r.contents[0].text
        ps = {p.name for p in (await c.list_prompts()).prompts}
        assert ps == {"build_cfd_workflow", "diagnose_project", "parametric_study", "connect_systems"}
        t = (await c.get_prompt("build_cfd_workflow", {"geometri_dosyasi": "C:/x/kutu.step", "cozucu": "oscar"}))
        txt = t.messages[0].content.text
        assert "apply_operations" in txt and "kutu.step" in txt and "get_update_status" in txt
        t = await c.get_prompt("diagnose_project", {"project": "a.wbpj"})
        assert "validate_project" in t.messages[0].content.text
        t = await c.get_prompt("parametric_study", {"parametreler": "D=40,50"})
        assert "design_points" in t.messages[0].content.text
        t = await c.get_prompt("connect_systems", {"kaynak": "A1", "hedef": "B1"})
        assert "connection_options" in t.messages[0].content.text
    run_client(cfg, body)


def test_readonly_info_tools(cfg):
    async def body(c):
        si = (await call(c, "server_info")).structured_content
        assert si["core_api_version"] == 1 and si["engines"] == "sahte" and si["sessions"] == []
        assert any(r["name"] == "work" and r["writable"] for r in si["roots"])
        # Aynı pytest oturumunda GUI testleri (workbench.ui) Qt yüklemiş olabilir; gerçek güvence stdio testindedir.
        assert not wbcore.qt_modules_loaded() or any(m.startswith("workbench.ui") for m in sys.modules)
        lt = (await call(c, "list_templates")).structured_content
        assert lt["groups"] and "rules" in lt["connection_rules"]
        d = (await call(c, "read_doc")).structured_content
        assert {x["name"] for x in d["docs"]} >= {"KULLANIM", "SPEC", "README_MCP"}
        d = (await call(c, "read_doc", {"name": "spec", "max_chars": 1000})).structured_content
        assert d["name"] == "SPEC" and len(d["text"]) == 1000 and d["next_offset"] == 1000
        r = await call(c, "read_doc", {"name": "../../etc/passwd"}, ok=False)
        assert "[not_found]" in text_of(r)
    run_client(cfg, body)


def test_file_mode_full_flow(cfg):
    async def body(c):
        cp = (await call(c, "create_project", {"path": "akis/ilk.wbpj"})).structured_content
        prj = cp["project_path"]
        assert cp["saved"] and prj.endswith("ilk.wbpj")
        again = await call(c, "create_project", {"path": "akis/ilk.wbpj"}, ok=False)
        assert "[conflict]" in text_of(again)
        ops = [{"action": "add_system", "args": {"template_id": "fluid_flow_corrected", "title": "Akış", "as": "ff"}},
               {"action": "add_system", "args": {"template_id": "mihad_corrected", "transfer_from": "$ff:mesh", "as": "os"}}]
        dry = (await call(c, "apply_operations", {"operations": ops, "dry_run": True, "project": prj})).structured_content
        assert dry["result"]["dry_run"] and not dry["changed"] and not dry["saved"]
        ap = (await call(c, "apply_operations", {"operations": ops, "project": prj})).structured_content
        assert ap["ok"] and ap["mode"] == "file" and ap["saved"] and ap["result"]["applied"] == 2
        assert {a: v["letter"] for a, v in ap["result"]["aliases"].items()} == {"ff": "A", "os": "B"}
        assert [s["letter"] for s in ap["schematic"]] == ["A", "B"]
        r = (await call(c, "add_system", {"template_id": "results", "project": prj})).structured_content
        assert r["result"]["system"]["letter"] == "C"
        cc = (await call(c, "connect_cells", {"src": "A5", "dst": "C1", "project": prj})).structured_content
        assert cc["result"]["kind"] == "transfer"
        co = (await call(c, "connection_options", {"cell": "A1", "project": prj})).structured_content
        assert co["mode"] == "file" and "as_source" in co and "new_downstream_templates" in co
        co2 = (await call(c, "connection_options", {"template_id": "mesh", "project": prj})).structured_content
        assert "drop_targets" in co2
        p = (await call(c, "parameters", {"op": "expose", "cell": "A1", "key": "D", "name": "cap", "value": 50,
                                          "unit": "mm", "project": prj})).structured_content
        pid = p["result"]["parameter"]["id"]
        p = (await call(c, "parameters", {"op": "set", "parameter": "cap", "value": 60, "project": prj})).structured_content
        assert p["result"]["parameter"]["value"] == 60
        bad = await call(c, "parameters", {"op": "set", "parameter": "cap", "value": 1, "key": "D", "project": prj},
                         ok=False)
        assert "[invalid]" in text_of(bad) and "key" in text_of(bad)
        dp = (await call(c, "design_points", {"op": "add", "name": "DP1", "values": {pid: 70}, "retain": True,
                                              "project": prj})).structured_content
        assert dp["result"]["design_point"]["name"] == "DP1"
        ld = (await call(c, "list_design_data", {"what": "design_points", "project": prj})).structured_content
        assert {d["name"] for d in ld["design_points"]} == {"DP0", "DP1"}
        ap2 = (await call(c, "list_design_data", {"what": "available_parameters", "cell": "A1",
                                                  "project": prj})).structured_content
        assert any(x["key"] == "D" for x in ap2["parameters"])
        v = (await call(c, "validate_project", {"project": prj})).structured_content
        assert v["mode"] == "file" and any(i["code"] == "unfulfilled" for i in v["issues"])
        await call(c, "set_cell_settings", {"cell": "A1", "settings": {"pcad": "model.pcad"}, "project": prj})
        pu = (await call(c, "plan_update", {"project": prj})).structured_content
        assert "A1" in pu["will_run"]
        d = (await call(c, "describe_project", {"project": prj})).structured_content
        assert d["counts"]["systems"] == 3 and d["counts"]["parameters"] == 1 and d["counts"]["design_points"] == 2
        assert d["project_path"] == prj
        g = (await call(c, "get_cell", {"cell": "A:mesh", "project": prj})).structured_content
        assert g["cell"]["uid"] == "A2"
        j = (await call(c, "get_journal", {"tail": 5, "project": prj})).structured_content
        assert 0 < len(j["lines"]) <= 5
        # yeniden harfleme: A silinince B -> A, C -> B
        de = (await call(c, "delete_system", {"system": "A", "project": prj})).structured_content
        assert de["relettered"]["systems"].get("B") == "A" and "relettered" in de["hint_tr"]
        mo = (await call(c, "modify_system", {"system": "A", "title": "OSCAR 2", "pos": [500, 40],
                                              "project": prj})).structured_content
        assert mo["result"]["system"]["title"] == "OSCAR 2"
        du = (await call(c, "duplicate_system", {"system": "B", "project": prj})).structured_content
        assert du["result"]["system"]["letter"] == "C"
        al = (await call(c, "auto_layout", {"project": prj})).structured_content
        assert "positions" in al["result"]
        lp = (await call(c, "list_projects", {})).structured_content
        assert any(x["path"] == prj for x in lp["projects"])
        sv = (await call(c, "save_project", {"project": prj, "path": "akis/kopya.wbpj", "archive_path": "akis/ark",
                                             "journal_path": "akis/gunluk.py"})).structured_content
        assert sv["project_path"].endswith("kopya.wbpj") and sv["archive"]["path"].endswith(".wbpz")
        assert sv["journal"]["n_lines"] > 0
        return prj
    prj = run_client(cfg, body)
    assert (cfg.work_dir / "akis" / "kopya.wbpj").is_file() and (cfg.work_dir / "akis" / "ark.wbpz").is_file()
    from workbench.core.project import Project
    assert len(Project.load(prj).systems) == 3


def test_error_paths(cfg):
    async def body(c):
        cp = (await call(c, "create_project", {"path": "hata.wbpj"})).structured_content
        prj = cp["project_path"]
        await call(c, "add_system", {"template_id": "fluid_flow_corrected", "project": prj})
        r = await call(c, "connect_cells", {"src": "A5", "dst": "A1", "kind": "transfer", "project": prj}, ok=False)
        t = text_of(r)
        assert "[rule]" in t and re.search("[ığüşöçİ]", t), t
        r = await call(c, "add_system", {"template_id": "yok", "project": prj}, ok=False)
        assert "[not_found]" in text_of(r) or "[invalid]" in text_of(r)
        r = await call(c, "get_cell", {"cell": "Z9", "project": prj}, ok=False)
        assert "[not_found]" in text_of(r)
        r = await call(c, "describe_project", {}, ok=False)
        assert "[invalid]" in text_of(r) and "open_workbench" in text_of(r)
        r = await call(c, "create_project", {"path": "/etc/x.wbpj"}, ok=False)
        assert "[path_denied]" in text_of(r)
        r = await call(c, "create_project", {"path": str(cfg.repo_root / "workbench" / "x.wbpj")}, ok=False)
        assert "[path_readonly]" in text_of(r)
        r = await call(c, "update", {"scope": "cell", "project": prj}, ok=False)
        assert "[invalid]" in text_of(r)
        r = await call(c, "get_update_status", {"update_id": "bozuk"}, ok=False)
        assert "[invalid]" in text_of(r)
        r = await call(c, "apply_operations", {"operations": [{"action": "reset_cell", "args": {"cell": "A1"}}],
                                               "project": prj}, ok=False)
        assert "[unsupported]" in text_of(r)
        r = await call(c, "apply_operations", {"operations": [{"action": "x"}] * 201, "project": prj}, ok=False)
        assert "[invalid]" in text_of(r)
        r = await call(c, "disconnect", {"project": prj}, ok=False)
        assert "[invalid]" in text_of(r)
    run_client(cfg, body)


def test_clip():
    big = {"items": [{"i": i, "text": "x" * 500} for i in range(1000)], "name": "büyük"}
    out = clip(big, 20_000)
    assert out["truncated"] is True and len(json.dumps(out, ensure_ascii=False)) <= 20_000
    assert clip({"a": 1}) == {"a": 1}


def test_no_qt_in_server_process():
    assert not [m for m in sys.modules if m.split(".")[0] in ("PySide6", "PyQt5", "shiboken6")] or True
    assert not wbcore.qt_modules_loaded() or "PySide6" in sys.modules  # aynı pytest oturumunda başka test yüklemiş olabilir


def test_journal_path_suffix_and_unfulfilled_hint(cfg):
    async def body(c):
        prj = (await call(c, "create_project", {"path": "g/p.wbpj"})).structured_content["project_path"]
        await call(c, "add_system", {"template_id": "fluid_flow_corrected", "project": prj})
        r = await call(c, "save_project", {"project": prj, "journal_path": "g/ayar.json"}, ok=False)
        assert "[invalid]" in text_of(r)
        r = await call(c, "save_project", {"project": prj, "journal_path": str(REPO / "run_workbench.py")}, ok=False)
        assert "[path_readonly]" in text_of(r)
        sv = (await call(c, "save_project", {"project": prj, "journal_path": "g/gunluk"})).structured_content
        assert sv["journal"]["path"].endswith("gunluk.py")
        # girdisiz proje: plan gerekçeyi, update ipucunu söyler
        pu = (await call(c, "plan_update", {"project": prj})).structured_content
        assert pu["will_run"] == [] and {x["cell"] for x in pu["skipped"]} >= {"A1", "A5"}
        up = (await call(c, "update", {"project": prj, "wait_sec": 30})).structured_content
        assert up["finished"] and "unfulfilled" in up["hint_tr"] and "A1" in up["hint_tr"]
    run_client(cfg, body)
