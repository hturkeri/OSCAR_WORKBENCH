// Supporting planes of adjacent faces and signed centre-fan tetrahedra.
// Called after computing face and cell centres, before reverse propagation.
if(params[12]>0 || params[13]>0){
 vector<vector<int>> links(nc);
 for(int i=0;i<nf;i++){
   if(active[o[i]])links[o[i]].push_back(i);
   if(i<ni && active[n[i]])links[n[i]].push_back(i);
 }
 for(int id=0;id<nc;id++)if(active[id]){
   auto &c=C[id];
   for(int i:links[id]){
     auto &f=F[i];double sg=o[i]==id?1.:-1.;
     double S=norm(f.s);V N=f.s*(sg/S);
     if(params[12]>0)for(int j:links[id])if(i!=j){
        V r=F[j].c-f.c;
        double L=norm(r),d=dot(r,N)/L;
                if(d<=-.00045)continue;
        double h=d+.00045,cap=.000196;
        loss+=params[12]*cap*std::log1p(h*h/cap);
        double g=2*params[12]*h/(1.+h*h/cap);
        if(g){
          V dr=(N-r*(d/L))*(g/L);
          F[j].dc+=dr;f.dc-=dr;
          f.ds+=(r/L-N*d)*(sg*g/S);
        }
     }
     if(params[13]>0){
        V r=f.c-c.x;
        int b=off[i],end=off[i+1];
        double* z=ref+8LL*i;
        double scale=z[3]*z[4]/(end-b);
        for(int j=b;j<end;j++){
          int u=v[j],w=v[j+1==end?b:j+1];
          V x=p[u]-f.c,y=p[w]-f.c,t=cross(x,y);
          #ifdef MARGINAL
          const double diff=params[15]-sg*dot(t,r)/scale;
          if(diff<=0)continue;
          const double k2=params[17];
          loss+=params[13]*k2*std::log1p(diff*diff/k2);
          const double g=-sg*2.*params[13]*diff/((1.+diff*diff/k2)*scale);
#else
          double g=-sg*cost(.0001-sg*dot(t,r)/scale,params[13])/scale;
#endif
          if(g){
             V gx=cross(y,r)*g,gy=cross(r,x)*g,gr=t*g;
             grad[u]+=gx;grad[w]+=gy;f.dc+=gr-gx-gy;c.dx-=gr;
          }
        }
     }
   }
 }
}



