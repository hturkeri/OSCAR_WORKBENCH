// SPDX-License-Identifier: GPL-3.0-or-later
// Smooth-wall, equilibrium Kader / Wolfstein / Chen-Patel closures.
#ifndef fgmEwtLaws_H
#define fgmEwtLaws_H
#include <cmath>
#include <algorithm>
#include <limits>
namespace Foam { namespace fgmEWT {
namespace detail {
// IEEE double: exp(x) rounds to exactly +0 for x < -745.14, so skipping the
// call below this argument returns the bitwise-identical value.
inline double expOrZero(double x) { return x < -746.0 ? 0.0 : std::exp(x); }
inline double pow4(double x) { const double x2=x*x; return x2*x2; }
}
inline double blend(double lam, double turb, double gamma)
{
    if (gamma > -1e-14) return lam;
    return detail::expOrZero(gamma)*lam + detail::expOrZero(1/gamma)*turb;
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
namespace detail {
// Re_y(y+)=y+ u+(y+) and its derivative, sharing one log and two exp calls.
// Same expression as uPlus(); y>0.
inline double reY(double y, double kappa, double E, double& dReY)
{
    const double y3=y*y*y, a=1+5*y;
    const double gamma=-0.01*pow4(y)/a;
    if (gamma > -1e-14) { dReY=2*y; return y*y; }
    const double Ey=E*y;
    const double T=std::log(std::max(Ey,1.0))/kappa;
    const double dT=Ey>1 ? 1/(kappa*y) : 0;
    const double ig=1/gamma;
    const double eg=expOrZero(gamma), eig=expOrZero(ig);
    const double dg=-0.01*y3*(4+15*y)/(a*a);
    const double u=eg*y + eig*T;
    const double du=eg*(1+dg*y) + eig*(dT - dg*ig*ig*T);
    dReY=u + y*du;
    return y*u;
}
// Safeguarded Newton on the monotone Re_y(y+) (typically 3-6 steps); every
// evaluation tightens the bracket [lo,hi], a step leaving it falls back to
// bisection/doubling. Returns the root to ~1e-15 relative.
inline double yPlusNewton(double Re, double kappa, double E)
{
    double y=std::sqrt(Re);                       // viscous sublayer
    if (y > 11) for (int i=0;i<3;++i) y=kappa*Re/std::log(E*y);  // log law
    double lo=0, hi=std::numeric_limits<double>::infinity();
    for (int it=0; it<200; ++it)
    {
        double d;
        const double f=reY(y,kappa,E,d)-Re;
        if (f < 0) lo=y; else hi=y;
        if (f == 0) return y;
        const double step=f/d;
        if (d > 0 && std::abs(step) <= 1e-13*y) return y-step;
        const double yn=y-step;
        if (d > 0 && yn > lo && yn < hi) { y=yn; continue; }
        if (hi == std::numeric_limits<double>::infinity()) { y*=2; continue; }
        if (hi-lo <= 4*std::numeric_limits<double>::epsilon()*hi) break;
        y=0.5*(lo+hi);
    }
    return hi == std::numeric_limits<double>::infinity() ? y : 0.5*(lo+hi);
}
}
// Deterministic bracketed inversion of Re_y(U)=y+ u+(y+).
// The result is bitwise identical to the former 80-step bisection: the same
// doubling/bisection sequence is replayed, but the predicate
// mid*uPlus(mid) < Re is evaluated only for points within 1e-12 (relative)
// of the Newton root; farther away its outcome is mid < root (floating-point
// noise of Re_y is ~1e-15 and dRe_y/dy+ > 0), so ~10-15 of the ~85 closure
// evaluations remain; the replay stops once lo/hi are adjacent doubles (the
// former loop could not change them any more). Depends only on (Re, kappa, E).
inline double yPlus(double Re, double kappa=0.41, double E=9.8)
{
    if (Re <= 0) return 0;
    const double yN=detail::yPlusNewton(Re,kappa,E);
    const double zone=1e-12*yN;
    auto below=[&](double x)
    {
        return std::abs(x-yN) <= zone ? x*uPlus(x,kappa,E) < Re : x < yN;
    };
    double lo=0, hi=std::max(1.0,std::sqrt(Re));
    while (below(hi)) hi*=2;
    for (int i=0;i<80;++i)
    {
        const double mid=(lo+hi)*0.5;
        // lo/hi adjacent: every remaining step would leave them unchanged
        if (mid == lo || mid == hi) break;
        if (below(mid)) lo=mid; else hi=mid;
    }
    return 0.5*(lo+hi);
}
inline double outerWeight(double Rey, double transition=200, double width=20)
{ return 0.5*(1+std::tanh((Rey-transition)*std::atanh(0.98)/width)); }
inline double length(double y, double Rey, double Cl, double A)
{ return Cl*y*(-std::expm1(-Rey/A)); }
inline double innerEpsilon(double k,double nu,double y,double Cl)
{
    const double sk=std::sqrt(k), Re=y*sk/nu;
    return k*sk/length(y,Re,Cl,2*Cl);
}
inline double volumeNut(double k,double eps,double nu,double y,double cmOuter,
    double cmInner,double kappa,double transition,double width)
{
    const double sk=std::sqrt(k), Re=y*sk/nu;
    const double w=outerWeight(Re,transition,width);
    const double Cl=kappa*std::pow(cmInner,-.75);
    return w*cmOuter*k*k/eps+(1-w)*cmInner*length(y,Re,Cl,70)*sk;
}
// Use the viscosity actually used by k production, including EWT blending.
inline double standardEpsilonProduction(double C1,double G,double eps,double k)
{ return C1*G*(eps/k); }
inline double wallProductionRate(double yp,double nu,double y,double kappa)
{
    if (yp==0) return 0;
    const double ut=yp*nu/y;
    const double gamma=-.01*detail::pow4(yp)/(1+5*yp);
    const double derivative=blend(1,1/(kappa*yp),gamma);
    const double shear=ut*ut/nu*derivative;
    return shear*shear;
}
}}
#endif
