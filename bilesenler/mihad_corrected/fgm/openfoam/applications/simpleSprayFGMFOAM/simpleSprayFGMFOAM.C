// SPDX-License-Identifier: GPL-3.0-or-later
// Based on OpenCFD v2412 simpleSprayFoam/simpleReactingParcelFoam.
// Original loop/equations: Copyright 2013-2017 OpenFOAM Foundation,
// Copyright 2018 OpenCFD Ltd. See ../../COPYING.
#include "fvCFD.H"
#include "IFstream.H"
#include <cmath>
#include "../OscarPause.H"
#include "../OscarMemorySnapshot.H"
#include "../OscarSprayTime.H"
#include "turbulentFluidThermoModel.H"
#include "simpleControl.H"
#include "fvOptions.H"
#include "SLGThermo.H"
#include "fgmSprayCloud.H"
#include "radiationModel.H"
#ifdef FGM_RHO_THERMO
#include "pressureControl.H"
#endif
#include "FGMIgnition.H"
#include "FGMProgressSource.H"
// FGMEqns.H is also used by CHT solvers, which do not enable this feature.
#define FGM_TIMED_IGNITION
int main(int argc,char *argv[])
{
    argList::addNote("Steady SIMPLE spray solver with Favre FGM and absolute enthalpy");
    argList::addOption("oscarPauseFile", "name", "Pause request file in the case directory");
    argList::addBoolOption("oscarMemoryPause", "Transfer paused results through Windows shared memory");
    #include "setRootCaseLists.H"
    const word pauseFile = args.getOrDefault<word>("oscarPauseFile", word::null);
#ifdef _WIN32
    Foam::Info<< "Create time\n" << Foam::endl;
    Foam::OscarSprayTime runTime(Foam::Time::controlDictName, args);
#else
    #include "createTime.H"
#endif
    #include "createMesh.H"
    simpleControl simple(mesh);
    if(simple.dict().getOrDefault<bool>("transonic",false) || simple.dict().getOrDefault<bool>("consistent",false))
        FatalErrorInFunction<<"Only non-transonic standard SIMPLE is supported"<<exit(FatalError);
    #include "createFields.H"
    FGMIgnition ignition(mesh,reaction.table());
    if (ignition.enabled())
    {
        if (!parcels.solution().transient())
            FatalErrorInFunction<<"Timed ignition requires transient spray; see HYBRID_SPRAY.md"
                <<exit(FatalError);
        if (simple.dict().found("residualControl") && simple.dict().subDict("residualControl").size())
            FatalErrorInFunction<<"Remove SIMPLE residualControl for timed ignition; use controlDict endTime"
                <<exit(FatalError);
    }
    #include "initContinuityErrs.H"
    turbulence->validate();
    while(simple.loop())
    {
        Info<<"Time = "<<runTime.timeName()<<nl;
        ignition.update();
        ignition.apply(Zmean,Zvar,C,ha);
        if (ignition.active())
        {
            Zmean.correctBoundaryConditions(); Zvar.correctBoundaryConditions();
            C.correctBoundaryConditions(); ha.correctBoundaryConditions();
        }
        // The table state of the previous ha step carries over unchanged.
        // Only an active ignition window rewrites Z, Zvar, C and ha here.
        // rho keeps its relaxed, limited value from the last pEqn, as in every
        // iteration without ignition: spray, momentum and the pEqn mass flux
        // must not see an unrelaxed density only because ignition is active.
        // pEqn.H takes the new psi into rho through rho.relax().
        if (ignition.active())
        {
            thermo.correct();
        }
        parcels.evolve();
        parcels.updateFGMSources(Zmean);
        #include "UEqn.H"
        #include "FGMEqns.H"
        #include "EEqn.H"
        #include "pEqn.H"
        turbulence->correct();
        ignition.report(reaction);
        bool paused = false;
#ifdef _WIN32
        if (args.found("oscarMemoryPause") && !pauseFile.empty())
        {
            // The pause handler owns the scheduled write for this step.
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
