// SPDX-License-Identifier: GPL-3.0-or-later
#include "FGMCombustion.H"
#include <cstring>
namespace Foam
{
namespace {
dimensionSet units(const string& n)
{
    if(n=="T_K")return dimTemperature;
    if(n=="rho_kg_m3")return dimDensity;
    if(n=="cp_J_kg_K" || n=="cv_J_kg_K" || n=="R_J_kg_K")return dimEnergy/dimMass/dimTemperature;
    if(n=="mu_Pa_s")return dimDynamicViscosity;
    if(n=="lambda_W_m_K")return dimEnergy/dimTime/dimLength/dimTemperature;
    if(n.find("omega_")==0)return dimDensity/dimTime;
    if(n.find("h_")==0 || n=="hc_J_kg")return dimEnergy/dimMass;
    return dimless;
}
}
#define FGM_FIELD(n,d) IOobject(n,mesh.time().timeName(),mesh,IOobject::NO_READ,IOobject::AUTO_WRITE),mesh,dimensionedScalar(d,Zero)
FGMCombustion::FGMCombustion(const fvMesh& mesh,const volScalarField& z,const volScalarField& v,
 const volScalarField& C,const volScalarField& ha,const fileName& path)
:
 mesh_(mesh),z_(z),var_(v),C_(C),ha_(ha),table_(path),
 auditProgress_(false),lookupCache_(true),lookupCacheReport_(false),cacheValid_(false),
 g_(FGM_FIELD("g",dimless)),cNorm_(FGM_FIELD("cNorm",dimless)),eta_(FGM_FIELD("eta",dimless)),
 hResidual_(FGM_FIELD("FGM_hResidual",dimEnergy/dimMass)),cResidual_(FGM_FIELD("FGM_CResidual",dimless)),
 omegaCurrent_(FGM_FIELD("FGM_omegaCCurrent",dimDensity/dimTime)),
 omegaUsed_(FGM_FIELD("FGM_omegaCUsed",dimDensity/dimTime))
{
    if(mesh.foundObject<IOdictionary>("fgmProperties"))
    {
        const auto& options=mesh.lookupObject<IOdictionary>("fgmProperties");
        if(options.getOrDefault<bool>("projectProgress",false)
           || options.getOrDefault<word>("progressSourceMode","rawExplicit")!="rawExplicit")
            FatalErrorInFunction<<"Progress clipping/source limiting has been removed. "
                <<"Remove projectProgress/progressSourceMode or use false/rawExplicit."<<exit(FatalError);
        auditProgress_=options.getOrDefault<bool>("auditProgress",false);
        lookupCache_=options.getOrDefault<bool>("lookupCache",true);
        lookupCacheReport_=options.getOrDefault<bool>("lookupCacheReport",false);
    }
    values_.setSize(table_.names().size());
    forAll(values_,i)
    {
        const string& name=table_.names()[i];
        values_.set(i,new volScalarField
        (
            IOobject(word("fgm_"+name),mesh.time().timeName(),mesh,IOobject::NO_READ,
                name.find("Y_")==0 || name=="omega_C_kg_m3_s"?IOobject::AUTO_WRITE:IOobject::NO_WRITE),
            mesh,dimensionedScalar(units(name),Zero)
        ));
    }
    correct();
    Info<<"FGM physical C unchanged: lookup c=0 below Cu, c=1 above Cb; "
        <<"S_C=0 at c endpoints; raw interior source"<<nl;
}
#undef FGM_FIELD
void FGMCombustion::correct()
{
    label clipped=0, evaluated=0, reused=0;
    label nPoints=z_.size();
    forAll(z_.boundaryField(),p) nPoints+=z_.boundaryField()[p].size();
    if(lookupCache_ && label(cacheClipped_.size())!=nPoints)
    {
        cacheKey_.assign(4*size_t(nPoints),0);
        cacheClipped_.assign(nPoints,0);
        cacheValid_=false;
    }
    // The key is per point index. A moving/topology-changing mesh may keep the
    // point count but renumber or remap points, so the cache is then void.
    if(lookupCache_ && (mesh_.changing() || mesh_.topoChanging() || mesh_.moving()))cacheValid_=false;
    columns_.resize(table_.nFields());
    scalar* cols=columns_.data();
    const label iOmega=table_.omegaCField();
    label point=0;
    auto evaluate=[&](label cell,label patch)
    {
        auto at=[&](const volScalarField& f)->scalar
        {return patch<0?f[cell]:f.boundaryField()[patch][cell];};
        auto put=[&](volScalarField& f,scalar x)
        {if(patch<0)f.primitiveFieldRef()[cell]=x;else f.boundaryFieldRef()[patch][cell]=x;};
        const scalar in[4]={at(z_),at(var_),at(C_),at(ha_)};
        const label pt=point++;
        if(lookupCache_)
        {
            uint64_t* key=cacheKey_.data()+4*size_t(pt);
            uint64_t bits[4];
            std::memcpy(bits,in,sizeof(bits));
            if(cacheValid_ && bits[0]==key[0] && bits[1]==key[1] && bits[2]==key[2] && bits[3]==key[3])
            {
                if(cacheClipped_[pt])++clipped;
                ++reused;
                return;
            }
            std::memcpy(key,bits,sizeof(bits));
        }
        ++evaluated;
        FGMTable::Stencil s;
        auto q=table_.coordinates(in[0],in[1],in[2],in[3],s);
        if(q.clipped)++clipped;
        if(lookupCache_)cacheClipped_[pt]=q.clipped;
        put(g_,q.g);put(cNorm_,q.c);put(eta_,q.eta);put(hResidual_,q.hResidual);put(cResidual_,q.cResidual);
        // One stencil, all columns (bit-identical to per-column lookup at q).
        table_.interpolateAll(s,cols);
        forAll(values_,i)put(values_[i],cols[i]);
        put(omegaCurrent_,table_.progressSource(q,cols[iOmega]));
    };
    forAll(z_,i)evaluate(i,-1);
    forAll(z_.boundaryField(),p)forAll(z_.boundaryField()[p],i)evaluate(i,p);
    cacheValid_=lookupCache_;
    if(lookupCacheReport_)
    {
        reduce(evaluated,sumOp<label>()); reduce(reused,sumOp<label>());
        Info<<"FGM lookup cache: evaluated "<<evaluated<<", reused "<<reused<<nl;
    }
    reduce(clipped,sumOp<label>());
    if(clipped)Info<<"FGM bounded queries (cells + boundary faces): "<<clipped
        <<", max |h residual|="<<gMax(mag(hResidual_.primitiveField()))
        <<", max |C residual|="<<gMax(mag(cResidual_.primitiveField()))<<nl;
}
const volScalarField& FGMCombustion::captureProgressSource()
{
    // Copy both internal values and matching patch values without changing
    // patch types or evaluating coupled boundaries a second time.
    omegaUsed_.primitiveFieldRef() = omegaCurrent_.primitiveField();
    omegaUsed_.boundaryFieldRef() == omegaCurrent_.boundaryField();
    return omegaUsed_;
}
void FGMCombustion::reportProgress(const fvScalarMatrix& physical,const fvScalarMatrix& relaxed) const
{
    if(!auditProgress_)return;
    const scalarField pr(physical.residual()),rr(relaxed.residual());
    const scalarField& used=omegaUsed_.primitiveField();
    Info<<"FGM C audit: min="<<gMin(C_.primitiveField())<<", max="<<gMax(C_.primitiveField())
        <<", chemistry [kg/s]="<<gSum(used*mesh_.V())
        <<", physical residual sum [kg/s]="<<gSum(pr)
        <<", physical residual L1 [kg/s]="<<gSum(mag(pr))
        <<", relaxed residual L1 [kg/s]="<<gSum(mag(rr))<<nl;
}
}
