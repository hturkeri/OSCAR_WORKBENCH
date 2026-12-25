// Sparse wall-to-core traversal for deep swept meshes. Resolve split-quad
// diagonals by the same unique matching rule used in layers.py.
#include <algorithm>
#include <utility>
#include <vector>
using namespace std;
#include "index.hpp"
extern "C" __declspec(dllexport) int trace(int np,int nc,int nf,int ni,int depth,int count,
    const int* a,const int* v,const int* o,const int* n,const unsigned char* wall,int* stack)try{
    Incidence cf(nc);
    vector<int> todo,after;
    vector<char> active(nc);
    vector<int> lev(np,-1);
    for(int i=0;i<nf;i++){
        if(o[i]<0||o[i]>=nc||a[i+1]-a[i]<3)return -1;
        cf.count(o[i]);
        if(i<ni){
            if(n[i]<0||n[i]>=nc)return -1;
            cf.count(n[i]);
        }
        for(int j=a[i];j<a[i+1];j++)if(v[j]<0||v[j]>=np)return -1;
        if(wall[i]){
            if(!active[o[i]])todo.push_back(o[i]),active[o[i]]=1;
            for(int j=a[i];j<a[i+1];j++)lev[v[j]]=0;
        }
    }
    cf.prepare();
    for(int i=0;i<nf;i++){
        cf.add(o[i],i);if(i<ni)cf.add(n[i],i);
    }
    cf.finish();
    vector<int> deg(np),link(np,-1);
    const int width=depth+1;
    int size=0;
    for(int t=0;t<np;t++)if(!lev[t]){
        if(size>=count)return -1;
        stack[width*size++]=t;
    }
    if(size!=count)return -1;
    using Pair=pair<int,int>;
    vector<Pair> edges,candidates;
    for(int k=0;k<depth;k++){
        edges.clear();after.clear();
        for(int c:todo)for(int i:cf[c]){
            if(i<ni){
                int nb=o[i]==c?n[i]:o[i];
                if(!active[nb])after.push_back(nb),active[nb]=2;
                if(active[nb]==1&&nb<c)continue;
            }
            for(int j=a[i];j<a[i+1];j++){
                int x=v[j],y=v[j+1==a[i+1]?a[i]:j+1];
                if(lev[x]==k&&lev[y]<0)edges.emplace_back(x,y);
                if(lev[y]==k&&lev[x]<0)edges.emplace_back(y,x);
            }
        }
        // Do not traverse already swept cells back towards the wall.
        for(int c:todo)active[c]=3;
        for(int c:after)active[c]=1;
        todo.swap(after);
        sort(edges.begin(),edges.end());
        edges.erase(unique(edges.begin(),edges.end()),edges.end());
        for(auto [x,y]:edges)lev[y]=k+1,link[x]=link[y]=-1;
        for(int pass=0;pass<20&&!edges.empty();pass++){
            candidates.clear();
            for(auto [x,y]:edges)deg[x]++,deg[y]++;
            for(auto e:edges)if(deg[e.first]==1||deg[e.second]==1)candidates.push_back(e);
            for(auto [x,y]:edges)deg[x]=deg[y]=0;
            for(auto [x,y]:candidates)deg[x]++,deg[y]++;
            size_t old=edges.size();
            for(auto [x,y]:candidates)if(deg[x]==1&&deg[y]==1)link[x]=y,link[y]=x;
            for(auto [x,y]:candidates)deg[x]=deg[y]=0;
            edges.erase(remove_if(edges.begin(),edges.end(),[&](auto e){
                return link[e.first]>=0||link[e.second]>=0;}),edges.end());
            if(old==edges.size())break;
        }
        for(int i=0;i<count;i++){
            int x=stack[i*width+k],y=link[x];
            if(y<0||lev[y]!=k+1||link[y]!=x)return 0;
            stack[i*width+k+1]=y;
        }
    }
    return 1;
}catch(...){return -1;}
