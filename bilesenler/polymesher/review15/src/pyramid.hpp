// Project offending tetrahedra for a common fan origin on both sides of a face.
    vector<int> candidates;
    auto refresh=[&](int i){
        geom(i);active[own[i]]=1;if(i<ni)active[nei[i]]=1;
    };
    auto restrictMove=[&](int t,V move){
        double len=mag(move);
        if(len>.08*h[t])move=(.08*h[t]/len)*move;
        V delta=p[t]-initial[t]+move;
        if(mag(delta)>limit*h[t])delta=(limit*h[t]/mag(delta))*delta;
        p[t]=initial[t]+delta;
        for(int k:pf[t])if(!seen[k])dirty.push_back(k),seen[k]=1;
    };
    auto centre=[&](int c){
        V ref{},sum{};double w=0;
        for(int i:cf[c])ref=ref+f[i].c;
        ref=(1./cf[c].size())*ref;
        for(int i:cf[c]){
            V d=f[i].c-ref;double weight=(own[i]==c?1.:-1.)*f[i].area*dot(f[i].n,d);
            sum=sum+weight*d; w+=weight;
        }
        cc[c]=ref+(.75/max(w,1.e-100))*sum;
    };
    auto projectTet=[&](int i){
        centre(own[i]);if(i<ni)centre(nei[i]);
        int count=off[i+1]-off[i];
        struct Hit{int x,y,z,c;V gx,gy,gz;double gap;};
        Hit pick{};double optimum=1.e100;
        for(int k=-1;k<count;k++){
            int X=k<0?-1:v[off[i]+k]; V x=k<0?f[i].c:p[X];
            double worst=0;Hit hit{};
            for(int j=1;j<(k<0?count+1:count-1);j++){
                int Y=v[off[i]+(k+j)%count],Z=v[off[i]+(k+j+1)%count];
                V y=p[Y],z=p[Z],nt=cross(y-x,z-x);
                for(int side=0;side<1+(i<ni);side++){
                    int c=side?nei[i]:own[i];
                    double sign=side?-1.:1.;
                    V r=x-cc[c];
                    double gap=1.e-6*f[i].area*mag(r)-sign*dot(nt,r);
                    if(gap<=0)continue;
                    V gy=sign*cross(z-x,r),gz=sign*cross(r,y-x),gx=sign*nt-gy-gz;
                    double scale=(X<0?0:mag(h[X]*gx))+mag(h[Y]*gy)+mag(h[Z]*gz)+.001*mag(nt)*mag(r);
                    double severity=gap/max(scale,1.e-100);
                    if(severity>worst){worst=severity;hit={X,Y,Z,c,gx,gy,gz,gap};}
                }
            }
            if(k<0&&!worst)continue;
            if(!worst)return;
            if(worst<optimum){optimum=worst;pick=hit;}
            if(k<0)break;
        }
        ids.clear();dirty.clear();
        auto add=[&](int t,V g){
            if(!h[t])return;
            if(!used[t]){ids.push_back(t);used[t]=1;grad[t]={};}
            grad[t]=grad[t]+g;
        };
        if(pick.x>=0)add(pick.x,pick.gx);
        else for(int j=off[i];j<off[i+1];j++)add(v[j],(1./count)*pick.gx);
        add(pick.y,pick.gy);add(pick.z,pick.gz);
        if(ids.empty()){
            V g= -1.*(pick.gx+pick.gy+pick.gz);
            int c=pick.c;
            for(int k:cf[c]){
                for(int j=off[k];j<off[k+1];j++)
                    add(v[j],(1./(cf[c].size()*(off[k+1]-off[k])))*g);
            }
        }
        double denom=0;
        for(int t:ids)denom+=dot(grad[t],grad[t])*h[t]*h[t];
        for(int t:ids){
            used[t]=0;
            if(denom>1e-100)restrictMove(t,(1.04*pick.gap*h[t]*h[t]/denom)*grad[t]);
        }
        for(int k:dirty){refresh(k);seen[k]=0;}
    };
