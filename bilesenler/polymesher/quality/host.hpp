// Included after the original mesh and quality routines, before the final CHECK.
#include "engine.hpp"
namespace unified {
struct Status { bool committed; std::string json; };

static ofc::Result audit(const PolyMesh& pm,const Config& cfg) {
    ofc::Limits limits;
    limits.minDeterminant=std::max(.001,cfg.minCellDeterminant);
    limits.minWeight=std::max(.05,cfg.minFaceWeight);
    auto fv=[&](long f,std::vector<int>& out){
        auto v=pm.faces[f];out.assign(v.begin(),v.end());
    };
    auto par=[](long n,auto fn) {
        int nt=ompThreadsFor(n,20000);
#pragma omp parallel for num_threads(nt) schedule(static,1)
        for(int i=0;i<nt;++i) fn(n*i/nt,n*(i+1)/nt);
    };
    return ofc::check(pm.pts,long(pm.faces.size()),pm.nInternal(),pm.nCells,
                      fv,pm.owner.data(),pm.neigh.data(),{},limits,par);
}
static Status run(PolyMesh& mesh, Quality& q, const Config& cfg, const BlJoin* join,
                  const std::vector<char>& isLayer,bool coupled) {
    Result r;
    auto finish=[&](const char* status,bool accepted=false) {
        std::ostringstream s;
        s<<"{\"status\":\""<<status<<"\",\"split\":"<<r.split<<",\"projected\":"<<r.projected
         <<",\"tets\":"<<r.tets<<",\"determinant\":"<<r.determinant<<",\"merged\":"<<r.merged
         <<",\"relaxed\":"<<r.relaxed<<",\"hotBefore\":"<<r.hot<<",\"hotCandidate\":"<<r.remaining
         <<",\"tetBefore\":"<<r.badTet<<",\"tetCandidate\":"<<r.afterTet<<"}";
        std::printf("[QUALITY core] %s\n",s.str().c_str());
        return Status{accepted,s.str()};
    };
    if(!cfg.reviewQuality) return finish("disabled");
    if(coupled) return finish("protected-interface");
    if(!q.valid() || !mesh.nInternal()) return finish("ineligible");
    try {
        ScopedTimer timer_("Review15-20 quality");
        Input in{mesh.nCells,mesh.faces,mesh.owner,mesh.neigh,{},{}};
        if(join) in.level=join->cellLayer;
        else in.level.assign(isLayer.begin(),isLayer.end()); // legacy layers are all locked
        in.points.reserve(mesh.pts.size());
        for(auto p:mesh.pts) in.points.push_back({p.x,p.y,p.z});
        r=optimize(std::move(in));
        if(!r.changed()) return finish("unchanged");
        if(r.remaining>r.hot || r.afterTet>r.badTet) return finish("rollback-targets");
        PolyMesh t;
        t.nCells=mesh.nCells;
        t.patches=mesh.patches;
        t.pts.reserve(r.points.size());
        for(auto p:r.points) t.pts.push_back({p.x,p.y,p.z});
        std::vector<Point>().swap(r.points);
        if(r.faces.empty()){
            t.faces=mesh.faces;t.owner=mesh.owner;t.neigh=mesh.neigh;
        }else{
            t.faces=std::move(r.faces);t.owner=std::move(r.owner);t.neigh=std::move(r.neighbour);
            for(auto& p:t.patches)p.start+=t.nInternal()-mesh.nInternal();
            auto topo=ptc::boundaryTopo(int(t.faces.size()),t.nInternal(),int(t.pts.size()),t.nCells,
                    t.owner.data(),t.neigh.data(),[&](int f){return t.faces[f];},ompThreadsFor(long(t.faces.size()),4000));
            if(topo.defects())return finish("rollback-topology");
        }
        std::vector<char> dummy;
        if(join && blValidateColumns(*join,t,dummy,true))return finish("rollback-layers");
        Quality trial=checkQuality(t,cfg.maxNonOrtho,cfg.maxSkewness);
        if(!trial.valid() || trial.nBadCells>q.nBadCells || trial.nNonOrtho>q.nNonOrtho ||
           trial.nSkew>q.nSkew || trial.nFaceTet>q.nFaceTet || trial.nWarp>q.nWarp ||
           trial.nonOrthMax>std::max(70.,q.nonOrthMax)+1.e-7 || trial.skewMax>std::max(3.5,q.skewMax)+1.e-7 ||
           !(trial.vMin>0 && std::abs(trial.vTot-q.vTot)<=1.e-8*std::abs(q.vTot)))return finish("rollback-quality");
        auto before=audit(mesh,cfg), after=audit(t,cfg);
        std::printf("[QUALITY core] concave=%ld->%ld determinant=%ld->%ld weight=%ld->%ld\n",
            before.nConcaveCells,after.nConcaveCells,before.nUnderDetermined,after.nUnderDetermined,
            before.nLowWeight,after.nLowWeight);
        if(after.nUnderDetermined>before.nUnderDetermined || after.nLowWeight>before.nLowWeight ||
           after.nConcaveCells>before.nConcaveCells || after.nConcaveFaces>before.nConcaveFaces)
            return finish("rollback-geometry");
        auto ok=finish("accepted",true);
        mesh=std::move(t);q=std::move(trial);
        return ok;
    }catch(const std::exception& ex){
        std::printf("[QUALITY core] %s\n",ex.what());
        return finish("rollback-exception");
    }
}
}
