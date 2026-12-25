"""Regression of the opt-in v2106 gas FGM configuration."""
import json, os, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from foamstudio.core import fgmlink
from foamstudio.core.model import CaseModel,BoundaryCondition
from foamstudio.core.casewriter import CaseWriter
class Closures(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)
        m=self.m=CaseModel()
        m.general.time='transient'
        m.general.fgm_solver='reactingFGMFoam'
        m.models.species='fgm'
        v=m.models.viscous
        v.model='k-epsilon'
        v.ke_variant='standard'
        v.near_wall='standard'
        self.f=m.models.fgm
        self.w=CaseWriter(m,self.path)
        self.w.require_table=Mock(return_value=SimpleNamespace(summary=lambda: SimpleNamespace(pressure=101325.0)))
        self.wall=BoundaryCondition('wall',zone_type='wall')
    def args(self):
        return fgmlink.pdf_cmd(['python'],Path('fgm'),self.f,Path('src'),Path('dst'))[1]
    def test_pressure_gradient_option(self):
        me=self.m.methods
        me.gradient='least-squares'
        me.gradient_limiter='cell-limited'
        expected={'default':'cellLimited leastSquares 1'}
        self.assertEqual(self.w.fv_schemes()['gradSchemes'], expected)
        me.pressure_gradient='gauss-linear'
        self.assertEqual(self.w.fv_schemes()['gradSchemes'],dict(expected,**{'grad(p)':'Gauss linear'}))
        self.assertEqual(CaseModel.from_dict({'methods':vars(me)}).methods.pressure_gradient,'gauss-linear')
        me.pressure_gradient='unknown'
        with self.assertRaises(ValueError):self.w.fv_schemes()
    def test_legacy(self):
        self.assertEqual(CaseModel.from_dict({'models':{'fgm':{}}}).models.fgm.pdf_model,'beta')
        self.assertNotIn('--pdf-model',self.args())
        self.assertNotIn('kEpsilonCoeffs',self.w.turbulence_properties()['RAS'])
        self.w.write_constant()
        self.assertNotIn('coupledProgressSource',(self.path/'constant/fgmProperties').read_text())
    def test_opt_in(self):
        self.f.pdf_model='three-delta'
        self.f.coupled_progress_source=True
        self.f.match_scalar_diffusion=True
        self.f.sct=0.73
        self.assertEqual(self.args()[self.args().index('--pdf-model')+1],'three-delta')
        self.assertEqual(float(self.w.turbulence_properties()['RAS']['kEpsilonCoeffs']['Prt']),0.73)
        self.assertEqual(float(self.w._bc_alphat(self.wall,None,None)['Prt']),0.73)
        self.w.write_constant()
        self.assertRegex((self.path/'constant/fgmProperties').read_text(),r'coupledProgressSource\s+yes;')
        self.assertRegex((self.path/'constant/turbulenceProperties').read_text(),r'Prt\s+0.73;')
        self.m.save(self.path)
        r=CaseModel.load(self.path).models.fgm
        self.assertEqual((r.pdf_model,r.coupled_progress_source,r.match_scalar_diffusion),('three-delta',True,True))
    def test_burning_limits_are_opt_in(self):
        path=self.path/'constant/fgmProperties'
        self.w.write_constant()
        self.assertNotRegex(path.read_text(),'progressVariance|mixingRateConstant|evaporationEnthalpy')
        self.f.mixing_rate_constant=4.;self.f.evaporation_enthalpy=1.168e6
        self.w.write_constant()
        self.assertRegex(path.read_text(),r'mixingRateConstant\s+4;')
        self.assertNotIn('evaporationEnthalpy',path.read_text())    # gas flame: nothing evaporates
        self.assertEqual(fgmlink.validate(self.f,101325.),[])
        self.f.progress_variance=True
        self.assertEqual(len(fgmlink.validate(self.f,101325.)),1)      # two models of the same effect
        self.f.mixing_rate_constant=0.
        self.assertEqual(fgmlink.validate(self.f,101325.),[])
        self.w.write_constant()
        self.assertRegex(path.read_text(),r'progressVariance\s+yes;')
        self.assertNotIn('mixingRateConstant',path.read_text())
        self.f.progress_variance=False
        self.f.mixing_rate_constant=-1.;self.f.evaporation_enthalpy=-1.
        self.assertEqual(len(fgmlink.validate(self.f,101325.)),2)
    def test_solver_without_the_burning_limits_is_reported(self):
        exe=self.path/'solver.exe';exe.write_bytes(b'..mixingRateConstant..')
        self.assertEqual(fgmlink.missing_burning_options(self.f,exe),[])
        self.f.mixing_rate_constant=4.;self.f.evaporation_enthalpy=1e6
        self.assertEqual(fgmlink.missing_burning_options(self.f,exe),['evaporationEnthalpy'])
        self.assertEqual(fgmlink.missing_burning_options(self.f,self.path/'yok.exe'),[])
    def test_unsupported(self):
        self.f.match_scalar_diffusion=True
        self.m.models.viscous.model='laminar'
        with self.assertRaises(ValueError):self.w.write_constant()
        self.assertFalse((self.path/'constant').exists())
        self.f.match_scalar_diffusion=False
        self.f.coupled_progress_source=True
        self.m.general.fgm_solver='sprayFGMFoam'
        self.assertTrue(self.w._fgm_closure_errors())
    def test_invalid(self):
        self.f.pdf_model='invalid'
        self.assertTrue(fgmlink.validate(self.f,101325))
        with self.assertRaises(ValueError):self.args()
        self.f.pdf_model='beta'
        self.f.match_scalar_diffusion=True
        self.f.sct=float('nan')
        self.assertTrue(self.w._fgm_closure_errors())
    def test_dialog_round_trip(self):
        from PySide6.QtWidgets import QApplication
        from foamstudio.ui.dialogs.fgm_dialogs import SpeciesModelDialog
        app=QApplication.instance() or QApplication([])
        mw=Mock()
        mw.inst=None
        mw.fgm_paths.return_value=(self.path/'flames',self.path/'pdf')
        mw.fgm_engine_info.return_value={}
        mw.model=self.m
        mw.case_dir=self.path
        mw.fgm_table.return_value=None
        dlg=SpeciesModelDialog(mw)
        self.assertEqual(dlg.pdf_model.currentData(),'beta')
        dlg.pdf_model.setCurrentIndex(dlg.pdf_model.findData('three-delta'))
        dlg.coupled_source.setChecked(True)
        self.assertEqual((dlg.cmix.value(),dlg.levap.value(),dlg.heat_loss.isChecked()),(0.,0.,False))
        dlg.cmix.setText('4');dlg.levap.setText('1.168e6');dlg.heat_loss.setChecked(True)
        f=dlg._values()
        self.assertEqual((f.mixing_rate_constant,f.evaporation_enthalpy,f.heat_loss_source),(4.,1.168e6,True))
        dlg.match_diff.setChecked(True)
        f=dlg._values()
        self.assertEqual((f.pdf_model,f.coupled_progress_source,f.match_scalar_diffusion),('three-delta',True,True))
        dlg.deleteLater()
        app.processEvents()
    def test_solver_capability(self):
        path=self.path/'test.bin'
        self.assertFalse(fgmlink.supports_coupled_source(path))
        path.write_bytes(b'coupledProgressSource')
        self.assertFalse(fgmlink.supports_coupled_source(path))
        path.write_bytes(path.read_bytes()+b' FGM progress source: consistent outer-iteration state')
        self.assertTrue(fgmlink.supports_coupled_source(path))
