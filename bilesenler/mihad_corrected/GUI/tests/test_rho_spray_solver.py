"""rhoSimpleSprayFGMFOAM is offered next to simpleSprayFGMFOAM and writes the same case."""
import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from foamstudio.core.casewriter import CaseWriter
from foamstudio.core.foamenv import FoamInstallation
from foamstudio.core.model import (CaseModel, FGM_SOLVERS, FGM_SOLVER_INFO, Injection,
                                   SIMPLE_SPRAY_SOLVERS)

PSI, RHO = SIMPLE_SPRAY_SOLVERS


def model(solver):
    m = CaseModel()
    m.models.species = "fgm"
    m.general.time = "steady"
    m.general.fgm_solver = solver
    m.models.dpm.enabled = True
    m.models.dpm.injections = [Injection("injection-0")]
    m.models.ignition.enabled = True
    return m


class RhoSpraySolver(unittest.TestCase):
    def test_listed_in_gui_and_installation(self):
        for name in SIMPLE_SPRAY_SOLVERS:
            self.assertIn(name, FGM_SOLVERS)
            self.assertIn(name, FoamInstallation.FGM_APPS)
            self.assertEqual(FGM_SOLVER_INFO[name][:3], ("steady", True, False))

    def test_auto_still_selects_the_psi_solver(self):
        self.assertEqual(CaseWriter(model("auto"), Path(".")).solver, PSI)

    def test_same_case_as_the_psi_solver(self):
        psi, rho = (CaseWriter(model(s), Path(".")) for s in (PSI, RHO))
        self.assertEqual(rho.solver, RHO)
        for name in ("steady", "spray", "cht", "unsteady_particles"):
            self.assertEqual(getattr(psi, name), getattr(rho, name), name)
        self.assertTrue(rho.spray and rho.steady)
        self.assertEqual(psi.recommended_controls(PSI), rho.recommended_controls(RHO))
        self.assertEqual(psi.ignition_properties(), rho.ignition_properties())
        a, b = copy.deepcopy(psi.control_dict()), copy.deepcopy(rho.control_dict())
        self.assertEqual((a.pop("application"), b.pop("application")), (PSI, RHO))
        self.assertEqual(str(a), str(b))
        self.assertEqual(str(psi.fv_solution()), str(rho.fv_solution()))
        self.assertEqual(str(psi.fv_schemes()), str(rho.fv_schemes()))

    def test_ignition_is_accepted(self):
        text = " ".join(t for _, t in CaseWriter(model(RHO), Path(".")).check())
        self.assertNotIn("Spark ignition (timed FGM ignition)", text)
        self.assertNotIn("has no discrete phase", text)


if __name__ == "__main__":
    unittest.main()
