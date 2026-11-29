import json
import os
import re
import shutil
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_engines_common import CellType, MESHER, make_cell, make_ctx, settings, write_exe  # noqa: E402

from workbench.engines import mesher_cfg as mc  # noqa: E402
from workbench.engines.mesh_polymesher import PolyMesherEngine  # noqa: E402

pytestmark = pytest.mark.skipif(not (MESHER / "pmgui").is_dir(), reason="mesher başvuru kopyası yok")

# polymesher_gui.default_state() (v30) birebir
DEFAULT_STATE = {
    "geometry": "", "unit": "mm", "workdir": "", "zones": [], "periodics": [], "local": [],
    "sizing": {"minSize": 0.0, "maxSize": 0.0, "growth": 1.2, "curvAngle": 18.0, "faceSizing": "auto",
               "faceSizeRatio": 1.5, "surfaceCurvature": False, "surfaceGrowthMode": "default", "surfaceGrowth": 1.2,
               "gapCells": 0, "gapPatches": [], "gapAngle": 45.0, "narrowFaceCells": 0, "narrowFaceSpread": 0,
               "surfaceImprove": False},
    "layers": {"enabled": True, "method": "smooth-transition", "n": 4, "growth": 1.2, "transition": 0.272,
               "firstHeight": 0.1, "thickness": "local", "zones": [], "layerMethod": "first", "mode": "transition",
               "aspectRatio": 5.0, "keepFirstHeight": False, "keepFirstMode": "grow", "offsetCorrection": False,
               "termination": "full", "blRecord": True},
    "volume": {"maxNonOrtho": 70.0, "maxSkew": 4.0, "featureAngle": 40.0, "foamCase": "foamCase", "fluent": True,
               "fluentFile": "mesh.msh", "faceTetPolish": True, "renumber": True, "maxCellSize": 0.0, "threads": 0,
               "tetThreads": 1, "tetAlgorithm": "hxt", "maxVolumeRatio": 0.0, "sizeSources": "wall", "capStart": False,
               "capThicknessRatio": 3.0, "capGapCells": 2.0, "sizeGrowth": "envelope", "sizeFieldMode": "geometric",
               "volumeSizeScale": 1.0, "featureEdges": "union", "planarFaces": True, "facePlanarTol": 0.05,
               "planarSplit": True, "planarStrict": False, "edgeMerge": True, "smallFace": True, "smoothTarget": True,
               "smoothPerturb": True, "meshFormat": "binary"},
}


def known_keys() -> set:
    keys = set()
    for p in list((MESHER / "ornek").glob("*.cfg")) + [MESHER / "swirler.cfg"]:
        for l in p.read_text().splitlines():
            k = mc.key_of(l)
            if k:
                keys.add(k)
    for l in (MESHER / "polyMesher_header.txt").read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.match(r"^//\s{2,}([A-Za-z][A-Za-z0-9]+)\b", l)
        if m:
            keys.add(m.group(1))
    for l in (MESHER / "DERLEME.txt").read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.match(r"^\s{2}([A-Za-z][A-Za-z0-9]+)\s", l)
        if m:
            keys.add(m.group(1))
    return keys


PATCH_RE = re.compile(r"^patch \w+ type (wall|inlet|outlet|symmetry|patch) (faces( \d+)+|label \S+)$")


def check_syntax(lines):
    ks = known_keys()
    for l in lines:
        k = mc.key_of(l)
        if not k:
            continue
        assert k in ks, f"bilinmeyen cfg anahtarı: {l}"
        if k == "patch":
            assert PATCH_RE.match(l), l
        if k == "layers":
            assert re.match(r"^layers n \d+ growth [\d.]+ (firstHeight|aspectRatio|transition) [\d.]+( patches( [\w@]+)+)?$"
                            r"|^layers n \d+ growth [\d.]+ lastRatio [\d.]+ [\d.]+( patches( [\w@]+)+)?$", l), l


# ------------------------------------------------------------------------------------------ cfg
def test_real_example_cfgs_roundtrip():
    for name in ("swirler.cfg", "ornek/sektor.cfg", "ornek/CRM_R3_onerilen.cfg"):
        text = (MESHER / name).read_text()
        tpl = mc.template_lines(text)
        assert not [l for l in tpl if mc.key_of(l) in mc.OWNED_KEYS]
        out = mc.build_cfg(tpl, geometry="geometry.step", patches=[("inlet", "inlet", [3, 1]), ("walls2", "wall", [5])],
                           output_openfoam="foamCase", output_fluent="mesh.msh", bbox=[0, 0, 0, 10, 20, 5])
        check_syntax(out)
        keep = [l for l in text.splitlines() if mc.key_of(l) and mc.key_of(l) not in mc.OWNED_KEYS]
        assert all(l.rstrip() in [o.rstrip() for o in out] for l in keep if not l.lstrip().startswith("#"))
        assert out[1] == "geometry geometry.step" and "defaultPatch walls" in out
        assert "patch inlet type inlet faces 1 3" in out           # kimlikler sıralı
        assert out[-2:] == ["output openfoam foamCase", "output fluent mesh.msh"]


def test_default_template_and_auto_sizes():
    out = mc.build_cfg(mc.template_lines(mc.DEFAULT_TEMPLATE), geometry="geometry.step", patches=[],
                       output_openfoam="c", output_fluent=None, bbox=[0, 0, 0, 100, 40, 40])
    check_syntax(out)
    assert mc.get_key(out, "maxSize") == ["2.5"] and float(mc.get_key(out, "minSize")[0]) == pytest.approx(100 / 1024)
    assert mc.get_key(out, "scale") == ["0.001"]


def test_params_get_set_and_layers():
    lines = mc.split_lines("maxSize 3\nlayers n 3 growth 1.2 transition 0.272 patches @walls\n")
    assert mc.get_param(lines, "maxSize") == 3.0 and mc.get_param(lines, "layers_n") == 3.0
    assert mc.get_param(lines, "layers_transition") == 0.272 and mc.get_param(lines, "layers_firstHeight") is None
    l2, bad = mc.apply_params(lines, {"maxSize": 1.5, "layers_n": 5.0, "layers_growth": 1.3, "layers_firstHeight": 0.02,
                                      "foo": 1})
    assert bad == ["foo"]
    assert mc.get_key(l2, "maxSize") == ["1.5"]
    assert "layers n 5 growth 1.3 firstHeight 0.02 patches @walls" in l2
    l3 = mc.resolve_walls(l2, ["inlet_w", "walls"])
    assert l3[-2 if l3[-1] == "" else -1].endswith("patches inlet_w walls") or any(
        x.endswith("patches inlet_w walls") for x in l3)
    l4 = mc.resolve_walls(l2, [])
    assert not any("patches" in x for x in l4)


def test_name_matching():
    assert mc.step_name("Giriş Yüzü") == "Giris_Yuzu" and mc.patch_token("çıkış") == "cikis"
    assert mc.label_matches("Inlet", "inlet") and mc.label_matches("inlet.2", "Inlet")
    assert not mc.label_matches("Inlet2", "Inlet") and not mc.label_matches("", "x")
    assert mc.zone_type_from_name("Giris") == "inlet" and mc.zone_type_from_name("cikis_1") == "outlet"
    assert mc.zone_type_from_name("sym_plane") == "symmetry" and mc.zone_type_from_name("Duvar") == "wall"
    faces = {1: {"label": "Inlet"}, 2: {"label": "Outlet"}, 3: {"label": "Outlet.1"}, 4: {"label": ""}, 5: {"label": "Wall"}}
    pats, missing, un = mc.assign_faces(faces, ["Inlet", "Outlet", "Gone", "Wall"], {"Wall": "symmetry"})
    assert pats == [("Inlet", "inlet", [1]), ("Outlet", "outlet", [2, 3]), ("Wall", "symmetry", [5])]
    assert missing == ["Gone"] and un == [4]


def test_cfg_from_state_uses_real_pmgui():
    st = json.loads(json.dumps(DEFAULT_STATE))
    st["sizing"].update(minSize=0.1, maxSize=4.0, faceSizing="local", narrowFaceCells=1)
    st["volume"].update(volumeSizeScale=0.8, maxVolumeRatio=20.0)
    st["layers"].update(n=3, mode="lastRatio", firstHeight=0.02, transition=0.272)
    st["zones"] = [{"name": "inlet", "type": "inlet", "faces": [1]}, {"name": "outlet", "type": "outlet", "faces": [2]},
                   {"name": "wall", "type": "wall", "faces": [3]}]
    lines, meta = mc.cfg_from_state(st, MESHER)
    check_syntax(lines)
    assert "scale 0.001" in lines and "faceSizing local" in lines and "narrowFaceCells 1" in lines
    assert "maxVolumeRatio 20" in lines and "volumeSizeScale 0.8" in lines
    assert any(l.startswith("layers n 3 growth 1.2 lastRatio 0.02 0.272 patches @walls") for l in lines)
    assert meta["patch_map"] == {"inlet": "inlet", "outlet": "outlet", "wall": "wall"}
    # katmanlar kapalıysa layers satırı yok
    st["layers"]["enabled"] = False
    l2, _ = mc.cfg_from_state(st, MESHER)
    assert not any(mc.key_of(l) == "layers" for l in l2)


def test_extract_state_formats():
    st = json.loads(json.dumps(DEFAULT_STATE))
    assert mc.extract_state(st) is st
    assert mc.extract_state({"format": "x", "state": st}) is st
    assert mc.extract_state({"foo": 1}) is None and mc.extract_state(None) is None


# ------------------------------------------------------------------------------------------ günlük
LOG = """[1] geometry
[STAGE] SURFACE begin
[STAGE] SURFACE end 1.2s triangles=1000
[STAGE] BL skip katman-yok
[TETQ] metric=radius_ratio yon=high min=0.310 max=0.99 esik=0.1 esik_alti=0
[TETQ] metric=dihedral yon=low min=0.5 max=1 esik=0.1 esik_alti=0
[POLYQ] metric=orthogonal_quality yon=high min=0.215 esik=0.1 esik_alti=0
  points 5000 faces 20000 (internal 18000) cells 6200
  non-orthogonality max 55.25 avg 12.5
  skewness max 1.75
  negative volumes 0
RESULT: mesh valid, all quality limits met
"""


def test_parse_mesher_log():
    r = mc.parse_mesher_log(LOG.splitlines())
    assert r["complete"] and r["verdict"] == "valid"
    s = r["summary"]
    assert s["cells"] == 6200 and s["nonOrthoMax"] == 55.25 and s["skewnessMax"] == 1.75 and s["negativeVolumes"] == 0
    assert r["polyq"]["min"] == 0.215 and r["tetq"][0]["min"] == 0.31
    assert r["stages"]["SURFACE"] == "end" and r["stages"]["BL"] == "skip"
    assert mc.parse_mesher_log(["RESULT: mesh invalid: 3 negative volumes"])["verdict"] == "invalid"
    assert mc.parse_mesher_log(["RESULT: mesh valid, quality limits exceeded (nonOrtho)"])["verdict"] == "valid_limits_exceeded"
    assert mc.parse_mesher_log(["[1] x"])["complete"] is False


def test_parse_face_lines():
    info = mc.parse_face_lines(["BBOX 0 0 0 10 20 30", "VOLUME 1 6000", "FACE 1 plane 200 5 10 0 Inlet",
                                "FACE 2 cylinder 90.5 1 2 3 Giris Yuzu", "FACE 3 plane 1 0 0 0"])
    assert info["bbox"] == [0, 0, 0, 10, 20, 30] and info["volumes"] == [(1, 6000.0)]
    assert info["faces"][1]["label"] == "Inlet" and info["faces"][2]["label"] == "Giris Yuzu"
    assert info["faces"][3]["label"] == ""


# ------------------------------------------------------------------------------------------ motor (sahte exe)
POLY = '''
import json, sys, pathlib, importlib.util, re
here = pathlib.Path(__file__).resolve().parent
log = here / "calls.jsonl"
a = sys.argv[1:]
log.open("a").write(json.dumps({"argv": a, "cwd": str(pathlib.Path.cwd())}) + "\\n")
spec = importlib.util.spec_from_file_location("ft", FT)
ft = importlib.util.module_from_spec(spec); spec.loader.exec_module(ft)
FACES = ["BBOX 0 0 0 50 50 100", "VOLUME 1 196350.0", "FACE 1 plane 1963 0 0 0 Inlet", "FACE 2 plane 1963 0 0 100 Outlet",
         "FACE 3 cylinder 15700 0 0 50 Wall", "FACE 4 plane 10 0 0 0", "FACE 5 plane 10 0 0 0 Outlet.1"]
if a and a[0] in ("--list", "--tessellate"):
    print("\\n".join(FACES))
    sys.exit(0)
cfg = pathlib.Path(a[0]).read_text()
(here / "last.cfg").write_text(cfg)
if "FAILRUN" in (here / "mode.txt").read_text() if (here / "mode.txt").exists() else False:
    print("RESULT: mesh invalid: 3 negative volumes"); sys.exit(1)
patches = [("walls", "wall", 5)]
for m in re.finditer(r"^patch (\\w+) type (\\w+) (faces|label) (.*)$", cfg, re.M):
    patches.insert(0, (m.group(1), "patch" if m.group(2) in ("inlet", "outlet") else m.group(2), len(m.group(4).split())))
out = re.search(r"^output openfoam (\\S+)", cfg, re.M).group(1)
ft.write_minimal_polymesh(pathlib.Path(out), patches, 6200)
f = re.search(r"^output fluent (\\S+)", cfg, re.M)
if f:
    pathlib.Path(f.group(1)).write_text("(0 fake)")
print("[STAGE] SURFACE begin"); print("[TETQ] metric=radius_ratio yon=high min=0.310 max=0.99 esik=0.1 esik_alti=0")
print("[POLYQ] metric=orthogonal_quality yon=high min=0.215 esik=0.1 esik_alti=0")
print("points 5000 faces 20000 (internal 18000) cells 6200"); print("non-orthogonality max 55.25 avg 12.5")
print("skewness max 1.75"); print("RESULT: mesh valid, all quality limits met")
'''.replace("FT", repr(str(Path(__file__).resolve().parents[1] / "workbench" / "engines" / "foamtools.py")))

GUI = '''
import json, sys, os, pathlib
a = sys.argv[1:]
(pathlib.Path(__file__).with_name("gui_calls.json")).write_text(json.dumps({"argv": a, "save_to": os.environ.get("DESIGNLOOP_SAVE_TO"),
                                                                           "polymesher": os.environ.get("POLYMESHER")}))
proj = json.load(open(a[0]))
state = json.load(open(os.path.join(os.path.dirname(__file__), "state.json")))
state["geometry"] = proj["geometry"]
json.dump(state, open(os.environ["DESIGNLOOP_SAVE_TO"], "w"))
'''


@pytest.fixture
def mesher(tmp_path):
    d = tmp_path / "Claude_Mesher_BL"
    d.mkdir()
    os.symlink(MESHER / "pmgui", d / "pmgui")
    write_exe(d / "polyMesher", POLY)
    (d / "polymesher_gui.py").write_text(GUI)
    st = json.loads(json.dumps(DEFAULT_STATE))
    st["sizing"].update(minSize=0.2, maxSize=3.0)
    st["zones"] = [{"name": "Inlet", "type": "inlet", "faces": [1]}, {"name": "Outlet", "type": "outlet", "faces": [2, 5]}]
    (d / "state.json").write_text(json.dumps(st))
    return d


def geometry_cell(tmp_path):
    step = tmp_path / "up" / "geometry.step"
    step.parent.mkdir(exist_ok=True)
    step.write_text("ISO-10303-21;\nEND-ISO-10303-21;\n")
    return make_cell("A2", CellType.GEOMETRY, outputs={
        "step": str(step), "named_selections": [{"name": "Inlet", "kind": "face", "status": "Ok"},
                                                 {"name": "Outlet", "kind": "face", "status": "Ok"},
                                                 {"name": "Wall", "kind": "face", "status": "Ok"},
                                                 {"name": "Yok", "kind": "face", "status": "Ok"}]})


def calls(d):
    p = d / "calls.jsonl"
    return [json.loads(l) for l in p.read_text().splitlines()] if p.exists() else []


def test_update_flow(mesher, tmp_path):
    cell = make_cell("A3", CellType.MESH, settings={"cfg_text": "scale 0.001\nmaxSize 4\nlayers n 3 growth 1.2 transition 0.272 patches @walls\n"})
    ctx = make_ctx(cell, tmp_path / "A3", inputs=[geometry_cell(tmp_path)], params={"maxSize": 2.5, "layers_n": 4.0},
                   tool_settings=settings(mesher_dir=str(mesher)))
    eng = PolyMesherEngine()
    assert eng.validate(ctx) == []
    r = eng.update(ctx)
    assert r.ok, r.message
    c = calls(mesher)
    assert c[0]["argv"] == ["--list", "geometry.step"] and c[0]["cwd"] == str(tmp_path / "A3")
    assert c[-1]["argv"] == [".pm_stage/mesh.cfg"]
    cfg = (mesher / "last.cfg").read_text().splitlines()
    check_syntax(cfg)
    assert "geometry geometry.step" in cfg and "maxSize 2.5" in cfg and "defaultPatch walls" in cfg
    assert "patch Inlet type inlet label Inlet" in cfg           # label: STEP yüz adı alt dize eşleşmesi
    assert "patch Outlet type outlet label Outlet" in cfg        # Outlet.1 de alt dizeyle yakalanır
    assert "patch Wall type wall label Wall" in cfg
    assert not any(" faces " in l for l in cfg if l.startswith("patch "))
    assert not any("Yok" in l for l in cfg)                      # eşleşmeyen seçim
    assert "layers n 4 growth 1.2 transition 0.272 patches Wall walls" in cfg
    assert "output openfoam .pm_stage/foamCase" in cfg and "output fluent .pm_stage/mesh.msh" in cfg
    # kullanıcı kopyası (el ile çalıştırılabilir) son adlarla
    user = (tmp_path / "A3" / "mesh.cfg").read_text().splitlines()
    assert "output openfoam foamCase" in user and "output fluent mesh.msh" in user
    o = r.outputs
    assert o["cells"] == 6200 and os.path.isdir(o["foam_case"]) and os.path.isfile(o["fluent_msh"])
    names = {p["name"]: p["type"] for p in o["patches"]}
    assert names == {"Inlet": "inlet", "Outlet": "outlet", "Wall": "wall", "walls": "wall"}
    assert r.out_params["cells"] == 6200.0 and r.out_params["non_orthogonality_max"] == 55.25
    assert r.out_params["skewness_max"] == 1.75 and r.out_params["orthogonal_quality_min"] == 0.215
    assert r.out_params["tet_quality_min"] == 0.31
    assert not (tmp_path / "A3" / ".pm_stage").exists()
    assert (tmp_path / "A3" / "polyMesher.log").read_text().strip().endswith("all quality limits met")
    # parametre listesi
    keys = {p["key"]: p for p in eng.available_parameters(ctx)}
    assert keys["maxSize"]["value"] == 4.0 and keys["layers_n"]["direction"] == "input"
    assert keys["cells"]["direction"] == "output"


def test_failed_run_keeps_previous_output(mesher, tmp_path):
    cell = make_cell("A3", CellType.MESH)
    ctx = make_ctx(cell, tmp_path / "A3", inputs=[geometry_cell(tmp_path)], tool_settings=settings(mesher_dir=str(mesher)))
    eng = PolyMesherEngine()
    assert eng.update(ctx).ok
    marker = tmp_path / "A3" / "foamCase" / "eski.txt"
    marker.write_text("x")
    (mesher / "mode.txt").write_text("FAILRUN")
    r = eng.update(ctx)
    assert not r.ok and "negative volumes" in r.message
    assert marker.exists()                                       # önceki çıktı korunur


def test_update_missing_inputs(mesher, tmp_path):
    ctx = make_ctx(make_cell("A3", CellType.MESH), tmp_path / "w", inputs=[], tool_settings=settings(mesher_dir=str(mesher)))
    assert "STEP" in PolyMesherEngine().update(ctx).message
    ctx = make_ctx(make_cell("A3", CellType.MESH), tmp_path / "w", inputs=[geometry_cell(tmp_path)],
                   tool_settings=settings(mesher_dir=str(tmp_path / "yok")))
    r = PolyMesherEngine().update(ctx)
    assert not r.ok and "polyMesher.exe bulunamadı" in r.message


def test_accepts_and_passthrough(mesher, tmp_path):
    e = PolyMesherEngine()
    assert e.accepts(make_cell(type=CellType.GEOMETRY)) and e.accepts(make_cell(type=CellType.MESH))
    assert not e.accepts(make_cell(type=CellType.SETUP))
    from workbench.engines.foamtools import write_minimal_polymesh
    case = tmp_path / "ext"
    write_minimal_polymesh(case, [("a", "patch", 3), ("w", "wall", 9)], 77)
    ext = make_cell("B1", CellType.EXTERNAL_DATA, outputs={"foam_case": str(case)})
    ctx = make_ctx(make_cell("A3", CellType.MESH), tmp_path / "w", inputs=[ext], tool_settings=settings(mesher_dir=str(mesher)))
    r = e.update(ctx)
    assert r.ok and r.outputs["cells"] == 77 and [p["name"] for p in r.outputs["patches"]] == ["a", "w"]
    assert calls(mesher) == []                                   # polyMesher çalışmadı


def test_edit_and_collect_edit(mesher, tmp_path):
    cell = make_cell("A3", CellType.MESH)
    ctx = make_ctx(cell, tmp_path / "A3", inputs=[geometry_cell(tmp_path)],
                   tool_settings=settings(mesher_dir=str(mesher), mesher_python=sys.executable))
    eng = PolyMesherEngine()
    assert eng.collect_edit(ctx) is None
    proc = eng.edit(ctx)
    assert proc.wait(30) == 0
    g = json.load(open(mesher / "gui_calls.json"))
    assert g["argv"][0].endswith("mesher_project.json")
    assert g["save_to"].endswith("edit_save.json") and g["polymesher"].endswith("polyMesher")
    proj = json.load(open(g["argv"][0]))
    assert proj["geometry"].endswith("geometry.step")
    # GUI zones'u yoksa --list eşlemesinden ön doldurulur
    assert {z["name"] for z in proj["zones"]} == {"Inlet", "Outlet", "Wall"}
    upd = eng.collect_edit(ctx)
    check_syntax(upd["cfg_text"].splitlines())
    assert "maxSize 3" in upd["cfg_text"] and "minSize 0.2" in upd["cfg_text"]
    assert upd["patch_map"] == {"Inlet": "inlet", "Outlet": "outlet"}
    assert "geometry" not in upd["state"] and upd["zones"][1]["faces"] == [2, 5]
    # çıkan cfg bir sonraki güncellemede kullanılır
    cell.settings.update(upd)
    r = eng.update(ctx)
    assert r.ok
    cfg = (mesher / "last.cfg").read_text().splitlines()
    assert "maxSize 3" in cfg


def test_label_patches_order_and_substring_warning():
    pats, labels, warns = mc.label_patches(["inlet_main", "inlet", "Wall"], {"Wall": "symmetry"})
    assert [p[0] for p in pats] == ["Wall", "inlet", "inlet_main"]          # etiket uzunluğuna göre artan
    assert labels["inlet"] == ["inlet"] and pats[0][1] == "symmetry"
    assert len(warns) == 1 and "'inlet'" in warns[0] and "'inlet_main'" in warns[0]
    pats_set = pats
    lines = mc.build_cfg([], geometry="g.step", patches=pats, labels=labels, output_openfoam="o", output_fluent=None)
    pl = [l for l in lines if l.startswith("patch ")]
    assert pl == ["patch Wall type symmetry label Wall", "patch inlet type inlet label inlet",
                  "patch inlet_main type inlet label inlet_main"]
    # sıralı yineleme: sonraki satır ezer
    faces = {1: {"label": "inlet"}, 2: {"label": "inlet_main"}, 3: {"label": "Wall"}, 4: {"label": "x"}}
    got, missing, un = mc.replay_labels(faces, pats, labels)
    assert got["inlet"] == [1] and got["inlet_main"] == [2] and got["Wall"] == [3] and un == [4] and not missing
    assert mc.replay_labels({1: {"label": ""}}, pats, labels)[0] == {}      # doğrulanamaz


def test_faces_mode_fallback(mesher, tmp_path):
    cell = make_cell("A3", CellType.MESH, settings={"patch_mode": "faces"})
    ctx = make_ctx(cell, tmp_path / "A3", inputs=[geometry_cell(tmp_path)], tool_settings=settings(mesher_dir=str(mesher)))
    assert PolyMesherEngine().update(ctx).ok
    cfg = (mesher / "last.cfg").read_text().splitlines()
    assert "patch Inlet type inlet faces 1" in cfg and "patch Outlet type outlet faces 2 5" in cfg
