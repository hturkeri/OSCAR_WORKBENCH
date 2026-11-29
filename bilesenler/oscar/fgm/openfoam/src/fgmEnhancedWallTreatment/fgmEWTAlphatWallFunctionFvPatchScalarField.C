// SPDX-License-Identifier: GPL-3.0-or-later
#include "fgmEWTAlphatWallFunctionFvPatchScalarField.H"
#include "ewtLaws.H"
#include "turbulentFluidThermoModel.H"
#include "nutWallFunctionFvPatchScalarField.H"
#include "wallFvPatch.H"
#include "fvPatchFieldMapper.H"
#include "addToRunTimeSelectionTable.H"
namespace Foam {
fgmEWTAlphatWallFunctionFvPatchScalarField::fgmEWTAlphatWallFunctionFvPatchScalarField(const fvPatch& p,const DimensionedField<scalar,volMesh>& f)
: fixedValueFvPatchScalarField(p,f), Prt_(0.85)
{ if (!isA<wallFvPatch>(patch()) || Prt_<=0) FatalErrorInFunction << "EWT requires a wall patch and positive Prt" << exit(FatalError); }

fgmEWTAlphatWallFunctionFvPatchScalarField::fgmEWTAlphatWallFunctionFvPatchScalarField(const fvPatch& p,const DimensionedField<scalar,volMesh>& f,const dictionary& d)
: fixedValueFvPatchScalarField(p,f,d), Prt_(d.getOrDefault<scalar>("Prt",0.85))
{ if (!isA<wallFvPatch>(patch()) || Prt_<=0) FatalErrorInFunction << "EWT requires a wall patch and positive Prt" << exit(FatalError); }

fgmEWTAlphatWallFunctionFvPatchScalarField::fgmEWTAlphatWallFunctionFvPatchScalarField(const fgmEWTAlphatWallFunctionFvPatchScalarField& b,const fvPatch& p,const DimensionedField<scalar,volMesh>& f,const fvPatchFieldMapper& m)
: fixedValueFvPatchScalarField(b,p,f,m), Prt_(b.Prt_)
{ if (!isA<wallFvPatch>(patch()) || Prt_<=0) FatalErrorInFunction << "EWT requires a wall patch and positive Prt" << exit(FatalError); }

fgmEWTAlphatWallFunctionFvPatchScalarField::fgmEWTAlphatWallFunctionFvPatchScalarField(const fgmEWTAlphatWallFunctionFvPatchScalarField& b)
: fixedValueFvPatchScalarField(b), Prt_(b.Prt_)
{ if (!isA<wallFvPatch>(patch()) || Prt_<=0) FatalErrorInFunction << "EWT requires a wall patch and positive Prt" << exit(FatalError); }

fgmEWTAlphatWallFunctionFvPatchScalarField::fgmEWTAlphatWallFunctionFvPatchScalarField(const fgmEWTAlphatWallFunctionFvPatchScalarField& b,const DimensionedField<scalar,volMesh>& f)
: fixedValueFvPatchScalarField(b,f), Prt_(b.Prt_)
{ if (!isA<wallFvPatch>(patch()) || Prt_<=0) FatalErrorInFunction << "EWT requires a wall patch and positive Prt" << exit(FatalError); }

void fgmEWTAlphatWallFunctionFvPatchScalarField::updateCoeffs()
{
    if (updated()) return;
    const auto& tm=db().lookupObject<compressible::turbulenceModel>(IOobject::groupName(compressible::turbulenceModel::propertiesName,internalField().group()));
    const label p=patch().index();
    const auto nt=tm.nut();
    const auto& wall=refCast<const nutWallFunctionFvPatchScalarField>(nt().boundaryField()[p]);
    const auto yp=wall.yPlus();
    const auto mu=tm.mu(p), al=tm.alpha(p);
    forAll(*this,i)
    {
        const scalar Pr=mu()[i]/max(al()[i],VSMALL);
        const scalar y=yp()[i];
        operator[](i)=y<1e-8 ? 0 : max(scalar(0),mu()[i]*y/fgmEWT::tPlus(y,Pr,Prt_,wall.kappa(),wall.E())-al()[i]);
    }
    fixedValueFvPatchScalarField::updateCoeffs();
}
void fgmEWTAlphatWallFunctionFvPatchScalarField::write(Ostream& os) const
{
    fvPatchField<scalar>::write(os);
    os.writeEntry("Prt",Prt_); writeEntry("value", os);
}
makePatchTypeField(fvPatchScalarField,fgmEWTAlphatWallFunctionFvPatchScalarField);
}
