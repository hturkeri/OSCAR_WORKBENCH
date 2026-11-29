// SPDX-License-Identifier: GPL-3.0-or-later
// Transport equations derived from OpenFOAM realizableKE:
// Copyright (C) 2011-2017 OpenFOAM Foundation, 2019-2023 OpenCFD Ltd.
#ifndef fgmEWTRealizableKEpsilon_H
#define fgmEWTRealizableKEpsilon_H
#include "realizableKE.H"
#include "wallDist.H"
#include "fvOptions.H"
#include "bound.H"
#include "ewtLaws.H"
#include "fgmEWTNutWallFunctionFvPatchScalarField.H"
namespace Foam { namespace RASModels {
template<class BasicTurbulenceModel>
class fgmEWTRealizableKEpsilon : public realizableKE<BasicTurbulenceModel>
{
    scalar ReYStar_, deltaReY_, kappaEWT_, CmuInner_, nutRelaxation_;
    bool writeEWTDiagnostics_, nutInitialized_;
    void checkCoeffs() const
    {
        if (ReYStar_<=0 || deltaReY_<=0 || kappaEWT_<=0 || CmuInner_<=0)
            FatalErrorInFunction << "EWT coefficients must be positive" << exit(FatalError);
        if(nutRelaxation_<=0 || nutRelaxation_>1)
            FatalErrorInFunction << "nutRelaxation must be in (0,1]" << exit(FatalError);
    }
    void blendEpsilon()
    {
        const auto& y=wallDist::New(this->mesh_).y();
        const auto tn=this->nu(); const auto& nu=tn();
        const scalar Cl=kappaEWT_*pow(CmuInner_,-0.75);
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
    virtual void correctNut(const volTensorField& gradU, const volScalarField& S2,
                            const volScalarField& magS)
    {
        const bool relaxNut=nutInitialized_ && nutRelaxation_<1;
        if(relaxNut) this->nut_.storePrevIter();
        const auto cmu=this->rCmu(gradU,S2,magS);
        const auto& y=wallDist::New(this->mesh_).y();
        const auto tn=this->nu(); const auto& nu=tn();
        const scalar cm=CmuInner_, Cl=kappaEWT_*pow(cm,-0.75);
        // Preserve the native realizable values on calculated/inlet patches;
        // blend only the volume closure, then evaluate the wall conditions.
        this->nut_=cmu()*sqr(this->k_)/this->epsilon_;
        auto& nt=this->nut_.primitiveFieldRef();
        forAll(nt,i)
        {
            const scalar sk=sqrt(this->k_[i]), Re=y[i]*sk/max(nu[i],VSMALL);
            const scalar w=fgmEWT::outerWeight(Re,ReYStar_,deltaReY_);
            nt[i]=w*cmu()[i]*sqr(this->k_[i])/this->epsilon_[i]
                +(1-w)*cm*fgmEWT::length(y[i],Re,Cl,70)*sk;
        }
        // Inlet/calculated patches also intersect the inner layer. Leaving
        // their unblended realizable viscosity creates an artificial viscous
        // jump at a resolved wall/inlet corner. Coupled values come from peers.
        forAll(this->nut_.boundaryField(),patchi)
        {
            if(this->nut_.boundaryField()[patchi].coupled()) continue;
            auto& np=this->nut_.boundaryFieldRef()[patchi];
            const auto& yp=y.boundaryField()[patchi];
            const auto& kp=this->k_.boundaryField()[patchi];
            const auto& ep=this->epsilon_.boundaryField()[patchi];
            const auto& cp=cmu().boundaryField()[patchi];
            const auto& vp=nu.boundaryField()[patchi];
            forAll(np,f)
            {
                const scalar sk=sqrt(max(kp[f],this->kMin_.value()));
                const scalar Re=yp[f]*sk/max(vp[f],VSMALL);
                const scalar w=fgmEWT::outerWeight(Re,ReYStar_,deltaReY_);
                np[f]=w*cp[f]*sqr(kp[f])/max(ep[f],this->epsilonMin_.value())
                    +(1-w)*cm*fgmEWT::length(yp[f],Re,Cl,70)*sk;
            }
        }
        if(relaxNut) this->nut_.relax(nutRelaxation_);
        nutInitialized_=true;
        this->nut_.correctBoundaryConditions();
        fv::options::New(this->mesh_).correct(this->nut_);
        BasicTurbulenceModel::correctNut();
        if(writeEWTDiagnostics_ && this->runTime_.writeTime())
        {
            volScalarField diagnostic(IOobject("ewtCmu",this->runTime_.timeName(),
                this->mesh_,IOobject::NO_READ,IOobject::NO_WRITE),cmu());
            diagnostic.write();
        }
    }
    virtual void correctNut()
    {
        const auto gradU=fvc::grad(this->U_);
        const volScalarField S2(2*magSqr(dev(symm(gradU())))), magS(sqrt(S2));
        correctNut(gradU(),S2,magS);
    }
public:
    typedef typename BasicTurbulenceModel::alphaField alphaField;
    typedef typename BasicTurbulenceModel::rhoField rhoField;
    typedef typename BasicTurbulenceModel::transportModel transportModel;
    TypeName("fgmEWTRealizableKEpsilon");
    fgmEWTRealizableKEpsilon(const alphaField& a,const rhoField& r,const volVectorField& U,
        const surfaceScalarField& arphi,const surfaceScalarField& phi,
        const transportModel& t,const word& pn=turbulenceModel::propertiesName,
        const word& type=typeName)
    : realizableKE<BasicTurbulenceModel>(a,r,U,arphi,phi,t,pn,type),
      ReYStar_(this->coeffDict_.template getOrDefault<scalar>("ReYStar",200)),
      deltaReY_(this->coeffDict_.template getOrDefault<scalar>("deltaReY",20)),
      kappaEWT_(this->coeffDict_.template getOrDefault<scalar>("kappaEWT",0.41)),
      CmuInner_(this->coeffDict_.template getOrDefault<scalar>("CmuInner",0.09)),
      nutRelaxation_(this->coeffDict_.template getOrDefault<scalar>("nutRelaxation",1)),
      writeEWTDiagnostics_(this->coeffDict_.template getOrDefault<bool>("writeEWTDiagnostics",false)),
      nutInitialized_(false)
    {
        checkCoeffs();
        // The initial epsilon must satisfy the same inner-layer closure used
        // during correction, before validate() computes the first realizable nut.
        blendEpsilon();
    }
    virtual bool read()
    {
        if (!realizableKE<BasicTurbulenceModel>::read()) return false;
        this->coeffDict_.readIfPresent("ReYStar",ReYStar_);
        this->coeffDict_.readIfPresent("deltaReY",deltaReY_);
        this->coeffDict_.readIfPresent("kappaEWT",kappaEWT_);
        this->coeffDict_.readIfPresent("CmuInner",CmuInner_);
        this->coeffDict_.readIfPresent("nutRelaxation",nutRelaxation_);
        this->coeffDict_.readIfPresent("writeEWTDiagnostics",writeEWTDiagnostics_);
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
        const volScalarField S2(2*magSqr(dev(symm(gradU())))), magS(sqrt(S2));
        const volScalarField eta(magS*k/eps);
        const volScalarField C1(max(eta/(scalar(5)+eta),scalar(0.43)));
        const volScalarField nuLimited(max(this->nu(),dimensionedScalar(dimViscosity,Zero)));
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
        eps.boundaryFieldRef().evaluate();
        tmp<fvScalarMatrix> eq
        (
            fvm::ddt(alpha,rho,eps)+fvm::div(phi,eps)
          - fvm::laplacian(alpha*rho*this->DepsilonEff(),eps)
         == C1*alpha*rho*magS*eps
          - fvm::Sp(this->C2_*alpha*rho*eps/(k+sqrt(nuLimited*eps)),eps)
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
        opts.correct(k); bound(k,this->kMin_); correctNut(gradU(),S2,magS);
    }
};
}}
#endif
