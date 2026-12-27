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
#include "ewtModelTools.H"
#include "ewtTransportMatrix.H"
#include "ewtEpsilonMatrix.H"
#include "fgmEWTNutWallFunctionFvPatchScalarField.H"
namespace Foam { namespace RASModels {
template<class BasicTurbulenceModel>
class fgmEWTRealizableKEpsilon : public realizableKE<BasicTurbulenceModel>
{
    scalar ReYStar_, deltaReY_, kappaEWT_, CmuInner_, nutRelaxation_;
    bool writeEWTDiagnostics_, nutInitialized_, implicitEpsilonBlending_, positiveTransport_;
    void checkCoeffs() const
    {
        if (!std::isfinite(ReYStar_) || !std::isfinite(deltaReY_) || !std::isfinite(kappaEWT_)
            || !std::isfinite(CmuInner_) || ReYStar_<=0 || deltaReY_<=0 || kappaEWT_<=0 || CmuInner_<=0)
            FatalErrorInFunction << "EWT coefficients must be positive" << exit(FatalError);
        if(!std::isfinite(nutRelaxation_) || nutRelaxation_<=0 || nutRelaxation_>1)
            FatalErrorInFunction << "nutRelaxation must be in (0,1]" << exit(FatalError);
    }
    void blendEpsilon()
    {
        const auto tn=this->nu();
        fgmEWT::initializeEpsilon(this->k_,this->epsilon_,tn(),wallDist::New(this->mesh_).y(),
            CmuInner_,kappaEWT_,ReYStar_,deltaReY_,this->epsilonMin_.value());
    }
    void coupleInnerEpsilon(fvScalarMatrix& eq) const
    {
        const auto tn=this->nu();
        fgmEWT::coupleEpsilon(eq,this->k_,tn(),wallDist::New(this->mesh_).y(),
            CmuInner_,kappaEWT_,ReYStar_,deltaReY_,this->epsilonMin_.value(),writeEWTDiagnostics_);
    }
protected:
    virtual void correctNut(const volTensorField& gradU, const volScalarField& S2,
                            const volScalarField& magS)
    {
        const bool relaxNut=nutInitialized_ && nutRelaxation_<1;
        if(relaxNut) this->nut_.storePrevIter();
        const auto cmu=this->rCmu(gradU,S2,magS);
        const auto tn=this->nu();
        fgmEWT::updateNut(this->nut_,this->k_,this->epsilon_,tn(),wallDist::New(this->mesh_).y(),
            CmuInner_,kappaEWT_,ReYStar_,deltaReY_,this->kMin_.value(),this->epsilonMin_.value(),
            [&](label patchi,label i) { return patchi<0 ? cmu()[i] : cmu().boundaryField()[patchi][i]; });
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
      nutInitialized_(false),
      implicitEpsilonBlending_(this->coeffDict_.template getOrDefault<bool>("implicitEpsilonBlending",true)),
      positiveTransport_(this->coeffDict_.template getOrDefault<bool>("positiveTransport",true))
    {
        checkCoeffs();
        // The implicit equation supplies the closure. Do not blend a saved
        // transition-layer epsilon again on every constructor/restart.
        if(!implicitEpsilonBlending_) blendEpsilon();
        Info<< "FGM EWT realizable epsilon coupling: "
            << (implicitEpsilonBlending_ ? "matrix (r10 source)" : "legacy post-blend") << nl;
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
        this->coeffDict_.readIfPresent("implicitEpsilonBlending",implicitEpsilonBlending_);
        this->coeffDict_.readIfPresent("positiveTransport",positiveTransport_);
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
        // Refresh processor/inlet/wall values before explicit lagged products.
        k.correctBoundaryConditions();
        const volScalarField::Internal divU(fvc::div(fvc::absolute(this->phi(),U))().v());
        const auto gradU=fvc::grad(U);
        const volScalarField S2(2*magSqr(dev(symm(gradU())))), magS(sqrt(S2));
        const volScalarField nuLimited(max(this->nu(),dimensionedScalar(dimViscosity,Zero)));
        volScalarField::Internal GbyNu
            (IOobject::scopedName(this->type(),"GbyNu"),S2.v());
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
                const scalar Y=yp()[f];
                if (!std::isfinite(Y) || Y<0 || !std::isfinite(nv()[f]) || nv()[f]<=0
                    || !std::isfinite(y[f]) || y[f]<=0)
                    FatalErrorInFunction << "Invalid EWT wall production input: patch="
                        << wall.patch().name() << " face=" << f << exit(FatalError);
                const label cell=wall.patch().faceCells()[f];
                wallProduction[cell]+=fgmEWT::wallProductionRate(Y,nv()[f],y[f],wall.kappa());
                ++wallCount[cell];
            }
        }
        forAll(wallCount,i)
            if (wallCount[i]) GbyNu[i]=wallProduction[i]/wallCount[i];
        const volScalarField::Internal G(this->GName(),this->nut_()*GbyNu);
        eps.boundaryFieldRef().updateCoeffs();
        eps.boundaryFieldRef().evaluate();
        volScalarField::Internal epsilonProduction
        (
            IOobject::scopedName(this->type(),"epsilonProduction"),
            G*dimensionedScalar("inverseTime",dimless/dimTime,0.)
        );
        forAll(epsilonProduction,i)
        {
            // The same effective wall shear drives k and epsilon production.
            // rCmu keeps the original realizable tensor-invariant definition.
            if(!std::isfinite(GbyNu[i]) || GbyNu[i]<0 || k[i]<=0 || eps[i]<=0)
                FatalErrorInFunction<<"Invalid realizable EWT production cell="<<i<<exit(FatalError);
            try { epsilonProduction[i]=fgmEWT::realizableEpsilonProduction(GbyNu[i],k[i],eps[i]); }
            catch(const std::exception& error)
            { FatalErrorInFunction<<error.what()<<" cell="<<i<<exit(FatalError); }
        }
        tmp<fvScalarMatrix> eq
        (
            fvm::ddt(alpha,rho,eps)+fvm::div(phi,eps)
          - fvm::laplacian(alpha*rho*this->DepsilonEff(),eps)
         == alpha()*rho()*epsilonProduction
          - fvm::Sp(this->C2_*alpha*rho*eps/(k+sqrt(nuLimited*eps)),eps)
          + this->epsilonSource()+opts(alpha,rho,eps)
        );
        // Blend the equations before relaxation, so inner and outer cells see
        // the same implicit epsilon field. k, nu and weights are lagged at this
        // nonlinear iteration; the algebraic row receives equation relaxation.
        if (implicitEpsilonBlending_) coupleInnerEpsilon(eq.ref());
        eq.ref().relax(); opts.constrain(eq.ref());
        eq.ref().boundaryManipulate(eps.boundaryFieldRef());
        autoPtr<fvScalarMatrix> epsOriginal;
        if(writeEWTDiagnostics_) epsOriginal.reset(new fvScalarMatrix(eq()));
        fgmEWT::stabilizeTransport(eq.ref(),positiveTransport_,writeEWTDiagnostics_);
        solve(eq);
        if(epsOriginal.valid()) fgmEWT::auditOriginalResidual(epsOriginal());
        fgmEWT::auditTransportField(eps,"afterSolve",writeEWTDiagnostics_);
        opts.correct(eps);
        fgmEWT::auditTransportField(eps,"afterOptions",writeEWTDiagnostics_);
        bound(eps,this->epsilonMin_);
        eps.correctBoundaryConditions();
        // Do not overwrite the just-solved matrix-coupled field. Keep the old
        // path available only for controlled comparisons on copied cases.
        if (!implicitEpsilonBlending_) blendEpsilon();
        tmp<fvScalarMatrix> keq
        (
            fvm::ddt(alpha,rho,k)+fvm::div(phi,k)
          - fvm::laplacian(alpha*rho*this->DkEff(),k)
         == alpha()*rho()*G
          - fvm::SuSp((2.0/3)*alpha()*rho()*divU,k)
          - fvm::Sp(alpha()*rho()*eps()/k(),k)+this->kSource()+opts(alpha,rho,k)
        );
        keq.ref().relax(); opts.constrain(keq.ref());
        autoPtr<fvScalarMatrix> kOriginal;
        if(writeEWTDiagnostics_) kOriginal.reset(new fvScalarMatrix(keq()));
        fgmEWT::stabilizeTransport(keq.ref(),positiveTransport_,writeEWTDiagnostics_);
        solve(keq);
        if(kOriginal.valid()) fgmEWT::auditOriginalResidual(kOriginal());
        fgmEWT::auditTransportField(k,"afterSolve",writeEWTDiagnostics_);
        opts.correct(k);
        fgmEWT::auditTransportField(k,"afterOptions",writeEWTDiagnostics_);
        bound(k,this->kMin_);
        k.correctBoundaryConditions();
        correctNut(gradU(),S2,magS);
    }
};
}}
#endif
