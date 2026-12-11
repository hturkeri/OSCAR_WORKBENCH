"""Startup ramps survive model save/load and initialization rewrites."""
import sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from foamstudio.core.model import CaseModel,BoundaryCondition
from foamstudio.core.casewriter import CaseWriter

class RampTests(unittest.TestCase):
    def test_initialize_after_reload_preserves_ramp(self):
        with tempfile.TemporaryDirectory() as tmp:
            case=Path(tmp);m=CaseModel()
            b=BoundaryCondition('fuelInlet','velocity-inlet',vel_spec='components',vel_vec=[10,0,0],velocity_ramp_time=.002)
            m.boundaries=[b];m.save(case)
            for _ in range(2):
                m=CaseModel.load(case);CaseWriter(m,case).write_all();m.save(case)
                u=(case/'0/U').read_text()
                self.assertIn('uniformFixedValue',u)
                self.assertIn('table ((0 (0 0 0)) (0.002 (10 0 0)))',u)
    def test_disabled_ramp_keeps_constant_boundary(self):
        m=CaseModel();w=CaseWriter(m,Path('.'))
        b=BoundaryCondition('inlet','velocity-inlet',vel_spec='components',vel_vec=[10,0,0])
        self.assertEqual(w._bc_U(b,{},300)['type'],'fixedValue')
    def test_sandia_nonzero_start(self):
        b=BoundaryCondition('jet','velocity-inlet',vel_spec='components',vel_vec=[49.6,0,0],velocity_ramp_time=.002,velocity_ramp_start=[.9,0,0])
        entry=CaseWriter(CaseModel(),Path('.'))._bc_U(b,{},300)
        self.assertEqual(entry['uniformValue'],'table ((0 (0.9 0 0)) (0.002 (49.6 0 0)))')

if __name__=='__main__':unittest.main()
