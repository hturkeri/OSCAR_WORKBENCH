#define READ_FGM(name) volScalarField name(IOobject(#name,runTime.timeName(),mesh,IOobject::MUST_READ,IOobject::AUTO_WRITE),mesh)
READ_FGM(Zmean);
READ_FGM(Zvar);
READ_FGM(C);
READ_FGM(ha);
#undef READ_FGM
if(Zmean.dimensions()!=dimless || Zvar.dimensions()!=dimless || C.dimensions()!=dimless || ha.dimensions()!=dimEnergy/dimMass)
    FatalErrorInFunction<<"Invalid transported field dimensions"<<exit(FatalError);
IOdictionary fgmProperties(IOobject("fgmProperties",runTime.constant(),mesh,IOobject::MUST_READ,IOobject::NO_WRITE));
scalar Sct=fgmProperties.getOrDefault<scalar>("Sct",.7);
scalar Cvar=fgmProperties.getOrDefault<scalar>("varianceDissipation",2.);
if(Sct<=0 || Cvar<0)FatalErrorInFunction<<"Invalid scalar closure coefficients"<<exit(FatalError);
fileName tablePath(fgmProperties.get<fileName>("table"));
tablePath.expand();
if(!tablePath.isAbsolute())tablePath=runTime.globalPath()/tablePath;
FGMCombustion reaction(mesh,Zmean,Zvar,C,ha,tablePath);
IOdictionary carrier(IOobject("fgmCarrierThermo",runTime.constant(),mesh,IOobject::MUST_READ,IOobject::NO_WRITE));
#ifdef FGM_RHO_THERMO
FGMRhoSprayThermo thermo(mesh,reaction,ha,carrier);
Info<<"FGM density storage: rhoThermo (correctRho by psi*d(p))"<<nl;
#else
FGMSprayThermo thermo(mesh,reaction,ha,carrier);
#endif
volScalarField rho(IOobject("rho",runTime.timeName(),mesh,IOobject::NO_READ,IOobject::AUTO_WRITE),thermo.rho());
#include "restoreDensity.H"
volVectorField U(IOobject("U",runTime.timeName(),mesh,IOobject::MUST_READ,IOobject::AUTO_WRITE),mesh);
volScalarField& p=thermo.p();
const volScalarField& psi=thermo.psi();
#include "compressibleCreatePhi.H"
const dimensionedScalar rhoMax("rhoMax",dimDensity,GREAT,simple.dict());
const dimensionedScalar rhoMin("rhoMin",dimDensity,Zero,simple.dict());
#ifdef FGM_RHO_THERMO
// Optional absolute-pressure limits, as in simpleReactingParcelFoam: active
// only with pMin/pMax in SIMPLE. rhoMin/rhoMax must not be converted to them.
dictionary pressureSettings(simple.dict());
pressureSettings.remove("rhoMin");
pressureSettings.remove("rhoMax");
pressureControl pressureControl(p,rho,pressureSettings,false);
#endif
mesh.setFluxRequired(p.name());
autoPtr<compressible::turbulenceModel> turbulence(compressible::turbulenceModel::New(rho,U,phi,thermo));


#include "createMRF.H"
#include "createFvOptions.H"

#include "readGravitationalAcceleration.H"
SLGThermo slgThermo(mesh,thermo);
fgmSprayCloud parcels("sprayCloud",rho,U,g,slgThermo,thermo);

// Keep g distinct from radiation G on case-insensitive filesystems.
autoPtr<radiation::radiationModel> radiation(radiation::radiationModel::New(thermo.T()));
if(mesh.foundObject<volScalarField>("G"))reaction.renameSegregation("Zseg");
