#include "multi.cpp"
extern "C" __declspec(dllexport) int scan(int ni,int nc,const V*p,const int*a,const int*v,const int*o,const int*n,const int*row,const int*list,const int*level,unsigned char*bad,unsigned char*flags)try{
  Mesh M{ni,p,a,v,o,n,row,list,vector<Cell>(nc),{}};
  #pragma omp parallel for schedule(static)
  for(int i=0;i<nc;i++){
      if(level[i]<1)continue;
      auto F=M.faces(i);
      M.cells[i]=M.geometry(i,F);
      bad[i]=M.concave(i,F);
  }
  #pragma omp parallel for schedule(static)
  for(int f=0;f<ni;f++){
      int l=o[f],r=n[f];if(!level[l] || !level[r] || level[l]==level[r])continue;
      Face src(f,vector<int>(v+a[f],v+a[f+1]),p);
      flags[f]=!src.tets(p,M.cells[l].x,M.cells[r].x,0);
  }
  return 0;
}catch(...){return -1;}
