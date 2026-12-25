// SPDX-License-Identifier: GPL-3.0-or-later
#ifndef FGMProgressSource_H
#define FGMProgressSource_H
#include "FGMCombustion.H"
#include "fvMatrices.H"
namespace Foam
{
//- Chemistry term of the C equation, written implicitly.
//
//  omega_C >= 0:  omega_C = k*(C_b - C),  k = omega_C/(C_b - C)
//  omega_C <  0:  omega_C = k*(C_u - C),  k = omega_C/(C_u - C)
//
//  Same rate as the table at the C it was looked up with, so a converged
//  solution is unchanged. The explicit form let one iteration carry C far past
//  C_b, where the table source is zero and nothing brings C back.
//  C itself is not clipped and the table is not modified.
inline tmp<fvScalarMatrix> fgmProgressSource
(
    FGMCombustion& reaction,
    const volScalarField& C
)
{
    const scalarField& w = reaction.captureProgressSource().primitiveField();
    const scalarField& Cu = reaction.property("C_u").primitiveField();
    const scalarField& Cb = reaction.property("C_b").primitiveField();
    const scalarField& V = C.mesh().V();
    const scalar small = 1e-6;

    tmp<fvScalarMatrix> tSource(new fvScalarMatrix(C, dimMass/dimTime));
    fvScalarMatrix& source = tSource.ref();
    scalarField& diag = source.diag();
    scalarField& rhs = source.source();
    forAll(w, i)
    {
        const bool forward = w[i] >= 0;
        const scalar target = forward ? Cb[i] : Cu[i];
        const scalar k = mag(w[i])/max(forward ? target - C[i] : C[i] - target, small);
        // fvMatrix convention of fvm::Sp(-k, C) + fvm::Su(k*target, C)
        diag[i] = -V[i]*k;
        rhs[i] = -V[i]*k*target;
    }
    return tSource;
}
}
#endif
