"""Madabhushi (liquid jet in crossflow) breakup: written as cloud function + drag force."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from foamstudio.core.casewriter import BREAKUP_COEFFS, CaseWriter
from foamstudio.core.model import CaseModel, DPMModel, Injection


def writer(coeffs=None, breakup="Madabhushi", time="transient", **injection):
    m = CaseModel(title="spray")
    m.models.species = "fgm"
    m.general.time = time
    m.models.dpm = DPMModel(enabled=True, breakup=breakup, unsteady_tracking=True,
                            breakup_coeffs={breakup: coeffs} if coeffs else {},
                            injections=[Injection("jet", material="C12H26", diameter=4.57e-4,
                                                  **injection)])
    w = CaseWriter(m, Path("unused"))
    w.madabhushi_lib = True
    return w


RELATIONS = Path(__file__).resolve().parents[2] / "fgm/openfoam/tests/madabhushi/relations.cpp"


class MadabhushiTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("g++"), "needs g++")
    def test_relations(self):
        """The C++ formulas of the library against published values."""
        with tempfile.TemporaryDirectory() as folder:
            exe = Path(folder) / "relations"
            subprocess.run(["g++", "-O2", "-o", exe, RELATIONS], check=True)
            r = subprocess.run([exe], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_cloud(self):
        cloud = writer({"ligamentFactor": 1.0, "CdDisc": 1.5}).spray_cloud_properties()
        sub = cloud["subModels"]
        self.assertEqual(sub["breakupModel"], "none")
        self.assertEqual(sub["particleForces"],
                         {"madabhushiDrag": {"CdColumn": 1.48, "CdDisc": 1.5}})
        self.assertEqual(cloud["cloudFunctions"],
                         {"madabhushi": {"type": "madabhushiBreakup", "C0": 3.44,
                                         "ligamentFactor": 1.0, "B0": 2.44, "B1": 10}})
        self.assertNotIn("MadabhushiCoeffs", sub)
        self.assertEqual(BREAKUP_COEFFS["Madabhushi"]["CdDisc"], 1.2)       # not changed

    def test_library_is_loaded_for_this_model_only(self):
        self.assertIn('"libmadabhushiBreakup.dll"', str(writer().control_dict()["libs"]))
        other = writer(breakup="TAB")
        self.assertNotIn("madabhushi", str(other.control_dict()))
        self.assertEqual(other.spray_cloud_properties()["cloudFunctions"], {})

    def test_wave_shedding_can_be_switched_off(self):
        cloud = writer({"B1": 0.0}).spray_cloud_properties()
        self.assertEqual(cloud["cloudFunctions"]["madabhushi"]["B1"], 0)
        with self.assertRaises(ValueError):
            writer({"C0": 0.0}).spray_cloud_properties()

    def check(self, w):
        return [(level, text) for level, text in w.check_fgm() if "adabhushi" in text]

    def test_check_case(self):
        self.assertEqual([x[0] for x in self.check(writer())], ["info"])
        missing = writer()
        missing.madabhushi_lib = False
        steady = writer(time="steady")
        steady.m.models.dpm.unsteady_tracking = False
        for w, text in ((missing, "is not in the MiHAD CFD installation"),
                        (writer(diameter_dist="rosin-rammler"), "uniform diameter"),
                        (steady, "Unsteady Particle Tracking")):
            errors = [t for level, t in self.check(w) if level == "error"]
            self.assertEqual(len(errors), 1, errors)
            self.assertIn(text, errors[0])
        film = writer()
        with mock.patch("foamstudio.core.wallfilm.walls", return_value=[mock.Mock(is_wall=True)]):
            self.assertIn("wall film", [t for level, t in self.check(film)
                                        if level == "warning"][0])
        hollow = self.check(writer(inner_angle=30.0))
        self.assertIn("hollow-cone", [t for level, t in hollow if level == "warning"][0])


if __name__ == "__main__":
    unittest.main()
