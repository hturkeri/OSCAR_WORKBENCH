// SPDX-License-Identifier: GPL-3.0-or-later
// Region ownership wrapper around the existing FGM SIMPLE/PIMPLE equations.
class FluidRegion
{
public:
    fvMesh& mesh;
    const Time& runTime;
#ifdef FGM_SPRAY
    simpleControl simple;
#else
    pimpleControl pimple;
#endif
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
    autoPtr<compressible::turbulenceModel> turbulence;
    autoPtr<radiation::radiationModel> radiation;
    volScalarField dpdt, K;
    IOMRFZoneList MRF;
    fv::options& fvOptions;
    const uniformDimensionedVectorField& g;
    // constant/<region>/fgmIgnitionProperties; no file means no ignition.
    FGMIgnition ignition;
#ifdef FGM_SPRAY
    SLGThermo slgThermo;
    fgmSprayCloud parcels;
    const dimensionedScalar rhoMin, rhoMax;
#else
    Foam::pressureControl pressureControl;
#endif
    scalar cumulativeContErr = 0;

    FluidRegion(fvMesh& m, const uniformDimensionedVectorField& gravity)
    : mesh(m), runTime(m.time()),
#ifdef FGM_SPRAY
      simple(m),
#else
      pimple(m),
#endif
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
      phi(IOobject("phi",runTime.timeName(),mesh,IOobject::READ_IF_PRESENT,IOobject::AUTO_WRITE),fvc::flux(rho*U)),
      turbulence(compressible::turbulenceModel::New(rho,U,phi,thermo)),
      radiation(radiation::radiationModel::New(T)),
      dpdt(IOobject("dpdt",runTime.timeName(),mesh),mesh,dimensionedScalar(dimPressure/dimTime,Zero)),
      K(IOobject("K",runTime.timeName(),mesh),.5*magSqr(U)),
      MRF(mesh), fvOptions(fv::options::New(mesh)), g(gravity),
      ignition(mesh,reaction.table()),
#ifdef FGM_SPRAY
      slgThermo(mesh,thermo), parcels("sprayCloud",rho,U,g,slgThermo,thermo),
      rhoMin("rhoMin",dimDensity,Zero,simple.dict()),
      rhoMax("rhoMax",dimDensity,GREAT,simple.dict())
#else
      pressureControl(p,rho,pimple.dict(),false)
#endif
    {
        // Avoid g/G output collisions on case-insensitive filesystems (P1 G).
        reaction.renameSegregation("Zseg");
        if(Sct<=0 || Cvar<0 || ha.dimensions()!=dimEnergy/dimMass
            || Zmean.dimensions()!=dimless || Zvar.dimensions()!=dimless || C.dimensions()!=dimless)
            FatalErrorInFunction<<"Invalid FGM scalar settings/dimensions"<<exit(FatalError);
        mesh.setFluxRequired(p.name());
        turbulence->validate();
#ifdef FGM_SPRAY
        if(ignition.enabled())
        {
            if(parcels.solution().active() && !parcels.solution().transient())
                FatalErrorInFunction<<"Timed ignition requires transient spray in region "<<mesh.name()
                    <<exit(FatalError);
            if(simple.dict().found("residualControl") && simple.dict().subDict("residualControl").size())
                FatalErrorInFunction<<"Remove SIMPLE residualControl for timed ignition; use controlDict endTime"
                    <<exit(FatalError);
        }
        #include "../simpleSprayFGMFOAM/restoreDensity.H"
#endif
        rho.oldTime(); psi.oldTime(); ha.oldTime(); K.oldTime();
        forAll(T.boundaryField(),patchi)
            if(T.boundaryField()[patchi].type()=="compressible::fgmCoupledTemperature"
               && ha.boundaryField()[patchi].type()!="fgmCoupledEnthalpy")
                FatalErrorInFunction<<"FGM coupled T requires fgmCoupledEnthalpy on ha"<<exit(FatalError);
    }

    // Same treatment as simpleSprayFGMFOAM. rho keeps the value of the last
    // pressure step: only the equations may take the new table state into it.
    void ignite()
    {
        ignition.update();
        if(!ignition.active()) return;
        ignition.apply(Zmean,Zvar,C,ha);
        Zmean.correctBoundaryConditions(); Zvar.correctBoundaryConditions();
        C.correctBoundaryConditions(); ha.correctBoundaryConditions();
        thermo.correct();
    }

    void advance(const bool firstCoupling)
    {
        Info<<"Solving FGM fluid region "<<mesh.name()<<nl;
#ifdef FGM_SPRAY
        if(simple.dict().getOrDefault<bool>("transonic",false) || simple.dict().getOrDefault<bool>("consistent",false))
            FatalErrorInFunction<<"Use standard non-transonic SIMPLE"<<exit(FatalError);
        p.storePrevIter(); rho.storePrevIter();
        ignite();
        // No table query here: the state of the last ha step carries over.
        // One cloud evolution per global SIMPLE iteration, not per CHT sweep.
        if(firstCoupling) {parcels.evolve(); parcels.updateFGMSources(Zmean);}
        #include "../simpleSprayFGMFOAM/UEqn.H"
        #include "../simpleSprayFGMFOAM/FGMEqns.H"
        #include "steadyEEqn.H"
        #include "../simpleSprayFGMFOAM/pEqn.H"
        turbulence->correct();
        // pEqn.H has checked the pressure and relaxed rho. Resetting rho to
        // the table value here would undo that relaxation.
#else
        if(firstCoupling)
        {
            #include "rhoEqn.H"
        }
        while(pimple.loop())
        {
            if(pimple.transonic() || pimple.consistent())
                FatalErrorInFunction<<"Use non-transonic, non-consistent PIMPLE"<<exit(FatalError);
            ignite();
            #include "UEqn.H"
            // FGMEqns.H queries no table; the ha step (EEqn.H) does.
            #include "../reactingFGMFoam/FGMEqns.H"
            #include "EEqn.H"
            while(pimple.correct())
            {
                #include "pEqn.H"
            }
            if(pimple.turbCorr())turbulence->correct();
        }
        // Table state of the last ha step is kept; only the pressure range is checked.
        thermo.checkPressure(); rho=thermo.rho();
#endif
        ignition.report(reaction);
    }
};
