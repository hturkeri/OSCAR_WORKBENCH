// SPDX-License-Identifier: GPL-3.0-or-later
#ifndef fgmEWTAlphatWallFunctionFvPatchScalarField_H
#define fgmEWTAlphatWallFunctionFvPatchScalarField_H
#include "fixedValueFvPatchFields.H"
namespace Foam {
class fgmEWTAlphatWallFunctionFvPatchScalarField : public fixedValueFvPatchScalarField
{
    scalar Prt_;

public:
    TypeName("fgmEWTAlphatWallFunction");
    fgmEWTAlphatWallFunctionFvPatchScalarField(const fvPatch&,const DimensionedField<scalar,volMesh>&);
    fgmEWTAlphatWallFunctionFvPatchScalarField(const fvPatch&,const DimensionedField<scalar,volMesh>&,const dictionary&);
    fgmEWTAlphatWallFunctionFvPatchScalarField(const fgmEWTAlphatWallFunctionFvPatchScalarField&,const fvPatch&,const DimensionedField<scalar,volMesh>&,const fvPatchFieldMapper&);
    fgmEWTAlphatWallFunctionFvPatchScalarField(const fgmEWTAlphatWallFunctionFvPatchScalarField&);
    fgmEWTAlphatWallFunctionFvPatchScalarField(const fgmEWTAlphatWallFunctionFvPatchScalarField&,const DimensionedField<scalar,volMesh>&);
    virtual tmp<fvPatchField<scalar>> clone() const { return tmp<fvPatchField<scalar>>(new fgmEWTAlphatWallFunctionFvPatchScalarField(*this)); }
    virtual tmp<fvPatchField<scalar>> clone(const DimensionedField<scalar,volMesh>& f) const
    { return tmp<fvPatchField<scalar>>(new fgmEWTAlphatWallFunctionFvPatchScalarField(*this,f)); }
    virtual void updateCoeffs();
    virtual void write(Ostream&) const;
};
}
#endif
