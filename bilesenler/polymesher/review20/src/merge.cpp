#include "mesh.hpp"
#include <set>
#include <map>
#include <functional>
using Rings=vector<vector<int>>;
using Faces=vector<Face>;
using Edge=std::pair<int,int>;
static Edge key(int i,int j){return std::minmax(i,j);}
static vector<int> perimeter(const Faces&fs){
 std::map<int,int> next;std::set<Edge> edges;
 for(auto&f:fs){int j=f.ring.back();for(int k:f.ring){
    if(!edges.erase({k,j})&&!edges.emplace(j,k).second)return {};j=k;
 }}
 for(auto e:edges)if(!next.emplace(e).second)return {};
 vector<int> r;
 if(next.empty())return {};
 int j=next.begin()->first;
 while(next.count(j)){r.push_back(j);int q=next[j];next.erase(j);j=q;}
 if(!next.empty()||r.front()!=j)return {};
 for(auto&f:fs)for(int i:f.ring)if(std::find(r.begin(),r.end(),i)==r.end())return {};
 return r;
}
// Non-crossing dissections, anchored on the closing edge of each subpolygon.
static vector<Rings> partitions(const vector<int>&loop,int limit){
 int sz=loop.size();
 if(sz==2)return {Rings{}};
 if(limit<1)return {};
 vector<Rings> out;
 for(int mask=1;mask<(1<<(sz-2));mask++){
  vector<int> face{loop[0]};vector<Rings> parts(1);
  for(int i=1,j=0;i<sz;i++)if(i==sz-1 || (mask&(1<<(i-1)))){
    face.push_back(loop[i]);
    if(i>j+1){
      auto sub=partitions(vector<int>(loop.begin()+j,loop.begin()+i+1),limit-1);
      vector<Rings> more;
      for(auto&x:parts)for(auto&y:sub)if(x.size()+y.size()<size_t(limit)){
         more.push_back(x);more.back().insert(more.back().end(),y.begin(),y.end());
      }
      parts.swap(more);
    }j=i;
  }
  for(auto&r:parts){r.push_back(face);out.push_back(std::move(r));}
 }
 return out;
}
struct Stat{
 int tet=0,angle=0,conc=0,warp=0;
 double excess=0;
};
static double cosine(const Face&f,V d){return dot(f.s,d)/(mag(f.s)*mag(d));}
static Stat stats(const Faces&fs,const V*p,V x,V y){
 Stat z;
 for(auto&f:fs){
    z.tet+=!f.tets(p,x,y,0.);
    double c=cosine(f,y-x);
    z.angle+=c<=.42261826174;z.excess+=std::max(0.,.42262-c);
    z.conc+=!f.sound(p);z.warp+=mag(f.s)<.8*f.area;
 }return z;
}
extern "C" __declspec(dllexport) int mergepairs(int ni,int nc,V*p,const int*a,const int*v,const int*o,const int*n,const int*row,const int*list,const int*lv,const int*flag,int num,const int*start,const int*stop,int*edits,int*counts,int stride,int limit,double maxdv)try{
 Mesh m{ni,p,a,v,o,n,row,list,vector<Cell>(nc),vector<double>(nc),{}};
 int kept=0;
 std::set<Edge> all;
 // A single perimeter polygon cannot introduce a diagonal. In this mode
 // there is no need to index every edge of a full-size production mesh.
 for(int i=0;limit>1 && i<ni;i++){
    int k=v[a[i+1]-1];for(int j=a[i];j<a[i+1];j++){all.insert(key(k,v[j]));k=v[j];}
 }
 std::map<int,vector<Rings>> patterns;
 for(int h=0;h<num;h++){
    int lo=start[h],hi=stop[h],l=o[lo],r=n[lo];
    if(m.cuts.count(lo)||m.cuts.count(lo+1))continue;
    if(lv[l]==1||lv[r]==1||!flag[l]||!flag[r])continue;
    Faces old;
    for(int i=lo;i<hi;i++)old.emplace_back(i,vector<int>(v+a[i],v+a[i+1]),p);
    auto loop=perimeter(old);int sz=loop.size();
    if(sz<4||sz>8)continue;
    auto L=m.faces(l),R=m.faces(r);
    Cell u=m.at(l),w=m.at(r);
    int cl=m.concave(l,L),cr=m.concave(r,R);
    auto base=stats(old,p,u.x,w.x);
    bool primary=false;
    if((!primary||(!base.angle&&!base.tet&&u.det>.001&&w.det>.001))&&lo+1==hi)continue;
    counts[0]++;
    auto strip=[&](Faces&z){z.erase(std::remove_if(z.begin(),z.end(),[&](auto&f){return f.f>=lo&&f.f<hi;}),z.end());};
    strip(L);strip(R);
    std::set<Edge> allowed;
    for(auto&f:old){int j=f.ring.back();for(int k:f.ring){allowed.insert(key(j,k));j=k;}}
    if(!patterns.count(sz)){
       vector<int> r;for(int i=0;i<sz;i++)r.push_back(i);
       patterns[sz]=partitions(r,limit);
    }
    double best=0;Cell bu,bw;Faces win;
    auto tryone=[&](const Rings&pattern){
       int delta=int(pattern.size())-int(old.size());
       if(delta>=0)return;
       if(L.size()+pattern.size()<4||R.size()+pattern.size()<4)return;
       Faces trial;
       for(auto row:pattern){
         int j=loop[row.back()];
         for(auto&k:row){k=loop[k];if(!allowed.count(key(j,k))&&all.count(key(j,k)))return;j=k;}
         trial.emplace_back(lo,std::move(row),p);
         auto&f=trial.back();if(!(mag(f.s)>.75*f.area&&cosine(f,w.x-u.x)>.24))return;
       }
       auto aL=L,aR=R;
       aL.insert(aL.end(),trial.begin(),trial.end());aR.insert(aR.end(),trial.begin(),trial.end());
       Cell U=m.geometry(l,aL),W=m.geometry(r,aR);
       double dv=std::max(std::abs(U.vol/m.initial[l]-1.),std::abs(W.vol/m.initial[r]-1.));
       if(!(dv<maxdv&&U.det>=std::min(u.det*.97,.001001)&&W.det>=std::min(w.det*.97,.001001)))return;
       if(std::max(U.vol/W.vol,W.vol/U.vol)>std::max(19.99,std::max(u.vol/w.vol,w.vol/u.vol)))return;
       counts[1]++;
       for(auto&f:trial){
         double wt=0;
         if(!(f.quality(p,U.x,W.x,wt)<3.495&&wt>.05001))return;
       }
       counts[2]++;
       Stat T=stats(trial,p,U.x,W.x);
       if(T.tet>base.tet||T.angle>base.angle||T.conc>base.conc||T.warp>base.warp||T.excess>base.excess+.0001)return;
       if(T.tet||T.angle||delta>=0)return;
       counts[3]++;
       int nl=m.concave(l,aL),nr=m.concave(r,aR);
       if(nl>cl||nr>cr)return;
       int heals=(u.det<.001&&U.det>=.001)+(w.det<.001&&W.det>=.001);
       double score=10*(base.tet-T.tet)+7*(base.angle-T.angle)+8*heals+4*(cl+cr-nl-nr)+2*(base.conc-T.conc)+6*(base.excess-T.excess)-.85*delta-.7*dv;
       if(delta>=0&&!(heals||T.tet<base.tet||T.angle<base.angle||nl<cl||nr<cr||T.conc<base.conc))return;
       if(score<=best)return;
       counts[4]++;
       if(!m.safe(l,aL,u,U,trial.size())||!m.safe(r,aR,w,W,trial.size()))return;
       best=score;bu=U;bw=W;win=trial;
    };
    for(auto&t:patterns[sz])tryone(t);
    if(win.empty())continue;
    int *out=edits+h*stride,len=1;
    for(auto&f:win){
       if(len+1+f.ring.size()>size_t(stride))return -1;
       out[len++]=f.ring.size();int j=f.ring.back();for(int k:f.ring){out[len++]=k;if(limit>1)all.insert(key(j,k));j=k;}
    }
    out[0]=len;m.cells[l]=bu;m.cells[r]=bw;
    m.cuts[lo]=win;for(int k=lo+1;k<hi;k++)m.cuts[k]={};
    kept++;
 }
 return kept;
}catch(...){return -2;}
