"""WP3: cfg okuma / doğrulama / üretim / düzenleme / karşılaştırma (cfgtools)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

PKG = Path(__file__).resolve().parents[1]
if str(PKG) not in sys.path:
    sys.path.insert(0, str(PKG))

from polymesher_mcp import cfgtools, keyref, pmlib  # noqa: E402
from polymesher_mcp.config import load_config  # noqa: E402
from polymesher_mcp.errors import PmMcpError  # noqa: E402
from polymesher_mcp.sandbox import Sandbox  # noqa: E402

REPO = PKG.parents[1]
MESHER = REPO / "bilesenler" / "polymesher"

pytestmark = pytest.mark.skipif(not (MESHER / "polyMesher.cpp").is_file(), reason="polyMesher kaynağı yok")


@pytest.fixture(scope="module")
def catalog():
    return keyref.build_catalog(MESHER)


@pytest.fixture()
def env(tmp_path):
    work, state = tmp_path / "calisma", tmp_path / "durum"
    cfg = load_config([], {"PM_MCP_WORK_DIR": str(work), "PM_MCP_STATE_DIR": str(state)})
    cfg.ensure_dirs()
    return cfg, Sandbox(cfg)


def V(text, catalog, cfg_dir=Path("/nonexistent_dir"), sandbox=None, max_threads=2):
    return cfgtools.validate(text, cfg_dir=cfg_dir, sandbox=sandbox, catalog=catalog, max_threads=max_threads)


def codes(res, level="errors"):
    return [d.get("code") for d in res[level]]


BASE = """geometry g.step
scale 0.001
minSize 0.5
maxSize 4
growthRate 1.2
patch inlet type inlet faces 1
patch outlet type outlet faces 2
patch wall1 type wall faces 3 4
layers n 3 growth 1.2 transition 0.272 patches wall1 walls
threads 1
output openfoam foamCase
"""


def _all_cfgs() -> list[Path]:
    # yalnız polyMesher klasörü: depo kökünde .venv vb. polyMesher dışı *.cfg dosyaları olabilir
    return sorted(p for p in MESHER.rglob("*.cfg") if ".pm_mcp" not in p.parts and "calisma_mcp" not in p.parts
                  and not any(x.startswith("yedek_") for x in p.parts))


# ------------------------------------------------------------------------------------------------ depo cfg'leri
def test_every_repo_cfg_validates(catalog):
    cfgs = _all_cfgs()
    assert len(cfgs) >= 80
    for p in cfgs:
        text = p.read_text(encoding="utf-8", errors="replace")
        res = V(text, catalog, cfg_dir=p.parent)
        bad = [e for e in res["errors"] if e.get("code") != "input_missing"]
        assert not bad, (p, bad)
        # eksik girdi yalnız geometri / boiBody dosyası olabilir (kabul geometrileri üretilir, örneklerde yok)
        assert all(e["key"] in ("geometry", "boiBody") for e in res["errors"]), (p, res["errors"])
        pub = cfgtools.parse_cfg_text(text, catalog)
        assert pub["unknown_keys"] == [], (p, pub["unknown_keys"])


def test_acceptance_cfgs_only_missing_geometry(catalog):
    acc = MESHER / "run" / "accept"
    for p in sorted(acc.glob("*.cfg")):
        res = V(p.read_text(encoding="utf-8"), catalog, cfg_dir=acc)
        assert all(e["code"] == "input_missing" and e["key"] == "geometry" for e in res["errors"]), (p.name, res["errors"])


def test_parse_swirler_cfg():
    pub = cfgtools.parse_cfg_text((MESHER / "swirler.cfg").read_text(encoding="utf-8"))
    assert pub["geometry"] == "swirler.step" and pub["scale"] == 0.001
    assert pub["outputs"] == {"openfoam": "swirlerCase", "fluent": "swirler.msh"}
    names = [p["name"] for p in pub["patches"]]
    assert names == ["inlet", "outlet", "chamber"]
    assert pub["patches"][2]["faces"] == [19, 20, 21, 22, 23]
    assert pub["default_patch"] == "swirler"
    assert pub["layers"] == {"n": 3, "growth": 1.2, "mode": "transition", "value": 0.272, "patches": ["swirler", "chamber"]}
    assert pub["keys"]["faceSize"] == "swirler 0.8"
    line = [l for l in pub["lines"] if l["key"] == "layers"][0]
    assert line["no"] > 1 and line["args"][0] == "n" and line["raw"].startswith("layers")


def test_parse_periodic_and_label_patch():
    text = ("geometry a.step\npatch p type wall label blade hub near 1 2 3\n"
            "periodic a b rotational 0 0 0 1 0 0 30\nperiodic c d translational 1 2 3\n"
            "layers n 4 growth 1.1 lastRatio 0.02 0.3 patches p\n")
    pub = cfgtools.parse_cfg_text(text)
    assert pub["patches"][0]["labels"] == ["blade", "hub"]
    assert pub["periodics"][0]["angle"] == 30 and pub["periodics"][0]["axis"] == [1, 0, 0]
    assert pub["periodics"][1]["shift"] == [1, 2, 3]
    assert pub["layers"]["mode"] == "lastRatio" and pub["layers"]["value"] == [0.02, 0.3]


# ------------------------------------------------------------------------------------------------ hata enjeksiyonu
def test_base_is_clean(catalog):
    res = V(BASE, catalog)
    assert [e for e in res["errors"] if e["code"] != "input_missing"] == []


@pytest.mark.parametrize("extra,code,key", [
    ("fooBar 3\n", "unknown_key", "fooBar"),
    ("growthRate 0.9\n", "range", "growthRate"),
    ("renumber maybe\n", "enum", "renumber"),
    ("maxNonOrtho abc\n", "number_expected", "maxNonOrtho"),
    ("planarFaces\n", "value_missing", "planarFaces"),
    ("tetAlgorithm hxt2\n", "enum", "tetAlgorithm"),
    ("meshFormat HDF\n", "enum", "meshFormat"),
    ("layerMethod sideways\n", "enum", "layerMethod"),
    ("threads -1\n", "range", "threads"),
    ("volumeSizeScale 1.5\n", "range", "volumeSizeScale"),
    ("maxVolumeRatio 0.5\n", "range", "maxVolumeRatio"),
    ("surfaceGrowth 0.8\n", "range", "surfaceGrowth"),
    ("narrowFaceSpread 2.5\n", "range", "narrowFaceSpread"),
    ("narrowFaceSpread 2 speed 3\n", "syntax", "narrowFaceSpread"),
    ("layerJunctionThinning maybe\n", "enum", "layerJunctionThinning"),
    ("layerJunctionThinning on factor 1.5\n", "range", "layerJunctionThinning"),
    ("layerGroupAngle 200\n", "range", "layerGroupAngle"),
    ("layerTerminateAngle 95\n", "range", "layerTerminateAngle"),
    ("capSeedRatio 0.1\n", "range", "capSeedRatio"),
    ("dualCentre middle\n", "enum", "dualCentre"),
    ("keepStages foo\n", "enum", "keepStages"),
    ("boi 1 2 3\n", "syntax", "boi"),
    ("boiBody file \"a b.step\" 0\n", "range", "boiBody"),
    ("boiBody volume x 1\n", "syntax", "boiBody"),
    ("boiBody file \"abc 1\n", "syntax", "boiBody"),
    ("faceSize nopatch 1\n", "unknown_patch", "faceSize"),
    ("gapCells 2 patches nopatch\n", "unknown_patch", "gapCells"),
    ("minSize 9\n", "min_gt_max", "minSize"),
])
def test_injected_errors(catalog, extra, code, key):
    res = V(BASE + extra, catalog)
    hit = [e for e in res["errors"] if e.get("code") == code and e["key"] == key]
    assert hit, (extra, res["errors"])
    assert res["ok"] is False
    assert hit[0]["line"] >= 1 and hit[0]["message_tr"]


def test_unknown_key_suggests(catalog):
    res = V(BASE + "maxNonOrto 70\n", catalog)
    e = [x for x in res["errors"] if x["code"] == "unknown_key"][0]
    assert "maxNonOrtho" in e["message_tr"]
    assert e["line"] == len(BASE.splitlines()) + 1


def test_missing_geometry_key_and_bom(catalog):
    res = V("scale 0.001\n", catalog)
    assert "geometry_key" in codes(res)
    res = V("﻿geometry a.step\n", catalog)
    assert "bom" in codes(res)


def test_aspect_ratio_with_legacy_is_error(catalog):
    text = BASE.replace("transition 0.272", "aspectRatio 5") + "layerMethod legacy\n"
    res = V(text, catalog)
    assert "layers_legacy_mode" in codes(res)
    ok = V(BASE.replace("transition 0.272", "aspectRatio 5") + "layerMethod first\n", catalog)
    assert "layers_legacy_mode" not in codes(ok)
    lr = V(BASE.replace("transition 0.272", "lastRatio 0.02 0.3") + "layerMethod legacy\n", catalog)
    assert "layers_legacy_mode" in codes(lr)


def test_layers_rules(catalog):
    res = V(BASE.replace("n 3", "n 0"), catalog)
    assert "layers_n" in codes(res)
    res = V(BASE.replace("growth 1.2 transition", "growth 0.9 transition"), catalog)
    assert "layers_growth" in codes(res)
    res = V(BASE.replace("transition 0.272", "firstHeight -1"), catalog)
    assert "layers_value" in codes(res)
    res = V(BASE.replace("wall1 walls", "ghost"), catalog)
    assert [e for e in res["errors"] if e["code"] == "unknown_patch" and "ghost" in e["message_tr"]]
    res = V(BASE.replace("patches wall1 walls", "patches inlet"), catalog)
    assert "layers_not_wall" in codes(res)
    res = V(BASE.replace("patches wall1 walls", "patches"), catalog)
    assert "layers_no_patches" in codes(res, "warnings") and res["ok"] or "layers_no_patches" in codes(res, "warnings")
    res = V(BASE.replace("patches wall1 walls", "patches @walls"), catalog)
    assert "walls_placeholder" in codes(res, "warnings")
    # default patch adı geçerlidir
    assert "unknown_patch" not in codes(V(BASE, catalog))


def test_warnings_and_notes(catalog):
    text = BASE + "narrowFaceSpread 3\nperiodic inlet outlet translational 1 0 0\nmaxSize 5\n"
    res = V(text, catalog)
    assert "narrow_spread" in codes(res, "notes")
    assert "periodic_layers" in codes(res, "warnings")
    assert "duplicate_key" in codes(res, "notes")
    res = V(BASE + "periodic inlet outlet translational 1 0 0\nlayerMethod legacy\n", catalog)
    assert "periodic_layers" in codes(res, "notes") and "periodic_layers" not in codes(res, "warnings")
    res = V(BASE + "layerReach 4\n", catalog)
    assert "legacy_key" in codes(res, "notes")
    res = V(BASE + "renumber on off\n", catalog)
    assert "extra_tokens" in codes(res, "warnings")
    res = V("geometry a b.step\n", catalog)
    assert "geometry_spaces" in codes(res)


def test_doc_only_key_is_warning(tmp_path):
    import shutil
    d = tmp_path / "m"
    (d / "pmgui").mkdir(parents=True)
    for n in ("polyMesher.cpp", "DERLEME.txt"):
        shutil.copy(MESHER / n, d / n)
    for n in ("run_settings.py", "rev_deps.py"):
        shutil.copy(MESHER / "pmgui" / n, d / "pmgui" / n)
    cat = keyref.build_catalog(d)
    res = V(BASE + "dualCentre staged\n", cat)
    assert "doc_only_key" in codes(res, "warnings") and "unknown_key" not in codes(res)
    assert cfgtools.parse_cfg_text(BASE + "dualCentre staged\n", cat)["unknown_keys"] == ["dualCentre"]


def test_file_checks_with_sandbox(catalog, env, tmp_path):
    cfg, sb = env
    wd = Path(cfg.work_dir)
    (wd / "g.step").write_text("x")
    ok = V("geometry g.step\noutput openfoam foamCase\noutput fluent mesh.msh\n", catalog, cfg_dir=wd, sandbox=sb)
    assert ok["ok"], ok["errors"]
    # köklerin dışına yazma
    outside = tmp_path / "disarida"
    bad = V(f"geometry g.step\noutput openfoam {outside}/foamCase\n", catalog, cfg_dir=wd, sandbox=sb)
    assert "path_denied" in codes(bad) and bad["errors"][0]["key"] == "output"
    bad = V("geometry g.step\noutput openfoam ../../../etc/foam\n", catalog, cfg_dir=wd, sandbox=sb)
    assert "path_denied" in codes(bad)
    # okuma kökü dışı geometri
    bad = V(f"geometry {outside}/a.step\n", catalog, cfg_dir=wd, sandbox=sb)
    assert "path_denied" in codes(bad)
    # depo içindeki örnek salt okunur: yazma reddedilir
    ex = MESHER / "ornek" / "sektor_polyMesher"
    bad = V((ex / "mesh.cfg").read_text(), catalog, cfg_dir=ex, sandbox=sb)
    assert "path_denied" in codes(bad)
    # eksik girdi
    miss = V("geometry yok.step\nsurfaceLoad yok.pmsurf\nboiBody file \"b.step\" 1\n", catalog, cfg_dir=wd, sandbox=sb)
    assert sorted(e["key"] for e in miss["errors"]) == ["boiBody", "geometry"]
    assert "input_missing_optional" in codes(miss, "notes")


def test_file_refs_roles(env):
    cfg, sb = env
    wd = Path(cfg.work_dir)
    text = ("geometry g.step\nboiBody file \"a b/x.step\" 1\nboiBody volume 2 1\nsurfaceLoad s.pmsurf\nsurfaceSave \"o p.pmsurf\"\n"
            "surfaceOnly s.vtk\nblRecord off\nrunRecord rec.json\ncapRecord off\noutput openfoam fc\noutput fluent m.msh\n")
    refs = cfgtools.file_refs(cfgtools.parse_cfg_text(text), wd, sandbox=sb)
    got = {r["role"]: (r["raw"], r["mode"], r["allowed"]) for r in refs}
    assert got == {"geometry": ("g.step", "r", True), "boiBody_file": ("a b/x.step", "r", True),
                   "surfaceLoad": ("s.pmsurf", "r", True), "surfaceSave": ("o p.pmsurf", "w", True),
                   "surfaceOnly": ("s.vtk", "w", True), "runRecord": ("rec.json", "w", True),
                   "output_openfoam": ("fc", "w", True), "output_fluent": ("m.msh", "w", True)}
    assert all(r["resolved"].startswith(str(wd)) for r in refs)
    refs = cfgtools.file_refs(cfgtools.parse_cfg_text("geometry /etc/x.step\n"), wd, sandbox=sb)
    assert refs[0]["allowed"] is False
    assert cfgtools.file_refs(cfgtools.parse_cfg_text("geometry g.step\n"), wd)[0]["allowed"] is None


# ------------------------------------------------------------------------------------------------ iş parçacığı sınırı
def test_thread_cap_rewrite(catalog):
    text = "geometry g.step\nthreads 0  # tüm çekirdek\ntetThreads 8\nsurfaceThreads 1\n"
    out, ch = cfgtools.effective_cfg_text(text, max_threads=4, mode="volume", surface_reuse="off", cfg_dir=Path("."))
    assert "threads 4  # tüm çekirdek" in out and "tetThreads 4" in out and "surfaceThreads 1" in out
    assert {c["key"]: c["new"] for c in ch} == {"threads": "4", "tetThreads": "4"}
    res = V(text, catalog, max_threads=4)
    assert {c["key"] for c in res["effective_changes"]} == {"threads", "tetThreads"}
    assert cfgtools.parse_cfg_text(out)["keys"]["threads"].startswith("4")
    # sınırın altındaki değerler dokunulmaz; tetThreads 0 (tümü) sınıra iner
    t2 = "geometry g.step\nthreads 2\ntetThreads 0\n"
    out2, ch2 = cfgtools.effective_cfg_text(t2, max_threads=4, mode="volume", surface_reuse="off", cfg_dir=Path("."))
    assert "threads 2\n" in out2 and "tetThreads 4" in out2 and [c["key"] for c in ch2] == ["tetThreads"]
    # yazılmamış threads: varsayılan tüm çekirdek -> eklenir
    out3, ch3 = cfgtools.effective_cfg_text("geometry g.step\n", max_threads=3, mode="volume", surface_reuse="off", cfg_dir=Path("."))
    assert out3 == "geometry g.step\nthreads 3\n" and ch3[0]["old"] is None
    # değişiklik yoksa metin aynen döner
    same = "geometry g.step\nthreads 1\ntetThreads 1\n"
    out4, ch4 = cfgtools.effective_cfg_text(same, max_threads=4, mode="volume", surface_reuse="off", cfg_dir=Path("."))
    assert out4 == same and ch4 == []


def test_surface_mode_and_reuse(tmp_path):
    text = "geometry g.step\nthreads 1\noutput openfoam fc\noutput fluent m.msh\n"
    out, ch = cfgtools.effective_cfg_text(text, max_threads=2, mode="surface", surface_reuse="off", cfg_dir=tmp_path)
    keys = [l.split()[0] for l in out.splitlines()]
    assert "output" not in keys and "surfaceOnly surface.vtk" in out
    out, _ = cfgtools.effective_cfg_text(text, max_threads=2, mode="volume", surface_reuse="save", cfg_dir=tmp_path)
    assert "surfaceSave surface.pmsurf" in out and "surfaceLoad" not in out
    out, _ = cfgtools.effective_cfg_text(text, max_threads=2, mode="volume", surface_reuse="load", cfg_dir=tmp_path)
    assert "surfaceLoad surface.pmsurf" in out
    out, _ = cfgtools.effective_cfg_text(text, max_threads=2, mode="volume", surface_reuse="auto", cfg_dir=tmp_path)
    assert "surfaceSave surface.pmsurf" in out
    (tmp_path / "surface.pmsurf").write_bytes(b"x")
    out, _ = cfgtools.effective_cfg_text(text, max_threads=2, mode="volume", surface_reuse="auto", cfg_dir=tmp_path)
    assert "surfaceLoad surface.pmsurf" in out and "surfaceSave" not in out
    # cfg'nin kendi surfaceLoad satırı korunur
    own = text + "surfaceLoad my.pmsurf\n"
    out, _ = cfgtools.effective_cfg_text(own, max_threads=2, mode="volume", surface_reuse="load", cfg_dir=tmp_path)
    assert out.count("surfaceLoad") == 1
    with pytest.raises(PmMcpError):
        cfgtools.effective_cfg_text(text, max_threads=2, mode="bogus", surface_reuse="off", cfg_dir=tmp_path)
    with pytest.raises(PmMcpError):
        cfgtools.effective_cfg_text(text, max_threads=2, mode="volume", surface_reuse="sometimes", cfg_dir=tmp_path)


# ------------------------------------------------------------------------------------------------ create
PATCHES = [{"name": "inlet", "type": "inlet", "faces": [1]}, {"name": "outlet", "faces": [2]},
           {"name": "duvar", "type": "wall", "faces": [4, 3]}, {"name": "kanat", "labels": ["blade"]}]


def test_create_matches_build_cfg():
    mc = pmlib.mesher_cfg()
    text = cfgtools.create_cfg_text(geometry="geometry.step", patches=PATCHES, template="workbench_default", params={},
                                    layer_patches=None, extra_lines=[], output_openfoam="foamCase",
                                    output_fluent="mesh.msh", mesher_dir=MESHER)
    lines = mc.resolve_walls(mc.template_lines(mc.DEFAULT_TEMPLATE), ["duvar", "kanat"])
    expected = mc.build_cfg(lines, geometry="geometry.step",
                            patches=[("inlet", "inlet", [1]), ("outlet", "outlet", [2]), ("duvar", "wall", [4, 3]),
                                     ("kanat", "wall", [])], labels={"kanat": ["blade"]},
                            output_openfoam="foamCase", output_fluent="mesh.msh")
    assert text == "\n".join(expected) + "\n"
    assert "patch kanat type wall label blade" in text and "patch duvar type wall faces 3 4" in text
    assert "layers n 3 growth 1.2 transition 0.272 patches duvar kanat" in text


def test_create_params_layers_and_extra(catalog):
    mc = pmlib.mesher_cfg()
    text = cfgtools.create_cfg_text(
        geometry="g.step", patches=PATCHES, params={"layers_n": 5, "layers_growth": 1.15, "layers_firstHeight": 0.02,
                                                    "maxSize": 3, "minSize": 0.1, "narrowFaceCells": 2.4},
        layer_patches=["duvar"], extra_lines=["gapCells 2", "  tetThreads 1  "], output_fluent=None, mesher_dir=MESHER,
        include_default_patch=True)
    assert "layers n 5 growth 1.15 firstHeight 0.02 patches duvar" in text
    assert "maxSize 3" in text and "narrowFaceCells 2" in text
    assert text.splitlines()[-1] == "output openfoam foamCase" and "output fluent" not in text
    assert "gapCells 2" in text and "tetThreads 1" in text
    res = V(text, catalog)
    assert [e for e in res["errors"] if e["code"] != "input_missing"] == []
    # @walls + varsayılan yama
    t2 = cfgtools.create_cfg_text(geometry="g.step", patches=PATCHES, mesher_dir=MESHER, include_default_patch=True)
    assert "patches duvar kanat walls" in t2
    # bbox'tan minSize / maxSize
    t3 = cfgtools.create_cfg_text(geometry="g.step", patches=[], mesher_dir=MESHER, bbox=[0, 0, 0, 40, 10, 10])
    assert "maxSize 1\n" in t3 and "minSize 0.0390625" in t3
    assert "patches" not in t3.split("layers")[1].split("\n")[0]  # yama yok -> patches yan tümcesi düşer


def test_create_gui_template_and_path_template(tmp_path, catalog):
    t = cfgtools.create_cfg_text(geometry="g.step", patches=PATCHES, template="gui_new_geometry", mesher_dir=MESHER)
    assert "faceSizing local" in t and "narrowFaceCells 1" in t and "volumeSizeScale 0.8" in t
    assert [e for e in V(t, catalog)["errors"] if e["code"] != "input_missing"] == []
    src = tmp_path / "sablon.cfg"
    src.write_text("# benim\ngeometry eski.step\nscale 0.01\nmaxNonOrtho 60\npatch eski type wall faces 9\noutput openfoam x\n"
                   "layers n 2 growth 1.3 firstHeight 0.05 patches @walls\n", encoding="utf-8")
    t = cfgtools.create_cfg_text(geometry="yeni.step", patches=PATCHES, template=str(src), mesher_dir=MESHER)
    assert "eski" not in t and "geometry yeni.step" in t and "scale 0.01" in t and "maxNonOrtho 60" in t
    assert "layers n 2 growth 1.3 firstHeight 0.05 patches duvar kanat" in t


def test_create_rejects_bad_input():
    with pytest.raises(PmMcpError):
        cfgtools.create_cfg_text(geometry="a b.step", patches=[], mesher_dir=MESHER)
    with pytest.raises(PmMcpError):
        cfgtools.create_cfg_text(geometry="a.step", patches=[{"name": "x"}], mesher_dir=MESHER)
    with pytest.raises(PmMcpError):
        cfgtools.create_cfg_text(geometry="a.step", patches=[{"name": "x", "faces": [1], "labels": ["a"]}], mesher_dir=MESHER)
    with pytest.raises(PmMcpError):
        cfgtools.create_cfg_text(geometry="a.step", patches=[], params={"tetThreads": 1}, mesher_dir=MESHER)
    with pytest.raises(PmMcpError):
        cfgtools.create_cfg_text(geometry="a.step", patches=[], template="/yok/sablon.cfg", mesher_dir=MESHER)
    with pytest.raises(PmMcpError):
        cfgtools.create_cfg_text(geometry="a.step", patches=[], extra_lines=["a\nb"], mesher_dir=MESHER)


# ------------------------------------------------------------------------------------------------ edit
EDIT_BASE = ("# başlık\ngeometry g.step\nscale 0.001   # mm\nmaxSize 4\nrenumber on\n"
             "patch a type wall faces 1\nlayers n 3 growth 1.2 transition 0.272 patches a  # katman\nthreads 1\n")


def test_edit_set_remove_append():
    out, ch = cfgtools.edit_cfg_text(EDIT_BASE, {"maxSize": 2.5, "renumber": False, "tetThreads": 1, "scale": 0.01},
                                     ["threads"], ["patch b type wall faces 2"])
    lines = out.splitlines()
    assert "maxSize 2.5" in lines and "renumber off" in lines and "tetThreads 1" in lines
    assert "scale 0.01   # mm" in lines                      # satır içi yorum korunur
    assert lines[0] == "# başlık" and lines[-1] == "patch b type wall faces 2"
    assert not any(l.startswith("threads") for l in lines)
    by = {(c["key"], c["action"]): c for c in ch}
    assert by[("maxSize", "set")]["old"] == "4" and by[("maxSize", "set")]["new"] == "2.5"
    assert by[("tetThreads", "add")]["old"] is None
    assert by[("threads", "remove")]["old"] == "1" and by[("threads", "remove")]["new"] is None
    assert by[("patch", "append")]["new"] == "b type wall faces 2"
    assert out.endswith("\n")


def test_edit_noop_and_dedupe():
    out, ch = cfgtools.edit_cfg_text(EDIT_BASE, {"maxSize": 4, "renumber": True})
    assert out == EDIT_BASE and ch == []
    dup = "geometry g.step\nmaxSize 3\nmaxSize 5\n"
    out, ch = cfgtools.edit_cfg_text(dup, {"maxSize": 4})
    assert out == "geometry g.step\nmaxSize 4\n"
    out, ch = cfgtools.edit_cfg_text("geometry g.step", {"maxSize": 4})
    assert out == "geometry g.step\nmaxSize 4"
    crlf = "geometry g.step\r\nmaxSize 3\r\n"
    out, _ = cfgtools.edit_cfg_text(crlf, {"maxSize": 4})
    assert out == "geometry g.step\r\nmaxSize 4\r\n"


def test_edit_layers_round_trip():
    pub0 = cfgtools.parse_cfg_text(EDIT_BASE)["layers"]
    out, ch = cfgtools.edit_cfg_text(EDIT_BASE, {"layers_n": 5})
    assert cfgtools.parse_cfg_text(out)["layers"] == {**pub0, "n": 5}
    assert "# katman" in out and ch[0]["key"] == "layers_n"
    out, _ = cfgtools.edit_cfg_text(out, {"layers_n": 3})
    assert out == EDIT_BASE.replace("patches a  # katman", "patches a  # katman")  # tam geri dönüş
    # her parametre geri alınınca aynı metin
    for k, v, back in (("layers_growth", 1.3, 1.2), ("layers_transition", 0.3, 0.272)):
        o1, _ = cfgtools.edit_cfg_text(EDIT_BASE, {k: v})
        assert o1 != EDIT_BASE
        o2, _ = cfgtools.edit_cfg_text(o1, {k: back})
        assert o2 == EDIT_BASE, k
    # kalınlık kipi değişimi
    o, _ = cfgtools.edit_cfg_text(EDIT_BASE, {"layers_firstHeight": 0.05})
    p = cfgtools.parse_cfg_text(o)["layers"]
    assert p["mode"] == "firstHeight" and p["value"] == 0.05 and p["n"] == 3 and p["patches"] == ["a"]
    o, _ = cfgtools.edit_cfg_text(EDIT_BASE, {"layers_aspectRatio": 5.3})
    assert cfgtools.parse_cfg_text(o)["layers"]["mode"] == "aspectRatio"
    o, _ = cfgtools.edit_cfg_text(EDIT_BASE, {"layers_patches": ["a", "b"], "layers_n": 4})
    p = cfgtools.parse_cfg_text(o)["layers"]
    assert p["patches"] == ["a", "b"] and p["n"] == 4
    # lastRatio satırı: h1 / oran ayrı ayrı
    lr = "geometry g.step\nlayers n 3 growth 1.2 lastRatio 0.02 0.3 patches a\n"
    o, _ = cfgtools.edit_cfg_text(lr, {"layers_firstHeight": 0.03, "layers_transition": 0.4})
    assert cfgtools.parse_cfg_text(o)["layers"]["value"] == [0.03, 0.4]


def test_edit_errors():
    with pytest.raises(PmMcpError):
        cfgtools.edit_cfg_text("geometry g.step\n", {"layers_n": 3})
    with pytest.raises(PmMcpError):
        cfgtools.edit_cfg_text(EDIT_BASE, {"layers_bogus": 3})
    with pytest.raises(PmMcpError):
        cfgtools.edit_cfg_text(EDIT_BASE, {"bad key": 3})
    with pytest.raises(PmMcpError):
        cfgtools.edit_cfg_text(EDIT_BASE, {"maxSize": "3 # x"})
    with pytest.raises(PmMcpError):
        cfgtools.edit_cfg_text(EDIT_BASE, {"maxSize": ""})
    with pytest.raises(PmMcpError):
        cfgtools.edit_cfg_text(EDIT_BASE, {}, ["layers_n"])
    with pytest.raises(PmMcpError):
        cfgtools.edit_cfg_text(EDIT_BASE, {}, [], ["a\nb"])


def test_edit_result_validates(catalog):
    out, _ = cfgtools.edit_cfg_text(BASE, {"growthRate": 0.5})
    assert "range" in codes(V(out, catalog))


# ------------------------------------------------------------------------------------------------ diff
def test_diff_classes_agree_with_rev_deps():
    rd = pmlib.pmgui("rev_deps")
    base = "geometry g.step\n"
    for key in sorted(rd.CFG_RULES):
        a, b = f"{base}{key} 1\n", f"{base}{key} 2\n"
        d = cfgtools.diff_cfg_text(a, b)
        for kind in ("surface", "volume"):
            assert bool(d["invalidates"][kind]) == bool(rd.diff_cfg(a, b, kind)), (key, kind)
        assert d["surface_reusable"] == (not rd.diff_cfg(a, b, "surface")), key
    # sınıflandırılmamış anahtar her şeyi etkiler
    d = cfgtools.diff_cfg_text(base + "planarSweeps 1\n", base + "planarSweeps 2\n")
    assert d["invalidates"] == {"surface": ["planarSweeps"], "volume": ["planarSweeps"]}


def test_diff_structure():
    a = BASE
    b = (BASE.replace("maxSize 4", "maxSize 3").replace("threads 1", "threads 8")
         + "renumber off\npatch extra type wall faces 9\n")
    d = cfgtools.diff_cfg_text(a, b)
    assert {c["key"] for c in d["changed"]} == {"maxSize", "threads", "patch"} and d["added"][0]["key"] == "renumber"
    ch = {c["key"]: c for c in d["changed"]}
    assert ch["maxSize"] == {"key": "maxSize", "old": "4", "new": "3", "affects": "surface+volume"}
    assert ch["threads"]["affects"] == "none"
    assert isinstance(ch["patch"]["old"], list) and len(ch["patch"]["new"]) == 4
    assert "maxSize" in d["invalidates"]["surface"] and "renumber" in d["invalidates"]["volume"]
    assert "threads" not in d["invalidates"]["surface"] + d["invalidates"]["volume"]
    assert d["surface_reusable"] is False
    only_vol = cfgtools.diff_cfg_text(a, a.replace("growthRate 1.2", "growthRate 1.2\nrenumber off"))
    assert only_vol["surface_reusable"] is True and only_vol["invalidates"]["volume"] == ["renumber"]
    same = cfgtools.diff_cfg_text(a, a + "# yorum\n")
    assert same["changed"] == same["added"] == same["removed"] == [] and same["surface_reusable"] is True
    removed = cfgtools.diff_cfg_text(a, a.replace("scale 0.001\n", ""))
    assert removed["removed"][0]["key"] == "scale" and removed["removed"][0]["affects"] == "all"
    # boşluk farkı değişiklik sayılmaz
    assert cfgtools.diff_cfg_text("maxSize 4\n", "maxSize    4  \n")["changed"] == []


# ------------------------------------------------------------------------------------------------ Qt / stdout koruması
def test_no_qt_and_no_stdout(tmp_path):
    import subprocess
    code = (
        "import sys; sys.path.insert(0, %r)\n"
        "from pathlib import Path\n"
        "from polymesher_mcp import keyref, cfgtools, knowledge\n"
        "cat = keyref.build_catalog(Path(%r))\n"
        "cfgtools.validate('geometry a.step\\n', cfg_dir=Path('.'), sandbox=None, catalog=cat, max_threads=2)\n"
        "cfgtools.diff_cfg_text('maxSize 1\\n', 'maxSize 2\\n')\n"
        "cfgtools.create_cfg_text(geometry='a.step', patches=[], mesher_dir=Path(%r))\n"
        "bad = [m for m in sys.modules if m.split('.')[0] in ('PyQt5', 'PyQt6', 'PySide2', 'PySide6', 'vtk', 'vtkmodules', 'mcp')]\n"
        "sys.stderr.write('QT:' + ','.join(bad))\n"
    ) % (str(PKG), str(MESHER), str(MESHER))
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60, cwd=str(tmp_path))
    assert r.returncode == 0, r.stderr
    assert r.stdout == ""                       # MCP stdio akışı bozulmamalı
    assert r.stderr.strip().endswith("QT:"), r.stderr


def test_constant_first_height_syntax(catalog):
    """Arayüzün varsayılanı (firstHeightRel + layerConstant ...) hatasız doğrulanır; yanlış sözcük yakalanır."""
    rel = BASE.replace("transition 0.272", "firstHeightRel 0.05")
    good = rel + "layerConstant on lastRatio 0.4 maxGrowth 1.5 sharpEdges keep\n"
    res = V(good, catalog)
    assert not {"unexpected_token", "layers_value", "enum", "syntax"} & set(codes(res))
    assert "extra_tokens" not in codes(res, "warnings")
    assert cfgtools.parse_cfg_text(good)["layers"]["mode"] == "firstHeightRel"
    assert "enum" in codes(V(rel + "layerConstant on sharpEdges foo\n", catalog))
    assert "syntax" in codes(V(rel + "layerConstant on sharpEdge keep\n", catalog))
    assert "layers_value" in codes(V(rel.replace("Rel 0.05", "Rel 0"), catalog))
    out, _ = cfgtools.edit_cfg_text(good, set={"layers_n": 8})
    assert "layers n 8 growth 1.2 firstHeightRel 0.05 patches wall1 walls" in out
