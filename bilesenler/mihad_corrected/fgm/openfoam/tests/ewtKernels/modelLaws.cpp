// SPDX-License-Identifier: GPL-3.0-or-later
// Production scalar closures. This executable is not an OpenFOAM flow test.
#include "../../src/fgmEnhancedWallTreatment/ewtLaws.H"
#include <iostream>
#include <stdexcept>
#include <cmath>
using namespace Foam::fgmEWT;
int checks=0;
void check(bool yes,const char* message)
{ ++checks; if (!yes) throw std::runtime_error(message); }
bool close(double a,double b,double rel=1e-10)
{ return std::abs(a-b)<=rel*std::max(std::abs(a),std::abs(b))+1e-30; }
int main()
{
    const double C1=1.44,cm=.09,k=2,eps=4,shear2=25;
    const double nativeNut=cm*k*k/eps, ewtNut=.2;
    check(close(standardEpsilonProduction(C1,nativeNut*shear2,eps,k),C1*shear2*cm*k),
        "standard source must preserve the unblended outer limit");
    const double correct=standardEpsilonProduction(C1,ewtNut*shear2,eps,k);
    const double former=C1*shear2*cm*k;
    check(close(correct,14.4) && close(former,6.48),"actual viscosity must enter epsilon production");
    std::cout<<"Source example (not user case): former="<<former<<" corrected="<<correct<<'\n';
    const double Cl=.41*std::pow(cm,-.75), nu=1.5e-5;
    for (int n=0;n<=200;++n)
    {
        const double y=std::pow(10.,-7.+n*.035), Re=y*std::sqrt(k)/nu;
        const double inner=innerEpsilon(k,nu,y,Cl);
        const double nut=volumeNut(k,eps,nu,y,cm,cm,.41,200,20);
        check(std::isfinite(inner) && inner>0,"positive inner dissipation on BL distances");
        check(std::isfinite(nut) && nut>=0,"finite viscosity on BL distances");
        const double w=outerWeight(Re);
        if (w==1) check(close(nut,nativeNut),"exact outer viscosity");
        if (Re<.02) check(std::abs(inner/(2*nu*k/(y*y))-1)<.003,"resolved viscous epsilon limit");
    }
    for (int n=0;n<=160;++n)
    {
        const double yp=std::pow(10.,-5.+n*.05), y=1e-4;
        const double u=yp*nu/y*uPlus(yp);
        check(close(yPlus(u*y/nu),yp,1e-11),"wall-law inversion across viscous, buffer, log regions");
        const double g=wallProductionRate(yp,nu,y,.41);
        check(std::isfinite(g) && g>=0,"nonnegative wall k production coefficient");
        if (yp<.01) check(close(g,std::pow(u/y,2),1e-8),"viscous wall production limit");
        if (yp>100) check(close(g,std::pow(yp*nu/(.41*y*y),2),.001),"log wall production limit");
    }
    check(wallProductionRate(0,nu,1e-4,.41)==0,"stagnant wall production");
    std::cout<<"PASS EWT model kernels: "<<checks<<" checks; no native CFD/MPI claim\n";
}
