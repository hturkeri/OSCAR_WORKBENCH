// Reverse derivatives of the finite-volume geometry. All input loops are oriented.
#include <algorithm>
#include <cmath>
#include <vector>
using std::vector;
struct V{double x=0,y=0,z=0;};
inline V operator+(V a,V b){return {a.x+b.x,a.y+b.y,a.z+b.z};}
inline V operator-(V a,V b){return {a.x-b.x,a.y-b.y,a.z-b.z};}
inline V operator*(V a,double s){return {s*a.x,s*a.y,s*a.z};}
inline V operator/(V a,double s){return a*(1/s);}
inline V& operator+=(V& a,V b){return a=a+b;}
inline V& operator-=(V& a,V b){return a=a-b;}
inline double dot(V a,V b){return a.x*b.x+a.y*b.y+a.z*b.z;}
inline V cross(V a,V b){return {a.y*b.z-a.z*b.y,a.z*b.x-a.x*b.z,a.x*b.y-a.y*b.x};}
inline double norm(V a){return std::sqrt(dot(a,a)+1e-90);}
struct Face{V c,s,avg,dc,ds; double area=0;};
struct Cell{
 V e,x,de,dx;double dvol=0;double vol=0;int nf=0;
 double a=0,b=0,c=0,d=0,e1=0,h=0,w=0,n=0;
 double m11,m12,m13,m22,m23,m33,k=0,g=0;
 void add(V s){
    a+=s.x*s.x;b+=s.x*s.y;c+=s.x*s.z;d+=s.y*s.y;e1+=s.y*s.z;h+=s.z*s.z;w+=norm(s);n++;
 }
 double det(){
    m11=d*h-e1*e1;m12=c*e1-b*h;m13=b*e1-c*d;
    m22=a*h-c*c;m23=b*c-a*e1;m33=a*d-b*b;
    k=std::max(a*m11+b*m12+c*m13,1.e-120);
    double q=n/(w+1.e-60);q=q*q*q;return k*q*q/8;
 }
 V gradient(V s){
    if(!g)return {};
    V t={m11*s.x+m12*s.y+m13*s.z,m12*s.x+m22*s.y+m23*s.z,m13*s.x+m23*s.y+m33*s.z};
    return (t*(2./k)-s*(6./(w*norm(s))))*g;
 }
};
extern "C" double energy(int nf,int ni,int nc,const V*p,const int*off,const int*v,const int*o,const int*n,
 const V*base,const int*active,const double*params,double*ref,double*det0,V*grad,int init) try{
 vector<Face> F(nf);vector<Cell> C(nc);
 const double py=params[0],an=params[1],de=params[2],edge=params[3],sk=params[4];
 double loss=0;
 auto cost=[&](double t,double m){if(t<=0)return 0.;loss+=m*t*t;return 2*m*t;};
 for(int i=0;i<nf;i++){
   Face &f=F[i];int b=off[i],end=off[i+1];
   for(int j=b;j<end;j++)f.avg+=p[v[j]];
   f.avg=f.avg/double(end-b);
   for(int j=b;j<end;j++){
     V u=p[v[j]]-f.avg,t=p[v[j+1==end?b:j+1]]-f.avg;
     V s=cross(u,t)*.5;double q=norm(s);
     f.s+=s; f.c+=(u+t)*(q/3); f.area+=q;
   }
   f.c=f.avg+f.c/f.area;
   Cell &a=C[o[i]];a.e+=f.c;a.nf++;
   if(i<ni){Cell &z=C[n[i]];z.e+=f.c;z.nf++;a.add(f.s);z.add(f.s);}
 }
 for(auto &c:C)c.e=c.e/double(c.nf);
 for(int i=0;i<nf;i++){
   Face& f=F[i];
   auto piece=[&](Cell& c,double sign){
     V r=f.c-c.e;double w=sign*dot(f.s,r);
     c.vol+=w;c.x+=r*(.75*w);
   };
   piece(C[o[i]],1);if(i<ni)piece(C[n[i]],-1);
 }
 for(int i=0;i<nc;i++){
   Cell& c=C[i];
   if(!(c.vol>1.e-38))return 1.e30;
   c.x=c.e+c.x/c.vol;
   double d=c.det();double *d0=det0+i*2;
   if(init){d0[0]=d;d0[1]=c.vol;}
   if(active[i]&&de>0){
     const double r=d0[0]/.001;
     const double target=r>=1.?std::min(.001035,d0[0]):(r>=params[11]?.001075:d0[0]*.995);
     double weight=de*(r>=1.?8.:(r>=params[11]?1.:.5));
     if(d<target)c.g=-cost(std::log(target/d),weight);
   }
 }
 for(int i=0;i<nf;i++){
   Face& f=F[i]; Cell &a=C[o[i]];
   double S=norm(f.s);V u=f.s/S;
   double *z=ref+8LL*i;
   if(init){z[0]=f.s.x;z[1]=f.s.y;z[2]=f.s.z;z[3]=S;}
   V prior{z[0],z[1],z[2]};
   f.ds-=prior*(cost(.58-dot(f.s,prior)/(z[3]*z[3]),6.)/(z[3]*z[3]));
   V r=f.c-a.x;
   double h=dot(r,u);
   if(i==ni||i>=ni){
      if(init){z[4]=norm(r);z[5]=h;}
      double t=-cost((std::min(.012*z[4],std::max(.3*z[5],.0008*z[4]))-h)/z[4],py)/z[4];
      f.dc+=u*t;a.dx-=u*t;f.ds+=(r-u*h)*(t/S);continue;
   }
   Cell& b=C[n[i]];V d=b.x-a.x;double L=norm(d),D=dot(d,u),cs=D/L;
   if(init){
     z[4]=L; z[5]=h;z[6]=D-h;
     V skew=r-d*(h/(D+1e-40));V e=skew/norm(skew);
     z[7]=.2*L;
     for(int j=off[i];j<off[i+1];j++)z[7]=std::max(z[7],std::abs(dot(e,p[v[j]]-f.c)));
   }
   // Signed distances. Keep a finite margin even at faces that initially failed.
   double t=-cost(std::min(.015,std::max(.0001,.45*z[5]/z[4]))-h/z[4],py)/z[4];
   double k=-cost(std::min(.015,std::max(.0001,.45*z[6]/z[4]))-(D-h)/z[4],py)/z[4];
   // A positive margin on the owner and neighbour interpolation fractions.
   // The normal projection D changes with the points, so differentiate its denominator too.
   double dw=0;
   if(params[8]>0 && D>0 && cs>.09){
      const double frac=h/D;
      dw=(cost(frac-.946,params[8])-cost(.054-frac,params[8]))/D;
      t+=dw;
   }
   // Bound the true adjacent-volume ratio. Each face contributes oppositely
   // to the two log volumes. Propagate via the cell volume in the reverse pass.
   if(params[9]>0 && (active[o[i]]||active[n[i]])){
      double l=std::log(a.vol/b.vol);
      double z=std::abs(l)-std::log(params[10]);
      if(z>0){
        double deriv=cost(z,params[9])*(l>0?1.:-1.);
        a.dvol+=deriv/a.vol;
        b.dvol-=deriv/b.vol;
      }
   }
   double m=-cost( params[6]-cs,an)/L;
   V du=r*(t-k)+d*(k+m),dr=u*(t-k),dd=u*(k+m)-d*(m*cs/L);
   if(dw){double q=-dw*h/D;du+=d*q;dd+=u*q;}
   if(sk>0&&cs>.06){
     double q=h/D;
     // Differentiate the actual active skewness denominator, including the
     // projected distance to the limiting vertex or the 0.2 |d| floor.
     V w=r-d*q;double A=norm(w);V e=w/A;
     double B=.2*L,sign=0;int id=-1;
     for(int j=off[i];j<off[i+1];j++){
        double proj=dot(e,p[v[j]]-f.c);
        if(std::abs(proj)>B){B=std::abs(proj);id=v[j];sign=proj>0?1.:-1.;}
     }
     double g=cost(A/B-params[7],sk);
     if(g){
       double dB=-g*A/(B*B);
       V dw=e*(g/B);
       if(id<0)dd+=d*(.2*dB/L);
       else{
          V vec=p[id]-f.c;
          V dvec=e*(sign*dB);grad[id]+=dvec;f.dc-=dvec;
          dw+=(vec-e*dot(vec,e))*(sign*dB/A);
       }
       double dq=-dot(dw,d)/D;
       dr+=dw+u*dq; dd-=dw*q+u*(q*dq);du+=w*dq;
     }
   }
   f.dc+=dr;a.dx-=dr+dd;b.dx+=dd;
   f.ds+=(du-u*dot(du,u))/S+a.gradient(f.s)+b.gradient(f.s);
 }
#ifdef BASEFAN
#include "basefan.hpp"
#endif
#ifdef SHAPE
#include "plane.hpp"
#endif
 for(int i=0;i<nf;i++){
   Face &f=F[i];
   auto back=[&](int id,double sign){
      Cell &c=C[id];V r=f.c-c.e;
      double w=sign*dot(f.s,r); double dv=dot(c.dx,r*.75-(c.x-c.e))/c.vol;
      dv+=c.dvol;
      dv-=cost(.55-c.vol/det0[2*id+1],25.)/det0[2*id+1];
      V t=c.dx*(.75*w/c.vol)+f.s*(sign*dv);
      f.ds+=r*(sign*dv);f.dc+=t;c.de-=t;
   };
   back(o[i],1);if(i<ni)back(n[i],-1);
 }
 for(int i=0;i<nf;i++){
   Face& f=F[i];
   auto est=[&](Cell&c){return (c.de+c.dx)/double(c.nf);};
   f.dc+=est(C[o[i]]);if(i<ni)f.dc+=est(C[n[i]]);
   V avg=f.dc;
   int b=off[i],end=off[i+1];
   for(int j=b;j<end;j++){
     int id=v[j],jd=v[j+1==end?b:j+1];
     V x=p[id]-f.avg,y=p[jd]-f.avg,s=cross(x,y)*.5;
     double q=norm(s);
     V ds=f.ds+s*(dot(f.dc,(x+y)/3.-(f.c-f.avg))/(q*f.area));
     V common=f.dc*(q/(3.*f.area));
     V gx=common+cross(y,ds)*.5,gy=common+cross(ds,x)*.5;
     grad[id]+=gx;grad[jd]+=gy;avg-=gx+gy;
     V old=base[id]-base[jd],delta=(p[id]-p[jd])-old;
     double l=norm(old),r=norm(delta)/l;
     double alpha=edge+.08*std::max(0.,r-.48)/r;
     loss+=edge*r*r+.08*std::pow(std::max(0.,r-.48),2);
     V extra=delta*(2*alpha/(l*l));grad[id]+=extra;grad[jd]-=extra;
   }
   avg=avg/double(end-b);for(int j=b;j<end;j++)grad[v[j]]+=avg;
#include "guards.hpp"
 }
 return std::isfinite(loss)?loss:1.e30;
}catch(...){return 1.e30;}



