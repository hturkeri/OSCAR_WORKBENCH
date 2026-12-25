#include <vector>
#include <algorithm>
#include <cstdint>
// Check each changed polygon against every face in its point star.
// Common vertices must form a single chain of edges on both faces.
extern "C" __declspec(dllexport) int edges(int np,int nf,const int*a,const int*v,int count,const int*query,int*bad)try{
 std::vector<int> start(np+1,0);
 for(int t=0;t<count;t++)for(int z=a[query[t]];z<a[query[t]+1];z++)start[v[z]+1]=1;
 for(int z=0;z<a[nf];z++)if(start[v[z]+1])++start[v[z]+1];
 for(int k=0;k<np;k++)start[k+1]=start[k]+std::max(0,start[k+1]-1);
 std::vector<int> pos=start,fan(start.back());
 for(int f=0;f<nf;f++)for(int z=a[f];z<a[f+1];z++){
   int k=v[z];if(start[k]!=start[k+1])fan[pos[k]++]=f;
 }
 int failures=0;
 for(int t=0;t<count;t++){
   int f=query[t];
   for(int i=a[f];i<a[f+1] && bad[t]<0;i++)for(int u=start[v[i]];u<start[v[i]+1];u++){
     int g=fan[u];if(f==g)continue;
     int shared=0,edges=0;
     for(int j=a[f];j<a[f+1];j++){
       int k=std::find(v+a[g],v+a[g+1],v[j])-v;
       if(k==a[g+1])continue;
       ++shared;
       int other=v[j+1==a[f+1]?a[f]:j+1];
       if(other==v[k+1==a[g+1]?a[g]:k+1]||other==v[k==a[g]?a[g+1]-1:k-1])++edges;
     }
     if(shared>edges+1 || shared==a[g+1]-a[g] || shared==a[f+1]-a[f]){
       bad[t]=g;++failures;break;
     }
   }
 }
 return failures;
}catch(...){return -1;}
