{
    parcels.correctRadiationCoupling();
    fvScalarMatrix EEqn
    (
        fvm::div(phi,ha)+fvc::div(phi,volScalarField("K",0.5*magSqr(U)))
      - fvm::laplacian(turbulence->alphaEff(),ha)
     == rho*(U&g)+parcels.Sha(ha)+radiation->Sh(thermo,ha)+fvOptions(rho,ha)
    );
    EEqn.relax();fvOptions.constrain(EEqn);ignition.constrain(EEqn);
    EEqn.solve();fvOptions.correct(ha);ignition.correct(ha);
    thermo.correct();
    radiation->correct();
    parcels.correctRadiationCoupling();
    Info<<"T gas min/max = "<<gMin(thermo.T())<<", "<<gMax(thermo.T())<<nl;
}
