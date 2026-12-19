"""Matched inert two-layer CHT benchmarks; no chemistry or droplets.

The synthetic table deliberately matches a constant-Cp ideal gas. It is a
numerical verification fixture, not a combustion/spray production manifold.
"""
from pathlib import Path
import sys
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from pdf_table import export_foam

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'tutorials'/'chtBenchmarks'
R=8314.46261815324/28.0134

def write(path, body, cls='dictionary', obj=None):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(f'FoamFile {{ version 2.0; format ascii; class {cls}; object {obj or path.name}; }}\n'+body+'\n',newline='\n')

def field(path, dims, val, patches, vector=False):
    write(path,f'dimensions {dims};\ninternalField uniform {val};\nboundaryField {{\n'+
          '\n'.join(f'{n} {{ {b} }}' for n,b in patches.items())+'\n}',
          'volVectorField' if vector else 'volScalarField')

def mesh(case, name, n=8):
    fluid=name=='gas';x0,x1=(0,.01) if fluid else (.01,.02)
    vertices=' '.join(f'({x} {y} {z})' for z in (0,.002) for x,y in ((x0,0),(x1,0),(x1,.002),(x0,.002)))
    neighbour='wall' if fluid else 'gas'
    interface='(1 2 6 5)' if fluid else '(0 4 7 3)'
    outside='(0 4 7 3)' if fluid else '(1 2 6 5)'
    write(case/'system'/name/'blockMeshDict',f'''scale 1;
vertices ({vertices});
blocks (hex (0 1 2 3 4 5 6 7) ({n} 1 1) simpleGrading (1 1 1));
edges ();
boundary (
 outside {{ type patch; faces ({outside}); }}
 interface {{ type mappedWall; sampleMode nearestPatchFace; sampleRegion {neighbour}; samplePatch interface; faces ({interface}); }}
 sides {{ type symmetry; faces ((0 1 5 4) (3 7 6 2)); }}
 front {{ type symmetry; faces ((0 3 2 1)); }}
 back {{ type symmetry; faces ((4 5 6 7)); }}
);
mergePatchPairs ();''')

def table(folder):
    eta=np.linspace(-1,1,101)
    names=['T_K','rho_kg_m3','cp_J_kg_K','mu_Pa_s','lambda_W_m_K',
           'omega_c_kg_m3_s','omega_C_kg_m3_s','h_J_kg','C','C_u','C_b',
           'Y_CH3OH','Y_N2','h_ad_J_kg','h_min_J_kg','h_max_J_kg',
           'R_J_kg_K','cv_J_kg_K','hc_J_kg']
    values=np.empty((2,2,2,len(eta),len(names)))
    for i,e in enumerate(eta):
        t=350+100*e
        values[:,:,:,i,:]=[t,101325/(R*t),1000,1e-5,.1,0,0,1000*t,0,0,0,
                           0,1,350000,250000,450000,R,1000-R,298150]
    export_foam(folder/'fgmTable',dict(Zmean=[0,1],Zseg=[0,1],c=[0,1],eta=eta),names,values)
    with (folder/'fgmTable').open('a') as stream: stream.write('\nreferencePressure 101325;\n')
    species=[]
    for name,w in [('CH3OH',32.042),('N2',28.0134)]:
        cp=1000/(8314.46261815324/w)
        species.append(f'''{name} {{ specie {{ molWeight {w}; }}
thermodynamics {{ Tlow 200; Thigh 3000; Tcommon 1000;
lowCpCoeffs ({cp} 0 0 0 0 0 0); highCpCoeffs ({cp} 0 0 0 0 0 0); }}
transport {{ As 1e-6; Ts 100; }} }}''')
    write(folder/'fgmCarrierThermo','''mechanismGasConstant 8314.46261815324;
species (CH3OH N2); tableFields ("Y_CH3OH" "Y_N2");
Zweights (1 0); Cweights (0 0); compatibleVapors (CH3OH);
'''+ '\n'.join(species))

def make(name, transient, fgm, n=8):
    case=BASE/name
    if (case/'constant/gas/polyMesh').exists():
        raise FileExistsError(f'{case}: mesh already exists; use a new benchmark folder')
    solver=('chtMultiRegionReactingFGMFoam' if transient else 'chtMultiRegionSimpleSprayFGMFoam') if fgm else ('chtMultiRegionFoam' if transient else 'chtMultiRegionSimpleFoam')
    end,dt=(.02,.001) if transient else (500,1)
    write(case/'system/controlDict',f'''application {solver}; startFrom startTime; startTime 0;
stopAt endTime; endTime {end}; deltaT {dt}; writeControl timeStep; writeInterval {20 if transient else 500};
purgeWrite 0; writeFormat ascii; writePrecision 14; runTimeModifiable false;
adjustTimeStep no; maxCo 1; maxDi 10; nCouplingCorrectors {12 if transient else 3};
libs ("libfgmThermalCoupling.so");''')
    write(case/'constant/regionProperties','regions (fluid (gas) solid (wall));')
    write(case/'constant/g','dimensions [0 1 -2 0 0 0 0]; value (0 0 0);','uniformDimensionedVectorField')
    control='PIMPLE' if transient else 'SIMPLE'
    write(case/'system/fvSolution',f'{control} {{ nOuterCorrectors 12; energyCoupling {{ iterations 2; }} }}')
    for region in ('gas','wall'):
        mesh(case,region,n)
        write(case/'system'/region/'fvSchemes',f'''ddtSchemes {{ default {'Euler' if transient else 'steadyState'}; }}
gradSchemes {{ default Gauss linear; }}
divSchemes {{ default Gauss linear; div(phi,U) Gauss upwind; div((muEff*dev2(T(grad(U))))) Gauss linear; }}
laplacianSchemes {{ default Gauss linear corrected; }}
interpolationSchemes {{ default linear; }} snGradSchemes {{ default corrected; }}
fluxRequired {{ default no; p; p_rgh; }}''')
        write(case/'system'/region/'fvSolution',f'''solvers {{
 "(p|p_rgh|pFinal|p_rghFinal)" {{ solver GAMG; tolerance 1e-12; relTol 0; smoother GaussSeidel; }}
 "(U|Zmean|Zvar|C|ha|h|rho|k|epsilon)(Final)?" {{ solver smoothSolver; smoother symGaussSeidel; tolerance 1e-11; relTol 0; }}
}}
{control} {{ nOuterCorrectors 1; nCorrectors 2; nNonOrthogonalCorrectors 0;
 momentumPredictor yes; pRefCell 0; pRefValue 101325; frozenFlow false; }}
relaxationFactors {{ fields {{ p {1 if transient else .3}; p_rgh {1 if transient else .3}; rho {1 if transient else .7}; }} equations {{ ".*" {1 if transient else .7}; }} }}''')
        write(case/'system'/region/'decomposeParDict','numberOfSubdomains 2; method simple; simpleCoeffs { n (2 1 1); delta .001; }')
        patches={k:'type symmetry;' for k in ('sides','front','back')}
        method='fluidThermo' if region=='gas' else 'solidThermo'
        typ='compressible::fgmCoupledTemperature' if fgm else 'compressible::turbulentTemperatureCoupledBaffleMixed'
        patches.update(outside=f'type fixedValue; value uniform {400 if region=="gas" else 300};',
                       interface=f'type {typ}; Tnbr T; kappaMethod {method}; value uniform 350;')
        if fgm and region=='gas': patches['outside']='type calculated; value uniform 400;'
        field(case/'0'/region/'T','[0 0 0 1 0 0 0]',350,patches)
    write(case/'constant/wall/thermophysicalProperties','''thermoType { type heSolidThermo; mixture pureMixture;
transport constIso; thermo hConst; equationOfState rhoConst; specie specie; energy sensibleEnthalpy; }
mixture { specie { molWeight 28; } equationOfState { rho 1000; }
thermodynamics { Cp 1000; Hf 0; } transport { kappa 1; } }''')
    field(case/'0/wall/p','[1 -1 -2 0 0 0 0]',101325,{p:('type zeroGradient;' if p in ('outside','interface') else 'type symmetry;') for p in ('outside','interface','sides','front','back')})
    const=case/'constant/gas'
    if fgm:
        write(const/'thermophysicalProperties','referencePressure 101325; relativePressureTolerance .05; dpdt yes; liquids { CH3OH; } solids {}')
        write(const/'fgmProperties','table "constant/gas/fgmTable"; Sct .7; varianceDissipation 2;')
        table(const)
        for name in ('Zmean','Zvar','C','ha'):
            val=350000 if name=='ha' else 0
            pats={k:'type symmetry;' for k in ('sides','front','back')}
            pats['outside']=f'type fixedValue; value uniform {400000 if name=="ha" else 0};'
            pats['interface']=('type fgmCoupledEnthalpy; refValue uniform 350000; refGradient uniform 0; valueFraction uniform .5; value uniform 350000;' if name=='ha' else 'type zeroGradient;')
            field(case/'0/gas'/name,'[0 2 -2 0 0 0 0]' if name=='ha' else '[0 0 0 0 0 0 0]',val,pats)
        cloud=(ROOT/'tutorials/methanolSpray/constant/sprayCloudProperties').read_text()
        start=cloud.index(' injectionModels');stop=cloud.index(' dispersionModel',start)
        cloud=(cloud[:start]+' injectionModels {}\n'+cloud[stop:]).replace('active true;', 'active false;')
        (const/'sprayCloudProperties').write_text(cloud,newline='\n')
        field(case/'0/gas/Ydefault.carrier','[0 0 0 0 0 0 0]',.5,{p:('type zeroGradient;' if p in ('outside','interface') else 'type symmetry;') for p in ('outside','interface','sides','front','back')})
    else:
        write(const/'thermophysicalProperties',f'''thermoType {{ type heRhoThermo; mixture pureMixture; transport const;
thermo hConst; equationOfState perfectGas; specie specie; energy sensibleEnthalpy; }}
mixture {{ specie {{ molWeight 28.0134; }} thermodynamics {{ Cp 1000; Hf 0; Tref 0; }}
transport {{ mu 1e-5; Pr .1; }} }}''')
        write(const/'combustionProperties','combustionModel none;')
    write(const/'turbulenceProperties','simulationType laminar;')
    write(const/'radiationProperties','radiationModel none;')
    pats={k:'type symmetry;' for k in ('sides','front','back')}
    field(case/'0/gas/U','[0 1 -1 0 0 0 0]','(0 0 0)',dict(pats,outside='type pressureInletOutletVelocity; value uniform (0 0 0);',interface='type fixedValue; value uniform (0 0 0);'),True)
    for name in ('p',) if fgm else ('p','p_rgh'):
        field(case/'0/gas'/name,'[1 -1 -2 0 0 0 0]',101325,dict(pats,outside='type fixedValue; value uniform 101325;',interface='type zeroGradient;'))
    field(case/'0/gas/alphat','[1 -1 -1 0 0 0 0]',0,dict(pats,outside='type calculated; value uniform 0;',interface='type calculated; value uniform 0;'))
    (case/'Allrun').write_text(f'''#!/bin/bash
set -e
cd "$(dirname "$0")"
source ../../../env.sh || exit 1
oscar_require_tools blockMesh {solver} || exit 1
blockMesh -region gas > log.mesh.gas 2>&1
blockMesh -region wall > log.mesh.wall 2>&1
{solver} > log.solver 2>&1
''',newline='\n')
    return case

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=BASE)
    parser.add_argument('--cells',type=int,default=8)
    parser.add_argument('--time-step',type=float,default=.001)
    args=parser.parse_args()
    if args.cells<2 or args.time_step<=0 or args.time_step>.02:
        parser.error('cells >= 2 and 0 < time-step <= .02 required')
    BASE=args.output
    for transient in (False,True):
        for fgm in (False,True):
            case=make(('transient' if transient else 'steady')+('_fgm' if fgm else '_reference'),transient,fgm,args.cells)
            if transient:
                p=case/'system/controlDict'
                p.write_text(p.read_text().replace('deltaT 0.001;',f'deltaT {args.time_step};')
                    .replace('writeInterval 20;',f'writeInterval {round(.02/args.time_step)};'),newline='\n')
            print(case)
