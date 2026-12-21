/* sprayFoam/reactingParcelFoam-derived fixed-mesh PIMPLE FGM solver. GPL-3.0-or-later.
 * Original reactingFoam: Copyright (C) 2011-2017 OpenFOAM Foundation.
 * Replaces species/finite-rate chemistry with physical C and absolute ha.
 */
#include "fvCFD.H"
#include "../OscarPause.H"
#include "../OscarMemorySnapshot.H"
#include "turbulentFluidThermoModel.H"
#include "fgmSprayCloud.H"
#include "radiationModel.H"
#include "SLGThermo.H"
#include "pimpleControl.H"
#include "pressureControl.H"
#include "fvOptions.H"
int main(int argc,char *argv[])
{
    argList::addNote("FGM: transports Zmean, Zvar, physical C, absolute ha");
    argList::addOption("oscarPauseFile", "name", "Pause request file in the case directory");
    argList::addBoolOption("oscarMemoryPause", "Transfer paused results through Windows shared memory");
    #include "setRootCaseLists.H"
    const word pauseFile = args.getOrDefault<word>("oscarPauseFile", word::null);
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
        // No table query here: the state of the last ha step carries over.
        parcels.evolve(); // Exactly once per physical time step, outside PIMPLE.
        parcels.updateFGMSources(Zmean);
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
        Info<<"FGM gas mass [kg]: "<<fvc::domainIntegrate(rho).value()<<nl;
        bool paused = false;
#ifdef _WIN32
        if (args.found("oscarMemoryPause") && !pauseFile.empty())
        {
            // Scheduled autosaves remain active; pausing forces no disk write.
            runTime.write();
            oscarMemoryPause(runTime, pauseFile, mesh, parcels);
            paused = true; // normal write already handled
        }
        else
#endif
            paused = oscarPauseAtStep(runTime, pauseFile);
        if (!paused)
        {
            runTime.write();
        }
        runTime.printExecutionTime(Info);
    }
    Info<<"End"<<nl;
    return 0;
}
