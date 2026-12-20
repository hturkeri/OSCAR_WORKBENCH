"""Heated half-channel: fine/coarse EWT and matched constant-property reference.

Run with the project's Python environment. Existing cases are never overwritten.
"""
from pathlib import Path
import shutil
from make_cht_benchmarks import ROOT, write, field, table, R

BASE = ROOT/'tutorials/enhancedWallTreatment'

def make(name, ny, grading, fgm=True):
    case=BASE/name
    if case.exists():
        raise FileExistsError(case)
    solver='simpleSprayFGMFOAM' if fgm else 'rhoSimpleFoam'
    write(case/'system/controlDict',f'''application {solver};
startFrom startTime; startTime 0; stopAt endTime; endTime {2400 if ny>6 else 1200}; deltaT 1;
writeControl timeStep; writeInterval {2400 if ny>6 else 1200}; writeFormat ascii; writePrecision 12;
runTimeModifiable false; libs ("libfgmEnhancedWallTreatment.so");
functions {{
 yPlus {{ type yPlus; libs (fieldFunctionObjects); writeControl writeTime; }}
 wallShearStress {{ type wallShearStress; libs (fieldFunctionObjects); writeControl writeTime; }}
 wallHeatFlux {{ type wallHeatFlux; libs (fieldFunctionObjects); writeControl writeTime; }}
}}''')
    write(case/'system/blockMeshDict',f'''scale 1;
vertices ((0 0 0) (1 0 0) (1 .01 0) (0 .01 0)
          (0 0 .001) (1 0 .001) (1 .01 .001) (0 .01 .001));
blocks (hex (0 1 2 3 4 5 6 7) (80 {ny} 1) simpleGrading (1 {grading} 1));
edges ();
boundary (
 inlet {{ type patch; faces ((0 4 7 3)); }}
 outlet {{ type patch; faces ((1 2 6 5)); }}
 heatedWall {{ type wall; faces ((0 1 5 4)); }}
 centre {{ type symmetryPlane; faces ((3 7 6 2)); }}
 frontAndBack {{ type empty; faces ((0 3 2 1) (4 5 6 7)); }}
); mergePatchPairs ();''')
    write(case/'system/fvSchemes','''ddtSchemes { default steadyState; }
gradSchemes { default Gauss linear; }
divSchemes { default Gauss linear; "div(phi,.*)" Gauss upwind; div((muEff*dev2(T(grad(U))))) Gauss linear; }
laplacianSchemes { default Gauss linear corrected; }
interpolationSchemes { default linear; } snGradSchemes { default corrected; }
wallDist { method meshWave; } fluxRequired { default no; p; }''')
    write(case/'system/fvSolution','''solvers {
 p { solver PCG; preconditioner DIC; tolerance 1e-10; relTol .001; }
 "(U|ha|h|k|epsilon|Zmean|Zvar|C|rho)" { solver smoothSolver; smoother symGaussSeidel; tolerance 1e-10; relTol .01; }
}
SIMPLE { nNonOrthogonalCorrectors 0; consistent no; }
relaxationFactors { fields { p .1; rho .5; } equations { ".*" .5; "(ha|h)" .9; } }''')
    write(case/'system/decomposeParDict','numberOfSubdomains 2; method simple; simpleCoeffs { n (2 1 1); delta .001; }')
    write(case/'constant/turbulenceProperties','''simulationType RAS;
RAS { RASModel fgmEWTKEpsilon; turbulence on; printCoeffs on;
 fgmEWTKEpsilonCoeffs { Prt .85; ReYStar 200; deltaReY 20; kappaEWT .41; }
}''')
    write(case/'constant/radiationProperties','radiation off; radiationModel none;')
    def patches(inlet,wall,outlet='type zeroGradient;'):
        return dict(inlet=inlet,outlet=outlet,heatedWall=wall,
                    centre='type symmetryPlane;',frontAndBack='type empty;')
    fixed=lambda v:f'type fixedValue; value uniform {v};'
    field(case/'0/U','[0 1 -1 0 0 0 0]','(20 0 0)',patches(fixed('(20 0 0)'),fixed('(0 0 0)')),True)
    field(case/'0/p','[1 -1 -2 0 0 0 0]',101325,patches('type zeroGradient;','type zeroGradient;',fixed(101325)))
    field(case/'0/T','[0 0 0 1 0 0 0]',300,patches(fixed(300),fixed(350)))
    field(case/'0/k','[0 2 -2 0 0 0 0]',.6,patches(fixed(.6),'type zeroGradient;'))
    field(case/'0/epsilon','[0 2 -3 0 0 0 0]',30,patches(fixed(30),'type zeroGradient;'))
    field(case/'0/nut','[0 2 -1 0 0 0 0]',1e-4,patches('type calculated; value uniform 0;',
          'type fgmEWTNutWallFunction; value uniform 0;'))
    field(case/'0/alphat','[1 -1 -1 0 0 0 0]',1e-4,patches('type calculated; value uniform 0;',
          'type fgmEWTAlphatWallFunction; Prt .85; value uniform 0;'))
    if fgm:
        field(case/'0/T','[0 0 0 1 0 0 0]',300,patches(
            'type calculated; value uniform 300;',
            'type calculated; value uniform 350;'))
        table(case/'constant')
        # Deliberately use existing inert table: mu=1e-5, kappa=.1, Cp=1000.
        write(case/'constant/fgmProperties','table "constant/fgmTable"; Sct .7; varianceDissipation 2;')
        write(case/'constant/thermophysicalProperties','referencePressure 101325; relativePressureTolerance .05; liquids { CH3OH; } solids {}')
        write(case/'constant/g','dimensions [0 1 -2 0 0 0 0]; value (0 0 0);','uniformDimensionedVectorField')
        shutil.copyfile(ROOT/'tutorials/chtBenchmarks/steady_fgm/constant/gas/sprayCloudProperties',case/'constant/sprayCloudProperties')
        for name,value in [('Zmean',0),('Zvar',0),('C',0),('Ydefault.carrier',.5)]:
            field(case/'0'/name,'[0 0 0 0 0 0 0]',value,patches(fixed(value),'type zeroGradient;'))
        field(case/'0/ha','[0 2 -2 0 0 0 0]',300000,patches(fixed(300000),fixed(350000)))
    else:
        write(case/'constant/thermophysicalProperties','''thermoType {
type hePsiThermo; mixture pureMixture; transport const; thermo hConst;
equationOfState perfectGas; specie specie; energy sensibleEnthalpy; }
mixture { specie { molWeight 28.0134; }
thermodynamics { Cp 1000; Hf 0; } transport { mu 1e-5; Pr .1; } }''')
    (case/'Allrun').write_text(f'''#!/bin/bash
set -eo pipefail
cd "$(dirname "$0")"
source ../../../env.sh || exit 1
oscar_require_tools blockMesh {solver} || exit 1
blockMesh > log.blockMesh 2>&1
{solver} > log.solver 2>&1
''',newline='\n')

if __name__=='__main__':
    make('fine',80,100)
    make('coarse',6,1)
    make('coarseReference',6,1,False)
