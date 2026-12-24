// Penalize corner reversals in the original face plane, including re-entrant corners.
if(params[5]>0.){
   const double* z=ref+8LL*i; V nh=V{z[0],z[1],z[2]}/z[3];
   for(int j=b;j<end;j++){
     int aa=v[j==b?end-1:j-1],bb=v[j],cc=v[j+1==end?b:j+1];
     V u0=base[bb]-base[aa],v0=base[cc]-base[bb];
     double old=dot(cross(u0,v0),nh);
     if(std::abs(old)<1e-7*z[3])continue;
     V u=p[bb]-p[aa],w=p[cc]-p[bb];
     double mag=std::max(.025*z[3],std::abs(old));
     double sign=old>0.?1.:-1.;
     double t=(.19*std::abs(old)-sign*dot(cross(u,w),nh))/mag;
     if(t<=0.)continue;
     double g=-cost(t,params[5])*sign/mag;
     V a=cross(w,nh)*g,c=cross(nh,u)*g;
     grad[aa]-=a;grad[bb]+=a-c;grad[cc]+=c;
   }
}
