// Resolve conflicts left after the column pass. Changes are accepted only if
// incidence-local counts do not regress. Scores use current cell centroids.
    centres();
    auto concavity=[&](int c){
        double high=-1;
        for(int i:cf[c]){
            V n=(own[i]==c?1.:-1.)*f[i].n;
            for(int j:cf[c])if(i!=j){
                V d=f[j].c-f[i].c;
                if(dot(n,d)>=-1.e-5*mag(d))high=max(high,dot(d,n)/max(1.e-100,mag(d)));
            }
        }
        return high;
    };
    struct Score {
        int invalid=0,tets=0,bad=0;
        double severity=0;
        bool improves(const Score& a)const{
            if(invalid>a.invalid||bad>a.bad||tets>a.tets)return false;
            return invalid<a.invalid||bad<a.bad||tets<a.tets||severity+1.e-10<a.severity;
        }
    };
    vector<char> todo(np),mark(nc);
    vector<int> cells,faces;
    auto tetPenalty=[&](int i){
        auto deficit=[&](V x,V y,V z){
            V nt=cross(y-x,z-x);
            auto severity=[&](V r){
                return max(0.,1e-6-dot(nt,r)/max(f[i].area*mag(r),1.e-100));
            };
            return severity(x-cc[own[i]])+(i<ni?severity(cc[nei[i]]-x):0.);
        };
        int count=off[i+1]-off[i];
        auto at=[&](int k){return p[v[off[i]+k%count]];};
        double fan=0,base=1e100;
        for(int k=0;k<count;k++){
            fan+=deficit(f[i].c,at(k),at(k+1));
            double loss=0;
            for(int j=1;j<count-1;j++)loss+=deficit(at(k),at(k+j),at(k+j+1));
            base=min(base,loss);
        }
        return fan+base;
    };
    auto score=[&](){
        Score s;
        for(int c:cells){
            double q=concavity(c);
            s.bad+=q> -1.e-6;
            s.severity+=max(0.,q+1.e-5);
        }
        for(int i:faces){
            int k=fault(i);
            s.invalid+=k==2;
            s.tets+=k==1;
            if(k==1)s.severity+=2*tetPenalty(i);
        }
        return s;
    };
    auto validColumn=[&](int t,V q){
        if(column[t]<0)return true;
        const int* seq=stack+(depth+1)*column[t];
        for(int j=1;j<=depth;j++){
            int a=seq[j-1],b=seq[j];
            if(t!=a&&t!=b)continue;
            V e=(t==b?q:p[b])-(t==a?q:p[a]),base=initial[b]-initial[a];
            double tol=j==1?.05:.12;
            if(dot(e,base)<(1.-tol-1e-10)*dot(base,base)||
                mag(e)>(1.+tol+1e-10)*mag(base))return false;
        }
        return true;
    };
    auto apply=[&](int t,V q){
        p[t]=q;
        for(int i:pf[t])geom(i);
        for(int c:cells)centre(c);
    };
    auto enqueue=[&](int i){
        for(int j=off[i];j<off[i+1];j++)todo[v[j]]=1;
    };
    vector<char> dirtyCell(nc,1),dirtyFace(nf,1),badCell(nc),badFace(nf);
    for(int sweep=0;sweep<14&&steps;sweep++){
        int fixes=0,issues=0;
        fill(todo.begin(),todo.end(),0);
        // Cache only the predicate. Recompute the complete affected star after a move.
#pragma omp parallel for schedule(static) if(nc>12000) num_threads(6)
        for(int c=0;c<nc;c++)if(dirtyCell[c]){badCell[c]=concavity(c)>-1.e-6;dirtyCell[c]=0;}
#pragma omp parallel for schedule(static) if(nc>12000) num_threads(6)
        for(int i=0;i<nf;i++)if(dirtyFace[i]){badFace[i]=fault(i)==1;dirtyFace[i]=0;}
        for(int c=0;c<nc;c++)if(badCell[c]){
            issues++;
            for(int i:cf[c])enqueue(i);
        }
        for(int i=0;i<nf;i++)if(badFace[i]){
            issues++;
            enqueue(i);
            if(i>=ni)for(int j:cf[own[i]])enqueue(j);
        }
        if(!issues)break;
        for(int t=0;t<np;t++)if(todo[t]&&h[t]>0){
            cells.clear();faces.clear();
            auto addCell=[&](int c){
                if(mark[c])return;
                mark[c]=1;cells.push_back(c);
                for(int j:cf[c])if(!seen[j])seen[j]=1,faces.push_back(j);
            };
            for(int i:pf[t]){
                addCell(own[i]);if(i<ni)addCell(nei[i]);
            }
            for(int i:faces)seen[i]=0;
            for(int c:cells)mark[c]=0;
            Score s=score();
            if(!s.bad&&!s.tets)continue;
            V orig=p[t],pick=orig;
            double step=h[t]*.18*pow(.63,sweep%7);
            V dirs[6]={{1,0,0},{0,1,0},{0,0,1}};
            int nd=3;
            if(column[t]>=0){
                const int* seq=stack+(depth+1)*column[t];
                V axis=initial[seq[depth]]-initial[seq[0]];
                axis=(1./max(1e-100,mag(axis)))*axis;
                V u=cross(axis,abs(axis.x)<.8?dirs[0]:dirs[1]);
                dirs[3]=(1./max(1e-100,mag(u)))*u;
                dirs[4]=cross(axis,dirs[3]);
                dirs[5]=.70710678*(dirs[3]+dirs[4]);nd=6;
            }
            for(int di=0;di<nd;di++){
                V dir=dirs[di];
                for(double sign:{1.,-1.}){
                    V q=orig+(sign*step)*dir;
                    if(mag(q-initial[t])>limit*h[t]||!validColumn(t,q))continue;
                    apply(t,q);
                    Score trial=score();
                    if(trial.improves(s))pick=q,s=trial;
                }
            }
            apply(t,pick); fixes+=mag(pick-orig)>0;
            for(int c:cells)dirtyCell[c]=1;
            for(int i:faces)dirtyFace[i]=1;
        }
#include "column_search.hpp"
        printf("local %d issues %d moves %d\n",sweep,issues,fixes);fflush(stdout);
    }
