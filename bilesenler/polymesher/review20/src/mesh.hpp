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
    if(!(dn>.34215*l*mag(s)))return 100;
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
     if(!(u.quality(p,x,y,wt)<3.498))return false;
     auto cs=[&](V d){return dot(d,u.s)/mag(d);};
     if(cs(y-x)<std::min(.423*mag(u.s),cs(y0-x0)-.0005*mag(u.s)))return false;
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

};
