"""Pressure GAMG: mergeLevels 2 (WP3). Smoother and every other setting stay as before; p only."""
import json, os, sys, unittest
from pathlib import Path
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from foamstudio.core.model import CaseModel
from foamstudio.core.casewriter import CaseWriter


class MergeLevelsTests(unittest.TestCase):
    def solvers(self, **kw):
        m = CaseModel()
        for k, v in kw.items():
            setattr(m.controls, k, v)
        return CaseWriter(m, Path('.')).fv_solution()['solvers']

    def test_p_gets_merge_levels_2_and_keeps_other_settings(self):
        p = self.solvers()['p']
        self.assertEqual(p['solver'], 'GAMG')
        self.assertEqual(p['mergeLevels'], 2)
        self.assertEqual(p['smoother'], 'GaussSeidel')
        for k in ('tolerance', 'relTol'):
            self.assertIn(k, p)
        self.assertNotIn('agglomerator', p)
        self.assertNotIn('nPostSweeps', p)

    def test_only_p(self):
        s = self.solvers()
        self.assertNotIn('mergeLevels', s['Phi'])
        for k, v in s.items():
            if k != 'p':
                self.assertNotIn('mergeLevels', v, k)

    def test_value_one_is_openfoam_default(self):
        self.assertNotIn('mergeLevels', self.solvers(p_merge_levels=1)['p'])

    def test_pcg_unaffected(self):
        p = self.solvers(p_solver='PCG')['p']
        self.assertEqual(p['solver'], 'PCG')
        self.assertNotIn('mergeLevels', p)

    def test_old_project_files_get_default(self):
        d = json.loads(CaseModel().to_json())
        d['controls'].pop('p_merge_levels', None)
        m = CaseModel.from_dict(d)
        self.assertEqual(m.controls.p_merge_levels, 2)
        self.assertEqual(CaseWriter(m, Path('.')).fv_solution()['solvers']['p']['mergeLevels'], 2)

    def test_transient_p_gets_it_pfinal_keeps_default(self):
        m = CaseModel()
        m.general.time = 'transient'
        s = CaseWriter(m, Path('.')).fv_solution()['solvers']
        self.assertEqual(s['p']['mergeLevels'], 2)
        self.assertEqual(s['pFinal']['relTol'], 0)
        self.assertNotIn('mergeLevels', s['pFinal'])      # unmeasured at relTol 0


if __name__ == '__main__':
    unittest.main()
