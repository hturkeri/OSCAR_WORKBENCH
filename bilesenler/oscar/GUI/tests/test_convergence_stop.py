"""Convergence stop: epsilon out of residualControl with fgmEWT, optional averaging phase after convergence."""
import json, os, sys, unittest
from pathlib import Path
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from foamstudio.core.model import CaseModel, Viscous
from foamstudio.core.casewriter import CaseWriter
from foamstudio.core.logparse import SolverLogParser


def model(near_wall='enhanced', energy=True, avg=0):
    m = CaseModel()
    m.models.energy = energy
    m.models.viscous = Viscous(model='k-epsilon', ke_variant='realizable', near_wall=near_wall)
    m.residuals.average_iterations = avg
    return m


class ConvergenceStopTests(unittest.TestCase):
    def test_epsilon_dropped_only_with_fgm_ewt(self):
        w = CaseWriter(model('enhanced'), Path('.'))
        self.assertTrue(w.ewt)
        self.assertNotIn('epsilon', w.residual_control())
        self.assertNotIn('epsilon', w.fv_solution()['SIMPLE']['residualControl'])
        for f in ('p', 'U', 'h', 'k'):
            self.assertIn(f, w.residual_control())
        w = CaseWriter(model('standard'), Path('.'))
        self.assertFalse(w.ewt)
        self.assertIn('epsilon', w.residual_control())

    def test_default_is_plain_residual_control(self):
        w = CaseWriter(model(avg=0), Path('.'))
        self.assertIn('residualControl', w.fv_solution()['SIMPLE'])
        self.assertEqual(w.convergence_functions(), {})
        self.assertNotIn('convergenceTrigger', w.function_objects())

    def test_old_project_files_open_with_defaults(self):
        d = json.loads(model().to_json())
        d['residuals'].pop('average_iterations')            # a foamstudio.json written before this feature
        m = CaseModel.from_dict(d)
        self.assertEqual(m.residuals.average_iterations, 0)
        self.assertEqual(CaseWriter(m, Path('.')).convergence_functions(), {})
        m.residuals.average_iterations = 300
        self.assertEqual(CaseModel.from_dict(json.loads(m.to_json())).residuals.average_iterations, 300)

    def test_averaging_phase_function_objects(self):
        w = CaseWriter(model(avg=300), Path('.'))
        self.assertNotIn('residualControl', w.fv_solution()['SIMPLE'])
        fos = w.function_objects()
        self.assertEqual(list(fos).index('convergenceTrigger') < list(fos).index('convergenceAverage'), True)
        self.assertEqual(list(fos)[-1], 'convergenceEnd')          # last: OpenFOAM re-runs the list once on end
        conds = fos['convergenceTrigger']['conditions']
        self.assertEqual(sorted(conds), ['res_U', 'res_h', 'res_k', 'res_p'])
        self.assertTrue(all(c['groupID'] == 1 and c['mode'] == 'minimum' for c in conds.values()))   # AND, not OR
        self.assertEqual(fos['convergenceEnd']['conditions']['averaged']['duration'], 300)
        self.assertEqual(fos['convergenceAverage']['triggerStart'], 1)
        self.assertIn('rho', str(fos['convergenceAverage']['fields']))
        self.assertTrue(w.control_dict()['functions'])

    def test_switched_off_criteria_are_skipped(self):
        m = model(avg=100)
        m.residuals.criteria['energy'] = 1e-30                   # dialog: criterion unchecked
        conds = CaseWriter(m, Path('.')).convergence_functions()['convergenceTrigger']['conditions']
        self.assertNotIn('res_h', conds)

    def test_log_parser_reports_trigger_as_converged(self):
        p = SolverLogParser()
        ev = []
        for ln in ['Time = 912', 'runTimeControl convergenceTrigger output:', '    Setting trigger 1', '']:
            ev += p.feed(ln)
        self.assertIn(('converged', p.converged_at), ev)
        self.assertIsNotNone(p.converged_at)

    def test_residual_dialog_has_averaging_field(self):
        from PySide6.QtWidgets import QApplication
        from foamstudio.ui.dialogs.results_dialogs import ResidualDialog
        app = QApplication.instance() or QApplication([])
        m = model(avg=250)
        d = ResidualDialog(m.residuals, ['continuity', 'x-velocity', 'k'])
        self.assertEqual(d.avg_it.value(), 250)
        d.avg_it.setValue(400)
        self.assertEqual(d.result().average_iterations, 400)
        d.close()


if __name__ == '__main__':
    unittest.main()
