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
// SIMPLE stores the previous iteration of the registered density. Restore
// the relaxed checkpoint before creating phi or entering simple.loop().
// A fresh case (including a non-zero initial time) has no saved step index.
{
    label first = runTime.startTimeIndex();
    label last = first;
    reduce(first, minOp<label>());
    reduce(last, maxOp<label>());
    if (first != last)
    {
        FatalErrorInFunction
            << "Inconsistent restart indices across ranks: " << first
            << " to " << last << exit(FatalError);
    }
    if (first > 0)
    {
        IOobject savedIO
        (
            "rho", runTime.timeName(), mesh,
            IOobject::READ_IF_PRESENT, IOobject::NO_WRITE, false
        );
        const fileName path(savedIO.objectPath());
        bool readable = false;
        if (fileHandler().type() == "uncollated")
        {
            // Check the exact local time, not a previous instance or the
            // undecomposed case. Never silently prefer one of two copies.
            const fileName zipped(path + ".gz");
            const bool plain = isFile(path, false, false);
            const bool gzip = isFile(zipped, false, false);
            if (plain != gzip && !exists(plain ? zipped : path, false, false))
            {
                IFstream input(path);
                dictionary header;
                readable = savedIO.readHeader(header, input)
                    && savedIO.headerClassName() == volScalarField::typeName
                    && header.get<word>("object") == "rho"
                    && (!header.found("location")
                        || header.get<Foam::string>("location") == runTime.timeName());
            }
        }
        else
        {
            readable = savedIO.typeHeaderOk<volScalarField>(true, false, false);
        }
        if (!readable)
        {
            Pout << "OSCAR_RHO_ERROR rank=" << Pstream::myProcNo()
                 << " missing, ambiguous or invalid field " << path << endl;
        }
        reduce(readable, andOp<bool>());
        if (!readable)
        {
            FatalErrorInFunction
                << "Cannot restore rho at " << runTime.timeName()
                << ". Select a complete checkpoint." << exit(FatalError);
        }

        savedIO.readOpt(IOobject::MUST_READ);
        const volScalarField saved(savedIO, mesh, false);
        const auto validDensity = [](const scalarField& values)
        {
            for (const scalar value : values)
                if (!(value > 0) || !std::isfinite(value)) return false;
            return true;
        };
        bool valid = saved.dimensions() == dimDensity
                  && validDensity(saved.primitiveField());
        for (const auto& patch : saved.boundaryField())
            valid = valid && validDensity(patch);
        if (!valid)
        {
            Pout << "OSCAR_RHO_ERROR rank=" << Pstream::myProcNo()
                 << " invalid dimensions or density in " << path << endl;
        }
        reduce(valid, andOp<bool>());
        if (!valid)
        {
            FatalErrorInFunction
                << "Restart rho must be finite, positive and in kg/m^3."
                << exit(FatalError);
        }
        // Retain the solver's field registration and patch types.
        rho.primitiveFieldRef() = saved.primitiveField();
        rho.boundaryFieldRef() == saved.boundaryField();
        Info<< "Restored relaxed rho at " << runTime.timeName() << endl;
    }
}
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
