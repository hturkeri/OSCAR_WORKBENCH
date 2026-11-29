// Standalone closure verification; no OpenFOAM runtime needed.
#include "../src/fgmEnhancedWallTreatment/ewtLaws.H"
#include <cassert>
#include <iostream>
int main()
{
    using namespace Foam::fgmEWT;
    assert(uPlus(0)==0 && yPlus(0)==0 && tPlus(0,.7)==0);
    assert(std::abs(uPlus(1e-3)/1e-3-1)<1e-10);
    assert(std::abs(uPlus(1e4)/(std::log(9.8e4)/.41)-1)<1e-6);
    double last=0;
    for(int i=0;i<=500;++i)
    {
        const double y=std::pow(10.,-4+8.*i/500);
        const double u=uPlus(y);
        assert(u>last); last=u;
        assert(std::abs(yPlus(y*u)/y-1)<1e-12);
        for(double pr: {.01,.1,.7,1.,7.,100.})
        {
            const double tp=tPlus(y,pr);
            assert(std::isfinite(tp) && tp>0);
        }
    }
    for(double pr:{.1,.7,7.})
        assert(std::abs(tPlus(1e-4,pr)/(pr*1e-4)-1)<1e-9);
    assert(outerWeight(0)<1e-12 && outerWeight(400)>1-1e-12);
    assert(std::abs(outerWeight(200)-.5)<1e-12);
    assert(std::abs(outerWeight(220)-.99)<1e-12);
    std::cout<<"PASS: viscous/log limits, inversion, positivity, two-layer blend\n";
}
