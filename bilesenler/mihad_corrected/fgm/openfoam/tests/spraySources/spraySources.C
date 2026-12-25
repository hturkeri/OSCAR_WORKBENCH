// SPDX-License-Identifier: GPL-3.0-or-later
#include "fvCFD.H"
#include "IFstream.H"
#include <cmath>
#include "turbulentFluidThermoModel.H"
#include "simpleControl.H"
#include "fvOptions.H"
#include "SLGThermo.H"
#include "fgmSprayCloud.H"
#include "radiationModel.H"
#include "EulerDdtScheme.H"
#include <fstream>
#include <iomanip>
int main(int argc,char** argv)
{
    argList::addBoolOption("transientTracking", "Verify persistent transient parcels on steady FV fields");
    #include "setRootCaseLists.H"
    #include "createTime.H"
    #include "createMesh.H"
    simpleControl simple(mesh);
    #include "../../applications/simpleSprayFGMFOAM/createFields.H"
    if(args.found("transientTracking"))
    {
        if(!mesh.steady() || !parcels.solution().transient())
            FatalErrorInFunction<<"Test requires steady FV and transient parcels"<<exit(FatalError);
        scalar previousAge=-1;
        const scalar initialMass=parcels.massInSystem();
        scalar totalTransferred=0;
        label persistentId=-1, persistentProc=-1;
        for(label step=0;step<4;++step)
        {
            ++runTime;
            parcels.evolve();
            parcels.updateFGMSources(Zmean);
            if(parcels.size()==0) FatalErrorInFunction<<"No injected parcels"<<exit(FatalError);
            bool found=false;
            for(const auto& parcel : parcels)
            {
                if(persistentId<0)
                {
                    persistentId=parcel.origId(); persistentProc=parcel.origProc();
                }
                if(parcel.origId()==persistentId && parcel.origProc()==persistentProc)
                {
                    if(previousAge>=0 && mag(parcel.age()-previousAge-runTime.deltaTValue())>1e-10)
                        FatalErrorInFunction<<"Parcel age did not advance by deltaT"<<exit(FatalError);
                    previousAge=parcel.age(); found=true;
                }
            }
            if(!found) FatalErrorInFunction<<"Parcel state was not retained"<<exit(FatalError);
            scalar transferred=0;
            forAll(parcels.rhoTrans(),i) transferred+=gSum(parcels.rhoTrans()[i].field());
            const scalar projected=gSum(parcels.massSource.primitiveField()*mesh.V())*runTime.deltaTValue();
            if(mag(transferred-projected)>1e-10*max(mag(transferred),scalar(1e-20)))
                FatalErrorInFunction<<"Transient mass transfer mismatch"<<exit(FatalError);
            totalTransferred+=transferred;
            scalar injected=0;
            forAll(parcels.injectors(),i) injected+=parcels.injectors()[i].massInjected();
            const scalar balance=initialMass+injected-parcels.massInSystem()-totalTransferred;
            if(mag(balance)>1e-8*max(injected,scalar(1e-20)))
                FatalErrorInFunction<<"Injection/parcel/gas mass balance mismatch: "<<balance<<exit(FatalError);
            Info<<"HYBRID CHECK time="<<runTime.value()<<" parcels="<<parcels.size()
                <<" persistentAge="<<previousAge<<" transferredMass="<<transferred
                <<" massBalance="<<balance<<nl;
        }
        Info<<"Hybrid transient tracking checks passed; FV remains steady"<<nl;
        return 0;
    }
    const basicSpecieMixture& carrierSpecies=thermo;
    // Deliberately include a progress species: a pure fuel run alone cannot
    // detect a broken C-source projection. This is a synthetic unit fixture.
    label methanol=carrierSpecies.species()["CH3OH"];
    label co2=carrierSpecies.species()["CO2"];
    forAll(parcels.rhoTrans(),i) parcels.rhoTrans()[i].field()=0;
    parcels.hsTrans().field()=0;
    parcels.hsCoeff().field()=0;
    parcels.rhoTrans()[methanol][0]=2e-9;
    parcels.rhoTrans()[co2][0]=3e-9;
    parcels.hsTrans()[0]=.0123;
    parcels.hsCoeff()[0]=.00456;
    parcels.updateFGMSources(Zmean);
    scalar dt=runTime.deltaTValue();
    scalar mass=5e-9/dt;
    scalar z=(2e-9*thermo.zWeights()[methanol]+3e-9*thermo.zWeights()[co2])/dt;
    scalar c=(2e-9*thermo.cWeights()[methanol]+3e-9*thermo.cWeights()[co2])/dt;
    scalar hf=(2e-9*carrierSpecies.Hc(methanol)+3e-9*carrierSpecies.Hc(co2))/dt;
    auto require=[](scalar a,scalar b,const char* name)
    {
        if(mag(a-b)>1e-10*max(mag(b),scalar(1e-8)))
            FatalErrorInFunction<<name<<": "<<a<<" != "<<b<<exit(FatalError);
    };
    require(gSum(parcels.massSource.primitiveField()*mesh.V()),mass,"mass");
    const auto nativeMass=parcels.Srho();
    require(gSum(nativeMass().field()*mesh.V()),mass,"native continuity mass");
    require(gSum(parcels.ZSource.primitiveField()*mesh.V()),z,"Z");
    require(gSum(parcels.CSource.primitiveField()*mesh.V()),c,"C");
    require(gSum(parcels.formationSource.primitiveField()*mesh.V()),hf,"formation enthalpy");
    require(gSum(parcels.varianceSource.primitiveField()*mesh.V()),mass*sqr(z/mass-Zmean[0]),"variance");
    auto absoluteSource=parcels.Sha(ha);
    // This source matrix is diagonal-only: lduMatrix::residual requires
    // off-diagonal storage, so evaluate its action explicitly.
    require(gSum(absoluteSource.ref().diag()*ha.primitiveField()-absoluteSource().source()),
            .0123/dt+hf,"absolute energy matrix");
    // Independent finite-volume closed-cell dilution check. Continuity adds
    // evaporated mass to rho; no extra -C*Sm belongs on a conservative RHS.
    for(label fuelOnly=0;fuelOnly<2;++fuelOnly)
    {
        parcels.rhoTrans()[co2][0]=fuelOnly?0:3e-9;
        parcels.updateFGMSources(Zmean);
        volScalarField testRho(IOobject("testRho",runTime.timeName(),mesh,IOobject::NO_READ,IOobject::NO_WRITE),
            mesh,dimensionedScalar(dimDensity,1));
        volScalarField testC(IOobject("testC",runTime.timeName(),mesh,IOobject::NO_READ,IOobject::NO_WRITE),
            mesh,dimensionedScalar(dimless,.2));
        testRho.oldTime()=testRho;
        testC.oldTime()=testC;
        testRho.primitiveFieldRef()+=parcels.massSource.primitiveField()*dt;
        fv::EulerDdtScheme<scalar> scheme(mesh);
        fvScalarMatrix dilution(scheme.fvmDdt(testRho,testC)==parcels.CSource);
        dilution.solve(mesh.solverDict("C"));
        const scalar dm=fuelOnly?2e-9:5e-9,dc=fuelOnly?0:3e-9;
        require(testC[0],(.2*mesh.V()[0]+dc)/(mesh.V()[0]+dm),"conservative spray dilution");
        if(fuelOnly && testC[0]>=.2)
            FatalErrorInFunction<<"Pure methanol must dilute physical C"<<exit(FatalError);
    }
    std::ofstream output((runTime.path()/"carrier_checks.txt").c_str());
    output<<std::setprecision(17);
    forAll(carrierSpecies.species(),i)
        for(scalar t : {300.,1000.,2000.})
            output<<i<<' '<<t<<' '<<carrierSpecies.W(i)<<' '
                <<carrierSpecies.Cp(i,101325.,t)<<' '<<carrierSpecies.Ha(i,101325.,t)<<' '
                <<carrierSpecies.Hc(i)<<'\n';
    Info<<"FGM spray source checks passed (mass, Z, C, variance, absolute energy)"<<nl;
    return 0;
}
