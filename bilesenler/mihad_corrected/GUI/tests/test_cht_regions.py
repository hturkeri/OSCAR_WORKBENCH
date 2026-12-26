"""Conjugate heat transfer: meshes with one polyMesh per fluid / solid region."""
import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from foamstudio.core import cht, polymesh, solidprops, wallthermal  # noqa: E402
from foamstudio.core.casewriter import CaseWriter  # noqa: E402
from foamstudio.core.meshreplace import install_mesh  # noqa: E402
from foamstudio.core.model import BoundaryCondition, CaseModel, Material, ReportDefinition  # noqa: E402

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

    cht.set_interface(m, w.mesh, m.boundary(side))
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
    from PySide6.QtWidgets import QApplication, QPushButton
    from foamstudio.ui.dialogs.setup_dialogs import BoundaryDialog, CellZoneDialog, MaterialDialog
    app = QApplication.instance() or QApplication([])
    m, _w, _ = setup(case)
    d = BoundaryDialog(m.boundary("metal_to_gas"), True, m.models.viscous, solid=True)
    assert not d.tabs.isTabEnabled(0) and d.dpm_result() is None
    assert {k for k, r in d.tc_radios.items() if r.isEnabled()} == {"heat-flux", "temperature", "coupled"}
    d.wthk.setValue(2e-4)
    b = d.result()
    assert b.thermal_condition == "coupled" and b.wall_thickness == pytest.approx(2e-4)
    assert not BoundaryDialog(m.boundary("cold"), True, m.models.viscous).tc_radios["coupled"].isEnabled()

    names = list(cht.solid_names(m))
    z = CellZoneDialog(m.cell_zone("metal"), names, True, edit_solid=lambda name: "my-steel")
    z.t0.setValue(500)
    z.fixed.setChecked(True)
    z.fixed_t.setValue(450)
    next(b for b in z.findChildren(QPushButton) if b.text() == "Edit...").click()
    zone = z.result()
    assert (zone.initial_temperature, zone.fixed_values, zone.fixed_temperature) == (500, True, 450)
    assert zone.material == "my-steel"
    mat = MaterialDialog(m.material("steel"), True, [x.name for x in m.materials])
    mat.k.setValue(25)
    new = mat.result()
    assert (new.kind, new.k, new.density_method) == ("solid", 25, "constant")
    app.processEvents()


def test_wall_dialog_follows_the_solver(case):
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication, QLineEdit
    from foamstudio.ui.dialogs.setup_dialogs import BoundaryDialog
    app = QApplication.instance() or QApplication([])
    m, w, _ = setup(case)
    shadow = cht.shadow(m, w.mesh, m.boundary("gas_to_metal"))
    d = BoundaryDialog(m.boundary("gas_to_metal"), True, m.models.viscous, adjacent="gas",
                       shadow=shadow.name)
    assert {"gas", "metal_to_gas"} <= {e.text() for e in d.findChildren(QLineEdit)}
    assert not d.wgen.isEnabled()
    fgm = BoundaryDialog(m.boundary("gas:sides"), True, m.models.viscous, fgm=True)
    assert {k for k, r in fgm.tc_radios.items() if r.isEnabled()} == {"heat-flux", "temperature"}
    assert not fgm.q.isEnabled() and not fgm.wthk.isEnabled()

    copper = Material.from_db("copper")
    d = BoundaryDialog(m.boundary("cold"), True, m.models.viscous, solid=True,
                       solids=lambda: {"copper": copper})
    d.tc_radios["mixed"].setChecked(True)
    assert d.emis.isEnabled() and d.htc.isEnabled() and not d.wthk.isEnabled()
    d.tc_radios["convection"].setChecked(True)
    d.wmat.setCurrentIndex(d.wmat.findData("copper"))
    assert d.wk.value() == copper.k and not d.wk.isEnabled() and d.wgen.isEnabled()
    d.wgen.setValue(1e5)
    b = d.result()
    assert (b.wall_material, b.wall_heat_generation) == ("copper", 1e5)
    app.processEvents()


def test_solid_profiles_in_the_dialog():
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication, QTableWidgetItem
    from foamstudio.ui.dialogs.setup_dialogs import MaterialDialog, PropertyDialog
    app = QApplication.instance() or QApplication([])
    d = PropertyDialog("k", "W/m-K", "piecewise-linear", [[900, 24], [300, 12]])
    d.grid.setItem(2, 0, QTableWidgetItem("600"))
    with pytest.raises(ValueError):
        d.values()
    d.grid.setItem(2, 1, QTableWidgetItem("18"))
    assert d.values() == [[300, 12], [600, 18], [900, 24]]
    assert PropertyDialog("k", "W/m-K", "polynomial", [6, 0.02]).values() == [6, 0.02]
    steel = Material.from_db("steel")
    md = MaterialDialog(steel, True, ["steel"])
    md.k_m.setCurrentIndex(md.k_m.findData("polynomial"))
    md.mat.k_coeffs = [6, 0.02]
    assert not md.k.isEnabled() and md.result().k_method == "polynomial"
    air = MaterialDialog(Material(), True, ["air"])
    assert not air.k_m.model().item(1).isEnabled() and air.k.isEnabled()
    app.processEvents()


def test_solid_property_profiles():
    m = Material.from_db("steel")
    assert solidprops.thermophysical_properties(m, str)["thermoType"]["thermo"] == "hConst"
    m.k_method, m.k_points = "piecewise-linear", [[900, 24], [300, 12], [600, 18]]
    assert solidprops.coefficients(m, "k") == pytest.approx([6, 0.02, 0], abs=1e-6)
    assert solidprops.fit_deviation(m, "k") < 1e-9
    d = solidprops.thermophysical_properties(m, str)
    assert d["thermoType"]["transport"] == "polynomial"
    assert len(d["mixture"]["transport"]["kappaCoeffs<8>"].strip("()").split()) == 8
    assert any("extrapolated" in t for _, t in solidprops.check(m, 300, 1200))
    assert not solidprops.check(m, 300, 900)
    m.k_method, m.k_coeffs = "polynomial", [10, -0.02]
    assert [lv for lv, _ in solidprops.check(m, 300, 900)] == ["error"]
    m.k_method, m.k_points = "piecewise-linear", [[300, 12]]
    assert [lv for lv, _ in solidprops.check(m, 300, 900)] == ["error"]


def test_variable_cp_is_written_in_transient_cases_only(case):
    m, w, _ = setup(case)
    mat = m.material("steel")
    mat.cp_method, mat.cp_coeffs = "polynomial", [400, 0.2]
    m.init.temperature, m.boundary("inlet").temperature = 500, 1000
    solid = next(r for r in w.region_writers() if r.region == "metal")
    assert solid.thermophysical_properties()["mixture"]["thermodynamics"]["Cp"] == "500"
    assert not any("heat fluxes can be off" in t for _, t in w.check())
    m.general.time = "transient"
    solid = next(r for r in w.region_writers() if r.region == "metal")
    assert "CpCoeffs<8>" in solid.thermophysical_properties()["mixture"]["thermodynamics"]
    assert any("heat fluxes can be off" in t for _, t in w.check())


def _wall(**values):
    b = BoundaryCondition("w", wall_temperature=300.0, htc=50.0, free_stream_temperature=300.0,
                          external_emissivity=0.8, external_radiation_temperature=500.0)
    for key, value in values.items():
        setattr(b, key, value)
    return b


def test_external_wall_conditions():
    layer, g = (1e-3, 0.1), 1e5
    ext = wallthermal.external(_wall(thermal_condition="mixed"), None)
    for tw in (350.0, 700.0):       # same flux as separate convection and radiation temperatures
        got = ext.h * (ext.temperature - tw) + 0.8 * wallthermal.SIGMA * (ext.temperature ** 4 - tw ** 4)
        want = 50 * (300 - tw) + 0.8 * wallthermal.SIGMA * (500.0 ** 4 - tw ** 4)
        assert got == pytest.approx(want, rel=1e-9)
    ext = wallthermal.external(_wall(thermal_condition="radiation"), None)
    assert (ext.h, ext.temperature, ext.emissivity) == (0, 500, 0.8)
    ext = wallthermal.external(_wall(thermal_condition="temperature"), None)
    assert (ext.mode, ext.temperature) == ("fixed", 300)
    ext = wallthermal.external(_wall(thermal_condition="temperature", wall_heat_generation=g), layer)
    assert ext.h == pytest.approx(100) and ext.temperature == pytest.approx(300.5)
    ext = wallthermal.external(_wall(thermal_condition="convection", wall_heat_generation=g), layer)
    assert ext.h == pytest.approx(1 / 0.03) and ext.temperature == pytest.approx(302.5)
    ext = wallthermal.external(_wall(thermal_condition="heat-flux", heat_flux=10.0,
                                     wall_heat_generation=g), layer)
    assert (ext.mode, ext.flux) == ("flux", pytest.approx(110))
    assert wallthermal.external(_wall(thermal_condition="convection"), layer).layer == layer


def test_wall_material_gives_the_layer_conductivity(case):
    m, w, _ = setup(case)
    cht.add_solid(m, "copper")
    b = m.boundary("cold")
    b.thermal_condition, b.wall_material, b.wall_thickness = "convection", "copper", 1e-3
    w.write_all()
    assert "kappaLayers     (387.6)" in (case / "0/metal/T").read_text()
    m.material("copper").k_method = "polynomial"
    assert any(lv == "error" and "thin wall" in t for lv, t in w.check())


def test_interface_can_be_uncoupled(case):
    m, w, _ = setup(case)
    gas, metal = m.boundary("gas_to_metal"), m.boundary("metal_to_gas")
    gas.thermal_condition, gas.wall_temperature = "temperature", 320.0
    assert cht.set_interface(m, w.mesh, gas) is metal
    assert (metal.thermal_condition, metal.heat_flux) == ("heat-flux", 0.0)
    assert any(lv == "warning" and "not coupled" in t for lv, t in w.check())
    cht.sync_zones(m, w.mesh)                       # the choice survives reading the mesh again
    assert gas.thermal_condition == "temperature"
    w.write_all()
    assert "CoupledBaffleMixed" not in (case / "0/gas/T").read_text()
    metal.thermal_condition = "coupled"
    assert cht.set_interface(m, w.mesh, metal) is gas and gas.thermal_condition == "coupled"


def test_fixed_solid_temperature(case):
    m, w, _ = setup(case)
    z = m.cell_zone("metal")
    z.fixed_values, z.fixed_temperature = True, 450.0
    w.write_all()
    text = (case / "constant/metal/fvOptions").read_text()
    assert "fixedTemperatureConstraint" in text and "constant 450" in text
    z.fixed_values = False
    w.write_all()
    assert not (case / "constant/metal/fvOptions").exists()


@pytest.mark.parametrize("time", ["steady", "transient"])
def test_spark_ignition_is_written_for_the_gas_region(case, time):
    m, w, _ = setup(case, time=time)
    m.models.species = "fgm"
    ignition = m.models.ignition
    off = w.region_writers()[0].ignition_properties()
    assert off == {"enabled": "false"}
    ignition.enabled = True
    ignition.duration, ignition.radius = 1e-3, 0.004
    gas = next(r for r in w.region_writers() if r.region == "gas")
    body = gas.ignition_properties()
    assert body["enabled"] == "true"
    # only the transient solver needs time for the expansion of the kernel
    assert body.get("rampTime") == (None if time == "steady" else "0.0005")
    text = [t for _, t in w.check() if "park ignition" in t]
    assert text == []
    # the steady solver counts particle time steps and must not stop on residuals
    assert w.unsteady_particles == (time == "steady")
    assert not any(k.startswith("convergence") for k in w.control_dict()["functions"])


def test_short_transient_ignition_is_reported(case):
    m, w, _ = setup(case, time="transient")
    m.models.species = "fgm"
    m.models.ignition.enabled = True                # default window of 2e-5 s
    assert any("rise time of at least" in t for lv, t in w.check() if lv == "warning")
    m.models.ignition.ramp_time = 1.0
    assert any("longer than the duration" in t for lv, t in w.check() if lv == "error")
