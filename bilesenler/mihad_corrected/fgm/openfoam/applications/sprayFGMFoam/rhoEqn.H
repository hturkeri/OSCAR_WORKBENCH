// GPL-3.0-or-later; sprayFoam continuity with FGM vapor mass transfer.
{
    // Use the known cloud transfer directly, as in pEqn.H, for Euler mixing.
    fvScalarMatrix rhoEqn(fvm::ddt(rho)+fvc::div(phi));
    if (mixEuler)
        rhoEqn -= parcels.Srho();
    else
        rhoEqn -= parcels.Srho(rho);
    rhoEqn -= fvOptions(rho);
    rhoEqn.solve();fvOptions.correct(rho);
}
