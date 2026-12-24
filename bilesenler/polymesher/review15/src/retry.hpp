    // A cut that fails on a polished column can work at a different station
    // between its admissible position and the original rail. The complete
    // affected stencil is rechecked and kept only on a net reduction.
    int retry(int np,int depth,const V* reference){
        vector<Ring> pf(np);
        Ring candidates;
        for(int i=0;i<int(f.size());i++){
            if(f[i].b<0){
                bool ok=true;for(int t:f[i].z)if(next[t]<0)ok=false;
                if(!ok)continue;
                Quality q;
                if(worst(f[i].a)>-1e-6||check(f[i],q)==1)candidates.push_back(i);
            }
        }
        if(candidates.empty())return 0;
        int changed=0;
        vector<char> watched(np);
        for(int i:candidates)for(int t:f[i].z)for(int r=next[t];r>=0;r=next[r])watched[r]=1;
        for(int i=0;i<int(f.size());i++)for(int t:f[i].z)if(watched[t])pf[t].push_back(i);
        for(int wall:candidates){
            Ring nodes;set<int> cells,faces;
            for(int t:f[wall].z)for(int r=next[t];r>=0;r=next[r]){
                nodes.push_back(r);for(int j:pf[r])faces.insert(j);
            }
            for(int j:faces){
                cells.insert(f[j].a);if(f[j].b>=0)cells.insert(f[j].b);
            }
            Ring ids(cells.begin(),cells.end());
            Quality initial=inspect(ids);
            vector<V> old;
            for(int t:nodes)old.push_back(p[t]);
            auto adjust=[&](double t){
                for(int j=0;j<int(nodes.size());j++){
                    int x=nodes[j];p[x]=old[j]+t*(reference[x]-old[j]);
                }
                for(int j:faces)geom(f[j]);
                for(int c:cells)centre(c);
            };
            bool done=false;
            for(double t:{.25,.5,.75,1.}){
                adjust(t);
                for(int k=depth;k>0;k--)if(split(wall,k,-1,&ids,&initial)){
                    done=true;break;
                }
                if(done)break;
            }
            if(!done)adjust(0);
            else{
                changed++;
                for(int x:nodes)pf[x].clear();
                // New faces can also touch a neighbouring candidate.
                for(auto& row:pf)row.clear();
                for(int i=0;i<int(f.size());i++)for(int t:f[i].z)if(watched[t])pf[t].push_back(i);
            }
        }
        return changed;
    }
