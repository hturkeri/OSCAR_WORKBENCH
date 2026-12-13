// SPDX-License-Identifier: GPL-3.0-or-later
// İP11 eşdeğerlik testi: FGMTable tek-sütun API'sinin çıktısını (lookup, coordinates,
// progressSource, enthalpyAtTemperature) bit desenleriyle (hex) yazar. Eski ve yeni
// kütüphaneyle ayrı derlenip çıktılar karşılaştırılır. FGM_STENCIL tanımlıysa (yeni API)
// stencil/interpolate/interpolateAll yolunun lookup ile bit-bit aynı olduğu da denetlenir.
// FGM_SLOTS tanımlıysa sütun yeniden sıralamasının (setLeadingColumns/interpolateSlots) hiçbir
// biti değiştirmediği de denetlenir.
// Kullanım: fgmLookupEquiv <tablo> <çıktı> [rastgeleSayısı=20000] [tohum=12345]
#include "FGMTable.H"
#include <cstdio>
#include <cstring>
#include <cstdint>
#include <random>
#include <vector>
using namespace Foam;
static uint64_t bits(double x){uint64_t b;std::memcpy(&b,&x,8);return b;}
int main(int argc,char* argv[])
{
    if(argc<3){std::fprintf(stderr,"usage: %s table out [n] [seed]\n",argv[0]);return 2;}
    FGMTable tab{fileName(argv[1])};
    FILE* out=std::fopen(argv[2],"w");
    const long nRand=argc>3?std::atol(argv[3]):20000;
    const unsigned seed=argc>4?std::atoi(argv[4]):12345u;
    const label nF=tab.names().size();
    // Axis nodes are not exposed; recover them via contains() is impossible, so sample
    // boundary-like points on a fine lattice that includes the table bounds exactly.
    std::vector<std::array<double,4>> pts;
    const double zs[]={0,1e-300,1e-12,0.03882080979921156,0.0531232134094474,0.05,0.1,0.1177826847449037,0.2,0.3,0.5,0.6000000000000001,0.9,1-1e-15,1,-0.1,1.1};
    const double gs[]={0,1e-14,0.01,0.05,0.1,0.25,0.5,0.9,1,-0.2,1.3};
    const double cs[]={0,-5e-9,1e-12,0.05,0.5,0.6000000000000001,0.6,0.95,0.9500000000000001,1-1e-12,1,1+5e-9};
    const double es[]={-1,-1.5,-0.5,-1e-14,0,1e-14,0.25,0.5,1,1.5};
    for(double z:zs)for(double g:gs)for(double c:cs)for(double e:es)pts.push_back({z,g,c,e});
    std::mt19937_64 rng(seed);
    std::uniform_real_distribution<double> U(0,1);
    for(long i=0;i<nRand;++i)pts.push_back({U(rng)*1.2-0.1,U(rng)*1.2-0.1,U(rng),U(rng)*2.4-1.2});
    long mism=0;
    for(const auto& p:pts)
    {
        std::fprintf(out,"L");
        for(label f=0;f<nF;++f)std::fprintf(out," %016llx",(unsigned long long)bits(tab.lookup(f,p[0],p[1],p[2],p[3])));
        std::fprintf(out,"\n");
#ifdef FGM_STENCIL
        FGMTable::Stencil s; tab.stencil(p[0],p[1],p[2],p[3],s);
        std::vector<double> all(nF); tab.interpolateAll(s,all.data());
        for(label f=0;f<nF;++f)
        {
            const double r=tab.lookup(f,p[0],p[1],p[2],p[3]);
            if(bits(r)!=bits(all[f]) || bits(r)!=bits(tab.interpolate(s,f)))++mism;
        }
#endif
    }
    // coordinates()/progressSource()/enthalpyAtTemperature on transported-state samples
    const label iCu=tab.field("C_u"),iCb=tab.field("C_b"),iHmin=tab.field("h_min_J_kg"),iHmax=tab.field("h_max_J_kg");
    const label iT=tab.field("T_K");
    long nCoord=0;
    for(long i=0;i<nRand;++i)
    {
        double z=U(rng)*1.1-0.05; double zc=std::min(std::max(z,0.0),1.0);
        double var=(U(rng)*1.2-0.1)*zc*(1-zc);
        if(i%17==0)var=0; if(i%19==0)z=(i%2)?0:1;
        zc=std::min(std::max(z,0.0),1.0);
        double vmax=zc*(1-zc), g=vmax>1e-14?std::min(std::max(var,0.0),vmax)/vmax:0;
        double cu=tab.lookup(iCu,zc,g,0,0),cb=tab.lookup(iCb,zc,g,0,0);
        double C=cu+(U(rng)*1.2-0.1)*(cb-cu); if(i%23==0)C=cu; if(i%29==0)C=cb;
        double cn=cb>cu?std::min(std::max((C-cu)/(cb-cu),0.0),1.0):0;
        double hmin=tab.lookup(iHmin,zc,g,cn,0),hmax=tab.lookup(iHmax,zc,g,cn,0);
        double h=hmin+(U(rng)*1.2-0.1)*(hmax-hmin);
        auto q=tab.coordinates(z,var,C,h);
        std::fprintf(out,"C %016llx %016llx %016llx %016llx %016llx %016llx %d %016llx",
            (unsigned long long)bits(q.z),(unsigned long long)bits(q.g),(unsigned long long)bits(q.c),
            (unsigned long long)bits(q.eta),(unsigned long long)bits(q.hResidual),(unsigned long long)bits(q.cResidual),
            int(q.clipped),(unsigned long long)bits(tab.progressSource(q)));
        // temperature inversion inside the table range at this composition
        double tlo=tab.lookup(iT,q.z,q.g,q.c,-1),thi=tab.lookup(iT,q.z,q.g,q.c,1);
        double T=tlo+U(rng)*(thi-tlo);
        std::fprintf(out," %016llx\n",(unsigned long long)bits(tab.enthalpyAtTemperature(z,var,C,T)));
#ifdef FGM_STENCIL
        FGMTable::Stencil s; auto q2=tab.coordinates(z,var,C,h,s);
        std::vector<double> all(nF); tab.interpolateAll(s,all.data());
        if(bits(q2.hResidual)!=bits(q.hResidual) || bits(q2.eta)!=bits(q.eta))++mism;
        for(label f=0;f<nF;++f)
            if(bits(all[f])!=bits(tab.lookup(f,q.z,q.g,q.c,q.eta)))++mism;
        if(bits(tab.progressSource(q2,all[tab.omegaCField()]))!=bits(tab.progressSource(q)))++mism;
#endif
        ++nCoord;
    }
    std::fclose(out);
#ifdef FGM_SLOTS
    // Column reordering (FGMCombustion moves the per-iteration columns to the
    // front of each packed row) must not change a single bit: lookup() of every
    // column and interpolateSlots() of the active/deferred ranges are compared
    // with the values read before the reorder.
    long slotMism=0;
    {
        std::vector<std::vector<double>> before(pts.size(),std::vector<double>(nF));
        for(size_t i=0;i<pts.size();++i)
            for(label f=0;f<nF;++f)before[i][f]=tab.lookup(f,pts[i][0],pts[i][1],pts[i][2],pts[i][3]);
        DynamicList<label> lead;
        for(label f=nF-1;f>=0;--f) if(tab.names()[f].find("Y_")!=0) lead.append(f);
        tab.setLeadingColumns(lead);
        const label nA=lead.size();
        std::vector<double> buf(nF);
        for(size_t i=0;i<pts.size();++i)
        {
            const auto& p=pts[i];
            for(label f=0;f<nF;++f)
                if(bits(tab.lookup(f,p[0],p[1],p[2],p[3]))!=bits(before[i][f]))++slotMism;
            FGMTable::Stencil s; tab.stencil(p[0],p[1],p[2],p[3],s);
            tab.interpolateSlots(s,0,nA,buf.data());
            tab.interpolateSlots(s,nA,nF-nA,buf.data()+nA);
            for(label k=0;k<nF;++k)
                if(bits(buf[k])!=bits(before[i][tab.fieldAtSlot(k)]))++slotMism;
            std::vector<double> all(nF); tab.interpolateAll(s,all.data());
            for(label f=0;f<nF;++f) if(bits(all[f])!=bits(before[i][f]))++slotMism;
        }
    }
    mism+=slotMism;
#endif
    Info<<"points "<<label(pts.size())<<" x "<<nF<<" columns, coordinate samples "<<label(nCoord)
#ifdef FGM_STENCIL
        <<", stencil-path mismatches "<<label(mism)
#endif
#ifdef FGM_SLOTS
        <<" (column-reorder mismatches "<<label(slotMism)<<")"
#endif
        <<nl;
    return mism?1:0;
}
