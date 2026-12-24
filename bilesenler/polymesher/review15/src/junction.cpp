// Local repair of a layer / core junction. Keep the exterior geometry and all
// layer vertices. The original stack is the reference for the thickness bounds.
#include "topology.cpp"
using Vec=vector<double>;
struct Local : Grid {
    vector<Ring> incident;
    Ring column;
    vector<char> fixed;
    const V* ref;
    const int* rails;
    int depth;
    double limit;
    int history=30;
    bool polish=false;
    // Cosine and skewness targets include a small guard against roundoff.
    double cosGoal=.4230,skewGoal=2.995;
    bool high(int i)const{
        return value({3,i})>0 || value({4,i})>0;
    }
    double margin=.00001;
    double interior=0.;
    double side(int c,int i,int j)const{
        V d=f[j].c-f[i].c;
        return (f[i].a==c?1.:-1.)*dot(f[i].n,d)/max(1e-60,mag(d));
    }
    // Positive values are constraint violations. All constraints are dimensionless.
    // 0 plane pair, 1 axial projection, 2 length, 3 angle and weight,
    // 4 skewness, 5 face fan, 6 best vertex-based tet decomposition.
    struct Constraint {int type,i,j,k;};
    double value(Constraint r)const{
        if(r.type==0)return side(r.i,r.j,r.k)+margin;
        if(r.type==1||r.type==2){
            V a=ref[r.j]-ref[r.i],b=p[r.j]-p[r.i];
            double tol=r.k==1?.05:.12;
            return r.type==1?1.-tol+1e-7-dot(a,b)/dot(a,a):mag(b)/mag(a)-1.-tol+1e-7;
        }
        const Face& F=f[r.i];
        V co=cell[F.a].c,cn=F.b>=0?cell[F.b].c:F.c;
        V d=cn-co;
        double a=dot(F.n,F.c-co),b=dot(F.n,cn-F.c),L=max(mag(d),1e-60);
        if(r.type==3)return F.b>=0?max((polish?cosGoal:.344)-(a+b)/L,.051-min(a,b)/max(a+b,1.e-60)):1.e-5-a/L;
        if(r.type==4){
            V sv=F.c-co-(F.b>=0?(a/max(1e-60,a+b))*d:a*F.n);
            double sm=mag(sv),fd=F.b>=0?.2*L:.4*a;
            double goal=polish?skewGoal:3.85;
            if(sm<goal*fd)return -1;
            for(int t:F.z)fd=max(fd,abs(dot(sv,p[t]-F.c))/max(1e-60,sm));
            return sm/max(fd,1e-60)-goal;
        }
        int m=int(F.z.size());
        auto at=[&](int k){return p[F.z[k%m]];};
        auto tet=[&](V x,V y,V z){
            V n=cross(y-x,z-x);
            double g=dot(n,x-co)/max(1.e-60,mag(x-co));
            if(F.b>=0)g=min(g,dot(n,cn-x)/max(1.e-60,mag(cn-x)));
            return 1.e-7-g/max(1.e-60,F.area);
        };
        if(r.type==5)return tet(F.c,at(r.j),at(r.j+1));
        double best=1.e30;
        for(int k=0;k<m;k++){
            double bad=-1e30;
            for(int j=1;j<m-1;j++)bad=max(bad,tet(at(k),at(k+j),at(k+j+1)));
            best=min(best,bad);if(best<0)return best;
        }
        return best;
    }
#include "relax_layers.hpp"
#include "repartition.hpp"
    bool solve(int target,int mode,const Ring* region=nullptr) {
        set<int> vars,cs,fs,cols;
        auto add=[&](int i){
            for(int t:f[i].z)if(!fixed[t]){
                vars.insert(t);
                if(column[t]>=0)cols.insert(column[t]);
            }
        };
        for(int i:cell[target].faces)for(int j:cell[target].faces)if(i!=j && side(target,i,j)>-1e-6)add(i),add(j);
        if(mode)for(int i:cell[target].faces)add(i);
        if(region)for(int c:*region)for(int i:cell[c].faces)add(i);
        if(mode){
            auto seeds=vars;
            for(int t:seeds)for(int i:incident[t])for(int c:{f[i].a,f[i].b})if(c>=0&&c!=target&&worst(c)>-1.e-6)
                for(int j:cell[c].faces)add(j);
        }
        if(mode>1){
            auto old=vars;
            for(int t:old)for(int i:incident[t])add(i);
        }
        for(int c:cols)for(int j=1;j<=depth;j++){
            int t=rails[c*(depth+1)+j];if(!fixed[t])vars.insert(t);
        }
        if(vars.empty()||vars.size()>320)return false;
        Ring nodes(vars.begin(),vars.end());
        vector<V> start;
        Vec scale;
        int n=int(nodes.size());
        for(int t:nodes){
            start.push_back(p[t]);
            double h=1e50;Vec lengths;
            for(int i:incident[t]){
                const auto& F=f[i];
                cs.insert(F.a);if(F.b>=0)cs.insert(F.b);
                for(size_t k=0;k<F.z.size();k++)if(F.z[k]==t)lengths.push_back(mag(ref[t]-ref[F.z[(k+1)%F.z.size()]]));
            }
            // The median incident edge is a local scaling length; a single
            // short edge should not freeze the entire point neighbourhood.
            sort(lengths.begin(),lengths.end());h=lengths[lengths.size()/2];
            if(!(h>0&&h<1e49))return false;
            scale.push_back(h);
        }
        Ring ids(cs.begin(),cs.end());
        for(int c:ids)for(int i:cell[c].faces)fs.insert(i);
        Ring changed;
        for(int i:fs)for(int t:f[i].z)if(vars.count(t)){changed.push_back(i);break;}
        auto refresh=[&](){
            for(int i:changed)geom(f[i]);
            for(int c:ids)centre(c);
        };
        auto setx=[&](const Vec& x){
            for(int j=0;j<n;j++)p[nodes[j]]=start[j]+scale[j]*V{x[3*j],x[3*j+1],x[3*j+2]};
            refresh();
        };
        auto reset=[&](){
            for(int j=0;j<n;j++)p[nodes[j]]=start[j];
            refresh();
        };
        vector<Constraint> active;
        // A small reserve in the objective avoids stagnation exactly on
        // thickness and tetrahedron bounds. Acceptance still uses value()
        // and inspect() on the actual mesh, without this extra margin.
        auto penalty=[&](Constraint c){
            return value(c)+(c.type==1||c.type==2||c.type>=5?interior:0.);
        };
        auto loss=[&](const Vec& x){
            setx(x);
            double s=0;active.clear();
            auto checkOne=[&](Constraint c){
                double y=penalty(c);
                if(y>0){active.push_back(c);s+=y*y;}
            };
            for(int c:ids)for(int i:cell[c].faces)for(int j:cell[c].faces)if(i!=j){
                V d=f[j].c-f[i].c;
                if((f[i].a==c?1.:-1.)*dot(f[i].n,d)>-0.00005*mag(d))checkOne({0,c,i,j});
            }
            for(int c:cols){
                const int* r=rails+c*(depth+1);
                for(int j=1;j<=depth;j++)for(int k:{1,2})checkOne({k,r[j-1],r[j],j});
            }
            for(int i:fs){
                checkOne({3,i});checkOne({4,i});
                for(int j=0;j<int(f[i].z.size());j++)checkOne({5,i,j});
                checkOne({6,i});
            }
            for(int j=0;j<n;j++){
                double y=mag(p[nodes[j]]-ref[nodes[j]])/scale[j]-limit;
                if(y>0)s+=y*y;
            }
            return s;
        };
        // Differentiate only constraints with positive loss, updating the incident
        // geometry after each perturbation. No derivative of a discrete index is used.
        auto gradient=[&](){
            Vec g(3*n);
            Vec weights;
            for(auto r:active)weights.push_back(2*penalty(r));
            for(int j=0;j<n;j++){
                int t=nodes[j];V hold=p[t];
                V rel=hold-ref[t];double r=mag(rel)/scale[j]-limit;
                Ring touched;
                for(int i:incident[t])for(int c:{f[i].a,f[i].b})if(c>=0)touched.push_back(c);
                sort(touched.begin(),touched.end());touched.erase(unique(touched.begin(),touched.end()),touched.end());
                // Only active constraints depending on a moving point contribute.
                // Keep their order to preserve the floating-point reduction.
                vector<size_t> hits;
                auto nearCell=[&](int c){return binary_search(touched.begin(),touched.end(),c);};
                for(size_t a=0;a<active.size();a++){
                    auto r=active[a];
                    if(r.type==0?nearCell(r.i):r.type<=2?(r.i==t||r.j==t):
                       (nearCell(f[r.i].a)||nearCell(f[r.i].b)))hits.push_back(a);
                }
                if(hits.empty()&&r<=0)continue;
                auto change=[&](V q){
                    p[t]=q;for(int i:incident[t])geom(f[i]);
                    for(int c:touched)centre(c);
                };
                int k=3*j;
                for(V dir:{V{1,0,0},V{0,1,0},V{0,0,1}}){
                    double v=0;
                    for(double sign:{-1.,1.}){
                        change(hold+(sign*1e-6*scale[j])*dir);
                        for(size_t a:hits)v+=sign*weights[a]*value(active[a]);
                    }
                    g[k++]=v/2e-6+(r>0?2*r*dot(rel,dir)/mag(rel):0.);
                }
                change(hold);
            }
            return g;
        };
        auto product=[](const Vec& a,const Vec& b){return inner_product(a.begin(),a.end(),b.begin(),0.);};
        auto axpy=[](Vec& q,double a,const Vec& x){for(size_t j=0;j<q.size();j++)q[j]+=a*x[j];};
        Vec x(3*n),g;
        // L-BFGS two-loop recursion with a backtracking line search.
        vector<Vec> S,Y;Vec rho;
        double s=loss(x);
        bool done=false;
        int it=0;
        for(;it<(polish?240:(region?550:2800));it++){
            if((it%4==0||s<1.e-12)&&worst(target)<-1.1e-6){
                bool ok=true;
                for(int c:cols){
                    auto r=rails+c*(depth+1);
                    for(int j=1;j<=depth;j++)for(int k:{1,2})
                        if(value({k,r[j-1],r[j],j})>9.99e-8)ok=false;
                }
                for(int j=0;j<n;j++)if(mag(p[nodes[j]]-ref[nodes[j]])>limit*scale[j]+1e-14)ok=false;
                if(polish)for(int i:fs)if(high(i))ok=false;
                if(ok){auto q=inspect(ids);if(!q.bad&&!q.tets&&!q.unsafe){done=true;break;}}
            }
            if(s<1e-22)break;
            Vec grad=gradient();
            if(!g.empty()){
                Vec diff=grad;axpy(diff,-1.,g);
                double den=product(diff,S.back());
                if(den>1e-20){Y.push_back(diff);rho.push_back(1./den);}
                else S.pop_back();
            }
            g=grad;
            int m=int(Y.size());
            Vec alpha(m);
            for(int j=m-1;j>=0;j--){alpha[j]=rho[j]*product(S[j],grad);axpy(grad,-alpha[j],Y[j]);}
            double coef=m?1./(rho.back()*product(Y.back(),Y.back())):min(1.,.16/max(1.e-30,sqrt(product(g,g))));
            for(double& z:grad)z*=coef;
            for(int j=0;j<m;j++)axpy(grad,alpha[j]-rho[j]*product(Y[j],grad),S[j]);
            double rate=1.,ds=product(g,grad);
            if(!(ds>0))break;
            Vec y;
            for(;rate>1.e-10;rate*=.5){
                y=x;axpy(y,-rate,grad);
                double t=loss(y);
                if(t<s-.0001*rate*ds){s=t;break;}
            }
            if(rate<=1.e-10)break;
            for(double& v:grad)v*=-rate;
            if(int(S.size())>=history){S.erase(S.begin());Y.erase(Y.begin());rho.erase(rho.begin());}
            S.push_back(grad);x.swap(y);
        }
        printf("fit %d mode %d n %d it %d loss %.4g worst %.5g ok %d\n",target,mode,n,it,s,worst(target),int(done));fflush(stdout);
        if(!done)reset();
        return done;
    }
};
extern "C" __declspec(dllexport) int junction(int np,int nf,int ni,int nc,V* p,int* a,int* v,int* own,int* nei,
    int depth,const int* stack,int ncol,const V* reference,double limit,int* stats,const int* patch)try{
    Local g;
    g.p=p;g.cell.resize(nc);g.f.reserve(nf+256);g.column.assign(np,-1);
    g.fixed.resize(np);g.incident.resize(np);
    g.depth=depth;g.rails=stack;g.ref=reference;g.limit=limit;
    for(int i=0;i<ncol;i++)for(int k=0;k<=depth;k++)g.column[stack[i*(depth+1)+k]]=i;
    for(int i=0;i<nf;i++){
        g.f.push_back({own[i],i<ni?nei[i]:-1-patch[i-ni],Ring(v+a[i],v+a[i+1])});
        g.geom(g.f.back());g.attach(i);
        for(int t:g.f.back().z){
            if(i>=ni)g.fixed[t]=1;
            g.incident[t].push_back(i);
        }
    }
    Ring targets;
    for(int c=0;c<nc;c++){
        g.centre(c);
        if(g.worst(c)>-1.e-6)targets.push_back(c);
    }
    stats[0]=int(targets.size());
    for(int c:targets)if(g.worst(c)>-1e-6&&g.redraw(c))stats[3]++;
    printf("Redrawn pairs %d\n",stats[3]);fflush(stdout);
    for(int c:targets)
        if(g.worst(c)>-1.e-6&&g.solve(c,2))stats[1]++;
    // Retry unresolved local minima with shorter L-BFGS history and a
    // larger interior margin. Both passes use the same quality checks.
    g.history=16;g.margin=.00004;
    for(int c:targets)if(g.worst(c)>-1.e-6&&g.solve(c,2))stats[1]++;
#ifdef PM_UNIFIED
    // Large point stars may exceed the limit in the wide stencil. Rebuild
    // the target list after the pair redraws and also try shorter stencils.
    Ring residual;
    for(int c=0;c<nc;c++)if(g.worst(c)>-1.e-6)residual.push_back(c);
    if(residual.size()<=32){
        for(int mode:{1,0,2}){
            g.history=mode==1?24:10;
            g.margin=mode==0?.000002:.000012;
            for(int c:residual)if(g.worst(c)>-1.e-6 && g.solve(c,mode))stats[1]++;
        }
        for(double reserve:{.0001,.0005,.00001}){
            g.interior=reserve;
            g.margin=reserve>.0001?.00004:.000008;
            g.history=36;
            for(int c:residual)if(g.worst(c)>-1.e-6){
                if(g.solve(c,1) || g.solve(c,2))stats[1]++;
            }
        }
        g.interior=0.;
    }
#endif
    for(int c=0;c<nc;c++)stats[2]+=g.worst(c)>-1.e-6;
    if(stats[2]==0 && stats[9]==0){
#ifdef PM_MESH_FINISH
        // Even a convex cell with good skewness may lack a common face
        // triangulation. Fit both incident cells before polishing the angles.
        Ring badTet;
        Quality audit;
        for(int i=0;i<nf && badTet.size()<=256;++i)
            if(g.check(g.f[i],audit)==1)badTet.push_back(i);
        if(badTet.size()<=256)for(int mode:{1,2})for(int i:badTet){
            const Face& face=g.f[i];
            if(g.check(face,audit)!=1)continue;
            if(mode==1)printf("Face tet %d (%d, %d), %d points\n",i,face.a,face.b,int(face.z.size()));
            Ring region{face.a};
            if(face.b>=0)region.push_back(face.b);
            if(g.solve(face.a,mode,&region))++stats[8];
        }
        printf("Face tet targets %d, local fits %d\n",int(badTet.size()),stats[8]);
        stats[8]=0;
        for(int i:badTet)if(g.check(g.f[i],audit)==1)++stats[8];
#endif
        g.polish=true;
        g.history=20;g.margin=.00001;
        Ring high;
        for(int i=0;i<nf;i++)if(g.high(i))high.push_back(i);
        stats[4]=int(high.size());
        // Treat the two cells jointly, then enlarge the stencil if necessary.
        if(high.size()<=256)for(int mode:{1,2})for(int i:high)if(g.high(i)){
            const Face& face=g.f[i];
            Ring region{face.a};if(face.b>=0)region.push_back(face.b);
            if(g.solve(face.a,mode,&region))stats[5]++;
        }
        stats[7]=g.relaxLayers(ncol);
        for(int i=0;i<nf;i++)stats[6]+=g.high(i);
        printf("Targets angle/skew %d -> %d, fits %d\n",stats[4],stats[6],stats[5]);fflush(stdout);
    }
    if(stats[3]){
        Ring order(nf);iota(order.begin(),order.end(),0);
        for(int i=0;i<ni;i++){
            auto& F=g.f[i];
            if(F.a>F.b)swap(F.a,F.b),reverse(F.z.begin(),F.z.end());
        }
        stable_sort(order.begin(),order.begin()+ni,[&](int i,int j){
            return tie(g.f[i].a,g.f[i].b)<tie(g.f[j].a,g.f[j].b);
        });
        int total=a[nf],pos=0;
        for(int i=0;i<nf;i++){
            const auto& F=g.f[order[i]];
            if(pos+int(F.z.size())>total)return -2;
            own[i]=F.a;if(i<ni)nei[i]=F.b;
            for(int t:F.z)v[pos++]=t;
            a[i+1]=pos;
        }
        if(pos!=total)return -3;
    }
    return 0;
}catch(...){return -1;}

