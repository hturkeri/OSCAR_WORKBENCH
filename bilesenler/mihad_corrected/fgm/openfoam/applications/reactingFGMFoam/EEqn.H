{
    // Absolute enthalpy includes formation energy. NO additional chemical Qdot.
    fvScalarMatrix EEqn
    (
        fvm::ddt(rho,ha)+fvm::div(phi,ha)
      + fvc::ddt(rho,K)+fvc::div(phi,K)-dpdt
      - fvm::laplacian(turbulence->alphaEff(),ha)
     == fvOptions(rho,ha)
    );
    if (MRF.active())
    {
        surfaceScalarField rotationFlux("rotationFlux", 0.0*phi/fvc::interpolate(rho));
        MRF.makeAbsolute(rotationFlux);
        EEqn += fvc::div(rotationFlux, p);
    }
    EEqn.relax();fvOptions.constrain(EEqn);EEqn.solve();fvOptions.correct(ha);
    ha.correctBoundaryConditions();
    thermo.correct();
    Info<<"min/max(T) = "<<min(T).value()<<", "<<max(T).value()<<nl;
}
