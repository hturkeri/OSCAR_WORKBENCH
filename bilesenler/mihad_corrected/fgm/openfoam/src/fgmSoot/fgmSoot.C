// SPDX-License-Identifier: GPL-3.0-or-later
#include "fgmSoot.H"
#include "FGMProgressPdf.H"
#include "addToRunTimeSelectionTable.H"
#include "fvm.H"
#include "fvc.H"
#include "inletOutletFvPatchFields.H"
#include "ITstream.H"
#include "wallFvPatch.H"

namespace Foam
{
namespace functionObjects
{
defineTypeNameAndDebug(fgmSoot, 0);
addToRunTimeSelectionTable(functionObject, fgmSoot, dictionary);

namespace
{
//- Integrals of the linear hat functions of the axis z against the Favre PDF of
//  mean z[im] and variance g*mean*(1 - mean): beta_weights() and
//  three_delta_weights() of the table generator (pdf_table.py).
void pdfWeights
(
    const scalarField& z, const label im, const scalar g,
    const bool threeDelta, scalarField& w
)
{
    const label last = z.size() - 1;
    const scalar mean = z[im];
    w = 0;
    if (im == 0 || im == last || g <= 0)
    {
        w[im] = 1;
        return;
    }
    if (threeDelta || g >= 1)
    {
        w[im] = 1 - g;
        w[0] += g*(1 - mean);
        w[last] += g*mean;
        return;
    }
    const scalar s = (1 - g)/g, a = mean*s, b = (1 - mean)*s;
    for (label j = 0; j < last; ++j)
    {
        const scalar m0 = FGMProgressPdf::mass(a, b, z[j], z[j+1]);
        const scalar m1 = mean*FGMProgressPdf::mass(a + 1, b, z[j], z[j+1]);
        w[j] += (z[j+1]*m0 - m1)/(z[j+1] - z[j]);
        w[j+1] += (m1 - z[j]*m0)/(z[j+1] - z[j]);
    }
}

void locate(const scalarField& axis, const scalar x, label& left, scalar& t)
{
    label low = 0, high = axis.size() - 1;
    while (high - low > 1)
    {
        const label mid = (low + high)/2;
        if (axis[mid] <= x) low = mid; else high = mid;
    }
    left = low;
    t = min(max((x - axis[low])/(axis[low+1] - axis[low]), scalar(0)), scalar(1));
}

//- Field of the mesh registry, created if it is not there yet
template<class Field, class... Args>
Field& registered(const IOobject& io, const Args&... args)
{
    const auto& mesh = refCast<const fvMesh>(io.db());
    if (auto* old = mesh.getObjectPtr<Field>(io.name())) return *old;
    return regIOobject::store(new Field(io, mesh, args...));
}
}

wordList fgmSoot::patchTypes() const
{
    // Soot-free gas enters through every opening. Constraint patches (cyclic,
    // wedge, processor...) keep their own type.
    wordList types(mesh_.boundary().size(), inletOutletFvPatchScalarField::typeName);
    forAll(types, patchi)
    {
        if (isA<wallFvPatch>(mesh_.boundary()[patchi])) types[patchi] = "zeroGradient";
    }
    return types;
}

#define SOOT_FIELD(name, r, dims, ...) registered<volScalarField>( \
    IOobject(name, mesh_.time().timeName(), mesh_, IOobject::r, IOobject::AUTO_WRITE), \
    dimensionedScalar(dims, Zero), ##__VA_ARGS__)

fgmSoot::fgmSoot(const word& name, const Time& runTime, const dictionary& dict)
:
    fvMeshFunctionObject(name, runTime, dict),
    Y_(SOOT_FIELD("Ysoot", READ_IF_PRESENT, dimless, patchTypes())),
    n_(SOOT_FIELD("nSoot", READ_IF_PRESENT, inv(dimMass), patchTypes())),
    fv_(SOOT_FIELD("sootFv", NO_READ, dimless)),
    d_(SOOT_FIELD("sootDiameter", NO_READ, dimLength))
{
    const char* names[nRates] = {"sootInception", "sootGrowth", "sootOxidation"};
    cellRates_.setSize(nRates);
    forAll(cellRates_, i)
    {
        cellRates_.set(i, &registered<volScalarField::Internal>
        (
            IOobject(names[i], mesh_.time().timeName(), mesh_,
                IOobject::NO_READ, IOobject::NO_WRITE),
            dimensionedScalar(dimless, Zero)
        ));
    }
    read(dict);
    updateDerived();
}
#undef SOOT_FIELD

bool fgmSoot::read(const dictionary& dict)
{
    fvMeshFunctionObject::read(dict);
    k_.read(dict);
    pdf_ = dict.getOrDefault<word>("pdf", "beta");
    if (pdf_ != "beta" && pdf_ != "threeDelta")
    {
        FatalIOErrorInFunction(dict)
            << "pdf must be beta or threeDelta" << exit(FatalIOError);
    }
    Sct_ = dict.getOrDefault<scalar>("Sct", 1);
    relax_ = dict.getOrDefault<scalar>("relaxation", 0.9);
    sweeps_ = dict.getOrDefault<label>("sweeps", 1);
    report_ = dict.getOrDefault<bool>("report", true);
    if (Sct_ <= 0 || relax_ <= 0 || relax_ > 1 || sweeps_ < 1)
    {
        FatalIOErrorInFunction(dict)
            << "Sct must be positive, relaxation in (0,1] and sweeps at least 1"
            << exit(FatalIOError);
    }
    if (dict.found("convection"))
    {
        scheme_ = dict.lookup("convection");
    }
    else
    {
        scheme_ = tokenList({token(word("Gauss")), token(word("upwind"))});
    }
    solver_ = dict.subOrEmptyDict("solver");
    solver_.add("solver", "PBiCGStab");
    solver_.add("preconditioner", "DILU");
    solver_.add("tolerance", 1e-10);
    solver_.add("relTol", 0.01);
    makeRates();
    return true;
}

void fgmSoot::makeRates()
{
    const auto& properties = mesh_.lookupObject<IOdictionary>("fgmProperties");
    fileName path(properties.get<fileName>("table"));
    path.expand();
    if (!path.isAbsolute()) path = time_.globalPath()/path;
    const FGMTable table(path);

    axes_.setSize(4);
    forAll(axes_, a) axes_[a] = table.axis(a);
    const scalarField &Z = axes_[0], &G = axes_[1], &C = axes_[2], &H = axes_[3];
    const label nz = Z.size(), nc = C.size(), nh = H.size();

    // Laminar states: the Zseg = 0 part of the table. Rates per kg of gas,
    // because the PDF is mass weighted (Favre).
    const label iT = table.field("T_K"), iRho = table.field("rho_kg_m3");
    const label iC2H2 = table.field("Y_C2H2"), iOH = table.field("Y_OH");
    const label iO2 = table.field("Y_O2");
    scalarList perKg(nz*nc*nh*nRates), volume(nz*nc*nh);
    label at = 0;
    forAll(Z, i) forAll(C, k) forAll(H, l)
    {
        FGMTable::Stencil s;
        table.stencil(Z[i], 0, C[k], H[l], s);
        const auto get = [&](const label f) { return table.interpolate(s, f); };
        const scalar rho = get(iRho);
        const soot::Rates r
        (
            k_, get(iT),
            rho*max(get(iC2H2), scalar(0))/26.038,
            rho*max(get(iOH), scalar(0))/17.007,
            rho*max(get(iO2), scalar(0))/31.998
        );
        volume[at] = 1/rho;
        perKg[at*nRates + INCEPTION] = r.inception/rho;
        perKg[at*nRates + GROWTH] = r.growth/rho;
        perKg[at*nRates + OXIDATION] = r.oxidation/rho;
        ++at;
    }

    rates_.setSize(nz*G.size()*nc*nh*nRates);
    scalarField w(nz);
    scalar* out = rates_.data();
    forAll(Z, i) forAll(G, j)
    {
        pdfWeights(Z, i, G[j], pdf_ == "threeDelta", w);
        for (label state = 0; state < nc*nh; ++state)
        {
            scalar v = 0;
            FixedList<scalar, nRates> sum(Zero);
            forAll(w, m)
            {
                const label node = m*nc*nh + state;
                v += w[m]*volume[node];
                forAll(sum, r) sum[r] += w[m]*perKg[node*nRates + r];
            }
            forAll(sum, r) *out++ = sum[r]/v;
        }
    }
    Info<< type() << ' ' << name() << ": Moss-Brookes rates averaged with the "
        << pdf_ << " PDF on " << rates_.size()/nRates << " table nodes" << endl;
}

const volScalarField& fgmSoot::segregation() const
{
    // The solver renames g when the radiation field G exists.
    return mesh_.lookupObject<volScalarField>
    (
        mesh_.foundObject<volScalarField>("Zseg") ? "Zseg" : "g"
    );
}

void fgmSoot::updateCellRates()
{
    const volScalarField* x[4] =
    {
        &mesh_.lookupObject<volScalarField>("Zmean"),
        &segregation(),
        &mesh_.lookupObject<volScalarField>("cNorm"),
        &mesh_.lookupObject<volScalarField>("eta")
    };
    forAll(Y_, celli)
    {
        label left[4];
        scalar t[4];
        for (label a = 0; a < 4; ++a) locate(axes_[a], (*x[a])[celli], left[a], t[a]);
        scalar sum[nRates] = {0, 0, 0};
        for (label corner = 0; corner < 16; ++corner)
        {
            label node = 0;
            scalar w = 1;
            for (label a = 0; a < 4; ++a)
            {
                const label b = (corner >> a) & 1;
                node = node*axes_[a].size() + left[a] + b;
                w *= b ? t[a] : 1 - t[a];
            }
            for (label r = 0; r < nRates; ++r) sum[r] += w*rates_[node*nRates + r];
        }
        for (label r = 0; r < nRates; ++r) cellRates_[r][celli] = sum[r];
    }
}

void fgmSoot::solve()
{
    const auto& rho = mesh_.lookupObject<volScalarField>("rho");
    const auto& T = mesh_.lookupObject<volScalarField>("T");
    const auto& phi = mesh_.lookupObject<surfaceScalarField>("phi");
    volScalarField D
    (
        IOobject("Dsoot", mesh_.time().timeName(), mesh_,
            IOobject::NO_READ, IOobject::NO_WRITE, false),
        mesh_, dimensionedScalar(dimDynamicViscosity, Zero)
    );
    if (const auto* nut = mesh_.findObject<volScalarField>("nut")) D = rho*(*nut)/Sct_;

    const auto source = [&](const dimensionSet& dims)
    {
        return volScalarField::Internal
        (
            IOobject("sootSource", mesh_.time().timeName(), mesh_,
                IOobject::NO_READ, IOobject::NO_WRITE, false),
            mesh_, dimensionedScalar(dims, Zero)
        );
    };
    volScalarField::Internal
        SuY(source(dimDensity/dimTime)), SpY(source(dimDensity/dimTime)),
        SuN(source(dimless/dimVolume/dimTime)), SpN(source(dimDensity/dimTime));

    const scalar area = soot::areaFactor(k_), dMin = soot::minDiameter(k_);
    forAll(Y_, i)
    {
        const scalar M = rho[i]*max(Y_[i], scalar(0));
        const scalar N = rho[i]*max(n_[i], scalar(0))*soot::Nnorm;
        const scalar inception = cellRates_[INCEPTION][i];
        SuY[i] = k_.Mp*inception;
        SuN[i] = soot::NA*inception/soot::Nnorm;
        if (N > VSMALL && M > VSMALL)
        {
            // Particles never count as smaller than an incipient one: this
            // bounds the implicit coefficients when the soot has burnt out.
            const scalar d = max(soot::diameter(k_, M, N), dMin);
            const scalar surface = area*cbrt(N)*pow(M, 2./3.);
            SuY[i] += cellRates_[GROWTH][i]*surface;
            // Sinks are implicit: Ysoot and nSoot stay positive.
            SpY[i] = rho[i]*cellRates_[OXIDATION][i]*6/(k_.rho*d);
            SpN[i] = rho[i]*N*soot::coagulation(k_, T[i], d);
        }
    }

    const auto transport = [&]
    (
        volScalarField& f,
        const volScalarField::Internal& Su, const volScalarField::Internal& Sp
    )
    {
        ITstream scheme(word("convection"), scheme_);
        fvScalarMatrix equation
        (
            fvm::ddt(rho, f)
          + fv::convectionScheme<scalar>::New(mesh_, phi, scheme)().fvmDiv(phi, f)
          - fvm::laplacian(D, f, "laplacian(Dsoot,Ysoot)")
          + fvm::Sp(Sp, f)
         ==
            Su
        );
        equation.relax(relax_);
        equation.solve(solver_);
    };
    transport(n_, SuN, SpN);
    transport(Y_, SuY, SpY);
}

void fgmSoot::updateDerived()
{
    const auto* rho = mesh_.findObject<volScalarField>("rho");
    if (!rho) return;
    const auto derive = [&]
    (
        const scalarField& r, const scalarField& Y, const scalarField& n,
        scalarField& fv, scalarField& d
    )
    {
        forAll(fv, i)
        {
            const scalar M = r[i]*max(Y[i], scalar(0));
            const scalar N = r[i]*max(n[i], scalar(0))*soot::Nnorm;
            fv[i] = M/k_.rho;
            // No diameter without a measurable amount of soot (1e-6 ppm)
            d[i] = fv[i] > 1e-12 && N > VSMALL ? soot::diameter(k_, M, N) : 0;
        }
    };
    derive(rho->primitiveField(), Y_, n_, fv_.primitiveFieldRef(), d_.primitiveFieldRef());
    forAll(fv_.boundaryField(), patchi)
    {
        derive
        (
            rho->boundaryField()[patchi], Y_.boundaryField()[patchi],
            n_.boundaryField()[patchi], fv_.boundaryFieldRef()[patchi],
            d_.boundaryFieldRef()[patchi]
        );
    }
}

void fgmSoot::report() const
{
    const auto& rho = mesh_.lookupObject<volScalarField>("rho");
    const auto& phi = mesh_.lookupObject<surfaceScalarField>("phi");
    Info<< "Soot: mass [kg] "
        << gSum(rho.primitiveField()*Y_.primitiveField()*mesh_.V())
        << ", max volume fraction [ppm] " << 1e6*gMax(fv_.primitiveField())
        << ", outflow [kg/s]";
    forAll(mesh_.boundary(), patchi)
    {
        const fvPatch& patch = mesh_.boundary()[patchi];
        if (patch.coupled() || isA<wallFvPatch>(patch)) continue;
        const scalarField flux(phi.boundaryField()[patchi]*Y_.boundaryField()[patchi]);
        if (!isA<inletOutletFvPatchScalarField>(Y_.boundaryField()[patchi])) continue;
        const scalar out = gSum(flux);
        if (mag(out) > SMALL*SMALL) Info<< ' ' << patch.name() << ' ' << out;
    }
    Info<< nl << endl;
}

bool fgmSoot::execute()
{
    updateCellRates();
    for (label i = 0; i < sweeps_; ++i) solve();
    updateDerived();
    if (report_) report();
    return true;
}

bool fgmSoot::write()
{
    // Registered fields: written with the solver fields at every write time.
    return true;
}
}
}
