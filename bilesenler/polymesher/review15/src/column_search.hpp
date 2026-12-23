// Project the entire rail onto the thickness constraints, not only the
// offending vertex. Test the resulting geometry over its full cell star.
    if(reference&&depth){
        vector<int> rails;
        for(int t=0;t<np;t++)if(todo[t]&&column[t]>=0)rails.push_back(column[t]);
        sort(rails.begin(),rails.end());rails.erase(unique(rails.begin(),rails.end()),rails.end());
        for(int i:rails){
            const int* r=stack+(depth+1)*i;
            cells.clear();faces.clear();
            auto include=[&](int c){
                if(mark[c])return;
                mark[c]=1;cells.push_back(c);
                for(int k:cf[c])if(!seen[k])seen[k]=1,faces.push_back(k);
            };
            for(int k=1;k<=depth;k++)for(int j:pf[r[k]]){
                include(own[j]);if(j<ni)include(nei[j]);
            }
            for(int j:faces)seen[j]=0;
            for(int c:cells)mark[c]=0;
            Score S=score();if(!S.bad&&!S.tets)continue;
            vector<V> base,trial,best;
            for(int j=0;j<=depth;j++)base.push_back(p[r[j]]);
            best=base;
            auto put=[&](const vector<V>& q){
                for(int j=1;j<=depth;j++)p[r[j]]=q[j];
                for(int j=1;j<=depth;j++)for(int k:pf[r[j]])geom(k);
                for(int c:cells)centre(c);
            };
            V axis=initial[r[depth]]-initial[r[0]];
            axis=(1./max(1.e-100,mag(axis)))*axis;
            V u=cross(axis,abs(axis.x)<.8?V{1,0,0}:V{0,1,0});
            u=(1./max(1.e-100,mag(u)))*u;V w=cross(axis,u);
            double theta=sweep*1.22;
            for(int k=1;k<=depth;k++)if(h[r[k]]&&todo[r[k]]){
                double radius=.42*mag(initial[r[k]]-initial[r[k-1]])*pow(.53,sweep%7);
                for(V dir:{axis,cos(theta)*u+sin(theta)*w,cos(theta)*w-sin(theta)*u}){
                    for(double sign:{1.,-1.}){
                        trial=base;
                        for(int j=1;j<=depth;j++)if(h[r[j]])
                            trial[j]=trial[j]+(sign*radius*(sweep%2?(j==k?1.:0.):min(1.,double(j)/k)))*dir;
                        bool ok=true;
                        for(int j=1;j<=depth;j++){
                            V e=trial[j]-trial[j-1],b=initial[r[j]]-initial[r[j-1]];
                            double L=mag(b),tol=j==1?.05:.12;
                            V n=(1./L)*b;
                            double x=dot(e,n);
                            if(x<(1-tol)*L||mag(e)>(1+tol)*L){
                                if(!h[r[j]]){ok=false;break;}
                                V side=e-x*n;
                                x=clamp(x,(1.-tol)*L,(1.+tol)*L);
                                double cap=sqrt(max(0.,(1+tol)*(1+tol)*L*L-x*x));
                                trial[j]=trial[j-1]+x*n+min(1.,cap/max(mag(side),1e-100))*side;
                            }
                            if(mag(trial[j]-initial[r[j]])>limit*h[r[j]]+1.e-14*L){ok=false;break;}
                        }
                        if(!ok)continue;
                        put(trial);
                        Score T=score();
                        if(T.improves(S))S=T,best=trial;
                    }
                }
            }
            put(best);
            for(int c:cells)dirtyCell[c]=1;
            for(int j:faces)dirtyFace[j]=1;
        }
    }
