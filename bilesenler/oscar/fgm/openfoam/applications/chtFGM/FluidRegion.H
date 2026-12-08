// SPDX-License-Identifier: GPL-3.0-or-later
// Region ownership wrapper around the FGM equations.
// Pressure/density handling and the call order follow OpenFOAM v2106
// chtMultiRegionFoam (transient) and chtMultiRegionSimpleFoam (steady):
//   fluid/createFluidFields.H, setRegionFluidFields.H, solveFluid.H, pEqn.H
// Copyright (C) 2011-2017 OpenFOAM Foundation, 2017-2021 OpenCFD Ltd.
// FGM-specific parts: Zmean/Zvar/C transport, absolute ha without Qdot,
// table thermo (psi = rho_table/pRef) and the spray source projections.
class FluidRegion
{
public:
    fvMesh& mesh;
    const Time& runTime;
    volScalarField Zmean, Zvar, C, ha;
    IOdictionary fgmProperties;
    scalar Sct, Cvar;
    static fileName tableFile(const dictionary& dict, const Time& time)
    {
        fileName p(dict.get<fileName>("table")); p.expand();
        return p.isAbsolute() ? p : time.globalPath()/p;
    }
    FGMCombustion reaction;
#ifdef FGM_SPRAY
    IOdictionary carrier;
    FGMSprayThermo thermo;
#else
    FGMThermo thermo;
#endif
    volScalarField rho;
    volVectorField U;
    volScalarField& p;
    const volScalarField& psi;
    const volScalarField& T;
    surfaceScalarField phi;
    const uniformDimensionedVectorField& g;
    uniformDimensionedScalarField hRef;
    volScalarField gh;
    surfaceScalarField ghf;
    volScalarField p_rgh;
    autoPtr<compressible::turbulenceModel> turbulence;
    autoPtr<radiation::radiationModel> radiation;
    volScalarField dpdt, K;
    IOMRFZoneList MRF;
    fv::options& fvOptions;
#ifdef FGM_SPRAY
    SLGThermo slgThermo;
    fgmSprayCloud parcels;
#endif
    scalar initialMassValue;
    bool frozenFlow;
    label pRefCell;
    scalar pRefValue;
    dimensionedScalar rhoMin, rhoMax;
#ifndef FGM_SPRAY
    Foam::pressureControl pressureControl;
#endif
    scalar cumulativeContErr = 0;

    static const dictionary& algorithmDict(const fvMesh& m)
    {
#ifdef FGM_SPRAY
        return m.solutionDict().subDict("SIMPLE");
#else
        return m.solutionDict().subDict("PIMPLE");
#endif
    }
    static dimensionedScalar ghRef
    (
        const uniformDimensionedVectorField& g,
        const uniformDimensionedScalarField& hRef
    )
    {
        return mag(g.value()) > SMALL
            ? g & (cmptMag(g.value())/mag(g.value()))*hRef
            : dimensionedScalar("ghRef", g.dimensions()*dimLength, 0);
    }

    FluidRegion(fvMesh& m, const uniformDimensionedVectorField& gravity)
    : mesh(m), runTime(m.time()),
#define FIELD(n) n(IOobject(#n,runTime.timeName(),mesh,IOobject::MUST_READ,IOobject::AUTO_WRITE),mesh)
      FIELD(Zmean), FIELD(Zvar), FIELD(C), FIELD(ha),
#undef FIELD
      fgmProperties(IOobject("fgmProperties",runTime.constant(),mesh,IOobject::MUST_READ,IOobject::NO_WRITE)),
      Sct(fgmProperties.getOrDefault<scalar>("Sct",.7)),
      Cvar(fgmProperties.getOrDefault<scalar>("varianceDissipation",2)),
      reaction(mesh,Zmean,Zvar,C,ha,tableFile(fgmProperties,runTime)),
#ifdef FGM_SPRAY
      carrier(IOobject("fgmCarrierThermo",runTime.constant(),mesh,IOobject::MUST_READ,IOobject::NO_WRITE)),
      thermo(mesh,reaction,ha,carrier),
#else
      thermo(mesh,reaction,ha),
#endif
      rho(IOobject("rho",runTime.timeName(),mesh,IOobject::NO_READ,IOobject::AUTO_WRITE),thermo.rho()),
      U(IOobject("U",runTime.timeName(),mesh,IOobject::MUST_READ,IOobject::AUTO_WRITE),mesh),
      p(thermo.p()), psi(thermo.psi()), T(thermo.T()),
      phi(IOobject("phi",runTime.timeName(),mesh,IOobject::READ_IF_PRESENT,IOobject::AUTO_WRITE),
          linearInterpolate(rho*U) & mesh.Sf()),
      g(gravity),
      hRef(IOobject("hRef",runTime.constant(),mesh,IOobject::READ_IF_PRESENT,IOobject::NO_WRITE),
           dimensionedScalar("hRef",dimLength,Zero)),
      gh("gh",(g & mesh.C()) - ghRef(g,hRef)),
      ghf("ghf",(g & mesh.Cf()) - ghRef(g,hRef)),
      p_rgh(IOobject("p_rgh",runTime.timeName(),mesh,IOobject::MUST_READ,IOobject::AUTO_WRITE),mesh),
      turbulence(compressible::turbulenceModel::New(rho,U,phi,thermo)),
      radiation(radiation::radiationModel::New(T)),
      dpdt(IOobject("dpdt",runTime.timeName(),mesh),mesh,dimensionedScalar(dimPressure/dimTime,Zero)),
      K("K",.5*magSqr(U)),
      MRF(mesh), fvOptions(fv::options::New(mesh)),
#ifdef FGM_SPRAY
      slgThermo(mesh,thermo), parcels("sprayCloud",rho,U,g,slgThermo,thermo),
#endif
      initialMassValue(0),
      frozenFlow(false),
      pRefCell(-1),
      pRefValue(0),
      rhoMin("rhoMin",dimDensity,Zero,algorithmDict(m)),
      rhoMax("rhoMax",dimDensity,GREAT,algorithmDict(m))
#ifndef FGM_SPRAY
      ,pressureControl(p,rho,algorithmDict(m),false)
#endif
    {
        // Avoid g/G output collisions on case-insensitive filesystems (P1 G).
        reaction.renameSegregation("Zseg");
        if(Sct<=0 || Cvar<0 || ha.dimensions()!=dimEnergy/dimMass
            || Zmean.dimensions()!=dimless || Zvar.dimensions()!=dimless || C.dimensions()!=dimless)
            FatalErrorInFunction<<"Invalid FGM scalar settings/dimensions"<<exit(FatalError);
        const dictionary& dict=algorithmDict(mesh);
        if(dict.getOrDefault<bool>("transonic",false) || dict.getOrDefault<bool>("consistent",false))
            FatalErrorInFunction<<"Use standard non-transonic, non-consistent "<<dict.dictName()<<exit(FatalError);
        // Force p_rgh to be consistent with p (createFluidFields.H)
        p_rgh = p - rho*gh;
        mesh.setFluxRequired(p_rgh.name());
        initialMassValue = fvc::domainIntegrate(rho).value();
        dict.readIfPresent("frozenFlow", frozenFlow);
#ifdef FGM_SPRAY
        // chtMultiRegionSimpleFoam: reference always set from the SIMPLE dict
        setRefCell(p, p_rgh, dict, pRefCell, pRefValue);
#else
        if(p_rgh.needReference())
            setRefCell(p, p_rgh, dict, pRefCell, pRefValue);
#endif
        turbulence->validate();
        rho.oldTime(); psi.oldTime(); ha.oldTime(); K.oldTime();
        forAll(T.boundaryField(),patchi)
            if(T.boundaryField()[patchi].type()=="compressible::fgmCoupledTemperature"
               && ha.boundaryField()[patchi].type()!="fgmCoupledEnthalpy")
                FatalErrorInFunction<<"FGM coupled T requires fgmCoupledEnthalpy on ha"<<exit(FatalError);
    }

    void storePrevIter()
    {
        p_rgh.storePrevIter();
        rho.storePrevIter();
    }

#ifdef FGM_SPRAY
    // chtMultiRegionSimpleFoam fluid/solveFluid.H
    void solve(const bool energyOnly)
    {
        Info<<"Solving FGM fluid region "<<mesh.name()<<nl;
        const dictionary& simple=algorithmDict(mesh);
        const int nNonOrthCorr=simple.getOrDefault<int>("nNonOrthogonalCorrectors",0);
        const bool momentumPredictor=simple.getOrDefault("momentumPredictor",true);
        if(frozenFlow || energyOnly)
        {
            #include "steadyEEqn.H"
        }
        else
        {
            p_rgh.storePrevIter();
            rho.storePrevIter();
            // One cloud evolution per SIMPLE iteration, not per energy-coupling loop.
            parcels.evolve();
            parcels.updateFGMSources(Zmean);
            #include "steadyUEqn.H"
            #include "../simpleSprayFGMFOAM/FGMEqns.H"
            #include "steadyEEqn.H"
            #include "steadyPEqn.H"
            turbulence->correct();
        }
        thermo.checkPressure();
    }
#else
    // chtMultiRegionFoam fluid/solveFluid.H
    void solve(const int oCorr, const int nOuterCorr, const bool energyOnly)
    {
        Info<<"Solving FGM fluid region "<<mesh.name()<<nl;
        const bool finalIter=(oCorr==nOuterCorr-1);
        const dictionary& pimple=algorithmDict(mesh);
        const int nCorr=pimple.getOrDefault<int>("nCorrectors",1);
        const int nNonOrthCorr=pimple.getOrDefault<int>("nNonOrthogonalCorrectors",0);
        const bool momentumPredictor=pimple.getOrDefault("momentumPredictor",true);
        if(finalIter)mesh.data::add("finalIteration",true);
        if(frozenFlow || energyOnly)
        {
            #include "EEqn.H"
        }
        else
        {
            if(oCorr==0)
            {
                #include "rhoEqn.H"
            }
            #include "UEqn.H"
            #include "../reactingFGMFoam/FGMEqns.H"
            #include "EEqn.H"
            for(int corr=0;corr<nCorr;++corr)
            {
                #include "pEqn.H"
            }
            turbulence->correct();
            rho=thermo.rho();
        }
        if(finalIter)mesh.data::remove("finalIteration");
        thermo.checkPressure();
    }
#endif
};
