/* sprayFoam/reactingParcelFoam-derived fixed-mesh PIMPLE FGM solver. GPL-3.0-or-later.
 * Original reactingFoam: Copyright (C) 2011-2017 OpenFOAM Foundation.
 * Replaces species/finite-rate chemistry with physical C and absolute ha.
 */
#include "fvCFD.H"
#include "../OscarPause.H"
#include "../OscarMemorySnapshot.H"
#include "../OscarSprayTime.H"
#include "turbulentFluidThermoModel.H"
#include "fgmSprayCloud.H"
#include "FGMProgressSource.H"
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
#ifdef _WIN32
    Foam::Info<< "Create time\n" << Foam::endl;
    Foam::OscarSprayTime runTime(Foam::Time::controlDictName, args);
#else
    #include "createTime.H"
#endif
    #include "createMesh.H"
    pimpleControl pimple(mesh);
    #include "createTimeControls.H"
    #include "initContinuityErrs.H"
    #include "createFields.H"
    turbulence->validate();
    #include "compressibleCourantNo.H"
    #include "setInitialDeltaT.H"
    bool warnedRhoSource = false;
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

        // One finite Euler evaporation increment. The same dm = dt*S*V
        // enters continuity and both raw mixture-fraction moments.
        const auto eulerDdt = [&mesh](const word& key)
        {
            const token& first = mesh.ddtScheme(key).peek();
            return first.isWord() && first.wordToken() == "Euler";
        };
        const bool mixEuler =
            parcels.solution().active() && parcels.solution().coupled()
         && eulerDdt("ddt(rho)") && eulerDdt("ddt(rho,Zmean)")
         && eulerDdt("ddt(rho,Zvar)");
        if (mixEuler)
        {
            const scalarField& rho0 = rho.oldTime().primitiveField();
            const scalar dt = runTime.deltaTValue();
            if (!(dt > 0) || !(gMin(rho0) > 0))
            {
                FatalErrorInFunction
                    << "Euler spray mixing requires positive old density and deltaT"
                    << exit(FatalError);
            }
            const scalarField& source = parcels.massSource.primitiveField();
            scalarField& variance = parcels.varianceSource.primitiveFieldRef();
            forAll(source, celli)
            {
                if (source[celli] > VSMALL)
                {
                    variance[celli] *= rho0[celli]/(rho0[celli]+dt*source[celli]);
                }
            }
            if (!warnedRhoSource && parcels.solution().semiImplicit("rho"))
            {
                WarningInFunction
                    << "Using explicit spray mass for Euler continuity to match "
                    << "the pressure and mixture-fraction sources" << endl;
                warnedRhoSource = true;
            }
        }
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
