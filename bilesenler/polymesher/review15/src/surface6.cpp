// Select cuts of the future wall polygons on the unextruded triangular surface.
// A cut must be an existing edge internal to one CAD face. No vertex is moved.
// The caller passes the cuts to the layer generator and the dual of its cap.
#include "pm_surf.hpp"
#include <cstdio>
#include <set>

using namespace std;
using namespace pmsf;

vector<pair<int,int>> surfaceBL6(const vector<V3>& p, const vector<array<int,3>>& tri,
    const vector<int>& face,const vector<char>& wall,const vector<uint64_t>& features,bool strict)
{
    vector<int> val(p.size()), count(p.size()+1);
    for(auto key:features){
        ++val[int(key>>32)];++val[int(uint32_t(key))];
    }
    for(auto t:tri)for(int v:t)++count[v+1];
    partial_sum(count.begin(),count.end(),count.begin());
    vector<int> pos=count,incident(count.back());
    for(int i=0;i<int(tri.size());++i)for(int v:tri[i])incident[pos[v]++]=i;
    auto marked=[&](int a,int b){return binary_search(features.begin(),features.end(),edgeKey(a,b));};
    set<pair<int,int>> chosen;
    int junctions=0,sectors=0,skipped=0;
    constexpr double deg=57.29577951308232;
    struct Arc { int to,t; double angle; };
    for(int v=0;v<int(p.size());++v){
        if(val[v]<3)continue;
        map<int,Arc> fan;
        bool valid=true;
        for(int j=count[v];j<count[v+1];j++){
            int i=incident[j];auto t=tri[i];
            if(!wall[i]){valid=false;break;}
            int k=0;while(t[k]!=v)++k;
            int a=t[(k+1)%3],b=t[(k+2)%3];
            V3 u=p[a]-p[v],w=p[b]-p[v];
            double angle=deg*atan2(norm(cross(u,w)),dot(u,w));
            if(!(angle>1e-3 && angle<179.999) || !fan.emplace(a,Arc{b,i,angle}).second){valid=false;break;}
        }
        if(!valid)continue;
        ++junctions;
        for(const auto& entry:fan){
            int first=entry.first;
            if(!marked(v,first))continue;
            vector<int> ring{first};
            vector<double> sum{0.};
            int w=first;
            do {
                auto it=fan.find(w);
                if(it==fan.end() || ring.size()>fan.size() || face[it->second.t]!=face[entry.second.t])break;
                w=it->second.to;
                ring.push_back(w);
                sum.push_back(sum.back()+it->second.angle);
            }while(!marked(v,w));
            int n=int(ring.size())-1;
            double total=sum.back();
            if(w==first || !marked(v,w) || n<2 || total<=(strict?185.:202.))continue;
            ++sectors;
            double best=1e20;
            int k=-1,l=-1;
            auto candidate=[&](int a,int b){
                // Keep child sectors away from slivers. A split ending at another
                // crease can also divide the neighbouring polygon, so penalise it.
                double A=sum[a],B=sum[b]-sum[a],C=b<n?total-sum[b]:B;
                double lo=min({A,B,C}),hi=max({A,B,C});
                if(lo<42 || hi>173)return;
                double penalty=hi+.20*(hi-lo)+(b<n?24.:0.);
                for(int j : {a,b})if(j<n){
                    int u=ring[j];
                    if(val[u]>=3)return;
                    if(val[u])penalty+=18.;
                    double h=norm(p[v]-p[u]);
                    double h0=norm(p[v]-p[ring[j-1]]),h1=norm(p[v]-p[ring[j+1]]);
                    if(h<.35*min(h0,h1) || h>2.5*max(h0,h1))return;
                    penalty+=6.*abs(log(2.*h/(h0+h1)));
                }
                if(penalty<best){best=penalty;k=a;l=b;}
            };
            for(int a=1;a<n;a++){
                candidate(a,n);
                if(strict||total>275.)for(int b=a+1;b<n;b++)candidate(a,b);
            }
            if(k<0){skipped++;continue;}
            chosen.insert(minmax(v,ring[k]));
            if(l<n)chosen.insert(minmax(v,ring[l]));
        }
    }
    printf("[SURF6] mode=%s junctions=%d reflex=%d skipped=%d cuts=%zu moved=0\n",
        strict?"strict":"auto",junctions,sectors,skipped,chosen.size());
    return {chosen.begin(),chosen.end()};
}
