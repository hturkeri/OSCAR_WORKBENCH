"""Workbench Dış Veri / Kurulum / Çözüm / Sonuç hücreleri: çok bölgeli (CHT, gaz + metal) vaka, MiHAD Corrected."""
import json
import os
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_engines_common import CellType, ROOT, make_cell, make_ctx, settings  # noqa: E402
from test_mihad_corrected import _real_engines, _tset, corrected  # noqa: E402,F401

from workbench.engines import default_registry  # noqa: E402
from workbench.engines import foamtools as ft  # noqa: E402
from workbench.engines.base import EngineError  # noqa: E402


@pytest.fixture
def cht_case(tmp_path):
    """gaz + metal bölgeli küçük ağ; ortak duvar mappedWall."""
    case, src = tmp_path / "ag", tmp_path / "tek"
    for region, patches, nbr in (
            ("gaz", [("inlet", "patch", 4), ("outlet", "patch", 4), ("gaz_to_metal", "mappedWall", 4)], "metal"),
            ("metal", [("dis", "wall", 4), ("metal_to_gaz", "mappedWall", 4)], "gaz")):
        ft.write_minimal_polymesh(src, patches, 8)
        dst = case / "constant" / region / "polyMesh"
        shutil.copytree(src / "constant" / "polyMesh", dst)
        shutil.rmtree(src)
        text = (dst / "boundary").read_text()
        (dst / "boundary").write_text(text.replace("mappedWall;", "mappedWall; sampleMode nearestPatchFace; "
                                                   f"sampleRegion {nbr}; samplePatch {nbr}_to_{region};"))
    (case / "constant" / "regionProperties").write_text(
        "FoamFile { version 2.0; format ascii; class dictionary; object regionProperties; }\n"
        "// solid (eski)\nregions ( fluid (gaz) solid (metal) );\n")
    return case


def test_region_names(cht_case):
    assert ft.region_names(cht_case) == ["gaz", "metal"] and ft.has_case_mesh(cht_case)
    (cht_case / "constant/metal/polyMesh/boundary").unlink()
    assert ft.region_names(cht_case) == [] and not ft.has_case_mesh(cht_case)


def test_latest_time_and_reports_in_region_folders(tmp_path):
    from workbench.engines.results_oscar import fo_dir, fo_names, read_fo_value
    for t in ("0", "50"):
        (tmp_path / t / "gaz").mkdir(parents=True)
        (tmp_path / t / "gaz" / "U").write_text("x")
    (tmp_path / "60" / "uniform").mkdir(parents=True)
    assert ft.latest_time_dir(tmp_path) == "50"
    d = tmp_path / "postProcessing" / "metal" / "T__metal_dis" / "0"
    d.mkdir(parents=True)
    (d / "surfaceFieldValue.dat").write_text("# Time areaAverage(T)\n50 412.5\n")
    names = fo_names({"name": "T", "kind": "surface", "surfaces": ["metal:dis", "inlet"]})
    assert [n for n, _ in names] == ["T__metal_dis", "T__inlet"]
    assert fo_dir(tmp_path, "T__metal_dis") == d.parent
    assert read_fo_value(tmp_path, "T__metal_dis") == [412.5]


def test_external_data_accepts_regions(tmp_path, cht_case):
    cell = make_cell("A2", CellType.EXTERNAL_DATA, engine_id="external_data", settings={"path": str(cht_case)})
    r = default_registry().get("external_data").update(make_ctx(cell, tmp_path / "A2"))
    assert r.ok and r.outputs["cells"] == 16
    assert ft.region_names(r.outputs["foam_case"]) == ["gaz", "metal"]
    assert {(p["region"], p["name"]) for p in r.outputs["patches"]} >= {("gaz", "inlet"), ("metal", "dis")}


def _mesh(case):
    pt = [("gaz", "inlet", "inlet"), ("gaz", "outlet", "outlet"), ("gaz", "gaz_to_metal", "wall"),
          ("metal", "dis", "wall"), ("metal", "metal_to_gaz", "wall")]
    return make_cell("A3", CellType.MESH, outputs={"foam_case": str(case), "patches": [
        {"region": r, "name": n, "type": t} for r, n, t in pt]})


def test_setup_writes_cht_case(tmp_path, corrected, cht_case):  # noqa: F811
    from workbench.engines.solution_oscar import region_args
    engine = default_registry().get("oscar_corrected_setup")
    mesh = _mesh(cht_case)
    cell = make_cell("A4", CellType.SETUP, engine_id="oscar_corrected_setup")
    ctx = make_ctx(cell, tmp_path / "A4", inputs=[mesh], tool_settings=_tset())
    r = engine.update(ctx)
    assert r.ok, r.message
    case = tmp_path / "A4" / "case"
    assert ft.region_names(case) == ["gaz", "metal"] and region_args(case) == ["-allRegions"]
    assert (case / "0/gaz/U").is_file() and (case / "0/metal/T").is_file()
    assert "chtMultiRegionSimpleFoam" in (case / "system/controlDict").read_text()
    model = json.loads(Path(r.outputs["model"]).read_text())
    assert {b["name"]: b["zone_type"] for b in model["boundaries"]}["inlet"] == "velocity-inlet"
    assert any("varsay" in line or "assumption" in line for line in ctx.lines)     # malzeme varsayımı bildirilir
    # girdiler aynıysa vaka yeniden yazılmaz; bölge ağı değişince yazılır
    cell.outputs = r.outputs
    assert engine.reusable_case(ctx)
    p = cht_case / "constant/metal/polyMesh/owner"
    p.write_text(p.read_text() + "\n")
    assert not engine.reusable_case(ctx)


def test_retired_solver_refuses_regions(tmp_path, cht_case):
    cell = make_cell("A4", CellType.SETUP, engine_id="oscar_setup")
    ctx = make_ctx(cell, tmp_path / "A4", inputs=[_mesh(cht_case)],
                   tool_settings=settings(solver_dir=str(ROOT / "bilesenler" / "oscar")))
    engine = default_registry().get("oscar_setup")
    with pytest.raises(EngineError, match="MiHAD Corrected"):
        engine._import_mesh(ctx, object(), None, tmp_path / "A4" / "case", None)
