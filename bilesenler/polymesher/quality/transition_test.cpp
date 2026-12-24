// Native fixture adapter for the cropped Review19/20 transition region.
#include "engine.hpp"
#include <cassert>
#include <fstream>
#include <iostream>
using namespace unified;
template<class T> static std::vector<T> read(std::ifstream& f,int count){
    assert(count>=0 && count<100000000);
    std::vector<T> v(count);
    f.read(reinterpret_cast<char*>(v.data()),count*sizeof(T));
    assert(f);
    return v;
}

int main(int argc,char** argv) {
    assert(argc==2);
    std::ifstream file(argv[1],std::ios::binary);
    auto h=read<int>(file,5);
    auto pts=read<Point>(file,h[0]);
    auto levels=read<int>(file,h[1]);
    auto o=read<int>(file,h[2]),n=read<int>(file,h[3]);
    auto a=read<int>(file,h[2]+1),v=read<int>(file,h[4]);
    FaceList faces;
    for(int i=0;i<h[2];++i)faces.push_back(FaceView(v.data()+a[i],a[i+1]-a[i]));
    auto r=optimize({h[1],faces,o,n,levels,pts});
    std::cout<<"hot "<<r.hot<<" -> "<<r.remaining<<" tet "<<r.badTet<<" -> "<<r.afterTet
             <<" splits "<<r.split<<" core "<<r.projected<<" tet moves "<<r.tets
             <<" det moves "<<r.determinant<<" merged "<<r.merged<<" relax "<<r.relaxed<<std::endl;
    assert(r.hot>0 && r.remaining<r.hot && r.afterTet<=r.badTet);
    assert(r.points.size()==pts.size());
    for(size_t i=0;i<o.size();++i){
        if(i<n.size() && levels[o[i]]!=1 && levels[n[i]]!=1)continue;
        for(int k:faces[i]){
            auto p=pts[k],q=r.points[k];
            assert(p.x==q.x && p.y==q.y && p.z==q.z);
        }
        if(i>=n.size() && !r.faces.empty()){
            size_t j=i-n.size()+r.neighbour.size();
            assert(r.owner[j]==o[i] && FaceView(r.faces[j])==FaceView(faces[i]));
        }
    }
    std::cout<<"PASS transition sample, protected points and exterior faces\n";
}
