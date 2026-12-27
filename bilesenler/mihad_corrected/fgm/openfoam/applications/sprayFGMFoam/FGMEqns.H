{
    // Le=1 molecular diffusion; gradient-diffusion turbulent scalar closure.
    volScalarField Dt(turbulence->mut()/Sct);
    volScalarField D(thermo.alpha()+Dt);
    fvScalarMatrix ZEqn(fvm::ddt(rho,Zmean)+fvm::div(phi,Zmean)-fvm::laplacian(D,Zmean)==parcels.ZSource+fvOptions(rho,Zmean));
    ZEqn.relax();fvOptions.constrain(ZEqn);ZEqn.solve();fvOptions.correct(Zmean);
    // Physical C is transported unchanged; only the table lookup coordinate selects endpoints.
    Zmean.correctBoundaryConditions();
    volScalarField invTau(turbulence->epsilon()/max(turbulence->k(),dimensionedScalar("kMin",sqr(dimVelocity),1e-12)));
    fvScalarMatrix VEqn
    (
        fvm::ddt(rho,Zvar)+fvm::div(phi,Zvar)-fvm::laplacian(D,Zvar)
      + fvm::Sp(Cvar*rho*invTau,Zvar)
     == 2*Dt*magSqr(fvc::grad(Zmean))+parcels.varianceSource+fvOptions(rho,Zvar)
    );
    VEqn.relax();fvOptions.constrain(VEqn);VEqn.solve();fvOptions.correct(Zvar);
    Zvar.correctBoundaryConditions();
    // FGM table is queried once per iteration, after the ha equation
    // (EEqn.H thermo.correct()). C uses omega_C from that lookup, unchanged
    // since the previous iteration.
    fvScalarMatrix CEqn
    (
        fvm::ddt(rho,C)+fvm::div(phi,C)-fvm::laplacian(D,C)
     == fgmProgressSource(reaction,C)+parcels.CSource+fvOptions(rho,C)
    );
    autoPtr<fvScalarMatrix> physicalC;
    if(reaction.auditProgress())physicalC.reset(new fvScalarMatrix(CEqn));
    CEqn.relax();fvOptions.constrain(CEqn);CEqn.solve();fvOptions.correct(C);
    if(physicalC.valid())reaction.reportProgress(physicalC(),CEqn);
    C.correctBoundaryConditions();
    fgmSolveProgressVariance(reaction,C,rho,phi,D,Dt,invTau,&parcels.ZSource.primitiveField());
}
