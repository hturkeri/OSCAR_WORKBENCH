#include "../../review16/src/multi.cpp"
// Feasible normal displacement intervals for each candidate common base.
// A move is transactional over the full point star and both cells of each facet.
struct Move{int id;V delta; double ratio;};
struct Item{int id;Cell old,now;vector<Face> before,after;};
extern "C" __declspec(dllexport) int projectTet(int ni,int nc,V*p,const int*a,const int*v,const int*o,const int*n,const int*row,const int*list,const int*level,const int*ix,const int*fan,int count,const int*query,int*status)try{
 Mesh m{ni,p,a,v,o,n,row,list,vector<Cell>(nc),{}};
 int kept=0;
 for(int qi=0;qi<count;qi++){
    int target=query[qi];
    if(target>=ni||level[o[target]]<=1||level[n[target]]<=1)continue;
    Cell left=m.at(o[target]),right=m.at(n[target]);
    Face src(target,vector<int>(v+a[target],v+a[target+1]),p);
    if(src.tets(p,left.x,right.x,0.))continue;
    V N=src.s/mag(src.s);double scale=mag(src.s)*mag(left.x-right.x);
    int size=src.ring.size();
    vector<Move> proposals;
    for(int k:src.ring){
       if(ix[k]==ix[k+1])continue;
       double L=1.e9;
       bool safe=true;
       for(int j=ix[k];j<ix[k+1];j++){
          int f=fan[j];if(f>=ni || level[o[f]]==1 || level[n[f]]==1){safe=false;break;}
          for(int t=a[f];t<a[f+1];t++)if(v[t]==k){
             L=std::min({L,mag(p[k]-p[v[t==a[f]?a[f+1]-1:t-1]]),mag(p[k]-p[v[t+1==a[f+1]?a[f]:t+1]])});
          }
       }
       if(!safe||!(L>0))continue;
       auto value=[&](int base,int j,int sign,double step){
          auto point=[&](int h){
             int id=src.ring[h%size];return id==k?p[id]+N*step:p[id];
          };
          V A=point(base),B=point(base+j),C=point(base+j+1);
          V d=sign==1?A-left.x:right.x-A;
          return dot(cross(B-A,C-A),d);
       };
       double lo0=-.33*L,hi0=.33*L;
       // Linearise the area-weighted fan centre; verify the full geometry at commit.
       V orig=p[k];double step=L*.0002;
       p[k]=orig+N*step;
       Face changed(target,src.ring,p);
       p[k]=orig;
       for(int j=0;j<size;j++)for(int sign:{1,-1}){
          auto proxy=[&](V centre,double displacement){
             int a=src.ring[j],b=src.ring[(j+1)%size];
             V A=p[a]+N*(a==k?displacement:0),B=p[b]+N*(b==k?displacement:0);
             return dot(cross(A-centre,B-centre),sign>0?centre-left.x:right.x-centre);
          };
          double t=proxy(src.c,0),change=proxy(changed.c,step)-t;
          if(std::abs(change)<1e-15*scale){if(t<=1e-8*scale)lo0=hi0;continue;}
          double bound=step*(1.e-7*scale-t)/change;
          if(change>0)lo0=std::max(lo0,bound);else hi0=std::min(hi0,bound);
       }
       for(int base=0;base<size;base++){
          double lo=lo0,hi=hi0;
          for(int j=1;j<size-1 && lo<hi;j++)for(int sign:{1,-1}){
              double t=value(base,j,sign,0.);
              double delta=value(base,j,sign,L)-t;
              if(std::abs(delta)<1e-10*scale){if(t<=1e-8*scale)lo=hi;continue;}
              double h=L*(1e-7*scale-t)/delta;
              if(delta>0)lo=std::max(lo,h);else hi=std::min(hi,h);
          }
          if(lo>=hi)continue;
          double d=std::min(hi,std::max(lo,0.));
          if(d==0)continue;
          for(double r:{1.07,1.54,2.6}){
             double h=std::clamp(d*r,.978*lo+.022*hi,.022*lo+.978*hi);
             if(std::abs(d)<.02*L)h=std::clamp(d*r,lo*.998+hi*.002,lo*.002+hi*.998);
             bool repeat=false;
             for(auto &z:proposals)if(z.id==k&&mag(z.delta-N*h)<.001*L)repeat=true;
             if(!repeat)proposals.push_back({k,N*h,std::abs(h)/L});
          }
       }
    }
    std::sort(proposals.begin(),proposals.end(),[](Move a,Move b){return a.ratio<b.ratio;});
    int tries=0;
    for(auto option:proposals){
       if(++tries>12)break;
       int k=option.id;vector<int> cells;
       for(int j=ix[k];j<ix[k+1];j++){int f=fan[j];cells.push_back(o[f]);cells.push_back(n[f]);}
       std::sort(cells.begin(),cells.end());cells.erase(std::unique(cells.begin(),cells.end()),cells.end());
       vector<Item> data;bool ok=true;
       for(int c:cells){
          auto before=m.faces(c);
          for(const auto &face:before)if(face.f>=ni){ok=false;break;}
          if(!ok)break;
          data.push_back({c,m.at(c),{},std::move(before),{}});
       }
       if(!ok)continue;
       V orig=p[k];p[k]=orig+option.delta;
       for(auto& c:data){
          c.after=m.faces(c.id);c.now=m.geometry(c.id,c.after);
          if(!(std::abs(c.now.vol/c.old.vol-1.)<=.125) || c.now.det<std::min(.00101,.99999*c.old.det) ||
            (m.concave(c.id,c.after) && !m.concave(c.id,c.before))){
             ok=false;break;
          }
       }
       if(ok)for(auto& c:data){
          for(int t=0;t<int(c.after.size());t++){
             auto &f=c.after[t],&g=c.before[t];int b=f.f;bool low=o[b]==c.id;
             int neighbor=low?n[b]:o[b];Cell A=m.at(neighbor),B=A;
             for(auto&d:data)if(d.id==neighbor){B=d.now;break;}
             V l=low?c.now.x:B.x,r=low?B.x:c.now.x;
             double wt=0;
             if(!(f.quality(p,l,r,wt)<3.497 && wt>.050001) || std::max(c.now.vol/B.vol,B.vol/c.now.vol)>std::max(19.999,std::max(c.old.vol/A.vol,A.vol/c.old.vol)) || mag(f.s)<.8*f.area){
                ok=false;break;
             }
             if(!f.tets(p,l,r,1.e-9*mag(f.s)*mag(l-r))){
               V tmp=p[k];p[k]=orig;
               bool healthy=g.tets(p,low?c.old.x:A.x,low?A.x:c.old.x,0.);
               p[k]=tmp;if(healthy||b==target){ok=false;break;}
             }
          }
          if(!ok)break;
       }
       if(!ok){p[k]=orig;continue;}
       for(auto&d:data)m.cells[d.id]=d.now;
       status[qi]=k;kept++;break;
    }
 }
 return kept;
}catch(...){return -1;}
