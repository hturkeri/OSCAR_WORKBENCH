#define PM_UNIFIED 1
#if !defined(_WIN32) && !defined(__declspec)
#define __declspec(attribute)
#endif
#define PM_MESH_FINISH 1
// In-memory final pass. No Python, subprocesses, case paths or external repair DLLs.
#include "native.hpp"
#include <algorithm>
#include <array>
#include <cstdint>
#include <cmath>
#include <limits>
#include <cstdio>
#include <functional>
#include <set>
#include <map>
#include <numeric>
#include <tuple>
#include <stdexcept>
#include <utility>
#include "../pm_ofcheck.hpp"

namespace meshfinish {
using ofc::V;
using ofc::mag;
using ofc::dot;
using ofc::cross;
using Ring=vector<int>;
namespace traceKernel {
#include "../review15/src/trace.cpp"
}
namespace projection {
#undef PM_UNIFIED
#define project finalProject
#include "../review15/src/convex.cpp"
#undef project
#define PM_UNIFIED 1
}
namespace patchKernel {
#include "../review15/src/patch.cpp"
}
namespace junctionKernel {
#include "../review15/src/junction.cpp"
}

static void check(bool valid,const char* reason) {
    if(!valid)throw std::runtime_error(reason);
}

static vector<int> columns(const Mesh& m,int& count) {
    count=0;
    if(!m.depth)return {};
    check(m.depth>0 && m.depth<=100,"unsupported depth");
    vector<unsigned char> wall(m.nf()),seen(m.np());
    int f=m.ni();
    for(size_t i=0;i<m.counts.size();++i) {
        for(int j=0;j<m.counts[i];++j,++f)if(m.walls[i]){
            wall[f]=1;
            for(int k=m.off[f];k<m.off[f+1];++k)seen[m.nodes[k]]=1;
        }
    }
    count=std::accumulate(seen.begin(),seen.end(),0);
    check(count>0 && count<=m.np()/(m.depth+1),"incomplete wall columns");
    Ring stack(size_t(count)*(m.depth+1));
    int ok=traceKernel::trace(m.np(),m.nc,m.nf(),m.ni(),m.depth,count,m.off.data(),m.nodes.data(),
                              m.owner.data(),m.neighbour.data(),wall.data(),stack.data());
    check(ok==1,"incomplete column mapping");
    return stack;
}

static bool joinBoundary(Ring& x,const Ring& y,const vector<V>& p) {
    Ring common;
    for(int i:x)if(std::find(y.begin(),y.end(),i)!=y.end())common.push_back(i);
    if(common.size()!=2)return false;
    int a=common[0],b=common[1];
    auto next=[](const Ring& loop,int i){
        return loop[(std::find(loop.begin(),loop.end(),i)-loop.begin()+1)%loop.size()];
    };
    if(next(x,a)!=b)std::swap(a,b);
    if(next(x,a)!=b || next(y,b)!=a)return false;
    Ring z;
    auto chain=[&](const Ring& loop,int first){
        size_t start=std::find(loop.begin(),loop.end(),first)-loop.begin();
        for(size_t i=0;i+1<loop.size();++i)z.push_back(loop[(start+i)%loop.size()]);
    };
    chain(x,b);chain(y,a);
    V e=p[b]-p[a],normal{};
    double span=0,area=0;
    for(int k:z){
        V r=p[k]-p[a],w=cross(e,r);
        if(mag(w)>area){normal=w;area=mag(w);}
        span=std::max(span,mag(r));
    }
    if(!(area>0))return false;
    normal=(1./area)*normal;
    int sign=0;
    for(size_t i=1;i<z.size();++i){
        if(i==x.size()-1)continue;
        V d=p[z[i]]-p[a];
        if(std::abs(dot(d,normal))>1.e-10*span)return false;
        double side=dot(cross(e,d),normal)*(i<x.size()-1?1.:-1.);
        if(!side || side*sign<0)return false;
        sign=side>0?1:-1;
    }
    x=std::move(z);
    return true;
}

static Ring ring(const Mesh& m,int f){
    return Ring(m.nodes.begin()+m.off[f],m.nodes.begin()+m.off[f+1]);
}
// Cancel opposite half-edges; accept only a single directed perimeter with
// every original vertex. Anchor at the original first point for reproducibility.
static Ring outline(const Mesh& m,int start,int end){
    std::set<std::pair<int,int>> edges;
    std::set<int> vertices;
    for(int f=start;f<end;++f){
        int a=m.nodes[m.off[f+1]-1];
        for(int k=m.off[f];k<m.off[f+1];++k){
            int b=m.nodes[k];
            vertices.insert(b);
            if(!edges.erase({b,a})&&!edges.emplace(a,b).second)return {};
            a=b;
        }
    }
    if(edges.size()!=vertices.size()||vertices.size()>32)return {};
    std::map<int,int> next;
    for(auto e:edges)if(!next.emplace(e).second)return {};
    Ring z;
    int k=m.nodes[m.off[start]];
    while(next.count(k)){
        z.push_back(k);int b=next.at(k);next.erase(k);k=b;
    }
    if(!next.empty()||z.empty()||z.front()!=k)return {};
    return z;
}
static void join(Mesh& m,const vector<V>& p,Stats& stats) {
    std::map<int,Ring> edits;
    int f=m.ni();
    for(int& count:m.counts){
        std::map<int,Ring> groups;
        int last=f+count;
        for(;f<last;++f)groups[m.owner[f]].push_back(f);
        for(auto& group:groups){
            auto& ids=group.second;
            if(ids.size()<2)continue;
            for(int i:ids)if(!edits.count(i)){
                Ring x=ring(m,i);
                for(int j:ids)if(i<j && !edits.count(j) && joinBoundary(x,ring(m,j),p)){
                    edits[i]=x;edits[j]={};--count;++stats.boundary;
                }
            }
        }
    }
    for(int i=0,end;i<m.ni();i=end){
        end=i+1;
        while(end<m.ni() && m.owner[end]==m.owner[i] && m.neighbour[end]==m.neighbour[i])++end;
        if(end==i+1)continue;
        auto z=outline(m,i,end);
        if(z.size()<3)continue;
        edits[i]=std::move(z);
        for(int j=i+1;j<end;++j)edits[j]={};
        stats.joined+=end-i-1;
    }
    if(edits.empty())return;
    int nf=m.nf(),ni=m.ni(),out=0;
    // Members of the same boundary group need not be consecutive. A longer
    // replacement loop must never overwrite a face still awaiting its turn.
    Ring nodes;
    nodes.reserve(m.nodes.size());
    for(int i=0;i<nf;++i){
        auto it=edits.find(i);
        if(it!=edits.end()&&it->second.empty())continue;
        int begin=m.off[i],end=m.off[i+1];
        m.off[out]=int(nodes.size());
        if(it==edits.end()){
            nodes.insert(nodes.end(),m.nodes.begin()+begin,m.nodes.begin()+end);
        }else nodes.insert(nodes.end(),it->second.begin(),it->second.end());
        m.owner[out]=m.owner[i];
        if(i<ni)m.neighbour[out]=m.neighbour[i];
        ++out;
    }
    m.nodes.swap(nodes);
    m.off.resize(out+1);m.off[out]=int(m.nodes.size());m.owner.resize(out);
    m.neighbour.resize(ni-stats.joined);
}

static void validate(const Mesh& m) {
    check(m.nc>0 && !m.counts.empty() && m.walls.size()==m.counts.size() &&
          m.owner.size()>=m.neighbour.size() && m.off.size()==m.owner.size()+1 &&
          m.off.front()==0 && size_t(m.off.back())==m.nodes.size() &&
          m.owner.size()+m.neighbour.size()<2147483647,"invalid CSR");
    long long total=m.ni();
    for(int n:m.counts){check(n>=0,"negative patch size");total+=n;}
    check(total==m.nf(),"patch mismatch");
    for(int f=0;f<m.nf();++f){
        check(m.owner[f]>=0 && m.owner[f]<m.nc && m.off[f]>=0 && m.off[f+1]-m.off[f]>=3,"bad face");
        if(f<m.ni())check(m.owner[f]<m.neighbour[f]&&m.neighbour[f]<m.nc,"bad neighbour");
    }
    for(int k:m.nodes)check(k>=0 && k<m.np(),"bad point");
}

static vector<Ring> boundary(const Mesh& m) {
    vector<Ring> result;
    int f=m.ni();
    for(int n:m.counts){
        Ring ids(m.nodes.begin()+m.off[f],m.nodes.begin()+m.off[f+n]);f+=n;
        std::sort(ids.begin(),ids.end());
        ids.erase(std::unique(ids.begin(),ids.end()),ids.end());
        result.push_back(std::move(ids));
    }
    return result;
}

static void split(Mesh& m,vector<V>& p,const vector<V>& orig,const Ring& stack,Stats& stats){
    int nf=m.nf(),ni=m.ni();
    int reserve=std::max(40000,nf/32);
    size_t capacity=m.nodes.size()+std::max(200000,6*reserve);
    check(capacity<2147483647 && nf<2147483647-reserve,"split capacity exceeded");
    m.off.resize(nf+reserve+1);
    m.nodes.resize(capacity);
    m.owner.resize(nf+reserve);
    m.neighbour.resize(nf+reserve);
    int info[10]={};
    int rc=patchKernel::remesh(m.np(),nf,ni,m.nc,p.data(),m.off.data(),m.nodes.data(),m.owner.data(),
        m.neighbour.data(),m.depth,stack.data(),stats.columns,m.counts.data(),int(m.counts.size()),info,
        nf+reserve,int(capacity),orig.data(),&m.parent);
    check(!rc && info[0]>=m.nc && info[1]>0 && info[1]<=nf+reserve && info[2]>=0 &&
        info[2]<=info[1] && size_t(info[3])<=capacity && size_t(info[0])==m.parent.size(),"column subdivision");
    m.nc=info[0];m.owner.resize(info[1]);m.neighbour.resize(info[2]);m.off.resize(info[1]+1);
    m.nodes.resize(info[3]);stats.split+=info[4]+info[6];
    validate(m);
}

Stats finish(Mesh& m) {
    validate(m);
    Stats stats;
    m.parent.resize(m.nc);
    std::iota(m.parent.begin(),m.parent.end(),0);
    vector<V> p;
    p.reserve(m.np());
    for(auto x:m.points)p.push_back({x.x,x.y,x.z});
    auto orig=p;
    auto exterior=boundary(m);
    auto stack=columns(m,stats.columns);
    join(m,p,stats);
    validate(m);
    auto project=[&](int steps){
        int rc=projection::finalProject(m.np(),m.nf(),m.ni(),m.nc,p.data(),m.off.data(),m.nodes.data(),
            m.owner.data(),m.neighbour.data(),steps,.8,.0002,stack.data(),stats.columns,m.depth,steps<0?orig.data():nullptr);
        check(rc>=0,"projection failed");
        return rc;
    };
    int remaining=project(150);
    if(!(m.depth>8 && remaining>256)){
        for(int pass=0;pass<2 && remaining;++pass){
            split(m,p,orig,stack,stats);
            remaining=project(-1);
        }
    }
    for(int attempt=0;attempt<2 && remaining<=256;++attempt) {
        Ring patch;
        for(int i=0;i<int(m.counts.size());++i)patch.insert(patch.end(),m.counts[i],i);
        int counts[10]={};
        int rc=junctionKernel::junction(m.np(),m.nf(),m.ni(),m.nc,p.data(),m.off.data(),m.nodes.data(),
            m.owner.data(),m.neighbour.data(),m.depth,stack.data(),stats.columns,orig.data(),.8,counts,patch.data());
        check(!rc,"junction failed");
        remaining=counts[2];
        if(attempt || remaining || !counts[8] || counts[8]>256 || !m.depth)break;
        // A convex layer can still fail two-sided tetrahedral decomposition.
        // Retry only when subdivision actually changed the column topology.
        int old=m.nc;
        split(m,p,orig,stack,stats);
        if(m.nc==old)break;
        remaining=project(-1);
    }
    stats.remaining=remaining;
    validate(m);
    check(exterior==boundary(m),"patch vertices changed");
    for(auto& ids:exterior)for(int k:ids)check(mag(p[k]-orig[k])==0,"boundary point moved");
    for(int i=0;i<stats.columns;++i){
        for(int j=1;j<=m.depth;++j){
            int k=i*(m.depth+1)+j,a=stack[k-1],b=stack[k];
            V before=orig[b]-orig[a],after=p[b]-p[a];
            double tol=(j==1?.05:.12)+1e-9;
            check(mag(before)>0 && dot(before,after)>=(1.-tol)*dot(before,before)
                && std::abs(mag(after)/mag(before)-1.)<=tol,"layer step out of bounds");
        }
    }
    for(int k=0;k<m.np();++k){
        check(std::isfinite(p[k].x)&&std::isfinite(p[k].y)&&std::isfinite(p[k].z),"nonfinite coordinate");
        if(mag(p[k]-orig[k])>0)stats.projected++;
        m.points[k]={p[k].x,p[k].y,p[k].z};
    }
    return stats;
}
}
