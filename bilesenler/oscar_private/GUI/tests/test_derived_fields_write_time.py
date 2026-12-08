"""yPlus / wallHeatFlux function objects are evaluated at write times only (executeControl writeTime)."""
import os, sys, unittest
from pathlib import Path
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from foamstudio.core.model import CaseModel, Viscous
from foamstudio.core.casewriter import CaseWriter


def writer(near_wall, energy):
    m = CaseModel()
    m.models.energy = energy
    m.models.viscous = Viscous(model='k-epsilon', ke_variant='realizable', near_wall=near_wall)
    return CaseWriter(m, Path('.'))


class DerivedFieldsTests(unittest.TestCase):
    def test_derived_function_objects_run_at_write_time(self):
        for near_wall in ('standard', 'enhanced'):
            fos = writer(near_wall, True).function_objects()
            for name in ('yPlus', 'wallHeatFlux'):
                self.assertIn(name, fos)
                self.assertEqual(fos[name]['executeControl'], 'writeTime', name)
                self.assertEqual(fos[name]['writeControl'], 'writeTime', name)

    def test_final_write_of_derived_fields_kept(self):
        fos = writer('enhanced', True).function_objects()
        self.assertEqual(fos['writeFinalDerived']['writeControl'], 'onEnd')
        self.assertIn('yPlus', str(fos['writeFinalDerived']['objects']))

    def test_no_wall_heat_flux_without_energy(self):
        fos = writer('enhanced', False).function_objects()
        self.assertNotIn('wallHeatFlux', fos)
        self.assertEqual(fos['yPlus']['executeControl'], 'writeTime')


if __name__ == '__main__':
    unittest.main()
