"""Prepare solver-specific OpenFOAM v2106 data, without editing mesh/BC files."""
from dataclasses import dataclass, asdict, replace
from liquid_names import clean_liquid_name
from datetime import datetime
from pathlib import Path
import json
import re
import shutil
import tempfile
import uuid
import numpy as np
from openfoam.tools.prepare_table import prepare as prepare_table
from openfoam.tools.prepare_spray_thermo import prepare as prepare_carrier

SOLVERS = ('reactingFGMFoam', 'simpleSprayFGMFOAM', 'sprayFGMFoam',
           'chtMultiRegionSimpleSprayFGMFoam', 'chtMultiRegionReactingFGMFoam')

@dataclass
class CaseOptions:
    solver: str = 'reactingFGMFoam'
    region: str = ''
    mechanism: str = ''
    pressure: float = 101325.
    pressure_tolerance: float = .05
    sct: float = .7
    variance_dissipation: float = 2.
    turbulence: str = 'laminar'
    radiation: bool = False
    absorption: float = 1.
    emission: float = 1.
    parcel_radiation: bool = False
    liquid: str = 'CH3OH'
    cloud_active: bool = False
    liquid_temperature: float = 300.
    emissivity: float = .8
    mass_flow: float = 1e-7
    duration: float = 1.
    diameter: float = 2e-5
    speed: float = 10.
    position: str = '0 0 0'
    direction: str = '1 0 0'
    gravity: str = '0 0 0'
    overwrite: bool = False
    backup: bool = True
    platform: str = 'linux'
    enforce_pressure_tolerance: bool = False

def vector(value):
    a=np.asarray([float(x) for x in value.split()])
    if a.shape!=(3,) or not np.isfinite(a).all():
        raise ValueError('Vektör üç sonlu sayı içermeli: x y z')
    return ' '.join(f'{x:.12g}' for x in a)

def validate_options(o):
    if not isinstance(o.enforce_pressure_tolerance, bool):
        raise ValueError('enforce_pressure_tolerance boolean olmalı')
    if o.platform not in ('linux','windows'): raise ValueError('Geçersiz hedef platform')
    if o.solver not in SOLVERS: raise ValueError('Desteklenmeyen solver')
    cht=o.solver.startswith('cht'); spray='Spray' in o.solver or o.solver=='sprayFGMFoam'
    if cht and not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*',o.region):
        raise ValueError('CHT için geçerli bir akışkan bölgesi adı girin')
    if not cht and o.region: raise ValueError('Tek bölgeli solver için bölge adı boş olmalı')
    if o.turbulence not in ('laminar','kEpsilon','fgmEWTKEpsilon'): raise ValueError('Türbülans modeli geçersiz')
    if o.radiation and o.solver=='reactingFGMFoam':
        raise ValueError('Mevcut reactingFGMFoam radyasyon desteklemiyor')
    if o.parcel_radiation and not (spray and o.radiation and o.cloud_active):
        raise ValueError('Damlacık radyasyonu aktif spray ve gaz radyasyonu gerektirir')
    for key in ('pressure','sct','liquid_temperature','mass_flow','duration','diameter','speed'):
        if not np.isfinite(getattr(o,key)) or getattr(o,key)<=0: raise ValueError(f'{key}: pozitif sonlu sayı gerekli')
    for key in ('pressure_tolerance','variance_dissipation','absorption','emission'):
        if not np.isfinite(getattr(o,key)) or getattr(o,key)<0: raise ValueError(f'{key}: negatif olamaz')
    if not 0<=o.emissivity<=1: raise ValueError('Emissivity 0–1 arasında olmalı')
    for key in ('position','direction','gravity'): vector(getattr(o,key))
    if not any(float(x) for x in o.direction.split()): raise ValueError('Enjeksiyon yönü sıfır olamaz')
    if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*',o.liquid): raise ValueError('Geçersiz sıvı adı')
    return cht,spray

def validate_table(source, o):
    meta=json.loads((source/'metadata.json').read_text(encoding='utf-8'))
    if meta.get('schema')!='fgm-pdf-3': raise ValueError('Solver için Favre fgm-pdf-3 tablosu gerekli')
    cfg=meta['source_metadata']['config']
    if not np.isclose(o.pressure,float(cfg['pressure']),rtol=1e-8,atol=0):
        raise ValueError(f"Case basıncı tablo basıncıyla aynı olmalı: {cfg['pressure']} Pa")
    with np.load(source/'table.npz',allow_pickle=False) as d:
        axes=[d[k] for k in ('Zmean','Zseg','c','eta')]
        names=list(map(str,d['columns']));v=d['values']
        if len(names)!=len(set(names)): raise ValueError('Tekrarlanan tablo alanları')
        for a,lo,hi in zip(axes,(0,0,0,-1),(1,1,1,1)):
            if a.ndim!=1 or len(a)<2 or not np.isfinite(a).all() or np.any(np.diff(a)<=0) or abs(a[0]-lo)>1e-12 or abs(a[-1]-hi)>1e-12:
                raise ValueError('Tablo eksenleri solver aralıklarının tamamını kapsamalı')
        if not np.any(abs(axes[3])<1e-14): raise ValueError('Eta ekseninde sıfır gerekli')
        if v.shape!=tuple(len(a) for a in axes)+(len(names),) or not np.isfinite(v).all():
            raise ValueError('Tablo boyutu veya sayısal değerleri geçersiz')
        def f(n):
            if n not in names: raise ValueError('Eksik tablo alanı: '+n)
            return v[...,names.index(n)]
        for n in ('T_K','rho_kg_m3','cp_J_kg_K','mu_Pa_s','lambda_W_m_K'):
            if np.any(f(n)<=0): raise ValueError('Pozitif olması gereken alan: '+n)
        f('omega_C_kg_m3_s')
        ys=[f(n) for n in names if n.startswith('Y_')]
        if not ys or min(float(y.min()) for y in ys)<-1e-8 or np.max(abs(sum(ys)-1))>1e-6:
            raise ValueError('Tür kütle kesirleri geçersiz')
        cu,cb=f('C_u'),f('C_b')
        if np.any(cb<cu-1e-8) or np.max(abs(cu-cu[:,:,0:1,0:1]))>1e-8 or np.max(abs(cb-cb[:,:,0:1,0:1]))>1e-8:
            raise ValueError('C normalizasyon sınırları tutarsız')
        if np.max(abs(f('C')-(cu+axes[2][None,None,:,None]*(cb-cu))))>2e-6:
            raise ValueError('Fiziksel progress variable tablosu tutarsız')
        mn,ad,mx=[f(n) for n in ('h_min_J_kg','h_ad_J_kg','h_max_J_kg')]
        e=axes[3][None,None,None,:]; expected=ad+e*np.where(e<=0,ad-mn,mx-ad)
        if np.any(mn>ad+1e-3) or np.any(ad>mx+1e-3) or any(np.max(abs(a-a[...,0:1]))>1e-3 for a in (mn,ad,mx)) or np.any(abs(expected-f('h_J_kg'))>np.maximum(.01,abs(expected)*1e-7)):
            raise ValueError('Mutlak entalpi / eta sınırları tutarsız')
        return dict(pressure=o.pressure,shape=list(v.shape),species=len(ys),
                    temperature_range_K=[float(f('T_K').min()),float(f('T_K').max())],
                    enthalpy_range_J_kg=[float(mn.min()),float(mx.max())])

def foam(path,body,cls='dictionary'):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(f'FoamFile {{ version 2.0; format ascii; class {cls}; object {path.name}; }}\n'+body+'\n',encoding='utf-8',newline='\n')

def cloud_dictionary(o, transient):
    o = replace(o, liquid=clean_liquid_name(o.liquid))
    text=(Path(__file__).parent/'case_templates/sprayCloudProperties').read_text(encoding='utf-8')
    text=text.replace('CH3OH',o.liquid).replace('active false;',f'active {str(o.cloud_active).lower()};')
    hybrid = o.solver == 'simpleSprayFGMFOAM'
    transient = transient or hybrid
    if hybrid:
        text=text.replace('cellValueSourceCorrection off;', 'allowSteadyCarrierTransient true; cellValueSourceCorrection off;')
    text=text.replace('transient no;',f'transient {"yes" if transient else "no"};')
    text=text.replace('T0 300;',f'T0 {o.liquid_temperature};')
    if transient or o.parcel_radiation: text=text.replace('explicit .5','explicit 1').replace('semiImplicit .5','semiImplicit 1')
    if o.cloud_active:
        text=text.replace('injectionModels {}',f'''injectionModels {{ injector {{
type coneInjection; SOI 0; massFlowRate constant {o.mass_flow}; massTotal {o.mass_flow if hybrid else o.mass_flow*o.duration};
parcelBasisType mass; positionAxis ((({vector(o.position)}) ({vector(o.direction)})));
duration {o.duration}; parcelsPerInjector 100; flowRateProfile constant 1;
Umag constant {o.speed}; thetaInner constant 0; thetaOuter constant 3;
sizeDistribution {{ type fixedValue; fixedValueDistribution {{ value {o.diameter}; }} }}
}} }}''')
    if o.parcel_radiation:
        text=text.replace('radiation off;','radiation on;').replace('p cell;','p cell; G cell;')
        text=text.replace('constantVolume false;',f'constantVolume false; epsilon0 {o.emissivity}; f0 1;')
    # Support both native runtime viscosity names; these are dictionary keys.
    text=re.sub(r'thermo:mu\s+cell;', 'thermo:mu cell; thermo_mu cell;', text)
    return text

def build_stage(source,stage,o):
    o = replace(o, liquid=clean_liquid_name(o.liquid))
    cht,spray=validate_options(o); summary=validate_table(source,o)
    rel=Path('constant')/o.region if cht else Path('constant'); dest=stage/rel
    prepare_table(source,dest,o.mechanism or None)
    # The source metadata records the exact mechanism used for this export.
    if spray:
        prepare_carrier(dest, liquid_name=o.liquid)
        summary['carrier_conservation']=json.loads((dest/'fgmCarrierThermo.json').read_text(encoding='utf-8'))['conservation']
        carrier=(dest/'fgmCarrierThermo').read_text()
        compatible=re.search(r'compatibleVapors\s*\(([^)]*)\)',carrier)[1].split()
        if o.liquid not in compatible:
            raise ValueError(f'Sıvı {o.liquid} tabloyla uyumlu değil. Uyumlu buharlar: {compatible}')
        (dest/'sprayCloudProperties').write_text(cloud_dictionary(o,o.solver=='sprayFGMFoam'),encoding='utf-8',newline='\n')
    foam(dest/'fgmProperties',f'table "{rel.as_posix()}/fgmTable";\nSct {o.sct}; varianceDissipation {o.variance_dissipation};')
    foam(dest/'thermophysicalProperties',f'referencePressure {o.pressure}; relativePressureTolerance {o.pressure_tolerance}; enforcePressureTolerance {"yes" if o.enforce_pressure_tolerance else "no"}; dpdt {"no" if "Simple" in o.solver or o.solver=="simpleSprayFGMFOAM" else "yes"};\n'+(f'liquids {{ {o.liquid}; }} solids {{}}' if spray else ''))
    foam(dest/'turbulenceProperties','simulationType laminar;' if o.turbulence=='laminar' else f'simulationType RAS; RAS {{ RASModel {o.turbulence}; turbulence on; printCoeffs on; {o.turbulence}Coeffs {{ Prt .85; }} }}')
    gas=f'''constantAbsorptionEmissionCoeffs {{
absorptivity [0 -1 0 0 0 0 0] {o.absorption}; emissivity [0 -1 0 0 0 0 0] {o.emission};
E [1 -1 -3 0 0 0 0] 0; }}'''
    rad='radiation off; radiationModel none;'
    if o.radiation:
        rad='radiation on; radiationModel P1; solverFreq 1; scatterModel none; sootModel none;\n'
        if o.parcel_radiation:
            rad+='absorptionEmissionModel binaryAbsorptionEmission; binaryAbsorptionEmissionCoeffs { model1 { absorptionEmissionModel constantAbsorptionEmission; '+gas+' } model2 { absorptionEmissionModel cloudAbsorptionEmission; cloudAbsorptionEmissionCoeffs { cloudNames (sprayCloud); } } }'
        else: rad+='absorptionEmissionModel constantAbsorptionEmission; '+gas
    foam(dest/'radiationProperties',rad)
    if spray or cht: foam(stage/'constant/g',f'dimensions [0 1 -2 0 0 0 0]; value ({vector(o.gravity)});','uniformDimensionedVectorField')
    libs=['libFGMTable.so','libFGMCombustion.so','libFGMThermo.so']
    if spray: libs+=['libfgmLagrangian.so']
    if cht: libs+=['libfgmThermalCoupling.so']
    if o.turbulence=='fgmEWTKEpsilon': libs+=['libfgmEnhancedWallTreatment.so']
    if o.radiation: libs+=['libradiationModels.so']
    if o.platform=='windows':libs=[lib.replace('.so','.dll') for lib in libs]
    requirements=['0: Zmean, Zvar, fiziksel C, mutlak ha, T, p, U, alphat alanları gerekli.',
                  'ha oluşum entalpisini içerir; tablo h sınırlarını ve basınç toleransını aşmayın.',
                  'Sabit ha sınırında T calculated olmalı. Mesh ve sınır koşulları otomatik değiştirilmedi.',
                  'system: solver uyumlu SIMPLE/PIMPLE, fvSchemes ve fvSolution gerekli.']
    if spray: requirements+=['0/Ydefault.carrier gerekli. Sıvı adı OpenFOAM v2106 liquidProperties seçicisinde bulunmalı; yerel OpenFOAM kurulumu Python tarafından doğrulanmaz.',
        'Enjeksiyon konumunu mesh içinde kontrol edin; coneInjection 100 parcelsPerInjector, 3 derece dış açı kullanır.']
    if cht: requirements+=['constant/regionProperties içinde seçilen akışkan bölgesi, katı bölgeleri ve mappedWall eşleşmeleri tanımlanmalı.',
        'Katı thermo verileri mevcut case tarafından sağlanmalı. Arayüz T: compressible::fgmCoupledTemperature; ha: fgmCoupledEnthalpy.']
    if o.turbulence!='laminar': requirements+=['0/k, epsilon, nut gerekli; fvSchemes: wallDist { method meshWave; }.']
    if o.turbulence=='fgmEWTKEpsilon': requirements+=['Duvar: U noSlip; k/epsilon zeroGradient; nut fgmEWTNutWallFunction; alphat fgmEWTAlphatWallFunction (Prt .85).']
    elif o.turbulence=='kEpsilon': requirements+=['Duvar: k kqRWallFunction; epsilon epsilonWallFunction; nut nutkWallFunction; alphat compressible::alphatWallFunction.']
    if o.radiation: requirements+=['0/G ve fvSolution G çözücü girdisi gerekli (örnek: solver PCG; preconditioner DIC; tolerance 1e-10; relTol 0;). Duvar G koşullarını (ör. MarshakRadiation) fiziksel emissivity ile tanımlayın; CHT radyatif arayüz qr/qrNbr ayarlarını kontrol edin.']
    summary.update(solver=o.solver,region=o.region,libraries=libs,required_actions=requirements,options=asdict(o))
    foam(dest/'fgmControlDict.inc','libs ('+' '.join('"'+x+'"' for x in libs)+');')
    (dest/'fgmCaseReport.json').write_text(json.dumps(summary,indent=2,ensure_ascii=False),encoding='utf-8')
    (dest/'FGM_CASE_README.txt').write_text('OpenFOAM v2106 case hazırlığı\n\n'+ '\n'.join(requirements)+
        '\n\ncontrolDict libs listesine ekleyin (mevcut listeyle birleştirin):\n'+' '.join(libs)+
        ('\nWindows case dosyaları hazırlandı. Hesaplama için ilgili FGM solverları ve DLL kütüphaneleri ayrı olarak kurulmalıdır; tablo üretici paketi bunları içermez.\n' if o.platform=='windows' else '\n.so dosyaları constant içine konmaz. Proje openfoam/Allwmake ile Linux üzerinde derleyin ve env.sh yükleyin.\n'),encoding='utf-8')
    return summary

def export_case(source, case, options, dry_run=False, solids=None,write_case_files=False,boundary_setup=None):
    source,case=Path(source).resolve(),Path(case).resolve()
    with tempfile.TemporaryDirectory(prefix='fgm-case-') as tmp:
        stage=Path(tmp); report=build_stage(source,stage,options)
        solid_names=set()
        for material in solids or []:
            name=material['region']
            if not options.solver.startswith('cht') or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*',name) or name==options.region or name in solid_names:
                raise ValueError('Katı bölge adı geçersiz, tekrarlanıyor veya akışkan bölgesiyle aynı.')
            solid_names.add(name)
            values={k:float(material[k]) for k in ('rho','Cp','kappa','Hf','molWeight')}
            if any(not np.isfinite(x) or (k!='Hf' and x<=0) for k,x in values.items()):raise ValueError('Katı rho, Cp, kappa ve molWeight pozitif/sonlu; Hf sonlu olmalı.')
            foam(stage/'constant'/name/'thermophysicalProperties',
                 'thermoType { type heSolidThermo; mixture pureMixture; transport constIso; thermo hConst; equationOfState rhoConst; specie specie; energy sensibleEnthalpy; }\n'
                 +f"mixture {{ specie {{ molWeight {values['molWeight']}; }} equationOfState {{ rho {values['rho']}; }} thermodynamics {{ Cp {values['Cp']}; Hf {values['Hf']}; }} transport {{ kappa {values['kappa']}; }} }}")
        report['solid_regions']=sorted(solid_names)
        report['destination']=str(case);report['dry_run']=dry_run
        if write_case_files:
            from case_initial_files import create_initial_files
            create_initial_files(stage,case,options,report,solid_names)
            if boundary_setup:
                from case_boundary import write_boundaries
                write_boundaries(stage,case,options,report,boundary_setup)
        from solver_input_contract import verify_generated_inputs
        report['input_contract']=verify_generated_inputs(stage,options,sorted(solid_names))
        if write_case_files:
            report['input_contract']['initial_and_system_files']=report['case_setup']['created']
            report['input_contract']['external_case_inputs']=['Mesh ve gerçek patch sınır koşulları; CHT arayüz eşleşmeleri; mevcut dosyalarla solver/libs uyumu; fiziksel başlangıç ve çalışma ayarlarının kontrolü.']
        if solid_names:
            report['required_actions']=[line.replace('Katı thermo verileri mevcut case tarafından sağlanmalı.','Katı thermo dosyaları kullanıcı malzeme verileriyle oluşturuldu.') for line in report['required_actions']]
            dest=stage/'constant'/options.region
            (dest/'fgmCaseReport.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8')
            readme=dest/'FGM_CASE_README.txt'
            readme.write_text(readme.read_text(encoding='utf-8').replace('Katı thermo verileri mevcut case tarafından sağlanmalı.','Katı thermo dosyaları oluşturuldu: '+', '.join(sorted(solid_names))+'.'),encoding='utf-8')
        (stage/'constant'/options.region/'fgmCaseReport.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8')
        if write_case_files:
            (stage/'constant'/options.region/'FGM_CASE_README.txt').write_text('\n'.join(report['required_actions']),encoding='utf-8')
        files=sorted(p.relative_to(stage) for p in stage.rglob('*') if p.is_file())
        for rel in files:
            target=(case/rel).resolve()
            if not target.is_relative_to(case): raise ValueError('Case dışına yönlenen bağlantı reddedildi')
            if target==source or source in target.parents: raise ValueError('Kaynak PDF klasörünün üzerine yazılamaz')
            if target.exists() and not target.is_file(): raise ValueError(f'Dosya hedefi klasör: {target}')
        existing=[rel for rel in files if (case/rel).exists()]
        report['files']=[p.as_posix() for p in files];report['conflicts']=[p.as_posix() for p in existing]
        if dry_run:return report
        if existing and not options.overwrite: raise FileExistsError('Dosyalar mevcut; üzerine yazmayı seçin: '+', '.join(report['conflicts']))
        backup=case/'fgm-backups'/(datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:8])
        if not backup.resolve().is_relative_to(case):
            raise ValueError('Yedekleme yolu case dışına yönleniyor')
        rollback=stage/'rollback';written=[]
        for rel in existing:
            p=rollback/rel;p.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(case/rel,p)
            if options.backup:
                b=backup/rel;b.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(case/rel,b)
        try:
            for rel in files:
                p=case/rel;p.parent.mkdir(parents=True,exist_ok=True)
                written.append(rel);shutil.copyfile(stage/rel,p)
        except Exception:
            for rel in reversed(written):
                p=case/rel
                if (rollback/rel).exists():shutil.copyfile(rollback/rel,p)
                elif p.exists():p.unlink()
            raise
        report['backup']=str(backup) if existing and options.backup else None
        return report
