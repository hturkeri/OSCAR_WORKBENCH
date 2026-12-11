"""WP2: quality / compare-deep worker on the binary OpenFOAM fixtures."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import _wp2_shim as S  # noqa: E402

S.install()
pytest.importorskip("numpy")
from polymesher_mcp import worker as W  # noqa: E402

BIN = S.DATA / "openfoam1912_binary"
BLOK, TEK = BIN / "blok_3x2x2", BIN / "tek_hucre"


def _run(tmp_path, *argv, name="result.json"):
    out = tmp_path / name
    rc = W.main([*argv, "--out", str(out)])
    return rc, json.loads(out.read_text(encoding="utf-8"))


def test_quality_default_metrics_blok(tmp_path, capsys):
    rc, r = _run(tmp_path, "quality", "--case", str(BLOK))
    assert rc == 0 and r["ok"] is True and r["kind"] == "quality"
    assert r["mesh"] == {"cells": 12, "faces": 52, "internal_faces": 20, "points": 36,
                         "patches": [{"name": "walls", "type": "wall", "n_faces": 32}]}
    assert r["validation"]["ok"] is True and r["validation"]["issues"] == [] and r["audit"] is None
    ids = [m["id"] for m in r["metrics"]]
    from polymesher_mcp import pmlib
    assert ids == list(pmlib.pmgui("quality").DEFAULT_METRICS)
    for m in r["metrics"]:
        assert {"id", "display_name", "units", "thresholds", "summary", "histogram", "worst"} <= set(m), m
        assert {"count", "min", "max", "mean", "percentiles", "beyond_warn", "beyond_fail", "na", "invalid"} <= set(m["summary"])
        h = m["histogram"]
        assert len(h["edges"]) == len(h["counts"]) + 1 == 11
        assert sum(h["counts"]) + h["below"] + h["above"] == m["summary"]["valid"]
    sk = next(m for m in r["metrics"] if m["id"] == "of_skewness")
    assert sk["summary"]["count"] == 52 and sk["summary"]["valid"] == 52 and sk["thresholds"]["fail"] is not None
    nonorth = next(m for m in r["metrics"] if m["id"] == "of_non_orthogonality")
    assert nonorth["summary"]["na"] == 32 and nonorth["summary"]["valid"] == 20      # boundary faces are N/A
    vol = next(m for m in r["metrics"] if m["id"] == "cell_volume")
    assert vol["summary"]["mean"] == pytest.approx(1.0 / 12) and len(vol["worst"]) == 10 and vol["worst"][0]["id"] in range(12)
    assert "[WORKER]" in capsys.readouterr().out                  # progress goes to stdout (= the job log)
    json.dumps(r)


def test_quality_options_scope_bins_worst_audit(tmp_path):
    rc, r = _run(tmp_path, "quality", "--case", str(BLOK), "--metrics", "cell_volume,of_skewness", "--bins", "4",
                 "--worst", "2", "--patches", "walls", "--audit")
    assert rc == 0
    assert [m["id"] for m in r["metrics"]] == ["cell_volume", "of_skewness"]
    assert all(len(m["histogram"]["counts"]) == 4 and len(m["worst"]) <= 2 for m in r["metrics"])
    assert "patch=walls" in r["scope"]
    au = r["audit"]
    assert au["sonuc"]["gecti"] is True and au["sayilar"]["hucre"] == 12 and "olculer_ozet" in au and au["sert"]
    assert len(json.dumps(au)) < 30_000


def test_quality_space_separated_metrics_and_bl_scope(tmp_path):
    rc, r = _run(tmp_path, "quality", "--case", str(BLOK), "--metrics", "cell_volume", "of_skewness", "--bl-patch", "walls")
    assert rc == 0 and [m["id"] for m in r["metrics"]] == ["cell_volume", "of_skewness"]
    assert "BL(walls)" in r["scope"]


def test_unknown_metric_is_reported_not_fatal(tmp_path):
    rc, r = _run(tmp_path, "quality", "--case", str(TEK), "--metrics", "cell_volume", "no_such_metric")
    assert rc == 0
    assert r["metrics"][0]["summary"]["count"] == 1
    assert r["metrics"][1]["id"] == "no_such_metric" and "Bilinmeyen ölçüt" in r["metrics"][1]["error_tr"]


def test_case_dir_forms_are_accepted(tmp_path):
    # the fixture dirs are polyMesh dirs themselves; a case dir with constant/polyMesh works as well
    import shutil
    case = tmp_path / "case" / "constant"
    case.mkdir(parents=True)
    shutil.copytree(BLOK, case / "polyMesh")
    rc, r = _run(tmp_path, "quality", "--case", str(tmp_path / "case"), "--metrics", "cell_volume")
    assert rc == 0 and r["mesh"]["cells"] == 12


def test_user_errors_give_rc2_and_error_json(tmp_path):
    rc, r = _run(tmp_path, "quality", "--case", str(BLOK), "--patches", "nope")
    assert rc == 2 and r["ok"] is False and "Bilinmeyen yama" in r["error_tr"] and "walls" in r["error_tr"]
    rc, r = _run(tmp_path, "quality", "--case", str(tmp_path / "missing"), name="r2.json")
    assert rc == 2 and "okunamadı" in r["error_tr"]
    rc, r = _run(tmp_path, "quality", name="r3.json")
    assert rc == 2 and "--case" in r["error_tr"]
    rc, r = _run(tmp_path, "compare-deep", "--a", str(BLOK), "--b", str(tmp_path / "missing"), name="r4.json")
    assert rc == 2 and "bulunamadı" in r["error_tr"]


def test_compare_deep(tmp_path):
    rc, r = _run(tmp_path, "compare-deep", "--a", str(TEK), "--b", str(BLOK))
    assert rc == 0 and r["kind"] == "compare-deep" and r["a_audit"]["sayilar"]["hucre"] == 1
    assert r["b_audit"]["sayilar"]["hucre"] == 12 and r["olculer_fark"] and "walls" in r["sinir"]["yamalar"]
    assert r["a_audit"]["sonuc"]["gecti"] is True
    assert len(json.dumps(r)) < 60_000


def test_result_file_is_atomic_and_leading_worker_token_accepted(tmp_path):
    out = tmp_path / "sub" / "result.json"
    assert W.main(["--worker", "quality", "--case", str(TEK), "--out", str(out), "--metrics", "cell_volume"]) == 0
    assert out.is_file() and not list(out.parent.glob("*.tmp"))
    assert W.main(["quality", "--bogus-flag-only"]) == 2                      # argparse error -> return code, no exception


def test_worker_as_subprocess_no_qt_no_mcp(tmp_path):
    out = tmp_path / "r.json"
    code = (
        "import sys; sys.path.insert(0, %r); import _wp2_shim as S; S.install()\n"
        "import polymesher_mcp.worker as W\n"
        "assert 'numpy' not in sys.modules, 'numpy imported at module import'\n"
        "rc = W.main(['quality', '--case', %r, '--out', %r, '--audit'])\n"
        "bad = [m for m in ('PyQt5','PySide6','PyQt6','vtk','mcp') if m in sys.modules]\n"
        "print('RC', rc, 'BAD', bad)\n" % (str(Path(__file__).parent), str(BLOK), str(out))
    )
    p = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, timeout=300)
    assert p.returncode == 0, p.stderr
    assert "RC 0 BAD []" in p.stdout, p.stdout
    assert json.loads(out.read_text(encoding="utf-8"))["ok"] is True


def test_jsonable_handles_numpy_and_nonfinite():
    import numpy as np
    j = W._jsonable({"a": np.float64(1.5), "b": np.arange(3), "c": float("nan"), "d": float("inf"), "e": (1, 2), 3: np.int64(4)})
    assert j == {"a": 1.5, "b": [0, 1, 2], "c": None, "d": "inf", "e": [1, 2], "3": 4}
    json.dumps(j)
