// Contract only interior edges with a simple link. Do not alter any
// boundary or swept-column vertex, including vertices on the core cap.
    int contract(int np){
        vector<Ring> fan(np);
        vector<char> fixed(np);
        for(int i=0;i<int(f.size());i++){
            for(int t:f[i].z){
                fan[t].push_back(i);
                if(f[i].b<0||next[t]>=0)fixed[t]=1;
                if(next[t]>=0)fixed[next[t]]=1;
            }
        }
        Ring target;
        for(int c=0;c<int(cell.size());c++)
            if(worst(c)>-1.e-6)target.push_back(c);
        int count=0;
        for(int c:target){
            if(worst(c)<=-1.e-6)continue;
            Patch best;Ring region;double gain=.25;
            int removed=-1,kept=-1;
            set<pair<int,int>> edges;
            for(int i:cell[c].faces){
                auto& z=f[i].z;
                for(int j=0;j<int(z.size());j++){
                    int x=z[j],y=z[(j+1)%z.size()];
                    if(!fixed[x]&&!fixed[y])edges.emplace(x,y),edges.emplace(y,x);
                }
            }
            for(auto [x,y]:edges){
                set<int> sx,sy;
                auto links=[&](int t,set<int>& out){
                    for(int i:fan[t]){
                        auto& z=f[i].z;int m=int(z.size());
                        int k=int(find(z.begin(),z.end(),t)-z.begin());
                        out.insert(z[(k+1)%m]);out.insert(z[(k+m-1)%m]);
                    }
                };
                links(x,sx);links(y,sy);
                bool ok=true;for(int t:sx)if(sy.count(t))ok=false;
                if(!ok)continue;
                Patch edits;set<int> group;
                for(int i:fan[x]){
                    Face a=f[i];
                    group.insert(a.a);group.insert(a.b);
                    auto it=find(a.z.begin(),a.z.end(),x);
                    if(find(a.z.begin(),a.z.end(),y)!=a.z.end()){
                        if(a.z.size()<=3){ok=false;break;}
                        int k=int(it-a.z.begin()),m=int(a.z.size());
                        if(a.z[(k+1)%m]!=y&&a.z[(k+m-1)%m]!=y){ok=false;break;}
                        a.z.erase(it);
                    }else *it=y;
                    geom(a);
                    if(dot(a.n,f[i].n)<.65||a.area<.1*f[i].area){ok=false;break;}
                    edits.push_back({i,a});
                }
                if(!ok)continue;
                Ring ids(group.begin(),group.end());
                auto before=inspect(ids),after=apply(edits,ids,0,false);
                if(!after.unsafe&&after.tets<=before.tets&&after.bad<before.bad&&before.score()-after.score()>gain){
                    gain=before.score()-after.score();best=move(edits);region=ids;removed=x;kept=y;
                }
            }
            if(removed>=0){
                apply(best,region,0,true);
                for(int i:fan[removed])if(find(fan[kept].begin(),fan[kept].end(),i)==fan[kept].end())fan[kept].push_back(i);
                fan[removed].clear();count++;
            }
        }
        return count;
    }
