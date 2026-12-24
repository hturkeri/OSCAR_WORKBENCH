#define PM_UNIFIED 1
#if !defined(_WIN32) && !defined(__declspec)
#define __declspec(attribute)
#endif
#include "engine.hpp"
#include "kernels.hpp"
#include <climits>
#include <numeric>
#include <cstdio>

namespace unified {
using std::vector;
using std::size_t;
using Ring=vector<int>;
using Edits=std::map<int,vector<Ring>>;
static void require(bool valid,const char* msg) {
    if(!valid) throw std::runtime_error(msg);
}
static int checked(int rc) {
    require(rc>=0,"local optimization failed");
    return rc;
}
static void offsets(vector<int>& row,int n) {
    std::partial_sum(row.begin(),row.end(),row.begin());
    require(row.back()==n,"invalid adjacency");
}

// Build both incidence tables including the boundary. Its faces lock the
// entire point star in the original kernels. Do not infer layers from cell IDs.
struct Index {
    const FaceList& faces;
    const vector<int>& o;
    const vector<int>& n;
    int nc,ni,np;
    vector<int> a,row,list,ix,fan;
    Index(const Input& in,const Result& result):
      faces(result.faces.empty()?in.faces:result.faces),
      o(result.faces.empty()?in.owner:result.owner),
      n(result.faces.empty()?in.neighbour:result.neighbour),
      nc(in.cells),ni(int(n.size())),np(int(in.points.size())) {
        require(nc>0 && ni>=0 && np>0 && in.level.size()==size_t(nc),"invalid mesh dimensions");
        require(faces.size()==o.size() && n.size()<=o.size() &&
                o.size()+n.size()<INT_MAX && faces.nodeCount()<INT_MAX,"CSR exceeds kernel range");
        a.assign(faces.starts().begin(),faces.starts().end());
        row.assign(size_t(nc)+1,0);ix.assign(size_t(np)+1,0);
        for(int f=0;f<int(o.size());++f){
            require(o[f]>=0 && o[f]<nc && faces.faceSize(f)>=3,"invalid face or owner");
            ++row[o[f]+1];
            if(f<ni){
                require(n[f]>=0 && n[f]<nc && n[f]!=o[f],"invalid neighbour");
                ++row[n[f]+1];
            }
            for(int k:faces[f]){
                require(k>=0 && k<np,"invalid vertex");
                ++ix[k+1];
            }
        }
        offsets(row,int(o.size()+n.size()));offsets(ix,int(faces.nodeCount()));
        list.resize(row.back());fan.resize(ix.back());
        auto cells=row,points=ix;
        for(int f=0;f<int(o.size());++f){
            list[cells[o[f]]++]=f;
            if(f<ni)list[cells[n[f]]++]=f;
            for(int k:faces[f])fan[points[k]++]=f;
        }
        for(int c=0;c<nc;++c)require(row[c+1]-row[c]>=4,"incomplete cell");
    }
    bool edge(int i,int j) const {
        for(int k=ix[i];k<ix[i+1];k++){
            auto face=faces[fan[k]];int last=face.back();
            for(int v:face){
                if((last==i && v==j)||(last==j && v==i))return true;
                last=v;
            }
        }
        return false;
    }
};

template<class T> static vector<T> as(const vector<Point>& p) {
    vector<T> out;out.reserve(p.size());
    for(auto s:p)out.push_back({s.x,s.y,s.z});
    return out;
}
template<class T> static void update(Input& in,const vector<T>& p) {
    for(size_t j=0;j<p.size();++j) {
        auto v=p[j];
        require(std::isfinite(v.x)&&std::isfinite(v.y)&&std::isfinite(v.z),"invalid coordinates");
        in.points[j]={v.x,v.y,v.z};
    }
}

#define MESH_ARGS(g,p) (g).ni,(g).nc,(p).data(),(g).a.data(),(g).faces.nodes().data(),(g).o.data(),(g).n.data(),(g).row.data(),(g).list.data()
#define STAR_ARGS(g) in.level.data(),(g).ix.data(),(g).fan.data()
struct Metrics {
    vector<int> mask,bits;
    vector<double> volume,det;
    int defects=0,hot=0;
    Metrics(const Index& g,const Input& in):mask(g.nc),bits(g.ni),volume(g.nc),det(g.nc) {
        vector<int> flag(g.nc,1);
        auto p=as<transition20::V>(in.points);
        checked(transition20::measure(MESH_ARGS(g,p),flag.data(),volume.data(),det.data(),mask.data(),bits.data()));
        for(double v:volume)require(v>0 && std::isfinite(v),"degenerate input volume");
        for(int m:mask)hot+=(m==15);
        for(int b:bits)defects+=b&1;
    }
};

// Signed fan clearance from Review15L, evaluated only on failed faces.
static double clearance(const Index& g,const Input& in,int f) {
    using namespace transition20;
    auto pos=[&](int k){auto p=in.points[k];return V{p.x,p.y,p.z};};
    auto centre=[&](int c){
        V mid;int count=0;
        for(int i=g.row[c];i<g.row[c+1];++i)
            for(int k:g.faces[g.list[i]]){mid=mid+pos(k);++count;}
        return mid/count;
    };
    auto face=g.faces[f];
    V m,s;
    for(int k:face)m=m+pos(k);
    m=m/face.size();
    V l=m-centre(g.o[f]),r=centre(g.n[f])-m;
    int prev=face.back();double q=1.e300;
    for(int k:face){
        V t=cross(pos(prev)-m,pos(k)-m);
        q=std::min({q,dot(t,l),dot(t,r)});s=s+t;prev=k;
    }
    return q*face.size()/std::max(1.e-80,mag(s)*mag(l+r));
}

static void movePoints(Input& in,const Index& g,const Metrics& m,Result& r) {
    vector<int> cells,weak,tets;
    for(int c=0;c<g.nc;++c){
        if((m.mask[c]&8) && !in.level[c])cells.push_back(c);
        if((m.mask[c]&4) && m.det[c]>0. && in.level[c]!=1)weak.push_back(c);
    }
    for(int f=0;f<g.ni;++f)
        if((m.bits[f]&1) && in.level[g.o[f]]!=1 && in.level[g.n[f]]!=1)tets.push_back(f);
    vector<int> hits(std::max({cells.size(),weak.size(),tets.size()}),-1);
    if(!cells.empty()){
        auto p=as<core17::V>(in.points);
        r.projected=checked(core17::projectCore(MESH_ARGS(g,p),STAR_ARGS(g),int(cells.size()),cells.data(),hits.data()));
        update(in,p);
    }
    if(!tets.empty()){
        vector<std::pair<double,int>> order;
        for(int f:tets)order.emplace_back(clearance(g,in,f),f);
        std::sort(order.begin(),order.end());
        for(size_t i=0;i<order.size();++i)tets[i]=order[i].second;
        int log[16]={};
        auto p=as<tetra18::V>(in.points);
        r.tets=checked(tetra18::optimizeTets(MESH_ARGS(g,p),STAR_ARGS(g),int(tets.size()),tets.data(),hits.data(),log,1,16,.125));
        update(in,p);
    }
    if(!weak.empty()){
        int log[16]={};
        auto p=as<det19::V>(in.points);
        r.determinant=checked(det19::improveDet(MESH_ARGS(g,p),STAR_ARGS(g),int(weak.size()),weak.data(),hits.data(),log,1,1,.09));
        update(in,p);
    }
}

static void polishCore(Input& in,const Index& g,const Metrics& m,Result& r) {
    bool eligible=false;
    for(int c=0;c<g.nc;++c)if(!in.level[c] && (m.mask[c]&9)){eligible=true;break;}
    if(!eligible)return;
    auto p=as<core15::ofc::V>(in.points);
    checked(core15::project(g.np,int(g.o.size()),g.ni,g.nc,p.data(),g.a.data(),
                            g.faces.nodes().data(),g.o.data(),g.n.data(),45,.28,.0002,
                            nullptr,0,0,nullptr,in.level.data()));
    int moved=0;
    for(int k=0;k<g.np;++k){
        auto a=p[k];auto b=in.points[k];
        moved+=(a.x!=b.x || a.y!=b.y || a.z!=b.z);
    }
    if(moved){
        r.projected+=moved;
        update(in,p);
    }
}

// Restore a complete cell star when mixed stages introduce a defect.
// Recheck after restoration, as a neighbour may share only some vertices.
static void restoreStars(Input& in,const Index& g,const Metrics& before,const vector<Point>& original) {
    for(int pass=0;pass<6;++pass){
        Metrics now(g,in);
        vector<unsigned char> lock(g.nc);
        for(int c=0;c<g.nc;++c)
            if(std::abs(now.volume[c]/before.volume[c]-1.)>.175 ||
               (now.mask[c]&~before.mask[c]&4) || (now.mask[c]==15 && before.mask[c]!=15))lock[c]=1;
        for(int f=0;f<g.ni;++f)
            if(now.bits[f]&~before.bits[f]&(1|2|4|8|16|32))
                lock[g.o[f]]=lock[g.n[f]]=1;
        int count=0;
        for(int c=0;c<g.nc;++c)if(lock[c]){
            ++count;
            for(int i=g.row[c];i<g.row[c+1];++i)
                for(int k:g.faces[g.list[i]])in.points[k]=original[k];
        }
        if(!count)break;
        std::printf("[QUALITY core] local rollback pass=%d cells=%d\n",pass+1,count);
    }
}

// Roll back the vertices of a newly concave polygon before evaluating stars.
static void protectFaces(Input& in,const Index& g,const Metrics& before,const vector<Point>& original) {
    auto p=as<transition20::V>(in.points);
    for(int pass=0;pass<8;++pass){
        bool changed=false;
        for(int f=0;f<g.ni;++f){
            if(before.bits[f]&4)continue;
            auto face=g.faces[f];
            bool moved=false;
            for(int k:face){
                auto a=original[k];auto b=p[k];
                if(a.x!=b.x || a.y!=b.y || a.z!=b.z){moved=true;break;}
            }
            if(!moved || transition20::Face(f,face.vec(),p.data()).sound(p.data()))continue;
            for(int k:face){
                auto a=original[k];p[k]={a.x,a.y,a.z};
            }
            changed=true;
        }
        if(!changed)break;
    }
    update(in,p);
}

static void relaxTransitions(Input& in,const Index& g,const Metrics& m,Result& r) {
    vector<int> flag(g.nc,1),nodes;
    vector<unsigned char> seen(g.np);
    for(int c=0;c<g.nc;++c) {
        int mask=m.mask[c];
        if(mask!=15 && !((mask&2) && (mask&5) && in.level[c]>1))continue;
        flag[c]=2;
        for(int i=g.row[c];i<g.row[c+1];++i)
            for(int k:g.faces[g.list[i]])if(!seen[k]){
                nodes.push_back(k);seen[k]=1;
            }
    }
    if(nodes.empty())return;
    int log[16]={};
    auto p=as<transition20::V>(in.points);
    auto ref=p;
    r.relaxed=checked(transition20::relax(MESH_ARGS(g,p),in.level.data(),flag.data(),
        int(nodes.size()),nodes.data(),g.ix.data(),g.fan.data(),ref.data(),m.volume.data(),0,log));
    update(in,p);
}

static void rebuild(const Index& g,Result& r,const Edits& edits) {
    if(edits.empty())return;
    FaceList faces;
    vector<int> own,neigh;
    faces.reserve(g.o.size()+edits.size(),g.faces.nodeCount()+edits.size()*2);
    own.reserve(g.o.size()+edits.size());neigh.reserve(g.n.size()+edits.size());
    auto add=[&](int f,FaceView v){
        require(v.size()>=3,"empty child");
        faces.push_back(v);own.push_back(g.o[f]);if(f<g.ni)neigh.push_back(g.n[f]);
    };
    auto it=edits.begin();
    for(int f=0;f<int(g.o.size());++f){
        if(it==edits.end()||it->first!=f)add(f,g.faces[f]);
        else{
            require(f<g.ni,"boundary edit");
            for(const auto& ring:it->second)add(f,ring);
            ++it;
        }
    }
    require(it==edits.end(),"unknown edit");
    r.faces=std::move(faces);r.owner=std::move(own);r.neighbour=std::move(neigh);
}

static void splitCaps(const Input& in,const Index& g,const Metrics& m,Result& r) {
    vector<int> query;
    vector<unsigned char> concave(g.nc);
    for(int c=0;c<g.nc;++c)concave[c]=(m.mask[c]&8)!=0;
    for(int f=0;f<g.ni;++f) {
        int l=g.o[f],h=g.n[f];
        if((m.bits[f]&1) && g.faces.faceSize(f)>=4 && g.faces.faceSize(f)<=24 &&
           std::min(in.level[l],in.level[h])>1 && std::abs(in.level[l]-in.level[h])==1 &&
           (concave[l]||concave[h]))query.push_back(f);
    }
    if(query.empty())return;
    vector<int> cuts(2*query.size(),-1);
    auto p=as<layer16::V>(in.points);
    checked(layer16::layerPartition16(MESH_ARGS(g,p),in.level.data(),concave.data(),
                                      int(query.size()),query.data(),cuts.data(),.045));
    Edits edits;
    std::set<std::pair<int,int>> added;
    for(size_t k=0;k<query.size();++k){
        int f=query[k],i=cuts[2*k],j=cuts[2*k+1];
        if(i<0)continue;
        auto loop=g.faces[f];
        require(i+1<j && j<int(loop.size()) && j-i<=int(loop.size())-2,"invalid diagonal");
        if(g.edge(loop[i],loop[j]) || !added.insert(std::minmax(loop[i],loop[j])).second)continue;
        Ring first(loop.begin()+i,loop.begin()+j+1),second(loop.begin()+j,loop.end());
        second.insert(second.end(),loop.begin(),loop.begin()+i+1);
        edits[f]={std::move(first),std::move(second)};
    }
    r.split=int(edits.size());rebuild(g,r,edits);
}

// Review19/20 coalescence, restricted to a single polygon with its original
// perimeter. No extra vertices, new edges or changes to the patch dictionary.
static void mergePanels(const Input& in,const Index& g,Result& r) {
    vector<int> start,stop;
    for(int i=0,j;i<g.ni;i=j){
        j=i+1;
        while(j<g.ni && g.o[j]==g.o[i] && g.n[j]==g.n[i])++j;
        if(j-i<2 || j-i>6 || in.level[g.o[i]]==1 || in.level[g.n[i]]==1)continue;
        // A common side edge between two swept cells in one level can be
        // the only wall-to-cap link for a column. Keep it until the GUI
        // has reconstructed the complete columns for its checkMesh pass.
        if(in.level[g.o[i]]>0 && in.level[g.o[i]]==in.level[g.n[i]])continue;
        // Only remove edges whose entire incidence is inside this face group.
        std::map<std::pair<int,int>,int> counts;
        for(int f=i;f<j;++f){
            auto loop=g.faces[f];int prev=loop.back();
            for(int k:loop){++counts[std::minmax(prev,k)];prev=k;}
        }
        bool safe=true;
        for(auto [edge,count]:counts)if(count>1){
            if(count!=2){safe=false;break;}
            int x=edge.first,y=edge.second;
            for(int a=g.ix[x];a<g.ix[x+1];a++){
                int f=g.fan[a];if(f>=i && f<j)continue;
                auto loop=g.faces[f];int prev=loop.back();
                for(int k:loop){
                    if((prev==x&&k==y)||(prev==y&&k==x))safe=false;
                    prev=k;
                }
            }
        }
        if(safe){start.push_back(i);stop.push_back(j);}
    }
    if(start.empty())return;
    constexpr int stride=12;
    auto p=as<panels20::V>(in.points);
    vector<int> flag(g.nc,1),output(start.size()*stride,0);
    int counts[16]={};
    r.merged=checked(panels20::mergepairs(MESH_ARGS(g,p),in.level.data(),flag.data(),int(start.size()),
                      start.data(),stop.data(),output.data(),counts,stride,1,.045));
    Edits edits;
    for(size_t j=0;j<start.size();++j){
        auto row=output.data()+j*stride;
        if(!row[0])continue;
        require(row[0]==row[1]+2 && row[1]>=3 && row[0]<=stride,"invalid perimeter");
        edits[start[j]]={Ring(row+2,row+row[0])};
        for(int f=start[j]+1;f<stop[j];++f)edits[f]={};
    }
    rebuild(g,r,edits);
}

static void repartition(const Input& in,const Index& g,const Metrics& m,Result& r) {
    vector<int> flag(g.nc,1),start,stop;
    for(int c=0;c<g.nc;++c)if(m.mask[c]==15)flag[c]=2;
    for(int f=0;f<g.ni;++f){
        int l=g.o[f],h=g.n[f];
        if((flag[l]!=2 && flag[h]!=2) || in.level[l]==1 || in.level[h]==1)continue;
        if(in.level[l]>0 && in.level[l]==in.level[h])continue;
        auto face=g.faces[f];int n=int(face.size());
        if(n<4 || n>8)continue;
        bool clear=true;
        for(int i=0;i<n && clear;i++)for(int j=i+2;j<n;++j){
            if(i==0 && j==n-1)continue;
            if(g.edge(face[i],face[j])){clear=false;break;}
        }
        if(clear){start.push_back(f);stop.push_back(f+1);}
    }
    if(start.empty())return;
    constexpr int stride=32;
    vector<int> output(stride*start.size());
    auto p=as<search20::V>(in.points);
    int counts[16]={};
    int kept=checked(search20::search(MESH_ARGS(g,p),in.level.data(),flag.data(),int(start.size()),
                     start.data(),stop.data(),output.data(),counts,stride,3,.045));
    Edits edits;
    for(size_t k=0;k<start.size();++k){
        auto row=output.data()+k*stride;
        if(!row[0])continue;
        require(row[0]>1 && row[0]<=stride,"invalid partition");
        int f=start[k];
        std::map<std::pair<int,int>,int> edges;
        auto record=[&](FaceView loop,int sign){
            int prev=loop.back();
            for(int v:loop){
                edges[std::minmax(prev,v)]+=prev<v?sign:-sign;
                prev=v;
            }
        };
        record(g.faces[f],-1);
        for(int i=1;i<row[0];){
            int n=row[i++];
            require(n>=3 && n<=row[0]-i,"invalid child polygon");
            Ring child(row+i,row+i+n);
            record(child,1);edits[f].push_back(std::move(child));i+=n;
        }
        for(auto e:edges)require(e.second==0,"partition changes perimeter");
    }
    require(kept==int(edits.size()),"incomplete partition");
    r.split+=kept;rebuild(g,r,edits);
}

Result optimize(Input in) {
    require(in.points.size()<INT_MAX && in.cells>0,"unsupported mesh size");
    Result r;
    auto original=in.points;
    vector<double> volumes;
    {
        Index g(in,r);
        Metrics before(g,in);
        r.hot=before.hot;r.badTet=before.defects;
        r.remaining=r.hot;r.afterTet=r.badTet;
        movePoints(in,g,before,r);
        polishCore(in,g,before,r);
        if(r.changed()) {
            Metrics current(g,in);
            relaxTransitions(in,g,current,r);
        }else relaxTransitions(in,g,before,r);
        if(r.changed()){
            protectFaces(in,g,before,original);
            restoreStars(in,g,before,original);
        }
        for(int f=0;f<int(g.o.size());++f){
            if(f<g.ni && in.level[g.o[f]]!=1 && in.level[g.n[f]]!=1)continue;
            for(int k:g.faces[f]){
                auto p=in.points[k],q=original[k];
                require(p.x==q.x && p.y==q.y && p.z==q.z,"protected point moved");
            }
        }
        vector<Point>().swap(original);
        volumes=std::move(before.volume);
        if(before.defects)splitCaps(in,g,before,r);
        if(!r.split)mergePanels(in,g,r);
    }
    if(r.split){Index g(in,r);mergePanels(in,g,r);}
    if(r.hot){
        Index g(in,r);
        Metrics current(g,in);
        if(current.hot)repartition(in,g,current,r);
    }
    if(!r.changed())return r;
    Index updated(in,r);
    Metrics after(updated,in);
    for(int c=0;c<in.cells;++c)
        require(std::abs(after.volume[c]/volumes[c]-1.)<.18,"local volume drift");
    r.remaining=after.hot;r.afterTet=after.defects;
    r.points=std::move(in.points);
    return r;
}
#undef MESH_ARGS
#undef STAR_ARGS
}
