// SPDX-License-Identifier: GPL-3.0-or-later
// Independent dense solves test algebra; this is not an OpenFOAM/MPI CFD run.
#include "ewtPositiveTransport.H"
#include <array>
#include <vector>
#include <iostream>
#include <random>
#include <functional>
using namespace Foam::fgmEWT;
using Vec=std::vector<double>; using Mat=std::vector<Vec>;
int checks=0;
void check(bool condition,const char* label) {++checks;if(!condition)throw std::runtime_error(label);}
bool near(double a,double b,double tol=1e-11) {return std::abs(a-b)<=tol*std::max(1.,std::max(std::abs(a),std::abs(b)));}
Vec multiply(const Mat& A,const Vec& x) {Vec b(x.size());for(unsigned i=0;i<x.size();++i)for(unsigned j=0;j<x.size();++j)b[i]+=A[i][j]*x[j];return b;}
Vec solve(Mat A,Vec b)
{
 const unsigned n=b.size();
 for(unsigned k=0;k<n;++k){unsigned p=k;for(unsigned i=k+1;i<n;++i)if(std::abs(A[i][k])>std::abs(A[p][k]))p=i;
  check(std::abs(A[p][k])>1e-30,"singular dense reference");std::swap(A[k],A[p]);std::swap(b[k],b[p]);
  for(unsigned i=k+1;i<n;++i){double r=A[i][k]/A[k][k];for(unsigned j=k;j<n;++j)A[i][j]-=r*A[k][j];b[i]-=r*b[k];}}
 Vec x(n);for(int i=int(n)-1;i>=0;--i){x[i]=b[i];for(unsigned j=i+1;j<n;++j)x[i]-=A[i][j]*x[j];x[i]/=A[i][i];}return x;
}
void stabilize(Mat& A,Vec& b,const Vec& old)
{
 for(unsigned i=0;i<b.size();++i){double d=0,r=0,n=0;for(unsigned j=0;j<b.size();++j)if(i!=j){deferPositiveCoefficient(A[i][j],old[i],old[j],d,r);n-=A[i][j];}A[i][i]+=d;b[i]+=r;positiveTransportRow(A[i][i],b[i],n,old[i]);}
}
void checkMatrix(const Mat& A,const Vec& b)
{
 for(unsigned i=0;i<b.size();++i){double off=0;check(b[i]>=0,"negative source after stabilization");for(unsigned j=0;j<b.size();++j)if(j!=i){check(A[i][j]<=0,"positive implicit offdiagonal");off-=A[i][j];}check(A[i][i]>off,"not strictly diagonally dominant");}
}
void rejects(const std::function<void()>& f){bool thrown=false;try{f();}catch(const std::runtime_error&){thrown=true;}check(thrown,"invalid input accepted");}
int main()
{
 // Pure dilation: the old double contraction can cancel to a small
 // negative number. The deviatoric squared norm cannot be negative.
 volatile double isotropic=.1;
 const double g=isotropic;
 const double mean2=(2*g+2*g+2*g)/3.;
 const double legacy=3*g*(2*g-mean2);
 const double devg=g-(g+g+g)/3.;
 const double squaredNorm=6*devg*devg;
 check(legacy<0 && squaredNorm>=0,"dilatational cancellation regression");
 std::cout<<"dilation algebra: contraction="<<legacy<<" squared_norm="<<squaredNorm<<'\n';
 // Observable negative solve with positive initial values and positive source.
 Mat A{{1,2},{-.25,1}};Vec b{1,1},old{1,1};
 auto raw=solve(A,b);check(near(raw[0],-2./3.),"negative regression changed");
 stabilize(A,b,old);auto fixed=solve(A,b);checkMatrix(A,b);check(fixed[0]>=0&&fixed[1]>=0,"negative stabilized solve");
 std::cout<<"adverse transport: raw_min="<<raw[0]<<" stabilized_min="<<*std::min_element(fixed.begin(),fixed.end())<<'\n';
 // Total explicit source, including boundary contribution, can be negative.
 A={{2,-.5},{-.5,2}};b={-3,1};old={.4,.7};raw=solve(A,b);stabilize(A,b,old);fixed=solve(A,b);
 check(raw[0]<0&&fixed[0]>=0&&fixed[1]>=0,"negative source regression");
 // M-matrix already suitable: preserve every coefficient bit for bit.
 A={{2,-1},{-1,2}};b={1,2};auto original=A;auto originalB=b;stabilize(A,b,old);check(A==original&&b==originalB,"unneeded matrix mutation");
 // Repeated nonlinear corrections retain a known positive solution.
 A={{3,1},{-1,3}};Vec target{.1,1};b=multiply(A,target);old={.01,1};
 for(int it=0;it<150;++it){auto C=A;auto d=b;stabilize(C,d,old);old=solve(C,d);check(old[0]>0&&old[1]>0,"iteration lost positivity");}
 check(near(old[0],target[0])&&near(old[1],target[1]),"fixed-point convergence regression");
 // Diverse assembled rows: residual at lagged iterate must be preserved.
 std::mt19937 rng(10931);std::uniform_real_distribution<double> coeff(-3,3),value(.1,2);
 double worst=0;
 for(int trial=0;trial<250;++trial){unsigned n=3+trial%7;A=Mat(n,Vec(n));b=Vec(n);old=Vec(n);
  for(unsigned i=0;i<n;++i){old[i]=value(rng);b[i]=coeff(rng);for(unsigned j=0;j<n;++j)A[i][j]=coeff(rng);}
  auto pre=multiply(A,old);for(unsigned i=0;i<n;++i)pre[i]-=b[i];
  stabilize(A,b,old);checkMatrix(A,b);auto post=multiply(A,old);fixed=solve(A,b);
  for(unsigned i=0;i<n;++i){worst=std::max(worst,std::abs(pre[i]-(post[i]-b[i])));check(near(pre[i],post[i]-b[i],2e-12),"lagged residual not invariant");check(fixed[i]>=-1e-12&&std::isfinite(fixed[i]),"random dense positivity failure");}}
 // Arbitrary original matrices with known positive exact solutions: exact
 // positive fixed point remains a solution even with a negative RHS.
 for(int trial=0;trial<100;++trial){A=Mat(4,Vec(4));old=Vec(4);for(unsigned i=0;i<4;++i){old[i]=value(rng);for(unsigned j=0;j<4;++j)A[i][j]=coeff(rng);}b=multiply(A,old);stabilize(A,b,old);auto r=multiply(A,old);for(unsigned i=0;i<4;++i)check(near(r[i],b[i]),"positive fixed point moved");}
 // Owner / neighbour asymmetry and coupled coefficient sign convention.
 double upper=2,lower=-.7,do_=0,dn=0,bo=0,bn=0;
 deferPositiveCoefficient(upper,1.,3.,do_,bo);deferPositiveCoefficient(lower,3.,1.,dn,bn);
 double boundary=-2,ifaceD=0,ifaceB=0,a=-boundary;
 deferPositiveCoefficient(a,1.,3.,ifaceD,ifaceB);boundary=-a;
 check(upper==0&&lower==-.7&&do_==2&&bo==-4&&dn==0&&bn==0,"owner neighbour mapping");
 check(boundary==0&&ifaceD==do_&&ifaceB==bo,"processor coefficient sign mismatch");
 // Realizable outer limit is exactly the conventional formula; wall source
 // responds to effective wall shear in C1 and S, not the old cell shear.
 for(double shear:{0.,.1,1.,100.,1e5})for(double k:{1e-6,.1,10.})for(double eps:{1e-4,1.,1e5}){
  double eta=shear*k/eps;double expected=std::max(eta/(5+eta),.43)*shear*eps;
  check(near(realizableEpsilonProduction(shear*shear,k,eps),expected),"realizable outer equation changed");}
 double cell=realizableEpsilonProduction(100.,1.,1.),wall=realizableEpsilonProduction(1.,1.,1.);
 check(wall<cell&&near(wall,.43),"wall source not using effective shear");
 std::cout<<"realizable source example: old_cell="<<cell<<" effective_wall="<<wall<<'\n';
 check(near(realizableEpsilonProduction(100.,1e308,1e307),(100./105.)*1e308),"production intermediate overflow");
 double D=1,B=-1;positiveTransportRow(D,B,0.,1e-200);check(std::isfinite(D)&&B==0,"small lagged value");
 rejects([]{double d=1,b=1;positiveTransportRow(d,b,0.,0.);});
 rejects([]{double d=1,b=1;positiveTransportRow(d,b,-1.,1.);});
 rejects([]{double d=1,b=std::numeric_limits<double>::quiet_NaN();positiveTransportRow(d,b,0.,1.);});
 rejects([]{double a=std::numeric_limits<double>::infinity(),d=0,b=0;deferPositiveCoefficient(a,1.,1.,d,b);});
 rejects([]{realizableEpsilonProduction(-1,1,1);});
 rejects([]{realizableEpsilonProduction(1,0,1);});
 rejects([]{realizableEpsilonProduction(1e308,1,1e308);});
 std::cout<<"PASS "<<checks<<" transport kernel checks; worst_lagged_residual_error="<<worst<<'\n';
}
