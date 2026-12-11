// OpenFOAM v2106 chtMultiRegionFoam fluid/UEqn.H (p_rgh form). GPL-3.0-or-later.
// Copyright (C) 2011-2017 OpenFOAM Foundation.
// Solve the Momentum equation

MRF.correctBoundaryVelocity(U);

tmp<fvVectorMatrix> tUEqn
(
    fvm::ddt(rho, U) + fvm::div(phi, U)
  + MRF.DDt(rho, U)
  + turbulence->divDevRhoReff(U)
 ==
    fvOptions(rho, U)
);
fvVectorMatrix& UEqn = tUEqn.ref();

UEqn.relax();

fvOptions.constrain(UEqn);

if (momentumPredictor)
{
    Foam::solve
    (
        UEqn
      ==
        fvc::reconstruct
        (
            (
              - ghf*fvc::snGrad(rho)
              - fvc::snGrad(p_rgh)
            )*mesh.magSf()
        ),
        mesh.solver(U.select(finalIter))
    );

    fvOptions.correct(U);
    K = 0.5*magSqr(U);
}
