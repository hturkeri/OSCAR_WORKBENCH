// SPDX-License-Identifier: GPL-3.0-or-later
#include "FGMCombustion.H"
#include <cstring>
#include "OStringStream.H"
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
 auditProgress_(false),deferSpecies_(true),nActive_(table_.nFields()),deferredDirty_(false),
 lookupCache_(true),lookupCacheReport_(false),cacheValid_(false),
 g_(FGM_FIELD("g",dimless)),cNorm_(FGM_FIELD("cNorm",dimless)),eta_(FGM_FIELD("eta",dimless)),
 hResidual_(FGM_FIELD("FGM_hResidual",dimEnergy/dimMass)),cResidual_(FGM_FIELD("FGM_CResidual",dimless)),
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
        deferSpecies_=options.getOrDefault<bool>("deferSpecies",true);
    }
    values_.setSize(table_.names().size());
    forAll(values_,i)
    {
        const string& name=table_.names()[i];
        values_.set(i,new columnField
        (
            IOobject(word("fgm_"+name),mesh.time().timeName(),mesh,IOobject::NO_READ,
                name.find("Y_")==0 || name=="omega_C_kg_m3_s"?IOobject::AUTO_WRITE:IOobject::NO_WRITE),
            mesh,dimensionedScalar(units(name),Zero),*this
        ));
    }
    // Columns read by the transport equations, thermo and diagnostics are
    // interpolated every iteration. Species mass fractions are only written
    // (and read by function objects or a spray carrier, which declare them),
    // so they are deferred to write time unless deferSpecies is false.
    DynamicList<label> active;
    List<string> species;
    forAll(values_,i)
    {
        const string& name=table_.names()[i];
        if(deferSpecies_ && name.find("Y_")==0) species.append(name); else active.append(i);
    }
    if(species.size())
    {
        // Function objects read registry fields directly, not through
        // property(). If any of them names a species field (or a pattern that
        // can match one), all species stay per-iteration.
        OStringStream os;
        os<<mesh.time().controlDict().subOrEmptyDict("functions");
        const std::string text=os.str();
        if(text.find("fgm_Y")!=std::string::npos || text.find("fgm_.")!=std::string::npos
         || text.find("\"fgm_\"")!=std::string::npos)
        {
            for(const string& name:species) active.append(table_.field(name));
            Info<<"FGM lookup: species fields are named in controlDict functions; "
                <<"all "<<species.size()<<" species stay per-iteration"<<nl;
        }
    }
    setActive(active);
    correct();
    if(nActive_<table_.nFields())
        Info<<"FGM lookup: "<<nActive_<<" of "<<table_.nFields()<<" table columns interpolated every iteration; "
            <<table_.nFields()-nActive_<<" deferred to write time (fgmProperties deferSpecies false: all)"<<nl;
    Info<<"FGM physical C unchanged: lookup c=0 below Cu, c=1 above Cb; "
        <<"S_C=0 at c endpoints; raw interior source"<<nl;
}
#undef FGM_FIELD
FGMCombustion::columnField::columnField
(const IOobject& io,const fvMesh& mesh,const dimensionedScalar& value,const FGMCombustion& owner)
: volScalarField(io,mesh,value),owner_(owner)
{}
bool FGMCombustion::columnField::writeObject(IOstreamOption streamOpt,const bool valid) const
{
    owner_.refreshDeferred();
    return volScalarField::writeObject(streamOpt,valid);
}
void FGMCombustion::setActive(const labelList& fields)
{
    table_.setLeadingColumns(fields);
    nActive_=0;
    boolList seen(table_.nFields(),false);
    for(const label f:fields) if(!seen[f]) { seen[f]=true; ++nActive_; }
    activeField_.setSize(nActive_);
    forAll(activeField_,k) activeField_[k]=table_.fieldAtSlot(k);
    if(table_.slot(table_.omegaCField())>=nActive_)
        FatalErrorInFunction<<"omega_C must be an active column"<<exit(FatalError);
}
label FGMCombustion::nPoints() const
{
    label n=z_.size();
    forAll(z_.boundaryField(),p) n+=z_.boundaryField()[p].size();
    return n;
}
void FGMCombustion::require(const string& name)
{
    require(List<string>(1,name));
}
void FGMCombustion::require(const UList<string>& names)
{
    labelList lead(activeField_);
    label added=0;
    for(const string& name:names)
    {
        const label f=table_.field(name);
        if(table_.slot(f)<nActive_ || lead.found(f)) continue;
        lead.append(f); ++added;
    }
    if(!added) return;
    // Every column is current before the slot order changes; the new active
    // columns then stay current through correct().
    refreshDeferred();
    setActive(lead);
    Info<<"FGM lookup: "<<added<<" more columns interpolated every iteration ("<<nActive_
        <<" of "<<table_.nFields()<<")"<<nl;
}
const volScalarField& FGMCombustion::property(const string& name) const
{
    const label f=table_.field(name);
    if(table_.slot(f)>=nActive_) refreshDeferred();
    return values_[f];
}
void FGMCombustion::refreshDeferred() const
{
    if(!deferredDirty_) return;
    const label nDeferred=table_.nFields()-nActive_;
    const label n=nPoints();
    if(label(pointDirty_.size())!=n || label(cacheKey_.size())!=4*n)
        FatalErrorInFunction<<"Mesh changed after the last FGM correct(); deferred columns cannot be refreshed"
            <<exit(FatalError);
    std::vector<scalar> buf(nDeferred);
    label point=0;
    auto refresh=[&](label cell,label patch)
    {
        const label pt=point++;
        if(!pointDirty_[pt]) return;
        // The inputs this point's active columns were computed from
        scalar in[4];
        std::memcpy(in,cacheKey_.data()+4*size_t(pt),sizeof(in));
        FGMTable::Stencil s;
        table_.coordinates(in[0],in[1],in[2],in[3],s);
        table_.interpolateSlots(s,nActive_,nDeferred,buf.data());
        for(label k=0;k<nDeferred;++k)
        {
            volScalarField& f=values_[table_.fieldAtSlot(nActive_+k)];
            if(patch<0) f.primitiveFieldRef()[cell]=buf[k]; else f.boundaryFieldRef()[patch][cell]=buf[k];
        }
        pointDirty_[pt]=0;
    };
    forAll(z_,i)refresh(i,-1);
    forAll(z_.boundaryField(),p)forAll(z_.boundaryField()[p],i)refresh(i,p);
    deferredDirty_=false;
}
void FGMCombustion::correct()
{
    label clipped=0, evaluated=0, reused=0;
    const label nPoints=this->nPoints();
    const bool deferring=nActive_<table_.nFields();
    // Inputs are recorded when the cache needs them or deferred columns will
    // be computed from them later.
    const bool keyed=lookupCache_ || deferring;
    if(keyed && label(cacheClipped_.size())!=nPoints)
    {
        cacheKey_.assign(4*size_t(nPoints),0);
        cacheClipped_.assign(nPoints,0);
        cacheValid_=false;
    }
    if(deferring && label(pointDirty_.size())!=nPoints) pointDirty_.assign(nPoints,0);
    // The key is per point index. A moving/topology-changing mesh may keep the
    // point count but renumber or remap points, so the cache is then void.
    if(lookupCache_ && (mesh_.changing() || mesh_.topoChanging() || mesh_.moving()))cacheValid_=false;
    columns_.resize(nActive_);
    scalar* cols=columns_.data();
    const label omegaSlot=table_.slot(table_.omegaCField());
    label point=0;
    auto evaluate=[&](label cell,label patch)
    {
        auto at=[&](const volScalarField& f)->scalar
        {return patch<0?f[cell]:f.boundaryField()[patch][cell];};
        auto put=[&](volScalarField& f,scalar x)
        {if(patch<0)f.primitiveFieldRef()[cell]=x;else f.boundaryFieldRef()[patch][cell]=x;};
        const scalar in[4]={at(z_),at(var_),at(C_),at(ha_)};
        const label pt=point++;
        if(keyed)
        {
            uint64_t* key=cacheKey_.data()+4*size_t(pt);
            uint64_t bits[4];
            std::memcpy(bits,in,sizeof(bits));
            if(lookupCache_ && cacheValid_ && bits[0]==key[0] && bits[1]==key[1] && bits[2]==key[2] && bits[3]==key[3])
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
        if(keyed)cacheClipped_[pt]=q.clipped;
        put(g_,q.g);put(cNorm_,q.c);put(eta_,q.eta);put(hResidual_,q.hResidual);put(cResidual_,q.cResidual);
        // One stencil, active columns only (each bit-identical to a per-column
        // lookup at q). Deferred columns of this point are now stale.
        table_.interpolateSlots(s,0,nActive_,cols);
        for(label k=0;k<nActive_;++k)put(values_[activeField_[k]],cols[k]);
        put(omegaUsed_,table_.progressSource(q,cols[omegaSlot]));
        if(deferring){pointDirty_[pt]=1;deferredDirty_=true;}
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
