"""Conjugate heat transfer: meshes with one polyMesh per fluid / solid region."""
import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from foamstudio.core import cht, polymesh  # noqa: E402
from foamstudio.core.casewriter import CaseWriter  # noqa: E402
from foamstudio.core.meshreplace import install_mesh  # noqa: E402
from foamstudio.core.model import CaseModel, ReportDefinition  # noqa: E402

HEADER = 'FoamFile\n{{\n    version 2.0;\n    format ascii;\n    class {};\n    object {};\n{}}}\n'
GAS = (("inlet", "patch", ""), ("outlet", "patch", ""), ("sides", "wall", ""),
       ("gas_to_metal", "mappedWall", "sampleMode nearestPatchFace; sampleRegion metal; "
                                      "samplePatch metal_to_gas;"))
METAL = (("sides", "wall", ""), ("cold", "wall", ""),
         ("metal_to_gas", "mappedWall", "sampleMode nearestPatchFace; sampleRegion gas; "
                                        "samplePatch gas_to_metal;"))


def write_mesh(folder: Path, patches, cells=8):
    folder.mkdir(parents=True)
    n, start = 4, 12
    note = f'    note "nPoints: 27 nCells: {cells} nFaces: {start + n * len(patches)} nInternalFaces: {start}";\n'
    for name, cls in (("owner", "labelList"), ("neighbour", "labelList"), ("faces", "faceList"),
                      ("points", "vectorField")):
        (folder / name).write_text(HEADER.format(cls, name, note) + "0\n(\n)\n")
    body = "".join(f"    {name}\n    {{\n        type {kind};\n        {extra}\n        nFaces {n};\n"
                   f"        startFace {start + n * i};\n    }}\n"
                   for i, (name, kind, extra) in enumerate(patches))
    (folder / "boundary").write_text(HEADER.format("polyBoundaryMesh", "boundary", "")
                                     + f"{len(patches)}\n(\n{body})\n")


def region_mesh(case: Path):
    write_mesh(case / "constant/metal/polyMesh", METAL)
    write_mesh(case / "constant/gas/polyMesh", GAS)
    (case / "constant/regionProperties").write_text(
        HEADER.format("dictionary", "regionProperties", "")
        + "// solid ( old )\nregions ( solid (metal) fluid (gas) );\n")
    return case


@pytest.fixture
def case(tmp_path):
    return region_mesh(tmp_path / "case")


def setup(case, **general):
    m = CaseModel()
    info = polymesh.read_mesh_info(case)
    notes = cht.sync_zones(m, info)
    m.models.viscous.model = "laminar"
    for key, value in general.items():
        setattr(m.general, key, value)
    return m, CaseWriter(m, case, info, "v2106"), notes


def test_regions_and_unique_patch_names(case):
    assert polymesh.read_regions(case) == [("gas", "fluid"), ("metal", "solid")]
    info = polymesh.read_mesh_info(case)
    assert info.n_cells == 16 and [r.name for r in info.regions] == ["gas", "metal"]
    names = [p.name for p in info.patches]
    assert names == ["inlet", "outlet", "gas:sides", "gas_to_metal", "metal:sides", "cold",
                     "metal_to_gas"]
    # a single mesh in constant/polyMesh is the mesh of the case
    write_mesh(case / "constant/polyMesh", GAS[:3])
    assert polymesh.read_regions(case) == [] and not polymesh.read_mesh_info(case).regions


def test_sync_zones_assumes_solid_and_couples_walls(case):
    m, _w, notes = setup(case)
    assert m.models.energy and m.multi_region
    metal = m.cell_zone("metal")
    assert metal.is_solid and metal.material == cht.DEFAULT_SOLID and metal.material_assumed
    assert any("assumption" in n for n in notes)
    assert m.fluid.kind == "fluid" and m.material(metal.material).kind == "solid"
    for name in ("gas_to_metal", "metal_to_gas"):
        b = m.boundary(name)
        assert (b.zone_type, b.thermal_condition, b.is_interface) == ("wall", "coupled", True)

    cht.assign_solid(m, metal, "copper")
    m.boundary("cold").thermal_condition = "temperature"
    m.boundary("metal:sides").heat_flux = 5.0
    m = CaseModel.from_dict(json.loads(m.to_json()))
    assert cht.sync_zones(m, polymesh.read_mesh_info(case)) == []
    assert m.cell_zone("metal").material == "copper" and not m.cell_zone("metal").material_assumed
    assert m.boundary("cold").thermal_condition == "temperature"
    assert m.boundary("metal:sides").heat_flux == 5.0 and m.boundary("gas:sides").heat_flux == 0.0

    cht.leave_multi_region(m)
    assert not m.multi_region and [z.kind for z in m.cell_zones] == ["fluid"]


@pytest.mark.parametrize("time,fgm,solver", [
    ("steady", False, "chtMultiRegionSimpleFoam"),
    ("transient", False, "chtMultiRegionFoam"),
    ("steady", True, "chtMultiRegionSimpleSprayFGMFoam"),
    ("transient", True, "chtMultiRegionReactingFGMFoam")])
def test_solver_selection(case, time, fgm, solver):
    m, w, _ = setup(case, time=time)
    if fgm:
        m.models.species = "fgm"
    assert w.solver == solver
    assert w.region_args() == ["-allRegions"]


def test_transient_droplets_are_refused_with_solid_regions(case):
    m, w, _ = setup(case, time="transient")
    m.models.species = "fgm"
    m.models.dpm.enabled = True
    assert any("only the steady solver" in t for lv, t in w.check() if lv == "error")


def test_written_case(case):
    m, w, _ = setup(case)
    m.boundary("cold").thermal_condition = "temperature"
    m.boundary("cold").wall_temperature = 350.0
    m.cell_zone("metal").initial_temperature = 420.0
    m.reports = [ReportDefinition("Tw", surfaces=["metal_to_gas", "gas:sides"])]
    assert [lv for lv, _ in w.check()] == ["warning"]        # the assumed solid material
    w.write_all()

    assert "fluid (gas)" in (case / "constant/regionProperties").read_text()
    assert "heSolidThermo" in (case / "constant/metal/thermophysicalProperties").read_text()
    assert not (case / "constant/metal/turbulenceProperties").exists()
    gas, metal = ((case / "0" / r / "T").read_text() for r in ("gas", "metal"))
    for text in (gas, metal):
        assert "compressible::turbulentTemperatureCoupledBaffleMixed" in text
    assert "420" in metal and "350" in metal and "350" not in gas
    assert sorted(p.name for p in (case / "0/metal").iterdir()) == ["T", "p"]
    assert {"T", "U", "p", "p_rgh"} <= {p.name for p in (case / "0/gas").iterdir()}
    for region in ("gas", "metal"):
        for name in ("fvSchemes", "fvSolution", "decomposeParDict"):
            assert (case / "system" / region / name).is_file()

    functions = w.control_dict()["functions"]
    assert functions["Tw__metal_to_gas"]["region"] == "metal"
    assert functions["Tw__gas_sides"]["region"] == "gas"
    # the metal starts the chain, the gas ends the run
    assert "triggerStart" not in functions["convergenceTrigger_metal"]
    assert functions["convergenceTrigger_gas"]["triggerStart"] == \
        functions["convergenceTrigger_metal"]["trigger"]
    assert functions["convergenceEnd"]["triggerStart"] == \
        functions["convergenceTrigger_gas"]["trigger"] == cht.CONVERGED_TRIGGER
    # interface patches keep their type and mapping
    assert "samplePatch" in (case / "constant/gas/polyMesh/boundary").read_text()


@pytest.mark.parametrize("side", ["gas_to_metal", "metal_to_gas"])
@pytest.mark.parametrize("fgm", [False, True])
def test_interface_layer_is_counted_once(case, side, fgm):
    m, w, _ = setup(case)
    if fgm:
        m.models.species = "fgm"
    m.boundary(side).wall_thickness, m.boundary(side).wall_conductivity = 1e-4, 0.5
    # the OpenFOAM condition needs the layer on both sides, the FGM condition on one
    texts = [r.coupled_temperature(b) for r in w.region_writers() for b in r.m.boundaries
             if b.is_interface]
    assert sum("thicknessLayers" in t for t in texts) == (1 if fgm else 2)

    cht.set_interface_layer(m, w.mesh, m.boundary(side))
    for name in ("gas_to_metal", "metal_to_gas"):
        assert (m.boundary(name).wall_thickness, m.boundary(name).wall_conductivity) == (1e-4, 0.5)
    texts = [r.coupled_temperature(b) for r in w.region_writers() for b in r.m.boundaries
             if b.is_interface]
    assert sum("thicknessLayers" in t for t in texts) == (1 if fgm else 2)
    assert not any("wall layers" in t for _, t in w.check())
    m.boundary(side).wall_thickness = 2e-4
    assert any(lv == "error" and "wall layers" in t for lv, t in w.check())


def test_parallel_restart_needs_every_region(case):
    m, w, _ = setup(case)
    w.write_all()
    for rank in range(2):
        for region, patches in (("gas", GAS), ("metal", METAL)):
            write_mesh(case / f"processor{rank}/constant/{region}/polyMesh", patches)
            for time in ("10", "20"):
                if (rank, region, time) == (1, "metal", "20"):
                    continue
                folder = case / f"processor{rank}/{time}/{region}"
                folder.mkdir(parents=True)
                for f in (case / "0" / region).iterdir():
                    (folder / f.name).write_text("x")
    assert w.parallel_restart_time(2) == "10"


def test_replacing_region_mesh_with_single_mesh_and_back(case, tmp_path):
    (case / "system/metal").mkdir(parents=True)
    (case / "5").mkdir()
    stage = case / ".polymesh-one"
    write_mesh(stage / "constant/polyMesh", GAS[:3])
    install_mesh(stage, case, reset_results=True)
    assert polymesh.has_mesh(case) and polymesh.read_regions(case) == []
    assert sorted(p.name for p in (case / "constant").iterdir()) == ["polyMesh"]
    assert not (case / "system/metal").exists() and not (case / "5").exists()

    source = region_mesh(tmp_path / "source")
    stage = case / ".polymesh-two"
    polymesh.copy_regions(source, stage)
    install_mesh(stage, case, reset_results=True)
    assert [r for r, _ in polymesh.read_regions(case)] == ["gas", "metal"]
    assert not (case / "constant/polyMesh").exists()
    assert not list(case.glob(".oscar-rollback-*"))
    polymesh.remove_mesh(case)
    assert not polymesh.has_mesh(case)


def test_incomplete_region_mesh_is_refused(case, tmp_path):
    (case / "constant/metal/polyMesh/owner").unlink()
    with pytest.raises(ValueError, match="metal"):
        polymesh.copy_regions(case, tmp_path / "copy")


def test_merged_volume_keeps_gas_only_fields():
    np = pytest.importorskip("numpy")
    pv = pytest.importorskip("pyvista")
    from foamstudio.ui.graphics import _merge_volumes
    gas = pv.ImageData(dimensions=(3, 2, 2)).cast_to_unstructured_grid()
    metal = pv.ImageData(dimensions=(2, 2, 2), origin=(2, 0, 0)).cast_to_unstructured_grid()
    gas.cell_data["T"], metal.cell_data["T"] = np.full(2, 900.0), np.full(1, 400.0)
    gas.cell_data["U"], gas.cell_data["C"] = np.ones((2, 3)), np.ones(2)
    merged = _merge_volumes([gas, metal])
    assert merged.n_cells == 3
    assert merged.cell_data["T"].tolist() == [900.0, 900.0, 400.0]
    assert merged.cell_data["U"][2].tolist() == [0.0, 0.0, 0.0]
    assert np.isnan(merged.cell_data["C"][2]) and "C" not in metal.cell_data


def test_dialogs_for_solid_regions(case):
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    from foamstudio.ui.dialogs.setup_dialogs import BoundaryDialog, CellZoneDialog, MaterialDialog
    app = QApplication.instance() or QApplication([])
    m, _w, _ = setup(case)
    d = BoundaryDialog(m.boundary("metal_to_gas"), True, m.models.viscous, solid=True)
    assert not d.tabs.isTabEnabled(0) and d.dpm_result() is None
    assert d.tc_radios["coupled"].isEnabled() and not d.tc_radios["temperature"].isEnabled()
    d.wthk.setValue(2e-4)
    b = d.result()
    assert b.thermal_condition == "coupled" and b.wall_thickness == pytest.approx(2e-4)
    assert not BoundaryDialog(m.boundary("cold"), True, m.models.viscous).tc_radios["coupled"].isEnabled()

    z = CellZoneDialog(m.cell_zone("metal"), cht.solid_names(m), True)
    z.t0.setValue(500)
    assert z.result().initial_temperature == 500
    mat = MaterialDialog(m.material("steel"), True, [x.name for x in m.materials])
    mat.k.setValue(25)
    new = mat.result()
    assert (new.kind, new.k, new.density_method) == ("solid", 25, "constant")
    app.processEvents()
