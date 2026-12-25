// SPDX-License-Identifier: GPL-3.0-or-later
#ifndef fgmLayerCoupling_H
#define fgmLayerCoupling_H

#include <cmath>

// Per unit area, one conformal face. No OpenFOAM headers or global state.
namespace fgmLayerCoupling
{
struct Mixed
{
    double valueFraction; // weight on the neighbouring cell temperature
    double refGradient;   // K/m, positive in the outward normal direction
};

// The energy operator uses B=k*delta [W/(m2 K)]. The mapped branch to
// the common source plane has E=1/(1/B+R), with R [m2 K/W] on this side.
inline bool effectiveConductance
(
    double k, double delta, double R, double& E
) noexcept
{
    if (!std::isfinite(k) || !(k > 0) || !std::isfinite(delta) || !(delta > 0)
        || !std::isfinite(R) || R < 0)
    {
        return false;
    }
    const double B = k*delta;
    if (!std::isfinite(B) || !(B > 0)) return false;
    E = R == 0 ? B : 1.0/(1.0/B + R);
    return std::isfinite(E) && E > 0;
}

// S=qr+qrNbr [W/m2] is absorbed once at the common opaque source plane.
// Eliminate the neighbour half-cell and both sets of layers. As seen
// from the local mesh face their conductance is H=En/(1+R*En).
// Then Tface=(1-f)*(Tcell+refGradient/delta)+f*Tnbr, f=H/(B+H).
// With outward conductive flux q=B*(Tcell-Tface), qi+qj+S=0.
inline bool mixedCoeffs
(
    double k, double delta, double R, double En, double S, Mixed& result
) noexcept
{
    double E;
    if (!effectiveConductance(k, delta, R, E)
        || !std::isfinite(En) || !(En > 0) || !std::isfinite(S))
    {
        return false;
    }
    const double share = 1.0/(1.0 + R*En);
    const double H = En*share;
    result.valueFraction = H/(k*delta + H);
    result.refGradient = (S/k)*share;
    return result.valueFraction > 0 && result.valueFraction < 1
        && std::isfinite(result.refGradient);
}
}

#endif
