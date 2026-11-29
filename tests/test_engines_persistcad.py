import json
import os
import shutil
import sys
import threading

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_engines_common import CellType, PERSISTCAD, make_cell, make_ctx, settings, write_exe  # noqa: E402

from workbench.engines.geometry_persistcad import (PersistCadEngine, eval_expr, extract_json,  # noqa: E402
                                                    params_from_save_json, read_pcad_parameters)

SAMPLES = PERSISTCAD / "samples"
pytestmark = pytest.mark.skipif(not SAMPLES.is_dir(), reason="persistcad başvuru kopyası yok")

MKAPP = '''
import json, sys, pathlib
a = sys.argv[1:]
log = pathlib.Path(__file__).with_name("calls.jsonl")
log.open("a").write(json.dumps({"tool": "pc_mkapp", "argv": a}) + "\\n")
doc = json.load(open(a[0]))
base = a[2]
json.dump({"schema": "persistcad-app/1", "appName": "geometry", "document": doc}, open(base + ".pcapp", "w"))
'''
RUNNER = '''
import json, sys, pathlib
a = sys.argv[1:]
log = pathlib.Path(__file__).with_name("calls.jsonl")
log.open("a").write(json.dumps({"tool": "runner", "argv": a}) + "\\n")
if not a or not a[0].endswith(".pcapp"):
    sys.stderr.write("Uygulama yuklenemedi: .pcapp bekleniyor\\n"); sys.exit(1)
app = json.load(open(a[0]))
names = {p["name"] for p in app["document"]["parameters"]}
sets = {}
i = 1
step = None
while i < len(a):
    if a[i] == "--set":
        k, v = a[i + 1].split("=", 1)
        if k not in names:
            sys.stderr.write("Bilinmeyen parametre: " + k + "\\n"); sys.exit(1)
        sets[k] = v; i += 2
    elif a[i] == "--export-step":
        step = a[i + 1]; i += 2
    else:
        i += 1
if "--validate-only" in a:
    print(json.dumps({"app": "geometry", "volumeMm3": 1234.5, "bbox": {"xmin": 0, "xmax": 10, "ymin": 0, "ymax": 20, "zmin": -1, "zmax": 4},
                      "bodies": [{"name": "Gov1", "volumeMm3": 1000.0, "massG": 7.85}, {"name": "Gov2", "volumeMm3": 234.5, "massG": 1.0}],
                      "acceptable": False}))
    sys.exit(2)
if step:
    open(step, "w").write("ISO-10303-21;\\n/* " + json.dumps(sets) + " */\\nEND-ISO-10303-21;\\n")
    sys.stderr.write("STEP yazildi: " + step + "\\n")
if "--named-selections" in a:
    print(json.dumps({"ok": True, "selections": [
        {"name": "Giris", "id": "ns1", "status": "Ok", "statusLabel": "Tamam", "faces": ["Extrude1.end"], "bodies": []},
        {"name": "Cikis", "id": "ns2", "status": "Lost", "statusLabel": "Kayip", "faces": [], "bodies": []}]}, indent=2))
'''
GUI = '''
import json, sys, os, pathlib
a = sys.argv[1:]
log = pathlib.Path(__file__).with_name("calls.jsonl")
log.open("a").write(json.dumps({"tool": "persistcad", "argv": a, "save_to": os.environ.get("DESIGNLOOP_SAVE_TO")}) + "\\n")
doc = json.load(open(a[0]))
for p in doc["parameters"]:
    if p["name"] == "W":
        p["expr"] = "95"
json.dump(doc, open(a[0], "w"))
json.dump({"schema": "designloop-oscarcad/1", "saved_at": "2026-11-28T10:00:00.000", "pcad": a[0], "parameters": [
    {"name": p["name"], "expr": p["expr"], "value": 95.0 if p["name"] == "W" else 1.0, "kind": p["kind"], "min": None,
     "max": None, "description": "", "label": "", "group": "g", "step": 0, "exposed": True} for p in doc["parameters"]]},
    open(os.environ["DESIGNLOOP_SAVE_TO"], "w"))
'''


@pytest.fixture
def tools(tmp_path):
    root = tmp_path / "persistCAD"
    b = root / "build-clang64" / "bin"
    write_exe(b / "pc_mkapp", MKAPP)
    write_exe(b / "persistcad_runner", RUNNER)
    write_exe(b / "persistcad", GUI)
    return root


def calls(root):
    p = root / "build-clang64" / "bin" / "calls.jsonl"
    return [json.loads(l) for l in p.read_text().splitlines()] if p.exists() else []


def test_read_pcad_parameters_bracket():
    ps = {p["key"]: p for p in read_pcad_parameters(SAMPLES / "bracket.pcad")}
    assert ps["W"]["value"] == 80.0 and ps["W"]["unit"] == "mm" and ps["W"]["exposed"]
    assert ps["Lbore"]["value"] == pytest.approx(20 + 8 - 4)     # "Hb + T - 4" değerlendirilir
    assert ps["Lbore"]["expression"] == "Hb + T - 4" and not ps["E"]["exposed"]
    assert ps["T"]["min"] == 0.2 and ps["T"]["group"] == "Plaka"


def test_read_pcad_parameters_flange_kinds():
    ps = read_pcad_parameters(SAMPLES / "model_flange.pcad")
    assert {p["key"] for p in ps} >= {"Do", "Di", "H", "N", "Dbc"}
    by = {p["key"]: p for p in ps}
    assert by["N"]["kind"] == "count" and by["N"]["unit"] == ""
    assert all(isinstance(p["value"], float) for p in ps)


def test_eval_expr_safe():
    assert eval_expr("2*(3+4)", {}) == 14
    assert eval_expr("sqrt(a)+pi", {"a": 4}) == pytest.approx(2 + 3.14159265358979)
    with pytest.raises(ValueError):
        eval_expr("__import__('os').system('x')", {})
    with pytest.raises(ValueError):
        eval_expr("a/0", {"a": 1})


def test_extract_json_with_stderr_noise():
    lines = ["STEP yazıldı: /x/y.step", "{", '  "ok": true,', '  "selections": []', "}"]
    assert extract_json(lines) == {"ok": True, "selections": []}
    assert extract_json(["yok"]) is None


def test_update_command_lines_and_outputs(tools, tmp_path):
    pcad = tmp_path / "bracket.pcad"
    shutil.copy(SAMPLES / "bracket.pcad", pcad)
    cell = make_cell(type=CellType.GEOMETRY, settings={"pcad": str(pcad)})
    wd = tmp_path / "A1"
    ctx = make_ctx(cell, wd, params={"W": 120.0, "T": 4, "Yok": 1.0}, tool_settings=settings(persistcad_dir=str(tools)))
    eng = PersistCadEngine()
    assert eng.validate(ctx) == []
    r = eng.update(ctx)
    assert r.ok, r.message
    cs = calls(tools)
    mk, run, val = cs[0], cs[1], cs[2]
    # .pcad -> .pcapp (runner .pcad kabul etmez)
    assert mk["tool"] == "pc_mkapp"
    assert mk["argv"][0].endswith("model.pcad") and mk["argv"][1].endswith("persistcad_runner")
    assert mk["argv"][2].endswith("app") and "--no-exe" in mk["argv"]
    # runner: .pcapp + --set + --export-step + --named-selections
    a = run["argv"]
    assert a[0].endswith("app.pcapp")
    assert a[1:5] == ["--set", "W=120", "--set", "T=4"]
    assert "Yok=1" not in " ".join(a)
    assert a[a.index("--export-step") + 1].endswith("geometry.step")
    assert a[-1] == "--named-selections"
    assert "--validate-only" in val["argv"]
    o = r.outputs
    assert os.path.getsize(o["step"]) > 0 and '"W": "120"' in open(o["step"]).read()
    assert [s["name"] for s in o["named_selections"]] == ["Giris", "Cikis"]
    assert o["named_selections"][0] == {"name": "Giris", "kind": "face", "status": "Ok"}
    assert o["metrics"]["n_bodies"] == 2.0 and o["metrics"]["volume_mm3"] == 1234.5
    assert o["metrics"]["bbox_z_mm"] == 5.0 and r.out_params["mass_g"] == pytest.approx(8.85)
    assert "Cikis" in r.message                      # Lost seçim uyarısı
    # kullanıcının özgün .pcad'i değişmedi, çalışma kopyası var
    assert open(pcad).read() == open(SAMPLES / "bracket.pcad").read()
    assert (wd / "model.pcad").is_file()


def test_update_fails_cleanly(tools, tmp_path):
    cell = make_cell(settings={"pcad": str(tmp_path / "yok.pcad")})
    ctx = make_ctx(cell, tmp_path / "w", tool_settings=settings(persistcad_dir=str(tools)))
    r = PersistCadEngine().update(ctx)
    assert not r.ok and "bulunamadı" in r.message
    assert PersistCadEngine().validate(ctx)


def test_update_runner_missing(tmp_path):
    pcad = tmp_path / "b.pcad"
    shutil.copy(SAMPLES / "bracket.pcad", pcad)
    ctx = make_ctx(make_cell(settings={"pcad": str(pcad)}), tmp_path / "w",
                   tool_settings=settings(persistcad_dir=str(tmp_path / "bos")))
    r = PersistCadEngine().update(ctx)
    assert not r.ok and "Araç bulunamadı" in r.message


def test_update_step_passthrough_from_external(tools, tmp_path):
    src = tmp_path / "ext.step"
    src.write_text("ISO-10303-21;\nEND-ISO-10303-21;\n")
    ext = make_cell("B1", CellType.EXTERNAL_DATA, outputs={"step": str(src)})
    ctx = make_ctx(make_cell(), tmp_path / "w", inputs=[ext], tool_settings=settings(persistcad_dir=str(tools)))
    r = PersistCadEngine().update(ctx)
    assert r.ok and os.path.isfile(r.outputs["step"]) and r.outputs["named_selections"] == []
    assert calls(tools) == []                       # araç çağrılmadı


def test_accepts():
    e = PersistCadEngine()
    assert e.accepts(make_cell(type=CellType.GEOMETRY))
    assert e.accepts(make_cell(type=CellType.EXTERNAL_DATA, outputs={"pcad": "x"}))
    assert not e.accepts(make_cell(type=CellType.EXTERNAL_DATA, outputs={"fluent_msh": "x"}))
    assert not e.accepts(make_cell(type=CellType.MESH))


def test_edit_and_collect_edit(tools, tmp_path):
    pcad = tmp_path / "bracket.pcad"
    shutil.copy(SAMPLES / "bracket.pcad", pcad)
    cell = make_cell(settings={"pcad": str(pcad)})
    ctx = make_ctx(cell, tmp_path / "w", params={"T": 9.0}, tool_settings=settings(persistcad_dir=str(tools)))
    eng = PersistCadEngine()
    assert eng.collect_edit(ctx) is None             # henüz kaydedilmedi
    proc = eng.edit(ctx)
    assert proc.wait(20) == 0
    c = calls(tools)[-1]
    assert c["tool"] == "persistcad" and c["argv"][0].endswith("model.pcad")
    assert c["argv"][1:] == ["--set", "T=9"]
    assert c["save_to"].endswith("edit_save.json")
    upd = eng.collect_edit(ctx)
    assert upd["param_values"]["W"] == 95.0 and upd["pcad_work"].endswith("model.pcad")
    assert upd["pcad_work_of"] == str(pcad)
    # ayarlara işlenince: düzenlenmiş kopya korunur ve parametre listesi güncel değeri gösterir
    cell.settings.update(upd)
    ps = {p["key"]: p for p in eng.available_parameters(ctx)}
    assert ps["W"]["value"] == 95.0
    assert ps["volume_mm3"]["direction"] == "output"
    r = eng.update(ctx)
    assert r.ok
    assert json.load(open(tmp_path / "w" / "model.pcad"))["parameters"][0]["expr"] == "95"   # kopya yeniden ezilmedi


def test_params_from_save_json_format():
    data = {"schema": "designloop-oscarcad/1", "parameters": [
        {"name": "A", "expr": "B*2", "value": 6.0, "kind": "angle", "label": "Açı", "exposed": True},
        {"name": "B", "expr": "3", "value": None, "kind": "count"}]}
    ps = params_from_save_json(data)
    assert ps[0]["unit"] == "deg" and ps[0]["name"] == "Açı" and ps[0]["value"] == 6.0
    assert ps[1]["value"] == "3" and ps[1]["unit"] == ""
