// Use the same finite volume calculations as 16, with a variable number of faces.
#include "../../review16/src/multi.cpp"
#include <numeric>
struct Join{
 int a,b,s,t;
 vector<int> ring;
 double rank;
};
static bool stitch(const Face&A,const Face&B,Join& j) {
 const auto& a=A.ring;const auto& b=B.ring;
 int m=a.size(),n=b.size(),same=0,k=-1,l=-1;
 for(int i=0;i<m;i++)for(int h=0;h<n;h++)if(a[i]==b[h]){
   ++same;
   if(a[(i+1)%m]==b[(h+n-1)%n]){k=i;l=h;}
 }
 if(same!=2||k<0)return false;
 j.s=a[k];j.t=b[(l+n-1)%n];
 for(int u=1;u<=m;u++)j.ring.push_back(a[(k+u)%m]);
 for(int u=1;u<n-1;u++)j.ring.push_back(b[(l+u)%n]);
 return true;
}
static int corners(const Face&f,const V*p,double sine){
 int count=0; const auto& r=f.ring;int k=r.size();
 for(int j=0;j<k;j++){
   V a=p[r[j]]-p[r[(j+k-1)%k]],b=p[r[(j+1)%k]]-p[r[j]];
   if(dot(cross(a,b),f.s)<=0&&mag(cross(a,b))>sine*mag(a)*mag(b))count++;
 }
 return count;
}
extern "C" __declspec(dllexport) int reduceFaces(int ni,int nc,int np,const V*p,const int*a,const int*v,const int*o,const int*n,const int*row,const int*list,const int*level,int count,const int*start,const int*stop,int*history,int*degree,double limit,double sine)try{
 Mesh M{ni,p,a,v,o,n,row,list,vector<Cell>(nc),{}};
 vector<double> base(nc);int used=0;
 for(int index=0;index<count;index++){
   int lo=start[index],hi=stop[index];if(lo<0||hi>ni||lo+1>=hi)return -2;
   int l=o[lo],r=n[lo];
   if(level[l]==1||level[r]==1)continue;
   vector<Face> set;
   for(int f=lo;f<hi;f++){
      if(o[f]!=l||n[f]!=r)return -3;
      set.emplace_back(f,vector<int>(v+a[f],v+a[f+1]),p);
   }
   auto left=M.faces(l),right=M.faces(r);
   auto erase=[&](vector<Face>&L){
      L.erase(std::remove_if(L.begin(),L.end(),[&](const Face&f){return f.f>=lo && f.f<hi;}),L.end());
   };
   bool wasL=M.concave(l,left),wasR=M.concave(r,right);
   erase(left);erase(right);
   Cell u=M.at(l),w=M.at(r);
   if(!base[l])base[l]=u.vol;
   if(!base[r])base[r]=w.vol;
   while(set.size()>=2){
     vector<Join> pairs;
     for(int i=0;i<int(set.size());i++)for(int j=i+1;j<int(set.size());j++){
       const Face &A=set[i],&B=set[j];double z=dot(A.s,B.s)/(mag(A.s)*mag(B.s));
       if(z<.62)continue;
       Join h{i,j,0,0,{},1.-z};
       if(!stitch(A,B,h)||degree[h.s]<=3||degree[h.t]<=3)continue;
       pairs.push_back(std::move(h));
     }
     std::stable_sort(pairs.begin(),pairs.end(),[](const Join&a,const Join&b){return a.rank<b.rank;});
     bool taken=false;
     for(const auto&h:pairs){
       int i=h.a,j=h.b;
       Face q(set[i].f,h.ring,p);
       // A merge must preserve the shared chain with all other faces of the pair.
       bool overlap=false;
       for(int k=0;k<int(set.size());k++)if(k!=i&&k!=j){
         auto &ring=set[k].ring;
         int shared=0,edges=0;
         for(int u=0;u<int(q.ring.size());u++){
           auto it=std::find(ring.begin(),ring.end(),q.ring[u]);
           if(it==ring.end())continue;
           ++shared;
           int h=it-ring.begin();
           if(ring[(h+ring.size()-1)%ring.size()]==q.ring[(u+1)%q.ring.size()])++edges;
         }
         if(shared>edges+1 || shared==int(q.ring.size()) || shared==int(ring.size()))overlap=true;
       }
       if(overlap)continue;
       if(!(mag(q.s)>.902*q.area) || corners(q,p,sine)>corners(set[i],p,sine)+corners(set[j],p,sine))continue;
       bool interior=true;
       for(size_t k=0;k<h.ring.size();k++){
          V a=p[h.ring[k]]-q.c,b=p[h.ring[(k+1)%h.ring.size()]]-q.c;
          if(dot(cross(a,b),q.s)<=1.e-7*dot(q.s,q.s)){interior=false;break;}
       }
       if(!interior)continue;
       vector<Face> joined=set;
       joined[i]=q;joined.erase(joined.begin()+j);
       auto L=left,R=right;L.insert(L.end(),joined.begin(),joined.end());R.insert(R.end(),joined.begin(),joined.end());
       if(L.size()<4||R.size()<4)continue;
       Cell U=M.geometry(l,L),W=M.geometry(r,R);
       if(!(std::abs(U.vol/base[l]-1.)<limit&&std::abs(W.vol/base[r]-1.)<limit))continue;
       if(U.det<std::min(.0010001,u.det)||W.det<std::min(.0010001,w.det))continue;
       if(std::max(U.vol/W.vol,W.vol/U.vol)>std::max(19.999,std::max(u.vol/w.vol,w.vol/u.vol)))continue;
       bool good=true;
       for(const Face&k:joined){
         double wt=0;
         if(!(k.quality(p,U.x,W.x,wt)<3.493 && wt>.05001 && k.tets(p,U.x,W.x,1.e-8*mag(k.s)*mag(U.x-W.x)))){good=false;break;}
       }
       if(!good)continue;
       bool newL=M.concave(l,L),newR=M.concave(r,R);
       if((!wasL&&newL)||(!wasR&&newR))continue;
       if(!M.safe(l,L,u,U,joined.size())||!M.safe(r,R,w,W,joined.size()))continue;
       history[2*used]=set[i].f;history[2*used+1]=set[j].f;used++;
       degree[h.s]--;degree[h.t]--;
       wasL=newL;wasR=newR;set.swap(joined);
       M.cells[l]=u=U;M.cells[r]=w=W;taken=true;
       break;
     }
     if(!taken)break;
   }
   if(int(set.size())!=hi-lo){
      M.cuts[lo]=set;
      for(int j=lo+1;j<hi;j++)M.cuts[j]={};
   }
 }
 return used;
}catch(...){return -1;}
