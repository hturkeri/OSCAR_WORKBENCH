#include "pm_ofcheck.hpp"
#include <cstdio>
#include <set>
#include <map>
#include <tuple>
#include <numeric>
using namespace std;
using namespace ofc;
using Ring=vector<int>;
struct Face {
    int a=-1,b=-1;
    Ring z;
    V c{},n{};
    double area=0;
    int across(int t)const{return a==t?b:a;}
    void change(int t,int u){if(a==t)a=u;else if(b==t)b=u;}
};
struct Cell {Ring faces; V c{};double volume=0;};
struct Quality {
    int bad=0,tets=0,unsafe=0;
    double angle=0,severity=0;
    double score()const{return unsafe*1e6+bad+1.6*tets+.15*severity+.05*angle;}
};
struct Update {int id;Face f;};
using Patch=vector<Update>;
struct Grid {
    V* p;
    vector<Face> f;
    vector<Cell> cell;
    Ring next,level;
#ifdef PM_MESH_FINISH
    // Each appended cell inherits its original layer and column metadata.
    Ring appendedParents;
#endif
#include "collapse.hpp"
#include "core_split.hpp"
    void geom(Face& F){
        V r{},s{},N{};double w=0;
        auto& z=F.z;int l=int(z.size());
        for(int t:z)r=r+p[t];r=(1./l)*r;
        for(int j=0;j<l;j++){
            V x=p[z[j]]-r,y=p[z[(j+1)%l]]-r;
            V n=cross(x,y);double m=mag(n);
            N=N+n;w+=m;s=s+m*(x+y);
        }
        F.area=mag(N);
        F.c=r+(1./max(3*w,1e-100))*s;
        F.n=(1./max(F.area,1e-100))*N;
    }
    void centre(int c){
        auto& C=cell[c];
        if(C.faces.empty())return;
        V r{},s{};double w=0;
        for(int i:C.faces)r=r+f[i].c;
        r=(1./C.faces.size())*r;
        for(int i:C.faces){
            V d=f[i].c-r;
            double a=(f[i].a==c?1.:-1.)*f[i].area*dot(f[i].n,d);
            s=s+a*d;w+=a;
        }
        C.c=r+(.75/max(w,1.e-100))*s;C.volume=w/6;
    }
    double worst(int c){
        double high=-1;
        for(int i:cell[c].faces){
            V n=(f[i].a==c?1.:-1.)*f[i].n;
            for(int j:cell[c].faces)if(i!=j){
                V d=f[j].c-f[i].c;
                high=max(high,dot(n,d)/max(mag(d),1.e-100));
            }
        }
        return high;
    }
    int check(const Face& F,Quality& q){
        V co=cell[F.a].c,cn=F.b>=0?cell[F.b].c:F.c;
        V d=cn-co;
        double a=dot(F.n,F.c-co),b=dot(F.n,cn-F.c);
        if(F.area<=1.e-40||a<=0||(F.b>=0&&(min(a,b)<.05001*(a+b)||a+b<.343*mag(d))))return 2;
        V sv=F.c-co-(F.b>=0?(a/(a+b))*d:a*F.n);
        double sm=mag(sv),fd=F.b>=0?.2*mag(d):.4*a;
        if(sm>3.98*fd){
            for(int t:F.z)fd=max(fd,abs(dot(sv,p[t]-F.c))/sm);
            if(sm>3.98*fd)return 2;
        }
        if(F.b>=0)q.angle=max(q.angle,1.-(a+b)/mag(d));
        int count=int(F.z.size());
        auto at=[&](int j){return p[F.z[j%count]];};
        auto ok=[&](V x,V y,V z){
            V nt=cross(y-x,z-x);
            return dot(nt,x-co)>1.e-10*F.area*mag(x-co)&&(F.b<0||dot(nt,cn-x)>1.e-10*F.area*mag(cn-x));
        };
        for(int j=0;j<count;j++)if(!ok(F.c,at(j),at(j+1)))return 1;
        for(int j=0;j<count;j++){
            bool good=true;
            for(int k=1;k<count-1;k++)if(!ok(at(j),at(j+k),at(j+k+1))){good=false;break;}
            if(good)return 0;
        }
        return 1;
    }
    Quality inspect(const Ring& ids){
        Quality q;
        set<int> group(ids.begin(),ids.end());
        for(int c:ids)if(c>=0 && c<int(cell.size())&&!cell[c].faces.empty()){
            auto& C=cell[c];
            if(C.faces.size()<4||!(C.volume>0))q.unsafe++;
            double w=worst(c);
            if(w>=-1.1e-6)q.bad++,q.severity+=max(0.,w);
            for(int i:C.faces){
                if(f[i].a!=c&&group.count(f[i].a))continue;
                int k=check(f[i],q);q.unsafe+=k==2;q.tets+=k==1;
            }
        }
        return q;
    }
    void attach(int i){
        for(int c:{f[i].a,f[i].b})if(c>=0)cell[c].faces.push_back(i);
    }
    void detach(int i){
        for(int c:{f[i].a,f[i].b})if(c>=0){
            auto& r=cell[c].faces;r.erase(remove(r.begin(),r.end(),i),r.end());
        }
    }
    Quality apply(const Patch& edits,const Ring& ids,int added,bool keep){
        int nf=int(f.size()),nc=int(cell.size());
        cell.resize(nc+added);
        Patch undo;
        for(const auto& edit:edits){
            int i=edit.id;
            if(i<0){i=int(f.size());f.push_back(edit.f);}
            else {undo.push_back({i,f[i]});detach(i);f[i]=edit.f;}
            if(f[i].a>=0)geom(f[i]),attach(i);
        }
        for(int c:ids)if(c>=0)centre(c);
        Quality q=inspect(ids);
        if(!keep){
            for(int i=nf;i<int(f.size());i++)detach(i);
            f.resize(nf);
            for(auto& old:undo){detach(old.id);f[old.id]=move(old.f);attach(old.id);}
            cell.resize(nc);
            for(int c:ids)if(c>=0&&c<nc)centre(c);
        }
        return q;
    }
    // Starting with an outward wall loop, follow the same two rails to the cap.
    bool split(int wall,int depth,int start=-1,const Ring* group=nullptr,const Quality* prior=nullptr){
        Ring rings=f[wall].z; int m=int(rings.size());
        if(start>=0&&f[wall].a!=start)reverse(rings.begin(),rings.end());
        if(m<4||m>18)return false;
        vector<Ring> layers{rings},sides;
        Ring cells,caps{wall};int c=start<0?f[wall].a:start;
        for(int k=0;k<depth;k++){
            if(c<0)return false;
            Ring top;
            for(int t:layers.back()){
                if(next[t]<0)return false;
                top.push_back(next[t]);
            }
            int cap=-1;Ring side;
            set<int> up(top.begin(),top.end());
            for(int i:cell[c].faces)if(i!=caps.back()){
                if(set<int>(f[i].z.begin(),f[i].z.end())==up)cap=i;
                else side.push_back(i);
            }
            if(cap<0)return false;
            caps.push_back(cap);cells.push_back(c);layers.push_back(top);
            sides.push_back(side);c=f[cap].across(c);
        }
        if(c<0)return false;
        int nc=int(cell.size());
        Ring ids=cells;ids.push_back(c);
        if(start>=0)ids.push_back(f[wall].across(start));
        if(group)ids=*group;
        Quality before=prior?*prior:inspect(ids);
        if(!before.bad&&!before.tets)return false;
        for(int k=0;k<depth;k++)ids.push_back(nc+k);
        Patch best;double cost=before.score()-.2;
#ifdef PM_MESH_FINISH
        double volumeError=std::numeric_limits<double>::infinity();
#endif
        auto arc=[&](int k,int a,int b){
            Ring z;
            for(int j=a;;j=(j+1)%m){z.push_back(layers[k][j]);if(j==b)break;}
            return z;
        };
        for(int a=0;a<m;a++)for(int b=a+2;b<m;b++){
            if(a==0&&b==m-1)continue;
            bool duplicate=false;
            for(int k=0;k<=depth;k++){
                int other=f[caps[k]].across(k<depth?cells[k]:cells.back());
                if(other<0)continue;
                for(int j:cell[other].faces)if(j!=caps[k]){
                    const auto& z=f[j].z;
                    if(find(z.begin(),z.end(),layers[k][a])!=z.end()&&find(z.begin(),z.end(),layers[k][b])!=z.end())duplicate=true;
                }
            }
            if(duplicate)continue;
            Patch E;bool valid=true;
            for(int k=0;k<=depth&&valid;k++){
                int i=caps[k];Face left=f[i],right=f[i];
                left.z=arc(k,a,b);right.z=arc(k,b,a);
                if((k==0&&f[i].a!=cells[0])||(k>0&&f[i].a==cells[k-1])){
                    reverse(left.z.begin(),left.z.end());reverse(right.z.begin(),right.z.end());
                }
                if(k>0)right.change(cells[k-1],nc+k-1);
                if(k<depth)right.change(cells[k],nc+k);
                geom(left);geom(right);
                if(dot(left.n,f[i].n)<.65||dot(right.n,f[i].n)<.65||min(left.area,right.area)<.08*f[i].area){valid=false;break;}
                E.push_back({i,left});E.push_back({-1,right});
                if(k==depth)break;
                set<int> lset,rset;
                for(int r:{k,k+1}){
                    for(int t:arc(r,a,b))lset.insert(t);
                    for(int t:arc(r,b,a))rset.insert(t);
                }
                for(int j:sides[k]){
                    bool L=true,R=true;
                    for(int t:f[j].z)L&=lset.count(t)!=0,R&=rset.count(t)!=0;
                    if(L==R){valid=false;break;}
                    if(R){Face g=f[j];g.change(cells[k],nc+k);E.push_back({j,g});}
                }
                // The lower loop closes b -> a. Its common edge on the new side is a -> b.
                E.push_back({-1,Face{cells[k],nc+k,{layers[k][a],layers[k][b],layers[k+1][b],layers[k+1][a]}}});
            }
            if(!valid)continue;
            Quality q=apply(E,ids,depth,false);
#ifdef PM_MESH_FINISH
            if(f[wall].b<0 && before.tets && !q.unsafe && !q.tets && !q.bad){
                // For equally valid cuts minimise the change of the flux
                // integral over the wall. The rest of the exterior is fixed.
                double flux=0;
                for(int side=0;side<2;++side){
                    const Face& part=E[side].f;
                    flux+=part.area*dot(part.n,part.c-f[wall].c);
                }
                if(std::abs(flux)<volumeError){
                    volumeError=std::abs(flux);
                    best=move(E);
                }
                continue;
            }
            if(std::isfinite(volumeError))continue;
#endif
            if(!q.unsafe&&q.tets<=before.tets&&q.bad<=before.bad+1&&q.score()<cost)
                cost=q.score(),best=move(E);
        }
        if(best.empty())return false;
        apply(best,ids,depth,true);
#ifdef PM_MESH_FINISH
        appendedParents.insert(appendedParents.end(),cells.begin(),cells.end());
#endif
        return true;
    }
#include "retry.hpp"
};
