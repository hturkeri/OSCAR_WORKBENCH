#include "engine.hpp"
#include <cassert>
#include <iostream>
using namespace unified;

int main(){
    constexpr int n=4;
    auto node=[](int i,int j,int k){return i+(n+1)*(j+(n+1)*k);};
    auto cell=[](int i,int j,int k){return i+n*(j+n*k);};
    std::vector<Point> p;
    for(int k=0;k<=n;k++)for(int j=0;j<=n;j++)for(int i=0;i<=n;i++)
        p.push_back({double(i),double(j),double(k)});
    FaceList faces;
    std::vector<int> o,nb,level(n*n*n,0);
    int special=cell(1,1,1);
    for(int boundary=0;boundary<=1;boundary++)
      for(int k=0;k<n;k++)for(int j=0;j<n;j++)for(int i=0;i<n;i++){
        auto id=cell(i,j,k);
        auto add=[&](int other,std::vector<int> ring){
            if((other<0)!=bool(boundary))return;
            faces.push_back(ring);o.push_back(id);
            if(!boundary)nb.push_back(other);
        };
        int a=node(i,j,k),b=node(i+1,j,k),c=node(i+1,j+1,k),d=node(i,j+1,k);
        int e=node(i,j,k+1),f=node(i+1,j,k+1),g=node(i+1,j+1,k+1),h=node(i,j+1,k+1);
        if(i==0)add(-1,{a,e,h,d});
        if(j==0)add(-1,{a,b,f,e});
        if(k==0)add(-1,{a,d,c,b});
        if(id==special){add(id+1,{b,c,g});add(id+1,{b,g,f});}
        else add(i+1<n?id+1:-1,{b,c,g,f});
        add(j+1<n?id+n:-1,{d,h,g,c});
        add(k+1<n?id+n*n:-1,{e,f,g,h});
      }
    auto run=[&](){return optimize({int(level.size()),faces,o,nb,level,p});};
    auto m=run();
    assert(m.merged==1 && m.faces.size()+1==faces.size());
    assert(m.neighbour.size()+1==nb.size() && m.owner.size()+1==o.size());
    for(size_t i=nb.size();i<o.size();i++)assert(FaceView(m.faces[i-1])==FaceView(faces[i]) && m.owner[i-1]==o[i]);
    assert(!optimize({int(level.size()),m.faces,m.owner,m.neighbour,level,p}).changed());
    level[special]=1;
    assert(!run().changed());
    level[special]=level[special+1]=3;
    assert(run().merged==0);
    bool caught=false;
    o[0]=-1;
    try{run();}catch(const std::exception&){caught=true;}
    assert(caught);
    std::cout<<"PASS interior merge, boundary identity, repeat, first layer lock, invalid input\n";
}
