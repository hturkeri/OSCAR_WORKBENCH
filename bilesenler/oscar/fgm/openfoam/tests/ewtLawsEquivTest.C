// IP10: equivalence + speed test of the optimised fgmEWT closures against the
// pre-IP10 reference (ewtLawsReference.H). Standalone, no OpenFOAM runtime:
//   g++ -O3 -std=c++14 ewtLawsEquivTest.C -o ewtLawsEquivTest && ./ewtLawsEquivTest
// (MinGW: x86_64-w64-mingw32-g++ -O3 -std=c++14 -static ...). Exit code 0 = pass (<=1e-10).
#include "ewtLawsReference.H"
#include "../src/fgmEnhancedWallTreatment/ewtLaws.H"
#include <chrono>
#include <cstdio>
#include <vector>
#include <cmath>
#include <random>
using namespace Foam;
static double rel(double a, double b)
{ if (a==b) return 0; return std::abs(a-b)/std::max(std::abs(a),std::abs(b)); }

int main()
{
    const double kappas[]={0.38,0.40,0.41,0.4187,0.42,0.45};
    const double Es[]={5.0,9.0,9.793,9.8,12.0};
    // y+ bolgeleri: <1, 1-5, 5-30 (gecis), 30-300, >300
    const double edges[]={0,1,5,30,300,1e300};
    double maxY[5]={0}, maxYall=0; long nY[5]={0}; double worstRe=0,worstK=0,worstE=0;
    const int N=200000;               // log olcekte Re 1e-3..1e7
    long total=0, nonfinite=0, nExact=0; double maxNewton=0;
    for (double k: kappas) for (double E: Es)
    for (int i=0;i<=N;++i)
    {
        const double Re=std::pow(10.0,-3+10.0*i/N);
        const double a=fgmEWTref::yPlus(Re,k,E), b=fgmEWT::yPlus(Re,k,E);
        if (!std::isfinite(b)) ++nonfinite;
        const double r=rel(a,b); ++total; if (a==b) ++nExact;
        { const double rn=rel(a,fgmEWT::detail::yPlusNewton(Re,k,E)); if (rn>maxNewton) maxNewton=rn; }
        int z=0; while (!(a>=edges[z] && a<edges[z+1])) ++z;
        ++nY[z]; if (r>maxY[z]) maxY[z]=r;
        if (r>maxYall) {maxYall=r; worstRe=Re; worstK=k; worstE=E;}
    }
    // ek: uc noktalar
    const double extra[]={1e-300,1e-200,1e-30,1e-10,1e-5,1e8,1e10,1e12,1e15};
    double maxExtra=0;
    for (double Re: extra) for (double k: kappas) for (double E: Es)
    { const double yo=fgmEWTref::yPlus(Re,k,E), yn=fgmEWT::yPlus(Re,k,E); const double r=rel(yo,yn);
      if(!std::isfinite(yn)) ++nonfinite;
      if (Re>=1e-20 && r>maxExtra) maxExtra=r;
      if (k==0.41 && E==9.8) { double d; const double ro=fgmEWT::detail::reY(yo,k,E,d), rn=fgmEWT::detail::reY(yn,k,E,d);
        std::printf("  uc Re=%-8g eski y+=%.6e yeni y+=%.6e fark=%.2e | Re_y(y+)/Re-1: eski %.1e yeni %.1e\n",Re,yo,yn,r,ro/Re-1,rn/Re-1); } }
    std::printf("yPlus: %ld nokta (Re 1e-3..1e7, %d kappa x %d E), sonlu olmayan=%ld, bit duzeyinde ayni=%ld (%.6f%%)\n", total, 6, 5, nonfinite, nExact, 100.0*nExact/total);
    std::printf("  yalniz Newton koku (replay oncesi) ile eski arasi max goreli fark=%.3e\n", maxNewton);
    const char* zn[]={"y+<1","1-5","5-30 (gecis)","30-300",">300"};
    for (int z=0;z<5;++z) std::printf("  %-14s n=%8ld  max goreli fark=%.3e\n", zn[z], nY[z], maxY[z]);
    std::printf("  tum: max=%.3e (Re=%.6g kappa=%g E=%g); uc Re (1e-20..1e15): max=%.3e\n", maxYall, worstRe, worstK, worstE, maxExtra);

    // rastgele (sabit tohum): Re log-duzgun 1e-6..1e9, kappa U(0.35,0.5), E U(4,15)
    long nRand=0, nRandExact=0; double maxRand=0;
    {
        std::mt19937_64 g(20261122);
        std::uniform_real_distribution<double> uRe(-6,9), uk(0.35,0.5), uE(4,15);
        for (int i=0;i<2000000;++i)
        {
            const double Re=std::pow(10.0,uRe(g)), k=uk(g), E=uE(g);
            const double a=fgmEWTref::yPlus(Re,k,E), b=fgmEWT::yPlus(Re,k,E);
            ++nRand; if (a==b) ++nRandExact; const double r=rel(a,b); if (r>maxRand) maxRand=r;
        }
    }
    std::printf("yPlus rastgele: %ld nokta, bit duzeyinde ayni=%ld, max goreli fark=%.3e\n", nRand, nRandExact, maxRand);

    // uPlus / tPlus
    const double Prs[]={0.01,0.1,0.7,0.71,1.0,7.0,100.0}, Prts[]={0.7,0.85,0.9,1.0};
    double maxU=0, maxT=0, maxTtr=0; long nU=0, nT=0;
    const int M=100000;
    for (double k: kappas) for (double E: Es)
    for (int i=0;i<=M;++i)
    {
        const double y=std::pow(10.0,-5+11.0*i/M);
        const double r=rel(fgmEWTref::uPlus(y,k,E),fgmEWT::uPlus(y,k,E)); ++nU; if(r>maxU) maxU=r;
        if ((k==0.41 && E==9.8) || (i%7==0))
        for (double Pr: Prs) for (double Prt: Prts)
        {
            const double rt=rel(fgmEWTref::tPlus(y,Pr,Prt,k,E),fgmEWT::tPlus(y,Pr,Prt,k,E)); ++nT;
            if(rt>maxT) maxT=rt;
            if (y>=5 && y<=30 && rt>maxTtr) maxTtr=rt;
        }
    }
    std::printf("uPlus: %ld nokta (y+ 1e-5..1e6) max goreli fark=%.3e\n", nU, maxU);
    std::printf("tPlus: %ld nokta (Pr 0.01..100, Prt 0.7..1) max goreli fark=%.3e (y+ 5-30: %.3e)\n", nT, maxT, maxTtr);

    // monotonluk (Newton'un tek kok varsayimi): Re_y(y+) kesin artan mi
    long nonmono=0; double prev=0;
    for (double k: kappas) for (double E: Es) { prev=0;
    for (int i=0;i<=400000;++i){ const double y=std::pow(10.0,-4+9.0*i/400000); double d; const double f=fgmEWT::detail::reY(y,k,E,d); if(!(f>prev) || !(d>0)) ++nonmono; prev=f; } }
    std::printf("Re_y(y+) monotonluk ihlali (y+ 1e-4..1e5, 30 kappa/E cifti, 4e5 nokta): %ld\n", nonmono);

    // y+ = yPlus(y u(y)) geri donus (mevcut ewtLawsTest olcutu 1e-12)
    double maxRT=0;
    for (int i=0;i<=20000;++i){ const double y=std::pow(10.0,-4+8.0*i/20000); const double u=fgmEWT::uPlus(y); const double r=std::abs(fgmEWT::yPlus(y*u)/y-1); if(r>maxRT) maxRT=r; }
    std::printf("geri donus |yPlus(y u)/y-1| max=%.3e\n", maxRT);

    // mikro hiz
    std::vector<double> Re(1<<16); for (size_t i=0;i<Re.size();++i) Re[i]=std::pow(10.0,-1+6.0*((i*2654435761u)%Re.size())/Re.size());
    volatile double sink=0;
    auto bench=[&](auto fn){ auto t0=std::chrono::steady_clock::now(); double s=0; for(int r=0;r<5;++r) for(double x: Re) s+=fn(x); sink=s; return std::chrono::duration<double,std::nano>(std::chrono::steady_clock::now()-t0).count()/(5.0*Re.size()); };
    const double to=bench([](double x){return fgmEWTref::yPlus(x,0.41,9.8);});
    const double tn=bench([](double x){return fgmEWT::yPlus(x,0.41,9.8);});
    const double tto=bench([](double x){return fgmEWTref::tPlus(std::sqrt(x),0.7,0.85,0.41,9.8);});
    const double ttn=bench([](double x){return fgmEWT::tPlus(std::sqrt(x),0.7,0.85,0.41,9.8);});
    std::printf("mikro hiz (Re 0.1..1e5): yPlus eski %.1f ns, yeni %.1f ns (x%.1f); tPlus eski %.1f ns, yeni %.1f ns\n", to, tn, to/tn, tto, ttn);
    const double tnw=bench([](double x){return fgmEWT::detail::yPlusNewton(x,0.41,9.8);});
    std::printf("  (yalniz Newton: %.1f ns)\n", tnw);
    const bool ok = maxRand<=1e-10 && maxYall<=1e-10 && maxExtra<=1e-10 && maxU<=1e-10 && maxT<=1e-10 && nonfinite==0 && nonmono==0 && maxRT<1e-12;
    std::printf(ok? "SONUC: GECTI (<=1e-10)\n" : "SONUC: KALDI\n");
    return ok?0:1;
}
