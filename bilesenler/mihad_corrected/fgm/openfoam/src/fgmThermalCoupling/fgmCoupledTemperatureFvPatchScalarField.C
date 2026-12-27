/*---------------------------------------------------------------------------*\
  =========                 |
  \\      /  F ield         | OpenFOAM: The Open Source CFD Toolbox
   \\    /   O peration     |
    \\  /    A nd           | www.openfoam.com
     \\/     M anipulation  |
-------------------------------------------------------------------------------
    Copyright (C) 2011-2016 OpenFOAM Foundation
    Copyright (C) 2019-2021 OpenCFD Ltd.
-------------------------------------------------------------------------------
License
    This file is part of OpenFOAM.

    OpenFOAM is free software: you can redistribute it and/or modify it
    under the terms of the GNU General Public License as published by
    the Free Software Foundation, either version 3 of the License, or
    (at your option) any later version.

    OpenFOAM is distributed in the hope that it will be useful, but WITHOUT
    ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or
    FITNESS FOR A PARTICULAR PURPOSE.  See the GNU General Public License
    for more details.

    You should have received a copy of the GNU General Public License
    along with OpenFOAM.  If not, see <http://www.gnu.org/licenses/>.

\*---------------------------------------------------------------------------*/

#include "FGMThermo.H"
#include "fgmLayerCoupling.H"
#include "fgmCoupledTemperatureFvPatchScalarField.H"
#include "addToRunTimeSelectionTable.H"
#include "fvPatchFieldMapper.H"
#include "volFields.H"
#include "mappedPatchBase.H"

// * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * //

namespace Foam
{
namespace compressible
{

// * * * * * * * * * * * * * * * * Constructors  * * * * * * * * * * * * * * //

fgmCoupledTemperatureFvPatchScalarField::
fgmCoupledTemperatureFvPatchScalarField
(
    const fvPatch& p,
    const DimensionedField<scalar, volMesh>& iF
)
:
    mixedFvPatchScalarField(p, iF),
    temperatureCoupledBase(patch(), "fluidThermo", "none", "Anialpha", "alpha"),  // default method (fluidThermo)
    mappedPatchFieldBase<scalar>
    (
        mappedPatchFieldBase<scalar>::mapper(p, iF),
        *this
    ),
    TnbrName_("undefined-Tnbr"), qrName_("none"), qrNbrName_("none")
{
    this->refValue() = Zero;
    this->refGrad() = Zero;
    this->valueFraction() = 1.0;
}


fgmCoupledTemperatureFvPatchScalarField::
fgmCoupledTemperatureFvPatchScalarField
(
    const fgmCoupledTemperatureFvPatchScalarField& ptf,
    const fvPatch& p,
    const DimensionedField<scalar, volMesh>& iF,
    const fvPatchFieldMapper& mapper
)
:
    mixedFvPatchScalarField(ptf, p, iF, mapper),
    temperatureCoupledBase(patch(), ptf),
    mappedPatchFieldBase<scalar>
    (
        mappedPatchFieldBase<scalar>::mapper(p, iF),
        *this,
        ptf
    ),
    TnbrName_(ptf.TnbrName_), qrName_(ptf.qrName_), qrNbrName_(ptf.qrNbrName_),
    thicknessLayers_(ptf.thicknessLayers_),
    thicknessLayer_(ptf.thicknessLayer_.clone(p.patch())),
    kappaLayers_(ptf.kappaLayers_),
    kappaLayer_(ptf.kappaLayer_.clone(p.patch()))
{}


fgmCoupledTemperatureFvPatchScalarField::
fgmCoupledTemperatureFvPatchScalarField
(
    const fvPatch& p,
    const DimensionedField<scalar, volMesh>& iF,
    const dictionary& dict
)
:
    mixedFvPatchScalarField(p, iF),
    temperatureCoupledBase(patch(), dict),
    mappedPatchFieldBase<scalar>
    (
        mappedPatchFieldBase<scalar>::mapper(p, iF),
        *this,
        dict
    ),
    TnbrName_(dict.get<word>("Tnbr")),
    qrName_(dict.getOrDefault<word>("qr","none")),
    qrNbrName_(dict.getOrDefault<word>("qrNbr","none"))
{
    if (!isA<mappedPatchBase>(this->patch().patch()))
    {
        FatalErrorInFunction
            << "' not type '" << mappedPatchBase::typeName << "'"
            << "\n    for patch " << p.name()
            << " of field " << internalField().name()
            << " in file " << internalField().objectPath()
            << exit(FatalError);
    }



    // A layer must have both a thickness and a conductivity.
    if (dict.found("thicknessLayers") != dict.found("kappaLayers"))
    {
        FatalErrorInFunction << "Specify thicknessLayers and kappaLayers together on "
            << p.name() << exit(FatalError);
    }
    if (dict.readIfPresent("thicknessLayers", thicknessLayers_))
    {
        dict.readEntry("kappaLayers", kappaLayers_);
    }
    if (thicknessLayers_.size() != kappaLayers_.size())
    {
        FatalErrorInFunction << "Different thicknessLayers and kappaLayers sizes on "
            << p.name() << exit(FatalError);
    }
    forAll(thicknessLayers_, i)
    {
        const scalar d = thicknessLayers_[i], k = kappaLayers_[i];
        if (!std::isfinite(d) || d < 0 || !std::isfinite(k) || k <= 0)
        {
            FatalErrorInFunction << "Invalid thermal layer " << i << " on "
                << p.name() << exit(FatalError);
        }
    }

    // Read single additional PatchFunction1
    thicknessLayer_ = PatchFunction1<scalar>::NewIfPresent
    (
        p.patch(),
        "thicknessLayer",
        dict
    );
    kappaLayer_ = PatchFunction1<scalar>::NewIfPresent
    (
        p.patch(),
        "kappaLayer",
        dict
    );


    if (thicknessLayer_.valid() != kappaLayer_.valid())
    {
        FatalErrorInFunction << "Specify thicknessLayer and kappaLayer together on "
            << p.name() << exit(FatalError);
    }

    fvPatchScalarField::operator=(scalarField("value", dict, p.size()));

    if (dict.found("refValue"))
    {
        refValue() = scalarField("refValue", dict, p.size());
        refGrad() = scalarField("refGradient", dict, p.size());
        valueFraction() = scalarField("valueFraction", dict, p.size());
    }
    else
    {
        // Start from user entered data. Assume fixedValue.
        refValue() = *this;
        refGrad() = Zero;
        valueFraction() = 1.0;
    }

// This blocks (crashes) with more than two worlds!
//
///    // Store patch value as initial guess when running in database mode
///    mappedPatchFieldBase<scalar>::initRetrieveField
///    (
///        this->internalField().name(),
///        *this
///    );
///    mappedPatchFieldBase<scalar>::initRetrieveField
///    (
///        this->internalField().name() + "_weights",
///        this->patch().deltaCoeffs()
///    );
}


fgmCoupledTemperatureFvPatchScalarField::
fgmCoupledTemperatureFvPatchScalarField
(
    const fgmCoupledTemperatureFvPatchScalarField& wtcsf,
    const DimensionedField<scalar, volMesh>& iF
)
:
    mixedFvPatchScalarField(wtcsf, iF),
    temperatureCoupledBase(patch(), wtcsf),
    mappedPatchFieldBase<scalar>
    (
        mappedPatchFieldBase<scalar>::mapper(patch(), iF),
        *this,
        wtcsf
    ),
    TnbrName_(wtcsf.TnbrName_), qrName_(wtcsf.qrName_), qrNbrName_(wtcsf.qrNbrName_),
    thicknessLayers_(wtcsf.thicknessLayers_),
    thicknessLayer_(wtcsf.thicknessLayer_.clone(patch().patch())),
    kappaLayers_(wtcsf.kappaLayers_),
    kappaLayer_(wtcsf.kappaLayer_.clone(patch().patch()))
{}


fgmCoupledTemperatureFvPatchScalarField::
fgmCoupledTemperatureFvPatchScalarField
(
    const fgmCoupledTemperatureFvPatchScalarField& wtcsf
)
:
    mixedFvPatchScalarField(wtcsf),
    temperatureCoupledBase(patch(), wtcsf),
    mappedPatchFieldBase<scalar>
    (
        mappedPatchFieldBase<scalar>::mapper(patch(), wtcsf.internalField()),
        *this,
        wtcsf
    ),
    TnbrName_(wtcsf.TnbrName_), qrName_(wtcsf.qrName_), qrNbrName_(wtcsf.qrNbrName_),
    thicknessLayers_(wtcsf.thicknessLayers_),
    thicknessLayer_(wtcsf.thicknessLayer_.clone(patch().patch())),
    kappaLayers_(wtcsf.kappaLayers_),
    kappaLayer_(wtcsf.kappaLayer_.clone(patch().patch()))
{}


// * * * * * * * * * * * * * * * Member Functions  * * * * * * * * * * * * * //

void fgmCoupledTemperatureFvPatchScalarField::autoMap
(
    const fvPatchFieldMapper& mapper
)
{
    mixedFvPatchScalarField::autoMap(mapper);

    //mappedPatchFieldBase<scalar>::autoMap(mapper);
    if (thicknessLayer_)
    {
        thicknessLayer_().autoMap(mapper);
        kappaLayer_().autoMap(mapper);
    }
}


void fgmCoupledTemperatureFvPatchScalarField::rmap
(
    const fvPatchField<scalar>& ptf,
    const labelList& addr
)
{
    mixedFvPatchScalarField::rmap(ptf, addr);

    const fgmCoupledTemperatureFvPatchScalarField& tiptf =
        refCast
        <
            const fgmCoupledTemperatureFvPatchScalarField
        >(ptf);


    //mappedPatchFieldBase<scalar>::rmap(ptf, addr);
    if (thicknessLayer_)
    {
        thicknessLayer_().rmap(tiptf.thicknessLayer_(), addr);
        kappaLayer_().rmap(tiptf.kappaLayer_(), addr);
    }
}


tmp<Foam::scalarField>
fgmCoupledTemperatureFvPatchScalarField::bareKappa
(
    const scalarField& Tp
) const
{
    // Get kappa from relevant thermo
    tmp<scalarField> tk(new scalarField(temperatureCoupledBase::kappa(Tp)));
    // The fluid equation diffuses alphaEff*grad(ha), not kappa*grad(T).
    // Use its secant h(T) conductance so mapped temperature coupling transfers
    // exactly the same energy, also with nonlinear / PDF-averaged table thermo.
    const basicThermo& thermo = basicThermo::lookupThermo(*this);
    if(isA<FGMThermo>(thermo))
    {
        const label patchi=patch().index();
        const scalarField hw(thermo.he(thermo.p().boundaryField()[patchi],Tp,patchi));
        const scalarField ti(this->patchInternalField());
        // Evaluate both ends at the same current composition: ha may already
        // be solved while thermo.T still belongs to the previous nonlinear iterate.
        const scalarField hi(thermo.he(thermo.p().boundaryField()[patchi],ti,patchi));
        const scalarField cp(thermo.Cp()().boundaryField()[patchi]);
        forAll(tk(),facei)
        {
            const scalar dt=Tp[facei]-ti[facei];
            // Below the table inversion tolerance use the local Cp limit.
            if(mag(dt)>1e-4)
            {
                const scalar secant=(hw[facei]-hi[facei])/dt;
                if(secant<=0 || cp[facei]<=0)
                    FatalErrorInFunction<<"Nonpositive FGM wall h(T) slope"<<exit(FatalError);
                tk.ref()[facei]*=secant/cp[facei];
            }
        }
    }


    return tk;
}


tmp<Foam::scalarField>
fgmCoupledTemperatureFvPatchScalarField::layerResistance() const
{
    scalar uniformResistance = 0;
    forAll(thicknessLayers_, i)
    {
        uniformResistance += thicknessLayers_[i]/kappaLayers_[i];
    }
    tmp<scalarField> result(new scalarField(patch().size(), uniformResistance));
    if (thicknessLayer_)
    {
        const scalar t = db().time().timeOutputValue();
        const scalarField d(thicknessLayer_().value(t));
        const scalarField k(kappaLayer_().value(t));
        if (d.size() != patch().size() || k.size() != patch().size())
        {
            FatalErrorInFunction << "Thermal layer size mismatch on " << patch().name()
                << exit(FatalError);
        }
        forAll(d, facei)
        {
            if (!std::isfinite(d[facei]) || d[facei] < 0
                || !std::isfinite(k[facei]) || k[facei] <= 0)
            {
                FatalErrorInFunction << "Invalid thermal layer on " << patch().name()
                    << " face " << facei << exit(FatalError);
            }
            result.ref()[facei] += d[facei]/k[facei];
        }
    }
    return result;
}


tmp<Foam::scalarField>
fgmCoupledTemperatureFvPatchScalarField::effectiveKDelta
(
    const scalarField& bare,
    const scalarField& resistance
) const
{
    tmp<scalarField> result(new scalarField(patch().size()));
    const scalarField& delta = patch().deltaCoeffs();
    forAll(bare, facei)
    {
        double effective;
        if (!fgmLayerCoupling::effectiveConductance
            (bare[facei], delta[facei], resistance[facei], effective))
        {
            FatalErrorInFunction << "Invalid thermal branch on " << patch().name()
                << " face " << facei << exit(FatalError);
        }
        result.ref()[facei] = effective;
    }
    return result;
}


tmp<Foam::scalarField>
fgmCoupledTemperatureFvPatchScalarField::kappa
(
    const scalarField& Tp
) const
{
    tmp<scalarField> bare = bareKappa(Tp);
    if (!thicknessLayer_ && !thicknessLayers_.size()) return bare;
    return effectiveKDelta(bare(), layerResistance()())/patch().deltaCoeffs();
}


void fgmCoupledTemperatureFvPatchScalarField::updateCoeffs()
{
    if (updated())
    {
        return;
    }

    // Since we're inside initEvaluate/evaluate there might be processor
    // comms underway. Change the tag we use.
    const int oldTag = UPstream::msgType()++;

    // Get the coupling information from the mappedPatchBase
    const mappedPatchBase& mpp =
        mappedPatchFieldBase<scalar>::mapper
        (
            patch(),
            this->internalField()
        );

    const scalarField& Tp = *this;
    const scalarField kappaTp(bareKappa(Tp));
    const scalarField resistance(layerResistance());


    scalarField nbrIntFld;
    scalarField nbrKDelta;
    if (mpp.sameWorld())
    {
        // Same world so lookup
        const auto& nbrMesh = refCast<const fvMesh>(mpp.sampleMesh());
        const label nbrPatchID = mpp.samplePolyPatch().index();
        const auto& nbrPatch = nbrMesh.boundary()[nbrPatchID];

        const fgmCoupledTemperatureFvPatchScalarField&
        nbrField =
        refCast
        <
        const fgmCoupledTemperatureFvPatchScalarField
        >
        (
            nbrPatch.lookupPatchField<volScalarField, scalar>(TnbrName_)
        );

        // Swap to obtain full local values of neighbour K*delta
        nbrIntFld = nbrField.patchInternalField();
        const scalarField nbrBare(nbrField.bareKappa(nbrField));
        const scalarField nbrResistance(nbrField.layerResistance());
        nbrKDelta = nbrField.effectiveKDelta(nbrBare, nbrResistance);
    }
    else
    {
        // Different world so use my region,patch. Distribution below will
        // do the reordering.
        nbrIntFld = patchInternalField();
        nbrKDelta = effectiveKDelta(kappaTp, resistance);
    }
    distribute(this->internalField().name() + "_value", nbrIntFld);
    distribute(this->internalField().name() + "_weights", nbrKDelta);


    // OpenFOAM qr is positive out of the radiating region. Its absorption
    // at the common opaque surface supplies the two conductive half cells.
    scalarField qr(patch().size(),Zero), qrNbr(patch().size(),Zero);
    if(qrName_ != "none")qr=patch().lookupPatchField<volScalarField, scalar>(qrName_);
    if(qrNbrName_ != "none")
    {
        if(!mpp.sameWorld())
            FatalErrorInFunction<<"Radiative coupling requires same-world regions"<<exit(FatalError);
        const fvMesh& nm=refCast<const fvMesh>(mpp.sampleMesh());
        qrNbr=nm.boundary()[mpp.samplePolyPatch().index()].lookupPatchField<volScalarField, scalar>(qrNbrName_);
        distribute(qrNbrName_,qrNbr);
    }
    this->refValue() = nbrIntFld;
    // The mesh face is on the cell side of the local resistance. Apply
    // the mapped branch once and leave the energy Laplacian unmodified.
    const scalarField& delta = patch().deltaCoeffs();
    forAll(kappaTp, facei)
    {
        fgmLayerCoupling::Mixed mixed;
        if (!fgmLayerCoupling::mixedCoeffs
            (
                kappaTp[facei], delta[facei], resistance[facei],
                nbrKDelta[facei], qr[facei] + qrNbr[facei], mixed
            ))
        {
            FatalErrorInFunction << "Invalid thermal coupling on " << patch().name()
                << " face " << facei << exit(FatalError);
        }
        this->valueFraction()[facei] = mixed.valueFraction;
        this->refGrad()[facei] = mixed.refGradient;
    }

    mixedFvPatchScalarField::updateCoeffs();

    if (debug)
    {
        scalar Q = gSum(kappaTp*patch().magSf()*snGrad());

        Info<< patch().boundaryMesh().mesh().name() << ':'
            << patch().name() << ':'
            << this->internalField().name() << " <- "
            << mpp.sampleRegion() << ':'
            << mpp.samplePatch() << ':'
            << this->internalField().name() << " :"
            << " heat transfer rate:" << Q
            << " walltemperature "
            << " min:" << gMin(*this)
            << " max:" << gMax(*this)
            << " avg:" << gAverage(*this)
            << endl;
    }

    UPstream::msgType() = oldTag;  // Restore tag
}


void fgmCoupledTemperatureFvPatchScalarField::manipulateMatrix
(
    fvMatrix<scalar>& m,
    const label iMatrix,
    const direction cmpt
)
{
    FatalErrorInFunction
        << "This BC does not support energy coupling "
        << "Use compressible::turbulentTemperatureRadCoupledMixed "
        << "which has more functionalities and it can handle "
        << "the assemble coupled option for energy. "
        << abort(FatalError);
}


tmp<Field<scalar>>
fgmCoupledTemperatureFvPatchScalarField::coeffs
(
    fvMatrix<scalar>& matrix,
    const Field<scalar>& coeffs,
    const label mat
) const
{
    FatalErrorInFunction
        << "This BC does not support energy coupling "
        << "Use compressible::turbulentTemperatureRadCoupledMixed "
        << "which has more functionalities and it can handle "
        << "the assemble coupled option for energy. "
        << abort(FatalError);

    return nullptr;
}


void fgmCoupledTemperatureFvPatchScalarField::write
(
    Ostream& os
) const
{
    mixedFvPatchField<scalar>::write(os);
    os.writeEntry("Tnbr", TnbrName_);
    os.writeEntry("qr", qrName_);
    os.writeEntry("qrNbr", qrNbrName_);
    if (thicknessLayer_)
    {
        thicknessLayer_().writeData(os);
        kappaLayer_().writeData(os);
    }
    if (thicknessLayers_.size())
    {
        thicknessLayers_.writeEntry("thicknessLayers", os);
        kappaLayers_.writeEntry("kappaLayers", os);
    }
    temperatureCoupledBase::write(os);
    mappedPatchFieldBase<scalar>::write(os);
}


// * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * //

makePatchTypeField
(
    fvPatchScalarField,
    fgmCoupledTemperatureFvPatchScalarField
);


// * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * //

} // End namespace compressible
} // End namespace Foam


// ************************************************************************* //
