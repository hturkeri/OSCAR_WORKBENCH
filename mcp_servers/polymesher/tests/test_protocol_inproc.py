"""MCP protokol testleri (süreç içi): Client(build_server(cfg)).

Kapsam: 31 araç (ad, şema, öznitelik), salt okunur araçlar depo fixture'ları üzerinde, hata yolları, kaynaklar, istemler,
sahte polyMesher ile tam ağ akışı (create_cfg -> start_mesh_job -> wait_job -> get_mesh_result -> check_mesh_quality ->
compare_runs) ve çıktı kırpma.
"""
from __future__ import annotations

import json
import re
import shutil
import time
from pathlib import Path

import anyio
import pytest

pytest.importorskip("mcp")

from mcp import Client  # noqa: E402

from conftest import MESHER_DIR, REPO  # noqa: E402
from polymesher_mcp import server as srv  # noqa: E402
from polymesher_mcp.server import TOOL_NAMES, build_server, clip  # noqa: E402

EXPECTED_TOOLS = {
    "server_info", "inspect_geometry", "suggest_patches", "cfg_key_reference", "read_cfg", "validate_cfg",
    "create_cfg", "edit_cfg", "diff_cfg", "start_mesh_job", "get_job", "wait_job", "tail_job_log", "cancel_job",
    "list_jobs", "get_mesh_result", "check_mesh_quality", "get_job_result", "compare_runs", "list_cases",
    "prepare_case", "list_docs", "read_doc", "open_gui", "gui_command", "tune_mesh",
    "read_debug_report", "diagnose_debug", "gui_sessions", "gui_snapshot", "gui_watch", "run_check_mesh",
    "check_yplus",
}
RO_TOOLS = {"server_info", "inspect_geometry", "suggest_patches", "cfg_key_reference", "read_cfg", "validate_cfg",
            "diff_cfg", "get_job", "wait_job", "tail_job_log", "list_jobs", "get_mesh_result", "check_mesh_quality",
            "get_job_result", "compare_runs", "list_cases", "list_docs", "read_doc",
            "read_debug_report", "diagnose_debug", "gui_sessions", "gui_snapshot", "gui_watch", "check_yplus"}
WRITE_TOOLS = {"create_cfg", "edit_cfg", "start_mesh_job", "prepare_case", "run_check_mesh"}
EX = MESHER_DIR / "ornek"
POLYMESH = MESHER_DIR / "tests" / "data" / "openfoam1912_binary" / "blok_3x2x2"


def run_client(cfg, body):
    """body(client, server) -> awaitable; döndürdüğü değeri verir."""
    async def main():
        server = build_server(cfg)
        async with Client(server) as c:
            return await body(c, server)
    return anyio.run(main)


async def call(c, name, args=None, *, ok=True):
    r = await c.call_tool(name, args or {})
    if ok:
        assert not r.is_error, f"{name}: {[getattr(x, 'text', x) for x in r.content]}"
    else:
        assert r.is_error, f"{name} hata beklenirdi: {r.structured_content}"
    return r


def text_of(r) -> str:
    return " ".join(getattr(x, "text", "") for x in r.content)


async def wait_finished(c, job_id, *, rounds=40, timeout=5):
    for _ in range(rounds):
        r = await call(c, "wait_job", {"job_id": job_id, "timeout_sec": timeout})
        if r.structured_content["finished"]:
            return r.structured_content
    raise AssertionError("iş bitmedi")


@pytest.fixture
def mk(make_cfg, fake_env, tmp_path):
    """Küçük sınırlarla yapılandırma (max_wait kısa); geometri dosyası work_dir'de."""
    def _mk(**env):
        base = {"PM_MCP_MAX_WAIT": "6", "PM_MCP_SYNC_BUDGET": "20", "PM_MCP_MAX_THREADS": "2"}
        base.update(env)
        c = make_cfg(**base)
        (c.work_dir / "box.step").write_text("ISO-10303-21; fake step\n", encoding="utf-8")
        return c
    return _mk


# ============================================================================================ araç listesi
def test_tool_list_schemas_annotations(mk):
    cfg = mk()

    async def body(c, server):
        tools = (await c.list_tools()).tools
        names = [t.name for t in tools]
        assert len(names) == 33 and set(names) == EXPECTED_TOOLS == set(TOOL_NAMES)
        by = {t.name: t for t in tools}
        for t in tools:
            assert re.fullmatch(r"[a-z][a-z0-9_]*", t.name)
            assert t.description and len(t.description) > 60
            assert t.input_schema.get("type") == "object"
            ann = t.annotations
            assert ann is not None and ann.read_only_hint is not None
        for n in RO_TOOLS:
            a = by[n].annotations
            assert a.read_only_hint is True and a.idempotent_hint is True, n
        for n in WRITE_TOOLS:
            a = by[n].annotations
            assert a.read_only_hint is False and a.destructive_hint is False, n
        assert by["cancel_job"].annotations.destructive_hint is True
        assert by["cancel_job"].annotations.read_only_hint is False
        # varsayılanlar şemada
        p = by["wait_job"].input_schema["properties"]
        assert p["timeout_sec"]["default"] == 30 and by["wait_job"].input_schema["required"] == ["job_id"]
        sm = by["start_mesh_job"].input_schema["properties"]
        assert sm["mode"]["default"] == "volume" and sm["surface_reuse"]["default"] == "off"
        assert sm["allow_warnings"]["default"] is True and by["start_mesh_job"].input_schema["required"] == ["cfg_path"]
        assert by["tail_job_log"].input_schema["properties"]["lines"]["default"] == 80
        assert by["cfg_key_reference"].input_schema["properties"]["limit"]["default"] == 25
        assert by["inspect_geometry"].input_schema["properties"]["max_faces"]["default"] == 300
        assert by["create_cfg"].input_schema["properties"]["output_fluent"]["default"] == "mesh.msh"
        assert by["read_doc"].input_schema["properties"]["max_chars"]["default"] == 20000
        # Türkçe açıklamalar iş akışını anlatır
        assert "wait_job" in by["start_mesh_job"].description and "job_id" in by["start_mesh_job"].description
        assert "finished" in by["wait_job"].description
        assert any(ch in by["server_info"].description for ch in "ığşçöüİ")
        # çıktı şeması: pydantic modelleri
        assert by["server_info"].output_schema and "polymesher" in by["server_info"].output_schema["properties"]
        assert "finished" in by["wait_job"].output_schema["properties"]
        assert "job_id" in by["start_mesh_job"].output_schema["properties"]
        # yönergeler
        assert c.instructions and "wait_job" in c.instructions and "start_mesh_job" in c.instructions

    run_client(cfg, body)


def test_prompts_and_resource_lists(mk):
    cfg = mk()

    async def body(c, server):
        ps = {p.name: p for p in (await c.list_prompts()).prompts}
        assert set(ps) == {"diagnose_failed_mesh", "improve_mesh_quality", "new_case_from_step", "plan_from_debug"}
        r = await c.get_prompt("diagnose_failed_mesh", {"job_id": "20260101-000000-abcd"})
        txt = r.messages[0].content.text
        assert "20260101-000000-abcd" in txt and "tail_job_log" in txt and "edit_cfg" in txt and "diff_cfg" in txt
        r = await c.get_prompt("improve_mesh_quality", {"job_id": "20260101-000000-abcd", "target": "OQ > 0.2"})
        assert "OQ > 0.2" in r.messages[0].content.text and "compare_runs" in r.messages[0].content.text
        r = await c.get_prompt("new_case_from_step", {"step_path": "kutu.step"})
        t = r.messages[0].content.text
        assert all(x in t for x in ("inspect_geometry", "suggest_patches", "create_cfg", "validate_cfg", "start_mesh_job"))
        res = {str(x.uri) for x in (await c.list_resources()).resources}
        for u in ("polymesher://docs/index", "polymesher://release-notes/latest", "polymesher://cfg-keys",
                  "polymesher://log-format", "polymesher://quality-metrics"):
            assert u in res, u
        tpl = {x.uri_template for x in (await c.list_resource_templates()).resource_templates}
        assert {"polymesher://docs/{name}", "polymesher://release-notes/{version}", "polymesher://jobs/{job_id}/log"} <= tpl

    run_client(cfg, body)


# ============================================================================================ salt okunur araçlar
def test_readonly_tools_on_repo_fixtures(mk):
    cfg = mk()
    sektor = EX / "sektor_polyMesher" / "mesh.cfg"
    surface = EX / "sektor_polyMesher" / "surface.cfg"

    async def body(c, server):
        si = (await call(c, "server_info")).structured_content
        assert si["polymesher"]["dev_prefix"] and si["limits"]["max_wait_sec"] == 6
        assert si["pmgui_available"] and si["mesher_cfg_available"] and si["polymesher"]["release_version"].startswith("v")
        assert any(r["name"] == "work" and r["writable"] for r in si["roots"])
        # cfg bilgisi
        k = (await call(c, "cfg_key_reference", {"keys": ["maxNonOrtho"]})).structured_content
        assert k["total"] == 1 and k["entries"][0]["key"] == "maxNonOrtho"
        k = (await call(c, "cfg_key_reference", {"query": "sınır tabakası katman", "category": "layers", "limit": 5})).structured_content
        assert 0 < k["returned"] <= 5
        rc = (await call(c, "read_cfg", {"cfg_path": str(sektor)})).structured_content
        assert rc["geometry"] and rc["keys"]["maxNonOrtho"] and any(f["role"] == "geometry" for f in rc["file_refs"])
        v = (await call(c, "validate_cfg", {"cfg_path": str(sektor)})).structured_content
        geo_yok = not (sektor.parent / "geometry.step").exists()      # ayıklanmış kopyada yok, gerçek depoda olabilir
        assert any(e["code"] == "input_missing" for e in v["errors"]) == geo_yok
        if geo_yok:
            assert v["ok"] is False
        v2 = (await call(c, "validate_cfg", {"cfg_text": "geometry kutu.step\nthreads 0\n", "base_dir": str(cfg.work_dir)})).structured_content
        assert v2["effective_changes"] and v2["effective_changes"][0]["key"] == "threads"
        d = (await call(c, "diff_cfg", {"a": str(sektor), "b": str(surface)})).structured_content
        assert {"added", "removed", "changed", "invalidates", "surface_reusable"} <= set(d)
        # vakalar ve belgeler
        lc = (await call(c, "list_cases", {"source": "examples"})).structured_content
        assert any(x["name"].startswith("sektor") for x in lc["cases"])
        ld = (await call(c, "list_docs")).structured_content
        assert ld["count"] > 5 and all(isinstance(x["path"], str) for x in ld["docs"])
        rd = (await call(c, "read_doc", {"name": ld["docs"][0]["name"], "max_chars": 800})).structured_content
        assert rd["text"] and rd["returned_chars"] <= 800 + 10
        assert (await call(c, "read_doc", {"name": "latest", "max_chars": 500})).structured_content["text"]
        # işler
        lj = (await call(c, "list_jobs")).structured_content
        assert lj["jobs"] == []
        # sonuç (kayıtlı vaka klasörü)
        mr = (await call(c, "get_mesh_result", {"case_dir": str(EX / "swirler_polyMesher" / "foamCase")})).structured_content
        assert mr["source"]["foam_case"] and mr["files"]
        # kalite (worker işi) - polyMesh klasörü
        q = (await call(c, "check_mesh_quality", {"case_path": str(POLYMESH), "metrics": ["of_non_orthogonality"],
                                                   "wait_sec": 15})).structured_content
        if "pending_job_id" in q:
            await wait_finished(c, q["pending_job_id"])
            q = (await call(c, "get_job_result", {"job_id": q["pending_job_id"]})).structured_content
        assert q["mesh"]["cells"] == 12 and q["metrics"][0]["id"] == "of_non_orthogonality"
        # kaynaklar
        t = (await c.read_resource("polymesher://docs/index")).contents[0].text
        assert "polymesher://docs/" in t
        nm = ld["docs"][0]["uri_name"]
        assert (await c.read_resource(f"polymesher://docs/{nm}")).contents[0].text
        assert (await c.read_resource("polymesher://release-notes/latest")).contents[0].text
        rv = si["polymesher"]["release_version"]
        assert (await c.read_resource(f"polymesher://release-notes/{rv}")).contents[0].text
        keys = json.loads((await c.read_resource("polymesher://cfg-keys")).contents[0].text)
        assert len(keys["entries"]) >= 110
        lf = (await c.read_resource("polymesher://log-format")).contents[0].text
        assert "POLYQUALITY" in lf and "[STAGE]" in lf
        qm = json.loads((await c.read_resource("polymesher://quality-metrics")).contents[0].text)
        assert "of_non_orthogonality" in qm["default_metrics"] and qm["metrics"]

    run_client(cfg, body)


def test_geometry_tools_with_fake_exe(mk):
    cfg = mk()

    async def body(c, server):
        r = (await call(c, "suggest_patches", {"step_path": "box.step"}, ok=False))
        assert "inspect_geometry" in text_of(r)
        g = (await call(c, "inspect_geometry", {"step_path": "box.step", "wait_sec": 15})).structured_content
        assert g["cached"] is False and g["n_faces"] == 6 and g["bbox"] == [0, 0, 0, 3, 2, 2]
        assert g["suggested_sizes"]["maxSize"] == pytest.approx(3 / 40, rel=1e-3)
        g2 = (await call(c, "inspect_geometry", {"step_path": "box.step"})).structured_content
        assert g2["cached"] is True and g2["step_sha256"] == g["step_sha256"]
        sp = (await call(c, "suggest_patches", {"step_path": "box.step", "mode": "faces",
                                                 "names": ["inlet", "outlet"]})).structured_content
        assert sp["patch_lines"] and sp["mode"] == "faces"
        # kimlik dosyası ile MATCH
        (cfg.work_dir / "ids.txt").write_text("1 inlet_face\n", encoding="utf-8")
        g3 = (await call(c, "inspect_geometry", {"step_path": "box.step", "face_identities_path": "ids.txt",
                                                  "wait_sec": 15})).structured_content
        assert g3["match"] is not None

    run_client(cfg, body)


# ============================================================================================ hata yolları
def test_error_paths(mk):
    cfg = mk()

    async def body(c, server):
        for name, args, needle in (
            ("read_cfg", {"cfg_path": "yok.cfg"}, "Bulunamadı"),
            ("read_cfg", {"cfg_path": "/etc/passwd"}, "izin verilen"),
            ("get_job", {"job_id": "20200101-000000-0000"}, "bulunamadı"),
            ("get_job", {"job_id": "../../etc"}, "Geçersiz iş kimliği"),
            ("wait_job", {"job_id": "xx"}, "Geçersiz"),
            ("tail_job_log", {"job_id": "20200101-000000-0000"}, "bulunamadı"),
            ("cancel_job", {"job_id": "20200101-000000-0000"}, "bulunamadı"),
            ("validate_cfg", {}, "tam olarak biri"),
            ("validate_cfg", {"cfg_text": "geometry a.step", "cfg_path": "x.cfg"}, "tam olarak biri"),
            ("start_mesh_job", {"cfg_path": "yok.cfg"}, "Bulunamadı"),
            ("get_mesh_result", {}, "tam olarak biri"),
            ("get_mesh_result", {"job_id": "20200101-000000-0000", "include": ["x"]}, "Geçersiz include"),
            ("cfg_key_reference", {"category": "yok"}, "kategori"),
            ("read_doc", {"name": "yok_belge"}, "bulunamadı"),
            ("create_cfg", {"path": "/tmp/disarida.cfg", "geometry": "a.step"}, "izin verilen"),
            ("prepare_case", {"source_cfg": "yok.cfg", "dest_name": "../x"}, "Hedef ad"),
            ("inspect_geometry", {"step_path": "yok.step"}, "Bulunamadı"),
            ("check_mesh_quality", {"case_path": "yok"}, "Bulunamadı"),
            ("check_yplus", {}, "ikisinden biri"),
            ("check_yplus", {"case_path": "yok"}, "Bulunamadı"),
            ("check_yplus", {"speed_m_s": 50}, "length_m"),
            ("check_yplus", {"speed_m_s": 50, "length_m": 0.02}, "sıcaklık ve basınç"),
            ("diff_cfg", {"a": "yok.cfg", "b": "yok2.cfg"}, "Bulunamadı"),
        ):
            r = await call(c, name, args, ok=False)
            assert needle.lower() in text_of(r).lower(), (name, text_of(r))
        # salt okunur örneğe yazma
        r = await call(c, "edit_cfg", {"cfg_path": str(EX / "sektor_polyMesher" / "mesh.cfg"), "set": {"maxSize": 2}}, ok=False)
        assert "salt okunur" in text_of(r) or "yazılamaz" in text_of(r)
        # geçersiz argüman (şema)
        r = await c.call_tool("wait_job", {"job_id": "x", "timeout_sec": "çok"})
        assert r.is_error
        # kaynak hatası
        with pytest.raises(Exception):
            await c.read_resource("polymesher://docs/yok--belge")

    run_client(cfg, body)


def test_check_yplus_estimate_and_case(mk):
    cfg = mk()

    async def body(c, server):
        r = (await call(c, "check_yplus", {"speed_m_s": 50, "length_m": 0.02, "rho_kg_m3": 1.0, "mu_Pa_s": 1e-5})).structured_content
        assert r["kind"] == "yplus_estimate" and r["layers"] >= 10
        assert abs(r["h1_m"] - 2 * r["nu_m2_s"] / r["u_tau_m_s"]) < 1e-15
        r = (await call(c, "check_yplus", {"case_path": str(POLYMESH), "wait_sec": 25})).structured_content
        assert r["kind"] == "yplus" and r["yplus_source"] is None and r["patches"][0]["h1_um"]["p50"] > 0
        r = await call(c, "check_yplus", {"case_path": str(POLYMESH), "patches": ["yok"], "wait_sec": 25}, ok=False)
        assert "Duvar yaması yok" in text_of(r)

    run_client(cfg, body)


def test_unexpected_exception_maps_to_generic_tool_error(mk, monkeypatch):
    cfg = mk()
    from polymesher_mcp import knowledge

    def boom(*a, **k):
        raise RuntimeError("iç sır")
    monkeypatch.setattr(knowledge, "list_docs", boom)

    async def body(c, server):
        r = await call(c, "list_docs", ok=False)
        t = text_of(r)
        assert "beklenmeyen" in t.lower() and "iç sır" not in t

    run_client(cfg, body)


def test_start_blocked_on_missing_input_and_outside_refs(mk):
    cfg = mk()

    async def body(c, server):
        (cfg.work_dir / "bad.cfg").write_text("geometry yok.step\noutput openfoam foam\n", encoding="utf-8")
        r = await call(c, "start_mesh_job", {"cfg_path": "bad.cfg"}, ok=False)
        assert "girdi dosyası eksik" in text_of(r)
        (cfg.work_dir / "esc.cfg").write_text("geometry box.step\noutput openfoam /tmp/pm_disari_cikti\n", encoding="utf-8")
        r = await call(c, "start_mesh_job", {"cfg_path": "esc.cfg"}, ok=False)
        assert "köklerin dışındaki" in text_of(r) or "izin verilen" in text_of(r)
        # salt okunur kökte (örnek) başlatma reddedilir
        r = await call(c, "start_mesh_job", {"cfg_path": str(EX / "swirler_polyMesher" / "mesh.cfg")}, ok=False)
        assert "prepare_case" in text_of(r) or "yazılamaz" in text_of(r) or "eksik" in text_of(r)
        assert (await call(c, "list_jobs")).structured_content["jobs"] == []

    run_client(cfg, body)


# ============================================================================================ tam sahte akış
def _boxcfg(cfg, patches=True):
    return {"path": "box.cfg", "geometry": "box.step",
            "patches": [{"name": "inlet", "type": "inlet", "faces": [1]}, {"name": "outlet", "type": "outlet", "faces": [2]}]
            if patches else [], "params": {"layers_n": 3}, "layer_patches": ["walls"]}


def test_full_fake_mesh_flow(mk, fake_env):
    cfg = mk()
    fake_env(delay=0.02)

    async def body(c, server):
        cc = (await call(c, "create_cfg", _boxcfg(cfg))).structured_content
        assert Path(cc["path"]).is_file() and "geometry box.step" in cc["text"] and cc["validation"]["ok"], cc["validation"]
        r = await call(c, "create_cfg", _boxcfg(cfg), ok=False)
        assert "overwrite" in text_of(r)
        ec = (await call(c, "edit_cfg", {"cfg_path": "box.cfg", "set": {"maxNonOrtho": 65}, "dry_run": True})).structured_content
        assert ec["changed"] and ec["dry_run"] and "maxNonOrtho 65" in ec["text"]
        assert "maxNonOrtho 65" not in Path(cc["path"]).read_text()
        ec = (await call(c, "edit_cfg", {"cfg_path": "box.cfg", "set": {"maxNonOrtho": 65}})).structured_content
        assert Path(ec["backup_path"]).is_file() and "maxNonOrtho 65" in Path(cc["path"]).read_text()

        h = (await call(c, "start_mesh_job", {"cfg_path": "box.cfg", "label": "ilk", "diag_env": ["PM_DIAG"]})).structured_content
        jid = h["job_id"]
        assert h["state"] == "running" and "wait_job" in h["hint_tr"]
        assert h["outputs"]["foam_case"].endswith("foamCase") and Path(h["cfg_used"]).name.startswith("box.mcp_")
        assert any(e["key"] == "threads" for e in h["effective_changes"])
        # ikinci iş: max_jobs / kilit
        r = await call(c, "start_mesh_job", {"cfg_path": "box.cfg"}, ok=False)
        assert "en fazla" in text_of(r) or "çakış" in text_of(r)
        # wait_job döngüsü + ilerleme
        progress = []
        fin = None
        for _ in range(30):
            r = await c.call_tool("wait_job", {"job_id": jid, "timeout_sec": 3}, progress_callback=lambda p, t, m: _acc(progress, p, t, m))
            assert not r.is_error
            if r.structured_content["finished"]:
                fin = r.structured_content
                break
        assert fin and fin["state"] == "done" and fin["verdict"] in ("valid", "valid_limits_exceeded")
        assert fin["progress"] == 1.0 and fin["stages"] and fin["result_line"]
        assert progress, "ilerleme bildirimi gelmedi"
        gj = (await call(c, "get_job", {"job_id": jid, "log_tail": 40})).structured_content
        assert gj["state"] == "done" and gj["last_lines"] and gj["cfg_path"].endswith("box.cfg")
        # log
        tl = (await call(c, "tail_job_log", {"job_id": jid, "lines": 5})).structured_content
        assert len(tl["lines"]) == 5 and tl["next_from_line"] == tl["total_lines"] + 1
        st = (await call(c, "tail_job_log", {"job_id": jid, "filter": "stages", "lines": 100})).structured_content
        assert st["lines"] and all(x.lstrip().startswith("[STAGE]") for x in st["lines"])
        pg = (await call(c, "tail_job_log", {"job_id": jid, "from_line": 1, "lines": 3})).structured_content
        assert pg["first_line_no"] == 1 and pg["next_from_line"] == 4
        ct = (await call(c, "tail_job_log", {"job_id": jid, "contains": "RESULT", "lines": 10})).structured_content
        assert ct["lines"] and all("RESULT" in x for x in ct["lines"])
        assert (await c.read_resource(f"polymesher://jobs/{jid}/log")).contents[0].text.startswith("#")
        # sonuç
        mr = (await call(c, "get_mesh_result", {"job_id": jid})).structured_content
        assert mr["source"]["job_id"] == jid and mr["verdict"] == fin["verdict"] and mr["stages"]
        assert mr["files"]["polyMesh/points"]["exists"] and mr["run_record"]["cfg_text_available"]
        gr = (await call(c, "get_job_result", {"job_id": jid})).structured_content
        assert gr["verdict"] == mr["verdict"]
        # kalite (üretilen polyMesh üzerinde)
        q = (await call(c, "check_mesh_quality", {"case_path": mr["source"]["foam_case"], "metrics": ["of_skewness"],
                                                   "wait_sec": 20})).structured_content
        if "pending_job_id" in q:
            await wait_finished(c, q["pending_job_id"])
            q = (await call(c, "get_job_result", {"job_id": q["pending_job_id"]})).structured_content
        assert q["mesh"]["cells"] == 12
        # ikinci koşu + karşılaştırma
        await call(c, "edit_cfg", {"cfg_path": "box.cfg", "set": {"maxNonOrtho": 60}})
        h2 = (await call(c, "start_mesh_job", {"cfg_path": "box.cfg", "mode": "volume", "surface_reuse": "auto"})).structured_content
        assert h2["job_id"] != jid
        await wait_finished(c, h2["job_id"])
        cmp_ = (await call(c, "compare_runs", {"a": jid, "b": h2["job_id"]})).structured_content
        assert cmp_["a"]["label"] == jid and cmp_["b"]["label"] == h2["job_id"]
        assert any(x["key"] == "maxNonOrtho" for x in cmp_["cfg_diff"]["changed"])
        assert cmp_["delta"]["cells"] == 0
        dj = (await call(c, "diff_cfg", {"a": jid, "b": h2["job_id"]})).structured_content
        assert any(x["key"] == "maxNonOrtho" for x in dj["changed"])
        lj = (await call(c, "list_jobs", {"kind": "mesh"})).structured_content
        assert {x["job_id"] for x in lj["jobs"]} == {jid, h2["job_id"]} and all(x["verdict"] for x in lj["jobs"])
        # derin karşılaştırma işi
        cd = (await call(c, "compare_runs", {"a": jid, "b": h2["job_id"], "deep": True})).structured_content
        assert cd.get("deep_job_id") or cd.get("deep_error_tr")
        if cd.get("deep_job_id"):
            await wait_finished(c, cd["deep_job_id"], timeout=5)

    run_client(cfg, body)


async def _acc(lst, p, t, m):
    lst.append((p, t, m))


def test_surface_mode_and_cancel(mk, fake_env):
    cfg = mk()
    fake_env(delay=0.2, sleep=30)

    async def body(c, server):
        await call(c, "create_cfg", _boxcfg(cfg, patches=False))
        h = (await call(c, "start_mesh_job", {"cfg_path": "box.cfg", "mode": "surface", "threads": 99})).structured_content
        assert h["outputs"]["surface_vtk"] and h["outputs"]["foam_case"] is None
        assert any("sınırını" in w for w in h["warnings_tr"])
        t0 = time.monotonic()
        r = await call(c, "wait_job", {"job_id": h["job_id"], "timeout_sec": 500})
        dt = time.monotonic() - t0
        assert dt <= cfg.max_wait_sec + 2, dt
        s = r.structured_content
        assert s["finished"] is False and s["clamped_to_sec"] == cfg.max_wait_sec and s["state"] == "running"
        cj = (await call(c, "cancel_job", {"job_id": h["job_id"]})).structured_content
        assert cj["state"] == "cancelled"
        gj = (await call(c, "get_job", {"job_id": h["job_id"]})).structured_content
        assert gj["state"] == "cancelled" and "iptal" in gj["hint_tr"]
        # iptal sonrası yeni iş başlayabilir
        fake_env()  # (ortam yalnız yeni çocuğa etki eder)

    run_client(cfg, body)


def test_prepare_case_then_start(mk):
    cfg = mk()

    async def body(c, server):
        pc = (await call(c, "prepare_case", {"source_cfg": str(EX / "sektor_polyMesher" / "mesh.cfg"),
                                              "dest_name": "sektor_kopya"})).structured_content
        assert Path(pc["cfg_path"]).is_file() and Path(pc["dir"]).parent == cfg.work_dir
        r = await call(c, "prepare_case", {"source_cfg": str(EX / "sektor_polyMesher" / "mesh.cfg"),
                                            "dest_name": "sektor_kopya"}, ok=False)
        assert "zaten var" in text_of(r)
        # geometri kopyalanabildiyse validate temiz, değilse eksik raporlanır
        v = (await call(c, "validate_cfg", {"cfg_path": pc["cfg_path"]})).structured_content
        assert isinstance(v["ok"], bool)

    run_client(cfg, body)


# ============================================================================================ kırpma
def test_clip_helper():
    big = {"rows": [{"i": i, "t": "x" * 200} for i in range(5000)], "txt": "y" * 100_000, "small": 1}
    out = clip(big, 20_000)
    assert len(json.dumps(out, ensure_ascii=False)) <= 20_000 and out["truncated"] is True and out["small"] == 1
    assert clip({"a": 1}) == {"a": 1}
    lst = clip(list(range(100_000)), 5_000)
    assert lst["truncated"] and len(json.dumps(lst)) <= 5_000


def test_large_outputs_are_clipped(mk):
    cfg = mk()

    async def body(c, server):
        r = await call(c, "cfg_key_reference", {"limit": 300, "full_text": True})
        assert len(json.dumps(r.structured_content, ensure_ascii=False)) < 60_000
        assert r.structured_content["total"] >= 110
        r = await call(c, "read_doc", {"name": "latest", "max_chars": 40000})
        assert len(json.dumps(r.structured_content, ensure_ascii=False)) < 60_000

    run_client(cfg, body)


def test_no_stdout_writes(mk, capfd):
    cfg = mk()

    async def body(c, server):
        await call(c, "server_info")
        await call(c, "cfg_key_reference", {"query": "layers"})

    run_client(cfg, body)
    out = capfd.readouterr().out
    assert out == ""


def test_open_gui_spawns_detached(tmp_path, monkeypatch):
    """open_gui: GUI betiğini ayrı süreçte başlatır, verilen geometriyi argüman olarak geçirir; yanlış uzantıyı reddeder."""
    import asyncio, sys, time
    from pathlib import Path
    from mcp import Client
    from polymesher_mcp.config import load_config
    from polymesher_mcp.server import build_server
    stub = tmp_path / "gui_stub.py"
    marker = tmp_path / "acildi.txt"
    stub.write_text("import sys,os\nopen(%r,'w').write(' '.join(sys.argv[1:]) + '|' + os.environ.get('POLYMESHER',''))\n" % str(marker))
    monkeypatch.setenv("PM_MCP_GUI_SCRIPT", str(stub))
    work = tmp_path / "work"; work.mkdir()
    step = work / "a.step"; step.write_text("x")
    bad = work / "a.txt"; bad.write_text("x")
    cfg = load_config(["--repo", str(REPO), "--work-dir", str(work), "--state-dir", str(tmp_path / "st")])

    async def body():
        async with Client(build_server(cfg)) as c:
            r = await c.call_tool("open_gui", {"path": str(step)})
            assert not r.is_error, r.content
            sc = r.structured_content
            assert sc["pid"] > 0 and sc["opened"].endswith("a.step")
            r2 = await c.call_tool("open_gui", {"path": str(bad)})
            assert r2.is_error
    asyncio.run(body())
    for _ in range(50):
        if marker.exists():
            break
        time.sleep(0.1)
    txt = marker.read_text()
    assert txt.split("|")[0].endswith("a.step") and txt.split("|")[1]


def test_gui_command_channel(tmp_path):
    """gui_command: aktif.json'daki kanala istek yazar, aynı id'li yanıtı döndürür; arayüz yoksa anlaşılır hata."""
    import asyncio, json, os, threading, time
    from mcp import Client
    from polymesher_mcp.config import load_config
    from polymesher_mcp.server import build_server
    work = tmp_path / "work"; work.mkdir()
    st = tmp_path / "st"
    cfg = load_config(["--repo", str(REPO), "--work-dir", str(work), "--state-dir", str(st)])
    kanal = st / "gui" / str(os.getpid()); kanal.mkdir(parents=True)

    async def yok():
        async with Client(build_server(cfg)) as c:
            r = await c.call_tool("gui_command", {"action": "status"})
            assert r.is_error
    asyncio.run(yok())

    (st / "gui" / "aktif.json").write_text(json.dumps({"pid": os.getpid(), "kanal": str(kanal)}))
    dur = {"stop": False}

    def sahte_gui():                      # gui_launcher.poll() davranışının taklidi
        while not dur["stop"]:
            p = kanal / "istek.json"
            if p.exists():
                req = json.loads(p.read_text()); p.unlink()
                res = {"id": req["id"], "ok": True, "result": {"current_task": req.get("task") or "zones"}}
                (kanal / "yanit.json").write_text(json.dumps(res))
            time.sleep(0.05)
    th = threading.Thread(target=sahte_gui, daemon=True); th.start()

    async def var():
        async with Client(build_server(cfg)) as c:
            r = await c.call_tool("gui_command", {"action": "select_task", "task": "surface"})
            assert not r.is_error, r.content
            assert r.structured_content["current_task"] == "surface"
            r2 = await c.call_tool("gui_command", {"action": "select_task"})
            assert r2.is_error
    try:
        asyncio.run(var())
    finally:
        dur["stop"] = True
