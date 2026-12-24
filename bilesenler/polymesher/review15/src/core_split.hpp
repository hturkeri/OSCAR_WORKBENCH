// Split a residual non-convex core cell on a closed edge loop. The oriented
// perimeter of the transferred shell is the original cell's outward separator.
// The exterior faces, point IDs, and any swept cells stay untouched.
int splitCore(){
    const int count=int(cell.size());
    int accepted=0;
    for(int c=0;c<count && accepted<512;c++){
        const Ring shell=cell[c].faces;
        if(shell.size()<6 || shell.size()>36 || worst(c)<=-1.e-6)continue;
        bool layer=false;
        for(int i:shell)for(int t:f[i].z)if(next[t]>=0)layer=true;
        if(layer)continue;
        const int other=int(cell.size());
        double best=1.e90;
        Patch chosen;
        Ring ids{c,other};
        // Try planes normal to faces and bisectors of the most separated
        // face centres. Connectivity and orientation are checked independently.
        set<Ring> tried;
        auto bisect=[&](V n){
            Ring moved;
            for(int i:shell)if(dot(n,f[i].c-cell[c].c)>0)moved.push_back(i);
            if(moved.size()<3||shell.size()-moved.size()<3||!tried.insert(moved).second)return;
            Patch edits;
            set<pair<int,int>> edges;
            for(int i:moved){
                Face face=f[i];
                auto z=face.z;
                if(face.a!=c)reverse(z.begin(),z.end());
                for(size_t k=0;k<z.size();k++){
                    int a=z[k],b=z[(k+1)%z.size()];
                    if(!edges.erase({b,a})&&!edges.emplace(a,b).second)return;
                }
                face.change(c,other);edits.push_back({i,face});
            }
            if(edges.size()<3||edges.size()>18)return;
            map<int,int> arc;
            for(auto e:edges)if(!arc.emplace(e).second)return;
            Ring loop;int t=arc.begin()->first;
            while(!arc.empty()){
                auto it=arc.find(t);if(it==arc.end())return;
                loop.push_back(t);t=it->second;arc.erase(it);
            }
            if(t!=loop[0])return;
            Face cap{c,other,loop};geom(cap);
            if(!(cap.area>0))return;
            for(int v:loop)if(abs(dot(p[v]-cap.c,cap.n))>.04*sqrt(cap.area))return;
            edits.push_back({-1,cap});
            Quality q=apply(edits,ids,1,false);
            if(!q.bad&&!q.tets&&!q.unsafe && q.angle<best){
                chosen=edits;best=q.angle;
            }
        };
        for(int i:shell)bisect(f[i].n);
        if(chosen.empty())for(int i:shell)for(int j:shell)if(i<j)bisect(f[i].c-f[j].c);
        if(!chosen.empty()){
            apply(chosen,ids,1,true);accepted++;
#ifdef PM_MESH_FINISH
            appendedParents.push_back(c);
#endif
        }
    }
    return accepted;
}
