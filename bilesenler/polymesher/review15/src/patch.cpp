#include "topology.cpp"
extern "C" __declspec(dllexport) int remesh(int np,int nf,int ni,int nc,V* p,int* a,int* v,int* own,int* nei,
    int depth,const int* stack,int ncol,int* counts,int npatch,int* info,int maxf,int maxv,const V* ref
#ifdef PM_MESH_FINISH
    ,Ring* parents
#endif
    )try{
    Grid g;
    g.p=p;g.cell.resize(nc);g.f.reserve(nf+10000);g.next.assign(np,-1);
    for(int i=0;i<ncol;i++)for(int k=0;k<depth;k++)g.next[stack[i*(depth+1)+k]]=stack[i*(depth+1)+k+1];
    int patch=0,end=ni+counts[0];
    for(int i=0;i<nf;i++){
        while(i>=end&&patch+1<npatch)end+=counts[++patch];
        g.f.push_back({own[i],i<ni?nei[i]:-1-patch,Ring(v+a[i],v+a[i+1])});
        g.geom(g.f.back());g.attach(i);
    }
    for(int c=0;c<nc;c++)g.centre(c);
    int cut=0;
    if(depth){
#ifdef PM_MESH_FINISH
        // Prefer a partial split above the wall to preserve warped CAD faces.
        for(int i=0;i<ni;++i){
            if(g.next[g.f[i].z.front()]<0)continue;
            Quality quality;
            if(g.check(g.f[i],quality)!=1)continue;
            for(int c:{g.f[i].a,g.f[i].b}){
                if(g.check(g.f[i],quality)!=1)break;
                for(int k=depth-1;k>0;--k)if(g.split(i,k,c)){cut++;break;}
            }
        }
#endif
        for(int i=ni;i<nf;i++){
            bool wall=true;
            for(int t:g.f[i].z)if(g.next[t]<0)wall=false;
            if(wall)for(int k=depth;k>0;k--)if(g.split(i,k)){cut++;break;}
        }
        for(int i=0;i<ni;i++){
            if(g.next[g.f[i].z.front()]<0)continue;
            bool cap=true;
            for(int t:g.f[i].z)if(g.next[t]<0)cap=false;
            if(!cap)continue;
            for(int c:{g.f[i].a,g.f[i].b}){
                if(g.worst(c)<-1.e-6)continue;
                for(int k=depth-1;k>0;k--)if(g.split(i,k,c)){cut++;break;}
            }
        }
    }
    if(depth&&ref)cut+=g.retry(np,depth,ref);
    printf("Column splits %d\n",cut);fflush(stdout);
#ifdef PM_MESH_FINISH
    // In the live CAD model, point and existing cell IDs must stay stable.
    info[5]=0;
#else
    info[5]=g.contract(np);
#endif
    info[6]=g.splitCore();
#ifdef PM_MESH_FINISH
    if(g.cell.size()!=size_t(nc)+g.appendedParents.size() || parents->size()!=size_t(nc))return -4;
    parents->insert(parents->end(),g.appendedParents.begin(),g.appendedParents.end());
#endif
    Ring order,remap(g.cell.size(),-1);
    int size=0;
    for(int i=0;i<int(g.cell.size());i++)if(!g.cell[i].faces.empty())remap[i]=size++;
    for(int i=0;i<int(g.f.size());i++){
        auto& F=g.f[i];if(F.a<0)continue;
        F.a=remap[F.a];if(F.b>=0)F.b=remap[F.b];
        if(F.b>=0&&F.b<F.a)swap(F.a,F.b),reverse(F.z.begin(),F.z.end());
        order.push_back(i);
    }
    if(order.size()>size_t(maxf))return -2;
    auto key=[&](int i){
        auto& F=g.f[i];
        return F.b<0?make_tuple(1,-F.b,i):make_tuple(0,F.a,F.b);
    };
    stable_sort(order.begin(),order.end(),[&](int i,int j){return key(i)<key(j);});
    fill(counts,counts+npatch,0);
    int count=0,k=0,nint=0;a[0]=0;
    for(int i:order){
        auto& F=g.f[i];
        if(count+F.z.size()>size_t(maxv))return -3;
        own[k]=F.a;
        if(F.b>=0)nei[nint++]=F.b;
        else counts[-1-F.b]++;
        for(int t:F.z)v[count++]=t;
        a[++k]=count;
    }
    info[0]=size;info[1]=k;info[2]=nint;info[3]=count;info[4]=cut;
    return 0;
}catch(...){return -1;}
