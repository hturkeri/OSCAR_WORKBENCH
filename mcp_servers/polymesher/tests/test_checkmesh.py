"""checkMesh çıktısının ayrıştırılması (çalışma zamanı gerekmez) ve worker argümanları."""
from pathlib import Path

from polymesher_mcp import checkmesh, worker

DATA = Path(__file__).parent / "data" / "checkmesh"


def test_parse_failed_mesh():
    r = checkmesh.parse((DATA / "aerojet_4_hata.log").read_text(encoding="utf-8").splitlines())
    assert r["finished"] and not r["mesh_ok"] and r["failed_checks"] == 4
    assert r["mesh"]["cells"] == 1936798
    assert r["counts"]["face_tets"] == 5817 and r["counts"]["under_determined_cells"] == 2467
    assert r["counts"]["concave_cells"] == 294851 and r["counts"]["low_weight_faces"] == 7
    assert abs(r["metrics"]["cell_determinant_min"] - 7.0081865e-05) < 1e-12
    assert r["sets"]["lowQualityTetFaces"] == 4892 and len(r["errors"]) == 4


def test_parse_ok_mesh():
    lines = ["    Mesh non-orthogonality Max: 20 average: 5", "    Max skewness = 0.5 OK.", "", "Mesh OK.", "", "End"]
    r = checkmesh.parse(lines)
    assert r["mesh_ok"] and r["failed_checks"] == 0 and r["errors"] == []


def test_worker_args():
    a, _ = worker._parser().parse_known_args(["checkmesh", "--out", "x.json", "--case", "c", "--cm-args=-allGeometry -allTopology"])
    assert a.kind == "checkmesh" and a.cm_args.split() == ["-allGeometry", "-allTopology"]
