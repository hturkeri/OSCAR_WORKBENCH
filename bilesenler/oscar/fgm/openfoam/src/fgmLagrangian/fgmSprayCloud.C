// SPDX-License-Identifier: GPL-3.0-or-later
#include "fgmSprayCloud.H"
namespace Foam
{
fgmSprayCloud::fgmSprayCloud
(const word& name,const volScalarField& rho,const volVectorField& U,
 const dimensionedVector& g,const SLGThermo& slg,const FGMSprayThermo& thermo,bool transient)
: basicSprayCloud(name,rho,U,g,slg),fgmThermo_(thermo),
#define SOURCE_FIELD(member,dims) member(IOobject(#member,rho.time().timeName(),rho.mesh(),IOobject::NO_READ,IOobject::AUTO_WRITE),rho.mesh(),dimensionedScalar(dims,Zero))
  SOURCE_FIELD(massSource,dimMass/dimVolume/dimTime),
  SOURCE_FIELD(ZSource,dimMass/dimVolume/dimTime),
  SOURCE_FIELD(CSource,dimMass/dimVolume/dimTime),
  SOURCE_FIELD(formationSource,dimEnergy/dimVolume/dimTime),
  SOURCE_FIELD(varianceSource,dimMass/dimVolume/dimTime),
  SOURCE_FIELD(parcelRadiationSource,dimEnergy/dimVolume/dimTime),
  SOURCE_FIELD(parcelRadiationCorrection,dimEnergy/dimVolume/dimTime)
#undef SOURCE_FIELD
{
    // An inactive cloud is a supported zero-source limit for CHT verification.
    if(!solution().active())return;
    const bool requestedTransient=solution().dict().getOrDefault<bool>("transient",false);
    if(requestedTransient && !solution().transient())
        FatalErrorInFunction<<"Transient tracking was disabled by OpenFOAM. For a steady carrier, "
            <<"build the FGM Lagrangian compatibility library (Allwmake) and set "
            <<"solution.allowSteadyCarrierTransient true. Local time stepping is unsupported."
            <<exit(FatalError);
    if(transient && !solution().transient())
        FatalErrorInFunction<<"A transient carrier requires transient parcels"
            <<exit(FatalError);
    if(radiation() && !solution().coupled())
        FatalErrorInFunction<<"FGM parcel radiation requires solution.coupled yes"
            <<exit(FatalError);
    if(!transient && solution().transient())
    {
        if(solution().coupled())
        {
            for(const word& field : wordList({"rho","U","Yi","h"}))
                if(mag(solution().relaxCoeff(field)-1)>SMALL)
                    FatalErrorInFunction<<"Transient spray on a steady carrier requires source coefficient 1 for "
                        <<field<<" (transient coefficients scale transfers, not iteration relaxation)."
                        <<exit(FatalError);
        }
        Info<<"FGM hybrid mode: steady carrier / transient spray. Parcels advance once per "
            <<"solver time step using controlDict deltaT; carrier equations remain steady."<<nl;
    }
    if(solution().cellValueSourceCorrection())
        FatalErrorInFunction<<"FGM requires cellValueSourceCorrection off (table closure)"<<exit(FatalError);
    const dictionary& models=subModelProperties();
    if(models.get<word>("surfaceFilmModel")!="none")
        FatalErrorInFunction<<"Surface films require additional FGM energy coupling"<<exit(FatalError);
    if(radiation())
    {
        // Cell interpolation makes the accumulated optical moments exactly
        // consistent with the G sampled along every parcel residence segment.
        if(solution().interpolationSchemes().get<word>("G")!="cell"
            || solution().calcFrequency()!=1
            || mag(solution().relaxCoeff("radiation")-1)>SMALL
            || mag(solution().relaxCoeff("h")-1)>SMALL
            || !heatTransfer().active())
            FatalErrorInFunction<<"Two-way FGM radiation requires G cell, calcFrequency 1, "
                <<"h/radiation source coefficients 1 and an active heatTransferModel"<<exit(FatalError);
        const IOdictionary rad(IOobject("radiationProperties",rho.time().constant(),rho.mesh(),
            IOobject::MUST_READ,IOobject::NO_WRITE,false));
        if(rad.get<word>("radiationModel")!="P1" || !rad.getOrDefault<bool>("radiation",true)
            || rad.getOrDefault<label>("solverFreq",1)!=1
            || rad.get<word>("absorptionEmissionModel")!="binaryAbsorptionEmission")
            FatalErrorInFunction<<"Two-way FGM parcel radiation requires P1, solverFreq 1 and "
                <<"binaryAbsorptionEmission (gas model1, cloud model2)"<<exit(FatalError);
        const dictionary& binary=rad.subDict("binaryAbsorptionEmissionCoeffs");
        const dictionary& cloud=binary.subDict("model2");
        const wordList names(cloud.subDict("cloudAbsorptionEmissionCoeffs").lookup("cloudNames"));
        if(binary.subDict("model1").get<word>("absorptionEmissionModel")!="constantAbsorptionEmission"
            || cloud.get<word>("absorptionEmissionModel")!="cloudAbsorptionEmission"
            || names.size()!=1 || names[0]!=name)
            FatalErrorInFunction<<"Use constantAbsorptionEmission gas model1 and this cloud alone in model2"<<exit(FatalError);
        if(constProps().epsilon0()<0 || constProps().epsilon0()>1)
            FatalErrorInFunction<<"Parcel emissivity epsilon0 must be in [0,1]"<<exit(FatalError);
    }
    for(const word& liquid : slg.liquids().components())
        if(!thermo.compatibleVapors().found(liquid))
            FatalErrorInFunction<<"Liquid "<<liquid<<" is outside the table's two-stream elemental manifold. "
                <<"Generate a matching fuel table. Compatible vapors: "<<thermo.compatibleVapors()<<exit(FatalError);
}
void fgmSprayCloud::evolve()
{
    scalarField incident;
    if(solution().active() && radiation())
        incident=mesh().lookupObject<volScalarField>("G").primitiveField();
    basicSprayCloud::evolve();
    parcelRadiationSource=dimensionedScalar(parcelRadiationSource.dimensions(),Zero);
    if(solution().active() && radiation())
    {
        // Native ThermoParcel puts only convection/phase change into Sh.
        // Its radiation is dt*epsilon*areaP*(G-4*sigma*Told^4).
        parcelRadiationSource.primitiveFieldRef()=
            ap()().primitiveField()*incident-4*Ep()().primitiveField();
        Info<<"FGM parcel radiative absorption [W]: "
            <<gSum(parcelRadiationSource.primitiveField()*mesh().V())<<nl;
    }
    correctRadiationCoupling();
}
void fgmSprayCloud::correctRadiationCoupling()
{
    parcelRadiationCorrection=dimensionedScalar(parcelRadiationCorrection.dimensions(),Zero);
    if(solution().active() && radiation())
    {
        // P1 balances the NEW G against optical moments, while the droplets
        // already advanced using OLD G. Return the difference to the carrier:
        // Sgas + correction + Qparcel = -div(qr), at converged gas/radiation T.
        parcelRadiationCorrection=
            ap()*mesh().lookupObject<volScalarField>("G")-4*Ep()-parcelRadiationSource;
    }
}
void fgmSprayCloud::updateFGMSources(const volScalarField& Z)
{
    massSource=dimensionedScalar(massSource.dimensions(),Zero);
    ZSource=dimensionedScalar(ZSource.dimensions(),Zero);
    CSource=dimensionedScalar(CSource.dimensions(),Zero);
    formationSource=dimensionedScalar(formationSource.dimensions(),Zero);
    varianceSource=dimensionedScalar(varianceSource.dimensions(),Zero);
    if(!solution().active() || !solution().coupled())return;
    const basicSpecieMixture& species=fgmThermo_;
    forAll(rhoTrans(),i)
    {
        const auto s=Srho(i);
        massSource.primitiveFieldRef()+=s();
        ZSource.primitiveFieldRef()+=fgmThermo_.zWeights()[i]*s();
        CSource.primitiveFieldRef()+=fgmThermo_.cWeights()[i]*s();
        formationSource.primitiveFieldRef()+=species.Hc(i)*s();
    }
    // Delta composition of the locally combined evaporated mass. Condensation
    // needs a different conditional moment closure and is rejected explicitly.
    if(gMin(massSource.primitiveField()) < -SMALL)
        FatalErrorInFunction<<"Condensation variance closure is unsupported"<<exit(FatalError);
    forAll(Z,celli)
        if(massSource[celli]>VSMALL)
            varianceSource[celli]=massSource[celli]*sqr(ZSource[celli]/massSource[celli]-Z[celli]);
    Info<<"FGM spray transfer [kg/s]: "<<gSum(massSource.primitiveField()*mesh().V())
        <<"; formation energy [W]: "<<gSum(formationSource.primitiveField()*mesh().V())<<nl;
    if(mesh().foundObject<IOdictionary>("fgmProperties")
       && mesh().lookupObject<IOdictionary>("fgmProperties").getOrDefault<bool>("auditProgress",false))
    {
        const auto nativeMass=Srho();
        Info<<"FGM spray audit [kg/s]: C="<<gSum(CSource.primitiveField()*mesh().V())
            <<", Z="<<gSum(ZSource.primitiveField()*mesh().V())
            <<", sum species minus continuity="
            <<gSum((massSource.primitiveField()-nativeMass().field())*mesh().V())<<nl;
    }
}
tmp<fvScalarMatrix> fgmSprayCloud::Sha(volScalarField& ha) const
{
    // Native Sh is a sensible-energy transfer. Its semi-implicit diagonal is
    // anchored at the supplied field, so adding hf_i*Sm_i converts to absolute h.
    return Sh(ha)+formationSource+parcelRadiationCorrection;
}
}
