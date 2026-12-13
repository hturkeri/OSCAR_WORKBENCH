// SPDX-License-Identifier: GPL-3.0-or-later
#include "FGMTable.H"
#include "IFstream.H"
#include <cmath>
namespace Foam
{
namespace
{
scalar bound(scalar x, scalar lo, scalar hi) { return min(max(x,lo),hi); }
}

FGMTable::FGMTable(const fileName& path)
{
    IFstream input(path);
    if (!input.good()) FatalErrorInFunction<<"Cannot read "<<path<<exit(FatalError);
    dictionary d(input);
    referencePressure_=d.getOrDefault<scalar>("referencePressure",0);
    if (d.get<label>("schemaVersion")!=3 || d.get<word>("pdfWeighting")!="Favre")
        FatalErrorInFunction<<"Requires signed-enthalpy Favre schemaVersion 3"<<exit(FatalError);
    wordList order(d.lookup("axisOrder"));
    if (order!=wordList({"Zmean","Zseg","c","eta"}))
        FatalErrorInFunction<<"Unexpected axis order "<<order<<exit(FatalError);
    shape_=labelList(d.lookup("shape"));
    if (shape_.size()!=4) FatalErrorInFunction<<"Expected 4 dimensions"<<exit(FatalError);
    axes_.setSize(4);
    const scalar lo[]={0,0,0,-1}, hi[]={1,1,1,1};
    label count=1;
    forAll(axes_,a)
    {
        axes_[a]=scalarField(d.lookup(order[a]));
        if (shape_[a]<2 || axes_[a].size()!=shape_[a]
         || mag(axes_[a].first()-lo[a])>1e-12 || mag(axes_[a].last()-hi[a])>1e-12)
            FatalErrorInFunction<<"Axis must span full bounds: "<<order[a]<<exit(FatalError);
        forAll(axes_[a],i)
            if (!std::isfinite(axes_[a][i]) || (i && axes_[a][i]<=axes_[a][i-1]))
                FatalErrorInFunction<<"Invalid axis "<<order[a]<<exit(FatalError);
        if (count>labelMax/shape_[a]) FatalErrorInFunction<<"Table too large"<<exit(FatalError);
        count*=shape_[a];
    }
    bool hasAdiabatic=false;
    for(scalar e:axes_[3])if(mag(e)<1e-14)hasAdiabatic=true;
    if(!hasAdiabatic)FatalErrorInFunction<<"eta axis must contain zero"<<exit(FatalError);
    names_=List<string>(d.lookup("fieldNames"));
    wordList keys(d.lookup("fieldKeys"));
    if (keys.size()!=names_.size()) FatalErrorInFunction<<"Field mapping mismatch"<<exit(FatalError);
    List<scalarField> data_(keys.size());   // column-major only while reading/validating
    forAll(keys,i)
    {
        for (label j=0;j<i;++j)
            if(names_[j]==names_[i]) FatalErrorInFunction<<"Duplicate field"<<exit(FatalError);
        data_[i]=scalarField(d.subDict("fields").lookup(keys[i]));
        if(data_[i].size()!=count) FatalErrorInFunction<<"Wrong field size"<<exit(FatalError);
        for (scalar v:data_[i])
            if(!std::isfinite(v)) FatalErrorInFunction<<"Nonfinite field"<<exit(FatalError);
    }
    const label cu=field("C_u"),cb=field("C_b"),cf=field("C"),h=field("h_J_kg");
    const label ha=field("h_ad_J_kg"),hm=field("h_min_J_kg"),hp=field("h_max_J_kg");
    for(label i=0;i<shape_[0];++i) for(label j=0;j<shape_[1];++j)
    for(label k=0;k<shape_[2];++k) for(label l=0;l<shape_[3];++l)
    {
        label n=flat(i,j,k,l),base=flat(i,j,0,0),level=flat(i,j,k,0);
        scalar eta=axes_[3][l];
        scalar expected=data_[ha][n]+eta*(eta<=0?data_[ha][n]-data_[hm][n]:data_[hp][n]-data_[ha][n]);
        if (mag(data_[cu][n]-data_[cu][base])>1e-8 || mag(data_[cb][n]-data_[cb][base])>1e-8
         || mag(data_[cf][n]-(data_[cu][n]+axes_[2][k]*(data_[cb][n]-data_[cu][n])))>2e-6
         || mag(data_[ha][n]-data_[ha][level])>1e-3
         || mag(data_[hm][n]-data_[hm][level])>1e-3 || mag(data_[hp][n]-data_[hp][level])>1e-3
         || data_[cb][n]<data_[cu][n]-1e-8
         || data_[hm][n]>data_[ha][n]+1e-3 || data_[ha][n]>data_[hp][n]+1e-3
         || mag(expected-data_[h][n])>max(1e-2,mag(expected)*1e-7))
            FatalErrorInFunction<<"Inconsistent progress/enthalpy coordinates at "<<n<<exit(FatalError);
    }
    for (const string name:{"T_K","rho_kg_m3","cp_J_kg_K","mu_Pa_s","lambda_W_m_K"})
        for(scalar v:data_[field(name)])
            if(v<=0) FatalErrorInFunction<<"Nonpositive "<<name<<exit(FatalError);
    field("omega_C_kg_m3_s");
    scalarField sumY(count,0);
    label species=0;
    forAll(names_,f) if(names_[f].find("Y_")==0)
    {
        ++species;
        forAll(sumY,n)
        {
            if(data_[f][n]<-1e-8)FatalErrorInFunction<<"Negative species mass fraction"<<exit(FatalError);
            sumY[n]+=data_[f][n];
        }
    }
    if(!species || max(mag(sumY-1))>1e-6)
        FatalErrorInFunction<<"Species mass fractions do not sum to unity"<<exit(FatalError);
    // Node-major packing for multi-column interpolation; columns are not kept twice.
    nFields_=names_.size();
    if (count>labelMax/nFields_) FatalErrorInFunction<<"Table too large"<<exit(FatalError);
    packed_.setSize(count*nFields_);
    slot_=identity(nFields_);
    fieldAt_=identity(nFields_);
    identityOrder_=true;
    forAll(data_,f)
    {
        const scalarField& col=data_[f];
        for(label n=0;n<count;++n) packed_[n*nFields_+f]=col[n];
    }
    iCu_=cu; iCb_=cb; iH_=h; iHad_=ha; iHmin_=hm; iHmax_=hp;
    iOmegaC_=field("omega_C_kg_m3_s");
    iT_=field("T_K");
    locate(2,0,leftC0_,tC0_);
    locate(3,0,leftEta0_,tEta0_);
    Info<<"FGM table: "<<shape_<<" nodes, "<<names_.size()<<" fields"<<nl;
}
label FGMTable::field(const string& name) const
{
    forAll(names_,i) if(names_[i]==name) return i;
    FatalErrorInFunction<<"Missing table field "<<name<<exit(FatalError);
    return -1;
}
void FGMTable::locate(label a,scalar x,label& left,scalar& t) const
{
    if(!std::isfinite(x)) FatalErrorInFunction<<"Nonfinite query"<<exit(FatalError);
    if(a==2)
    {
        // Direct lookup requires a valid normalized coordinate. Physical-C
        // queries choose the endpoint in coordinates(), without editing C.
        if(x<axes_[a].first()-1e-8 || x>axes_[a].last()+1e-8)
            FatalErrorInFunction<<"Normalized progress c="<<x
                <<" is outside the table. C/source clipping is disabled."<<exit(FatalError);
    }
    else x=bound(x,axes_[a].first(),axes_[a].last());
    const scalarField& ax=axes_[a];
    label low=0,high=shape_[a]-1;
    while(high-low>1){label mid=(low+high)/2;if(ax[mid]<=x)low=mid;else high=mid;}
    left=low; t=(x-ax[low])/(ax[low+1]-ax[low]);
}
void FGMTable::makeStencil(const label left[4],const scalar t[4],Stencil& s) const
{
    // Per-axis factors once (not 16x4 times); node offsets instead of flat().
    const scalar f[4][2]={{1-t[0],t[0]},{1-t[1],t[1]},{1-t[2],t[2]},{1-t[3],t[3]}};
    const label s2=shape_[3],s1=shape_[2]*s2,s0=shape_[1]*s1;
    const label base=flat(left[0],left[1],left[2],left[3]);
    label n=0;
    for(label corner=0;corner<16;++corner)
    {
        const label b0=corner&1,b1=(corner>>1)&1,b2=(corner>>2)&1,b3=(corner>>3)&1;
        // Same rounding as the former w=1; w*=f0; w*=f1; ... (1*f0 == f0)
        const scalar w=((f[0][b0]*f[1][b1])*f[2][b2])*f[3][b3];
        if(w==0) continue;   // table values are finite: w*v is +-0 and cannot change the sum
        s.node[n]=base+b0*s0+b1*s1+b2*s2+b3;
        s.w[n]=w;
        ++n;
    }
    s.n=n;
}
void FGMTable::stencil(scalar z,scalar g,scalar c,scalar eta,Stencil& s) const
{
    const scalar x[]={z,g,c,eta}; scalar t[4]; label left[4];
    for(label a=0;a<4;++a) locate(a,x[a],left[a],t[a]);
    makeStencil(left,t,s);
}
scalar FGMTable::lookup(label f,scalar z,scalar g,scalar c,scalar eta) const
{
    Stencil s;
    stencil(z,g,c,eta,s);
    return interpolate(s,f);
}
void FGMTable::interpolateSlots(const Stencil& s,label first,label n,scalar* __restrict__ out) const
{
    const label stride=nFields_;
    for(label k=0;k<n;++k) out[k]=0;
    for(label corner=0;corner<s.n;++corner)
    {
        const scalar w=s.w[corner];
        const scalar* __restrict__ row=packed_.cdata()+s.node[corner]*stride+first;
        // Element-wise only (no reduction across columns): vectorisation keeps
        // each column's corner order 0..15, identical to lookup().
        for(label k=0;k<n;++k) out[k]+=w*row[k];
    }
}
void FGMTable::interpolateAll(const Stencil& s,scalar* __restrict__ out) const
{
    if(identityOrder_) { interpolateSlots(s,0,nFields_,out); return; }
    List<scalar> bySlot(nFields_);
    interpolateSlots(s,0,nFields_,bySlot.data());
    for(label k=0;k<nFields_;++k) out[fieldAt_[k]]=bySlot[k];
}
void FGMTable::setLeadingColumns(const labelList& fields)
{
    labelList order(nFields_,-1);
    boolList taken(nFields_,false);
    label k=0;
    for(const label f:fields)
    {
        if(f<0 || f>=nFields_) FatalErrorInFunction<<"Invalid column "<<f<<exit(FatalError);
        if(taken[f]) continue;
        taken[f]=true; order[k++]=f;
    }
    for(label f=0;f<nFields_;++f) if(!taken[f]) order[k++]=f;
    if(order==fieldAt_) return;
    const label count=nFields_?packed_.size()/nFields_:0;
    List<scalar> row(nFields_);
    for(label n=0;n<count;++n)
    {
        scalar* r=packed_.data()+n*nFields_;
        for(label j=0;j<nFields_;++j) row[j]=r[slot_[order[j]]];
        for(label j=0;j<nFields_;++j) r[j]=row[j];
    }
    fieldAt_=order;
    forAll(order,j) slot_[order[j]]=j;
    identityOrder_=(order==identity(nFields_));
}
FGMTable::Coordinates FGMTable::coordinates(scalar z,scalar variance,scalar C,scalar h) const
{
    Stencil s;
    return coordinates(z,variance,C,h,s);
}
FGMTable::Coordinates FGMTable::coordinates(scalar z,scalar variance,scalar C,scalar h,Stencil& s) const
{
    if(!std::isfinite(z)||!std::isfinite(variance)||!std::isfinite(C)||!std::isfinite(h))
        FatalErrorInFunction<<"Nonfinite transported state"<<exit(FatalError);
    Coordinates q; q.z=bound(z,0,1);
    scalar vmax=q.z*(1-q.z),v=bound(variance,0,vmax);
    q.g=vmax>1e-14?v/vmax:0;
    // Z and g brackets are shared by the three query points below.
    label left[4]; scalar t[4];
    locate(0,q.z,left[0],t[0]);
    locate(1,q.g,left[1],t[1]);
    // (z,g,0,0): progress bounds
    left[2]=leftC0_; t[2]=tC0_; left[3]=leftEta0_; t[3]=tEta0_;
    makeStencil(left,t,s);
    scalar u=interpolate(s,iCu_), b=interpolate(s,iCb_);
    // Bound only the table coordinate. The transported physical C is read-only.
    // Preserve the true normalization inside any nondegenerate interval.
    q.c=C<u ? 0 : (C>b ? 1 : (b>u ? (C-u)/(b-u) : 0));
    q.cResidual=C-(u+q.c*(b-u));
    // (z,g,c,0): enthalpy bounds
    locate(2,q.c,left[2],t[2]);
    makeStencil(left,t,s);
    scalar ad=interpolate(s,iHad_);
    scalar mn=interpolate(s,iHmin_);
    scalar mx=interpolate(s,iHmax_);
    scalar span=h<ad?ad-mn:mx-ad;
    q.eta=span>1e-6?bound((h-ad)/span,-1,1):0;
    // (z,g,c,eta): the state point; s is returned for the caller's columns
    locate(3,q.eta,left[3],t[3]);
    makeStencil(left,t,s);
    q.hResidual=h-interpolate(s,iH_);
    q.clipped=C<u || C>b || mag(z-q.z)>1e-10 || mag(variance-v)>1e-10
        || mag(q.cResidual)>1e-8 || mag(q.hResidual)>1e-2;
    return q;
}
scalar FGMTable::progressSource(const Coordinates& q) const
{
    // Endpoint boundary condition only (including normalization round-off).
    // Do not taper adjacent intervals or alter any transported field.
    if(q.c<=1e-12 || q.c>=1-1e-12)return 0;
    return lookup(iOmegaC_,q.z,q.g,q.c,q.eta);
}
scalar FGMTable::enthalpyAtTemperature(scalar z,scalar v,scalar C,scalar T) const
{
    auto q=coordinates(z,v,C,0);
    // T at every eta node from one (z,g,c) stencil. For node i, lookup() would
    // locate eta at left=i, t=0 (last node: left=n-2, t=1): the same corners,
    // weights ((f0*f1)*f2)*1 and order, only shifted by i along eta. So each
    // T(eta_i) below is bit-identical to lookup(T_K,q.z,q.g,q.c,eta_i), without
    // re-locating Z, g, c and rebuilding 16 weights twice per eta interval.
    label left[4]; scalar t[4];
    locate(0,q.z,left[0],t[0]);
    locate(1,q.g,left[1],t[1]);
    locate(2,q.c,left[2],t[2]);
    left[3]=0; t[3]=0;
    Stencil s;
    makeStencil(left,t,s);
    const label slotT=slot_[iT_];
    auto Tnode=[&](label i)
    {
        scalar r=0;
        for(label corner=0;corner<s.n;++corner)
            r+=s.w[corner]*packed_[(s.node[corner]+i)*nFields_+slotT];
        return r;
    };
    scalar tb=Tnode(0);
    for(label i=0;i<axes_[3].size()-1;++i)
    {
        scalar a=axes_[3][i],b=axes_[3][i+1];
        scalar ta=tb; tb=Tnode(i+1);
        if(tb<ta-1e-7) FatalErrorInFunction<<"Nonmonotone T(eta)"<<exit(FatalError);
        if(T>=ta-1e-6 && T<=tb+1e-6)
        {
            scalar e=tb-ta>1e-10?a+(b-a)*bound((T-ta)/(tb-ta),0,1):a;
            return lookup(iH_,q.z,q.g,q.c,e);
        }
    }
    FatalErrorInFunction<<"Temperature "<<T<<" outside table bounds"<<exit(FatalError);
    return 0;
}
}
