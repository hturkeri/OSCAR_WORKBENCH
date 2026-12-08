"""Mesh-independent initial fields and numerical dictionaries for FGM cases."""
from pathlib import Path
import numpy as np
from case_boundary_examples import boundary_examples

def create_initial_files(stage,case,o,report,solid_names):
    from openfoam_case import foam
    stage,case=Path(stage),Path(case);cht=o.solver.startswith('cht')
    spray='Spray' in o.solver or o.solver=='sprayFGMFoam'
    steady=o.solver in ('simpleSprayFGMFOAM','chtMultiRegionSimpleSprayFGMFoam')
    solids=set(solid_names)
    if cht:
        solids.update(p.parent.name for p in (case/'constant').glob('*/thermophysicalProperties')
            if p.parent.name!=o.region and 'heSolidThermo' in p.read_text(encoding='utf-8'))
        if not solids:raise ValueError('CHT case için en az bir katı bölgenin malzeme verilerini girin veya mevcut katı thermo dosyalarını seçin.')
    base=stage/'constant'/o.region
    with np.load(base/'table.npz',allow_pickle=False) as d:
        row=d['values'][0,0,0,int(np.argmin(abs(d['eta'])))];names=list(d['columns'])
        temperature=float(row[names.index('T_K')]);enthalpy=float(row[names.index('h_J_kg')]);progress=float(row[names.index('C')])
        streams=[]
        for i in (0,-1):
            r=d['values'][i,0,0,int(np.argmin(abs(d['eta']))) ]
            streams.append(dict(Zmean=0 if i==0 else 1,Zvar=0,
                C=float(r[names.index('C')]),ha=float(r[names.index('h_J_kg')]),T=float(r[names.index('T_K')])))
    made=[];preserved=[]
    def write(rel,body,cls='dictionary'):
        rel=Path(rel)
        # Existing mesh-specific conditions and numerical setup are never silently replaced.
        if (case/rel).is_file():preserved.append(rel.as_posix());return
        foam(stage/rel,body,cls);made.append(rel.as_posix())
    def field(region,name,dim,value,bc='zeroGradient',vector=False):
        write(Path('0')/region/name,f'dimensions [{dim}];\ninternalField uniform {value};\n'
            '// Example patch names: match these entries to constant/polyMesh/boundary.\n'
            'boundaryField {\n'+boundary_examples(o,region,name,value,streams,solids)+'\n}',
            'volVectorField' if vector else 'volScalarField')
    scalars={'Zmean':('0 0 0 0 0 0 0',0),'Zvar':('0 0 0 0 0 0 0',0),
        'C':('0 0 0 0 0 0 0',progress),'ha':('0 2 -2 0 0 0 0',enthalpy),
        'T':('0 0 0 1 0 0 0',temperature),'p':('1 -1 -2 0 0 0 0',o.pressure),
        'alphat':('1 -1 -1 0 0 0 0',0)}
    # CHT FGM solvers solve p_rgh (chtMultiRegionFoam); p is updated from p_rgh+rho*gh.
    if cht:scalars['p_rgh']=('1 -1 -2 0 0 0 0',o.pressure)
    if spray:scalars['Ydefault.carrier']=('0 0 0 0 0 0 0',0)
    if o.turbulence!='laminar':scalars.update(k=('0 2 -2 0 0 0 0',1e-6),epsilon=('0 2 -3 0 0 0 0',1e-6),nut=('0 2 -1 0 0 0 0',0))
    if o.radiation:scalars['G']=('1 0 -3 0 0 0 0',4*5.670374419e-8*temperature**4)
    for name,(dim,value) in scalars.items():field(o.region,name,dim,f'{value:.17g}','calculated' if name in ('T','alphat','nut','Ydefault.carrier') else 'zeroGradient')
    field(o.region,'U','0 1 -1 0 0 0 0','(0 0 0)','fixedValue',True)
    def numerics(region,solid=False):
        scheme='steadyState' if steady else 'Euler';algorithm='SIMPLE' if steady else 'PIMPLE'
        divs=' '.join(f'div(phi,{n}) Gauss upwind;' for n in ('U','Zmean','Zvar','C','ha','K','k','epsilon'))
        write(Path('system')/region/'fvSchemes',f'ddtSchemes {{ default {scheme}; }}\ngradSchemes {{ default Gauss linear; }}\n'
            f'divSchemes {{ default none; {divs} div(((rho*nuEff)*dev2(T(grad(U))))) Gauss linear; div((muEff*dev2(T(grad(U))))) Gauss linear; }}\n'
            'laplacianSchemes { default Gauss linear corrected; }\ninterpolationSchemes { default linear; }\nsnGradSchemes { default corrected; }\nfluxRequired { default no; p; p_rgh; }\nwallDist { method meshWave; }')
        write(Path('system')/region/'fvSolution','solvers { "(p|p_rgh)(Final)?" { solver GAMG; smoother GaussSeidel; tolerance 1e-8; relTol 0; }\n'
            '"(U|Zmean|Zvar|C|ha|h|rho|k|epsilon)(Final)?" { solver smoothSolver; smoother symGaussSeidel; tolerance 1e-8; relTol 0; }\n'
            '"G(Final)?" { solver PCG; preconditioner DIC; tolerance 1e-10; relTol 0; } }\n'
            f'{algorithm} {{ nOuterCorrectors 2; nCorrectors 2; nNonOrthogonalCorrectors 0; momentumPredictor yes; pRefCell 0; pRefValue {o.pressure}; }}\n'
            'relaxationFactors { fields { p '+('.3' if steady else '1')+'; p_rgh '+('.3' if steady else '1')+'; } equations { ".*" '+('.5' if steady else '1')+'; } }')
        write(Path('system')/region/'decomposeParDict','numberOfSubdomains 1; method scotch;')
    numerics(o.region)
    if cht:
        write('constant/regionProperties',f'regions ( fluid ({o.region}) solid ( '+ ' '.join(sorted(solids))+' ) );')
        for region in sorted(solids):
            field(region,'T','0 0 0 1 0 0 0',f'{temperature:.17g}');numerics(region,True)
            write(Path('constant')/region/'radiationProperties','radiation off; radiationModel none;')
        write('system/decomposeParDict','numberOfSubdomains 1; method scotch;')
        # Region coupling iterations, read like chtMultiRegion(Simple)Foam.
        write('system/fvSolution','SIMPLE { energyCoupling { iterations 0; } }' if steady
            else 'PIMPLE { nOuterCorrectors 3; energyCoupling { iterations 0; } }')
    physical_time = not steady or o.solver == 'simpleSprayFGMFOAM'
    write('system/controlDict',f'application {o.solver};\nstartFrom startTime; startTime 0; stopAt endTime;\n'
        f'endTime {.001 if physical_time else 1000}; deltaT {1e-6 if physical_time else 1}; writeControl timeStep; writeInterval {100 if steady else 10};\n'
        'purgeWrite 0; writeFormat ascii; writePrecision 12; runTimeModifiable true; adjustTimeStep no;\n'
        'libs ('+' '.join('"'+lib+'"' for lib in report['libraries'])+');')
    write('system/FGM_BOUNDARY_SETUP.txt','// This file is guidance, not an OpenFOAM dictionary include.\n'
        '// No mesh is generated. Review all 0/* boundaryField entries for your actual patches.\n'
        '// empty, wedge, cyclic and mapped interfaces require their matching boundary types.\n'
        '// Example patches: inlet (oxidizer), oxidizerInlet, fuelInlet, outlet, walls, symmetryPlane, frontAndBack.\n'
        '// Inlet velocity (1 0 0) m/s, k=epsilon=1e-6 and wall emissivity=1 are EXAMPLES, not case-specific inputs.\n'
        '// Remove unused entries and rename used entries to your mesh. frontAndBack requires empty mesh patches.\n'
        '// Fluid walls are no-slip and adiabatic (ha zeroGradient, T calculated); RAS walls use selected wall functions.\n'
        '// CHT fluid to_<solid> and solid to_<fluid> require mappedWall mesh patches with reciprocal sampleRegion/samplePatch.\n'
        '// CHT T uses compressible::fgmCoupledTemperature (fluidThermo/solidThermo); fluid ha uses fgmCoupledEnthalpy.\n'
        '// Solid outerWall is adiabatic; fixedTemperatureWall is fixed at the initial temperature.\n'
        '// Set inlet/outlet velocities, pressures, Zmean/Zvar/C/ha, turbulence wall functions and radiation BCs.\n'
        '// Solid volume radiation defaults to off; configure material optical properties if needed.\n'
        '// Existing 0/system/regionProperties files were preserved; merge solver and library settings if necessary.')
    report['case_setup']=dict(created=made,preserved=preserved,initial_state=dict(Zmean=0,Zvar=0,C=progress,T=temperature,ha=enthalpy,p=o.pressure),
        boundary_conditions='Named solver/model-specific examples: mesh-specific review required',solid_regions=sorted(solids),inlet_states=streams)
    report['required_actions']=[
        '0 ve system başlangıç dosyaları oluşturuldu; mevcut dosyalar korundu. Seçilen solver ve libs girdilerini mevcut controlDict ile karşılaştırın.',
        'Mesh oluşturun/aktarınız. 0 sınır koşullarını gerçek patch türlerine ve fiziksel giriş/çıkış koşullarına göre düzenleyin.',
        'CHT arayüz eşleşmeleri, türbülans duvar fonksiyonları ve radyasyon sınır koşulları otomatik belirlenmez.',
        'Başlangıç durumu: tablo Z=0, Zseg=0, c=0, eta=0. system/FGM_BOUNDARY_SETUP.txt dosyasını okuyun.']
    return made
