{
    // Le=1 molecular diffusion; gradient-diffusion turbulent scalar closure.
    volScalarField Dt(turbulence->mut()/Sct);
    volScalarField D(thermo.alpha()+Dt);
    fvScalarMatrix ZEqn(fvm::div(phi,Zmean)-fvm::laplacian(D,Zmean)==parcels.ZSource+fvOptions(rho,Zmean));
    ZEqn.relax();fvOptions.constrain(ZEqn);
#ifdef FGM_TIMED_IGNITION
    ignition.constrain(ZEqn);
#endif
    ZEqn.solve();fvOptions.correct(Zmean);
#ifdef FGM_TIMED_IGNITION
    ignition.correct(Zmean);
#endif
    // Physical C is transported unchanged; only the table lookup coordinate selects endpoints.
    Zmean.correctBoundaryConditions();
    volScalarField invTau(turbulence->epsilon()/max(turbulence->k(),dimensionedScalar("kMin",sqr(dimVelocity),1e-12)));
    fvScalarMatrix VEqn
    (
        fvm::div(phi,Zvar)-fvm::laplacian(D,Zvar)
      + fvm::Sp(Cvar*rho*invTau,Zvar)
     == 2*Dt*magSqr(fvc::grad(Zmean))+parcels.varianceSource+fvOptions(rho,Zvar)
    );
    VEqn.relax();fvOptions.constrain(VEqn);
#ifdef FGM_TIMED_IGNITION
    ignition.constrain(VEqn);
#endif
    VEqn.solve();fvOptions.correct(Zvar);
#ifdef FGM_TIMED_IGNITION
    ignition.correct(Zvar);
#endif
    Zvar.correctBoundaryConditions();
    // FGM table is queried once per iteration, after the ha equation
    // (EEqn.H thermo.correct()). C uses omega_C from that lookup, unchanged
    // since the previous iteration.
    fvScalarMatrix CEqn
    (
        fvm::div(phi,C)-fvm::laplacian(D,C)
     == fgmProgressSource(reaction,C)+parcels.CSource+fvOptions(rho,C)
    );
    autoPtr<fvScalarMatrix> physicalC;
    if(reaction.auditProgress())physicalC.reset(new fvScalarMatrix(CEqn));
    CEqn.relax();fvOptions.constrain(CEqn);
#ifdef FGM_TIMED_IGNITION
    ignition.constrain(CEqn);
#endif
    CEqn.solve();fvOptions.correct(C);
#ifdef FGM_TIMED_IGNITION
    ignition.correct(C);
#endif
    if(physicalC.valid())reaction.reportProgress(physicalC(),CEqn);
    C.correctBoundaryConditions();
    fgmSolveProgressVariance(reaction,C,rho,phi,D,Dt,invTau,&parcels.ZSource.primitiveField());
}
