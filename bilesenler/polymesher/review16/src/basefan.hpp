// Choose a common owner/neighbour base only once. Re-evaluate from scratch
// during the independent audit, including all other possible bases.
for(int i=0;i<nf;i++){
 if(!active[o[i]] && (i>=ni || !active[n[i]]))continue;
 int b=off[i],sz=off[i+1]-b;
 if(sz<4)continue;
 auto at=[&](int j){return v[b+(j>=sz?j-sz:j)];};
 double *z=ref+8LL*i;
 const double scale=2*z[3]*z[4]/double(sz-2);
 if(init){
   int arg=0;double best=-1.e100;
   for(int j=0;j<sz;j++){
      V B=p[at(j)],r=B-C[o[i]].x,w=i<ni?C[n[i]].x-B:r;
      double lo=norm(r),ln=norm(w),m=1.e100;
      for(int k=1;k<sz-1 && m>best;k++){
         V t=cross(p[at(j+k)]-B,p[at(j+k+1)]-B);
         m=std::min(m,std::min(dot(t,r)/lo,dot(t,w)/ln));
      }
      if(m>best){best=m;arg=j;}
   }
   z[7]=arg;
 }
 int j=int(z[7]),a=at(j);
 V B=p[a];
 for(int k=1;k<sz-1;k++){
    int u=at(j+k),w=at(j+k+1);
    V x=p[u]-B,y=p[w]-B,t=cross(x,y);
    auto add=[&](int id,double sign){
       V r=B-C[id].x;
       double d=.00085-sign*dot(t,r)/scale;
       if(d<=0)return;
       const double s2=0.00018;
       loss+=params[14]*s2*std::log1p(d*d/s2);
       double g=-sign*2.*params[14]*d/((1.+d*d/s2)*scale);
       V gx=cross(y,r)*g,gy=cross(r,x)*g,gr=t*g;
       grad[u]+=gx;grad[w]+=gy;grad[a]+=gr-gx-gy;C[id].dx-=gr;
    };
    add(o[i],1.);if(i<ni)add(n[i],-1.);
 }
}

