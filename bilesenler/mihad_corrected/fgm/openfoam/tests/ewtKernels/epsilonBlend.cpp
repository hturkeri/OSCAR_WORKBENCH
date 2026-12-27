// SPDX-License-Identifier: GPL-3.0-or-later
// Production row algebra and EWT laws; no OpenFOAM or CFD run is claimed.
#include "../../src/fgmEnhancedWallTreatment/ewtEpsilonBlend.H"
#include "../../src/fgmEnhancedWallTreatment/ewtLaws.H"
#include <array>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <random>

using Vec = std::array<double,4>;
using Mat = std::array<Vec,4>;
using namespace Foam::fgmEWT;
int checks=0;
void require(bool b, const char* name)
{ if (!b) throw std::runtime_error(name); ++checks; }
Vec solve(Mat A, Vec b)
{
    for (int i=0;i<4;++i)
    {
        for (int j=i+1;j<4;++j)
        {
            const double f=A[j][i]/A[i][i];
            for(int k=i;k<4;++k) A[j][k]-=f*A[i][k];
            b[j]-=f*b[i];
        }
    }
    Vec x{};
    for(int i=3;i>=0;--i)
    {
        x[i]=b[i];
        for(int j=i+1;j<4;++j) x[i]-=A[i][j]*x[j];
        x[i]/=A[i][i];
    }
    return x;
}
double residual(const Mat& A,const Vec& b,const Vec& x,int i)
{
    double r=-b[i];
    for(int j=0;j<4;++j) r+=A[i][j]*x[j];
    return r;
}
void blend(Mat& A,Vec& b,const Vec& w,const Vec& t)
{
    for(int i=0;i<4;++i)
    {
        require(validEpsilonRow(w[i],t[i],A[i][i]),"valid row");
        blendEpsilonRow(A[i][i],b[i],A[i][i],w[i],t[i]);
        for(int j=0;j<4;++j)
            if(j!=i) scaleEpsilonCoefficient(A[i][j],w[i]);
    }
}
int main()
{
    const Mat A{{{{2,-1,0,0}},{{-1,3,-1,0}},{{0,-1,3,-1}},{{0,0,-1,2}}}};
    const Vec b{{1,1,1,1}},target{{100,200,30,40}};
    const Vec w{{0,0,1,1}};
    Vec old=solve(A,b);
    for(int i=0;i<4;++i) old[i]=w[i]*old[i]+(1-w[i])*target[i];
    require(std::abs(residual(A,b,old,2)+199)<1e-12,"post-blend leaves outer residual");
    Mat B=A; Vec c=b;
    blend(B,c,w,target); const Vec corrected=solve(B,c);
    require(std::abs(corrected[0]-100)<1e-12,"inner closure 0");
    require(std::abs(corrected[1]-200)<1e-12,"inner closure 1");
    require(std::abs(corrected[2]-80.6)<1e-12,"outer sees inner implicit value");
    require(std::abs(corrected[3]-40.8)<1e-12,"outer neighbour responds");
    require(std::abs(residual(A,b,corrected,2))<1e-12,"outer residual satisfied");
    std::cout<<"Old post-blend outer residual = "<<residual(A,b,old,2)
             <<"; new = "<<residual(A,b,corrected,2)<<'\n';

    // Physical-boundary diagonal: do not omit its contribution in D.
    double d=2,s=1,bi=3,bc=9;
    blendEpsilonRow(d,s,5.,0.,7.);
    scaleEpsilonCoefficient(bi,0.); scaleEpsilonCoefficient(bc,0.);
    require(d+bi==5 && s+bc==35,"full boundary diagonal gives exact target");

    // Two processor sides use local weights, never one interpolated face weight.
    double upper=-2,lower=-2;
    scaleEpsilonCoefficient(upper,0.25); scaleEpsilonCoefficient(lower,0.75);
    require(upper==-.5 && lower==-1.5,"asymmetric interface row scaling");
    // A partition represented as boundary coefficients must match an internal face.
    double patch01=2,patch10=2;
    scaleEpsilonCoefficient(patch01,.25); scaleEpsilonCoefficient(patch10,.75);
    require(patch01==-upper && patch10==-lower,"partition algebra matches serial");

    B=A; c=b; blend(B,c,Vec{{1,1,1,1}},target);
    require(B==A && c==b,"exact all-outer limit");
    B=A; c=b; blend(B,c,Vec{{0,0,0,0}},target);
    require(solve(B,c)==target,"exact all-inner limit");

    // Equation relaxation must include the inner closure too.
    double innerD=2,innerB=1;
    blendEpsilonRow(innerD,innerB,2.,0.,100.);
    const double oldD=innerD; innerD/=.2;
    innerB+=(innerD-oldD)*10.;
    require(innerB/innerD==28.,"inner row respects equation relaxation");

    std::mt19937 rng(1729); std::uniform_real_distribution<double> unit(0,1);
    for(int trial=0;trial<100;++trial)
    {
        Vec weights{},targets{};
        for(int i=0;i<4;++i){weights[i]=unit(rng); targets[i]=std::pow(10.,8*unit(rng)-2);}
        B=A;c=b;blend(B,c,weights,targets);const Vec x=solve(B,c);
        for(int i=0;i<4;++i)
        {
            const double r=weights[i]*residual(A,b,x,i)
                +(1-weights[i])*A[i][i]*(x[i]-targets[i]);
            require(std::abs(r)<1e-8*(1+std::abs(c[i])),"weighted residual");
            require(x[i]>0 && std::isfinite(x[i]),"positive diffusion-reaction solution");
        }
    }
    const double nan=std::numeric_limits<double>::quiet_NaN();
    require(!validEpsilonRow(nan,1.,1.),"reject NaN weight");
    require(!validEpsilonRow(-.1,1.,1.),"reject negative weight");
    require(!validEpsilonRow(1.1,1.,1.),"reject large weight");
    require(!validEpsilonRow(.5,-1.,1.),"reject invalid target");
    require(!validEpsilonRow(.5,1.,0.),"reject zero diagonal");
    require(!validEpsilonRow(.5,1.,-1.),"reject negative diagonal");
    require(!validEpsilonRow(.5,1.,nan),"reject NaN diagonal");

    // Existing closure's low-Re asymptote: epsilon ~ 2 nu k/y^2.
    const double y=1e-4,k=10,nu=1e4,Cl=.41*std::pow(.09,-.75);
    const double Rey=y*std::sqrt(k)/nu;
    const double inner=std::pow(k,1.5)/length(y,Rey,Cl,2*Cl);
    require(std::abs(inner/(2*nu*k/(y*y))-1)<1e-7,"low-Re asymptote");
    std::cout<<"Illustrative low-density/large-nu inner epsilon = "<<inner
             <<" (not a measured user cell)\n";
    std::cout<<"PASS EWT equation algebra: "<<checks<<" checks; not native OpenFOAM/CFD/MPI\n";
}
