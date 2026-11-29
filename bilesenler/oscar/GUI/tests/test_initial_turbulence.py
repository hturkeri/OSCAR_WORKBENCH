"""Inlet turbulence is used for the initialized domain without manual input."""
import sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from foamstudio.core.model import CaseModel, BoundaryCondition
from foamstudio.core.casewriter import CaseWriter

class InitializationTests(unittest.TestCase):
    def model(self):
        m=CaseModel();m.models.viscous.model='k-epsilon'
        m.boundaries=[BoundaryCondition('fuel','velocity-inlet',turb_spec='values',k_value=.375,eps_value=89.84201695311654),
                      BoundaryCondition('air','velocity-inlet',turb_spec='values',k_value=.2,eps_value=12)]
        return m
    def test_default_inlet_written_to_domain(self):
        with tempfile.TemporaryDirectory() as tmp:
            m=self.model();m.init.epsilon=.1
            w=CaseWriter(m,Path(tmp))
            self.assertEqual(w.initialize_properties_from_inlet(),'fuel')
            w.write_all()
            self.assertAlmostEqual(m.init.epsilon,89.84201695311654)
            import re
            value=float(re.search(r'internalField\s+uniform\s+([^;]+)',(Path(tmp)/'0/epsilon').read_text())[1])
            self.assertAlmostEqual(value,m.init.epsilon,places=7)
    def test_selected_inlet_and_changed_boundary(self):
        m=self.model();m.init.compute_from='air';w=CaseWriter(m,Path('.'))
        self.assertEqual(w.initialize_properties_from_inlet(),'air');self.assertEqual(m.init.epsilon,12)
        m.boundaries[1].eps_value=24
        w.initialize_properties_from_inlet();self.assertEqual(m.init.epsilon,24)
    def test_intensity_diameter_converted(self):
        m=self.model();b=m.boundaries[0];b.turb_spec='intensity-hydraulic-diameter'
        b.vel_spec='components';b.vel_vec=[10,0,0];b.hydraulic_diameter=.006
        w=CaseWriter(m,Path('.'));w.initialize_properties_from_inlet()
        self.assertAlmostEqual(m.init.epsilon,89.84201695311654)

if __name__=='__main__':unittest.main()
