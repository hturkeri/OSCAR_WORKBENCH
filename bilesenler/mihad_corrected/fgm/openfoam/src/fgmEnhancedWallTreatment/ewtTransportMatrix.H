// SPDX-License-Identifier: GPL-3.0-or-later
#ifndef fgmEwtTransportMatrix_H
#define fgmEwtTransportMatrix_H
#include "fvMatrices.H"
#include "ewtPositiveTransport.H"
namespace Foam { namespace fgmEWT {
inline void stabilizeTransport(fvScalarMatrix& eq, bool enabled, bool diagnostics)
{
    if(!enabled) return;
    const auto& field=eq.psi(); const auto& mesh=field.mesh();
    const auto& old=field.primitiveField();
    scalarField originalD(eq.D()), deltaD(old.size(),Zero), deltaB(old.size(),Zero);
    scalarField offMagnitude(old.size(),Zero), physicalB(old.size(),Zero);
    label positiveCoefficients=0, dominanceRows=0, sinkRows=0;
    scalar minSource=GREAT;
    try
    {
        forAll(old,i)
            if(!std::isfinite(old[i]) || old[i]<=0)
                throw std::runtime_error("EWT transport starts with a nonpositive/nonfinite field");
        if(eq.hasUpper() || eq.hasLower())
        {
            auto& upper=eq.upper(); auto& lower=eq.lower();
            const auto& owner=eq.lduAddr().lowerAddr();
            const auto& neighbour=eq.lduAddr().upperAddr();
            forAll(upper,f)
            {
                const label o=owner[f],n=neighbour[f];
                positiveCoefficients+=deferPositiveCoefficient
                    (upper[f],old[o],old[n],deltaD[o],deltaB[o]);
                positiveCoefficients+=deferPositiveCoefficient
                    (lower[f],old[n],old[o],deltaD[n],deltaB[n]);
                offMagnitude[o]-=upper[f]; offMagnitude[n]-=lower[f];
            }
        }
        forAll(field.boundaryField(),p)
        {
            const auto& patch=field.boundaryField()[p];
            const auto& owner=mesh.boundary()[p].faceCells();
            auto& bc=eq.boundaryCoeffs()[p];
            if(patch.coupled())
            {
                // v2106 processor fields expose the neighbour data from the
                // already evaluated field. No rank-conditional collective.
                const auto neighbour=patch.patchNeighbourField();
                forAll(bc,f)
                {
                    const label o=owner[f]; scalar a=-bc[f];
                    positiveCoefficients+=deferPositiveCoefficient
                        (a,old[o],neighbour()[f],deltaD[o],deltaB[o]);
                    bc[f]=-a; offMagnitude[o]-=a;
                }
            }
            else forAll(bc,f) physicalB[owner[f]]+=bc[f];
        }
        forAll(old,i)
        {
            const scalar beforeD=originalD[i]+deltaD[i];
            const scalar beforeB=eq.source()[i]+deltaB[i]+physicalB[i];
            scalar D=beforeD,b=beforeB;
            minSource=min(minSource,b);
            const auto changes=positiveTransportRow(D,b,offMagnitude[i],old[i]);
            dominanceRows+=changes.dominance; sinkRows+=changes.sink;
            eq.diag()[i]+=deltaD[i]+(D-beforeD);
            eq.source()[i]+=deltaB[i]+(b-beforeB);
        }
    }
    catch(const std::exception& error)
    {
        FatalErrorInFunction<<"EWT_TRANSPORT_INVALID rank="<<Pstream::myProcNo()
            <<" field="<<field.name()<<" time="<<field.time().timeName()
            <<" region="<<mesh.name()<<" "<<error.what()<<exit(FatalError);
    }
    if(diagnostics && (positiveCoefficients || dominanceRows || sinkRows))
        Pout<<"EWT_MATRIX_STABILIZE rank="<<Pstream::myProcNo()
            <<" time="<<field.time().timeName()<<" region="<<mesh.name()
            <<" field="<<field.name()<<" positiveOffdiag="<<positiveCoefficients
            <<" dominanceRows="<<dominanceRows<<" negativeSourceRows="<<sinkRows
            <<" minAssembledSource="<<minSource<<endl;
    // This matrix must not be used to report a conservative face flux.
}
// Evaluate b - A*x on the evaluated scalar field. v2106 scalar residual()
// sends coupled coefficients to lduMatrix and adds coupled boundary sources
// again. Assemble each physical and coupled face exactly once here.
inline scalarField assembledResidual(const fvScalarMatrix& eq)
{
    const auto& x=eq.psi();
    const auto& mesh=x.mesh();
    const auto d=eq.D();
    scalarField r(eq.source());
    forAll(r,i) r[i]-=d()[i]*x[i];
    if(eq.hasUpper() || eq.hasLower())
    {
        const auto& owner=eq.lduAddr().lowerAddr();
        const auto& neighbour=eq.lduAddr().upperAddr();
        const auto& u=eq.upper(); const auto& l=eq.lower();
        forAll(u,f)
        {
            r[owner[f]]-=u[f]*x[neighbour[f]];
            r[neighbour[f]]-=l[f]*x[owner[f]];
        }
    }
    forAll(x.boundaryField(),p)
    {
        const auto& patch=x.boundaryField()[p];
        const auto& owner=mesh.boundary()[p].faceCells();
        const auto& b=eq.boundaryCoeffs()[p];
        if(patch.coupled())
        {
            const auto nb=patch.patchNeighbourField();
            forAll(b,f) r[owner[f]]+=b[f]*nb()[f];
        }
        else forAll(b,f) r[owner[f]]+=b[f];
    }
    return r;
}
// Reports the original, unmodified linear equation at the new iterate.
// Needed to detect a solution stalled by stabilization; not a nonlinear
// coupled-flow convergence criterion. All ranks audit uniformly.
inline void auditOriginalResidual(const fvScalarMatrix& original)
{
    const auto residual=assembledResidual(original);
    const auto diagonal=original.D();
    scalar maxResidual=0,scale=VSMALL;
    forAll(residual,i)
    {
        maxResidual=max(maxResidual,mag(residual[i]));
        scale=max(scale,mag(diagonal()[i]*original.psi()[i])+mag(original.source()[i]));
    }
    Pout<<"EWT_ORIGINAL_RESIDUAL rank="<<Pstream::myProcNo()
        <<" time="<<original.psi().time().timeName()
        <<" region="<<original.psi().mesh().name()<<" field="<<original.psi().name()
        <<" maxAbs="<<maxResidual<<" relativeLocal="<<maxResidual/scale<<endl;
}
inline void auditTransportField(const volScalarField& field,const word& stage,bool writeFields)
{
    label negative=0,bad=0,worst=-1;
    scalar minimum=GREAT;
    forAll(field,i)
    {
        if(!std::isfinite(field[i])) {++bad;worst=i;}
        else
        {
            if(field[i]<0) ++negative;
            if(field[i]<minimum) {minimum=field[i];if(!bad)worst=i;}
        }
    }
    if(negative || bad)
    {
        Pout<<"EWT_FIELD_INVALID rank="<<Pstream::myProcNo()
            <<" time="<<field.time().timeName()<<" region="<<field.mesh().name()
            <<" field="<<field.name()<<" stage="<<stage
            <<" negativeCells="<<negative<<" nonfiniteCells="<<bad
            <<" min="<<minimum<<" localCell="<<worst;
        if(worst>=0)Pout<<" centre="<<field.mesh().C()[worst];
        Pout<<endl;
    }
    if(writeFields && field.time().writeTime())
    {
        const bool anyInvalid=returnReduce(bool(negative || bad),orOp<bool>());
        if(anyInvalid)
        {
            volScalarField raw(IOobject("ewtRaw_"+field.name()+"_"+stage,
                field.time().timeName(),field.mesh(),IOobject::NO_READ,IOobject::NO_WRITE,false),field);
            raw.write();
        }
    }
    if(bad) FatalErrorInFunction<<"Nonfinite EWT field; see EWT_FIELD_INVALID"<<exit(FatalError);
}
} }
#endif
