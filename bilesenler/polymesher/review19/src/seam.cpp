// Two-sided cap subdivision with a common corner fan on each child.
// Original point arrays and original cell numbers remain immutable.
#include <algorithm>
#include <array>
#include <cmath>
#include <vector>
#include <unordered_map>
#include <limits>
#include <stdexcept>
using std::vector;
struct V{double x=0,y=0,z=0;};
inline V operator+(V a,V b){return {a.x+b.x,a.y+b.y,a.z+b.z};}
inline V operator-(V a,V b){return {a.x-b.x,a.y-b.y,a.z-b.z};}
inline V operator*(V a,double s){return {a.x*s,a.y*s,a.z*s};}
inline V operator/(V a,double s){return a*(1./s);}
inline V cross(V a,V b){return {a.y*b.z-a.z*b.y,a.z*b.x-a.x*b.z,a.x*b.y-a.y*b.x};}
inline double dot(V a,V b){return a.x*b.x+a.y*b.y+a.z*b.z;}
inline double mag(V a){return std::sqrt(dot(a,a));}
struct Face{
 int f;vector<int> ring;V c,s;double area=0;
 Face(int id,vector<int> verts,const V*p):f(id),ring(std::move(verts)){
   V avg;
   for(int i:ring)avg=avg+p[i];
   avg=avg/ring.size();
   for(int j=0;j<int(ring.size());++j){
     V a=p[ring[j]]-avg,b=p[ring[(j+1)%ring.size()]]-avg;
     V t=cross(a,b)*.5;double q=mag(t);s=s+t;c=c+(a+b)*(q/3.);area+=q;
   }
   c=avg+c/std::max(area,1e-80);
 }
 bool sound(const V*p)const{
    if(ring.size()==3)return true;
    int n=ring.size();
    for(int i=0;i<n;i++){
       V a=p[ring[i]]-p[ring[(i+n-1)%n]],b=p[ring[(i+1)%n]]-p[ring[i]];
       if(dot(cross(a,b),s)<=0 && mag(cross(a,b))>.17364817766693*mag(a)*mag(b))return false;
    }
    return true;
 }
 bool tets(const V*p,V x,V y,double eps)const{
    const int n=ring.size();
    for(int i=0;i<n;i++){
       V t=cross(p[ring[i]]-c,p[ring[(i+1)%n]]-c);
       if(dot(t,c-x)<=eps || dot(t,y-c)<=eps)return false;
    }
    if(n==3)return true;
    for(int j=0;j<n;j++){
       V base=p[ring[j]];bool ok=true;
       for(int k=1;k<n-1;k++){
         V t=cross(p[ring[(j+k)%n]]-base,p[ring[(j+k+1)%n]]-base);
         if(dot(t,base-x)<=eps || dot(t,y-base)<=eps){ok=false;break;}
       }
       if(ok)return true;
    }
    return false;
 }
 double quality(const V*p,V x,V y,double &weight)const{
    V d=y-x; double l=mag(d),dn=dot(s,d);
    if(!(dn>.3427*l*mag(s)))return 100;
    double t=dot(s,c-x)/dn;
    weight=std::min(t,1.-t);
    if(!(weight>0))return 100;
    V sk=c-x-d*t; double m=mag(sk);
    if(m==0.)return 0.;
    double w=.2*l*m;
    for(int j:ring)w=std::max(w,std::abs(dot(sk,p[j]-c)));
    return m*m/w;
 }
};
struct Cell{V x; double vol=0,det=0;};
struct Mesh{
 int ni;const V*p;const int *a,*v,*o,*n,*row,*list;
 vector<Cell> cells;vector<double> initial;
 std::unordered_map<int,vector<Face>> cuts;
 vector<Face> faces(int id,int omit=-1){
   vector<Face> L;L.reserve(row[id+1]-row[id]+3);
   for(int i=row[id];i<row[id+1];i++){
      int f=list[i]; if(f==omit)continue;
      auto h=cuts.find(f);
      if(h==cuts.end())L.emplace_back(f,vector<int>(v+a[f],v+a[f+1]),p);
      else for(const Face& q:h->second)L.push_back(q);
   }
   return L;
 }
 Cell geometry(int id,const vector<Face>&L)const{
    V mean,r;double vol=0.,A=0,B=0,C=0,D=0,E=0,F=0,W=0,N=0;
    for(const auto&f:L)mean=mean+f.c;
    mean=mean/L.size();
    for(const auto&f:L){
       V q=f.c-mean,s=f.s;
       double w=dot(q,s)*(o[f.f]==id?1.:-1.);
       r=r+q*(.75*w);vol+=w;
       if(f.f>=ni)continue;
       A+=s.x*s.x;B+=s.x*s.y;C+=s.x*s.z;D+=s.y*s.y;E+=s.y*s.z;F+=s.z*s.z;W+=mag(s);N++;
    }
    double det=std::abs(A*(D*F-E*E)-B*(B*F-C*E)+C*(B*E-C*D))*std::pow(N/W,6)/8.;
    return {mean+r/vol,vol/3.,det};
 }
 Cell at(int id){
   if(!cells[id].vol){cells[id]=geometry(id,faces(id));initial[id]=cells[id].vol;}
   return cells[id];
 }
 bool concave(int id,const vector<Face>&L)const{
    for(const Face&f:L){
       V u=f.s*((o[f.f]==id?1.:-1.)/mag(f.s));
       for(const Face&g:L)if(&g!=&f){
          V d=g.c-f.c;
          if(dot(d,u)>-1.0e-6*mag(d))return true;
       }
    }
    return false;
 }
 bool safe(int id,const vector<Face>&L,Cell before,Cell after,size_t added=2){
   for(size_t j=0;j+added<L.size();j++){
     auto &u=L[j];int f=u.f;
     if(f>=ni)return false;
     bool lo=o[f]==id;Cell b=at(lo?n[f]:o[f]);
     V x=lo?after.x:b.x,y=lo?b.x:after.x;
     V x0=lo?before.x:b.x,y0=lo?b.x:before.x;
     double wt=0,prev=0;
     if(!(u.quality(p,x,y,wt)<3.495))return false;
     if(wt<.050001){
        u.quality(p,x0,y0,prev);
        if(wt<std::min(.050001,prev))return false;
     }
     auto jump=[&](Cell c){return std::max(c.vol/b.vol,b.vol/c.vol);};
     if(jump(after)>std::max(19.999,jump(before)))return false;
     if(!u.tets(p,x,y,0.) && u.tets(p,x0,y0,0.))return false;
   }
   return true;
 }
 bool fan(int f,int newID,V*dst,int*result,double vlim){
   int l=o[f],r=n[f],sz=a[f+1]-a[f];const int *t=v+a[f];
   if(sz<3 || sz>12)return false;
   Cell u=at(l),w=at(r);
   Face src(f,vector<int>(t,t+sz),p);
   bool weak=u.det<.001||w.det<.001;
   bool failed=!src.tets(p,u.x,w.x,0);if(!weak && !failed)return false;
   auto left=faces(l),right=faces(r);
   
   left=faces(l,f);right=faces(r,f);
   V avg;
   for(int i=0;i<sz;++i)avg=avg+p[t[i]];
   avg=avg/sz;
   V d=w.x-u.x;
   V crossing=u.x+d*(dot(src.s,src.c-u.x)/dot(src.s,d));
   double best=1e80;Cell bu,bw;vector<Face> win;int mask=0;V winner;
   vector<V> tries{avg,src.c,(avg+crossing)*.5,avg*.8+crossing*.2,crossing,src.c*.75+crossing*.25,src.c*.25+crossing*.75};
   V N=src.s/mag(src.s);double D=dot(N,d);
   for(int k=0;k<sz;k++){
      V pt=p[t[k]];double dz=dot(pt-avg,N);
      for(double b:{.22,.46,.69})tries.push_back(avg+(pt-avg)*b);
   }
   for(double beta:{0.,.5,1.}){
     V pt=avg+(crossing-avg)*beta;
     for(double z:{-.04,.04,-.1,.1,-.22,.22})tries.push_back(pt+N*(D*z));
   }
   // Project the radial triangle vertex into both half spaces and the
   // cone required for the section between the two cell centres.
   for(double cs:{.43,.35})for(V initial:{avg,crossing}){
     V x=initial;
     for(int it=0;it<22;it++){
       bool moved=false;
       for(int k=0;k<sz;k++){
          V a=p[t[k]],b=p[t[(k+1)%sz]],edge=b-a;
          for(int which=0;which<3;which++){
            V S=cross(edge,x-a);
            V g=which==0?a-u.x:which==1?w.x-a:d-S*(cs*mag(d)/std::max(1.e-40,mag(S)));
            double err=(which==2?0.:.063*dot(S,d))-dot(g,S);
            if(err<=0)continue;
            if(which!=2)g=g-d*.063;
            V deriv=cross(g,edge);
            x=x+deriv*(1.08*err/std::max(1.e-60,dot(deriv,deriv)));moved=true;
          }
       }
       if(!moved||mag(x-avg)>2.*std::sqrt(mag(src.s)))break;
     }
     tries.push_back(x);
   }
   for(int i=0;i<sz;i++)for(int j=i+2;j<sz&&j-i<sz-1;j++){
        V h=(p[t[i]]+p[t[j]])*.5;
        tries.push_back(h);tries.push_back(h*.7+avg*.3);
     }
     for(V mid:tries){
     dst[newID]=mid;
     vector<Face> fan;
     for(int k=0;k<sz;k++){
       Face piece(f,{t[k],t[(k+1)%sz],newID},p);
       if(dot(piece.s,src.s)<.002*dot(src.s,src.s))break;
       fan.push_back(piece);
     }
     
     auto probe=[&](const vector<Face>&parts,int bits){
       for(const auto &h:parts){left.push_back(h);right.push_back(h);}
       Cell U=geometry(l,left),W=geometry(r,right);
       double dv=std::max(std::abs(U.vol/u.vol-1),std::abs(W.vol/w.vol-1));
       bool valid=dv<=vlim && std::abs(U.vol/initial[l]-1.)<=vlim && std::abs(W.vol/initial[r]-1.)<=vlim && std::max(U.vol/W.vol,W.vol/U.vol)<19.99 && U.det>=std::min(.001001,u.det*.9999) && W.det>=std::min(.001001,w.det*.9999);
       double sk=0,wt=1;
       if(valid)for(const auto &h:parts){
         double b=0,s=h.quality(p,U.x,W.x,b);
         if(!(b>=.050001 && s<3.49 && mag(h.s)>.86*h.area && h.tets(p,U.x,W.x,1e-8*mag(h.s)*mag(W.x-U.x)))){valid=false;break;}
         sk=std::max(sk,s);wt=std::min(wt,b);
       }
       double detBonus=0.;
       if(weak){
          if(u.det<.001)detBonus+=U.det>=.001?80:4.*std::log(U.det/u.det);
          if(w.det<.001)detBonus+=W.det>=.001?80:4.*std::log(W.det/w.det);
          if(!failed&&detBonus<.8)valid=false;
       }
       double rank=sk+12*dv+.035/wt+(weak?.5:3.)*parts.size()-detBonus;
       for(auto&h:parts)if(dot(h.s,W.x-U.x)<.424*mag(h.s)*mag(W.x-U.x))rank+=1.5;
       if(valid && rank<best && safe(l,left,u,U,parts.size()) && safe(r,right,w,W,parts.size())){
           best=rank;win=parts;bu=U;bw=W;winner=mid;mask=bits;
       }
       left.resize(left.size()-parts.size(),src);right.resize(right.size()-parts.size(),src);
     };
     if(sz>=4){
       vector<Face> parts;
       int key[12][12]={};
       for(int i=0;i<sz;i++){
         vector<int> piece{newID,t[i]};
         for(int j=1;j<=std::min(6,sz-2);j++){
            piece.push_back(t[(i+j)%sz]);
            Face h(f,piece,p);double wt=0;
            if(dot(h.s,src.s)>.008*dot(src.s,src.s) && mag(h.s)>.86*h.area &&
              h.quality(p,u.x,w.x,wt)<3.65 && wt>.025 && h.tets(p,u.x,w.x,-1.e-5*mag(h.s)*mag(w.x-u.x))){
                parts.push_back(h);key[i][j]=int(parts.size());
            }
         }
       }
       for(int i=0;i<sz;i++)for(int j=i+2;j<sz&&j-i<sz-1;j++){
         int a=key[i][j-i],b=key[j][sz-j+i];
         if(a&&b)probe({parts[a-1],parts[b-1]},(1<<i)|(1<<j));
       }
       if(mask==0||win.size()>2||weak)for(int i=0;i<sz;i++)for(int j=i+1;j<sz;j++)if(key[i][j-i])for(int k=j+1;k<sz;k++){
         int b=key[j][k-j],c=key[k][sz-k+i];
         if(b&&c)probe({parts[key[i][j-i]-1],parts[b-1],parts[c-1]},(1<<i)|(1<<j)|(1<<k));
       }
     }
     if((int)fan.size()!=sz || (!weak && win.size()==2))continue;
     probe(fan,(1<<sz)-1);
     // Merge sectors only when the normal, both fans and relative volume agree.
     // Test individual corners first, then all nonconflicting pairs.
     unsigned int allowed=0;
     for(int i=0;i<sz;i++){
       Face quad(f,{t[i],t[(i+1)%sz],t[(i+2)%sz],newID},p);
       if(mag(quad.s)<.97*quad.area)continue;
       double wt=0.;
       if(quad.quality(p,u.x,w.x,wt)>3.6 || wt<.03 || !quad.tets(p,u.x,w.x,0.))continue;
       bool ok=true;
       for(int j=0;j<4;j++){
         V a=p[quad.ring[j]],b=p[quad.ring[(j+1)%4]];
         if(dot(src.s,cross(a-quad.c,b-quad.c))<=0)ok=false;
       }
       if(ok)allowed|=1<<((i+1)%sz);
     }
     for(unsigned skip=allowed;skip>0;skip=(skip-1)&allowed){
       if((skip&(skip>>1)) || ((skip&1)&&(skip&(1<<(sz-1)))))continue;
       int count=sz-__builtin_popcount(skip);
       if(count<3 || (!win.empty() && count>int(win.size())))continue;
       vector<Face> groups;
       for(int k=0;k<sz;k++)if(!(skip&(1<<k))){
         int b=(k+1)%sz;
         if(skip&(1<<b))groups.emplace_back(f,vector<int>{t[k],t[b],t[(k+2)%sz],newID},p);
         else groups.push_back(fan[k]);
       }
       probe(groups,((1<<sz)-1)^skip);
     }
   }
   if(!mask)return false;
   dst[newID]=winner;result[0]=-2;result[1]=mask;
   cuts.emplace(f,std::move(win));cells[l]=bu;cells[r]=bw;
   return true;
 }
 bool attempt(int f,bool wasA,bool wasB,int *result,double vlim){
   int l=o[f],r=n[f],sz=a[f+1]-a[f];
   Cell u=at(l),w=at(r);
   auto left=faces(l,f),right=faces(r,f);
   const int* t=v+a[f];
   Face src(f,vector<int>(t,t+sz),p);
   if(src.tets(p,u.x,w.x,0))return false;
   double best=1e10;Cell bu,bw;int m=-1,q=-1;
   auto split=[&](int i,int j){
     vector<int> b(t+j,t+sz);b.insert(b.end(),t,t+i+1);
     return std::array<Face,2>{Face(f,vector<int>(t+i,t+j+1),p),Face(f,std::move(b),p)};
   };
   for(int i=0;i<sz;i++)for(int j=i+2;j<sz && j-i<=sz-2;j++){
     auto z=split(i,j);
     bool valid=true;
     for(const auto &h:z){
        if(!(dot(h.s,src.s)>.05*dot(src.s,src.s))||mag(h.s)<.91*h.area){valid=false;break;}
        int b=h.ring.size();
        for(int k=0;k<b;k++){
          V c=p[h.ring[k]],d=p[h.ring[(k+1)%b]];
          if(dot(cross(c-h.c,d-h.c),src.s)<=1.e-8*dot(src.s,src.s)){valid=false;break;}
        }
        if(!valid)break;
     }
     if(!valid)continue;
     for(const auto &h:z){left.push_back(h);right.push_back(h);}
     Cell U=geometry(l,left),W=geometry(r,right);
     double dv=std::max(std::abs(U.vol/u.vol-1),std::abs(W.vol/w.vol-1));
     double ratio=std::max(U.vol/W.vol,W.vol/U.vol);
     valid=dv<=vlim && std::abs(U.vol/initial[l]-1.)<=vlim && std::abs(W.vol/initial[r]-1.)<=vlim && ratio<19.99 && U.det>=std::min(.001001,u.det*.9999) && W.det>=std::min(.001001,w.det*.9999);
     double sk=0,wt=1;
     if(valid)for(const auto &h:z){
       double b=0,s=h.quality(p,U.x,W.x,b);
       if(!(b>=.050001 && s<3.49 && h.sound(p) && h.tets(p,U.x,W.x,1e-8*mag(h.s)*mag(W.x-U.x)))){valid=false;break;}
       sk=std::max(sk,s);wt=std::min(wt,b);
     }
     double rank=sk+12*dv+.08/wt;
     if(valid && rank<best && (wasA||!concave(l,left)) && (wasB||!concave(r,right)) && safe(l,left,u,U) && safe(r,right,w,W)){
        best=rank;m=i;q=j;bu=U;bw=W;
     }
     left.resize(left.size()-2,src);right.resize(right.size()-2,src);
   }
   if(m<0)return false;
   auto pair=split(m,q);cuts.emplace(f,vector<Face>{pair[0],pair[1]});result[0]=m;result[1]=q;
   cells[l]=bu;cells[r]=bw;return true;
 }
};
extern "C" __declspec(dllexport) int partition(int ni,int nc,int np,V*p,const int*a,const int*v,const int*o,const int*n,const int*row,const int*list,const int*level,const unsigned char*bad,int count,const int*query,int*result,double limit)try{
  Mesh M{ni,p,a,v,o,n,row,list,vector<Cell>(nc),vector<double>(nc),{}};
  for(int i=0;i<count;i++){
    int f=query[i];
    if(f<0||f>=ni)return -2;
    int l=o[f],r=n[f];
    if(level[l]==1||level[r]==1)continue;
    M.fan(f,np+i,p,result+2*i,limit);
  }
  return int(M.cuts.size());
}catch(...){return -1;}
