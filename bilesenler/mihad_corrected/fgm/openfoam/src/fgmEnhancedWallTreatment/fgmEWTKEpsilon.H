// SPDX-License-Identifier: GPL-3.0-or-later
// Transport equations derived from OpenFOAM kEpsilon:
// Copyright (C) 2011-2017 OpenFOAM Foundation, 2019-2023 OpenCFD Ltd.
#ifndef fgmEWTKEpsilon_H
#define fgmEWTKEpsilon_H
#include "kEpsilon.H"
#include "wallDist.H"
#include "fvOptions.H"
#include "bound.H"
#include "ewtLaws.H"
#include "fgmEWTNutWallFunctionFvPatchScalarField.H"
namespace Foam { namespace RASModels {
template<class BasicTurbulenceModel>
class fgmEWTKEpsilon : public kEpsilon<BasicTurbulenceModel>
{
    scalar ReYStar_, deltaReY_, kappaEWT_;
    void checkCoeffs() const
    {
        if (ReYStar_<=0 || deltaReY_<=0 || kappaEWT_<=0)
            FatalErrorInFunction << "EWT coefficients must be positive" << exit(FatalError);
    }
    void blendEpsilon()
    {
        const auto& y=wallDist::New(this->mesh_).y();
        const auto tn=this->nu(); const auto& nu=tn();
        const scalar Cl=kappaEWT_*pow(this->Cmu_.value(),-0.75);
        auto& eps=this->epsilon_.primitiveFieldRef();
        forAll(eps,i)
        {
            const scalar sk=sqrt(this->k_[i]);
            const scalar Re=y[i]*sk/max(nu[i],VSMALL);
            const scalar w=fgmEWT::outerWeight(Re,ReYStar_,deltaReY_);
            const scalar le=fgmEWT::length(y[i],Re,Cl,2*Cl);
            eps[i]=max(w*eps[i]+(1-w)*pow3(sk)/max(le,VSMALL),this->epsilonMin_.value());
        }
        this->epsilon_.correctBoundaryConditions();
    }
protected:
    virtual void correctNut()
    {
        const auto& y=wallDist::New(this->mesh_).y();
        const auto tn=this->nu(); const auto& nu=tn();
        const scalar cm=this->Cmu_.value(), Cl=kappaEWT_*pow(cm,-0.75);
        auto& nt=this->nut_.primitiveFieldRef();
        forAll(nt,i)
        {
            const scalar sk=sqrt(this->k_[i]), Re=y[i]*sk/max(nu[i],VSMALL);
            const scalar w=fgmEWT::outerWeight(Re,ReYStar_,deltaReY_);
            nt[i]=w*cm*sqr(this->k_[i])/this->epsilon_[i]
                +(1-w)*cm*fgmEWT::length(y[i],Re,Cl,70)*sk;
        }
        this->nut_.correctBoundaryConditions();
        fv::options::New(this->mesh_).correct(this->nut_);
        BasicTurbulenceModel::correctNut();
    }
public:
    typedef typename BasicTurbulenceModel::alphaField alphaField;
    typedef typename BasicTurbulenceModel::rhoField rhoField;
    typedef typename BasicTurbulenceModel::transportModel transportModel;
    TypeName("fgmEWTKEpsilon");
    fgmEWTKEpsilon(const alphaField& a,const rhoField& r,const volVectorField& U,
        const surfaceScalarField& arphi,const surfaceScalarField& phi,
        const transportModel& t,const word& pn=turbulenceModel::propertiesName,
        const word& type=typeName)
    : kEpsilon<BasicTurbulenceModel>(a,r,U,arphi,phi,t,pn,type),
      ReYStar_(this->coeffDict_.template getOrDefault<scalar>("ReYStar",200)),
      deltaReY_(this->coeffDict_.template getOrDefault<scalar>("deltaReY",20)),
      kappaEWT_(this->coeffDict_.template getOrDefault<scalar>("kappaEWT",0.41))
    { checkCoeffs(); }
    virtual bool read()
    {
        if (!kEpsilon<BasicTurbulenceModel>::read()) return false;
        this->coeffDict_.readIfPresent("ReYStar",ReYStar_);
        this->coeffDict_.readIfPresent("deltaReY",deltaReY_);
        this->coeffDict_.readIfPresent("kappaEWT",kappaEWT_);
        checkCoeffs(); return true;
    }
    virtual void correct()
    {
        if (!this->turbulence_) return;
        const auto& alpha=this->alpha_; const auto& rho=this->rho_;
        const auto& phi=this->alphaRhoPhi_; const auto& U=this->U_;
        auto& k=this->k_; auto& eps=this->epsilon_;
        auto& opts=fv::options::New(this->mesh_);
        eddyViscosity<RASModel<BasicTurbulenceModel>>::correct();
        const volScalarField::Internal divU(fvc::div(fvc::absolute(this->phi(),U))().v());
        const auto gradU=fvc::grad(U);
        volScalarField::Internal GbyNu
            (IOobject::scopedName(this->type(),"GbyNu"),gradU().v() && dev(twoSymm(gradU().v())));
        // Use the wall-law derivative, not U_P/y, for unresolved wall shear.
        // Average contributions where several wall faces share an owner cell.
        scalarField wallProduction(this->mesh_.nCells(),Zero);
        labelList wallCount(this->mesh_.nCells(),Zero);
        forAll(this->nut_.boundaryField(),patchi)
        {
            const auto& np=this->nut_.boundaryField()[patchi];
            if (!isA<fgmEWTNutWallFunctionFvPatchScalarField>(np)) continue;
            const auto& wall=refCast<const fgmEWTNutWallFunctionFvPatchScalarField>(np);
            const auto yp=wall.yPlus(); const auto nv=this->nu(patchi);
            const auto& y=this->y()[patchi];
            forAll(y,f)
            {
                const scalar Y=yp()[f], ut=Y*nv()[f]/max(y[f],VSMALL);
                const scalar gamma=-.01*pow4(Y)/(1+5*Y);
                const scalar derivative=fgmEWT::blend(1,1/max(wall.kappa()*Y,VSMALL),gamma);
                const label cell=wall.patch().faceCells()[f];
                wallProduction[cell]+=sqr(sqr(ut)/max(nv()[f],VSMALL)*derivative);
                ++wallCount[cell];
            }
        }
        forAll(wallCount,i)
            if (wallCount[i]) GbyNu[i]=wallProduction[i]/wallCount[i];
        const volScalarField::Internal G(this->GName(),this->nut_()*GbyNu);
        eps.boundaryFieldRef().updateCoeffs();
        tmp<fvScalarMatrix> eq
        (
            fvm::ddt(alpha,rho,eps)+fvm::div(phi,eps)
          - fvm::laplacian(alpha*rho*this->DepsilonEff(),eps)
         == this->C1_*alpha()*rho()*GbyNu*this->Cmu_*k()
          - fvm::SuSp(((2.0/3)*this->C1_-this->C3_)*alpha()*rho()*divU,eps)
          - fvm::Sp(this->C2_*alpha()*rho()*eps()/k(),eps)
          + this->epsilonSource()+opts(alpha,rho,eps)
        );
        eq.ref().relax(); opts.constrain(eq.ref());
        eq.ref().boundaryManipulate(eps.boundaryFieldRef());
        solve(eq); opts.correct(eps); bound(eps,this->epsilonMin_);
        // Inner algebraic closure is applied before the k dissipation sink.
        // The outer epsilon equation is solved everywhere, then smoothly blended.
        blendEpsilon();
        tmp<fvScalarMatrix> keq
        (
            fvm::ddt(alpha,rho,k)+fvm::div(phi,k)
          - fvm::laplacian(alpha*rho*this->DkEff(),k)
         == alpha()*rho()*G
          - fvm::SuSp((2.0/3)*alpha()*rho()*divU,k)
          - fvm::Sp(alpha()*rho()*eps()/k(),k)+this->kSource()+opts(alpha,rho,k)
        );
        keq.ref().relax(); opts.constrain(keq.ref()); solve(keq);
        opts.correct(k); bound(k,this->kMin_); correctNut();
    }
};
}}
#endif
