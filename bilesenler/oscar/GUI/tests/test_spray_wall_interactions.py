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
