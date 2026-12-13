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
  label iCu_,iCb_,iH_,iHad_,iHmin_,iHmax_,iOmegaC_; label leftC0_,leftEta0_; scalar tC0_,tEta0_;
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
  scalar progressSource(const Coordinates& q,scalar w) const{return (q.c<=1e-12||q.c>=1-1e-12)?0:w;}
  void load(const char* path){
    FILE* f=fopen(path,"rb"); if(!f) abort(); int32_t sh[4],nf; if(fread(sh,4,4,f)!=4)abort(); if(fread(&nf,4,1,f)!=1)abort();
    axes_.resize(4); label count=1; for(int a=0;a<4;++a){shape_[a]=sh[a];axes_[a].resize(sh[a]);if(fread(axes_[a].data(),8,sh[a],f)!=(size_t)sh[a])abort();count*=sh[a];}
    nFields_=nf; for(int i=0;i<nf;++i){int32_t L;if(fread(&L,4,1,f)!=1)abort();std::string s(L,' ');if(fread(&s[0],1,L,f)!=(size_t)L)abort();names_.push_back(s);}
    packed_.resize(count*nf); if(fread(packed_.data(),8,packed_.size(),f)!=packed_.size())abort(); fclose(f);
    slot_.resize(nf);fieldAt_.resize(nf);for(int i=0;i<nf;++i)slot_[i]=fieldAt_[i]=i;
    iCu_=field("C_u");iCb_=field("C_b");iH_=field("h_J_kg");iHad_=field("h_ad_J_kg");iHmin_=field("h_min_J_kg");iHmax_=field("h_max_J_kg");iOmegaC_=field("omega_C_kg_m3_s");
    locate(2,0,leftC0_,tC0_);locate(3,0,leftEta0_,tEta0_);}
};
static uint64_t bits(double x){uint64_t b;std::memcpy(&b,&x,8);return b;}
// Field storage: values[field][point]
struct Combustion{
  Table& tab; bool deferring; label nActive; std::vector<label> activeField;
  std::vector<std::vector<scalar>> values; std::vector<scalar> g,c,eta,hr,cr,omega;
  std::vector<uint64_t> key; std::vector<char> dirty; bool anyDirty=false; std::vector<scalar> cols;
  Combustion(Table& t,bool newMode,label n):tab(t),deferring(newMode){
    values.assign(t.nFields_,std::vector<scalar>(n,0)); g=c=eta=hr=cr=omega=std::vector<scalar>(n,0);
    if(newMode){std::vector<label> act;for(label f=0;f<t.nFields_;++f) if(t.names_[f].rfind("Y_",0)!=0) act.push_back(f);
      t.setLeadingColumns(act); nActive=act.size(); for(label k=0;k<nActive;++k) activeField.push_back(t.fieldAt_[k]);}
    else nActive=t.nFields_;
    key.assign(4*n,0); dirty.assign(n,0); cols.resize(t.nFields_);}
  // cache off (inputs change every call in the solver loop)
  void correct(const scalar* Z,const scalar* V,const scalar* C,const scalar* H,label n){
    for(label pt=0;pt<n;++pt){
      const scalar in[4]={Z[pt],V[pt],C[pt],H[pt]};
      Stencil s; Coordinates q=tab.coordinates(in[0],in[1],in[2],in[3],s);
      g[pt]=q.g;c[pt]=q.c;eta[pt]=q.eta;hr[pt]=q.hResidual;cr[pt]=q.cResidual;
      if(!deferring){ tab.interpolateAllOld(s,cols.data()); for(label f=0;f<tab.nFields_;++f) values[f][pt]=cols[f];
        omega[pt]=tab.progressSource(q,cols[tab.iOmegaC_]); }
      else { std::memcpy(&key[4*pt],in,32); tab.interpolateSlots(s,0,nActive,cols.data());
        for(label k=0;k<nActive;++k) values[activeField[k]][pt]=cols[k];
        omega[pt]=tab.progressSource(q,cols[tab.slot_[tab.iOmegaC_]]); dirty[pt]=1; anyDirty=true; }
    }}
  void refresh(label n){ if(!deferring||!anyDirty) return; const label nd=tab.nFields_-nActive;
    for(label pt=0;pt<n;++pt){ if(!dirty[pt]) continue; scalar in[4]; std::memcpy(in,&key[4*pt],32);
      Stencil s; tab.coordinates(in[0],in[1],in[2],in[3],s); tab.interpolateSlots(s,nActive,nd,cols.data());
      for(label k=0;k<nd;++k) values[tab.fieldAt_[nActive+k]][pt]=cols[k]; dirty[pt]=0;}
    anyDirty=false;}
};
int main(int argc,char** argv){
  if(argc<2){fprintf(stderr,"bench table.bin [cells=200000] [iters=30] [writeEvery=10]\n");return 2;}
  const label N=argc>2?atol(argv[2]):200000; const int iters=argc>3?atoi(argv[3]):30; const int writeEvery=argc>4?atoi(argv[4]):10;
  Table A; A.load(argv[1]); Table B; B.load(argv[1]);
  label nY=0; for(auto& s:A.names_) if(s.rfind("Y_",0)==0) ++nY;
  printf("table %ldx%ldx%ldx%ld nodes, %ld columns (%ld species), %.0f MB\n",A.shape_[0],A.shape_[1],A.shape_[2],A.shape_[3],A.nFields_,nY,A.packed_.size()*8/1e6);
  // physically consistent states: z,g random; C between Cu,Cb; h between hmin,hmax
  std::mt19937_64 rng(12345); std::uniform_real_distribution<double> U(0,1);
  std::vector<scalar> Z(N),V(N),Cc(N),H(N),eC(N),eH(N);
  for(label i=0;i<N;++i){ scalar z=U(rng)*U(rng),gg=U(rng)*U(rng); Z[i]=z; V[i]=gg*z*(1-z);
    Stencil s; label left[4];scalar t[4]; A.locate(0,z,left[0],t[0]);A.locate(1,gg,left[1],t[1]);left[2]=A.leftC0_;t[2]=A.tC0_;left[3]=A.leftEta0_;t[3]=A.tEta0_;A.makeStencil(left,t,s);
    scalar u=A.interpolate(s,A.iCu_),b=A.interpolate(s,A.iCb_); Cc[i]=u+U(rng)*(b-u);
    A.locate(2,b>u?(Cc[i]-u)/(b-u):0,left[2],t[2]);A.makeStencil(left,t,s);
    scalar ad=A.interpolate(s,A.iHad_),mn=A.interpolate(s,A.iHmin_),mx=A.interpolate(s,A.iHmax_); scalar e=U(rng)*1.2-0.9; H[i]=e<0?ad+e*(ad-mn):ad+e*(mx-ad);
    eC[i]=(b-u)*1e-4; eH[i]=(mx-mn)*1e-4; }
  // spatially coherent order (like a renumbered mesh): sort by z
  std::vector<label> idx(N); for(label i=0;i<N;++i) idx[i]=i; std::sort(idx.begin(),idx.end(),[&](label a,label b){return Z[a]<Z[b];});
  auto perm=[&](std::vector<scalar>& v){std::vector<scalar> w(N);for(label i=0;i<N;++i)w[i]=v[idx[i]];v.swap(w);}; perm(Z);perm(V);perm(Cc);perm(H);perm(eC);perm(eH);
  Combustion oldc(A,false,N), newc(B,true,N);
  printf("new: %ld columns every correct, %ld deferred\n",newc.nActive,B.nFields_-newc.nActive);
  double tOld=0,tNew=0,tRefresh=0; long mismatch=0,checked=0; int writes=0;
  using clk=std::chrono::steady_clock;
  for(int it=0;it<iters;++it){
    for(int call=0;call<3;++call){   // thermo.correct, after Z/Zvar, after C (as in the solvers)
      for(label i=0;i<N;++i){ Cc[i]+=eC[i]*(U(rng)-0.5); H[i]+=eH[i]*(U(rng)-0.5); }
      auto t0=clk::now(); oldc.correct(Z.data(),V.data(),Cc.data(),H.data(),N); auto t1=clk::now();
      newc.correct(Z.data(),V.data(),Cc.data(),H.data(),N); auto t2=clk::now();
      tOld+=std::chrono::duration<double>(t1-t0).count(); tNew+=std::chrono::duration<double>(t2-t1).count();
      // active columns + coordinates must match bit for bit after every correct
      for(label k=0;k<newc.nActive;++k){label f=newc.activeField[k]; for(label i=0;i<N;i+=97){++checked; if(bits(oldc.values[f][i])!=bits(newc.values[f][i]))++mismatch;}}
      for(label i=0;i<N;i+=97){checked+=2; if(bits(oldc.omega[i])!=bits(newc.omega[i]))++mismatch; if(bits(oldc.eta[i])!=bits(newc.eta[i]))++mismatch;}
    }
    if((it+1)%writeEvery==0){ auto t0=clk::now(); newc.refresh(N); tRefresh+=std::chrono::duration<double>(clk::now()-t0).count(); ++writes;
      for(label f=0;f<A.nFields_;++f) for(label i=0;i<N;++i){++checked; if(bits(oldc.values[f][i])!=bits(newc.values[f][i]))++mismatch;}}
  }
  const int calls=3*iters;
  printf("cells %ld, iterations %d (3 correct/iter = %d calls), writes %d (every %d iter)\n",N,iters,calls,writes,writeEvery);
  printf("old: %.4f s total, %.2f ms per correct\n",tOld,1e3*tOld/calls);
  printf("new: %.4f s total (correct %.4f + write-time species %.4f), %.2f ms per correct, %.1f ms per write\n",tNew+tRefresh,tNew,tRefresh,1e3*tNew/calls,writes?1e3*tRefresh/writes:0.);
  printf("speed-up per correct: %.2fx, overall incl. writes: %.2fx\n",tOld/tNew,tOld/(tNew+tRefresh));
  printf("bit-identity: %ld values checked, %ld mismatches\n",checked,mismatch);
  return mismatch?1:0;
}
