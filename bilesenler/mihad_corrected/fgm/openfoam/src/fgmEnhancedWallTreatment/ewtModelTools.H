// SPDX-License-Identifier: GPL-3.0-or-later
// Shared two-layer volume closure, equation coupling and calculated patches.
#ifndef fgmEwtModelTools_H
#define fgmEwtModelTools_H
#include "ewtLaws.H"
#include "ewtEpsilonMatrix.H"
#include "volFields.H"
namespace Foam { namespace fgmEWT {
inline void epsilonInputs
(
    const volScalarField& k, const volScalarField& nu, const volScalarField& y,
    scalar cm, scalar kappa, scalar transition, scalar width, scalar epsMin,
    scalarField& outer, scalarField& target
)
{
    const scalar Cl=kappa*pow(cm,-0.75);
    forAll(outer,i)
    {
        if (!std::isfinite(k[i]) || k[i]<=0 || !std::isfinite(nu[i]) || nu[i]<=0
            || !std::isfinite(y[i]) || y[i]<=0)
            FatalErrorInFunction << "Invalid EWT closure input: cell=" << i
                << " centre=" << k.mesh().C()[i] << " k=" << k[i]
                << " nu=" << nu[i] << " wallDistance=" << y[i]
                << exit(FatalError);
        const scalar sk=sqrt(k[i]), Re=y[i]*sk/nu[i];
        outer[i]=outerWeight(Re,transition,width);
        target[i]=max(innerEpsilon(k[i],nu[i],y[i],Cl),epsMin);
        if (!std::isfinite(target[i]) || !std::isfinite(outer[i]))
            FatalErrorInFunction << "Nonfinite EWT closure: cell=" << i
                << " k=" << k[i] << " nu=" << nu[i] << " y=" << y[i]
                << exit(FatalError);
    }
}
inline void writeDiagnostic(const word& name,const volScalarField& reference,
    const dimensionSet& dimensions,const scalarField& values)
{
    volScalarField field
    (
        IOobject(name,reference.time().timeName(),reference.mesh(),
            IOobject::NO_READ,IOobject::NO_WRITE,false),
        reference.mesh(),dimensionedScalar("zero",dimensions,0.),"zeroGradient"
    );
    field.primitiveFieldRef()=values;
    field.correctBoundaryConditions();
    field.write();
}
inline void initializeEpsilon
(
    const volScalarField& k, volScalarField& eps, const volScalarField& nu,
    const volScalarField& y, scalar cm, scalar kappa, scalar transition,
    scalar width, scalar epsMin
)
{
    scalarField w(k.size()),target(k.size());
    epsilonInputs(k,nu,y,cm,kappa,transition,width,epsMin,w,target);
    forAll(w,i) eps.primitiveFieldRef()[i]=max(w[i]*eps[i]+(1-w[i])*target[i],epsMin);
    eps.correctBoundaryConditions();
}
inline void coupleEpsilon
(
    fvScalarMatrix& eq, const volScalarField& k, const volScalarField& nu,
    const volScalarField& y, scalar cm, scalar kappa, scalar transition,
    scalar width, scalar epsMin, bool diagnostics
)
{
    scalarField w(k.size()),target(k.size());
    epsilonInputs(k,nu,y,cm,kappa,transition,width,epsMin,w,target);
    if (diagnostics && k.time().writeTime())
    {
        scalarField Re(k.size());
        forAll(Re,i) Re[i]=y[i]*sqrt(k[i])/nu[i];
        writeDiagnostic("ewtReY",k,dimless,Re);
        writeDiagnostic("ewtOuterWeight",k,dimless,w);
        writeDiagnostic("ewtEpsilonInner",k,eq.psi().dimensions(),target);
        writeDiagnostic("ewtNuInput",k,dimViscosity,nu.primitiveField());
    }
    blendEpsilonMatrix(eq,w,target);
}
// Only calculated patches need values assigned here. Fixed-value, mixed,
// zeroGradient, wall functions and processor patches own their evaluation.
template<class CmuAt>
void updateNut
(
    volScalarField& nut, const volScalarField& k, const volScalarField& eps,
    const volScalarField& nu, const volScalarField& y, scalar cm, scalar kappa,
    scalar transition, scalar width, scalar kMin, scalar epsMin, CmuAt cmuAt
)
{
    auto& nt=nut.primitiveFieldRef();
    forAll(nt,i)
    {
        if (!std::isfinite(k[i]) || k[i]<=0 || !std::isfinite(eps[i]) || eps[i]<=0
            || !std::isfinite(nu[i]) || nu[i]<=0 || !std::isfinite(y[i]) || y[i]<=0)
            FatalErrorInFunction << "Invalid EWT viscosity input: cell=" << i
                << " k=" << k[i] << " epsilon=" << eps[i] << " nu=" << nu[i]
                << " wallDistance=" << y[i] << exit(FatalError);
        nt[i]=volumeNut(k[i],eps[i],nu[i],y[i],cmuAt(-1,i),cm,kappa,transition,width);
        if (!std::isfinite(nt[i]) || nt[i]<0)
            FatalErrorInFunction << "Invalid EWT nut: cell=" << i << " nut=" << nt[i]
                << exit(FatalError);
    }
    forAll(nut.boundaryField(),patchi)
    {
        auto& np=nut.boundaryFieldRef()[patchi];
        if (np.type()!="calculated") continue;
        const auto& kp=k.boundaryField()[patchi];
        const auto& ep=eps.boundaryField()[patchi];
        const auto& vp=nu.boundaryField()[patchi];
        const auto& yp=y.boundaryField()[patchi];
        forAll(np,f)
        {
            if (!std::isfinite(kp[f]) || kp[f]<0 || !std::isfinite(ep[f]) || ep[f]<0
                || !std::isfinite(vp[f]) || vp[f]<=0 || !std::isfinite(yp[f]) || yp[f]<0)
                FatalErrorInFunction << "Invalid EWT calculated patch input: patch="
                    << np.patch().name() << " face=" << f << exit(FatalError);
            np[f]=volumeNut(max(kp[f],kMin),max(ep[f],epsMin),vp[f],yp[f],
                cmuAt(patchi,f),cm,kappa,transition,width);
            if (!std::isfinite(np[f]) || np[f]<0)
                FatalErrorInFunction << "Invalid EWT calculated nut: patch="
                    << np.patch().name() << " face=" << f << exit(FatalError);
        }
    }
}
}}
#endif
