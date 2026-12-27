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
    EEqn.relax();fvOptions.constrain(EEqn);ignition.constrain(EEqn);
    EEqn.solve();fvOptions.correct(ha);ignition.correct(ha);
    ha.correctBoundaryConditions();
    thermo.correct();
    radiation->correct();
    Info<<"min/max(T) = "<<min(T).value()<<", "<<max(T).value()<<nl;
}
