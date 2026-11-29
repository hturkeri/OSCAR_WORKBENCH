/*---------------------------------------------------------------------------*\
  =========                 |
  \\      /  F ield         | OpenFOAM: The Open Source CFD Toolbox
   \\    /   O peration     |
    \\  /    A nd           | www.openfoam.com
     \\/     M anipulation  |
-------------------------------------------------------------------------------
    Copyright (C) 2011-2012 OpenFOAM Foundation
    Copyright (C) 2021 OpenCFD Ltd.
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

#include "fgmCoupledEnthalpyFvPatchScalarField.H"
#include "addToRunTimeSelectionTable.H"
#include "fvPatchFieldMapper.H"
#include "volFields.H"
#include "basicThermo.H"

#include "fvMatrix.H"

// * * * * * * * * * * * * * * * * Constructors  * * * * * * * * * * * * * * //

Foam::fgmCoupledEnthalpyFvPatchScalarField::
fgmCoupledEnthalpyFvPatchScalarField
(
    const fvPatch& p,
    const DimensionedField<scalar, volMesh>& iF
)
:
    mixedFvPatchScalarField(p, iF)
{
    valueFraction() = 0.0;
    refValue() = Zero;
    refGrad() = Zero;

}


Foam::fgmCoupledEnthalpyFvPatchScalarField::
fgmCoupledEnthalpyFvPatchScalarField
(
    const fgmCoupledEnthalpyFvPatchScalarField& ptf,
    const fvPatch& p,
    const DimensionedField<scalar, volMesh>& iF,
    const fvPatchFieldMapper& mapper
)
:
    mixedFvPatchScalarField(ptf, p, iF, mapper)
{}


Foam::fgmCoupledEnthalpyFvPatchScalarField::
fgmCoupledEnthalpyFvPatchScalarField
(
    const fvPatch& p,
    const DimensionedField<scalar, volMesh>& iF,
    const dictionary& dict
)
:
    mixedFvPatchScalarField(p, iF, dict)
{}


Foam::fgmCoupledEnthalpyFvPatchScalarField::
fgmCoupledEnthalpyFvPatchScalarField
(
    const fgmCoupledEnthalpyFvPatchScalarField& tppsf
)
:
    mixedFvPatchScalarField(tppsf)
{}


Foam::fgmCoupledEnthalpyFvPatchScalarField::
fgmCoupledEnthalpyFvPatchScalarField
(
    const fgmCoupledEnthalpyFvPatchScalarField& tppsf,
    const DimensionedField<scalar, volMesh>& iF
)
:
    mixedFvPatchScalarField(tppsf, iF)
{}


// * * * * * * * * * * * * * * * Member Functions  * * * * * * * * * * * * * //

void Foam::fgmCoupledEnthalpyFvPatchScalarField::updateCoeffs()
{
    if (updated())
    {
        return;
    }
    const basicThermo& thermo = basicThermo::lookupThermo(*this);
    const label patchi = patch().index();

    const scalarField& pw = thermo.p().boundaryField()[patchi];
    mixedFvPatchScalarField& Tw = refCast<mixedFvPatchScalarField>
    (
        const_cast<fvPatchScalarField&>(thermo.T().boundaryField()[patchi])
    );

    Tw.evaluate();

    valueFraction() = Tw.valueFraction();
    // Preserve h(Twall) exactly; retain the mapped Robin diagonal. The paired
    // temperature BC uses the secant conductance of this energy equation.
    const scalarField hw(thermo.he(pw,Tw,patchi));
    const scalarField hi(patchInternalField());
    refGrad()=Zero;
    forAll(refValue(),facei)
    {
        const scalar w=valueFraction()[facei];
        refValue()[facei]=w>SMALL ? hi[facei]+(hw[facei]-hi[facei])/w : hi[facei];
    }

    mixedFvPatchScalarField::updateCoeffs();
}


void Foam::fgmCoupledEnthalpyFvPatchScalarField::manipulateMatrix
(
    fvMatrix<scalar>& matrix,
    const label mat,
    const direction cmpt
)
{
    FatalErrorInFunction << "Use segregated region energy coupling in v2106"
        << abort(FatalError);
}


// * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * //

namespace Foam
{
    makePatchTypeField
    (
        fvPatchScalarField,
        fgmCoupledEnthalpyFvPatchScalarField
    );
}

// ************************************************************************* //
