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
    if (!std::isfinite(kappa_) || kappa_<=0 || !std::isfinite(E_) || E_<=0)
        FatalErrorInFunction << "EWT wall-law coefficients must be finite and positive"
            << exit(FatalError);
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
        if (!std::isfinite(speed[i]) || !std::isfinite(yw[i]) || yw[i]<=0
            || !std::isfinite(nu[i]) || nu[i]<=0)
            FatalErrorInFunction << "Invalid EWT wall-law input: patch=" << patch().name()
                << " face=" << i << " speed=" << speed[i] << " nu=" << nu[i]
                << " wallDistance=" << yw[i] << exit(FatalError);
        const scalar Re=speed[i]*yw[i]/nu[i];
        if (!std::isfinite(Re))
            FatalErrorInFunction << "Nonfinite EWT wall Reynolds number: patch="
                << patch().name() << " face=" << i << exit(FatalError);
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
    forAll(shear,i)
        if (!std::isfinite(shear[i]))
            FatalErrorInFunction << "Nonfinite EWT wall velocity gradient: patch="
                << patch().name() << " face=" << i << exit(FatalError);
    return max(scalar(0),sqr(yp()*nu/tm.y()[p])/(shear+ROOTVSMALL)-nu);
}
void fgmEWTNutWallFunctionFvPatchScalarField::write(Ostream& os) const
{ nutWallFunctionFvPatchScalarField::write(os); writeEntry("value", os); }
makePatchTypeField(fvPatchScalarField,fgmEWTNutWallFunctionFvPatchScalarField);
}
