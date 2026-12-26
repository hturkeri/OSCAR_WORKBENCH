// SPDX-License-Identifier: GPL-3.0-or-later
#include "fgmSprayCloud.H"
#include "FgmWallFilmModel.H"
namespace Foam
{
namespace
{
// The scalar spray source is independent of the optional wall-interaction
// injectorID/typeId. Keep retired names so an old number is never recycled.
void registerSpraySources(basicSprayCloud& cloud)
{
    dictionary& state = cloud.outputProperties();
    const word key("oscarInjectorIds");
    const word legacyKey("oscarLegacyInjector");
    const bool mapped = state.found(key, keyType::LITERAL);
    const label count = returnReduce(label(cloud.size()), sumOp<label>());
    const bool legacy = mapped
        ? state.get<bool>(legacyKey, keyType::LITERAL)
        : count > 0 || state.found("injectionModel", keyType::LITERAL);
    if (!mapped && state.found(legacyKey, keyType::LITERAL))
    {
        FatalErrorInFunction << "Missing oscarInjectorIds in spray restart" << exit(FatalError);
    }
    if (!mapped && legacy)
    {
        WarningInFunction
            << "Legacy spray restart: injector 1 has unknown origin. "
            << "Preserving stored values and reserving 1." << nl;
    }

    dictionary& ids = state.subDictOrAdd(key, keyType::LITERAL);
    const label first = legacy ? 2 : 1;
    wordList ordered(ids.size());
    for (const entry& item : ids)
    {
        const label id = ids.get<label>(item.keyword(), keyType::LITERAL);
        if (id < first || id >= first + ids.size() || !ordered[id-first].empty())
        {
            FatalErrorInFunction << "Invalid or duplicate oscarInjectorIds entry for "
                << item.keyword() << exit(FatalError);
        }
        ordered[id-first] = item.keyword();
    }
    forAllConstIters(cloud, iter)
    {
        const scalar id = iter().injector();
        if (!(id >= 1 && id < first + ids.size() && id == scalar(label(id))))
        {
            FatalErrorInFunction << "Unknown injector in spray restart: " << id
                << exit(FatalError);
        }
    }

    const auto& models = cloud.injectors();
    forAll(models, i)
    {
        const word& name = models[i].modelName();
        if (!ids.found(name, keyType::LITERAL))
        {
            const label id = first + ids.size();
            ids.add(name, id);
            ordered.append(name);
        }
    }
    if (Pstream::parRun())
    {
        wordList masterOrder(ordered);
        label masterFirst = first;
        Pstream::scatter(masterOrder);
        Pstream::scatter(masterFirst);
        if (!returnReduce(masterOrder == ordered && masterFirst == first, andOp<bool>()))
        {
            FatalErrorInFunction << "Inconsistent oscarInjectorIds across ranks"
                << exit(FatalError);
        }
    }
    state.set(legacyKey, legacy);
    Info << "Spray injector sources (first ID " << first << "): " << ordered << nl;
}
}

fgmSprayCloud::fgmSprayCloud
(const word& name,const volScalarField& rho,const volVectorField& U,
 const dimensionedVector& g,const SLGThermo& slg,const FGMCarrier& thermo,bool transient)
: basicSprayCloud(name,rho,U,g,slg),fgmThermo_(thermo),film_(nullptr),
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
    registerSpraySources(*this);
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
    typedef FgmWallFilmModel<basicSprayCloud::kinematicCloudType> filmModel;
    if(isA<filmModel>(surfaceFilm()))
    {
        film_=&refCast<filmModel>(surfaceFilm()).film();
        if(!solution().transient())
            FatalErrorInFunction<<"The wall film requires transient parcels (on a steady carrier: "
                <<"solution.allowSteadyCarrierTransient true)"<<exit(FatalError);
        if(solution().calcFrequency()!=1)
            FatalErrorInFunction<<"The wall film requires solution.calcFrequency 1"<<exit(FatalError);
    }
    else if(models.get<word>("surfaceFilmModel")!="none")
        FatalErrorInFunction<<"Only surfaceFilmModel none or fgmWallFilm can be used with FGM"<<exit(FatalError);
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
    if(film_ && solution().active())evolveFilm();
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
void fgmSprayCloud::evolveFilm()
{
    // Film transfer joins the parcel transfer, so every projection onto the
    // FGM coordinates below treats film vapour like droplet vapour.
    fgmWallFilm::gasSources gas(mesh().nCells());
    film_->evolve(mesh().time().deltaTValue(),rho(),U(),gas);
    if(!solution().coupled())return;
    rhoTrans(film_->vapour()).field()+=gas.mass;
    hsTrans().field()+=gas.heat;
    hsCoeff().field()+=gas.heatCoeff;
    UTrans().field()+=gas.momentum;
    UCoeff().field()+=gas.momentumCoeff;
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
