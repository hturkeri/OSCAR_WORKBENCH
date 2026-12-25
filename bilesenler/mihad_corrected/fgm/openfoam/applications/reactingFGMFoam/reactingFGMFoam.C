/* reactingFoam-derived PIMPLE solver. GPL-3.0-or-later.
 * Original reactingFoam: Copyright (C) 2011-2017 OpenFOAM Foundation.
 * Replaces species/finite-rate chemistry with physical C and absolute ha.
 */
#include "fvCFD.H"
#include "turbulentFluidThermoModel.H"
#include "FGMThermo.H"
#include "FGMProgressSource.H"
#include "pimpleControl.H"
#include "pressureControl.H"
#include "fvOptions.H"
int main(int argc,char *argv[])
{
    argList::addNote("FGM: transports Zmean, Zvar, physical C, absolute ha");
    #include "setRootCaseLists.H"
    #include "createTime.H"
    #include "createMesh.H"
    pimpleControl pimple(mesh);
    #include "createTimeControls.H"
    #include "initContinuityErrs.H"
    #include "createFields.H"
    turbulence->validate();
    #include "compressibleCourantNo.H"
    #include "setInitialDeltaT.H"
    while(runTime.run())
    {
        #include "readTimeControls.H"
        #include "compressibleCourantNo.H"
        #include "setDeltaT.H"
        ++runTime;
        Info<<"Time = "<<runTime.timeName()<<nl;
        #include "rhoEqn.H"
        while(pimple.loop())
        {
            if(pimple.transonic() || pimple.consistent())
                FatalErrorInFunction<<"Use non-transonic, non-consistent PIMPLE for this low-Mach implementation"<<exit(FatalError);
            #include "UEqn.H"
            #include "FGMEqns.H"
            #include "EEqn.H"
            while(pimple.correct())
            {
                #include "pEqn.H"
            }
            if(pimple.turbCorr())turbulence->correct();
        }
        // Table state of the last ha step is kept; only the pressure range is checked.
        thermo.checkPressure();
        rho=thermo.rho();
        runTime.write();
        runTime.printExecutionTime(Info);
    }
    Info<<"End"<<nl;
    return 0;
}
