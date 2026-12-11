"""WP2: results.py (mesh_result, records) and compare.py."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import _wp2_shim as S  # noqa: E402

S.install()
from polymesher_mcp import compare as C  # noqa: E402
from polymesher_mcp import results as R  # noqa: E402

O = S.ORNEK
SSAM = O / "SSAM_Gen5" / "bl_3katman"
SWIRLER = O / "swirler_polyMesher" / "foamCase"
CRM_R5_INVALID = O / "CRM_R5_External_Flow_polyMesher" / "foamCase_invalid"
CRM_R5_FAILED = O / "CRM_R5_External_Flow_polyMesher" / "foamCase_basarisiz_kayit"
CRM_R6_BL = O / "CRM_R6_onarilmis_polyMesher" / "foamCase_basarisiz_kayit"
BOI = O / "boi_silindir_polyMesher" / "foamCase"
BLOK = S.DATA / "openfoam1912_binary" / "blok_3x2x2"
ALL = set(R.ALL_INCLUDE)

needs_ssam = pytest.mark.skipif(not (SSAM / "log.txt").is_file(), reason="SSAM fixture missing")
needs_swirler = pytest.mark.skipif(not (SWIRLER / "polyMesher_kayit.json").is_file(), reason="swirler fixture missing")


def _size(o) -> int:
    return len(json.dumps(o, ensure_ascii=False))


@needs_ssam
def test_ssam_full_result_shape_and_size():
    r = R.mesh_result(log_path=SSAM / "log.txt", foam_case=SSAM / "foamCase", fluent_msh=None, include=ALL, job_id="J1")
    assert _size(r) < 60_000 and not r.get("truncated")
    assert r["source"]["job_id"] == "J1" and r["source"]["run_record"].endswith("polyMesher_kayit.json")
    assert r["verdict"] == "invalid" and r["complete"] and r["total_seconds"] == pytest.approx(146.8)
    assert r["quality"]["violations"]["faces_above_non_ortho"] == 52
    assert r["quality"]["limits"] == {"maxNonOrtho": 70.0, "maxSkewness": 4.0}
    assert r["mesh"]["cells"] == 288949
    assert len(r["stages"]) == 12 and r["pass_count"] == 1
    bl = r["bl"]["patches"][0]
    assert bl["patch"] == "ucak" and bl["full"] == 25229 and bl["no_layer"] == 12 and len(bl["d"]) == 3
    assert bl["ratios"] == [1.2, 1.2] and bl["order_violations"] == 21 and bl["nonpositive_projection"] == 74
    assert r["bl"]["record"]["columns_per_patch"] == {"ucak": 23358}
    assert r["volratio"]["SC_max"] == pytest.approx(866.373) and r["volratio"]["R_tum"]["max"] == pytest.approx(866.373)
    assert r["planar"]["log"]["ustu_sonra"] == 6185 and r["planar"]["record"]["ustu_sonra"] == 6185
    assert r["run_record"]["sonuc"] == "basarisiz:CHECK" and len(r["run_record"]["geometry_sha256"]) == 64
    assert r["run_record"]["cfg_text_available"] is True
    assert r["files"]["bl_kayit.json"]["exists"] and r["files"]["polyMesher_kayit.json"]["bytes"] > 1000
    assert r["warnings_tr"] and r["errors"]
    assert r["record_verdict"] == "invalid"
    json.dumps(r)


@needs_ssam
def test_include_selects_sections():
    r = R.mesh_result(log_path=SSAM / "log.txt", foam_case=SSAM / "foamCase", fluent_msh=None, include={"quality"})
    assert r["quality"] and r["stages"] is None and r["bl"] is None and r["run_record"] is None
    assert r["planar"] is None and r["volratio"] is None and r["warnings_tr"] is None
    assert r["errors"]                                   # errors are always reported
    d = R.mesh_result(log_path=SSAM / "log.txt", foam_case=SSAM / "foamCase", fluent_msh=None)
    assert d["stages"] and d["quality"] and d["bl"] and d["run_record"] and d["warnings_tr"] is not None
    assert d["planar"] is None and d["volratio"] is None and d["polymesh_check"] is None


@needs_swirler
def test_swirler_records_without_log():
    r = R.mesh_result(log_path=None, foam_case=SWIRLER, fluent_msh=None, include=ALL)
    assert r["verdict"] == "valid" and r["mesh"]["cells"] == 253331
    assert [s["name"] for s in r["stages"]][:3] == ["SURFACE", "REGIONS", "BL"]
    assert r["total_seconds"] and r["total_seconds"] > 5
    assert r["bl"]["record"]["columns"] == 30609
    assert r["bl"]["record"]["columns_per_patch"] == {"plenum_wall": 700, "chamber_wall": 5211, "swirler_wall": 24698}
    assert r["bl"]["request"]["n"] == 3
    assert r["volratio"]["source"] == "run_record" and r["volratio"]["R_tum"]["max"] > 1
    assert r["planar"]["record"]["tolerans"] == 0.05
    assert r["quality"]["limits"] == {"maxNonOrtho": 70, "maxSkewness": 4}    # from the record's ayarlar
    assert r["surface_reuse"]["kullanildi"] is True
    assert _size(r) < 60_000


@pytest.mark.parametrize("case,verdict", [(CRM_R5_INVALID, "invalid"), (CRM_R5_FAILED, "failed")])
def test_crm_r5_records(case, verdict):
    if not (case / "polyMesher_kayit.json").is_file():
        pytest.skip("fixture missing")
    r = R.mesh_result(log_path=None, foam_case=case, fluent_msh=None, include=ALL)
    assert r["verdict"] == verdict and _size(r) < 60_000
    assert r["run_record"]["asamalar"]
    json.dumps(r)


def test_failed_record_gives_failed_stage():
    if not (CRM_R5_FAILED / "polyMesher_kayit.json").is_file():
        pytest.skip("fixture missing")
    r = R.mesh_result(log_path=None, foam_case=CRM_R5_FAILED, fluent_msh=None)
    assert any(s["state"] == "failed" for s in r["stages"])


def test_bl_record_streaming_matches_full_parse():
    p = BOI / "bl_kayit.json"
    if not p.is_file():
        pytest.skip("fixture missing")
    s = R.summarize_bl_record(p)
    data = json.loads(p.read_text(encoding="utf-8"))
    names = data["yamalar"]
    expect: dict = {}
    for i in data["sutunlar"]["yama"]:
        expect[names[i]] = expect.get(names[i], 0) + 1
    assert s["columns_per_patch"] == expect and s["columns"] == len(data["sutunlar"]["yama"])
    assert s["header_only"] is False and s["request"]["n"] == 4 and s["sema"] == data["sema"]
    assert s["geometry_sha256"] == data["girdi"]["sha256"]


def test_bl_record_over_limit_is_header_only():
    p = BOI / "bl_kayit.json"
    if not p.is_file():
        pytest.skip("fixture missing")
    s = R.summarize_bl_record(p, max_mb=0.001)
    assert s["columns_per_patch"] is None and s["header_only"] is True and s["yamalar"] == ["duvar"]
    assert "yalnız başlık" in s["note_tr"]
    if (CRM_R6_BL / "bl_kayit.json").is_file():       # 260 MB record: header only with the default limit
        big = R.summarize_bl_record(CRM_R6_BL / "bl_kayit.json")
        assert big["columns_per_patch"] is None and big["size_mb"] > 200


def test_bl_record_streaming_handles_chunk_boundaries(tmp_path, monkeypatch):
    vals = [0, 1, 12, 2, 0, 1, 1, 10] * 3000
    p = tmp_path / "bl_kayit.json"
    p.write_text('{"sema": "x", "yamalar": ["a","b"], "sutunlar": {"yama": [' + ",\n".join(map(str, vals)) + '], "dugum": [1]}}')
    monkeypatch.setattr(R, "_HEAD_BYTES", 1000)       # force several chunks inside numbers
    s = R.summarize_bl_record(p)
    assert s["columns"] == len(vals)
    cp = s["columns_per_patch"]
    assert cp == {"a": 6000, "b": 9000, "yama2": 3000, "yama10": 3000, "yama12": 3000}


def test_run_record_summary_and_cfg_text():
    p = SWIRLER / "polyMesher_kayit.json"
    if not p.is_file():
        pytest.skip("fixture missing")
    s = R.summarize_run_record(p)
    assert s["sema"].startswith("polyMesher.kayit") and s["sonuc"] == "tamam" and s["ayarlar"]["maxNonOrtho"] == 70
    assert "geometry" in R.record_cfg_text(p)
    assert R.record_cfg_text(Path("/nonexistent/x.json")) is None
    bad = R.summarize_run_record(Path("/nonexistent/x.json"))
    assert "error_tr" in bad


def test_broken_record_does_not_crash(tmp_path):
    (tmp_path / "polyMesher_kayit.json").write_text("{not json")
    r = R.mesh_result(log_path=None, foam_case=tmp_path, fluent_msh=None)
    assert r["verdict"] is None and r["run_record"]["error_tr"]


def test_polymesh_check_on_binary_fixture():
    r = R.mesh_result(log_path=None, foam_case=BLOK, fluent_msh=None, include={"polymesh_check"})
    chk = r["polymesh_check"]
    assert chk["ok"] is True and chk["nCells"] == 12 and chk["nFaces"] == 52
    assert r["mesh"]["cells"] == 12 and r["mesh"]["points"] == 36 and r["mesh"]["internal_faces"] == 20
    assert r["files"]["polyMesh/owner"]["exists"]
    # an unrelated dir: no crash, no check
    r2 = R.mesh_result(log_path=None, foam_case=BLOK.parent, fluent_msh=None, include={"polymesh_check"})
    assert r2["polymesh_check"] is None


def test_nothing_given_and_cfg_text_limits():
    r = R.mesh_result(log_path=None, foam_case=None, fluent_msh=None)
    assert r["verdict"] is None and r["mesh"]["cells"] is None and r["files"] == {}
    r = R.mesh_result(log_path=None, foam_case=None, fluent_msh=None, cfg_text="geometry a.step\nmaxNonOrtho 65\nmaxSkewness 3.5\n")
    assert r["quality"]["limits"] == {"maxNonOrtho": 65.0, "maxSkewness": 3.5}


def test_relative_record_paths_resolved_from_cwd(tmp_path):
    cwd = tmp_path / "cfgdir"
    (cwd / "foamCase").mkdir(parents=True)
    src = SWIRLER / "polyMesher_kayit.json"
    if not src.is_file():
        pytest.skip("fixture missing")
    (cwd / "foamCase" / "polyMesher_kayit.json").write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
    logdir = tmp_path / "jobs" / "J"
    logdir.mkdir(parents=True)
    (logdir / "log.txt").write_text("[STAGE] SURFACE begin\n[STAGE] SURFACE end 1s\n[RECORD] foamCase/polyMesher_kayit.json\n"
                                    "RESULT: mesh valid, all quality limits met  (2.0s)\n")
    r = R.mesh_result(log_path=logdir / "log.txt", foam_case=None, fluent_msh=None, cwd=cwd)
    assert r["source"]["run_record"] == str(cwd / "foamCase" / "polyMesher_kayit.json")
    assert r["verdict"] == "valid" and r["total_seconds"] == 2.0


def test_payload_cap_truncates_and_flags():
    big = {"run_record": {"asamalar": [{"ad": "x" * 50}] * 2000}, "surface": {"a": "y" * 100}, "planar": None,
           "bl": None, "quality": None, "warnings_tr": ["w"] * 10, "stages": []}
    out = R._fit(big, limit=1000)
    assert out["truncated"] is True and "run_record.asamalar" in out["truncated_keys"]
    assert out["run_record"]["asamalar"] == []


# --------------------------------------------------------------------------------------------- compare
@needs_ssam
@needs_swirler
def test_compare_results_two_runs():
    a = R.mesh_result(log_path=SSAM / "log.txt", foam_case=SSAM / "foamCase", fluent_msh=None, job_id="A")
    b = R.mesh_result(log_path=None, foam_case=SWIRLER, fluent_msh=None)
    cfg_diff = {"added": [], "removed": [], "changed": [{"key": "minSize", "old": "1", "new": "2", "affects": "surface+volume"}],
                "invalidates": {"surface": ["minSize"], "volume": []}, "surface_reusable": False}
    c = C.compare_results(a, b, cfg_diff)
    json.dumps(c)
    assert c["a"]["label"] == "A" and c["b"]["label"].endswith("foamCase")
    assert c["a"]["verdict"] == "invalid" and c["b"]["verdict"] == "valid"
    assert c["delta"]["cells"] == 253331 - 288949 and c["delta"]["cells_pct"] < 0
    assert {s["name"] for s in c["delta"]["stages"]} >= {"SURFACE", "POLYQUALITY"}
    assert c["same_geometry"] is False
    assert c["delta"]["quality"]["nonOrthoMax"]["a"] == pytest.approx(84.16) and c["delta"]["quality"]["nonOrthoMax"]["b"] is None
    assert {r["patch"] for r in c["bl"]} >= {"ucak"}
    assert c["cfg_diff"] is cfg_diff and c["deep_job_id"] is None
    assert any("Sonuç değişti" in n for n in c["notes_tr"]) and any("yüzey" in n for n in c["notes_tr"])


@needs_ssam
def test_compare_identical_runs_has_zero_deltas():
    a = R.mesh_result(log_path=SSAM / "log.txt", foam_case=SSAM / "foamCase", fluent_msh=None)
    c = C.compare_results(a, a, None)
    assert c["delta"]["cells"] == 0 and c["delta"]["total_s"] == 0 and c["same_geometry"] is True
    assert c["delta"]["quality"]["violations"]["faces_above_non_ortho"]["delta"] == 0
    assert c["notes_tr"] == [] and c["cfg_diff"] is None


def test_compare_handles_empty_results():
    e = R.mesh_result(log_path=None, foam_case=None, fluent_msh=None)
    c = C.compare_results(e, e, None)
    assert c["delta"]["cells"] is None and c["same_geometry"] is None and c["bl"] == []
