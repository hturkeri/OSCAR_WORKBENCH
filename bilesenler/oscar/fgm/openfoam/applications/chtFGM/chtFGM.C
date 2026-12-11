// SPDX-License-Identifier: GPL-3.0-or-later
// Partitioned multi-region FGM solvers. The time/iteration structure, the
// fluid pressure-density coupling and the solid enthalpy equation follow
// OpenFOAM v2106 chtMultiRegionFoam (transient, FGM_SPRAY undefined) and
// chtMultiRegionSimpleFoam (steady, FGM_SPRAY defined):
// Copyright (C) 2011-2017 OpenFOAM Foundation, 2017-2021 OpenCFD Ltd.
#include "fvCFD.H"
#include "turbulentFluidThermoModel.H"
#include "pressureControl.H"
#include "fvOptions.H"
#include "regionProperties.H"
#include "solidThermo.H"
#include "radiationModel.H"
#include "loopControl.H"
#include "gravityMeshObject.H"
#include "FGMThermo.H"
#ifdef FGM_SPRAY
#include "fgmSprayCloud.H"
#include "SLGThermo.H"
#endif
#include "FluidRegion.H"

int main(int argc, char *argv[])
{
    argList::addNote("Partitioned conjugate heat transfer with FGM absolute enthalpy");
    #include "setRootCaseLists.H"
    #include "createTime.H"
    regionProperties regions(runTime);
    const wordList fluidNames(regions["fluid"]), solidNames(regions["solid"]);
    if(fluidNames.empty() || solidNames.empty())
        FatalErrorInFunction<<"At least one fluid and one solid region required"<<exit(FatalError);
    if(runTime.controlDict().found("nCouplingCorrectors"))
        WarningInFunction<<"nCouplingCorrectors is ignored. As in chtMultiRegionFoam, use system/fvSolution "
#ifdef FGM_SPRAY
            <<"SIMPLE { energyCoupling {...} }"
#else
            <<"PIMPLE { nOuterCorrectors N; energyCoupling {...} }"
#endif
            <<nl<<endl;
    const uniformDimensionedVectorField& g=meshObjects::gravity::New(runTime);
    PtrList<fvMesh> fluidMeshes(fluidNames.size()), solidMeshes(solidNames.size());
    // All mapped neighbour meshes must exist before any coupled fields are made.
    forAll(fluidNames,i)fluidMeshes.set(i,new fvMesh(IOobject(fluidNames[i],runTime.timeName(),runTime,IOobject::MUST_READ)));
    forAll(solidNames,i)solidMeshes.set(i,new fvMesh(IOobject(solidNames[i],runTime.timeName(),runTime,IOobject::MUST_READ)));
    PtrList<FluidRegion> fluids(fluidNames.size());
    forAll(fluids,i)fluids.set(i,new FluidRegion(fluidMeshes[i],g));
    PtrList<solidThermo> solids(solidNames.size());
    PtrList<radiation::radiationModel> solidRadiation(solidNames.size());
    PtrList<volScalarField> solidRho(solidNames.size());
    PtrList<volScalarField> betavSolid(solidNames.size());
    forAll(solids,i)
    {
        solids.set(i,solidThermo::New(solidMeshes[i]));
        solidRadiation.set(i,radiation::radiationModel::New(solids[i].T()));
        if(!solids[i].isotropic())
            FatalErrorInFunction<<"This version supports isotropic solids"<<exit(FatalError);
        solids[i].he().oldTime();
        solidRho.set(i,new volScalarField
        (
            IOobject("rho",runTime.timeName(),solidMeshes[i],IOobject::NO_READ,IOobject::NO_WRITE),
            solids[i].rho()
        ));
        solidRho[i].oldTime();
        // chtMultiRegionFoam solid/createSolidFields.H: optional porosity betavSolid
        betavSolid.set(i,new volScalarField
        (
            IOobject("betavSolid",runTime.timeName(),solidMeshes[i],IOobject::READ_IF_PRESENT,IOobject::NO_WRITE),
            solidMeshes[i],
            dimensionedScalar("1",dimless,scalar(1))
        ));
    }

    // chtMultiRegionFoam solid/solveSolid.H (+ optional solid radiation source)
    auto solveSolid=[&](const label i,const bool finalIter)
    {
        fvMesh& mesh=solidMeshes[i];
        solidThermo& thermo=solids[i];
        volScalarField& h=thermo.he();
        volScalarField& rho=solidRho[i];
        const volScalarField& betav=betavSolid[i];
        rho=thermo.rho();
        fv::options& fvOptions=fv::options::New(mesh);
#ifdef FGM_SPRAY
        const dictionary& controls=mesh.solutionDict().subDict("SIMPLE");
#else
        const dictionary& controls=mesh.solutionDict().subDict("PIMPLE");
#endif
        const int nNonOrthCorr=controls.getOrDefault<int>("nNonOrthogonalCorrectors",0);
        Info<<"Solving solid region "<<mesh.name()<<nl;
        if(finalIter)mesh.data::add("finalIteration",true);
        for(int nonOrth=0;nonOrth<=nNonOrthCorr;++nonOrth)
        {
            fvScalarMatrix hEqn
            (
#ifndef FGM_SPRAY
                fvm::ddt(betav*rho,h)
#endif
              - fvm::laplacian(betav*thermo.alpha(),h,"laplacian(alpha,h)")
             == solidRadiation[i].Sh(thermo,h)+fvOptions(rho,h)
            );
            hEqn.relax();
            fvOptions.constrain(hEqn);
            hEqn.solve(mesh.solver(h.select(finalIter)));
            fvOptions.correct(h);
        }
        thermo.correct();
        solidRadiation[i].correct();
        Info<<"Min/max T:"<<gMin(thermo.T())<<' '<<gMax(thermo.T())<<nl;
        if(finalIter)mesh.data::remove("finalIteration");
    };

#ifdef FGM_SPRAY
    // chtMultiRegionSimpleFoam.C
    while(runTime.loop())
    {
        Info<<"Time = "<<runTime.timeName()<<nl;
        forAll(fluids,i)fluids[i].solve(false);
        forAll(solids,i)solveSolid(i,false);
        // Additional loops for energy solution only
        {
            loopControl looping(runTime,"SIMPLE","energyCoupling");
            while(looping.loop())
            {
                Info<<nl<<looping<<nl;
                forAll(fluids,i)fluids[i].solve(true);
                forAll(solids,i)solveSolid(i,false);
            }
        }
        runTime.write(); runTime.printExecutionTime(Info);
    }
#else
    // chtMultiRegionFoam.C
    while(runTime.run())
    {
        // We do not have a top-level mesh: construct fvSolution for runTime.
        fvSolution solutionDict(runTime);
        const dictionary& pimple=solutionDict.subDict("PIMPLE");
        const int nOuterCorr=pimple.getOrDefault<int>("nOuterCorrectors",1);
        if(runTime.controlDict().getOrDefault<bool>("adjustTimeStep",false))
        {
            scalar rateCo=SMALL, rateDi=SMALL;
            forAll(fluids,i)
            {
                const FluidRegion& f=fluids[i];
                const scalarField flux(fvc::surfaceSum(mag(f.phi))().primitiveField());
                rateCo=max(rateCo,.5*gMax(flux/(f.rho.primitiveField()*f.mesh.V())));
            }
            forAll(solids,i)
            {
                const fvMesh& m=solidMeshes[i];
                const surfaceScalarField conductance(fvc::interpolate(solids[i].alpha())*m.magSf()*m.deltaCoeffs());
                rateDi=max(rateDi,gMax(fvc::surfaceSum(conductance)().primitiveField()
                    /(solidRho[i].primitiveField()*m.V())));
            }
            runTime.setDeltaT(min
            (
                min(runTime.controlDict().getOrDefault<scalar>("maxCo",.5)/rateCo,
                    runTime.controlDict().getOrDefault<scalar>("maxDi",10)/rateDi),
                min(1.2*runTime.deltaTValue(),runTime.controlDict().getOrDefault<scalar>("maxDeltaT",GREAT))
            ));
        }
        ++runTime;
        Info<<"Time = "<<runTime.timeName()<<nl;
        if(nOuterCorr!=1)
        {
            forAll(fluids,i)fluids[i].storePrevIter();
        }
        // --- PIMPLE loop
        for(int oCorr=0;oCorr<nOuterCorr;++oCorr)
        {
            const bool finalIter=(oCorr==nOuterCorr-1);
            forAll(fluids,i)fluids[i].solve(oCorr,nOuterCorr,false);
            forAll(solids,i)solveSolid(i,finalIter);
            // Additional loops for energy solution only
            if(!oCorr && nOuterCorr>1)
            {
                loopControl looping(runTime,pimple,"energyCoupling");
                while(looping.loop())
                {
                    Info<<nl<<looping<<nl;
                    forAll(fluids,i)fluids[i].solve(oCorr,nOuterCorr,true);
                    forAll(solids,i)solveSolid(i,finalIter);
                }
            }
        }
        runTime.write(); runTime.printExecutionTime(Info);
    }
#endif
    Info<<"End"<<nl;
    return 0;
}
