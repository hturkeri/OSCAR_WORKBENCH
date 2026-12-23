import tempfile
import unittest
from pathlib import Path
from foamstudio.core.model import CaseModel, BoundaryCondition
from foamstudio.core.casewriter import CaseWriter


class SprayWallTests(unittest.TestCase):
    def test_restitution_mapping_and_saved_settings(self):
        model = CaseModel()
        model.boundaries = [BoundaryCondition("wallA"), BoundaryCondition("wallB")]
        model.models.dpm.wall_interactions = {
            "wallA": {"type": "rebound", "normal": 0, "tangent": 1},
            "wallB": {"type": "rebound", "normal": 1, "tangent": 0},
        }
        with tempfile.TemporaryDirectory() as folder:
            writer = CaseWriter(model, Path(folder))
            sub = writer.spray_cloud_properties()["subModels"]
            text = str(sub["localInteractionCoeffs"]["patches"])
            self.assertEqual(sub["patchInteractionModel"], "localInteraction")
            self.assertIn('"wallA" { type rebound; e 0; mu 0; }', text)
            self.assertIn('"wallB" { type rebound; e 1; mu 1; }', text)
            self.assertIn('".*" { type escape; }', text)
            model.save(Path(folder))
            self.assertEqual(CaseModel.load(Path(folder)).models.dpm.wall_interactions,
                             model.models.dpm.wall_interactions)
            model.models.dpm.wall_interactions["wallA"]["normal"] = 1.1
            with self.assertRaises(ValueError):
                writer.spray_cloud_properties()

    def test_boundary_defaults_include_inlets_and_outlets(self):
        model = CaseModel()
        model.boundaries = [BoundaryCondition("inlet", zone_type="velocity-inlet"),
                            BoundaryCondition("outlet", zone_type="pressure-outlet"),
                            BoundaryCondition("wall", mesh_type="wall")]
        with tempfile.TemporaryDirectory() as folder:
            sub = CaseWriter(model, Path(folder)).spray_cloud_properties()["subModels"]
            text = str(sub["localInteractionCoeffs"]["patches"])
            self.assertIn('"inlet" { type escape; }', text)
            self.assertIn('"outlet" { type escape; }', text)
            self.assertIn('"wall" { type rebound; e 1; mu 0; }', text)

    def test_periodic_zones_transfer_parcels_instead_of_escape(self):
        """Cyclic zones must not get an escape entry: v2106 applies the patch
        interaction model to cyclic patches, so "escape" (or the ".*" fallback)
        deletes the parcel before it reaches the neighbour periodic face."""
        model = CaseModel()
        model.boundaries = [
            BoundaryCondition("inlet", zone_type="velocity-inlet"),
            BoundaryCondition("periodic_1", zone_type="cyclic", mesh_type="cyclic"),
            # zone type not yet set by the user, mesh says cyclic
            BoundaryCondition("periodic_2", zone_type="pressure-outlet", mesh_type="cyclic"),
            BoundaryCondition("sym", zone_type="symmetry", mesh_type="symmetryPlane"),
            BoundaryCondition("walls", mesh_type="wall"),
            BoundaryCondition("outlet", zone_type="pressure-outlet"),
        ]
        # A stale saved choice on a periodic zone must not bring escape back.
        model.models.dpm.wall_interactions = {"periodic_1": {"type": "escape"}}
        with tempfile.TemporaryDirectory() as folder:
            sub = CaseWriter(model, Path(folder)).spray_cloud_properties()["subModels"]
            lines = str(sub["localInteractionCoeffs"]["patches"]).splitlines()
            for name in ("periodic_1", "periodic_2", "sym"):
                self.assertIn(f'"{name}" {{ type none; }}', lines)
            self.assertIn('"outlet" { type escape; }', lines)
            self.assertIn('"walls" { type rebound; e 1; mu 0; }', lines)
            # First match wins in localInteraction, so every constraint entry
            # has to come before the catch-all.
            fallback = lines.index('".*" { type escape; }')
            for name in ("periodic_1", "periodic_2", "sym"):
                self.assertLess(lines.index(f'"{name}" {{ type none; }}'), fallback)

    def test_periodic_zone_has_no_dpm_choice(self):
        from foamstudio.core.model import DPMModel
        dpm = DPMModel()
        for bc in (BoundaryCondition("p", zone_type="cyclic"),
                   BoundaryCondition("p", mesh_type="cyclicAMI"),
                   BoundaryCondition("p", mesh_type="processor")):
            self.assertEqual(dpm.boundary_interaction(bc)["type"], "none")
        self.assertEqual(dpm.boundary_interaction(BoundaryCondition("o", zone_type="pressure-outlet"))["type"],
                         "escape")
