// SPDX-License-Identifier: GPL-3.0-or-later
#ifndef fgmEwtEpsilonMatrix_H
#define fgmEwtEpsilonMatrix_H
#include "fvMatrices.H"
#include "ewtEpsilonBlend.H"

namespace Foam { namespace fgmEWT {
inline void blendEpsilonMatrix
(
    fvScalarMatrix& eq, const scalarField& outer, const scalarField& target
)
{
    const fvMesh& mesh = eq.psi().mesh();
    if (outer.size() != mesh.nCells() || target.size() != mesh.nCells())
        FatalErrorInFunction << "EWT epsilon blend field size mismatch"
            << exit(FatalError);

    // Includes physical and processor/cyclic boundary diagonal contributions.
    const scalarField D(eq.D());
    forAll(D, i)
        if (!validEpsilonRow(outer[i], target[i], D[i]))
            FatalErrorInFunction << "Invalid EWT epsilon row: cell=" << i
                << " centre=" << mesh.C()[i] << " weight=" << outer[i]
                << " target=" << target[i] << " diagonal=" << D[i]
                << exit(FatalError);

    // The epsilon transport equation does not export a conservative face flux.
    // Its non-orthogonal correction has already entered the assembled source.
    // Work on the LDU coefficients directly so a cached flux correction does
    // not prevent row scaling; no caller may use eq.flux() after this operation.
    if (eq.hasUpper() || eq.hasLower())
    {
        scalarField& upper = eq.upper();
        scalarField& lower = eq.lower(); // also expands symmetric storage
        const auto& owner = eq.lduAddr().lowerAddr();
        const auto& neighbour = eq.lduAddr().upperAddr();
        forAll(upper, facei)
        {
            scaleEpsilonCoefficient(upper[facei], outer[owner[facei]]);
            scaleEpsilonCoefficient(lower[facei], outer[neighbour[facei]]);
        }
    }
    forAll(eq.boundaryCoeffs(), patchi)
    {
        const auto& owners = mesh.boundary()[patchi].faceCells();
        auto& internal = eq.internalCoeffs()[patchi];
        auto& boundary = eq.boundaryCoeffs()[patchi];
        forAll(boundary, facei)
        {
            const scalar w = outer[owners[facei]];
            scaleEpsilonCoefficient(internal[facei], w);
            scaleEpsilonCoefficient(boundary[facei], w);
        }
    }
    forAll(D, i)
        blendEpsilonRow(eq.diag()[i], eq.source()[i], D[i], outer[i], target[i]);
}
}}
#endif
