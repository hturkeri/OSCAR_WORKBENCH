"""SCDOC (SpaceClaim) Dış Veri -> polyMesher yama eşlemesi (MATCH satırları)."""
from types import SimpleNamespace as NS

from workbench.core.registry import CellType
from workbench.engines import mesher_cfg as mc
from workbench.engines.external_data import classify
from workbench.engines.mesh_polymesher import PolyMesherEngine


def test_classify_scdoc(tmp_path):
    p = tmp_path / "m.scdoc"
    p.write_bytes(b"PK")
    assert classify(p)[0] == "scdoc"


def test_parse_match_lines():
    r = mc.parse_match_lines(["FACE 1 Plane 1 0 0 0 scdoc:0:35", "MATCH 68 0:236", "MATCH 7 0:53", "x"])
    assert r["tags"] == {"0:236": 68, "0:53": 7} and r["error"] == ""
    assert mc.parse_match_lines(["MATCHERROR the CAD has 3 faces"])["error"]
    assert mc.parse_match_lines([])["error"]


def test_patches_from_monikers():
    up = NS(type=CellType.GEOMETRY, outputs={"named_selections": [
        {"name": "inlet", "monikers": ["0:236"]}, {"name": "outlet", "monikers": ["0:53"]},
        {"name": "swirler wall", "monikers": ["0:50", "0:56"]}, {"name": "walls", "monikers": ["0:9"]},
        {"name": "lost", "monikers": ["0:999"]}]})
    ctx = NS(inputs=[up], cell=NS(settings={"patch_map": {"outlet": "outlet"}}), log=lambda s: None)
    info = {"faces": {i: {} for i in range(1, 9)},
            "match": {"tags": {"0:236": 1, "0:53": 2, "0:50": 3, "0:56": 4, "0:9": 5}, "error": ""}}
    patches, missing, unassigned, labels = PolyMesherEngine()._patches_from_monikers(ctx, info)
    assert patches == [("inlet", "inlet", [1]), ("outlet", "outlet", [2]), ("swirler_wall", "wall", [3, 4])]
    assert missing == ["lost"] and unassigned == [5, 6, 7, 8] and labels == {}
