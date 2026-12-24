#include "../../review16/src/multi.cpp"
// Local supporting-plane projection for shallow, isolated violations.
// A move is transactional over the full point star and both cells of each facet.
struct Move{int id;V delta; double ratio;};
struct Item{int id;Cell old,now;vector<Face> before,after;};
extern "C" __declspec(dllexport) int projectCore(int ni,int nc,V*p,const int*a,const int*v,const int*o,const int*n,const int*row,const int*list,const int*level,const int*ix,const int*fan,int count,const int*query,int*status)try{
 Mesh m{ni,p,a,v,o,n,row,list,vector<Cell>(nc),{}};
 int kept=0;
 for(int qi=0;qi<count;qi++){
    int id=query[qi];auto fs=m.faces(id);
    const Face* F=nullptr;const Face* G=nullptr;V N;double severe=-1.;
    for(const auto&f:fs){
       V u=f.s*((o[f.f]==id?1.:-1.)/mag(f.s));
       for(const auto&g:fs)if(f.f!=g.f){
          V r=g.c-f.c;double d=dot(u,r)/mag(r);
          if(d>severe){N=u;F=&f;G=&g;severe=d;}
       }
    }
    if(!F||severe < -1.e-6 || severe>.14)continue;
    vector<Move> proposals;
    V diff=G->c-F->c;double gap=dot(N,diff);
    for(int k:F->ring){
       if(ix[k]==ix[k+1])continue;
       double L=1e9;
       bool safe=true;
       for(int j=ix[k];j<ix[k+1];j++){
          int f=fan[j];if(f>=ni || level[o[f]] || level[n[f]]){safe=false;break;}
          for(int t=a[f];t<a[f+1];t++)if(v[t]==k){
             L=std::min({L,mag(p[k]-p[v[t==a[f]?a[f+1]-1:t-1]]),mag(p[k]-p[v[t+1==a[f+1]?a[f]:t+1]])});
          }
       }
       if(!safe||L<=0)continue;
       V orig=p[k];double h=L*.0001;p[k]=orig+N*h;
       Face ff(F->f,F->ring,p),gg(G->f,G->ring,p);
       V b=ff.s*((o[F->f]==id?1.:-1.)/mag(ff.s));
       double D=(dot(gg.c-ff.c,b)-gap)/h;p[k]=orig;
       if(std::abs(D)<.001)continue;
       double step=-(gap*1.1+mag(diff)*.00012)/D;
       if(std::abs(step)<.15*L)proposals.push_back({k,N*step,std::abs(step)/L});
    }
    std::sort(proposals.begin(),proposals.end(),[](Move a,Move b){return a.ratio<b.ratio;});
    int tries=0;
    for(auto option:proposals){
       if(++tries>3)break;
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
          if(!(std::abs(c.now.vol/c.old.vol-1.)<=.04) || c.now.det<std::min(.00101,.99999*c.old.det) ||
            (m.concave(c.id,c.after) && (c.id==id || !m.concave(c.id,c.before)))){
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
             if(!(f.quality(p,l,r,wt)<3.49 && wt>.050001) || std::max(c.now.vol/B.vol,B.vol/c.now.vol)>std::max(19.999,std::max(c.old.vol/A.vol,A.vol/c.old.vol)) || mag(f.s)<.8*f.area){
                ok=false;break;
             }
             if(!f.tets(p,l,r,1.e-9*mag(f.s)*mag(l-r))){
               V tmp=p[k];p[k]=orig;
               bool healthy=g.tets(p,low?c.old.x:A.x,low?A.x:c.old.x,0.);
               p[k]=tmp;if(healthy){ok=false;break;}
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
