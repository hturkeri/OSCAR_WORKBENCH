// Based on OpenFOAM v2106 chtMultiRegionFoam fluid/EEqn.H. GPL-3.0-or-later.
{
    // Absolute enthalpy includes formation energy. NO additional chemical Qdot.
    fvScalarMatrix EEqn
    (
        fvm::ddt(rho,ha)+fvm::div(phi,ha)
      + fvc::ddt(rho,K)+fvc::div(phi,K)-dpdt
      - fvm::laplacian(turbulence->alphaEff(),ha)
     == rho*(U&g)+radiation->Sh(thermo,ha)+fvOptions(rho,ha)
    );
    if (MRF.active())
    {
        surfaceScalarField rotationFlux("rotationFlux", 0.0*phi/fvc::interpolate(rho));
        MRF.makeAbsolute(rotationFlux);
        EEqn += fvc::div(rotationFlux, p);
    }
    EEqn.relax();
    fvOptions.constrain(EEqn);
    EEqn.solve(mesh.solver(ha.select(finalIter)));
    fvOptions.correct(ha);
    thermo.correct();
    radiation->correct();
    Info<<"Min/max T:"<<min(T).value()<<' '<<max(T).value()<<nl;
}
