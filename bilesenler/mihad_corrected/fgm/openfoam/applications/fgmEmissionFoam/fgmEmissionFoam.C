// SPDX-License-Identifier: GPL-3.0-or-later
// NO and CO of a finished FGM solution: the fgmEmissions function object on the
// written fields, without running the flow solver again.
#include "fvCFD.H"
#include "timeSelector.H"
#include "fgmEmissions.H"
int main(int argc, char* argv[])
{
    argList::addNote("NO and CO emission of written FGM results (steady)");
    timeSelector::addOptions();
    #include "addRegionOption.H"
    #include "setRootCase.H"
    #include "createTime.H"
    const instantList times = timeSelector::select0(runTime, args);
    #include "createNamedMesh.H"

    // Settings of the controlDict entry, or the defaults
    dictionary settings;
    for (const entry& e : runTime.controlDict().subOrEmptyDict("functions"))
        if (e.isDict() && e.dict().getOrDefault<word>("type", word::null) == "fgmEmissions") settings = e.dict();
    settings.set("type", word("fgmEmissions"));
    settings.set("region", regionName);
    if (word(mesh.ddtScheme("default")) != "steadyState")
        FatalErrorInFunction << "A single time of a transient run is not a steady state. Use the "
            << "fgmEmissions function object during the run instead" << exit(FatalError);

    const IOdictionary fgmProperties
    (
        IOobject("fgmProperties", runTime.constant(), mesh, IOobject::MUST_READ, IOobject::NO_WRITE)
    );
    functionObjects::fgmEmissions emissions("fgmEmissions", runTime, settings);
    forAll(times, t)
    {
        runTime.setTime(times[t], t);
        if (runTime.timeName() == runTime.constant()) continue;
        Info << "Time = " << runTime.timeName() << endl;
        PtrList<volScalarField> fields;
        for (const word name : {"Zmean", "Zvar", "C", "ha", "rho", "nut", "massSource", "ZSource",
            "FGM_omegaCUsed", "fgm_omega_C_kg_m3_s"})
        {
            IOobject io(name, runTime.timeName(), mesh, IOobject::MUST_READ, IOobject::NO_WRITE);
            if (io.typeHeaderOk<volScalarField>(true)) fields.append(new volScalarField(io, mesh));
        }
        const surfaceScalarField phi
        (
            IOobject("phi", runTime.timeName(), mesh, IOobject::MUST_READ, IOobject::NO_WRITE), mesh
        );
        emissions.execute();
        emissions.write();
    }
    Info << "End" << endl;
    return 0;
}
