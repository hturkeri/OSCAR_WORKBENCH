// SPDX-License-Identifier: GPL-3.0-or-later
// Reference copy of the pre-IP10 ewtLaws.H (80-step bisection yPlus) used only by
// ewtLawsEquivTest.C to check the optimised closures against it. Do not use in solvers.
#ifndef fgmEwtLawsReference_H
#define fgmEwtLawsReference_H
#include <cmath>
#include <algorithm>
namespace Foam { namespace fgmEWTref {
inline double blend(double lam, double turb, double gamma)
{
    if (gamma > -1e-14) return lam;
    return std::exp(gamma)*lam + std::exp(1/gamma)*turb;
}
inline double uPlus(double y, double kappa=0.41, double E=9.8)
{
    if (y <= 0) return 0;
    return blend(y, std::log(std::max(E*y,1.0))/kappa,
        -0.01*std::pow(y,4)/(1+5*y));
}
inline double tPlus(double y, double Pr, double Prt=0.85,
                    double kappa=0.41, double E=9.8)
{
    if (y <= 0) return 0;
    const double r=Pr/Prt;
    const double P=9.24*(std::pow(r,0.75)-1)*(1+0.28*std::exp(-0.007*r));
    return std::max(1e-30, blend(Pr*y,
        Prt*(std::log(std::max(E*y,1.0))/kappa+P),
        -0.01*std::pow(Pr*y,4)/(1+5*std::pow(Pr,3)*y)));
}
// Deterministic bracketed inversion of Re_y(U)=y+ u+(y+).
inline double yPlus(double Re, double kappa=0.41, double E=9.8)
{
    if (Re <= 0) return 0;
    double lo=0, hi=std::max(1.0,std::sqrt(Re));
    while (hi*uPlus(hi,kappa,E)<Re) hi*=2;
    for (int i=0;i<80;++i)
    {
        const double mid=(lo+hi)*0.5;
        if (mid*uPlus(mid,kappa,E)<Re) lo=mid; else hi=mid;
    }
    return 0.5*(lo+hi);
}
inline double outerWeight(double Rey, double transition=200, double width=20)
{ return 0.5*(1+std::tanh((Rey-transition)*std::atanh(0.98)/width)); }
inline double length(double y, double Rey, double Cl, double A)
{ return Cl*y*(-std::expm1(-Rey/A)); }
}}
#endif
