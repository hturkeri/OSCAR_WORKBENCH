// SPDX-License-Identifier: GPL-3.0-or-later
#ifndef fgmEwtEpsilonBlend_H
#define fgmEwtEpsilonBlend_H
#include <cmath>

namespace Foam { namespace fgmEWT {
// Row-wise blend of the transport residual and an algebraic inner closure:
// w_i (A epsilon - b)_i + (1-w_i) D_i (epsilon_i-target_i) = 0.
// D includes boundary diagonal contributions. This is NOT a face diffusivity
// interpolation: each side of an internal/coupled face uses its own row weight.
template<class Scalar>
inline bool validEpsilonRow(Scalar w, Scalar target, Scalar D)
{
    return std::isfinite(w) && w >= 0 && w <= 1
        && std::isfinite(target) && target > 0
        && std::isfinite(D) && D > 0;
}

template<class Scalar>
inline void blendEpsilonRow
(
    Scalar& diagonal, Scalar& source,
    Scalar D, Scalar w, Scalar target
)
{
    // Exact outer limit; avoid even an unnecessary round-off change.
    if (w == 1) return;
    const Scalar innerDiagonal = (1-w)*D;
    diagonal = w*diagonal + innerDiagonal;
    source = w*source + innerDiagonal*target;
}

template<class Scalar>
inline void scaleEpsilonCoefficient(Scalar& coefficient, Scalar rowWeight)
{
    coefficient *= rowWeight;
}
}}
#endif
