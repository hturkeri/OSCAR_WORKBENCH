// SPDX-License-Identifier: GPL-3.0-or-later
#include "wsggP1.H"
#include "addToRunTimeSelectionTable.H"
#include "basicSpecieMixture.H"
#include "basicThermo.H"
#include "boundaryRadiationProperties.H"
#include "constants.H"
#include "fvmLaplacian.H"
#include "fvmSup.H"
#include "MarshakRadiationFixedTemperatureFvPatchScalarField.H"
#include "MarshakRadiationFvPatchScalarField.H"
#include "mixedFvPatchFields.H"
#include "scatterModel.H"

namespace Foam
{
namespace radiation
{
defineTypeNameAndDebug(wsggP1, 0);
addToRadiationRunTimeSelectionTables(wsggP1);

#define WSGG_FIELD(n, r, w) \
    IOobject(n, mesh_.time().timeName(), mesh_, IOobject::r, IOobject::w)
#define WSGG_INIT \
    G_(WSGG_FIELD("G", MUST_READ, AUTO_WRITE), mesh_), \
    qr_(WSGG_FIELD("qr", READ_IF_PRESENT, AUTO_WRITE), mesh_, \
        dimensionedScalar(dimMass/pow3(dimTime), Zero)), \
    a_(WSGG_FIELD("a", NO_READ, AUTO_WRITE), mesh_, \
        dimensionedScalar(dimless/dimLength, Zero)), \
    ratio_(WSGG_FIELD("wsggRatio", NO_READ, NO_WRITE), mesh_, \
        dimensionedScalar(dimless, Zero)), \
    minAbsorption_(0), report_(false), soot_(false), solved_(false)

wsggP1::wsggP1(const volScalarField& T)
:
    radiationModel(typeName, T),
    WSGG_INIT
{
    readCoeffs();
    makeGases();
}

wsggP1::wsggP1(const dictionary& dict, const volScalarField& T)
:
    radiationModel(typeName, dict, T),
    WSGG_INIT
{
    readCoeffs();
    makeGases();
}
#undef WSGG_INIT

void wsggP1::readCoeffs()
{
    minAbsorption_ = coeffs_.getOrDefault<scalar>("minAbsorption", 1e-3);
    report_ = coeffs_.getOrDefault<bool>("report", false);
    soot_ = coeffs_.getOrDefault<bool>("soot", false);
    if (minAbsorption_ <= 0)
    {
        FatalIOErrorInFunction(*this)
            << "wsggP1Coeffs.minAbsorption must be positive [1/m]"
            << exit(FatalIOError);
    }
    // WSGG replaces the absorption model; never ignore another one silently.
    const word other(getOrDefault<word>("absorptionEmissionModel", "none"));
    if (other != "none")
    {
        FatalIOErrorInFunction(*this)
            << "wsggP1 computes the gas absorption itself. "
            << "Set absorptionEmissionModel none (found " << other << ')'
            << exit(FatalIOError);
    }
}

void wsggP1::makeGases()
{
    // "mixed" becomes the constraint type on cyclic, wedge, symmetry,
    // processor... patches.
    const wordList types(mesh_.boundary().size(), "mixed");
    gasG_.setSize(wsgg::nGases);
    gasA_.setSize(wsgg::nGases);
    gasWeight_.setSize(wsgg::nGases);
    forAll(gasG_, i)
    {
        gasG_.set(i, new volScalarField
        (
            WSGG_FIELD(word("wsggG" + Foam::name(i)), NO_READ, NO_WRITE),
            mesh_, dimensionedScalar(G_.dimensions(), Zero), types
        ));
        gasG_[i].primitiveFieldRef() = G_.primitiveField()/wsgg::nGases;
        gasA_.set(i, new volScalarField
        (
            WSGG_FIELD(word("wsggA" + Foam::name(i)), NO_READ, NO_WRITE),
            mesh_, dimensionedScalar(a_.dimensions(), Zero)
        ));
        gasWeight_.set(i, new volScalarField
        (
            WSGG_FIELD(word("wsggW" + Foam::name(i)), NO_READ, NO_WRITE),
            mesh_, dimensionedScalar(dimless, Zero)
        ));
    }
    forAll(G_.boundaryField(), patchi)
    {
        const fvPatchScalarField& Gp = G_.boundaryField()[patchi];
        if
        (
            isA<mixedFvPatchScalarField>(gasG_[0].boundaryField()[patchi])
         && !isA<MarshakRadiationFvPatchScalarField>(Gp)
         && !isA<MarshakRadiationFixedTemperatureFvPatchScalarField>(Gp)
         && Gp.type() != "zeroGradient"
        )
        {
            FatalErrorInFunction
                << "wsggP1 supports MarshakRadiation, "
                << "MarshakRadiationFixedTemperature and zeroGradient on G. "
                << "Patch " << Gp.patch().name() << " has " << Gp.type()
                << exit(FatalError);
        }
    }
}

tmp<volScalarField> wsggP1::moleFraction
(
    const word& name,
    const scalar W
) const
{
    const auto& thermo =
        mesh_.lookupObject<basicThermo>(basicThermo::dictName);
    const dimensionedScalar Wi("W", dimMass/dimMoles, W);
    const word tableField("fgm_Y_" + name);
    if (mesh_.foundObject<volScalarField>(tableField))
    {
        return mesh_.lookupObject<volScalarField>(tableField)*thermo.W()/Wi;
    }
    const auto* mixture = dynamic_cast<const basicSpecieMixture*>(&thermo);
    if (mixture && mixture->contains(name))
    {
        return mixture->Y(name)*thermo.W()/Wi;
    }
    FatalErrorInFunction
        << "wsggP1 needs the mass fraction of " << name << " in region "
        << mesh_.name() << ": neither the FGM table field " << tableField
        << " nor a species " << name << " exists" << exit(FatalError);
    return nullptr;
}

void wsggP1::updateGases()
{
    const volScalarField co2(moleFraction("CO2", 44.0095));
    const volScalarField h2o(moleFraction("H2O", 18.01528));
    const auto& p = mesh_.lookupObject<volScalarField>("p");
    if (p.dimensions() != dimPressure)
    {
        FatalErrorInFunction
            << "wsggP1 needs an absolute pressure field p in Pa"
            << exit(FatalError);
    }
    // Volume fraction of the soot model (function object fgmSoot)
    const volScalarField* soot = nullptr;
    if (soot_)
    {
        soot = mesh_.findObject<volScalarField>("sootFv");
        if (!soot)
        {
            FatalErrorInFunction
                << "wsggP1Coeffs.soot needs the field sootFv: add the "
                << "function object fgmSoot or switch soot off"
                << exit(FatalError);
        }
    }
    // One loop body for the cells and for the faces of each patch.
    const auto evaluate = [&]
    (
        const scalarField& T, const scalarField& pressure,
        const scalarField& xc, const scalarField& xh,
        const scalarField& fv, const label patchi
    )
    {
        const auto field = [patchi](volScalarField& f) -> scalarField&
        {
            return patchi < 0
              ? static_cast<scalarField&>(f.primitiveFieldRef())
              : static_cast<scalarField&>(f.boundaryFieldRef()[patchi]);
        };
        scalarField& mean = field(a_);
        scalarField& ratio = field(ratio_);
        mean = 0;
        FixedList<scalarField*, wsgg::nGases> a, w;
        forAll(a, i)
        {
            a[i] = &field(gasA_[i]);
            w[i] = &field(gasWeight_[i]);
        }
        forAll(T, j)
        {
            const scalar c = max(xc[j], scalar(0)), h = max(xh[j], scalar(0));
            ratio[j] = h/max(c, SMALL);
            const wsgg::State s = wsgg::evaluate(ratio[j], T[j]);
            const scalar partial = (c + h)*pressure[j]/101325.;
            // Soot is gray: it adds to every gas and to the clear window.
            const scalar particles =
                fv.size() ? wsgg::sootAbsorption(fv[j], T[j]) : scalar(0);
            forAll(a, i)
            {
                (*w[i])[j] = s.weight[i];
                (*a[i])[j] = max
                (
                    s.kappaPressure[i]*partial + particles, minAbsorption_
                );
                mean[j] += s.weight[i]*(*a[i])[j];
            }
        }
    };
    evaluate
    (
        T_.primitiveField(), p.primitiveField(),
        co2.primitiveField(), h2o.primitiveField(),
        soot ? soot->primitiveField() : scalarField::null(), -1
    );
    forAll(T_.boundaryField(), patchi)
    {
        evaluate
        (
            T_.boundaryField()[patchi], p.boundaryField()[patchi],
            co2.boundaryField()[patchi], h2o.boundaryField()[patchi],
            soot ? soot->boundaryField()[patchi] : scalarField::null(), patchi
        );
    }
}

void wsggP1::updateWalls(const label gas, const volScalarField& gamma)
{
    const auto& properties = boundaryRadiationProperties::New(mesh_);
    forAll(mesh_.boundary(), patchi)
    {
        fvPatchScalarField& field = gasG_[gas].boundaryFieldRef()[patchi];
        if (!isA<mixedFvPatchScalarField>(field)) continue;
        auto& wall = refCast<mixedFvPatchScalarField>(field);
        const fvPatchScalarField& Gp = G_.boundaryField()[patchi];
        wall.refGrad() = 0;
        wall.refValue() = 0;
        wall.valueFraction() = 0;
        if (Gp.type() == "zeroGradient") continue;

        scalarField Tw(T_.boundaryField()[patchi]);
        if (isA<MarshakRadiationFixedTemperatureFvPatchScalarField>(Gp))
        {
            Tw = refCast
                <const MarshakRadiationFixedTemperatureFvPatchScalarField>(Gp)
                .Trad();
        }
        const scalarField emissivity(properties.emissivity(patchi)());
        const scalarField Ep(emissivity/(2*(scalar(2) - emissivity)));
        const scalarField& ratio = ratio_.boundaryField()[patchi];
        forAll(Tw, facei)
        {
            // Weights at the radiating temperature, which need not be the
            // temperature of the patch.
            wall.refValue()[facei] =
                4*constant::physicoChemical::sigma.value()
               *wsgg::evaluate(ratio[facei], Tw[facei]).weight[gas]
               *pow4(Tw[facei]);
        }
        const scalarField resistance
        (
            gamma.boundaryField()[patchi]*mesh_.boundary()[patchi].deltaCoeffs()
        );
        wall.valueFraction() = Ep/(Ep + resistance);
    }
}

void wsggP1::calculate()
{
    solved_ = true;
    updateGases();
    const dimensionedScalar& sigma = constant::physicoChemical::sigma;
    const volScalarField black(4*sigma*pow4(T_));

    volScalarField::Internal total(G_.internalField()*scalar(0));
    volScalarField::Boundary& qrBf = qr_.boundaryFieldRef();
    PtrList<scalarField> patchTotal(mesh_.boundary().size());
    forAll(patchTotal, patchi)
    {
        patchTotal.set
        (
            patchi, new scalarField(mesh_.boundary()[patchi].size(), Zero)
        );
        if (!G_.boundaryField()[patchi].coupled()) qrBf[patchi] = Zero;
    }

    scalarList loss(gasG_.size(), Zero);
    forAll(gasG_, i)
    {
        volScalarField& Gi = gasG_[i];
        const volScalarField& ai = gasA_[i];
        volScalarField diffusion(3.0*ai);
        if (scatter_) diffusion += scatter_->sigmaEff();
        const volScalarField gamma("gammaRad", 1.0/diffusion);
        updateWalls(i, gamma);
        fvScalarMatrix equation
        (
            fvm::laplacian(gamma, Gi, "laplacian(gammaRad,G)")
          - fvm::Sp(ai, Gi)
         ==
          - ai*gasWeight_[i]*black
        );
        // All gases use the "G" entry of fvSolution.
        equation.solve(mesh_.solverDict("G"));

        total += Gi.internalField();
        forAll(patchTotal, patchi)
        {
            const fvPatchScalarField& Gp = Gi.boundaryField()[patchi];
            patchTotal[patchi] += Gp;
            if (!Gp.coupled())
            {
                qrBf[patchi] -= gamma.boundaryField()[patchi]*Gp.snGrad();
            }
        }
        if (report_)
        {
            loss[i] = gSum
            (
                ai.primitiveField()*mesh_.V()
               *(
                    gasWeight_[i].primitiveField()*black.primitiveField()
                  - Gi.primitiveField()
                )
            );
        }
    }
    G_.primitiveFieldRef() = total;
    forAll(patchTotal, patchi)
    {
        G_.boundaryFieldRef()[patchi] == patchTotal[patchi];
    }
    if (report_)
    {
        Info<< "WSGG net radiative loss of the gas [W]: " << sum(loss)
            << ", by gas (first: clear window) " << flatOutput(loss) << nl;
    }
}

bool wsggP1::read()
{
    if (!radiationModel::read()) return false;
    readCoeffs();
    return true;
}

void wsggP1::ensureSolved() const
{
    // The energy equation asks for the sources before the first correct(),
    // also after a restart, where the split of G between gases is not stored.
    if (!solved_) const_cast<wsggP1&>(*this).calculate();
}

tmp<volScalarField> wsggP1::Rp() const
{
    ensureSolved();
    return tmp<volScalarField>
    (
        new volScalarField
        (
            IOobject
            (
                "Rp", mesh_.time().timeName(), mesh_,
                IOobject::NO_READ, IOobject::NO_WRITE, false
            ),
            4.0*a_*constant::physicoChemical::sigma
        )
    );
}

tmp<volScalarField::Internal> wsggP1::Ru() const
{
    ensureSolved();
    tmp<volScalarField::Internal> source
    (
        gasA_[0].internalField()*gasG_[0].internalField()
    );
    for (label i = 1; i < gasG_.size(); ++i)
    {
        source.ref() += gasA_[i].internalField()*gasG_[i].internalField();
    }
    return source;
}
}
}
