"""D07 standalone exporter tests using the existing miniature PDF fixture."""
import unittest, warnings
from pathlib import Path
import test_boundary_editor as base
from openfoam_case import CaseOptions, export_case
from case_boundary import TemperatureTable, validate_setup


class PressureExportTests(unittest.TestCase):
    setUp = base.BoundaryTests.setUp
    tearDown = base.BoundaryTests.tearDown

    def test_modes(self):
        outlet = self.config["patches"][1]
        table = TemperatureTable(self.source/"table.npz")
        for strict in (False, True):
            options = CaseOptions(enforce_pressure_tolerance=strict)
            for offset in (5066.25, -5066.25, 6000, -6000):
                outlet["p"] = 101325 + offset
                with warnings.catch_warnings(record=True) as notes:
                    warnings.simplefilter("always")
                    if strict and abs(offset)>5066.25:
                        with self.assertRaisesRegex(ValueError,"tolerans"):
                            validate_setup(self.config, table, options)
                    else:
                        validate_setup(self.config, table, options)
                        self.assertEqual(len(notes), int(abs(offset)>5066.25))
            outlet["p"] = 101325
            dest = self.root / ("case_"+str(strict))
            export_case(self.source,dest,options,write_case_files=True,boundary_setup=self.config)
            text = (dest/"constant/thermophysicalProperties").read_text()
            self.assertIn("enforcePressureTolerance "+("yes;" if strict else "no;"),text)

    def test_nonphysical_and_uniform(self):
        table = TemperatureTable(self.source/"table.npz")
        out = self.config["patches"][1]
        out["p"] = 0
        with self.assertRaises(ValueError):
            validate_setup(self.config,table,CaseOptions())
        out["p"] = 101325
        out["field_bc"] = {"p":dict(type="uniformFixedValue",parameters={"uniformValue":107325})}
        with self.assertWarnsRegex(UserWarning,"107325"):
            validate_setup(self.config,table,CaseOptions())
