import sys, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from foamstudio.core.model import CaseModel
from foamstudio.core.casewriter import CaseWriter

class SprayInterpolationTests(unittest.TestCase):
    def test_native_and_portable_viscosity_names(self):
        for windows in (True, False):
            w=CaseWriter(CaseModel(),Path('.'),windows=windows)
            schemes=w.spray_cloud_properties()['solution']['interpolationSchemes']
            self.assertEqual(schemes['thermo:mu'],'cell')
            self.assertEqual(schemes['thermo_mu'],'cell')
