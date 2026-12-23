"""Small non-reacting laminar SIMPLE regression on the actual reference geometry."""
from pathlib import Path
import sys
def setup(root,initial=False):
    def put(name,body,kind='dictionary'):
        if name=='system/fvSolution' and not initial:
            body=body.replace('relTol 0.05;','relTol 0.0001;',1).replace('maxIter 50;','maxIter 100;',1)
        f=root/name;f.parent.mkdir(parents=True,exist_ok=True)
        with f.open('x',encoding='ascii')as fp:
            fp.write('FoamFile\n{\n version 2.0;\n format ascii;\n class '+kind+';\n object '+f.name+';\n}\n'+body+'\n')
    put('system/controlDict','''application simpleFoam;
startFrom startTime;
startTime 0;
stopAt endTime;
endTime 5;
deltaT 1;
writeControl timeStep;
writeInterval 100;
writeFormat binary;
writePrecision 10;
runTimeModifiable false;''')
    put('system/fvSchemes','''ddtSchemes { default steadyState; }
gradSchemes { default cellLimited Gauss linear 1; }
divSchemes
{
 default none;
 div(phi,U) bounded Gauss upwind;
 div((nuEff*dev2(T(grad(U))))) Gauss linear;
}
laplacianSchemes { default Gauss linear limited 0.33; }
interpolationSchemes { default linear; }
snGradSchemes { default limited 0.33; }
wallDist { method meshWave; }
fluxRequired { default no; p; }''')
    put('system/fvSolution','''solvers
{
 p
 {
    solver GAMG;
    smoother GaussSeidel;
    tolerance 1e-9;
    relTol 0.05;
    maxIter 50;
    nCellsInCoarsestLevel 100;
    agglomerator faceAreaPair;
    mergeLevels 1;
    cacheAgglomeration true;
 }
 U
 {
    solver smoothSolver;
    smoother symGaussSeidel;
    tolerance 1e-9;
    relTol 0.05;
    maxIter 50;
 }
}
SIMPLE { nNonOrthogonalCorrectors 0; consistent no; }
relaxationFactors { fields { p 0.25; } equations { U 0.65; } }''')
    put('constant/transportProperties','transportModel Newtonian;\nnu [0 2 -1 0 0 0 0] 1.5e-05;')
    put('constant/turbulenceProperties','simulationType laminar;')
    put('0/p','''dimensions [0 2 -2 0 0 0 0];
internalField uniform 0;
boundaryField
{
 inlet { type zeroGradient; }
 outlet { type fixedValue; value uniform 0; }
 ".*_wall" { type zeroGradient; }
}''','volScalarField')
    put('0/U','''dimensions [0 1 -1 0 0 0 0];
internalField uniform (0 0 0);
boundaryField
{
 inlet { type flowRateInletVelocity; volumetricFlowRate constant 1e-5; value uniform (0 0 0); }
 outlet { type zeroGradient; }
 ".*_wall" { type noSlip; }
}''','volVectorField')
if __name__=='__main__':setup(Path(sys.argv[1]),'--initial' in sys.argv)

