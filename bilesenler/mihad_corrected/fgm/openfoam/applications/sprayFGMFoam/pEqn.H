// GPL-3.0-or-later. Based on OpenCFD v2412 reactingParcelFoam pressure correction.
// Static mesh, absolute pressure; gravity enters momentum directly.
rho=thermo.rho();
volScalarField rAU(1.0/UEqn.A());
surfaceScalarField rhorAUf("rhorAUf",fvc::interpolate(rho*rAU));
volVectorField HbyA(constrainHbyA(rAU*UEqn.H(),U,p));
surfaceScalarField phiHbyA("phiHbyA",fvc::flux(rho*HbyA)+MRF.zeroFilter(rhorAUf*fvc::ddtCorr(rho,U,phi)));
MRF.makeRelative(fvc::interpolate(rho),phiHbyA);
constrainPressure(p,rho,U,phiHbyA,rhorAUf,MRF);
// Retain the density change caused by updated table coordinates. A psi-only
// time derivative would omit this contribution in a closed, evaporating bomb.
fvScalarMatrix pDDtEqn
(
    fvc::ddt(rho)+psi*correction(fvm::ddt(p))+fvc::div(phiHbyA)
 == parcels.Srho()+fvOptions(psi,p,rho.name())
);
while(pimple.correctNonOrthogonal())
{
    fvScalarMatrix pEqn(pDDtEqn-fvm::laplacian(rhorAUf,p));
    pEqn.solve(mesh.solver(p.select(pimple.finalInnerIter())));
    if(pimple.finalNonOrthogonalIter()) phi=phiHbyA+pEqn.flux();
}
p.relax();
U=HbyA-rAU*fvc::grad(p);
U.correctBoundaryConditions();fvOptions.correct(U);K=.5*magSqr(U);
if(pressureControl.limit(p))p.correctBoundaryConditions();
// psi does not depend on p: keep the table state of the ha step, check the range only.
thermo.checkPressure();
#include "rhoEqn.H"
#include "compressibleContinuityErrs.H"
// Carry continuity rho with the corrected mass flux into the next
// outer scalar solve. Relaxed pressure still drives momentum. The
// pressure predictor refreshes its own EOS density at the next entry.
if (pimple.finalIter()) rho = thermo.rho();
if(thermo.dpdt())dpdt=fvc::ddt(p);
