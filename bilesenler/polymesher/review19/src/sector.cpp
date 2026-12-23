#include "mesh.hpp"
#include <utility>
using E=std::pair<int,int>;
static vector<int> border(const vector<Face>&fs){
 vector<E> e;
 for(auto&f:fs){
   int l=f.ring.back();
   for(int k:f.ring){auto q=std::find(e.begin(),e.end(),E(k,l));
     if(q!=e.end())e.erase(q);else e.emplace_back(l,k);l=k;
   }
 }
 if(e.size()<3)return {};
 vector<int> r;int k=e.front().first;
 while(!e.empty()){
   auto q=std::find_if(e.begin(),e.end(),[&](E t){return t.first==k;});
   if(q==e.end()||std::find(r.begin(),r.end(),k)!=r.end())return {};
   r.push_back(k);k=q->second;e.erase(q);
 }
 if(k!=r.front())return {};
 return r;
}
static int corners(const Face&f,const V*p){
 int n=f.ring.size(),bad=0;
 for(int i=0;i<n;i++){
   V a=p[f.ring[i]]-p[f.ring[(i+n-1)%n]],b=p[f.ring[(i+1)%n]]-p[f.ring[i]];
   V t=cross(a,b);
   if(dot(t,f.s)<0 && mag(t)>.173648*mag(a)*mag(b)){
     bad++;if(mag(t)>.643*mag(a)*mag(b))bad+=2;
   }
 }
 return bad;
}
extern "C" __declspec(dllexport) int panels(int ni,int nc,int np,V*p,const int*a,const int*v,const int*o,const int*n,const int*row,const int*list,const int*level,int count,const int*start,const int*stop,const int*degree,int*edits,int stride,int options)try{
 Mesh m{ni,p,a,v,o,n,row,list,vector<Cell>(nc),vector<double>(nc),{}};
 int kept=0;
 for(int index=0;index<count;index++){
   int lo=start[index],hi=stop[index],l=o[lo],r=n[lo];
   if(level[l]==1||level[r]==1)continue;
   vector<Face> old;
   for(int i=lo;i<hi;i++){
     if(o[i]!=l||n[i]!=r)return -1;
     old.emplace_back(i,vector<int>(v+a[i],v+a[i+1]),p);
   }
   auto loop=border(old);int size=loop.size();
   if(size<3||size>11)continue;
   int center=-1,occ=0;
   for(auto&f:old)for(int j:f.ring)if(std::find(loop.begin(),loop.end(),j)==loop.end()){
     if(center==-1)center=j;
     if(j!=center)center=-2;
     ++occ;
   }
   if(center==-2 || (center>=0 && degree[center]!=occ))continue;
   Cell u=m.at(l),w=m.at(r);
   auto left=m.faces(l),right=m.faces(r);
   auto strip=[&](vector<Face>&fs){fs.erase(std::remove_if(fs.begin(),fs.end(),[&](auto&f){return f.f>=lo&&f.f<hi;}),fs.end());};
   int before=m.concave(l,left)+m.concave(r,right);
   strip(left);strip(right);
   V original=center<0?V{}:p[center];
   auto angle=[&](const Face&f,V d){return dot(f.s,d)/(mag(f.s)*mag(d));};
   auto price=[&](const vector<Face>&fs,V d){
     double s=0;
     for(auto&f:fs){
       double h=angle(f,d);
       s+=1.+.26*corners(f,p)+(h<.42262?1.2+4*(.42262-h):0.);
     }return s;
   };
   double best=price(old,w.x-u.x)+3.*before;Cell bu,bw;vector<Face> win;V where;
   auto test=[&](const vector<Face>&parts){
     if(parts.size()>old.size()||parts.size()+left.size()<4||parts.size()+right.size()<4)return;
     for(auto&f:parts){
       if(!(mag(f.s)>.84*f.area && angle(f,w.x-u.x)>.315 && f.tets(p,u.x,w.x,-1.e-4*mag(f.s)*mag(w.x-u.x))))return;
     }
     left.insert(left.end(),parts.begin(),parts.end());right.insert(right.end(),parts.begin(),parts.end());
     auto U=m.geometry(l,left),W=m.geometry(r,right);
     double dv=std::max(std::abs(U.vol/m.initial[l]-1.),std::abs(W.vol/m.initial[r]-1.));
     bool ok=dv<.055&&U.det>=std::min(u.det*.999999,.0010005)&&W.det>=std::min(w.det*.999999,.0010005)
        &&std::max(U.vol/W.vol,W.vol/U.vol)<=std::max(19.999,std::max(u.vol/w.vol,w.vol/u.vol));
     if(ok)for(auto&f:parts){
       double wt=0;
       if(!(f.quality(p,U.x,W.x,wt)<3.485 && wt>.05001 && f.tets(p,U.x,W.x,1.e-9*mag(f.s)*mag(W.x-U.x)))){ok=false;break;}
     }
     if(ok){
       int after=m.concave(l,left)+m.concave(r,right);
       double rank=price(parts,W.x-U.x)+3.*after+3*dv;
       if(after<=before && rank<best-1.e-6 && m.safe(l,left,u,U,parts.size()) && m.safe(r,right,w,W,parts.size())){
         best=rank;win=parts;bu=U;bw=W;where=center>=0?p[center]:V{};
       }
     }
     left.erase(left.end()-parts.size(),left.end());right.erase(right.end()-parts.size(),right.end());
   };
   Face whole(lo,loop,p);test({whole});
   if(win.empty()){
     for(int i=0;i<size;i++)for(int j=i+2;j<size&&j-i<size-1;j++){
       vector<int> tail(loop.begin()+j,loop.end());tail.insert(tail.end(),loop.begin(),loop.begin()+i+1);
       test({Face(lo,vector<int>(loop.begin()+i,loop.begin()+j+1),p),Face(lo,tail,p)});
     }
   }
   if(center>=0 && (win.empty()||win.size()>2)){
     V N=whole.s/mag(whole.s),d=w.x-u.x;double D=dot(d,N);
     V crosspt=u.x+d*(dot(whole.c-u.x,N)/D);
     vector<V> mids{original,whole.c,crosspt,(original+crosspt)*.5};
     if(options>0){
        for(int j:loop)for(double a:{.32})mids.push_back(original+(p[j]-original)*a);
     }
     if(options>0)for(double z:{-.03,.03,-.075,.075,-.15,.15,-.24,.24})mids.push_back(original+N*(D*z));
     for(V pos:mids){if(win.size()==2 && best<=5.75)break;
       p[center]=pos;
       vector<Face> bank;int key[12][12]={};
       for(int i=0;i<size;i++){
          vector<int> piece{center,loop[i]};
          for(int j=1;j<size && j<=5;j++){
            piece.push_back(loop[(i+j)%size]);
            Face h(lo,piece,p);double wt=0;
            if(dot(h.s,whole.s)>.002*dot(whole.s,whole.s) && mag(h.s)>.84*h.area &&
              h.quality(p,u.x,w.x,wt)<3.55&&wt>.047&&h.tets(p,u.x,w.x,0.)){
                bank.push_back(h);key[i][j]=int(bank.size());
            }
          }
       }
       for(int bits=1;bits<(1<<size);bits++){
          int k=__builtin_popcount(bits);
          if(k<2||k>int(old.size()))continue;
          if(k==2&&((bits&(bits>>1))||((bits&1)&&(bits>>(size-1)))))continue;
          int b=__builtin_ctz(bits),last=b;vector<Face> parts;
          for(int j=b+1;j<=b+size;j++)if(bits&(1<<(j%size))){
            int t=key[last][j-last];if(!t)break;
            parts.push_back(bank[t-1]);last=j;
          }
          if(int(parts.size())==k)test(parts);
       }
     }
     p[center]=original;
   }
   if(win.empty())continue;
   if(center>=0)p[center]=where;
   int*mem=edits+index*stride;int len=1;
   for(auto&f:win){
     if(len+1+f.ring.size()>size_t(stride))return -2;
     mem[len++]=f.ring.size();
     for(int k:f.ring)mem[len++]=k;
   }
   mem[0]=len;
   m.cells[l]=bu;m.cells[r]=bw;
   m.cuts[lo]=std::move(win);for(int i=lo+1;i<hi;i++)m.cuts[i]={};
   kept++;
 }
 return kept;
}catch(...){return -3;}
