// SPDX-License-Identifier: GPL-3.0-or-later
#ifndef fgmEWTNutWallFunctionFvPatchScalarField_H
#define fgmEWTNutWallFunctionFvPatchScalarField_H
#include "nutWallFunctionFvPatchScalarField.H"
namespace Foam {
class fgmEWTNutWallFunctionFvPatchScalarField : public nutWallFunctionFvPatchScalarField
{
    // Memo of the pure function y+ = fgmEWT::yPlus(Re_y, kappa, E): an entry is
    // reused only when the face's Re_y and the coefficients are bitwise equal,
    // so results are identical to recomputing (deterministic, history- and
    // decomposition-independent). Within one solver iteration yPlus() is called
    // by the turbulence model, calcNut(), the alphat wall function and the
    // yPlus function object with the same U and nu.
    mutable scalarField memoRe_, memoYPlus_;
    mutable scalar memoKappa_ = -1, memoE_ = -1;

protected:
    virtual tmp<scalarField> calcNut() const;

public:
    TypeName("fgmEWTNutWallFunction");
    fgmEWTNutWallFunctionFvPatchScalarField(const fvPatch&,const DimensionedField<scalar,volMesh>&);
    fgmEWTNutWallFunctionFvPatchScalarField(const fvPatch&,const DimensionedField<scalar,volMesh>&,const dictionary&);
    fgmEWTNutWallFunctionFvPatchScalarField(const fgmEWTNutWallFunctionFvPatchScalarField&,const fvPatch&,const DimensionedField<scalar,volMesh>&,const fvPatchFieldMapper&);
    fgmEWTNutWallFunctionFvPatchScalarField(const fgmEWTNutWallFunctionFvPatchScalarField&);
    fgmEWTNutWallFunctionFvPatchScalarField(const fgmEWTNutWallFunctionFvPatchScalarField&,const DimensionedField<scalar,volMesh>&);
    virtual tmp<fvPatchField<scalar>> clone() const { return tmp<fvPatchField<scalar>>(new fgmEWTNutWallFunctionFvPatchScalarField(*this)); }
    virtual tmp<fvPatchField<scalar>> clone(const DimensionedField<scalar,volMesh>& f) const
    { return tmp<fvPatchField<scalar>>(new fgmEWTNutWallFunctionFvPatchScalarField(*this,f)); }
    virtual tmp<scalarField> yPlus() const;
    virtual void write(Ostream&) const;
};
}
#endif
