    // Repartition two coplanar wall columns without changing their outer loop.
    // A two-edge seam has a redundant midpoint. Keep this rail, but choose
    // different end rails. Require both stacks to meet the same core cell.
    bool redraw(int target){
        if(!depth)return false;
        int w=-1;
        for(int i:cell[target].faces)if(f[i].b<0){if(w>=0)return false;w=i;}
        if(w<0)return false;
        vector<tuple<double,Patch,Ring>> options;
        auto asSet=[](const Ring& r){return set<int>(r.begin(),r.end());};
        auto has=[&](const Ring& r,int x){return find(r.begin(),r.end(),x)!=r.end();};
        auto lift=[&](Ring z,int k){
            for(int& u:z)u=rails[column[u]*(depth+1)+k];
            return z;
        };
        auto baseOK=[&](int i){
            for(int t:f[i].z)if(column[t]<0||rails[column[t]*(depth+1)]!=t)return false;
            return true;
        };
        if(!baseOK(w))return false;
        const Ring source=cell[target].faces;
        for(int seam:source){
            int b=f[seam].across(target);
            if(b<0||f[seam].z.size()!=6)continue;
            int u=-1;
            for(int i:cell[b].faces)if(f[i].b==f[w].b)u=i;
            if(u<0||!baseOK(u)||dot(f[w].n,f[u].n)<1.-1.e-10)continue;
            map<int,int> links;
            int mid=-1;int common=0;
            const Ring &wa=f[w].z,&wb=f[u].z;
            for(int x:wa)if(has(wb,x))common++;
            if(common!=3)continue;
            bool valid=true;
            for(int idx:{w,u}){
                const auto& z=f[idx].z;const auto& other=idx==w?wb:wa;
                for(int j=0;j<int(z.size());j++){
                    int x=z[j],y=z[(j+1)%z.size()];
                    if(abs(dot(f[w].n,p[x]-f[w].c))>1.e-8*sqrt(f[w].area))valid=false;
                    if(has(other,x)&&has(other,y))continue;
                    if(!links.emplace(x,y).second)valid=false;
                }
            }
            if(!valid||links.size()<4||links.size()>22)continue;
            for(int t:wa)if(!links.count(t)&&has(wb,t))mid=t;
            if(mid<0 || links.size()+4!=wa.size()+wb.size())continue;
            Ring outer;
            int start=links.begin()->first,cur=start;
            for(size_t j=0;j<links.size();j++){
                if(!links.count(cur)||has(outer,cur))break;
                outer.push_back(cur);cur=links.at(cur);
            }
            if(outer.size()!=links.size()||cur!=start)continue;
            Ring A{target},B{b},fa{w},fb{u},shared,ids;
            vector<Ring> sides;
            for(int k=0;k<depth;k++){
                int a=A.back(),d=B.back(),sa=-1,ca=-1,cb=-1;
                if(a<0||d<0||a==d){valid=false;break;}
                Ring side;ids.push_back(a);ids.push_back(d);
                for(int c:{a,d}){
                    auto top=asSet(lift(c==a?wa:wb,k+1));
                    for(int i:cell[c].faces){
                        if(i==(c==a?fa.back():fb.back()))continue;
                        if(f[i].across(c)==(c==a?d:a)){sa=i;continue;}
                        if(asSet(f[i].z)==top)(c==a?ca:cb)=i;
                        else side.push_back(i);
                    }
                }
                if(sa<0||ca<0||cb<0||f[sa].z.size()!=6||f[ca].b<0||f[cb].b<0||asSet(side).size()!=side.size()){valid=false;break;}
                sides.push_back(side);shared.push_back(sa);
                fa.push_back(ca);fb.push_back(cb);A.push_back(f[ca].across(a));B.push_back(f[cb].across(d));
            }
            if(!valid||A.back()<0||A.back()!=B.back())continue;
            ids.push_back(A.back());
            if(asSet(ids).size()!=ids.size())continue;
            int m=int(outer.size());
            auto arc=[&](int i,int j){
                Ring r;
                for(;;i=(i+1)%m){r.push_back(outer[i]);if(i==j)break;}
                r.push_back(mid);return r;
            };
            for(int i=0;i<m;i++)for(int j=i+1;j<m;j++){
                Ring left=arc(i,j),right=arc(j,i);
                auto overlap=[&](const Ring& z){int n=0;for(int x:z)n+=has(wa,x);return n;};
                if(overlap(left)<overlap(right)){swap(left,right);}
                if(asSet(left)==asSet(wa))continue;
                Patch E;valid=true;
                for(int k=0;k<=depth&&valid;k++){
                    Ring l=lift(left,k),r=lift(right,k);
                    for(int idx:{fa[k],fb[k]}){
                        Face h=f[idx];h.z=idx==fa[k]?l:r;
                        if(k>0&&h.a==(idx==fa[k]?A[k-1]:B[k-1]))reverse(h.z.begin(),h.z.end());
                        geom(h);
                        if(dot(h.n,f[idx].n)<.55){valid=false;break;}
                        E.push_back({idx,h});
                    }
                    if(!valid||k==depth)break;
                    Ring lt=lift(left,k+1),rt=lift(right,k+1);
                    Face h=f[shared[k]];
                    h.z={l.front(),l.back(),l[l.size()-2],lt[lt.size()-2],lt.back(),lt.front()};
                    if(h.a!=A[k])reverse(h.z.begin(),h.z.end());
                    E.push_back({shared[k],h});
                    for(int s:sides[k]){
                        bool L=true,R=true;
                        for(int t:f[s].z){L&=has(l,t)||has(lt,t);R&=has(r,t)||has(rt,t);}
                        if(L==R){valid=false;break;}
                        Face z=f[s];
                        int from=L?B[k]:A[k],to=L?A[k]:B[k];
                        if(z.a==from||z.b==from){z.change(from,to);E.push_back({s,z});}
                    }
                }
                if(!valid)continue;
                auto q=apply(E,ids,0,false);
                double score=q.unsafe*4.+q.tets*2.+q.bad+q.severity+.04*q.angle+.0001*E.size();
                if(q.unsafe<=3 && q.tets<=6 && q.bad<=6)options.emplace_back(score,E,ids);
            }
        }
        stable_sort(options.begin(),options.end(),[](const auto& a,const auto& b){return get<0>(a)<get<0>(b);});
        int attempt=0;
        for(auto& item:options){
            auto& edits=get<1>(item);auto& region=get<2>(item);
            if(++attempt>6)break;
            Patch back;
            for(auto& e:edits)back.push_back({e.id,f[e.id]});
            auto replace=[&](const Patch& patch){
                for(const auto& e:patch){
                    for(int t:f[e.id].z){
                        auto& a=incident[t];a.erase(remove(a.begin(),a.end(),e.id),a.end());
                    }
                    for(int t:e.f.z)incident[t].push_back(e.id);
                }
                return apply(patch,region,0,true);
            };
            auto q=replace(edits);
            printf("redraw %d %d options %d bad %d tet %d unsafe %d\n",target,attempt,int(options.size()),q.bad,q.tets,q.unsafe);
            if(!q.bad&&!q.tets&&!q.unsafe)return true;
            if(solve(target,1,&region))return true;
            replace(back);
        }
        return false;
    }

