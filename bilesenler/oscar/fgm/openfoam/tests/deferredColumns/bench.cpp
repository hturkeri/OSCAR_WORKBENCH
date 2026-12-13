// FGM lookup: old (all columns every correct) vs new (active columns every
// correct, deferred species at write) -- standalone port of FGMTable /
// FGMCombustion::correct logic (repo bilesenler/oscar/fgm/openfoam/src).
// Table: binary dump of prepare_table.py table.npz (see dump_table.py).
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <cstdint>
#include <string>
#include <vector>
#include <random>
#include <chrono>
#include <algorithm>
typedef double scalar; typedef long label;
static scalar bound(scalar x,scalar lo,scalar hi){return std::min(std::max(x,lo),hi);}
struct Coordinates{scalar z,g,c,eta,hResidual,cResidual;bool clipped;};
struct Stencil{label node[16];scalar w[16];};
struct Table{
  std::vector<std::vector<scalar>> axes_; std::vector<std::string> names_; label shape_[4]; label nFields_;
  std::vector<scalar> packed_; std::vector<label> slot_,fieldAt_;
  label iCu_,iCb_,iH_,iHad_,iHmin_,iHmax_,iOmegaC_,iT_; label leftC0_,leftEta0_; scalar tC0_,tEta0_;
  label flat(label i,label j,label k,label l) const {return ((i*shape_[1]+j)*shape_[2]+k)*shape_[3]+l;}
  label field(const std::string& n) const {for(size_t i=0;i<names_.size();++i) if(names_[i]==n) return i; fprintf(stderr,"missing %s\n",n.c_str()); abort();}
  void locate(label a,scalar x,label& left,scalar& t) const{
    if(!std::isfinite(x)) abort();
    if(a==2){ if(x<axes_[a].front()-1e-8||x>axes_[a].back()+1e-8) abort(); }
    else x=bound(x,axes_[a].front(),axes_[a].back());
    const std::vector<scalar>& ax=axes_[a];
    label low=0,high=shape_[a]-1;
    while(high-low>1){label mid=(low+high)/2;if(ax[mid]<=x)low=mid;else high=mid;}
    left=low;t=(x-ax[low])/(ax[low+1]-ax[low]);}
  void makeStencil(const label left[4],const scalar t[4],Stencil& s) const{
    for(label corner=0;corner<16;++corner){label idx[4];scalar w=1;
      for(label a=0;a<4;++a){label b=(corner>>a)&1;idx[a]=left[a]+b;w*=b?t[a]:1-t[a];}
      s.node[corner]=flat(idx[0],idx[1],idx[2],idx[3]);s.w[corner]=w;}}
  scalar interpolate(const Stencil& s,label field) const{scalar r=0;for(label c=0;c<16;++c) r+=s.w[c]*packed_[s.node[c]*nFields_+slot_[field]];return r;}
  // OLD (HEAD): out[f], all columns, identity order
  void interpolateAllOld(const Stencil& s,scalar* __restrict__ out) const{const label n=nFields_;for(label f=0;f<n;++f)out[f]=0;
    for(label c=0;c<16;++c){const scalar w=s.w[c];const scalar* __restrict__ row=packed_.data()+s.node[c]*n;for(label f=0;f<n;++f)out[f]+=w*row[f];}}
  // NEW
  void interpolateSlots(const Stencil& s,label first,label n,scalar* __restrict__ out) const{const label stride=nFields_;
    for(label k=0;k<n;++k)out[k]=0;
    for(label c=0;c<16;++c){const scalar w=s.w[c];const scalar* __restrict__ row=packed_.data()+s.node[c]*stride+first;for(label k=0;k<n;++k)out[k]+=w*row[k];}}
  void setLeadingColumns(const std::vector<label>& fields){
    std::vector<label> order; std::vector<char> taken(nFields_,0);
    for(label f:fields){if(taken[f])continue;taken[f]=1;order.push_back(f);}
    for(label f=0;f<nFields_;++f) if(!taken[f]) order.push_back(f);
    const label count=packed_.size()/nFields_; std::vector<scalar> row(nFields_);
    for(label n=0;n<count;++n){scalar* r=packed_.data()+n*nFields_;for(label j=0;j<nFields_;++j)row[j]=r[slot_[order[j]]];for(label j=0;j<nFields_;++j)r[j]=row[j];}
    fieldAt_=order; for(label j=0;j<nFields_;++j) slot_[order[j]]=j;}
  Coordinates coordinates(scalar z,scalar variance,scalar C,scalar h,Stencil& s) const{
    if(!std::isfinite(z)||!std::isfinite(variance)||!std::isfinite(C)||!std::isfinite(h)) abort();
    Coordinates q;q.z=bound(z,0,1);scalar vmax=q.z*(1-q.z),v=bound(variance,0,vmax);q.g=vmax>1e-14?v/vmax:0;
    label left[4];scalar t[4];locate(0,q.z,left[0],t[0]);locate(1,q.g,left[1],t[1]);
    left[2]=leftC0_;t[2]=tC0_;left[3]=leftEta0_;t[3]=tEta0_;makeStencil(left,t,s);
    scalar u=interpolate(s,iCu_),b=interpolate(s,iCb_);
    q.c=C<u?0:(C>b?1:(b>u?(C-u)/(b-u):0));q.cResidual=C-(u+q.c*(b-u));
    locate(2,q.c,left[2],t[2]);makeStencil(left,t,s);
    scalar ad=interpolate(s,iHad_),mn=interpolate(s,iHmin_),mx=interpolate(s,iHmax_);
    scalar span=h<ad?ad-mn:mx-ad;q.eta=span>1e-6?bound((h-ad)/span,-1,1):0;
    locate(3,q.eta,left[3],t[3]);makeStencil(left,t,s);
    q.hResidual=h-interpolate(s,iH_);
    q.clipped=C<u||C>b||std::fabs(z-q.z)>1e-10||std::fabs(variance-v)>1e-10||std::fabs(q.cResidual)>1e-8||std::fabs(q.hResidual)>1e-2;
    return q;}

  // ---- v2: sparse tensor stencil + staged coordinates ----
  struct SStencil{int n; label node[16]; scalar w[16];};
  // weights ((f0*f1)*f2)*f3 == makeStencil's 1*f0*f1*f2*f3; exact-zero weights dropped
  void makeSparse(const label left[4],const scalar t[4],SStencil& s) const{
    scalar f[4][2];for(int a=0;a<4;++a){f[a][0]=1-t[a];f[a][1]=t[a];}
    const label s2=shape_[3],s1=shape_[2]*s2,s0=shape_[1]*s1;const label base=flat(left[0],left[1],left[2],left[3]);
    int n=0;
    for(int corner=0;corner<16;++corner){const int b0=corner&1,b1=(corner>>1)&1,b2=(corner>>2)&1,b3=(corner>>3)&1;
      const scalar w=((f[0][b0]*f[1][b1])*f[2][b2])*f[3][b3]; if(w==0) continue;
      s.w[n]=w;s.node[n]=base+b0*s0+b1*s1+b2*s2+b3;++n;}
    s.n=n;}
  scalar interpS(const SStencil& s,label field) const{scalar r=0;const label sl=slot_[field];for(int c=0;c<s.n;++c) r+=s.w[c]*packed_[s.node[c]*nFields_+sl];return r;}
  void slotsS(const SStencil& s,label first,label n,scalar* __restrict__ out) const{const label stride=nFields_;
    for(label k=0;k<n;++k)out[k]=0;
    for(int c=0;c<s.n;++c){const scalar w=s.w[c];const scalar* __restrict__ row=packed_.data()+s.node[c]*stride+first;for(label k=0;k<n;++k)out[k]+=w*row[k];}}
  struct Stage1{scalar z,g,v,u,b,t0,t1;int l0,l1;};          // depends on (z,var) only
  struct Stage2{scalar c,cRes,ad,mn,mx,t2;int l2;};           // + C
  void stage1(scalar z,scalar variance,Stage1& a) const{
    a.z=bound(z,0,1);scalar vmax=a.z*(1-a.z);a.v=bound(variance,0,vmax);a.g=vmax>1e-14?a.v/vmax:0;
    label l0,l1; locate(0,a.z,l0,a.t0);locate(1,a.g,l1,a.t1);a.l0=l0;a.l1=l1;
    label left[4]={l0,l1,leftC0_,leftEta0_};scalar t[4]={a.t0,a.t1,tC0_,tEta0_};SStencil s;makeSparse(left,t,s);
    a.u=interpS(s,iCu_);a.b=interpS(s,iCb_);}
  void stage2(const Stage1& a,scalar C,Stage2& m) const{
    const scalar u=a.u,b=a.b; m.c=C<u?0:(C>b?1:(b>u?(C-u)/(b-u):0)); m.cRes=C-(u+m.c*(b-u));
    label l2; locate(2,m.c,l2,m.t2); m.l2=l2;
    label left[4]={a.l0,a.l1,l2,leftEta0_};scalar t[4]={a.t0,a.t1,m.t2,tEta0_};SStencil s;makeSparse(left,t,s);
    m.ad=interpS(s,iHad_);m.mn=interpS(s,iHmin_);m.mx=interpS(s,iHmax_);}
  Coordinates stage3(const Stage1& a,const Stage2& m,scalar z,scalar variance,scalar C,scalar h,SStencil& s) const{
    if(!std::isfinite(z)||!std::isfinite(variance)||!std::isfinite(C)||!std::isfinite(h)) abort();
    Coordinates q;q.z=a.z;q.g=a.g;q.c=m.c;q.cResidual=m.cRes;
    scalar span=h<m.ad?m.ad-m.mn:m.mx-m.ad;q.eta=span>1e-6?bound((h-m.ad)/span,-1,1):0;
    label l3;scalar t3;locate(3,q.eta,l3,t3);
    label left[4]={a.l0,a.l1,m.l2,l3};scalar t[4]={a.t0,a.t1,m.t2,t3};makeSparse(left,t,s);
    q.hResidual=h-interpS(s,iH_);
    q.clipped=C<a.u||C>a.b||std::fabs(z-q.z)>1e-10||std::fabs(variance-a.v)>1e-10||std::fabs(q.cResidual)>1e-8||std::fabs(q.hResidual)>1e-2;
    return q;}

  scalar lookupOld(label f,scalar z,scalar g,scalar c,scalar eta) const{const scalar x[]={z,g,c,eta};scalar t[4];label left[4];for(label a=0;a<4;++a)locate(a,x[a],left[a],t[a]);Stencil s;makeStencil(left,t,s);return interpolate(s,f);}
  scalar lookupNew(label f,scalar z,scalar g,scalar c,scalar eta) const{const scalar x[]={z,g,c,eta};scalar t[4];label left[4];for(label a=0;a<4;++a)locate(a,x[a],left[a],t[a]);SStencil s;makeSparse(left,t,s);return interpS(s,f);}
  scalar hOfTOld(scalar z,scalar v,scalar C,scalar T) const{Stencil s0;auto q=coordinates(z,v,C,0,s0);label ti=field("T_K"),hi=field("h_J_kg");
    for(size_t i=0;i+1<axes_[3].size();++i){scalar a=axes_[3][i],b=axes_[3][i+1];scalar ta=lookupOld(ti,q.z,q.g,q.c,a),tb=lookupOld(ti,q.z,q.g,q.c,b);
      if(tb<ta-1e-7)abort(); if(T>=ta-1e-6&&T<=tb+1e-6){scalar e=tb-ta>1e-10?a+(b-a)*bound((T-ta)/(tb-ta),0,1):a;return lookupOld(hi,q.z,q.g,q.c,e);}} return NAN;}
  scalar hOfTNew(scalar z,scalar v,scalar C,scalar T) const{Stage1 a1;Stage2 a2;SStencil s3;stage1(z,v,a1);stage2(a1,C,a2);auto q=stage3(a1,a2,z,v,C,0,s3);
    label left[4];scalar t[4];locate(0,q.z,left[0],t[0]);locate(1,q.g,left[1],t[1]);locate(2,q.c,left[2],t[2]);left[3]=0;t[3]=0;SStencil s;makeSparse(left,t,s);
    const label sT=slot_[iT_],iH=iH_; auto Tn=[&](label i){scalar r=0;for(int c=0;c<s.n;++c)r+=s.w[c]*packed_[(s.node[c]+i)*nFields_+sT];return r;};
    scalar tb=Tn(0); for(size_t i=0;i+1<axes_[3].size();++i){scalar a=axes_[3][i],b=axes_[3][i+1];scalar ta=tb;tb=Tn(i+1);
      if(tb<ta-1e-7)abort(); if(T>=ta-1e-6&&T<=tb+1e-6){scalar e=tb-ta>1e-10?a+(b-a)*bound((T-ta)/(tb-ta),0,1):a;return lookupNew(iH,q.z,q.g,q.c,e);}} return NAN;}
  scalar progressSource(const Coordinates& q,scalar w) const{return (q.c<=1e-12||q.c>=1-1e-12)?0:w;}
  void load(const char* path){
    FILE* f=fopen(path,"rb"); if(!f) abort(); int32_t sh[4],nf; if(fread(sh,4,4,f)!=4)abort(); if(fread(&nf,4,1,f)!=1)abort();
    axes_.resize(4); label count=1; for(int a=0;a<4;++a){shape_[a]=sh[a];axes_[a].resize(sh[a]);if(fread(axes_[a].data(),8,sh[a],f)!=(size_t)sh[a])abort();count*=sh[a];}
    nFields_=nf; for(int i=0;i<nf;++i){int32_t L;if(fread(&L,4,1,f)!=1)abort();std::string s(L,' ');if(fread(&s[0],1,L,f)!=(size_t)L)abort();names_.push_back(s);}
    packed_.resize(count*nf); if(fread(packed_.data(),8,packed_.size(),f)!=packed_.size())abort(); fclose(f);
    slot_.resize(nf);fieldAt_.resize(nf);for(int i=0;i<nf;++i)slot_[i]=fieldAt_[i]=i;
    iCu_=field("C_u");iCb_=field("C_b");iH_=field("h_J_kg");iHad_=field("h_ad_J_kg");iHmin_=field("h_min_J_kg");iHmax_=field("h_max_J_kg");iOmegaC_=field("omega_C_kg_m3_s");iT_=field("T_K");
    locate(2,0,leftC0_,tC0_);locate(3,0,leftEta0_,tEta0_);}
};
static uint64_t bits(double x){uint64_t b;std::memcpy(&b,&x,8);return b;}

struct Combustion{
  Table& tab; int mode; label nActive; std::vector<label> activeField;
  std::vector<std::vector<scalar>> values; std::vector<scalar> g,c,eta,hr,cr,omega; std::vector<char> clip;
  std::vector<uint64_t> key; std::vector<char> dirty; bool anyDirty=false; std::vector<scalar> cols;
  std::vector<Table::Stage1> s1; std::vector<Table::Stage2> s2; bool stageValid=false; long reuse1=0,reuse2=0;
  Combustion(Table& t,int m,label n):tab(t),mode(m){
    values.assign(t.nFields_,std::vector<scalar>(n,0)); g=c=eta=hr=cr=omega=std::vector<scalar>(n,0); clip.assign(n,0);
    if(m>0){std::vector<label> act;for(label f=0;f<t.nFields_;++f) if(t.names_[f].rfind("Y_",0)!=0) act.push_back(f);
      t.setLeadingColumns(act); nActive=act.size(); for(label k=0;k<nActive;++k) activeField.push_back(t.fieldAt_[k]);}
    else nActive=t.nFields_;
    key.assign(4*n,0); dirty.assign(n,0); cols.resize(t.nFields_); if(m==3){s1.resize(n);s2.resize(n);} }
  void correct(const scalar* Z,const scalar* V,const scalar* C,const scalar* H,label n){
    for(label pt=0;pt<n;++pt){
      const scalar in[4]={Z[pt],V[pt],C[pt],H[pt]};
      Coordinates q;
      if(mode<=1){ Stencil s; q=tab.coordinates(in[0],in[1],in[2],in[3],s);
        if(mode==0){ tab.interpolateAllOld(s,cols.data()); for(label f=0;f<tab.nFields_;++f) values[f][pt]=cols[f]; omega[pt]=tab.progressSource(q,cols[tab.iOmegaC_]); }
        else { tab.interpolateSlots(s,0,nActive,cols.data()); for(label k=0;k<nActive;++k) values[activeField[k]][pt]=cols[k]; omega[pt]=tab.progressSource(q,cols[tab.slot_[tab.iOmegaC_]]); }
      } else {
        Table::SStencil s; Table::Stage1 a1; Table::Stage2 a2; Table::Stage1* p1=&a1; Table::Stage2* p2=&a2;
        if(mode==3){ uint64_t b[4]; std::memcpy(b,in,32); const uint64_t* k=&key[4*pt]; p1=&s1[pt]; p2=&s2[pt];
          const bool same1=stageValid&&b[0]==k[0]&&b[1]==k[1], same2=same1&&b[2]==k[2];
          if(!same1) tab.stage1(in[0],in[1],*p1); else ++reuse1;
          if(!same2) tab.stage2(*p1,in[2],*p2); else ++reuse2;
        } else { tab.stage1(in[0],in[1],a1); tab.stage2(a1,in[2],a2); }
        q=tab.stage3(*p1,*p2,in[0],in[1],in[2],in[3],s);
        tab.slotsS(s,0,nActive,cols.data()); for(label k=0;k<nActive;++k) values[activeField[k]][pt]=cols[k]; omega[pt]=tab.progressSource(q,cols[tab.slot_[tab.iOmegaC_]]);
      }
      g[pt]=q.g;c[pt]=q.c;eta[pt]=q.eta;hr[pt]=q.hResidual;cr[pt]=q.cResidual;clip[pt]=q.clipped;
      if(mode>0){ std::memcpy(&key[4*pt],in,32); dirty[pt]=1; anyDirty=true; }
    }
    stageValid=true;}
  void refresh(label n){ if(mode==0||!anyDirty) return; const label nd=tab.nFields_-nActive;
    for(label pt=0;pt<n;++pt){ if(!dirty[pt]) continue; scalar in[4]; std::memcpy(in,&key[4*pt],32);
      if(mode<=1){Stencil s; tab.coordinates(in[0],in[1],in[2],in[3],s); tab.interpolateSlots(s,nActive,nd,cols.data());}
      else {Table::SStencil s; Table::Stage1 a1; Table::Stage2 a2; tab.stage1(in[0],in[1],a1); tab.stage2(a1,in[2],a2); tab.stage3(a1,a2,in[0],in[1],in[2],in[3],s); tab.slotsS(s,nActive,nd,cols.data());}
      for(label k=0;k<nd;++k) values[tab.fieldAt_[nActive+k]][pt]=cols[k]; dirty[pt]=0;}
    anyDirty=false;}
};
int main(int argc,char** argv){
  if(argc<2){fprintf(stderr,"bench table.bin [cells] [iters] [writeEvery]\n");return 2;}
  const label N=argc>2?atol(argv[2]):200000; const int iters=argc>3?atoi(argv[3]):30; const int writeEvery=argc>4?atoi(argv[4]):10;
  Table T[4]; for(int m=0;m<4;++m) T[m].load(argv[1]);
  Table& A=T[0];
  printf("table %ldx%ldx%ldx%ld, %ld columns, %.0f MB\n",A.shape_[0],A.shape_[1],A.shape_[2],A.shape_[3],A.nFields_,A.packed_.size()*8/1e6);
  std::mt19937_64 rng(12345); std::uniform_real_distribution<double> U(0,1);
  std::vector<scalar> Z(N),V(N),Cc(N),H(N),eC(N),eH(N),eZ(N);
  for(label i=0;i<N;++i){ scalar z=U(rng)*U(rng),gg=U(rng)*U(rng); if(i%5==0) gg=0; if(i%11==0) z=0; Z[i]=z; V[i]=gg*z*(1-z);
    Stencil s; label left[4];scalar t[4]; A.locate(0,z,left[0],t[0]);A.locate(1,gg,left[1],t[1]);left[2]=A.leftC0_;t[2]=A.tC0_;left[3]=A.leftEta0_;t[3]=A.tEta0_;A.makeStencil(left,t,s);
    scalar u=A.interpolate(s,A.iCu_),b=A.interpolate(s,A.iCb_); Cc[i]=u+U(rng)*(b-u);
    A.locate(2,b>u?(Cc[i]-u)/(b-u):0,left[2],t[2]);A.makeStencil(left,t,s);
    scalar ad=A.interpolate(s,A.iHad_),mn=A.interpolate(s,A.iHmin_),mx=A.interpolate(s,A.iHmax_); scalar e=U(rng)*1.2-0.9; if(i%7==0) e=0; H[i]=e<0?ad+e*(ad-mn):ad+e*(mx-ad);
    eC[i]=(b-u)*1e-4; eH[i]=(mx-mn)*1e-4; eZ[i]=1e-5; }
  std::vector<label> idx(N); for(label i=0;i<N;++i) idx[i]=i; std::sort(idx.begin(),idx.end(),[&](label a,label b){return Z[a]<Z[b];});
  auto perm=[&](std::vector<scalar>& v){std::vector<scalar> w(N);for(label i=0;i<N;++i)w[i]=v[idx[i]];v.swap(w);}; perm(Z);perm(V);perm(Cc);perm(H);perm(eC);perm(eH);perm(eZ);
  std::vector<Combustion*> cmb; for(int m=0;m<4;++m) cmb.push_back(new Combustion(T[m],m,N));
  double tc[4]={0,0,0,0}, tw[4]={0,0,0,0}; long checked=0, mism[4]={0,0,0,0}; int writes=0;
  using clk=std::chrono::steady_clock;
  for(int it=0;it<iters;++it){
    for(int call=0;call<3;++call){
      // solver order: thermo.correct after EEqn (ha changed), after Z/Zvar solve, after C solve
      for(label i=0;i<N;++i){
        if(call==0) H[i]+=eH[i]*(U(rng)-0.5);
        else if(call==1){ if(Z[i]>0){ Z[i]=std::min(1.0,std::max(0.0,Z[i]+eZ[i]*(U(rng)-0.5))); } V[i]=std::max(0.0,V[i]*(1+1e-4*(U(rng)-0.5))); }
        else Cc[i]+=eC[i]*(U(rng)-0.5); }
      for(int m=0;m<4;++m){ auto t0=clk::now(); cmb[m]->correct(Z.data(),V.data(),Cc.data(),H.data(),N); tc[m]+=std::chrono::duration<double>(clk::now()-t0).count(); }
      for(int m=1;m<4;++m){ Combustion& o=*cmb[0]; Combustion& x=*cmb[m];
        for(label i=0;i<N;i+=13){ checked+=6;
          if(bits(o.g[i])!=bits(x.g[i])||bits(o.c[i])!=bits(x.c[i])||bits(o.eta[i])!=bits(x.eta[i])||bits(o.hr[i])!=bits(x.hr[i])||bits(o.cr[i])!=bits(x.cr[i])||bits(o.omega[i])!=bits(x.omega[i])||o.clip[i]!=x.clip[i]) ++mism[m];
          for(label k=0;k<x.nActive;++k){label f=x.activeField[k]; if(bits(o.values[f][i])!=bits(x.values[f][i])) ++mism[m];} } }
    }
    if((it+1)%writeEvery==0){ ++writes; for(int m=1;m<4;++m){ auto t0=clk::now(); cmb[m]->refresh(N); tw[m]+=std::chrono::duration<double>(clk::now()-t0).count();
      for(label f=0;f<A.nFields_;++f) for(label i=0;i<N;++i) if(bits(cmb[0]->values[f][i])!=bits(cmb[m]->values[f][i])) ++mism[m]; } }
  }
  const int calls=3*iters; const char* nm[4]={"old (HEAD: 70 columns)","deferred species (PR 32 v1)","+ sparse tensor stencil","+ Z/g and c stage reuse"};
  printf("cells %ld, %d correct calls, %d writes\n",N,calls,writes);
  for(int m=0;m<4;++m) printf("%-30s %8.2f ms/correct  write %7.1f ms  total %.3f s  speed-up %.2fx  mismatches %ld\n",nm[m],1e3*tc[m]/calls,writes?1e3*tw[m]/writes:0.,tc[m]+tw[m],(tc[0])/(tc[m]+tw[m]),mism[m]);
  printf("stage reuse (mode 3): Z/g %ld, c %ld of %ld point evaluations\n",cmb[3]->reuse1,cmb[3]->reuse2,(long)N*calls);
  { // enthalpyAtTemperature (fixed-T boundary faces): old vs new, on table T (reordered table B uses slots)
    Table& O=T[0]; Table& X=T[2]; const label M=std::min<label>(N,50000); std::vector<scalar> Tq(M),h0(M),h1(M); long hm=0;
    for(label i=0;i<M;++i){ scalar tlo=O.lookupOld(O.iT_,0,0,0,-1); (void)tlo; Stencil s; auto q=O.coordinates(Z[i],V[i],Cc[i],0,s);
      scalar a=O.lookupOld(O.iT_,q.z,q.g,q.c,-1),b=O.lookupOld(O.iT_,q.z,q.g,q.c,1); Tq[i]=a+U(rng)*(b-a); if(i%9==0)Tq[i]=a; if(i%10==0)Tq[i]=b; }
    auto t0=clk::now(); for(label i=0;i<M;++i) h0[i]=O.hOfTOld(Z[i],V[i],Cc[i],Tq[i]); auto t1=clk::now();
    for(label i=0;i<M;++i) h1[i]=X.hOfTNew(Z[i],V[i],Cc[i],Tq[i]); auto t2=clk::now();
    for(label i=0;i<M;++i) if(bits(h0[i])!=bits(h1[i])) ++hm; mism[2]+=hm;
    double a=std::chrono::duration<double>(t1-t0).count(), b=std::chrono::duration<double>(t2-t1).count();
    printf("enthalpyAtTemperature: %ld faces, old %.3f us/face, new %.3f us/face (%.2fx), mismatches %ld\n",(long)M,1e6*a/M,1e6*b/M,a/b,hm); }
  long tot=mism[1]+mism[2]+mism[3]; printf("bit-identity: %ld checks, %ld mismatches\n",checked,tot); return tot?1:0;
}
