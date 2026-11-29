// SPDX-License-Identifier: GPL-3.0-or-later
#include "fgmEWTNutWallFunctionFvPatchScalarField.H"
#include "ewtLaws.H"
#include "turbulentFluidThermoModels.H"
#include "nutWallFunctionFvPatchScalarField.H"
#include "wallFvPatch.H"
#include "fvPatchFieldMapper.H"
#include "addToRunTimeSelectionTable.H"
namespace Foam {
fgmEWTNutWallFunctionFvPatchScalarField::fgmEWTNutWallFunctionFvPatchScalarField(const fvPatch& p,const DimensionedField<scalar,volMesh>& f)
: nutWallFunctionFvPatchScalarField(p,f)
{  }

fgmEWTNutWallFunctionFvPatchScalarField::fgmEWTNutWallFunctionFvPatchScalarField(const fvPatch& p,const DimensionedField<scalar,volMesh>& f,const dictionary& d)
: nutWallFunctionFvPatchScalarField(p,f,d)
{  }

fgmEWTNutWallFunctionFvPatchScalarField::fgmEWTNutWallFunctionFvPatchScalarField(const fgmEWTNutWallFunctionFvPatchScalarField& b,const fvPatch& p,const DimensionedField<scalar,volMesh>& f,const fvPatchFieldMapper& m)
: nutWallFunctionFvPatchScalarField(b,p,f,m)
{  }

fgmEWTNutWallFunctionFvPatchScalarField::fgmEWTNutWallFunctionFvPatchScalarField(const fgmEWTNutWallFunctionFvPatchScalarField& b)
: nutWallFunctionFvPatchScalarField(b)
{  }

fgmEWTNutWallFunctionFvPatchScalarField::fgmEWTNutWallFunctionFvPatchScalarField(const fgmEWTNutWallFunctionFvPatchScalarField& b,const DimensionedField<scalar,volMesh>& f)
: nutWallFunctionFvPatchScalarField(b,f)
{  }

tmp<scalarField> fgmEWTNutWallFunctionFvPatchScalarField::yPlus() const
{
    const auto& tm=db().lookupObject<turbulenceModel>(IOobject::groupName(turbulenceModel::propertiesName,internalField().group()));
    const label p=patch().index();
    const auto& uw=U(tm).boundaryField()[p];
    const vectorField du(uw.patchInternalField()-uw);
    const vectorField n(patch().nf());
    const scalarField speed(mag(du-n*(n & du)));
    const auto tn=tm.nu(p); const auto& nu=tn();
    const scalarField& yw=tm.y()[p];
    const label nFaces=patch().size();
    const bool reuse=memoRe_.size()==nFaces && memoKappa_==kappa_ && memoE_==E_;
    if (!reuse)
    {
        memoRe_.setSize(nFaces); memoYPlus_.setSize(nFaces);
        memoKappa_=kappa_; memoE_=E_;
    }
    auto result=tmp<scalarField>::New(nFaces,Zero);
    scalarField& yp=result.ref();
    forAll(yp,i)
    {
        const scalar Re=speed[i]*yw[i]/max(nu[i],VSMALL);
        if (!reuse || Re!=memoRe_[i])
        {
            memoRe_[i]=Re;
            memoYPlus_[i]=fgmEWT::yPlus(Re,kappa_,E_);
        }
        yp[i]=memoYPlus_[i];
    }
    return result;
}
tmp<scalarField> fgmEWTNutWallFunctionFvPatchScalarField::calcNut() const
{
    const auto& tm=db().lookupObject<turbulenceModel>(IOobject::groupName(turbulenceModel::propertiesName,internalField().group()));
    const label p=patch().index();
    const auto tn=tm.nu(p); const auto& nu=tn();
    const auto yp=yPlus();
    const vectorField n(patch().nf()), grad(U(tm).boundaryField()[p].snGrad());
    const scalarField shear(mag(grad-n*(n & grad)));
    return max(scalar(0),sqr(yp()*nu/tm.y()[p])/(shear+ROOTVSMALL)-nu);
}
void fgmEWTNutWallFunctionFvPatchScalarField::write(Ostream& os) const
{ nutWallFunctionFvPatchScalarField::write(os); writeEntry("value", os); }
makePatchTypeField(fvPatchScalarField,fgmEWTNutWallFunctionFvPatchScalarField);
}
