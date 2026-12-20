"""Closed, reflecting box: pure radiative gas/droplet exchange verification."""
from pathlib import Path
import json
import math
import re
import shutil
from make_cht_benchmarks import ROOT,write,field,table

BASE=ROOT/'tutorials/parcelRadiationValidation'


def seed_cloud(case,tp,tg,epsilon):
    """Two stationary parcels on this exact 2x1x1 mesh, present at t=0.

    Seed geometry was written by v2412. Reset thermodynamic and history fields;
    avoid the native instantaneous-injection first-step double tracking.
    """
    folder=case/'0/lagrangian/sprayCloud'
    shutil.copytree(ROOT/'tools/parcelRadiationSeed',folder,dirs_exist_ok=True)
    rho=73.952936/.27192**(1+(1-tp/512.58)**.2331)
    cp=3358.09250358904-11.8781599151114*tp+.0305536483365583*tp**2
    mass=rho*math.pi/6*1e-12
    for name,val in dict(T=tp,rho=rho,Cp=cp,d=1e-4,d0=1e-4,dTarget=1e-4,
                         nParticle=100,age=0,mass0=mass,ms=0,tc=0,tMom=0,tTurb=0).items():
        path=folder/name;text=path.read_text()
        text=re.sub(r'\n\s*2\s*(?:\{[^{}]*\}|\([^()]*\))',f'\n2{{{val:.16g}}}',text)
        path.write_text(text.replace('0.002/lagrangian','0/lagrangian'),newline='\n')
    path=case/'constant/sprayCloudProperties'
    path.write_text(path.read_text().replace('SOI 0;', 'SOI 1;'),newline='\n')
    sigma=2*math.pi**5*1.38065e-23**4/(15*6.62607e-34**3*2.99792e8**2)
    ap=epsilon*200*math.pi/4*1e-8/1e-6
    g=4*sigma*(10*tg**4+ap*tp**4)/(10+ap)
    path=case/'0/G'
    path.write_text(re.sub(r'internalField uniform [^;]+;',f'internalField uniform {g:.16g};',path.read_text()),newline='\n')


def radiation_dictionary():
    return '''radiation on; radiationModel P1; solverFreq 1;
absorptionEmissionModel binaryAbsorptionEmission;
binaryAbsorptionEmissionCoeffs {
 model1 {
  absorptionEmissionModel constantAbsorptionEmission;
  constantAbsorptionEmissionCoeffs {
   absorptivity [0 -1 0 0 0 0 0] 10;
   emissivity [0 -1 0 0 0 0 0] 10;
   E [1 -1 -3 0 0 0 0] 0;
  }
 }
 model2 {
  absorptionEmissionModel cloudAbsorptionEmission;
  cloudAbsorptionEmissionCoeffs { cloudNames (sprayCloud); }
 }
}
scatterModel none; sootModel none;
'''


def make(name,tp,epsilon=.8,dt=.002,tg=350):
    case=BASE/name
    if case.exists():raise FileExistsError(case)
    write(case/'system/controlDict',f'''application sprayFGMFoam;
startFrom startTime; startTime 0; stopAt endTime; endTime .1; deltaT {dt};
writeControl timeStep; writeInterval 10; writeFormat ascii; writePrecision 14;
runTimeModifiable false; adjustTimeStep no; maxCo 1;
libs ("libfgmLagrangian.so");''')
    write(case/'system/blockMeshDict','''scale 1;
vertices ((0 0 0) (.01 0 0) (.01 .01 0) (0 .01 0)
          (0 0 .01) (.01 0 .01) (.01 .01 .01) (0 .01 .01));
blocks (hex (0 1 2 3 4 5 6 7) (2 1 1) simpleGrading (1 1 1)); edges ();
boundary (walls { type wall; faces ((0 4 7 3) (1 2 6 5) (0 1 5 4) (3 7 6 2) (0 3 2 1) (4 5 6 7)); });
mergePatchPairs ();''')
    write(case/'system/fvSchemes','''ddtSchemes { default Euler; }
gradSchemes { default Gauss linear; } divSchemes { default Gauss linear; }
laplacianSchemes { default Gauss linear corrected; }
interpolationSchemes { default linear; } snGradSchemes { default corrected; }
fluxRequired { default no; p; }''')
    write(case/'system/fvSolution','''solvers {
 "(p|pFinal)" { solver PCG; preconditioner DIC; tolerance 1e-12; relTol 0; }
 "(G|U|Zmean|Zvar|C|ha|rho)(Final)?" { solver smoothSolver; smoother symGaussSeidel; tolerance 1e-12; relTol 0; }
}
PIMPLE { nOuterCorrectors 12; nCorrectors 2; nNonOrthogonalCorrectors 0; momentumPredictor yes; }
relaxationFactors { equations { ".*" 1; } }''')
    write(case/'constant/g','dimensions [0 1 -2 0 0 0 0]; value (0 0 0);','uniformDimensionedVectorField')
    write(case/'constant/thermophysicalProperties','referencePressure 101325; relativePressureTolerance .05; dpdt yes; liquids { CH3OH; } solids {}')
    write(case/'constant/fgmProperties','table "constant/fgmTable"; Sct .7; varianceDissipation 2;')
    table(case/'constant')
    write(case/'constant/turbulenceProperties','simulationType laminar;')
    write(case/'constant/radiationProperties',radiation_dictionary())
    sigma=2*math.pi**5*1.38065e-23**4/(15*6.62607e-34**3*2.99792e8**2)
    for name,dims,value in [('T','[0 0 0 1 0 0 0]',tg),('ha','[0 2 -2 0 0 0 0]',1000*tg),
        ('p','[1 -1 -2 0 0 0 0]',101325),('G','[1 0 -3 0 0 0 0]',4*sigma*tg**4),
        ('Zmean','[0 0 0 0 0 0 0]',0),('Zvar','[0 0 0 0 0 0 0]',0),('C','[0 0 0 0 0 0 0]',0),
        ('Ydefault.carrier','[0 0 0 0 0 0 0]',.5)]:
        field(case/'0'/name,dims,value,{'walls':'type zeroGradient;'})
    field(case/'0/U','[0 1 -1 0 0 0 0]','(0 0 0)',{'walls':'type fixedValue; value uniform (0 0 0);'},True)
    field(case/'0/alphat','[1 -1 -1 0 0 0 0]',0,{'walls':'type calculated; value uniform 0;'})
    write(case/'constant/injectionPositions','2\n((.0025 .005 .005) (.0075 .005 .005))','vectorField')
    cp=3358.09250358904-11.8781599151114*tp+.0305536483365583*tp**2
    write(case/'constant/sprayCloudProperties',f'''solution {{
 active true; coupled true; transient yes; cellValueSourceCorrection off;
 maxCo .3; calcFrequency 1;
 sourceTerms {{ resetOnStartup true; schemes {{ rho explicit 1; U semiImplicit 1; Yi explicit 1; h semiImplicit 1; radiation explicit 1; }} }}
 interpolationSchemes {{ rho cell; U cell; thermo:mu cell; T cell; Cp cell; kappa cell;
  fgm_cp_J_kg_K cell; fgm_lambda_W_m_K cell; p cell; G cell; }}
 integrationSchemes {{ U Euler; T Euler; }}
}}
constantProperties {{ T0 {tp}; rho0 790; Cp0 {cp}; constantVolume true; epsilon0 {epsilon}; f0 1; }}
subModels {{
 particleForces {{}}
 injectionModels {{ initial {{ type manualInjection; SOI 0; positionsFile injectionPositions;
  parcelBasisType fixed; nParticle 100; massTotal 1e-7; U0 (0 0 0);
  sizeDistribution {{ type fixedValue; fixedValueDistribution {{ value 1e-4; }} }}
 }} }}
 dispersionModel none; patchInteractionModel standardWallInteraction;
 heatTransferModel RanzMarshall; compositionModel singlePhaseMixture;
 phaseChangeModel none; surfaceFilmModel none; atomizationModel none;
 breakupModel none; stochasticCollisionModel none; radiation on;
 standardWallInteractionCoeffs {{ type rebound; e 1; mu 0; }}
 RanzMarshallCoeffs {{ BirdCorrection false; a 0; b 0; }}
 singlePhaseMixtureCoeffs {{ phases (liquid {{ CH3OH 1; }}); }}
}}
cloudFunctions {{}}
''')
    (case/'initial_state.json').write_text(json.dumps(dict(Tgas=tg,Tparcel=tp,epsilon=epsilon,dt=dt,
        diameter=1e-4,nParticle=100,parcels=2,volume=1e-6,gasAbsorption=10),indent=2))
    seed_cloud(case,tp,tg,epsilon)
    (case/'Allrun').write_text('''#!/bin/bash
set -e
cd "$(dirname "$0")"
source ../../../env.sh || exit 1
oscar_require_tools blockMesh sprayFGMFoam || exit 1
blockMesh > log.mesh 2>&1
sprayFGMFoam > log.solver 2>&1
''',newline='\n')
    print(case)


if __name__=='__main__':
    for args in [('heating',300),('cooling',330,.8,.002,300),('equilibrium',325,.8,.002,325),('transparent',300,0),('heatingFine',300,.8,.001)]:
        make(*args)
