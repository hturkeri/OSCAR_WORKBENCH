#include "../../review16/src/multi.cpp"
// Find two high-leverage vertices in the supporting plane that is violated most.
// The coordinate solver only moves existing interior vertices.
extern "C" __declspec(dllexport) int probes(int ni,const V*p,const int*a,const int*v,const int*o,const int*n,const int*row,const int*list,int count,const int*query,int*verts,double*score)try{
 Mesh m{ni,p,a,v,o,n,row,list,{},{}};
 for(int i=0;i<count;i++){
    int id=query[i];
    auto fs=m.faces(id);
    const Face* best=nullptr;const Face* other=nullptr;
    double severe=-1;
    for(const auto&f:fs){
       V u=f.s*((o[f.f]==id?1.:-1.)/mag(f.s));
       for(const auto&g:fs)if(f.f!=g.f){
          V r=g.c-f.c;
          double d=dot(u,r)/mag(r);
          if(d>severe){best=&f;other=&g;severe=d;}
       }
    }
    score[i]=severe;
    if(!best||!other)return -1;
    V delta=best->c-other->c;
    double near=1.e50,far=-1.e50;
    for(int k:best->ring){
       double r=dot(p[k]-best->c,delta);
       if(r<near){near=r;verts[2*i]=k;}
       if(r>far){far=r;verts[2*i+1]=k;}
    }
 }
 return 0;
}catch(...){return -1;}
