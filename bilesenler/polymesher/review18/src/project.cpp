#include "../../review16/src/multi.cpp"
struct Node{int i; V base; double len;};
struct Local{int id; Cell old,now; vector<Face> fs; bool needs;};
struct Violation{int f=-1,g=-1,id=-1;double gap=-1e40;};
inline void uniqueIds(vector<int>&ls){
 std::sort(ls.begin(),ls.end());ls.erase(std::unique(ls.begin(),ls.end()),ls.end());
}
extern "C" __declspec(dllexport) int repair(int ni,int nc,V*p,const int*a,const int*v,const int*o,const int*n,const int*row,const int*list,const int*level,const int*ix,const int*fan,int count,const int*query,int*hits,int*logs,int mode,int rounds,double maxStep)try{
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
  int id=query[qi];auto fs=M.faces(id);Violation w=worst(id,fs);
  if(w.gap< -1.e-6 || w.gap>.48)continue;
  vector<int> nodes,cc;
  for(const auto &f:fs)if(f.f==w.f||f.f==w.g)nodes.insert(nodes.end(),f.ring.begin(),f.ring.end());
  uniqueIds(nodes);vector<Node> vars;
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
    bool needs=c==id||!M.concave(c,F);
    data.push_back({c,M.at(c),{},std::move(F),needs});
  }
  if(!good){logs[1]++;continue;}
  auto restore=[&](){for(auto&k:vars)p[k.i]=k.base;};
  vector<V> dir(vars.size());
  for(int it=0;it<rounds;it++){
    Face F=face(w.f),G=face(w.g);
    auto gap=[&](const Face&F,const Face&G){
       V r=G.c-F.c;return dot(r,F.s)*((o[F.f]==w.id?1.:-1.)/mag(F.s));
    };
    double b=gap(F,G),norm2=0;
    V N=F.s/mag(F.s);
    for(int j=0;j<int(vars.size());j++){
      auto k=vars[j];V base=p[k.i];double h=k.len*1.e-5;
      bool first=std::find(F.ring.begin(),F.ring.end(),k.i)!=F.ring.end();
      bool second=std::find(G.ring.begin(),G.ring.end(),k.i)!=G.ring.end();
      if(!first&&!second){dir[j]={};continue;}
      auto slope=[&](V vec){
         p[k.i]=base+vec*h;
         double diff=gap(first?face(w.f):F,second?face(w.g):G);
         p[k.i]=base;return (diff-b)/h;
      };
      V grad=mode==2?V{slope({1,0,0}),slope({0,1,0}),slope({0,0,1})}:N*slope(N);
      dir[j]=grad*(k.len*k.len);
      if(mag(base-k.base)>.999*maxStep*k.len && dot(dir[j],base-k.base)<0)dir[j]={};
      norm2+=dot(dir[j],grad);
    }
    if(!(norm2>1.e-35))break;
    double alpha=(b*1.055+mag(G.c-F.c)*.00004)/norm2;
    for(int j=0;j<int(vars.size());j++){
      auto k=vars[j];V d=p[k.i]-k.base-dir[j]*alpha;
      if(mag(d)>maxStep*k.len)d=d*(maxStep*k.len/mag(d));
      p[k.i]=k.base+d;
    }
    w=worst(id,M.faces(id));
    if(w.gap>=-1.e-6)continue;
    for(auto&c:data)if(c.id!=id&&c.needs){
      auto q=worst(c.id,M.faces(c.id));if(q.gap>w.gap)w=q;
    }
    if(w.gap< -1.e-6)break;
  }
  if(w.gap>=-1.e-6){restore();logs[2]++;continue;}
  for(auto&c:data){
     auto F=M.faces(c.id);c.now=M.geometry(c.id,F);
     if(!(std::abs(c.now.vol/c.old.vol-1.)<.10 && c.now.det>=std::min(.0010001,.999999*c.old.det))){good=false;logs[3]++;break;}
  }
  if(good)for(auto&c:data){
     for(auto&g:c.fs){
       int f=g.f;bool lo=o[f]==c.id;int b=lo?n[f]:o[f];
       Cell A=M.at(b),B=A;
       for(auto&d:data)if(d.id==b){B=d.now;break;}
       V u=lo?c.now.x:B.x,r=lo?B.x:c.now.x;
       auto h=face(f);double wt=0;
       if(!(h.quality(p,u,r,wt)<3.494 && wt>.050001) || mag(h.s)<.8*h.area ||
           std::max(c.now.vol/B.vol,B.vol/c.now.vol)>std::max(19.999,std::max(c.old.vol/A.vol,A.vol/c.old.vol))){
          good=false;logs[4]++;break;
       }
       if(!h.tets(p,u,r,1.e-10*mag(h.s)*mag(u-r))){
          vector<V> temp;for(auto&k:vars)temp.push_back(p[k.i]);
          restore();bool pass=g.tets(p,lo?c.old.x:A.x,lo?A.x:c.old.x,0.);
          for(int j=0;j<int(vars.size());j++)p[vars[j].i]=temp[j];
          if(pass){good=false;logs[5]++;break;}
       }
     }
     if(!good)break;
  }
  if(!good){restore();continue;}
  for(auto&c:data)M.cells[c.id]=c.now;
  hits[qi]=id;ok++;
 }
 return ok;
}catch(...){return -1;}
