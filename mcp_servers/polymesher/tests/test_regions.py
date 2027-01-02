"""Çok bölgeli (CHT) ağ: 'region' satırlarının doğrulanması ve cht_ag.json'ın ağ sonucuna girmesi."""
import json

from polymesher_mcp import cfgtools, keyref, results

CFG = """geometry g.step
scale 0.001
mesher mimesh
minSize 0.3
maxSize 1
patch giris type inlet faces 1
region gaz fluid volumes 1
region metal solid volumes 2 3 maxSize 0.5 thicknessCells 3
layers n 3 growth 1.2 transition 0.272 patches gaz_to_metal
output openfoam vaka
"""


def codes(text, tmp_path):
    (tmp_path / "g.step").write_text("x")
    r = cfgtools.validate(text, cfg_dir=tmp_path, sandbox=None, catalog=keyref._load_snapshot(), max_threads=4)
    return {p.get("code") for p in r["errors"]}


def test_valid(tmp_path):
    assert codes(CFG, tmp_path) == set()


def test_errors(tmp_path):
    assert "region_mesher" in codes(CFG.replace("mesher mimesh\n", ""), tmp_path)
    assert "region_kinds" in codes(CFG.replace("gaz fluid", "gaz solid"), tmp_path)
    assert "region_volume" in codes(CFG.replace("volumes 1\n", "volumes 1 2\n"), tmp_path)
    assert "region_syntax" in codes(CFG.replace("thicknessCells 3", "thicknessCells 1"), tmp_path)
    assert "region_syntax" in codes(CFG.replace("region gaz", "region 1gaz"), tmp_path)
    assert "unknown_patch" in codes(CFG.replace("patches gaz_to_metal", "patches gaz_to_yok"), tmp_path)


def test_mesh_result(tmp_path):
    con = tmp_path / "vaka" / "constant"
    con.mkdir(parents=True)
    reg = [{"name": n, "type": t, "mesh": f"constant/{n}/polyMesh", "result": "gecti", "cells": c, "maxNonOrtho": o,
            "maxSkewness": 1.5, "seconds": 1, "patches": []} for n, t, c, o in (("gaz", "fluid", 100, 60.0), ("metal", "solid", 40, 65.0))]
    face = {"region": "gaz", "patch": "gaz_to_metal", "neighbourRegion": "metal", "neighbourPatch": "metal_to_gaz", "faces": 12}
    across = {"region": "metal", "patch": "metal_to_gaz", "neighbourRegion": "gaz", "measuredShare": 1, "cellsMedian": 3}
    (con / "cht_ag.json").write_text(json.dumps({"schema": "polymesher-cht/1", "regions": reg, "interfaces": [face],
                                                 "solidThickness": [across], "conformal": True}))
    r = results.mesh_result(log_path=None, foam_case=tmp_path / "vaka", fluent_msh=None)
    assert r["mesh"]["cells"] == 140 and r["quality"]["non_ortho_max"] == 65.0
    assert [x["name"] for x in r["regions"]] == ["gaz", "metal"] and r["interfaces"] == [face] and r["conformal"] is True
    assert r["solid_thickness"] == [across]
