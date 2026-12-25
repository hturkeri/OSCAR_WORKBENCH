// SPDX-License-Identifier: GPL-3.0-or-later
#ifndef fgmEwtPositiveTransport_H
#define fgmEwtPositiveTransport_H
#include <algorithm>
#include <cmath>
#include <limits>
#include <stdexcept>

namespace Foam { namespace fgmEWT {
// Lag positive off-diagonals without changing the residual at the old iterate.
// a*x_j -> a*x_i on the left; a*(x_i_old-x_j_old) on the right.
// At a positive converged fixed point the original discretization is recovered.
template<class S>
inline bool deferPositiveCoefficient(S& a, S own, S neighbour, S& d, S& b)
{
    if (!std::isfinite(a) || !std::isfinite(own) || own<=0
        || !std::isfinite(neighbour) || neighbour<=0)
        throw std::runtime_error("Nonfinite coefficient or nonpositive lagged turbulence value");
    if(a<=0) return false;
    d+=a; b+=a*(own-neighbour); a=0;
    return true;
}
struct PositiveRowChange { bool dominance, sink; double addedDiagonal; };
// D and b include physical boundary contributions; n is sum of magnitudes
// of the remaining (nonpositive) implicit off-diagonals, including interfaces.
template<class S>
inline PositiveRowChange positiveTransportRow(S& D, S& b, S n, S old)
{
    if(!std::isfinite(D) || !std::isfinite(b) || !std::isfinite(n) || n<0
        || !std::isfinite(old) || old<=0)
        throw std::runtime_error("Invalid turbulence matrix row or lagged value");
    PositiveRowChange result{false,false,0};
    if(D<=n)
    {
        const S scale=std::max(std::abs(D),n);
        const S margin=std::max(S(64)*std::numeric_limits<S>::epsilon()*scale,
                               std::numeric_limits<S>::min());
        const S add=(n-D)+margin;
        D+=add; b+=add*old;
        result.dominance=true; result.addedDiagonal+=add;
    }
    if(b<0)
    {
        // Patankar sink linearization. Preserve D*old-b exactly in real
        // arithmetic; do not replace a negative solution by a chosen value.
        const S add=-b/old;
        D+=add; b=0;
        result.sink=true; result.addedDiagonal+=add;
    }
    if(!std::isfinite(D) || !std::isfinite(b) || D<=0 || D<n)
        throw std::runtime_error("Nonfinite/invalid stabilized turbulence matrix row");
    return result;
}
// EWT changes the wall shear used by k production. Realizable epsilon must
// use that same effective shear in both C1 and C1*S*epsilon.
inline double realizableEpsilonProduction(double shear2,double k,double eps)
{
    if(!std::isfinite(shear2)||shear2<0||!std::isfinite(k)||k<=0||!std::isfinite(eps)||eps<=0)
        throw std::runtime_error("Invalid realizable epsilon production input");
    const double shear=std::sqrt(shear2);
    // Evaluate the ratio before the product. Widen only the exceptional
    // intermediate-overflow/underflow path (Linux v2106 long double).
    const double ratio=k/eps;
    const long double eta=std::isfinite(ratio) && ratio>0
        ? static_cast<long double>(shear)*ratio
        : static_cast<long double>(shear)*k/eps;
    const double c1=std::max(static_cast<double>(eta/(5.L+eta)),.43);
    const double result=c1*shear*eps;
    if(!std::isfinite(result)) throw std::runtime_error("Realizable epsilon production overflow");
    return result;
}
} }
#endif
