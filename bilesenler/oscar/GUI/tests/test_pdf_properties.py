import os,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
import pyvista as pv
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from foamstudio.core.model import CaseModel, BoundaryCondition
from foamstudio.core.casewriter import CaseWriter
from foamstudio.core.fgmtable import TableError
from foamstudio.core.postfields import PostContext,compute

class PDFPropertiesTests(unittest.TestCase):
    def writer(self,tmp):
        m=CaseModel();m.models.species='fgm'
        self.assertTrue(m.models.fgm_on)
        return CaseWriter(m,Path(tmp))

    def test_no_material_fallback_when_pdf_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            w=self.writer(tmp)
            with self.assertRaises(TableError):w.density_at()
            with self.assertRaises(TableError):w.nu_ref()

    def test_inlet_refresh_before_pdf_generation(self):
        with tempfile.TemporaryDirectory() as tmp:
            w=self.writer(tmp)
            w.m.models.viscous.model='k-epsilon'
            w.m.boundaries=[BoundaryCondition('inlet','velocity-inlet',temperature=350.)]
            previous=(w.m.init.k,w.m.init.epsilon,w.m.init.omega,w.m.init.nutilda)
            self.assertEqual(w.initialize_properties_from_inlet(),'inlet')
            self.assertEqual(w.m.init.temperature,350.)
            self.assertEqual((w.m.init.k,w.m.init.epsilon,w.m.init.omega,w.m.init.nutilda),previous)
            with self.assertRaises(TableError):w.turbulence_values(w.m.boundaries[0])

    def test_pdf_density_and_viscosity_override_material(self):
        with tempfile.TemporaryDirectory() as tmp:
            w=self.writer(tmp)
            w.m.fluid.density=999;w.m.fluid.mu=999
            with patch.object(w,'fgm_property',side_effect=lambda name,*args: {'rho_kg_m3':2.,'mu_Pa_s':4e-5}[name]):
                self.assertEqual(w.density_at(),2.)
                self.assertAlmostEqual(w.nu_ref(),2e-5)

    def test_fgm_viscosity_ratio_uses_local_fields(self):
        mesh=pv.PolyData([[0.,0.,0.],[1.,0.,0.]])
        mesh.point_data['nut']=np.array([1e-4,2e-4])
        mesh.point_data['rho']=np.array([1.,2.])
        mesh.point_data['fgm_mu_Pa_s']=np.array([1e-5,4e-5])
        ctx=PostContext(fgm=True,nu=999)
        values,_=compute(mesh,'visc-ratio',ctx)
        np.testing.assert_allclose(values,[10,10])
        del mesh.point_data['fgm_mu_Pa_s']
        self.assertIsNone(compute(mesh,'visc-ratio',ctx)[0])
