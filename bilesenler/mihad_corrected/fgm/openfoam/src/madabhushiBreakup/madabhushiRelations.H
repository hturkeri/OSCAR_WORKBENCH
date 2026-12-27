// SPDX-License-Identifier: GPL-3.0-or-later
//
// Relations of the Madabhushi breakup model for a liquid jet in crossflow.
// Plain C++ (no OpenFOAM types) so that tests/madabhushi can check them alone.
//
// Source: M. Lambert, T. Esch, M. Braun, H. Elasrag, "Enhancement of the
// Madabhushi Liquid Jet in Crossflow Breakup Model by a Ligament Breakup
// Mechanism", ILASS-Europe 2019, equations (1)-(11). Total breakup time:
// M. Pilch, C. A. Erdman, Int. J. Multiphase Flow 13 (1987) 741-757.
// Wave shedding: R. D. Reitz, Atomisation and Spray Technology 3 (1987) 309-337.
#ifndef madabhushiRelations_H
#define madabhushiRelations_H

#include <algorithm>
#include <cmath>

namespace madabhushi
{

//- Dimensionless time after which the droplet is a disc (eq. 2)
const double Tdef = 1.6;

//- Characteristic breakup time D/urel*sqrt(rhoL/rhoG) (eq. 1 without C0, eq. 3)
inline double tStar(double D, double u, double rhoL, double rhoG)
{
    return D/std::max(u, 1e-12)*std::sqrt(rhoL/rhoG);
}

inline double ohnesorge(double muL, double rhoL, double D, double sigma)
{
    return muL/std::sqrt(rhoL*D*sigma);
}

//- Lowest Weber number (on the diameter) that breaks a droplet
inline double WeCritical(double Oh)
{
    return 12*(1 + 1.077*std::pow(Oh, 1.6));
}

//- Total breakup time divided by tStar (Pilch and Erdman). The exponent of the
//  45-351 range is -0.25; OpenFOAM's own PilchErdman model has +0.25 there.
inline double Tbreakup(double We)
{
    const double x = std::max(We - 12, 1e-3);
    if (We < 18) return 6*std::pow(x, -0.25);
    if (We < 45) return 2.45*std::pow(x, 0.25);
    if (We < 351) return 14.1*std::pow(x, -0.25);
    if (We < 2670) return 0.766*std::pow(x, 0.25);
    return 5.5;
}

//- Time divided by tStar at which the first child parcels can appear:
//  end of deformation (We > 40), else the second half of the remaining time
inline double Tstart(double We)
{
    return We > 40 ? Tdef : 0.5*(Tdef + Tbreakup(We));
}

//- Diameter of the deformed droplet divided by its original diameter (eq. 9)
inline double discRatio(double We)
{
    return We < 100 ? 1 + 0.19*std::sqrt(std::max(We, 0.0)) : 2.9;
}

//- Sauter mean diameter after breakup (eq. 7, 8 and 10)
inline double childSMD
(
    double D, double We, double muL, double rhoL, double sigma
)
{
    const double Oh = ohnesorge(muL, rhoL, discRatio(We)*D, sigma);
    const double WeCorr = Oh > 0.1 ? We/(1 + 1.077*std::pow(Oh, 1.6)) : We;
    return 1.5*std::pow(Oh, 0.2)*std::pow(WeCorr, -0.25)*D;
}

//- Diameter from the root-normal volume distribution (eq. 6) for a standard
//  normal random number. Child parcels carry equal mass, so sampling the volume
//  distribution gives the published size distribution. The Sauter mean of the
//  unlimited distribution does not exist (the root can reach zero); limited to
//  two standard deviations the sampled Sauter mean is the requested one.
inline double rootNormalDiameter(double SMD, double gauss)
{
    const double x = 1 + 0.238*std::max(-2.0, std::min(2.0, gauss));
    return 1.2*SMD*x*x;
}

//- Expansion velocity of the disc rim (eq. 5)
inline double rimVelocity(double Cn, double D, double We, double tstar)
{
    return Cn*D/((Tbreakup(We) - Tdef)*tstar);
}

//- Fastest growing Kelvin-Helmholtz wave on a liquid of radius r
struct Wave
{
    double lambda, omega;

    Wave(double r, double u, double rhoL, double rhoG, double muL, double sigma)
    {
        const double We = rhoG*u*u*r/sigma;
        const double Z = ohnesorge(muL, rhoL, r, sigma);
        const double T = Z*std::sqrt(We);
        lambda = 9.02*r*(1 + 0.45*std::sqrt(Z))*(1 + 0.4*std::pow(T, 0.7))
            /std::pow(1 + 0.87*std::pow(We, 1.67), 0.6);
        omega = (0.34 + 0.38*std::pow(We, 1.5))
            /((1 + Z)*(1 + 1.4*std::pow(T, 0.6)))
            *std::sqrt(sigma/(rhoL*r*r*r));
    }

    //- Radius loss rate [m/s] of the parent, zero if the wave is too long
    double stripping(double r, double B0, double B1) const
    {
        const double rc = B0*lambda;
        return rc < r ? (r - rc)*lambda*omega/(3.726*B1*r) : 0;
    }
};

} // End namespace madabhushi

#endif
