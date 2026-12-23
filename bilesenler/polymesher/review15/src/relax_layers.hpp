// Bring the most distorted complete columns back toward the original layer
// spacing. Each trial is a convex blend, with the wall and patch points fixed.
// Check the whole incident cell star, including the outer transition to core.
int relaxLayers(int ncol){
    if(!depth||!ncol)return 0;
    vector<pair<double,int>> rank;
    for(int i=0;i<ncol;i++){
        const int* rail=rails+i*(depth+1);
        double maxError=0;
        for(int j=1;j<=depth;j++){
            int a=rail[j-1],b=rail[j];
            double rel=mag(p[b]-p[a])/max(1.e-60,mag(ref[b]-ref[a]));
            maxError=max(maxError,abs(rel-1.)/(j==1?.05:.12));
        }
        if(maxError>.85)rank.emplace_back(-maxError,i);
    }
    sort(rank.begin(),rank.end());
    int improved=0;
    for(int k=0;k<min(768,int(rank.size()));k++){
        auto r=rails+rank[k].second*(depth+1);
        set<int> cs,fs;
        vector<V> base;
        for(int j=1;j<=depth;j++){
            int t=r[j];base.push_back(p[t]);
            for(int i:incident[t]){
                cs.insert(f[i].a);if(f[i].b>=0)cs.insert(f[i].b);
                fs.insert(i);
            }
        }
        Ring cells(cs.begin(),cs.end());
        auto blend=[&](double a){
            for(int j=1;j<=depth;j++)if(!fixed[r[j]])
                p[r[j]]=base[j-1]+a*(ref[r[j]]-base[j-1]);
            for(int i:fs)geom(f[i]);
            for(int c:cells)centre(c);
        };
        for(double a:{1.,.5,.25,.0}){
            blend(a);if(!a)break;
            bool valid=true;
            for(int j=1;j<=depth;j++)for(int type:{1,2})
                if(value({type,r[j-1],r[j],j})>9.999e-8)valid=false;
            for(int c:cells)for(int i:cell[c].faces)if(high(i))valid=false;
            if(!valid)continue;
            auto q=inspect(cells);
            if(!q.unsafe&&!q.bad&&!q.tets){improved++;break;}
        }
    }
    return improved;
}
