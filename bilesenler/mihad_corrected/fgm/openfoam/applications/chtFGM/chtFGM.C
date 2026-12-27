// SPDX-License-Identifier: GPL-3.0-or-later
// Partitioned multi-region extension of the project's FGM solvers and
// OpenCFD v2412 chtMultiRegion(Simple)Foam solid enthalpy equations.
#include "fvCFD.H"
#include "turbulentFluidThermoModel.H"
#include "simpleControl.H"
#include "pimpleControl.H"
#include "pressureControl.H"
#include "fvOptions.H"
#include "FGMProgressSource.H"
#include "regionProperties.H"
#include "solidThermo.H"
#include "radiationModel.H"
#include "FGMThermo.H"
#ifdef FGM_SPRAY
#include "fgmSprayCloud.H"
#include "SLGThermo.H"
#include "IFstream.H"
#endif
#include "../simpleSprayFGMFOAM/FGMIgnition.H"
#define FGM_TIMED_IGNITION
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
    uniformDimensionedVectorField g(IOobject("g",runTime.constant(),runTime,IOobject::MUST_READ,IOobject::NO_WRITE));
    PtrList<fvMesh> fluidMeshes(fluidNames.size()), solidMeshes(solidNames.size());
    // All mapped neighbour meshes must exist before any coupled fields are made.
    forAll(fluidNames,i)fluidMeshes.set(i,new fvMesh(IOobject(fluidNames[i],runTime.timeName(),runTime,IOobject::MUST_READ)));
    forAll(solidNames,i)solidMeshes.set(i,new fvMesh(IOobject(solidNames[i],runTime.timeName(),runTime,IOobject::MUST_READ)));
    PtrList<FluidRegion> fluids(fluidNames.size());
    forAll(fluids,i)fluids.set(i,new FluidRegion(fluidMeshes[i],g));
    PtrList<solidThermo> solids(solidNames.size());
    PtrList<radiation::radiationModel> solidRadiation(solidNames.size());
    PtrList<volScalarField> solidRho(solidNames.size());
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
    }
    while(runTime.run())
    {
        const label nCoupling=runTime.controlDict().getOrDefault<label>("nCouplingCorrectors",3);
        if(nCoupling<1)FatalErrorInFunction<<"nCouplingCorrectors must be positive"<<exit(FatalError);
#ifndef FGM_SPRAY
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
#endif
        ++runTime;
        Info<<"Time = "<<runTime.timeName()<<nl;
        for(label sweep=0;sweep<nCoupling;++sweep)
        {
            Info<<"CHT coupling sweep "<<sweep+1<<'/'<<nCoupling<<nl;
            forAll(fluids,i)fluids[i].advance(sweep==0);
            forAll(solids,i)
            {
                fvMesh& mesh=solidMeshes[i];
                solidThermo& thermo=solids[i];
                volScalarField& h=thermo.he();
                volScalarField& rho=solidRho[i];
                rho=thermo.rho();
                fv::options& fvOptions=fv::options::New(mesh);
#ifdef FGM_SPRAY
                const dictionary& controls=mesh.solutionDict().subDict("SIMPLE");
#else
                const dictionary& controls=mesh.solutionDict().subDict("PIMPLE");
#endif
                const label nNonOrth=controls.getOrDefault<label>("nNonOrthogonalCorrectors",0);
                for(label nonOrth=0;nonOrth<=nNonOrth;++nonOrth)
                {
                    // For variable Cp, a jump in h divided by face Cp is
                    // not the jump in T. Keep the implicit enthalpy matrix
                    // for the increment only, and use Fourier fluxes for
                    // the residual on all faces. Assemble h first so that
                    // mixedEnergy evaluates the coupled T patch (layers, qr).
                    const word lapScheme("laplacian(alpha,h)");
                    tmp<fvScalarMatrix> hIncrement = correction
                    (
                        fvm::laplacian(thermo.alpha(),h,lapScheme)
                    );
                    fvScalarMatrix hEqn
                    (
#ifndef FGM_SPRAY
                        fvm::ddt(rho,h)
                      +
#endif
                        -hIncrement
                      - fvc::laplacian(thermo.kappa(),thermo.T(),lapScheme)
                     == solidRadiation[i].Sh(thermo,h)+fvOptions(rho,h)
                    );
                    hEqn.relax(); fvOptions.constrain(hEqn); hEqn.solve();
                    fvOptions.correct(h); thermo.correct();
                    solidRadiation[i].correct();
                }
                Info<<"Solid "<<mesh.name()<<" T min/max "<<gMin(thermo.T())<<' '<<gMax(thermo.T())<<nl;
            }
        }
        runTime.write(); runTime.printExecutionTime(Info);
    }
    Info<<"End"<<nl;
    return 0;
}
