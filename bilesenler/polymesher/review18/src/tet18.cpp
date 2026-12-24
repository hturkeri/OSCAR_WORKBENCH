#include "../../review16/src/multi.cpp"
struct Node{int i; V base; double len;};
struct Local{int id; Cell old,now; vector<Face> fs; bool needs;};
struct Violation{int f=-1,g=-1,id=-1;double gap=-1e40;};
inline void uniqueIds(vector<int>&ls){
 std::sort(ls.begin(),ls.end());ls.erase(std::unique(ls.begin(),ls.end()),ls.end());
}
extern "C" __declspec(dllexport) int optimizeTets(int ni,int nc,V*p,const int*a,const int*v,const int*o,const int*n,const int*row,const int*list,const int*level,const int*ix,const int*fan,int count,const int*query,int*hits,int*logs,int mode,int rounds,double maxStep)try{
 Mesh M{ni,p,a,v,o,n,row,list,vector<Cell>(nc),{}};
 auto face=[&](int f){return Face(f,vector<int>(v+a[f],v+a[f+1]),p);};
 auto worst=[&](int id,const vector<Face>&fs){
  Violation w;
  for(auto&f:fs){
    V N=f.s*((o[f.f]==id?1.:-1.)/mag(f.s));
    for(auto&g:fs)if(f.f!=g.f){
      V t=g.c-f.c;double d=dot(t,N)/mag(t);
      if(d>w.gap)w={f.f,g.f,id,d};
    }
  }
  return w;
 };
 int ok=0;
 for(int qi=0;qi<count;qi++){

  int target=query[qi];if(target>=ni)continue;
  int id=o[target],other=n[target];
  if(level[id]==1 || level[other]==1)continue;
  Face src=face(target);Cell l=M.at(id),r=M.at(other);
  if(src.tets(p,l.x,r.x,0.))continue;
  vector<int> nodes=src.ring,cc;vector<Node> vars;
  for(int k:nodes){
    if(ix[k]==ix[k+1])continue;
    bool legal=true; double L=1e30;
    for(int j=ix[k];j<ix[k+1];j++){
      int f=fan[j];
      if(f>=ni || level[o[f]]==1 || level[n[f]]==1 || (!mode&&(level[o[f]]||level[n[f]]))){legal=false;break;}
      for(int t=a[f];t<a[f+1];t++)if(v[t]==k)
        L=std::min({L,mag(p[k]-p[v[t==a[f]?a[f+1]-1:t-1]]),mag(p[k]-p[v[t+1==a[f+1]?a[f]:t+1]])});
    }
    if(!legal||L<=0)continue;
    vars.push_back({k,p[k],L});
    for(int j=ix[k];j<ix[k+1];j++){int f=fan[j];cc.push_back(o[f]);cc.push_back(n[f]);}
  }
  if(vars.empty()){logs[0]++;continue;}
  uniqueIds(cc);vector<Local> data;
  bool good=true;
  for(int c:cc){
    auto F=M.faces(c);
    for(auto& f:F)if(f.f>=ni){good=false;break;}
    if(!good)break;
    bool needs=!M.concave(c,F);
    data.push_back({c,M.at(c),{},std::move(F),needs});
  }
  if(!good){logs[1]++;continue;}
  auto restore=[&](){for(auto&k:vars)p[k.i]=k.base;};

  int size=nodes.size();
  auto coord=[&](int j){return p[nodes[j%size]];};
  double scale=mag(src.s)*mag(l.x-r.x)/size;
  V normal=src.s/mag(src.s);
  vector<std::pair<double,int>> order;
  for(int i=0;i<size;i++){
     V base=coord(i);double cost=0;
     for(int j=1;j<size-1;j++){
        V t=cross(coord(i+j)-base,coord(i+j+1)-base);
        cost+=std::max({0.,dot(t,l.x-base),dot(t,base-r.x)});
     }
     order.emplace_back(cost,i);
  }
  std::sort(order.begin(),order.end());
  for(auto candidate:order){
   restore();good=true;int base=candidate.second;
   V L=l.x,R=r.x;
   double eps=scale*1.e-4;
   for(int it=0;it<rounds;it++){
      Face H=face(target);
      if(it>0 && (it%3==0||H.tets(p,L,R,eps*.01))){
         L=M.geometry(id,M.faces(id)).x;R=M.geometry(other,M.faces(other)).x;
         if(H.tets(p,L,R,eps*.01))break;
      }
      double low=eps;int ai=-2,bi=0,ci=0,sg=1;
      auto add=[&](int a,int b,int c){
        V A=a<0?H.c:coord(a),B=coord(b),C=coord(c);
        V t=cross(B-A,C-A);
        double q=dot(t,A-L),s=dot(t,R-A);
        if(std::min(q,s)<low){
           low=std::min(q,s);ai=a;bi=b;ci=c;sg=q<s?1:-1;
        }
      };
      for(int i=0;i<size;i++)add(-1,i,i+1);
      for(int i=1;i<size-1;i++)add(base,base+i,base+i+1);
      if(ai==-2)break;
      V A=ai<0?H.c:coord(ai),B=coord(bi),C=coord(ci);
      V d=sg>0?A-L:R-A;
      V gb=cross(C-A,d),gc=cross(d,B-A),ga=cross(B-A,C-A)*sg-gb-gc;
      vector<V> ds;double denom=0;
      for(auto &k:vars){
         V g=ai<0?ga/size:(k.i==nodes[ai%size]?ga:V{});
         if(k.i==nodes[bi%size])g=g+gb;
         if(k.i==nodes[ci%size])g=g+gc;
         double wn=mode==1?.035:(mode==2?1.:.25);
         V step=(normal*((1.-wn)*dot(g,normal))+g*wn)*(k.len*k.len);
         if(mag(p[k.i]-k.base)>.999*maxStep*k.len && dot(step,p[k.i]-k.base)>0)step={};
         denom+=dot(g,step);ds.push_back(step);
      }
      if(!(denom>1.e-50))break;
      double kappa=(eps-low)*(mode==3?1.045:1.25)/denom;
      for(int j=0;j<int(vars.size());j++){
        auto k=vars[j];V d=p[k.i]-k.base+ds[j]*kappa;
        if(mag(d)>maxStep*k.len)d=d*(maxStep*k.len/mag(d));
        p[k.i]=k.base+d;
      }
   }
   if(!face(target).tets(p,L,R,0.)){logs[2]++;restore();continue;}
  for(auto&c:data){
     auto F=M.faces(c.id);c.now=M.geometry(c.id,F);
     if(c.needs && M.concave(c.id,F)){good=false;logs[6]++;break;}
     if(!(std::abs(c.now.vol/c.old.vol-1.)<.10 && c.now.det>=std::min(.0010001,.999999*c.old.det))){good=false;logs[3]++;break;}
  }
  if(good)for(auto&c:data){
     for(auto&g:c.fs){
       int f=g.f;bool lo=o[f]==c.id;int b=lo?n[f]:o[f];
       Cell A=M.at(b),B=A;
       for(auto&d:data)if(d.id==b){B=d.now;break;}
       V u=lo?c.now.x:B.x,r=lo?B.x:c.now.x;
       auto h=face(f);double wt=0;
       if(!(h.quality(p,u,r,wt)<3.494 && wt>.050001) || mag(h.s)<std::min(.8,mag(g.s)/g.area-1.e-7)*h.area ||
           std::max(c.now.vol/B.vol,B.vol/c.now.vol)>std::max(19.999,std::max(c.old.vol/A.vol,A.vol/c.old.vol))){
          good=false;logs[4]++;break;
       }
       if(!h.tets(p,u,r,1.e-10*mag(h.s)*mag(u-r))){
          vector<V> temp;for(auto&k:vars)temp.push_back(p[k.i]);
          restore();bool pass=g.tets(p,lo?c.old.x:A.x,lo?A.x:c.old.x,0.);
          for(int j=0;j<int(vars.size());j++)p[vars[j].i]=temp[j];
          if(pass||f==target){good=false;logs[5]++;break;}
       }
     }
     if(!good)break;
  }
  if(!good){restore();continue;}
  for(auto&c:data)M.cells[c.id]=c.now;
  hits[qi]=target;ok++;break;
  }
 }
 return ok;
}catch(...){return -1;}
