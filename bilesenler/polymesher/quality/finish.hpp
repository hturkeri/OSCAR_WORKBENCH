#pragma once
#include "native.hpp"
namespace meshfinish {
static unified::Status commit(PolyMesh& pm,Quality& q,const Config& cfg,const BlJoin* join,
                              vector<char>& layers,CapTopo& caps,bool coupled) {
    Stats info;
    auto status=[&](const char* code,bool committed=false) {
        std::ostringstream s;
        s<<"{\"status\":\""<<code<<"\",\"columns\":"<<info.columns<<",\"boundaryMerged\":"<<info.boundary
         <<",\"internalMerged\":"<<info.joined<<",\"splits\":"<<info.split
         <<",\"remaining\":"<<info.remaining<<",\"projected\":"<<info.projected<<"}";
        std::printf("[QUALITY finish] %s\n",s.str().c_str());
        return unified::Status{committed,s.str()};
    };
    if(!cfg.reviewQuality)return status("disabled");
    if(coupled)return status("protected-interface");
    if(!q.valid() || !pm.nInternal() || pm.patches.empty() || !(cfg.scale>0))return status("ineligible");
    if(pm.faces.nodeCount()>=2147483647 || pm.faces.size()*2>=2147483647 || pm.pts.size()>=2147483647)
        return status("index-range");
    try{
        ScopedTimer time_("Review15-20 finish");
        auto pre=unified::audit(pm,cfg);
        if(!pre.errors() && !q.nFaceTet && q.nonOrthMax<=65 && q.skewMax<=3)return status("clean");
        Mesh m;
        m.nc=pm.nCells;
        m.depth=join?cfg.nLayers:0;
        if(!join && std::find(layers.begin(),layers.end(),char(1))!=layers.end())return status("legacy-layers");
        for(const Patch& patch:pm.patches){
            m.counts.push_back(patch.size);
            m.walls.push_back(std::find(cfg.layerPatches.begin(),cfg.layerPatches.end(),patch.name)!=cfg.layerPatches.end());
        }
        m.off.assign(pm.faces.starts().begin(),pm.faces.starts().end());
        m.nodes=pm.faces.nodes();m.owner=pm.owner;m.neighbour=pm.neigh;
        m.points.reserve(pm.pts.size());
        for(auto p:pm.pts)m.points.push_back({p.x*cfg.scale,p.y*cfg.scale,p.z*cfg.scale});
        info=finish(m);
        if(info.remaining)return status("unresolved");
        PolyMesh t;
        t.nCells=m.nc;t.patches=pm.patches;
        int start=m.ni();
        for(size_t i=0;i<t.patches.size();++i){
            t.patches[i].start=start;
            t.patches[i].size=m.counts[i];
            start+=m.counts[i];
        }
        if(start!=m.nf() || m.parent.size()!=size_t(m.nc))return status("invalid-addressing");
        t.pts.reserve(m.points.size());
        for(size_t i=0;i<m.points.size();++i){
            auto p=m.points[i];const auto old=pm.pts[i];
            if(p.x==old.x*cfg.scale && p.y==old.y*cfg.scale && p.z==old.z*cfg.scale)t.pts.push_back(old);
            else t.pts.push_back({p.x/cfg.scale,p.y/cfg.scale,p.z/cfg.scale});
        }
        t.faces.reserve(m.nf(),m.nodes.size());
        for(int f=0;f<m.nf();++f)t.faces.push_back(FaceView(m.nodes.data()+m.off[f],m.off[f+1]-m.off[f]));
        t.owner=std::move(m.owner);t.neigh=std::move(m.neighbour);
        auto topo=ptc::boundaryTopo(int(t.faces.size()),t.nInternal(),int(t.pts.size()),t.nCells,t.owner.data(),
                                   t.neigh.data(),[&](int f){return t.faces[f];},ompThreadsFor(long(t.faces.size()),4000));
        if(topo.defects())return status("rollback-topology");
        vector<char> dummy;
        if(join && blValidateColumns(*join,t,dummy,true))return status("rollback-layers");
        auto test=checkQuality(t,cfg.maxNonOrtho,cfg.maxSkewness);
        auto post=unified::audit(t,cfg);
        std::printf("[QUALITY finish] concave=%ld->%ld tet=%d->%d det=%ld weight=%ld maxAngle=%.7g skew=%.7g dV=%.9g\n",
            pre.nConcaveCells,post.nConcaveCells,q.nFaceTet,test.nFaceTet,post.nUnderDetermined,post.nLowWeight,
            test.nonOrthMax,test.skewMax,(test.vTot-q.vTot)/q.vTot);
        if(!test.valid() || !(test.vMin>0) || test.nBadCells>q.nBadCells || test.nNonOrtho>q.nNonOrtho ||
           test.nSkew>q.nSkew || test.nFaceTet>q.nFaceTet || test.nonOrthMax>std::max(70.,q.nonOrthMax)+1e-7 ||
           test.skewMax>std::max(4.,q.skewMax)+1e-7 || !(std::abs(test.vTot-q.vTot)<=1e-6*std::abs(q.vTot)) ||
           post.nUnderDetermined>pre.nUnderDetermined || post.nLowWeight>pre.nLowWeight || post.nConcaveCells)
            return status("rollback-quality");
        auto flags=layers;flags.resize(t.nCells);
        auto level=caps.cellLayer,column=caps.cellColumn;
        if(caps.active){level.resize(t.nCells);column.resize(t.nCells,-1);}
        for(int c=pm.nCells;c<t.nCells;++c){
            int p=m.parent[c];
            if(p<0 || p>=c)return status("invalid-parent");
            flags[c]=flags[p];
            if(caps.active){level[c]=level[p];column[c]=column[p];}
        }
        auto ok=status("accepted",true);
        pm=std::move(t);q=std::move(test);layers.swap(flags);
        if(caps.active){caps.cellLayer.swap(level);caps.cellColumn.swap(column);}
        return ok;
    }catch(const std::exception& e){
        std::printf("[QUALITY finish] %s\n",e.what());
        return status("rollback-exception");
    }
}
}
