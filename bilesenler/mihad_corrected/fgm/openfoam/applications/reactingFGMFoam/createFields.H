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
// Optional coupled-state evaluation of the explicit reaction source.
const Switch coupledProgressSource
(
    fgmProperties.getOrDefault<Switch>("coupledProgressSource", false)
);
if (coupledProgressSource)
    Info << "FGM progress source: consistent outer-iteration state" << nl;
fileName tablePath(fgmProperties.get<fileName>("table"));
tablePath.expand();
if(!tablePath.isAbsolute())tablePath=runTime.globalPath()/tablePath;
FGMCombustion reaction(mesh,Zmean,Zvar,C,ha,tablePath);
FGMThermo thermo(mesh,reaction,ha);
volScalarField rho(IOobject("rho",runTime.timeName(),mesh,IOobject::NO_READ,IOobject::AUTO_WRITE),thermo.rho());
volVectorField U(IOobject("U",runTime.timeName(),mesh,IOobject::MUST_READ,IOobject::AUTO_WRITE),mesh);
volScalarField& p=thermo.p();
const volScalarField& psi=thermo.psi();
const volScalarField& T=thermo.T();
#include "compressibleCreatePhi.H"
pressureControl pressureControl(p,rho,pimple.dict(),false);
mesh.setFluxRequired(p.name());
autoPtr<compressible::turbulenceModel> turbulence(compressible::turbulenceModel::New(rho,U,phi,thermo));
#include "createDpdt.H"
#include "createK.H"
#include "createMRF.H"
#include "createFvOptions.H"
