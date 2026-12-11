"""WP2: log parsing (logparse.py) against every log fixture of the repo."""
from __future__ import annotations

import glob
import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import _wp2_shim as S  # noqa: E402

S.install()
from polymesher_mcp import logparse as L  # noqa: E402

RUN_LOGS = sorted(glob.glob(str(S.DATA / "run_log" / "*.log")))
BL_LOGS = sorted(glob.glob(str(S.DATA / "bl_log" / "*.log")))
SSAM_LOG = S.ORNEK / "SSAM_Gen5" / "bl_3katman" / "log.txt"
ALL_LOGS = RUN_LOGS + BL_LOGS + ([str(SSAM_LOG)] if SSAM_LOG.is_file() else [])


def _lines(path) -> list[str]:
    return Path(path).read_text(encoding="utf-8", errors="replace").splitlines()


def test_fixture_counts():
    assert len(RUN_LOGS) == 6 and len(BL_LOGS) == 9


@pytest.mark.parametrize("path", ALL_LOGS, ids=lambda p: Path(p).name)
def test_every_fixture_parses_and_is_json(path):
    r = L.parse_log_file(Path(path))
    json.dumps(r)                                   # serialisable
    assert r["progress"]["n_stages"] == 12
    assert 0.0 <= r["progress"]["fraction"] <= 1.0
    assert r["verdict"] in (None, "valid", "valid_limits_exceeded", "invalid", "surface_only", "failed")
    if r["complete"]:
        assert r["progress"]["fraction"] == 1.0
        assert r["total_seconds"] is not None
    for st in r["stages"]:
        assert st["state"] in L.STATE_TR


def test_ssam_invalid_with_violations():
    if not SSAM_LOG.is_file():
        pytest.skip("SSAM log not in this copy")
    r = L.parse_log_file(SSAM_LOG)
    assert r["verdict"] == "invalid"
    assert r["result_line"].startswith("MESH INVALID")
    assert r["complete"] is True and r["total_seconds"] == pytest.approx(146.8)
    q = r["quality"]
    assert q["violations"] == {"faces_above_non_ortho": 52, "faces_above_skewness": 0, "cells_below_limits": 66}
    assert q["non_ortho_max"] == pytest.approx(84.16)
    assert q["non_ortho_avg"] == pytest.approx(6.89)
    assert q["skewness_max"] == pytest.approx(3.731)
    assert q["limits"] == {"maxNonOrtho": 70.0, "maxSkewness": 4.0}
    assert q["oq_min"] == pytest.approx(0.00682336) and q["oq_threshold"] == 0.1 and q["oq_below"] == 165
    assert q["negative_volumes"] == 0 and q["negative_face_pyramids"] == 0
    assert r["mesh"]["cells"] == 288949 and r["mesh"]["faces"] == 1830323 and r["mesh"]["internal_faces"] == 1801212
    assert [p["name"] for p in r["mesh"]["patches"]] == ["inlet", "outlet", "farfield", "ucak"]
    assert r["pass_count"] == 1
    assert any("sıra ihlali" in w for w in r["warnings_tr"])
    assert any("layer order" in e for e in r["errors"])


def test_kutu_fail_regions_failed_with_error_line():
    r = L.parse_log_file(S.DATA / "bl_log" / "kutu_fail.log")
    by = {s["name"]: s for s in r["stages"]}
    assert by["REGIONS"]["state"] == "failed" and "yokboyle" in by["REGIONS"]["reason"]
    assert by["SURFACE"]["state"] == "done"
    assert any("yokboyle" in e for e in r["errors"])
    assert r["verdict"] == "failed" and r["complete"] is False
    assert r["progress"]["current_stage"] == "REGIONS" and r["progress"]["stage_index"] == 2


def test_kutu_legar_has_no_stages():
    r = L.parse_log_file(S.DATA / "bl_log" / "kutu_legar.log")
    assert r["has_stages"] is False and r["stages"] == []
    assert r["pass_count"] == 0 and r["progress"]["current_stage"] is None
    assert r["errors"]


def test_old_backend_log_without_stage_lines():
    r = L.parse_log_file(S.DATA / "bl_log" / "kutu_tr_eski_arka_uc.log")
    assert r["has_stages"] is False
    assert r["verdict"] == "valid" and r["mesh"]["cells"] == 28242


@pytest.mark.parametrize("name", ["kutu_yuzey_yerel.log", "swirler_yuzey_yerel.log"])
def test_surface_only_logs(name):
    r = L.parse_log_file(S.DATA / "run_log" / name)
    assert r["verdict"] == "surface_only"
    assert r["result_line"].startswith("surface mesh generated")
    assert r["progress"]["fraction"] == 1.0


def test_valid_and_limits_exceeded_verdicts():
    assert L.parse_log_file(S.DATA / "run_log" / "swirler_varsayilan.log")["verdict"] == "valid"
    r = L.parse_log_file(S.DATA / "run_log" / "kutu_ayarli.log")
    assert r["verdict"] == "valid_limits_exceeded"
    assert L.verdict_from_result("mesh valid, all quality limits met  (1s)") == "valid"
    assert L.verdict_from_result("garbled") is None and L.verdict_from_result(None) is None


def test_completed_run_marks_unreached_stages_skipped():
    r = L.parse_log_file(S.DATA / "run_log" / "kutu_varsayilan.log")
    assert all(s["state"] in ("done", "skipped") for s in r["stages"])


@pytest.mark.parametrize("path", ALL_LOGS, ids=lambda p: Path(p).name)
def test_progress_is_monotone_on_growing_prefix(path):
    lines = _lines(path)
    step = max(1, len(lines) // 150)
    prev = -1.0
    for n in list(range(0, len(lines), step)) + [len(lines)]:
        f = L.parse_log_lines(lines[:n])["progress"]["fraction"]
        assert f >= prev - 1e-9, (path, n, f, prev)
        prev = f


def test_progress_second_surface_pass_is_pass_two_and_monotone():
    pre = ["[STAGE] SURFACE begin", "[STAGE] SURFACE end 1.0s", "[STAGE] REGIONS begin", "[STAGE] REGIONS end 0.1s",
           "[STAGE] BL begin", "[STAGE] BL end 1.0s", "[STAGE] TET begin", "[STAGE] TET end 2.0s"]
    p1 = L.parse_log_lines(pre)
    assert p1["pass_no"] == 1
    p2 = L.parse_log_lines(pre + ["[STAGE] SURFACE begin"])
    assert p2["pass_no"] == 2 and p2["pass_count"] == 2
    assert p2["progress"]["current_stage"] == "SURFACE"
    assert p2["progress"]["fraction"] >= p1["progress"]["fraction"]
    states = {s["name"]: s["state"] for s in p2["stages"]}
    assert states["TET"] == "pending" and states["SURFACE"] == "running"
    p3 = L.parse_log_lines(pre + ["[STAGE] SURFACE begin", "[STAGE] SURFACE end 1.0s"])
    assert p3["progress"]["fraction"] >= p2["progress"]["fraction"]


def test_running_log_and_finished_flag():
    lines = ["[STAGE] SURFACE begin", "[STAGE] SURFACE end 1.0s", "[STAGE] REGIONS begin"]
    live = L.parse_log_lines(lines)
    assert live["verdict"] is None and live["progress"]["current_stage"] == "REGIONS"
    assert {s["name"]: s["state"] for s in live["stages"]}["REGIONS"] == "running"
    dead = L.parse_log_lines(lines, finished=True)
    assert {s["name"]: s["state"] for s in dead["stages"]}["REGIONS"] == "failed"
    assert dead["verdict"] == "failed"
    cancelled = L.parse_log_lines(lines, finished=True, cancelled=True)
    assert {s["name"]: s["state"] for s in cancelled["stages"]}["REGIONS"] == "cancelled"


def test_write_failure_is_reported():
    r = L.parse_log_lines(["[STAGE] SURFACE begin", "[STAGE] SURFACE end 1s", "[STAGE] WRITE begin",
                           "[STAGE] WRITE fail No space left on device"])
    assert r["write_failure"] == "No space left on device" and "Disk dolu" in r["write_failure_tr"]
    assert r["verdict"] == "failed"


def test_empty_input():
    r = L.parse_log_lines([])
    assert r["verdict"] is None and r["stages"] == [] and r["progress"]["fraction"] == 0.0


def test_parse_log_file_cache_missing_and_encoding(tmp_path):
    p = tmp_path / "log.txt"
    assert L.parse_log_file(p)["log_missing"] is True
    p.write_bytes("[STAGE] SURFACE begin\n".encode("utf-8"))
    a = L.parse_log_file(p)
    a["stages"].clear()                              # callers may mutate: the cache hands out copies
    assert len(L.parse_log_file(p)["stages"]) == 12
    p.write_bytes("[STAGE] SURFACE begin\n[STAGE] SURFACE end 1.5s\nerror: yama 'şüğ' bulunamadı\n".encode("cp1254"))
    r = L.parse_log_file(p)
    assert r["errors"] and "bulunamad" in r["errors"][0]
    assert {s["name"]: s["state"] for s in r["stages"]}["SURFACE"] == "done"


def test_job_status_extras():
    e = L.job_status_extras(S.DATA / "run_log" / "swirler_varsayilan.log", tail=5)
    assert e["verdict"] == "valid" and e["progress"] == 1.0 and e["n_stages"] == 12
    assert len(e["last_lines"]) == 5 and e["last_lines"][-1].startswith("RESULT")
    assert e["current_stage"] == "WRITE" and e["current_stage_tr"] == "Yazma"
    missing = L.job_status_extras(Path("/nonexistent/log.txt"))
    assert missing["verdict"] is None and missing["stages"] == []


def test_surface_reuse_and_volratio_extracted():
    r = L.parse_log_file(S.DATA / "run_log" / "swirler_varsayilan.log")
    json.dumps(r)
    # structure is present even if the fixture has no such lines
    assert "surface_reuse" in r and "volratio" in r and "planar" in r


def test_qt_and_numpy_not_imported():
    code = (
        "import sys; sys.path.insert(0, %r); import _wp2_shim as S; S.install()\n"
        "import polymesher_mcp.logparse, polymesher_mcp.results, polymesher_mcp.compare, polymesher_mcp.geometry, "
        "polymesher_mcp.worker\n"
        "from pathlib import Path\n"
        "polymesher_mcp.logparse.parse_log_file(Path(%r))\n"
        "bad = [m for m in ('PyQt5','PySide6','PyQt6','vtk','mcp','numpy') if m in sys.modules]\n"
        "print('BAD', bad)\n" % (str(Path(__file__).parent), str(S.DATA / "run_log" / "kutu_varsayilan.log"))
    )
    out = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr
    assert "BAD []" in out.stdout, out.stdout
