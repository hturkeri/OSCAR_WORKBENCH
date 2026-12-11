"""Otomatik ayar iyileştirme (tune): karar mantığı (tuner.py), arka plan iş süreci ve MCP varsayılanı."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from conftest import MESHER_DIR  # noqa: E402
from polymesher_mcp import results, tuner  # noqa: E402

RUN_LOGS = MESHER_DIR / "tests" / "data" / "run_log"
SSAM = MESHER_DIR / "ornek" / "SSAM_Gen5" / "bl_3katman" / "log.txt"


def _m(**kw):
    base = {"verdict": "valid", "valid": True, "violations": 0, "non_ortho_max": 65.0, "skewness_max": 3.75,
            "oq_min": 0.2, "vr_max": 24.5, "vr_p99": 6.9, "planar_above": 158, "faces": 42060, "cells": 8100}
    base.update(kw)
    return base


# --------------------------------------------------------------------------------------------- tuner
def test_score_orders_validity_violations_and_quality():
    good = tuner.score(_m(vr_max=6.0, oq_min=0.35), 8100)
    base = tuner.score(_m(), 8100)
    viol = tuner.score(_m(violations=3), 8100)
    inval = tuner.score(_m(valid=False, verdict="invalid"), 8100)
    assert good < base < viol < inval
    # hücre sayısı patlaması cezalandırılır
    assert tuner.score(_m(vr_max=6.0, oq_min=0.35, cells=20000), 8100) > good


def test_propose_ladder_and_tried():
    s = tuner.current_settings({})
    p = tuner.propose(_m(), s, set())
    ids = [x["id"] for x in p]
    assert ids[0] == "mvr8" and "mvr5" in ids and any(i.startswith("vss") for i in ids)
    assert all(set(x["set"]) <= set(tuner.TUNABLE) for x in p)
    p2 = tuner.propose(_m(), tuner.current_settings({"maxVolumeRatio": "8"}), {"mvr8"})
    assert [x["id"] for x in p2][0] == "mvr5"
    # sağlıklı ağ: öneri yok
    assert tuner.propose(_m(vr_max=3.0, oq_min=0.5, non_ortho_max=40.0, skewness_max=1.0), s, set()) == []


def test_apply_changes_only_tunable_and_replaces():
    t = "geometry a.step\nmaxVolumeRatio off\nlayers n 4 growth 1.2\n"
    out = tuner.apply_changes(t, {"maxVolumeRatio": 8, "volumeSizeScale": 0.85})
    assert "maxVolumeRatio 8" in out and "maxVolumeRatio off" not in out and "volumeSizeScale 0.85" in out
    assert "layers n 4 growth 1.2" in out
    with pytest.raises(ValueError):
        tuner.apply_changes(t, {"layers": "n 2"})


@pytest.mark.skipif(not SSAM.is_file(), reason="SSAM örnek logu yok")
def test_metrics_from_real_log_and_diagnose():
    res = results.mesh_result(log_path=SSAM, foam_case=None, fluent_msh=None,
                              include={"quality", "volratio", "planar", "stages"}, finished=True)
    m = tuner.metrics(res)
    assert m["verdict"] == "invalid" and not m["valid"] and m["violations"] > 0
    kods = {d["kod"] for d in tuner.diagnose(m)}
    assert "gecersiz" in kods and "ihlal" in kods
    assert tuner.score(m) >= 1e6


def test_summary_text():
    it0 = {"tur": 0, "puan": 3.1, "olculer": _m(), "degisiklik": {}}
    it1 = {"tur": 1, "puan": 2.4, "olculer": _m(vr_max=8.0), "degisiklik": {"maxVolumeRatio": 8}}
    assert "tur 1" in tuner.summary_tr([it0, it1], it1) and "24.5 → 8" in tuner.summary_tr([it0, it1], it1)
    assert "korundu" in tuner.summary_tr([it0], it0)


# --------------------------------------------------------------------------------------------- iş süreci
def test_worker_tune_headless_with_fake(make_cfg, fake_env, tmp_path, monkeypatch):
    cfg = make_cfg(PM_MCP_MAX_THREADS="2")
    fake_env(log=RUN_LOGS / "kutu_varsayilan.log", delay=0)
    for k in ("PM_MCP_POLYMESHER_PREFIX", "PM_MCP_STATE_DIR", "PM_MCP_WORK_DIR", "PM_MCP_REPO"):
        pass
    from conftest import fake_prefix
    monkeypatch.setenv("PM_MCP_POLYMESHER_PREFIX", fake_prefix())
    case = cfg.work_dir / "vaka"
    case.mkdir()
    (case / "box.step").write_text("x")
    base = "geometry box.step\nscale 0.001\nminSize 0.5\nmaxSize 3\nlayers n 3 growth 1.2\n" \
           "output openfoam foamCase\noutput fluent mesh.msh\n"
    (case / "box.cfg").write_text(base)
    out = tmp_path / "job" / "result.json"
    out.parent.mkdir()
    from polymesher_mcp import worker
    rc = worker.main(["tune", "--cfg", str(case / "box.cfg"), "--out", str(out), "--backend", "headless",
                      "--max-iter", "3", "--threads", "2", "--repo", str(cfg.repo_root), "--state-dir", str(cfg.state_dir),
                      "--work-dir", str(cfg.work_dir)])
    assert rc == 0, out.read_text()
    r = json.loads(out.read_text())
    assert r["ok"] and r["backend"] == "headless" and r["turlar"][0]["id"] == "temel"
    assert 1 <= len(r["turlar"]) <= 3 and r["en_iyi"]["tur"] == 0          # sahte log hep aynı: iyileşme yok
    assert (out.parent / "tune_durum.json").is_file()
    # kullanıcının cfg'si değişmedi; varyantlar yalnız ayarlanabilir anahtarları değiştirdi
    assert (case / "box.cfg").read_text() == base
    for t in r["turlar"][1:]:
        assert set(t["bu_tur"]) <= set(tuner.TUNABLE)
        v = Path(t["cfg_path"]).read_text()
        assert "layers n 3 growth 1.2" in v and "geometry box.step" in v
    # en iyi çıktılar cfg'nin çıktı yollarına kondu
    assert (case / "foamCase").is_dir()


# --------------------------------------------------------------------------------------------- MCP varsayılanı
def test_start_mesh_job_defaults_to_tune_and_can_opt_out(make_cfg, fake_env):
    import anyio
    from mcp import Client
    from polymesher_mcp.server import build_server
    cfg = make_cfg(PM_MCP_MAX_WAIT="6", PM_MCP_SYNC_BUDGET="20", PM_MCP_MAX_THREADS="2")
    fake_env(log=RUN_LOGS / "kutu_varsayilan.log", delay=0)
    (cfg.work_dir / "box.step").write_text("x")
    (cfg.work_dir / "box.cfg").write_text("geometry box.step\nscale 0.001\nminSize 0.5\nmaxSize 3\n"
                                          "output openfoam foamCase\n")

    async def main():
        async with Client(build_server(cfg)) as c:
            r = await c.call_tool("start_mesh_job", {"cfg_path": "box.cfg", "tune_iterations": 2})
            assert not r.is_error, r.content
            h = r.structured_content
            assert h["kind"] == "tune" and "otomatik" in h["hint_tr"].lower()
            for _ in range(40):
                w = (await c.call_tool("wait_job", {"job_id": h["job_id"], "timeout_sec": 5})).structured_content
                if w["finished"]:
                    break
            assert w["state"] == "done", w
            assert w["tune"]["turlar"] and w["tune"]["en_iyi_tur"] == 0
            g = await c.call_tool("get_mesh_result", {"job_id": h["job_id"]})
            assert not g.is_error, g.content
            assert g.structured_content["tune"]["en_iyi_tur"] == 0
            jr = (await c.call_tool("get_job_result", {"job_id": h["job_id"]})).structured_content
            assert jr["ok"] and jr["turlar"]
            r2 = await c.call_tool("start_mesh_job", {"cfg_path": "box.cfg", "auto_tune": False})
            assert not r2.is_error and r2.structured_content["kind"] == "mesh"
            jid = r2.structured_content["job_id"]
            for _ in range(40):
                w = (await c.call_tool("wait_job", {"job_id": jid, "timeout_sec": 5})).structured_content
                if w["finished"]:
                    break
    anyio.run(main)
