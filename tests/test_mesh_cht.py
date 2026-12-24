"""Ağ hücresi: çok bölgeli (CHT) ağ. Birim testleri her yerde koşar; uçtan uca test gerçek polyMesher ister (PM_BIN)."""
import json
import os
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_engines_common import ROOT, CellType, make_cell, make_ctx, settings  # noqa: E402

from workbench.engines import mesher_cfg as mc  # noqa: E402
from workbench.engines.base import EngineError  # noqa: E402
from workbench.engines.foamtools import read_regions  # noqa: E402
from workbench.engines.mesh_polymesher import PolyMesherEngine  # noqa: E402

PM_BIN = os.environ.get("PM_BIN", "")
STEP = ROOT / "bilesenler" / "polymesher" / "tests" / "data" / "cht" / "uc_kati.step"
REGIONS = {"on": True, "tol": 0.01, "list": [
    {"name": "gaz", "type": "fluid", "volumes": [1], "maxSize": 0.0, "thicknessCells": 0},
    {"name": "metal", "type": "solid", "volumes": [2, 3], "maxSize": 0.7, "thicknessCells": 3}]}


def test_region_lines_round_trip():
    lines = mc.region_lines(REGIONS)
    assert lines == ["region gaz fluid volumes 1", "region metal solid volumes 2 3 maxSize 0.7 thicknessCells 3",
                     "regionTolerance 0.01"]
    assert mc.state_from_cfg(lines)["regions"] == REGIONS
    assert mc.region_lines(dict(REGIONS, on=False)) == [] and mc.region_lines(None) == []
    # cfg'de bölge yok: önceki GUI durumundaki bölge listesi korunur ama kapanır; hiç yoksa anahtar eklenmez
    assert mc.state_from_cfg(["minSize 1"], {"regions": REGIONS})["regions"] == dict(REGIONS, on=False, tol=0.0)
    assert "regions" not in mc.state_from_cfg(["minSize 1"])


def test_same_lines_as_gui():
    sys.path.insert(0, str(ROOT / "bilesenler" / "polymesher"))
    try:
        from pmgui import cht
    finally:
        sys.path.pop(0)
    assert cht.cfg_lines(cht.normalize(REGIONS)) == mc.region_lines(REGIONS)


def test_log_of_all_regions():
    log = """points 10 faces 20 (internal 5) cells 7
[POLYQ] metric=orthogonal_quality yon=high min=0.12 esik=0.1 esik_alti=0
RESULT: mesh valid, all quality limits met  (1.0s)
[POLYQ] metric=orthogonal_quality yon=high min=0.3 esik=0.1 esik_alti=0
RESULT: mesh valid, all quality limits met  (1.0s)
[CHT] ozet
[CHT]   gaz              akiskan hucre 5962, non-orthogonality en buyuk 64.9, skewness en buyuk 3.27, sinirlar icinde, 0.4 s
[CHT]   metal            kati    hucre 470, non-orthogonality en buyuk 53.9, skewness en buyuk 1.70, sinirlar icinde, 0.1 s
RESULT: mesh valid, all quality limits met  (2.0s)""".splitlines()
    p = mc.parse_mesher_log(log)
    assert p["verdict"] == "valid" and float(p["polyq"]["min"]) == 0.12
    assert p["summary"] == {"cells": 6432, "nonOrthoMax": 64.9, "skewnessMax": 3.27}


def _ctx(tmp_path, exe, **st):
    geo = make_cell("A2", CellType.GEOMETRY, outputs={"step": str(STEP)})
    comp = tmp_path / "mesher"
    comp.mkdir(exist_ok=True)
    shutil.copytree(ROOT / "bilesenler" / "polymesher" / "pmgui", comp / "pmgui", dirs_exist_ok=True)
    name = "polyMesher.exe" if os.name == "nt" else "polyMesher"
    if not (comp / name).exists():
        shutil.copy2(exe, comp / name)
    cfg = "\n".join(["scale 0.001", "minSize 0.4", "maxSize 1", "mesher mimesh",
                     "layers n 3 growth 1.2 transition 0.272 patches @walls"] + mc.region_lines(REGIONS)) + "\n"
    cell = make_cell("A3", CellType.MESH, settings=dict({"cfg_text": cfg}, **st))
    return make_ctx(cell, tmp_path / "A3", inputs=[geo], tool_settings=settings(mesher_dir=str(comp)))


@pytest.mark.skipif(not os.path.isfile(PM_BIN), reason="PM_BIN (polyMesher) gerekir")
def test_mesh_cell_makes_regions(tmp_path):
    ctx = _ctx(tmp_path, PM_BIN, yerel_yeniden_ag="otomatik")
    res = PolyMesherEngine().update(ctx)
    o = res.outputs
    case = Path(o["foam_case"])
    s = read_regions(case)
    assert [r["name"] for r in o["regions"]] == ["gaz", "metal"] and s["conformal"] is True
    assert o["cells"] == sum(r["cells"] for r in s["regions"]) and o["fluent_msh"] is None
    assert {(p["region"], p["name"]) for p in o["patches"] if p["foam_type"] == "mappedWall"} == \
        {("gaz", "gaz_to_metal"), ("metal", "metal_to_gaz")}
    assert not (case / "constant" / "polyMesh").exists() and not (case / "cht_bolge").exists()
    assert "yerel" in res.message
    # CHT desteği olmayan (emekli) kurulum arayüzü bu ağı alamaz: anlaşılır hata
    from workbench.engines.setup_oscar import OscarSetupEngine
    mesh = make_cell("A3", CellType.MESH, outputs=o)
    ctx2 = make_ctx(make_cell("A4", CellType.SETUP), tmp_path / "A4", inputs=[mesh])
    with pytest.raises(EngineError, match="çok bölgeli"):
        OscarSetupEngine()._import_mesh(ctx2, None, None, tmp_path / "A4" / "case", None)


def test_unaccepted_proposal_is_kept_and_not_meshed(tmp_path):
    base = {"regions": dict(REGIONS, pending=True)}
    lines = mc.region_lines(REGIONS)
    assert mc.state_from_cfg(lines, base)["regions"]["pending"] is True
    assert "pending" not in mc.state_from_cfg(mc.region_lines(dict(REGIONS, list=REGIONS["list"][::-1])), base)["regions"]
    if os.path.isfile(PM_BIN):
        res = PolyMesherEngine().update(_ctx(tmp_path, PM_BIN, state=base))
        assert not res.ok and "Öneriyi Onayla" in res.message


def test_old_backend_is_named(tmp_path):
    exe = tmp_path / "eski"
    exe.write_bytes(b"\x7fELF" + b"\0" * 64)
    with pytest.raises(EngineError, match="çok bölgeli"):
        PolyMesherEngine._check_regions(None, str(exe), "serial")


def test_gui_paths_and_fingerprint():
    st = {"workdir": "/w", "volume": {"foamCase": "v"}, "geometry": "", "unit": "mm", "zones": [], "periodics": [], "local": [],
          "sizing": {}, "layers": {}}
    e = PolyMesherEngine
    old = e.gui_fingerprint(st)
    assert e.gui_fingerprint(dict(st, regions=dict(REGIONS, on=False))) == old
    assert json.loads(e.gui_fingerprint(dict(st, regions=REGIONS)))["regions"] == REGIONS
    assert e._gui_paths(dict(st, regions=REGIONS))[2] == Path("/w/v/constant/cht_ag.json")
