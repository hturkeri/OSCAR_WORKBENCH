import json,os,re,subprocess,tempfile,unittest
from pathlib import Path
import numpy as np
from openfoam_case import SOLVERS,CaseOptions,export_case
from solver_input_contract import THERMO_FIELDS,verify_generated_inputs
from test_openfoam_case import fixture

ROOT=Path(__file__).resolve().parent

class SolverInputTests(unittest.TestCase):
    def test_contract_matches_cpp_consumers(self):
        sources=[ROOT/'openfoam/src'/folder/name for folder,name in
            [('FGMTable','FGMTable.C'),('FGMThermo','FGMThermo.C'),('FGMThermo','FGMThermo.H')]]
        used=set()
        for path in sources:
            used.update(re.findall(r'(?:field|property|samples)\("([^"]+)"',path.read_text()))
        self.assertFalse(used-set(THERMO_FIELDS),used-set(THERMO_FIELDS))
        executables=set()
        for path in (ROOT/'openfoam/applications').glob('*/Make/files'):
            executables.update(re.findall(r'EXE\s*=.*\)/([^\s]+)',path.read_text()))
        self.assertEqual(executables,set(SOLVERS))

    def test_export_matrix_and_native_dictionary_reader(self):
        from windows_runtime import NativeRuntime
        runtime=NativeRuntime();native=os.environ.get('FGM_NATIVE_AUDIT')=='1'
        reports=[]
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);source=root/'pdf';fixture(source)
            solid=dict(region='wall',rho=7800,Cp=500,kappa=15,Hf=0,molWeight=56)
            for platform in ('linux','windows'):
                for solver in SOLVERS:
                    spray='Spray' in solver or solver=='sprayFGMFoam';cht=solver.startswith('cht')
                    modes=['off']+(['gas'] if platform=='windows' and solver!='reactingFGMFoam' else [])+(['parcel'] if platform=='windows' and spray else [])
                    for mode in modes:
                        with self.subTest(platform=platform,solver=solver,mode=mode):
                            o=CaseOptions(solver=solver,region='gas' if cht else '',platform=platform,
                                radiation=mode!='off',cloud_active=mode=='parcel',parcel_radiation=mode=='parcel',turbulence='fgmEWTKEpsilon')
                            dest=root/f'{platform}-{solver}-{mode}'
                            r=export_case(source,dest,o,solids=[solid] if cht else [],write_case_files=True)
                            base=dest/'constant'/o.region
                            self.assertTrue(r['input_contract']['generated_inputs_verified'])
                            self.assertIn('application '+solver+';',(dest/'system/controlDict').read_text())
                            for name in ('Zmean','Zvar','C','ha','T','p','U','alphat'):
                                self.assertTrue((dest/'0'/o.region/name).is_file())
                            self.assertIn('walls { type noSlip;',(dest/'0'/o.region/'U').read_text())
                            self.assertIn('fuelInlet { type fixedValue;  value uniform 1;',(dest/'0'/o.region/'Zmean').read_text())
                            self.assertIn('fgmEWTAlphatWallFunction',(dest/'0'/o.region/'alphat').read_text())
                            self.assertNotIn('epsilonWallFunction',(dest/'0'/o.region/'epsilon').read_text())
                            self.assertEqual((dest/'0'/o.region/'G').exists(),mode!='off')
                            if cht:
                                self.assertTrue((dest/'0/wall/T').exists());self.assertTrue((dest/'constant/regionProperties').exists())
                                self.assertIn('to_wall { type fgmCoupledEnthalpy;',(dest/'0'/o.region/'ha').read_text())
                                self.assertIn('kappaMethod solidThermo;',(dest/'0/wall/T').read_text())
                            self.assertIn('steadyState' if solver in ('simpleSprayFGMFOAM','chtMultiRegionSimpleSprayFGMFoam') else 'Euler',(dest/'system'/o.region/'fvSchemes').read_text())
                            self.assertEqual(json.loads((base/'fgmCaseReport.json').read_text(encoding='utf-8'))['input_contract'],r['input_contract'])
                            with np.load(base/'table.npz') as data:
                                names=list(data['columns']);values=data['values']
                                self.assertFalse(set(THERMO_FIELDS)-set(names))
                                np.testing.assert_allclose(values[...,names.index('cv_J_kg_K')],values[...,names.index('cp_J_kg_K')]-values[...,names.index('R_J_kg_K')])
                            parsed=0
                            if native and platform=='windows':
                                for rel in set(r['input_contract']['files']+r['case_setup']['created']):
                                    if Path(rel).suffix in ('.npz','.json','.txt'):continue
                                    p=subprocess.run([runtime.executable('foamDictionary'),str(dest/rel),'-keywords'],env=runtime.environment(),capture_output=True,text=True,timeout=20)
                                    self.assertEqual(p.returncode,0,p.stdout+p.stderr);parsed+=1
                            reports.append(dict(solver=solver,platform=platform,radiation=mode,verified=True,native_dictionaries_parsed=parsed))
            # Missing generated input must fail before delivering an incomplete export.
            (base/'thermophysicalProperties').unlink()
            with self.assertRaisesRegex(ValueError,'Eksik solver girdileri'):verify_generated_inputs(dest,o,['wall'] if cht else [])
        (ROOT/'output').mkdir(exist_ok=True)
        (ROOT/'output/solver-input-audit.json').write_text(json.dumps(dict(cases=reports,native_dictionary_check=native,solver_execution=False),indent=2),encoding='utf-8')

    def test_existing_case_fields_preserved_and_preview_does_not_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);source=root/'pdf';fixture(source);dest=root/'case';o=CaseOptions()
            export_case(source,dest,o,dry_run=True,write_case_files=True);self.assertFalse(dest.exists())
            (dest/'0').mkdir(parents=True);(dest/'system').mkdir()
            (dest/'0/U').write_text('USER VELOCITY');(dest/'system/controlDict').write_text('USER CONTROL')
            r=export_case(source,dest,o,write_case_files=True)
            self.assertEqual((dest/'0/U').read_text(),'USER VELOCITY');self.assertEqual((dest/'system/controlDict').read_text(),'USER CONTROL')
            self.assertIn('0/U',r['case_setup']['preserved']);self.assertTrue((dest/'0/ha').exists())

    def test_boundary_models_and_stream_enthalpy(self):
        from case_boundary_examples import boundary_examples
        streams=[dict(Zmean=0,ha=123,T=300,C=0),dict(Zmean=1,ha=-456,T=400,C=.2)]
        for model in ('laminar','kEpsilon','fgmEWTKEpsilon'):
            o=CaseOptions(turbulence=model)
            text=boundary_examples(o,'','ha','123',streams,[])
            self.assertIn('fuelInlet { type fixedValue;  value uniform -456;',text)
            self.assertIn('walls { type zeroGradient;',text)
            eps=boundary_examples(o,'','epsilon','1e-6',streams,[])
            self.assertEqual('epsilonWallFunction' in eps,model=='kEpsilon')
            alpha=boundary_examples(o,'','alphat','0',streams,[])
            self.assertIn({'laminar':'fixedValue','kEpsilon':'compressible::alphatWallFunction','fgmEWTKEpsilon':'fgmEWTAlphatWallFunction'}[model],alpha)
        o=CaseOptions(solver='chtMultiRegionReactingFGMFoam',region='gas',radiation=True)
        self.assertIn('qr qr; qrNbr none;',boundary_examples(o,'gas','T','300',streams,['wall']))
        self.assertIn('qr none; qrNbr qr;',boundary_examples(o,'wall','T','300',streams,['wall']))
        self.assertIn('MarshakRadiation',boundary_examples(o,'gas','G','100',streams,['wall']))

if __name__=='__main__':unittest.main()
