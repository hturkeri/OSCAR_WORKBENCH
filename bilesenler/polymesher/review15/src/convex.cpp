// Project violating pairs of face centres onto the admissible side of the face plane.
// Geometry uses the OpenFOAM area-weighted face centre, not the vertex mean.
#include <algorithm>
#include <cstdio>
#include "pm_ofcheck.hpp"
using namespace ofc;
using namespace std;
#include "index.hpp"
struct Plane {V c,n; double area;};
extern "C" __declspec(dllexport) int project(int np,int nf,int ni,int nc,V* p,const int* off,const int* v,
    const int* own,const int* nei,int steps,double limit,double margin,const int* stack,int ncol,int depth,const V* reference
#ifdef PM_UNIFIED
    ,const int* levels
#endif
    ) try {
    vector<V> initial(p,p+np),best=initial,grad(np);
    if(reference)copy(reference,reference+np,initial.begin());
    Incidence cf(nc),pf(np);
    vector<double> h(np,1e30);
    vector<Plane> f(nf);
    vector<char> active(nc,1),used(np);
    auto geom=[&](int i){
        int a=off[i],b=off[i+1];
        V c{},s{},N{};double w=0;
        for(int j=a;j<b;j++)c=c+p[v[j]];
        c=(1./(b-a))*c;
        for(int j=a;j<b;j++){
            V x=p[v[j]]-c,y=p[v[j+1==b?a:j+1]]-c;
            V n=cross(x,y);double m=mag(n);
            N=N+n; w+=m;s=s+m*(x+y);
        }
        double area=mag(N);
        f[i]={c+(1./max(3*w,1e-100))*s,(1./max(area,1e-100))*N,area};
    };
    for(int i=0;i<nf;i++){
        cf.count(own[i]);if(i<ni)cf.count(nei[i]);
        for(int j=off[i];j<off[i+1];j++)pf.count(v[j]);
    }
    cf.prepare();pf.prepare();
    for(int i=0;i<nf;i++){
        cf.add(own[i],i);
        if(i<ni)cf.add(nei[i],i);
        for(int j=off[i];j<off[i+1];j++){
            int t=v[j];
            pf.add(t,i);
            h[t]=i>=ni?0:min(h[t],mag(p[t]-p[v[j+1==off[i+1]?off[i]:j+1]]));
        }
    }
    cf.finish();pf.finish();
#ifdef PM_UNIFIED
    // The native engine has true cell levels. Keep layer points fixed during
    // bulk projection. Layer-specific solvers handle the upper levels.
    for(int i=0;i<ni;i++)if(levels[own[i]]||levels[nei[i]])
        for(int j=off[i];j<off[i+1];++j)h[v[j]]=0;
#endif
    
#pragma omp parallel for schedule(static) if(nc>12000) num_threads(6)
    for(int i=0;i<nf;i++)geom(i);
    // Reject newly inverted decomposition triangles and newly excessive face angles.
    vector<V> cc(nc);
    auto centres=[&](){
        
#pragma omp parallel for schedule(static) if(nc>12000) num_threads(6)
    for(int c=0;c<nc;c++){
            V ref{},sum{};double w=0;
            for(int i:cf[c])ref=ref+f[i].c;
            ref=(1./cf[c].size())*ref;
            for(int i:cf[c]){
                V d=f[i].c-ref;double weight=(own[i]==c?1.:-1.)*f[i].area*dot(f[i].n,d);
                sum=sum+weight*d; w+=weight;
            }
            cc[c]=ref+(.75/max(w,1.e-100))*sum;
        }
    };
    auto fault=[&](int i){
        V co=cc[own[i]],cn=i<ni?cc[nei[i]]:f[i].c;
        V d=cn-co;
        double a=dot(f[i].n,f[i].c-co),b=dot(f[i].n,cn-f[i].c);
        if(a<=0|| (i<ni&&(min(a,b)<.0505*(a+b)||a+b<(reference?.3421:.36)*mag(d))))return 2;
        V sv=f[i].c-co-(i<ni?(a/(a+b))*d:a*f[i].n);
        double sm=mag(sv),fd=i<ni?.2*mag(d):.4*a;
        if(sm>3.8*fd){
            for(int j=off[i];j<off[i+1];j++)fd=max(fd,abs(dot(sv,p[v[j]]-f[i].c))/sm);
            if(sm>3.8*fd)return 2;
        }
        int count=off[i+1]-off[i];
        for(int j=0;j<count;j++){
            V nt=cross(p[v[off[i]+j]]-f[i].c,p[v[off[i]+(j+1)%count]]-f[i].c);
            if(dot(nt,f[i].c-co)<=0||(i<ni&&dot(nt,cn-f[i].c)<=0))return 1;
        }
        for(int k=0;k<count;k++){
            V x=p[v[off[i]+k]];
            bool good=true;
            for(int j=1;j<count-1;j++){
                V y=p[v[off[i]+(k+j)%count]],z=p[v[off[i]+(k+j+1)%count]];
                V nt=cross(y-x,z-x);
                if(dot(nt,x-co)<=1e-10*f[i].area*mag(x-co) ||
                    (i<ni && dot(nt,cn-x)<=1e-10*f[i].area*mag(cn-x))){good=false;break;}
            }
            if(good)return 0;
        }
        return 1;
    };
    centres();
    vector<char> baseline(nf);
    
#pragma omp parallel for schedule(static) if(nc>12000) num_threads(6)
    for(int i=0;i<nf;i++)baseline[i]=fault(i);
    vector<int> ids,dirty;
    vector<char> seen(nf);
#include "pyramid.hpp"
#include "stack.hpp"
    vector<char> cost(nf);
    auto faults=[&](){
#pragma omp parallel for schedule(static) if(nc>12000) num_threads(6)
        for(int i=0;i<nf;i++)cost[i]=char(fault(i));
    };
    int minbad=nc+1;
    for(int it=0;it<=steps;it++){
        int bad=0,stuck=0,changes=0;
        bool audit=it%15==0 || it==steps;
        // At an audit, mark exactly the cells needing projection. Any later
        // movement reactivates its entire incident cell star in serial order.
        if(audit){
#pragma omp parallel for schedule(static) if(nc>12000) num_threads(6) reduction(+:bad)
            for(int c=0;c<nc;c++){
                int state=0;
                for(int i:cf[c]){
                    V normal=(own[i]==c?1.:-1.)*f[i].n;
                    for(int j:cf[c])if(i!=j){
                        V d=f[j].c-f[i].c;
                        double x=dot(normal,d);
                        if(x<=-margin*mag(d))continue;
                        double q=x/max(mag(d),1e-100);
                        if(q>-1.e-6 && q>-margin){state=2;break;}
                        if(q>-margin)state=1;
                    }
                    if(state==2)break;
                }
                active[c]=state!=0;bad+=state==2;
            }
        }
        if(!audit)for(int c=0;c<nc;c++){
            if(!active[c])continue;
            active[c]=0;
            double worst=-margin;
            int I=-1,J=-1;
            for(int i:cf[c]){
                V n=(own[i]==c?1.:-1.)*f[i].n;
                for(int j:cf[c])if(i!=j){
                    V d=f[j].c-f[i].c;
                    double x=dot(n,d);
                    if(x<=-margin*mag(d))continue;
                    double q=x/max(mag(d),1e-100);
                    if(q>worst)worst=q,I=i,J=j;
                }
            }
            if(I<0)continue;
            bad+=worst>-1e-6;
            if(audit)continue;
            V d=f[J].c-f[I].c;
            double sign=own[I]==c?1.:-1.;
            V n=sign*f[I].n;
            V tang=d-dot(d,n)*n;
            ids.clear();
            for(int i:{I,J}){
                int a=off[i],b=off[i+1];
                // Reverse derivative of the area-weighted triangle fan centroid.
                V ref{},dr{};
                for(int j=a;j<b;j++)ref=ref+p[v[j]];
                ref=(1./(b-a))*ref;
                double w=0;
                for(int j=a;j<b;j++)w+=mag(cross(p[v[j]]-ref,p[v[j+1==b?a:j+1]]-ref));
                V adj=((i==I?-1.:1.)/max(w,1.e-100))*n;
                for(int j=a;j<b;j++){
                    int t=v[j];
                    if(!used[t])ids.push_back(t),used[t]=1,grad[t]={};
                }
                for(int j=a;j<b;j++){
                    int u=v[j],t=v[j+1==b?a:j+1];
                    V x=p[u]-ref,y=p[t]-ref,N=cross(x,y);
                    double m=mag(N);
                    V dn=(dot(adj,ref-f[i].c+(1./3)*(x+y))/max(m,1.e-100))*N;
                    V dc=(m/3)*adj,dx=cross(y,dn),dy=cross(dn,x);
                    grad[u]=grad[u]+dc+dx;grad[t]=grad[t]+dc+dy;
                    dr=dr+dc-dx-dy;
                }
                for(int j=a;j<b;j++){
                    int t=v[j]; if(!h[t])continue;
                    grad[t]=grad[t]+(1./(b-a))*dr;
                    if(i==I){
                        V edge=p[v[j+1==b?a:j+1]]-p[v[j==a?b-1:j-1]];
                        grad[t]=grad[t]+(sign/max(f[i].area,1.e-100))*cross(edge,tang);
                    }
                }
            }
            double sum=0;
            bool core=false;
            for(int t:ids)if(h[t]&&column[t]<0)core=true;
            auto weight=[&](int t){return h[t]*h[t]*((core&&column[t]>=0)?.03:1.);};
            for(int t:ids)sum+=dot(grad[t],grad[t])*weight(t);
            if(sum<1.e-100)stuck++;
            double step=-.9*(worst+1.2*margin)*mag(d)/max(sum,1.e-100);
            dirty.clear();
            for(int t:ids){
                used[t]=0;
                if(!h[t])continue;
                V move=(step*weight(t))*grad[t];
                double len=mag(move);
                if(len>.08*h[t])move=(.08*h[t]/len)*move;
                V delta=p[t]-initial[t]+move;
                if(mag(delta)>limit*h[t])delta=(limit*h[t]/mag(delta))*delta;
                p[t]=initial[t]+delta;
                for(int k:pf[t])if(!seen[k])dirty.push_back(k),seen[k]=1;
            }
            for(int k:dirty){
                geom(k);seen[k]=0;active[own[k]]=1;if(k<ni)active[nei[k]]=1;
            }
            changes++;
        }
        if(audit){
            centres();
            candidates.clear();
            int unsafe=0;faults();
            for(int i=0;i<nf;i++){
                int e=cost[i];
                if(e==1)candidates.push_back(i);
                if(e==2&&baseline[i]!=2)unsafe++;
            }
            int score=bad+int(candidates.size())+unsafe*3;
            if(score<minbad)minbad=score,best.assign(p,p+np);
            printf("iteration %d concave %d tet %zu unsafe %d\n",it,bad,candidates.size(),unsafe);fflush(stdout);
            if(score==0)break;
            // active is set by the audit.
        }else {
            for(int i:candidates)projectTet(i);
            constrain();
        }
    }
    copy(best.begin(),best.end(),p);
    for(int pass=0;pass<24;pass++){
        
#pragma omp parallel for schedule(static) if(nc>12000) num_threads(6)
    for(int i=0;i<nf;i++)geom(i);
        centres();
        int failures=0;faults();
        vector<char> restore(nc),back(np);
        for(int i=0;i<nf;i++)if(cost[i]>baseline[i]){
            failures++;
            if(pass<5){
                for(int j=off[i];j<off[i+1];j++)back[v[j]]=1;
            }else{restore[own[i]]=1;if(i<ni)restore[nei[i]]=1;}
        }
        if(!failures)break;
        printf("rollback %d: %d faces\n",pass,failures);
        for(int c=0;c<nc;c++)if(restore[c])
            for(int i:cf[c])for(int j=off[i];j<off[i+1];j++){
                back[v[j]]=1;
            }
        for(int t=0;t<np;t++)if(back[t]&&column[t]>=0)
            for(int r=0;r<=depth;r++)back[stack[column[t]*(depth+1)+r]]=1;
        for(int t=0;t<np;t++)if(back[t])p[t]=initial[t]+(pass<7?.55:0.)*(p[t]-initial[t]);
    }
    
#pragma omp parallel for schedule(static) if(nc>12000) num_threads(6)
    for(int i=0;i<nf;i++)geom(i);
#include "local.hpp"
    int remaining=0,locked=0,bound=0;
#pragma omp parallel for schedule(static) if(nc>12000) num_threads(6) reduction(+:remaining,locked,bound)
    for(int c=0;c<nc;c++){
        double worst=-1e-6;int I=-1,J=-1;
        for(int i:cf[c])for(int j:cf[c])if(i!=j){
            V d=f[j].c-f[i].c;
            double q=(own[i]==c?1.:-1.)*dot(d,f[i].n)/max(mag(d),1e-100);
            if(q>worst)worst=q,I=i,J=j;
        }
        if(I>=0){
            ++remaining;
            bound+=I>=ni||J>=ni;
            int movable=0;
            for(int i:{I,J})for(int j=off[i];j<off[i+1];j++)movable+=h[v[j]]>0;
            locked+=!movable;
            if(false){
                printf("cell %d dot %g movable %d\n",c,worst,movable);
                for(int i:{I,J}){
                    printf(" f%d",i);
                    for(int j=off[i];j<off[i+1];j++)printf(" %d%s",v[j],h[v[j]]?"":"*");
                    printf("\n");
                }
            }
        }
    }
    printf("remaining %d fixed pairs %d boundary pairs %d\n",remaining,locked,bound);
    return remaining;
} catch(...){return -1;}
