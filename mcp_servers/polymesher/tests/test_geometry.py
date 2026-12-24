"""WP2: geometry.py (tessellate command, cache dir, output parsing, summary, patch suggestions)."""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import _wp2_shim as S  # noqa: E402

S.install()
from polymesher_mcp import geometry as G  # noqa: E402
from polymesher_mcp.errors import PmMcpError  # noqa: E402

OUT = """\
CADVIEW occ 1234 triangles
BBOX 0 0 0 100 50 20
VOLUME 1 100000
FACE 1 Plane 5000 50 25 0 inlet
FACE 2 Plane 5000 50 25 20 outlet
FACE 3 Cylinder 2000 10 10 10 wall_a.1
FACE 4 Cylinder 2100 20 10 10 wall_a.2
FACE 5 Plane 800 0 25 10 wall_ab
FACE 6 Plane 400 100 25 10
FACEVOL 1 1
FACEVOL 2 1
FACEVOL 3 1 2
UYARI: CAD'de dar serit yuz(ler) var
MATCH 1 SCDOC:inlet
MATCH 2 SCDOC:outlet
MATCHERROR face X: no unique boundary match (2 candidates)
RESULT: geometry imported, 6 faces, 1 solids
"""


@dataclass
class FakeCfg:
    polymesher_exe: Path
    exe_prefix: tuple
    state_dir: Path

    def polymesher_cmd(self, *args):
        return [*self.exe_prefix, str(self.polymesher_exe), *args]


@pytest.fixture()
def parsed():
    return G.parse_tessellate_output(OUT.splitlines(), ident_given=True)


def test_parse_tessellate_output(parsed):
    assert parsed["bbox"] == [0, 0, 0, 100, 50, 20]
    assert parsed["volumes"] == [(1, 100000.0)]
    assert set(parsed["faces"]) == {1, 2, 3, 4, 5, 6}
    assert parsed["faces"][3] == {"type": "Cylinder", "area": 2000.0, "com": [10.0, 10.0, 10.0], "label": "wall_a.1"}
    assert parsed["faces"][6]["label"] == ""
    assert parsed["facevol"] == {1: [1], 2: [1], 3: [1, 2]}
    assert parsed["match"]["tags"] == {"SCDOC:inlet": 1, "SCDOC:outlet": 2}
    assert "no unique boundary match" in parsed["match"]["error"]
    assert parsed["warnings"] and parsed["result_line"].startswith("geometry imported")
    json.dumps(parsed)


def test_match_none_without_ident_and_error_with_ident():
    lines = [l for l in OUT.splitlines() if not l.startswith("MATCH")]
    assert G.parse_tessellate_output(lines)["match"] is None
    m = G.parse_tessellate_output(lines, ident_given=True)["match"]
    assert m["tags"] == {} and m["error"]


def test_parse_garbage_is_harmless():
    p = G.parse_tessellate_output(["FACE x y", "BBOX 1 2", "FACEVOL a b", "", "junk"])
    assert p["faces"] == {} and p["bbox"] is None and p["facevol"] == {}


def test_geometry_summary(parsed):
    s = G.geometry_summary(parsed, 4)
    assert s["extent"] == [100.0, 50.0, 20.0]
    assert s["diagonal"] == pytest.approx((100**2 + 50**2 + 20**2) ** 0.5, rel=1e-5)
    assert s["suggested_sizes"] == {"minSize": pytest.approx(100 / 1024, rel=1e-5), "maxSize": pytest.approx(2.5)}
    assert s["n_faces"] == 6 and len(s["faces"]) == 4 and s["truncated"] is True
    assert s["faces"][2] == {"id": 3, "type": "Cylinder", "area": 2000.0, "center": [10.0, 10.0, 10.0],
                             "label": "wall_a.1", "volumes": [1, 2]}
    assert s["labels_present"] and s["label_groups"]["inlet"] == [1] and "wall_a.1" in s["label_groups"]
    assert s["volumes"] == [{"id": 1, "volume": 100000.0}]
    assert s["match"]["tags"]["SCDOC:inlet"] == 1
    assert s["face_types"] == {"Plane": 4, "Cylinder": 2}
    assert s["warnings_tr"]
    full = G.geometry_summary(parsed, 300)
    assert full["truncated"] is False and len(full["faces"]) == 6
    json.dumps(full)


def test_summary_without_labels_warns():
    p = G.parse_tessellate_output(["BBOX 0 0 0 1 1 1", "FACE 1 Plane 1 0 0 0", "FACE 2 Plane 1 1 0 0"])
    s = G.geometry_summary(p, 10)
    assert s["labels_present"] is False and any("STEP adı yok" in w for w in s["warnings_tr"])
    assert G.geometry_summary(G.parse_tessellate_output([]), 10)["warnings_tr"]


def test_summary_label_groups_are_capped():
    lines = ["BBOX 0 0 0 1 1 1"] + [f"FACE {i} Plane 1 0 0 0 lab{i}" for i in range(1, 251)]
    s = G.geometry_summary(G.parse_tessellate_output(lines), 5)
    assert s["n_labels"] == 250 and len(s["label_groups"]) == 100 and s["label_groups_truncated"] is True


def test_suggest_patches_label_mode_default_names(parsed):
    r = G.suggest_patches(parsed, None, None, "label")
    names = {p["name"] for p in r["patches"]}
    assert {"inlet", "outlet", "wall_a_1", "wall_a_2", "wall_ab"} == names
    by = {p["name"]: p for p in r["patches"]}
    assert by["inlet"]["type"] == "inlet" and by["outlet"]["type"] == "outlet" and by["wall_ab"]["type"] == "wall"
    assert by["inlet"]["faces"] == [1] and by["inlet"]["labels"] == ["inlet"]
    assert any(l == "patch inlet type inlet label inlet" for l in r["patch_lines"])
    assert r["unassigned_faces"] == [6] and r["default_patch"] == "walls" and r["mode"] == "label"
    json.dumps(r)


def test_suggest_patches_label_mode_substring_warning_and_override(parsed):
    r = G.suggest_patches(parsed, ["wall_a", "wall_ab"], {"wall_a": "wall"}, "label")
    assert any("alt dize" in w for w in r["warnings_tr"])
    by = {p["name"]: p for p in r["patches"]}
    # later (longer) label overrides: wall_ab wins its face, wall_a keeps .1/.2 faces
    assert by["wall_a"]["faces"] == [3, 4] and by["wall_ab"]["faces"] == [5]
    assert [l.split()[1] for l in r["patch_lines"]] == ["wall_a", "wall_ab"]       # ascending label length


def test_suggest_patches_unmatched_names(parsed):
    r = G.suggest_patches(parsed, ["inlet", "nonexistent"], {"inlet": "inlet"}, "label")
    assert r["unmatched_names"] == ["nonexistent"] and any("nonexistent" in w for w in r["warnings_tr"])


def test_suggest_patches_faces_mode(parsed):
    r = G.suggest_patches(parsed, ["inlet", "outlet", "wall_a", "ghost"], {"outlet": "outlet"}, "faces")
    by = {p["name"]: p for p in r["patches"]}
    assert by["inlet"]["faces"] == [1] and by["outlet"]["faces"] == [2] and by["wall_a"]["faces"] == [3, 4]
    assert "patch inlet type inlet faces 1" in r["patch_lines"] and "patch wall_a type wall faces 3 4" in r["patch_lines"]
    assert r["unmatched_names"] == ["ghost"] and set(r["unassigned_faces"]) == {5, 6}


def test_suggest_patches_without_labels_warns():
    p = G.parse_tessellate_output(["BBOX 0 0 0 1 1 1", "FACE 1 Plane 1 0 0 0", "FACE 2 Plane 1 1 0 0"])
    r = G.suggest_patches(p, ["a"], None, "label")
    assert any("doğrulanamadı" in w for w in r["warnings_tr"])
    assert G.suggest_patches(p, None, None, "faces")["patches"] == []


def test_suggest_patches_errors(parsed):
    with pytest.raises(PmMcpError):
        G.suggest_patches(parsed, None, None, "nonsense")
    with pytest.raises(PmMcpError):
        G.suggest_patches(G.parse_tessellate_output([]), None, None, "label")


def test_suggest_patches_accepts_json_round_trip(parsed):
    rt = json.loads(json.dumps(parsed))               # int keys become strings
    assert G.suggest_patches(rt, None, None, "faces")["patches"]
    assert G.geometry_summary(rt, 10)["n_faces"] == 6


def test_tessellate_cmd(tmp_path):
    cfg = FakeCfg(Path("/opt/polyMesher"), (), tmp_path)
    assert G.tessellate_cmd(cfg, Path("a.step"), Path("out/cad.vtk"), None) == [
        "/opt/polyMesher", "--tessellate", "a.step", str(Path("out/cad.vtk"))]
    cmd = G.tessellate_cmd(cfg, Path("a.step"), Path("cad.vtk"), Path("ids.txt"))
    assert cmd[-2:] == ["cad.vtk", "ids.txt"]
    cfg2 = FakeCfg(Path("/x/fake"), ("python", "fake.py"), tmp_path)
    assert G.tessellate_cmd(cfg2, Path("a.step"), Path("c.vtk"), None)[:3] == ["python", "fake.py", "/x/fake"]


def test_geometry_cache_dir_keys(tmp_path):
    step = tmp_path / "a.step"
    step.write_text("ISO-10303-21; one")
    exe = tmp_path / "polyMesher"
    exe.write_bytes(b"exe-v1")
    cfg = FakeCfg(exe, (), tmp_path / "state")
    d1 = G.geometry_cache_dir(cfg, step)
    assert d1.parent == tmp_path / "state" / "geo_cache" and not d1.exists()
    assert G.geometry_cache_dir(cfg, step) == d1                                   # stable
    same_content = tmp_path / "copy.step"
    same_content.write_text("ISO-10303-21; one")
    assert G.geometry_cache_dir(cfg, same_content) == d1                           # content, not name
    step.write_text("ISO-10303-21; two")
    d2 = G.geometry_cache_dir(cfg, step)
    assert d2 != d1                                                                # new geometry
    exe.write_bytes(b"exe-v2 longer")
    assert G.geometry_cache_dir(cfg, step) != d2                                   # new exe
    ident = tmp_path / "ids.txt"
    ident.write_text("a")
    d3 = G.geometry_cache_dir(cfg, step, ident)
    assert d3 != G.geometry_cache_dir(cfg, step) and d3.name.startswith(G.geometry_cache_dir(cfg, step).name)


def test_store_and_load_parsed(tmp_path):
    cache = tmp_path / "geo_cache" / "k"
    p = G.store_parsed(cache, OUT.splitlines(), ident_given=True)
    assert (cache / "out.txt").read_text(encoding="utf-8").startswith("CADVIEW")
    assert p["faces"] and (cache / "parsed.json").is_file()
    back = G.load_parsed(cache)
    assert set(back["faces"]) == {1, 2, 3, 4, 5, 6} and back["facevol"][3] == [1, 2] and back["volumes"] == [(1, 100000.0)]
    assert G.load_parsed(tmp_path / "nothing") is None
    bad = tmp_path / "geo_cache" / "bad"
    G.store_parsed(bad, ["error: cannot read"])                                    # failed run is not cached as parsed
    assert not (bad / "parsed.json").exists()


def test_volume_names_and_boi_warning():
    """v33.9: 'VOLUME <id> <V> name <ad>'; a solid named BOI... is a body of influence (warning with the cfg line)."""
    lines = ["BBOX 0 0 0 1 1 1", "VOLUME 1 10 name CC", "VOLUME 2 5 name BOI_FlameTube", "FACE 1 Plane 1 0 0 0 a",
             "FACEVOL 1 1"]
    p = G.parse_tessellate_output(lines)
    assert p["volumes"] == [(1, 10.0), (2, 5.0)] and p["volume_names"] == {1: "CC", 2: "BOI_FlameTube"}
    s = G.geometry_summary(json.loads(json.dumps(p)), 10)          # JSON round trip (cache) keeps the names
    assert s["volumes"] == [{"id": 1, "volume": 10.0, "name": "CC"}, {"id": 2, "volume": 5.0, "name": "BOI_FlameTube"}]
    assert any("boiBody volume 2" in w for w in s["warnings_tr"])
    old = G.geometry_summary(G.parse_tessellate_output(["VOLUME 1 10", "FACE 1 Plane 1 0 0 0 a"]), 10)
    assert old["volumes"] == [{"id": 1, "volume": 10.0}] and not any("boiBody" in w for w in old["warnings_tr"])


def test_region_suggestion_for_touching_solids(tmp_path):
    lines = ["BBOX 0 0 0 2 1 1", "VOLUME 1 9 name Gaz", "VOLUME 2 1 name Metal"]
    lines += ["FACE 1 Plane 1 0 0 0 a", "FACE 2 Plane 1 1 0 0 b", "FACE 3 Plane 1 1 0 0 c", "FACE 4 Plane 1 2 0 0 d"]
    own = ["FACEVOL 1 1", "FACEVOL 2 1", "FACEVOL 3 2", "FACEVOL 4 2"]
    s = G.geometry_summary(G.parse_tessellate_output(lines + own), 10, tmp_path / "yok.vtk")["region_suggestion"]
    assert s["region_lines"] == ["region Gaz fluid volumes 1", "region Metal solid volumes 2"] and s["unsure"] == []
    (tmp_path / "cad.vtk").write_text(  # the triangles say that the solids are apart
        "POINTS 6 double\n0 0 0\n0 1 0\n0 0 1\n2 0 0\n2 1 0\n2 0 1\nPOLYGONS 2 8\n3 0 1 2\n3 3 4 5\nCELL_DATA 2\n"
        "SCALARS face int 1\nLOOKUP_TABLE default\n1\n4\n")
    pytest.importorskip("numpy")
    assert G.geometry_summary(G.parse_tessellate_output(lines + own), 10, tmp_path / "cad.vtk")["region_suggestion"] is None
    one = G.parse_tessellate_output(["VOLUME 1 9", lines[3], own[0]])
    assert G.geometry_summary(one, 10)["region_suggestion"] is None
