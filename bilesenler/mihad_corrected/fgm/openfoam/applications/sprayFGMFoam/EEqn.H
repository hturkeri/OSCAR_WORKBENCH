{
    // Absolute enthalpy includes formation energy. NO additional chemical Qdot.
    parcels.correctRadiationCoupling();
    fvScalarMatrix EEqn
    (
        fvm::ddt(rho,ha)+fvm::div(phi,ha)
      + fvc::ddt(rho,K)+fvc::div(phi,K)-dpdt
      - fvm::laplacian(turbulence->alphaEff(),ha)
     == parcels.Sha(ha)+rho*(U&g)+radiation->Sh(thermo,ha)+fvOptions(rho,ha)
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
    radiation->correct();
    parcels.correctRadiationCoupling();
    Info<<"min/max(T) = "<<min(T).value()<<", "<<max(T).value()<<nl;
}
