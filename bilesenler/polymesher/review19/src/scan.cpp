#include "../../review16/src/multi.cpp"
extern "C" __declspec(dllexport) int screen(int ni,int nc,const V*p,const int*a,const int*v,const int*o,const int*n,const int*row,const int*list,double*det,double*gap,double*angles,unsigned char*bad)try{
 Mesh M{ni,p,a,v,o,n,row,list,vector<Cell>(nc),{}};
 for(int id=0;id<nc;id++){
    auto fs=M.faces(id);auto c=M.geometry(id,fs);M.cells[id]=c;det[id]=c.det;
    double d=-1;
    for(auto&f:fs){
      V N=f.s*((o[f.f]==id?1.:-1.)/mag(f.s));
      for(auto&g:fs)if(f.f!=g.f){
        V r=g.c-f.c;double t=dot(r,N);
        if(t>=-1.e-6*mag(r))d=std::max(d,t/mag(r));
      }
    }
    gap[id]=d;
 }
 for(int f=0;f<ni;f++){
   Face src(f,vector<int>(v+a[f],v+a[f+1]),p);
   V x=M.cells[o[f]].x,y=M.cells[n[f]].x;
   double b=dot(src.s,y-x)/(mag(src.s)*mag(y-x));
   angles[f]=b<.51?std::acos(b)*57.29577951308232:0.;
   bad[f]=!src.tets(p,x,y,0.);
 }
 return 0;
}catch(...){return -1;}
