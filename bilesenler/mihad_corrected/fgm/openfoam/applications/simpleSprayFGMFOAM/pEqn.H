#ifdef FGM_RHO_THERMO
// Thermodynamic density needs to be updated by psi*d(p) after the
// pressure solution
const volScalarField psip0(psi*p);
#endif

volScalarField rAU(1.0/UEqn.A());
surfaceScalarField rhorAUf("rhorAUf", fvc::interpolate(rho*rAU));
volVectorField HbyA(constrainHbyA(rAU*UEqn.H(), U, p));
tUEqn.clear();
surfaceScalarField phiHbyA
(
    "phiHbyA",
    fvc::interpolate(rho)*fvc::flux(HbyA)
);

MRF.makeRelative(fvc::interpolate(rho), phiHbyA);

// Update the pressure BCs to ensure flux consistency
constrainPressure(p, rho, U, phiHbyA, rhorAUf, MRF);

while (simple.correctNonOrthogonal())
{
    fvScalarMatrix pEqn
    (
        fvc::div(phiHbyA)
      - fvm::laplacian(rhorAUf, p)
     ==
        parcels.Srho()
      + fvOptions(psi, p, rho.name())
    );

    pEqn.solve();

    if (simple.finalNonOrthogonalIter())
    {
        phi = phiHbyA + pEqn.flux();
    }
}

p.relax();

// psi comes from the table at the reference pressure and does not depend on
// p, so the table state from the ha step is kept; only the pressure range
// of the single-pressure table is checked. rho=psi*p below uses the new p.
#ifdef FGM_RHO_THERMO
if (pressureControl.limit(p)) p.correctBoundaryConditions();
#endif
thermo.checkPressure();
#ifdef FGM_RHO_THERMO
thermo.correctRho(psi*p - psip0);
#endif

#include "compressibleContinuityErrs.H"

U = HbyA - rAU*fvc::grad(p);
U.correctBoundaryConditions();
fvOptions.correct(U);

rho = thermo.rho();
rho = max(rho, rhoMin);
rho = min(rho, rhoMax);
rho.relax();

Info<< "p min/max = " << min(p).value() << ", " << max(p).value() << endl;
