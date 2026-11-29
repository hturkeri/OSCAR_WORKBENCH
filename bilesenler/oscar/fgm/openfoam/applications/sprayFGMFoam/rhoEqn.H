// GPL-3.0-or-later; sprayFoam continuity with FGM vapor mass transfer.
{
    fvScalarMatrix rhoEqn(fvm::ddt(rho)+fvc::div(phi)==parcels.Srho(rho)+fvOptions(rho));
    rhoEqn.solve();fvOptions.correct(rho);
}
