"""Geometri (MitCad) motoru: belge okuma, betik üretimi, sahte mitcad-cli ile güncelleme/düzenleme akışı ve
(MTAGWB_MITCAD_DIR verilirse) gerçek mitcad-cli ile uçtan uca güncelleme."""
import json
import math
import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_engines_common import CellType, make_cell, make_ctx, settings, write_exe  # noqa: E402

from workbench.engines import geometry_mitcad as gm  # noqa: E402
from workbench.engines.base import EngineError  # noqa: E402
from workbench.engines.geometry_mitcad import MitCadEngine  # noqa: E402

DOC = {
    "format": "mitcad", "version": 2, "units": {"length": "mm", "angle": "deg"},
    "parameters": [
        {"name": "genislik", "expression": "60 mm", "unit": "mm", "value": 60.0, "comment": "kullanıcı"},
        {"name": "d2", "expression": "40 mm", "unit": "mm", "value": 40.0, "comment": "Sketch1 height", "owner": "F1"},
        {"name": "aci", "expression": "30 deg", "unit": "deg", "value": math.radians(30.0), "owner": "F2"},
        {"name": "adet", "expression": "4", "unit": "", "value": 4.0, "favorite": True, "owner": "F3"},
        {"name": "etiket", "expression": "'A'", "type": "text", "value": "A"},
    ],
    "features": [],
}

FAKE_CLI = r'''
import json, sys, pathlib
a = sys.argv[1:]
log = pathlib.Path(__file__).with_name("calls.jsonl")
log.open("a").write(json.dumps(a) + "\n")
mode = a[0]
if mode == "run":
    script = json.load(open(a[1]))
    doc = json.load(open(a[a.index("--open") + 1]))
    names = {p["name"] for p in doc["parameters"]}
    for c in script:
        if c["cmd"] == "set_parameter" and c["name"] not in names:
            sys.stderr.write("no parameter " + c["name"] + "\n"); sys.exit(1)
    fail = any(c.get("name") == "genislik" and c.get("expression", "").startswith("999") for c in script)
    for c in script:
        if c["cmd"] == "export":
            nf = doc.get("named_faces") or []
            faces = "".join("#%d=ADVANCED_FACE('%s',(#1),#2,.T.);\n" % (i + 10, e["name"]) for i, e in enumerate(nf)
                            if e.get("status", "ok") not in ("lost", "empty"))
            for nm in doc.get("step_only_names") or []:
                faces += "#99=ADVANCED_FACE('%s',(#1),#2,.T.);\n" % nm
            open(c["path"], "w").write("ISO-10303-21;\n/* " + json.dumps(script) + " */\nDATA;\n" + faces
                                       + "ENDSEC;\nEND-ISO-10303-21;\n")
    feats = [{"name": "Extrude1", "status": "ok", "error": None, "suppressed": False},
             {"name": "Fillet1", "status": "error" if fail else "ok",
              "error": "the body has no edge E{x}" if fail else None, "suppressed": False}]
    rep_nf = [{"name": e["name"], "status": e.get("status", "ok"),
               "faces": 0 if e.get("status", "ok") in ("lost", "empty") else e.get("faces", 1), "members": []}
              for e in doc.get("named_faces") or []]
    extra = {"named_faces": rep_nf} if rep_nf else {}
    print(json.dumps({"report": {**extra, "bodies": [
        {"uid": "F2.b0", "name": "Body1", "kind": "solid", "volume": 1000.0, "area": 600.0, "faces": 6,
         "bbox": {"min": [0, 0, 0], "max": [10, 20, 5]}},
        {"uid": "F4.b0", "name": "Body2", "kind": "solid", "volume": 500.0, "area": 300.0, "faces": 6,
         "bbox": {"min": [-5, 0, 0], "max": [0, 10, 30]}}],
        "timeline": {"features": feats, "marker": 2}},
        "properties": {"bodies": [{"uid": "F2.b0", "mass": 0.00785}, {"uid": "F4.b0", "mass": None}]}}, indent=2))
elif mode == "import":
    out = a[a.index("--save") + 1]
    json.dump({"format": "mitcad", "version": 2, "parameters": [], "features": [{"uid": "F1", "type": "base"}]},
              open(out, "w"))
    print("Bodies: 1")
else:
    sys.stderr.write("usage\n"); sys.exit(2)
'''


@pytest.fixture
def tools(tmp_path):
    root = tmp_path / "mitcad"
    write_exe(root / "uygulama" / "bin" / "mitcad-cli", FAKE_CLI)
    write_exe(root / "uygulama" / "bin" / "mitcad", "import sys, time\ntime.sleep(0.2)\n")
    return root


def _doc(tmp_path) -> Path:
    d = tmp_path / "hucre"
    d.mkdir(exist_ok=True)
    p = d / gm.DOC_NAME
    p.write_text(json.dumps(DOC, indent=2), encoding="utf-8")
    return p


def _calls(root):
    f = root / "uygulama" / "bin" / "calls.jsonl"
    return [json.loads(x) for x in f.read_text().splitlines()] if f.is_file() else []


# ------------------------------------------------------------------------------------------- belge / betik
def test_read_parameters_units_angles_and_exposure(tmp_path):
    ps = {p["key"]: p for p in gm.read_mitcad_parameters(_doc(tmp_path))}
    assert set(ps) == {"genislik", "d2", "aci", "adet"}            # metin parametresi akışa girmez
    assert ps["aci"]["unit"] == "deg" and ps["aci"]["value"] == pytest.approx(30.0)   # radyan -> derece
    assert ps["genislik"]["exposed"] and ps["genislik"]["user"]        # kullanıcı parametresi yayınlanır
    assert not ps["d2"]["exposed"]                                     # özelliğin ölçüsü: yayınlanmaz
    assert ps["adet"]["exposed"] and ps["adet"]["kind"] == "scalar"    # favori


def test_not_a_mitcad_file(tmp_path):
    p = tmp_path / "x.mitcad"
    p.write_text('{"schema": "persistcad/1"}')
    with pytest.raises(EngineError):
        gm.read_mitcad_parameters(p)


def test_set_commands_use_units_and_skip_unknown(tmp_path):
    units = gm.parameter_units(_doc(tmp_path))
    log = []
    cmds = gm.set_commands({"genislik": 75, "aci": 12.5, "adet": 6, "yok": 1}, units, log.append)
    assert {"cmd": "set_parameter", "name": "genislik", "expression": "75 mm"} in cmds
    assert {"cmd": "set_parameter", "name": "aci", "expression": "12.5 deg"} in cmds
    assert {"cmd": "set_parameter", "name": "adet", "expression": "6"} in cmds
    assert not any(c["name"] == "yok" for c in cmds) and any("yok" in s for s in log)


def test_create_document_and_owned_settings(tmp_path):
    p = gm.create_document(tmp_path / "c")
    data = json.loads(p.read_text())
    assert data["format"] == "mitcad" and data["features"] == []
    p.write_text(json.dumps(DOC))
    assert gm.create_document(tmp_path / "c") == p and json.loads(p.read_text())["parameters"]   # üzerine yazmaz
    st = gm.owned_settings(p)
    assert st["mitcad"] == str(p) and st["mitcad_owned"]


def test_import_mitcad_copies_and_backs_up(tmp_path):
    src = _doc(tmp_path)
    dst_dir = tmp_path / "dp0"
    gm.create_document(dst_dir)
    out = gm.import_document(dst_dir, src)
    assert out.name == gm.DOC_NAME and json.loads(out.read_text())["parameters"]
    assert list(dst_dir.glob("geometri_*.mitcad.bak"))
    with pytest.raises(EngineError):
        gm.import_document(dst_dir, tmp_path / "yok.step")
    bad = tmp_path / "a.xyz"
    bad.write_text("x")
    with pytest.raises(EngineError):
        gm.import_document(dst_dir, bad)


def test_import_step_through_cli(tmp_path, tools):
    step = tmp_path / "parca.step"
    step.write_text("ISO-10303-21;\nEND-ISO-10303-21;\n")
    out = gm.import_step_document(tmp_path / "dp0", step, settings(mitcad_dir=str(tools)))
    assert json.loads(out.read_text())["features"][0]["type"] == "base"
    assert (tmp_path / "dp0" / "kaynak_parca.step").is_file()
    assert _calls(tools)[-1][0] == "import"


def test_summarize_failed_features_and_metrics():
    rep = {"report": {"bodies": [{"uid": "a", "volume": 2.0, "area": 3.0, "bbox": {"min": [0, 0, 0], "max": [1, 2, 3]}}],
                      "timeline": {"features": [{"name": "F", "status": "error", "error": "x"},
                                                {"name": "S", "status": "error", "suppressed": True}]}},
           "properties": {"bodies": [{"uid": "a", "mass": 0.5}]}}
    bodies, m, failed, _w = gm.summarize(rep)
    assert m["mass_g"] == pytest.approx(500.0) and m["bbox_z_mm"] == 3.0
    assert failed == ["F: x"] and m["n_features_failed"] == 1.0


# ------------------------------------------------------------------------------------------- motor
def test_registry_template_and_settings(monkeypatch):
    monkeypatch.delenv("MTAGWB_FAKE_ENGINES", raising=False)
    from workbench.core.registry import TEMPLATES, TOOLBOX, CellType as CT
    from workbench.core.settings import WorkbenchSettings
    from workbench.engines import default_registry
    t = TEMPLATES["geometry_mitcad"]
    assert t.engine_ids[CT.GEOMETRY] == "mitcad" and TEMPLATES["geometry"].engine_ids[CT.GEOMETRY] == "persistcad"
    assert "geometry_mitcad" in [x for _, ids in TOOLBOX for x in ids]
    assert isinstance(default_registry().get("mitcad"), MitCadEngine)
    assert default_registry(fake=True).get("mitcad")                 # sahte motorlarla da açılır
    assert hasattr(WorkbenchSettings(), "mitcad_dir")


def test_update_runs_script_and_publishes_metrics(tmp_path, tools):
    doc = _doc(tmp_path)
    cell = make_cell(engine_id="mitcad", settings={"mitcad": str(doc), "overrides": {"genislik": 70}})
    ctx = make_ctx(cell, tmp_path / "dp1", params={"aci": 15}, tool_settings=settings(mitcad_dir=str(tools)))
    eng = MitCadEngine()
    assert eng.validate(ctx) == []
    r = eng.update(ctx)
    assert r.ok, r.message
    step = Path(r.outputs["step"])
    assert step.is_file() and r.outputs["named_selections"] == []
    script = json.loads((ctx.workdir / gm.SCRIPT).read_text())
    assert {"cmd": "set_parameter", "name": "genislik", "expression": "70 mm"} in script
    assert {"cmd": "set_parameter", "name": "aci", "expression": "15 deg"} in script
    assert script[-1]["cmd"] == "export" and script[-1]["visible"] is True
    argv = _calls(tools)[-1]
    assert argv[:2] == ["run", str(ctx.workdir / gm.SCRIPT)] and "--save" not in argv    # belge değişmez
    assert r.out_params["n_bodies"] == 2.0 and r.out_params["volume_mm3"] == 1500.0
    assert r.out_params["bbox_x_mm"] == 15.0 and r.out_params["bbox_z_mm"] == 30.0
    assert r.out_params["mass_g"] == pytest.approx(7.85)
    assert json.loads(doc.read_text()) == DOC
    outs = [p for p in eng.available_parameters(make_ctx(make_cell(settings=cell.settings, outputs=r.outputs),
                                                         tmp_path)) if p["direction"] == "output"]
    assert {p["key"] for p in outs} >= {"volume_mm3", "n_bodies", "mass_g"}


def _named_update(tmp_path, tools, named, step_only=()):
    doc = _doc(tmp_path)
    d = json.loads(doc.read_text())
    d["named_faces"], d["step_only_names"] = named, list(step_only)
    doc.write_text(json.dumps(d))
    cell = make_cell(engine_id="mitcad", settings={"mitcad": str(doc)})
    ctx = make_ctx(cell, tmp_path / "dp1", tool_settings=settings(mitcad_dir=str(tools)))
    r = MitCadEngine().update(ctx)
    assert r.ok, r.message
    return r, ctx


def test_named_faces_come_through_with_statuses(tmp_path, tools):
    r, ctx = _named_update(tmp_path, tools, [{"name": "inlet", "faces": 2}, {"name": "outlet"},
                                             {"name": "wall", "status": "partial"}])
    assert r.outputs["named_selections"] == [{"name": "inlet", "kind": "face", "status": "Ok"},
                                             {"name": "outlet", "kind": "face", "status": "Ok"},
                                             {"name": "wall", "kind": "face", "status": "Partial"}]
    assert r.out_params["n_named_selections"] == 3.0 and r.outputs["metrics"]["n_named_selections"] == 3.0
    assert any(k == "n_named_selections" for k, _l, _u in gm.METRIC_PARAMS)


def test_named_face_lost_is_warned(tmp_path, tools):
    msgs = []
    doc = _doc(tmp_path)
    d = json.loads(doc.read_text())
    d["named_faces"] = [{"name": "inlet"}, {"name": "outlet", "status": "lost"}]
    doc.write_text(json.dumps(d))
    cell = make_cell(engine_id="mitcad", settings={"mitcad": str(doc)})
    ctx = make_ctx(cell, tmp_path / "dp1", tool_settings=settings(mitcad_dir=str(tools)))
    ctx.log = msgs.append
    r = MitCadEngine().update(ctx)
    ns = {n["name"]: n["status"] for n in r.outputs["named_selections"]}
    assert ns == {"inlet": "Ok", "outlet": "Lost"}
    assert any(m.startswith("UYARI") and "outlet" in m for m in msgs)


def test_named_face_only_in_step_is_ok(tmp_path, tools):
    r, _ctx = _named_update(tmp_path, tools, [{"name": "inlet"}], step_only=["wall_x"])
    assert [(n["name"], n["status"]) for n in r.outputs["named_selections"]] == [("inlet", "Ok"), ("wall_x", "Ok")]
    assert r.out_params["n_named_selections"] == 2.0


def test_named_face_renamed_is_ok_with_note(tmp_path, tools):
    msgs = []
    doc = _doc(tmp_path)
    d = json.loads(doc.read_text())
    d["named_faces"] = [{"name": "inlet", "status": "renamed"}]
    doc.write_text(json.dumps(d))
    cell = make_cell(engine_id="mitcad", settings={"mitcad": str(doc)})
    ctx = make_ctx(cell, tmp_path / "dp1", tool_settings=settings(mitcad_dir=str(tools)))
    ctx.log = msgs.append
    r = MitCadEngine().update(ctx)
    assert r.outputs["named_selections"] == [{"name": "inlet", "kind": "face", "status": "Ok"}]
    assert "NOT: 'inlet' yüzleri yeniden adlandırılmış yüzlerden bulundu" in msgs


def test_update_fails_on_feature_error_unless_allowed(tmp_path, tools):
    doc = _doc(tmp_path)
    ts = settings(mitcad_dir=str(tools))
    cell = make_cell(engine_id="mitcad", settings={"mitcad": str(doc)})
    r = MitCadEngine().update(make_ctx(cell, tmp_path / "w", params={"genislik": 999}, tool_settings=ts))
    assert not r.ok and "Fillet1" in r.message
    cell.settings["allow_feature_errors"] = True
    r = MitCadEngine().update(make_ctx(cell, tmp_path / "w", params={"genislik": 999}, tool_settings=ts))
    assert r.ok and r.out_params["n_features_failed"] == 1.0


def test_validate_messages(tmp_path):
    eng = MitCadEngine()
    ctx = make_ctx(make_cell(engine_id="mitcad"), tmp_path, tool_settings=settings(mitcad_dir=str(tmp_path)))
    assert any("seçilmedi" in m for m in eng.validate(ctx))
    ctx = make_ctx(make_cell(engine_id="mitcad", settings={"mitcad": str(_doc(tmp_path))}), tmp_path,
                   tool_settings=settings(mitcad_dir=str(tmp_path / "yok")))
    assert any("mitcad-cli" in m for m in eng.validate(ctx))


def test_step_passthrough_from_external_data(tmp_path):
    step = tmp_path / "dis.step"
    step.write_text("ISO-10303-21;")
    up = make_cell(uid="B1", type=CellType.EXTERNAL_DATA, outputs={"step": str(step), "named_selections": [{"name": "inlet"}]})
    ctx = make_ctx(make_cell(engine_id="mitcad"), tmp_path / "w", inputs=[up], tool_settings=settings())
    r = MitCadEngine().update(ctx)
    assert r.ok and Path(r.outputs["step"]).read_text() == "ISO-10303-21;"
    assert r.outputs["named_selections"] == [{"name": "inlet"}]


def test_edit_passes_changed_values_and_collects_saved_document(tmp_path, tools):
    doc = _doc(tmp_path)
    cell = make_cell(engine_id="mitcad", settings={"mitcad": str(doc), "overrides": {"genislik": 60}})
    ctx = make_ctx(cell, doc.parent, params={"aci": 45}, tool_settings=settings(mitcad_dir=str(tools)))
    eng = MitCadEngine()
    proc = eng.edit(ctx)
    proc.wait(timeout=10)
    log = "\n".join(ctx.lines)
    assert "--set aci=45" in log and "genislik=" not in log         # belgeyle aynı değer gönderilmez
    assert eng.collect_edit(ctx) is None and not eng.edit_changed(ctx)   # kaydedilmedi
    time.sleep(0.05)
    data = json.loads(doc.read_text())
    data["parameters"][0].update({"expression": "80 mm", "value": 80.0})
    doc.write_text(json.dumps(data, indent=2))
    os.utime(doc, (time.time() - 5, time.time() - 5))               # "settled"
    assert eng.edit_changed(ctx)
    new = eng.collect_edit(ctx)
    assert new["param_values"]["genislik"] == 80.0 and new["parameters_snapshot"]
    assert eng.collect_edit(ctx) is None                             # aynı kayıt iki kez işlenmez
    eng.end_edit(ctx)
    assert not eng.stamp_path(ctx).exists()


# ------------------------------------------------------------------------------------------- gerçek mitcad-cli
REAL = os.environ.get("MTAGWB_MITCAD_DIR", "")
BOSS = Path(os.environ.get("MTAGWB_MITCAD_SRC", "")) / "tools" / "cli" / "tests" / "v1_boss.mitcad"


@pytest.mark.mitcad_real
@pytest.mark.skipif(not (REAL and os.path.isfile(gm.cli_path(settings(mitcad_dir=REAL))) and BOSS.is_file()),
                    reason="gerçek mitcad-cli yok (MTAGWB_MITCAD_DIR, MTAGWB_MITCAD_SRC)")
def test_real_cli_update(tmp_path):
    doc = tmp_path / "dp0" / gm.DOC_NAME
    gm.import_document(tmp_path / "dp0", BOSS)                     # sürüm 1 belge: MitCad okur
    ts = settings(mitcad_dir=REAL)
    eng = MitCadEngine()
    cell = make_cell(engine_id="mitcad", settings={"mitcad": str(doc)})
    r = eng.update(make_ctx(cell, tmp_path / "dp0", tool_settings=ts))
    assert r.ok, r.message
    v0 = r.out_params["volume_mm3"]
    assert v0 > 0 and r.out_params["bbox_z_mm"] == pytest.approx(30.0)
    assert b"ADVANCED_FACE" in Path(r.outputs["step"]).read_bytes()
    r2 = eng.update(make_ctx(cell, tmp_path / "dp1", params={"d1": 80}, tool_settings=ts))
    assert r2.ok, r2.message
    assert r2.out_params["bbox_x_mm"] == pytest.approx(80.0) and r2.out_params["volume_mm3"] > v0
    # özellik hatası (dolgu kenarı kayboldu) hücreyi başarısız yapar
    r3 = eng.update(make_ctx(cell, tmp_path / "dp2", params={"d3": 35}, tool_settings=ts))
    assert not r3.ok and "Fillet1" in r3.message
    step = tmp_path / "dp0" / "geometry.step"
    imp = gm.import_step_document(tmp_path / "imp", step, ts)
    assert json.loads(imp.read_text())["features"][0]["type"] == "base"


def test_swirler_designer_feeds_mitcad_geometry(tmp_path):
    """persistCAD araç kutusundan kalktı: Swirler Designer → Geometri (MitCad) CFD STEP'ini olduğu gibi geçirir."""
    from workbench.engines import fake as F
    step = tmp_path / "cfd.step"
    step.write_text(F.fake_cylinder_step(5.0, 10.0))
    sw = make_cell("S1", CellType.SWIRLER_DESIGN, "swirler_design", outputs={"cfd_step": str(step)})
    eng = MitCadEngine()
    assert eng.accepts(sw)
    cell = make_cell(engine_id="mitcad")
    ctx = make_ctx(cell, tmp_path / "geo", inputs=[sw], tool_settings=settings(mitcad_dir=str(tmp_path / "yok")))
    assert eng.validate(ctx) == []                       # mitcad-cli gerekmez
    res = eng.update(ctx)
    assert res.ok and res.outputs["source"] == "swirler"
    assert Path(res.outputs["step"]).read_text() == step.read_text()
    with pytest.raises(EngineError, match="Swirler"):
        eng.import_step(ctx, str(step))
    assert [p["key"] for p in eng.available_parameters(ctx)] == ["volume_mm3", "n_named_selections"]
    empty = make_ctx(make_cell(engine_id="mitcad"), tmp_path / "g2",
                     inputs=[make_cell("S2", CellType.SWIRLER_DESIGN, "swirler_design")])
    assert "CFD STEP" in eng.validate(empty)[0]
