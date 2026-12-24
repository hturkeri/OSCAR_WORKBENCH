// A swept column is an ordered list of mesh vertices, from wall to core.
// Bound axial thickness and total edge length together, measured from the input.
    vector<int> column(np,-1);
    for(int r=0;r<ncol;r++)for(int j=0;j<=depth;j++){
        int t=stack[r*(depth+1)+j];
        if(t<0||t>=np||column[t]>=0)return -1;
        column[t]=r;
    }
    auto constrain=[&](){
        dirty.clear();
        for(int r=0;r<ncol;r++){
            const int* s=stack+r*(depth+1);
            bool revert=false;
            // Move the lower endpoint as well when an upper correction needs
            // more height. Never propagate a displacement into a fixed wall.
            for(int j=depth;j>1;j--){
                int a=s[j-1],b=s[j];
                if(!h[a])continue;
                V w=initial[b]-initial[a],edge=p[b]-p[a];
                double L=mag(w);if(L<=0)continue;
                V axis=(1./L)*w;
                double x=dot(edge,axis);
                if(x>=.88*L&&mag(edge)<=1.12*L)continue;
                V shift=(x<.88*L)?(x-.88*L)*axis:(1.-1.12*L/mag(edge))*edge;
                V q=p[a]+.65*shift;
                if(mag(q-initial[a])<limit*h[a]){
                    p[a]=q;
                    for(int k:pf[a])if(!seen[k])dirty.push_back(k),seen[k]=1;
                }
            }
            for(int j=1;j<=depth;j++){
                int a=s[j-1],b=s[j];
                V w=initial[b]-initial[a];
                double L=mag(w);
                if(!(L>0)){revert=true;break;}
                V axis=(1./L)*w;
                double tol=j==1?.05:.12;
                V edge=p[b]-p[a];
                double x=dot(axis,edge);
                if(x>=(1.-tol)*L && mag(edge)<=(1.+tol)*L)continue;
                if(!h[b]){revert=true;break;}
                V side=edge-x*axis;
                double u=clamp(x,(1.-tol)*L,(1.+tol*.8)*L);
                double cap=sqrt(max(0.,(1.+tol)*(1.+tol)*L*L-u*u));
                V q=p[a]+u*axis+min(1.,cap/max(mag(side),1.e-100))*side;
                if(mag(q-initial[b])>limit*h[b]+1.e-14*L){revert=true;break;}
                p[b]=q;
                for(int k:pf[b])if(!seen[k])dirty.push_back(k),seen[k]=1;
            }
            if(revert)for(int j=1;j<=depth;j++){
                int t=s[j];p[t]=initial[t];
                for(int k:pf[t])if(!seen[k])dirty.push_back(k),seen[k]=1;
            }
        }
        for(int k:dirty){refresh(k);seen[k]=0;}
    };
