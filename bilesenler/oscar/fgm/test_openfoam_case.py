import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import cantera as ct
import numpy as np
from openfoam_case import CaseOptions, SOLVERS, export_case, validate_options

def fixture(folder):
    folder.mkdir()
    gas=ct.Solution('gri30.yaml')
    names=['T_K','rho_kg_m3','cp_J_kg_K','mu_Pa_s','lambda_W_m_K','omega_C_kg_m3_s',
           'h_J_kg','C','C_u','C_b','h_min_J_kg','h_ad_J_kg','h_max_J_kg']+['Y_'+n for n in gas.species_names]
    values=np.zeros((2,2,2,3,len(names)))
    for z in range(2):
        gas.TPX=300,101325,'CH3OH:1' if z else 'O2:1,N2:3.76'
        hh=[]
        for t in (300,500,800):gas.TP=t,101325;hh.append(gas.enthalpy_mass)
        for e,t in enumerate((300,500,800)):
            gas.TP=t,101325
            values[z,:,:,e,:]=[t,gas.density,gas.cp_mass,gas.viscosity,gas.thermal_conductivity,0,
                hh[e],0,0,0,*hh,*gas.Y]
    np.savez(folder/'table.npz',Zmean=[0,1],Zseg=[0,1],c=[0,1],eta=[-1,0,1],columns=names,values=values)
    meta=dict(schema='fgm-pdf-3',source_metadata=dict(config=dict(mechanism='gri30.yaml',pressure=101325,
        fuel='CH3OH:1',oxidizer='O2:1,N2:3.76',fuel_temperature=300,oxidizer_temperature=300,progress='CO2:1,H2O:1,CO:1')))
    (folder/'metadata.json').write_text(json.dumps(meta))

class CaseTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.source=self.root/'pdf';fixture(self.source)
    def tearDown(self):self.temp.cleanup()

    def test_all_solvers_and_radiation(self):
        for solver in SOLVERS:
            with self.subTest(solver=solver):
                spray='Spray' in solver or solver=='sprayFGMFoam';cht=solver.startswith('cht')
                o=CaseOptions(solver=solver,region='gas' if cht else '',radiation=solver!='reactingFGMFoam',
                    cloud_active=spray,parcel_radiation=spray,turbulence='fgmEWTKEpsilon')
                case=self.root/solver;r=export_case(self.source,case,o)
                dest=case/'constant'/o.region
                self.assertTrue((dest/'fgmTable').is_file());self.assertIn('libfgmEnhancedWallTreatment.so',r['libraries'])
                self.assertIn('constant/gas/fgmTable' if cht else 'constant/fgmTable',(dest/'fgmProperties').read_text())
                self.assertFalse((case/'0').exists());self.assertFalse((case/'system').exists())
                if spray:
                    text=(dest/'sprayCloudProperties').read_text()
                    self.assertIn('G cell;',text);self.assertIn('h semiImplicit 1;',text)
                    self.assertIn('transient yes;' if solver in ('sprayFGMFoam','simpleSprayFGMFOAM') else 'transient no;',text)
                    if solver == 'simpleSprayFGMFOAM':
                        self.assertIn('allowSteadyCarrierTransient true;',text)
                        self.assertIn('coupled true;',text)
                    self.assertTrue((dest/'fgmCarrierThermo').exists())

    def test_preview_conflicts_backup_and_preserve(self):
        case=self.root/'case';o=CaseOptions()
        r=export_case(self.source,case,o,True);self.assertFalse(case.exists());self.assertTrue(r['files'])
        export_case(self.source,case,o)
        p=case/'constant/fgmProperties';p.write_text('ORIGINAL')
        extra=case/'constant/userData';extra.write_text('KEEP')
        with self.assertRaises(FileExistsError):export_case(self.source,case,o)
        self.assertEqual(p.read_text(),'ORIGINAL')
        o.overwrite=True;r=export_case(self.source,case,o)
        self.assertEqual((Path(r['backup'])/'constant/fgmProperties').read_text(),'ORIGINAL')
        self.assertEqual(extra.read_text(),'KEEP')

    def test_reject_bad_table_before_writing(self):
        with np.load(self.source/'table.npz') as d:data={k:d[k].copy() for k in d.files}
        data['eta']=np.array([-.9,0,1]);np.savez(self.source/'table.npz',**data)
        case=self.root/'bad'
        with self.assertRaisesRegex(ValueError,'eksen'):export_case(self.source,case,CaseOptions())
        self.assertFalse(case.exists())

    def test_pressure_liquid_and_path_guards(self):
        for o in [CaseOptions(pressure=2e5),CaseOptions(solver='sprayFGMFoam',liquid='C7H16'),
                  CaseOptions(solver=SOLVERS[-1],region='../escape'),CaseOptions(radiation=True),
                  CaseOptions(parcel_radiation=True)]:
            with self.assertRaises(ValueError):export_case(self.source,self.root/'bad',o)
        self.assertFalse((self.root/'bad').exists())

    def test_rollback(self):
        case=self.root/'rollback';o=CaseOptions();export_case(self.source,case,o)
        original=(case/'constant/fgmProperties').read_bytes();o.overwrite=True
        import shutil
        copy=shutil.copyfile;failed=False
        def fail(src,dst,*args,**kwargs):
            nonlocal failed
            if Path(dst)==case/'constant/fgmTable' and not failed:
                failed=True;raise OSError('simulated write failure')
            return copy(src,dst,*args,**kwargs)
        with patch('openfoam_case.shutil.copyfile',side_effect=fail):
            with self.assertRaises(OSError):export_case(self.source,case,o)
        self.assertEqual((case/'constant/fgmProperties').read_bytes(),original)

    def test_panel_solver_controls(self):
        import tkinter as tk
        from case_panel import CasePanel
        root=tk.Tk();root.withdraw()
        try:
            panel=CasePanel(root,tk.StringVar(value=str(self.source)))
            self.assertTrue(panel.widgets['radiation'].instate(['disabled']))
            panel.vars['solver'].set('chtMultiRegionSimpleSprayFGMFoam')
            panel.vars['region'].set('gas');panel.vars['cloud_active'].set(True)
            panel.vars['radiation'].set(True);panel.update_controls()
            self.assertFalse(panel.widgets['parcel_radiation'].instate(['disabled']))
            self.assertEqual(panel.options().region,'gas')
            panel.vars['parcel_radiation'].set(True)
            panel.vars['solver'].set('reactingFGMFoam');panel.update_controls()
            self.assertFalse(panel.options().parcel_radiation)
            self.assertFalse(panel.options().radiation)
            self.assertEqual(panel.options().region,'')
            root.update()
        finally:root.destroy()

if __name__=='__main__':unittest.main()
