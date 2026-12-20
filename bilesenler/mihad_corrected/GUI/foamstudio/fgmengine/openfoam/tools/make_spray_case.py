"""Create the small methanol evaporation integration case (not a validated burner)."""
from pathlib import Path
import argparse
import json
import sys
import cantera as ct
sys.path.insert(0, str(Path(__file__).resolve().parent))
from prepare_spray_thermo import prepare


def make(case):
    case = Path(case)
    cfg = json.loads((case/'constant/tableMetadata.json').read_text(encoding='utf-8'))['source_metadata']['config']
    gas = ct.Solution(cfg['mechanism'])
    gas.TPX = 600.,cfg['pressure'],cfg['oxidizer']
    ha = gas.enthalpy_mass
    if cfg['fuel'] != 'CH3OH:1' or cfg['oxidizer_temperature'] != 600.:
        raise ValueError('This example requires CH3OH:1 and 600 K oxidizer')
    def write(relative, content, kind='dictionary', header=True):
        p=case/relative; p.parent.mkdir(parents=True,exist_ok=True)
        if header:
            content=f'FoamFile {{ version 2.0; format ascii; class {kind}; object {p.name}; }}\n'+content
        p.write_text(content+'\n',encoding='utf-8',newline='\n')
    def field(name, dims, value, inlet='fixedValue', outlet='zeroGradient', wall='zeroGradient', vector=False):
        def patch(typ): return f'{{ type {typ}; value uniform {value}; }}'
        write('0/'+name,f'dimensions [{dims}];\ninternalField uniform {value};\nboundaryField\n{{\n inlet {patch(inlet)}\n outlet {patch(outlet)}\n sides {patch(wall)}\n}}', 'volVectorField' if vector else 'volScalarField')
    field('Zmean','0 0 0 0 0 0 0','0')
    field('Zvar','0 0 0 0 0 0 0','0')
    field('C','0 0 0 0 0 0 0','0')
    field('ha','0 2 -2 0 0 0 0',f'{ha:.17g}')
    field('T','0 0 0 1 0 0 0','600','calculated','calculated','calculated')
    field('p','1 -1 -2 0 0 0 0',str(cfg['pressure']),'zeroGradient','fixedValue')
    field('U','0 1 -1 0 0 0 0','(10 0 0)',wall='slip',vector=True)
    field('k','0 2 -2 0 0 0 0','.01')
    field('epsilon','0 2 -3 0 0 0 0','.1')
    field('nut','0 2 -1 0 0 0 0','0','calculated','calculated','calculated')
    field('alphat','1 -1 -1 0 0 0 0','0','calculated','calculated','calculated')
    # Temporary initialization for the native species mixture; immediately
    # overwritten by the PDF species, including every patch, before tracking.
    field('Ydefault.carrier','0 0 0 0 0 0 0',f'{1/gas.n_species:.17g}','calculated','calculated','calculated')
    write('constant/thermophysicalProperties',f'referencePressure {cfg["pressure"]};\nrelativePressureTolerance .05;\ndpdt no;\nliquids {{ CH3OH; }}\nsolids {{}}')
    write('constant/g','dimensions [0 1 -2 0 0 0 0]; value (0 0 0);','uniformDimensionedVectorField')
    write('constant/fgmProperties','table "constant/fgmTable";\nSct .7;\nvarianceDissipation 2;')
    write('constant/turbulenceProperties','simulationType RAS;\nRAS { RASModel kEpsilon; turbulence on; printCoeffs on; }')
    write('system/controlDict','application simpleSprayFGMFOAM;\nstartFrom startTime; startTime 0;\nstopAt endTime; endTime 20; deltaT 1;\nwriteControl timeStep; writeInterval 10;\nwriteFormat ascii; writePrecision 12; writeCompression off;\ntimeFormat general; timePrecision 8; runTimeModifiable true;')
    write('system/blockMeshDict','''scale 1;
vertices ((0 -.005 -.005) (.1 -.005 -.005) (.1 .005 -.005) (0 .005 -.005)
          (0 -.005 .005) (.1 -.005 .005) (.1 .005 .005) (0 .005 .005));
blocks (hex (0 1 2 3 4 5 6 7) (20 4 4) simpleGrading (1 1 1));
edges ();
boundary
(
 inlet { type patch; faces ((0 4 7 3)); }
 outlet { type patch; faces ((1 2 6 5)); }
 sides { type wall; faces ((0 1 5 4) (3 7 6 2) (0 3 2 1) (4 5 6 7)); }
);
mergePatchPairs ();''')
    write('system/fvSchemes','''ddtSchemes { default steadyState; }
gradSchemes { default Gauss linear; }
divSchemes {
 default none;
 div(phi,U) Gauss upwind; div(phi,Zmean) Gauss upwind;
 div(phi,Zvar) Gauss upwind; div(phi,C) Gauss upwind;
 div(phi,ha) Gauss upwind; div(phi,K) Gauss upwind;
 div(phi,k) Gauss upwind; div(phi,epsilon) Gauss upwind;
 div(((rho*nuEff)*dev2(T(grad(U))))) Gauss linear;
}
laplacianSchemes { default Gauss linear corrected; }
interpolationSchemes { default linear; }
snGradSchemes { default corrected; }
wallDist { method meshWave; }''')
    write('system/fvSolution','''solvers {
 p { solver GAMG; tolerance 1e-10; relTol .01; smoother GaussSeidel; }
 "(U|Zmean|Zvar|C|ha|k|epsilon)" { solver smoothSolver; smoother symGaussSeidel; tolerance 1e-10; relTol .01; }
}
SIMPLE { nNonOrthogonalCorrectors 0; consistent no; transonic no; }
relaxationFactors { fields { p .3; rho .7; } equations { ".*" .5; } }''')
    write('system/decomposeParDict','numberOfSubdomains 2; method simple;\nsimpleCoeffs { n (2 1 1); delta .001; }')
    write('constant/sprayCloudProperties','''solution
{
 active true; coupled true; transient no; cellValueSourceCorrection off;
 maxCo .3; calcFrequency 1; maxTrackTime .02;
 sourceTerms { resetOnStartup true; schemes { rho explicit .5; U semiImplicit .5; Yi explicit .5; h semiImplicit .5; radiation explicit .5; } }
 interpolationSchemes { rho cell; U cellPoint; thermo:mu cell; T cell; Cp cell; kappa cell; fgm_cp_J_kg_K cell; fgm_lambda_W_m_K cell; p cell; }
 integrationSchemes { U Euler; T analytical; }
}
constantProperties { T0 300; rho0 790; Cp0 2500; constantVolume false; }
subModels
{
 particleForces { sphereDrag; }
 injectionModels
 {
  injector
  {
   type coneInjection; SOI 0; massFlowRate constant 1e-7; parcelBasisType mass;
   positionAxis (((.002 .0001 .0001) (1 0 0)));
   duration 1; parcelsPerInjector 20; flowRateProfile constant 1;
   Umag constant 10; thetaInner constant 0; thetaOuter constant 3;
   sizeDistribution { type fixedValue; fixedValueDistribution { value 2e-5; } }
  }
 }
 dispersionModel none; patchInteractionModel standardWallInteraction;
 heatTransferModel RanzMarshall; compositionModel singlePhaseMixture;
 phaseChangeModel liquidEvaporation; surfaceFilmModel none;
 atomizationModel none; breakupModel none; stochasticCollisionModel none; radiation off;
 standardWallInteractionCoeffs { type escape; }
 RanzMarshallCoeffs { BirdCorrection true; }
 singlePhaseMixtureCoeffs { phases (liquid { CH3OH 1; }); }
 liquidEvaporationCoeffs { enthalpyTransfer enthalpyDifference; activeLiquids (CH3OH); }
}
cloudFunctions {}''')
    write('Allrun','''#!/bin/bash
set -eo pipefail
cd "$(dirname "$0")"
source ../../env.sh || exit 1
oscar_require_tools blockMesh checkMesh simpleSprayFGMFOAM || exit 1
blockMesh > log.blockMesh 2>&1
checkMesh > log.checkMesh 2>&1
simpleSprayFGMFOAM > log.simpleSprayFGMFOAM 2>&1''',header=False)
    prepare(case/'constant')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('case',type=Path)
    make(parser.parse_args().case)
