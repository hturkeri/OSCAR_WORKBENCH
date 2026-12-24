#include "mesh.hpp"
#include <set>
using Faces=vector<Face>;
struct Merit {
 int weak=0,fold=0,tet=0,wide=0,bent=0,warp=0,hot=0;
 double cost=0;
 bool ok=true;
 bool dominates(const Merit &old)const{
   return ok && weak<=old.weak && fold<=old.fold && tet<=old.tet && wide<=old.wide &&
       bent<=old.bent && warp<=old.warp && hot<=old.hot && cost<old.cost-1e-5;
 }
};
static V unit(V t){return t/std::max(1e-40,mag(t));}
extern "C" __declspec(dllexport) int relax(int ni,int nc,V*p,const int*a,const int*v,const int*o,const int*n,const int*row,const int*list,const int*lv,const int*flag,int num,const int*nodes,const int*ix,const int*fan,const V*ref,const double*V0,int mode,int*log)try{
 Mesh m{ni,p,a,v,o,n,row,list,vector<Cell>(nc),vector<double>(nc),{}};
 int changed=0;
 vector<int> where(nc,-1);
 for(int j=0;j<num;j++){
    int k=nodes[j];bool good=true;
    std::set<int> star;
    double h=1e30;V x=p[k],axis;
    for(int i=ix[k];i<ix[k+1];i++){
       int f=fan[i];
       if(f>=ni || o[f]<0 || n[f]<0 || lv[o[f]]==1|| lv[n[f]]==1){good=false;break;}
       star.insert(o[f]);star.insert(n[f]);
       for(int t=a[f];t<a[f+1];t++)if(v[t]==k)
       for(int u:{v[t==a[f]?a[f+1]-1:t-1],v[t+1==a[f+1]?a[f]:t+1]}){
          V d=p[u]-x;if(mag(d)<h){h=mag(d);axis=unit(d);}
       }
    }
    if(!good || h<1e-14)continue;
    for(int c:star){
       if(flag[c]==0){good=false;break;}
       for(int i=row[c];i<row[c+1];i++){
          int f=list[i];if(f>=ni||o[f]<0||n[f]<0){good=false;break;}
       }
    }
    if(!good)continue;
    log[0]++;
    vector<int> ids(star.begin(),star.end());
    vector<Cell> temp;vector<Faces> fs;vector<vector<int>> refresh;
    for(int c:ids){
       where[c]=fs.size();fs.push_back(m.faces(c));temp.push_back(m.at(c));
       vector<int> u;
       for(int i=0;i<int(fs.back().size());i++){
          auto&r=fs.back()[i].ring;if(std::find(r.begin(),r.end(),k)!=r.end())u.push_back(i);
       }
       refresh.push_back(u);
    }
    std::set<int> existing;vector<int> locked(ids.size());bool first=true;
    auto eval=[&](V pos){
       Merit z;z.ok=false;
       p[k]=pos;
       for(size_t i=0;i<ids.size();i++){
          int c=ids[i];
          for(int t:refresh[i]){auto&f=fs[i][t];f=Face(f.f,f.ring,p);}
          Cell b=m.geometry(c,fs[i]);temp[i]=b;
          if(!(b.det>1.e-8&&std::abs(b.vol/V0[c]-1.)<.1799))return z;
          bool weak=b.det<.001;
          bool folded=m.concave(c,fs[i]);
          if(!first && ((weak && !(locked[i]&4))||(folded && !(locked[i]&8))))return z;
          if(first)locked[i]=(weak?4:0)|(folded?8:0);
          z.weak+=weak;z.fold+=folded;
          double bias=flag[c]==2?1.4:1;
          z.cost+=bias*(5*weak+folded*1.2+1.1*std::max(0.,std::log(.001002/b.det)));
       }
       auto at=[&](int c){return where[c]<0?m.at(c):temp[where[c]];};
       for(size_t i=0;i<ids.size();i++){
          int c=ids[i];bool tet=false,wide=false;
          for(auto&f:fs[i]){
             int l=o[f.f],r=n[f.f];
             Cell U=at(l),W=at(r);
             double wt=0,sk=f.quality(p,U.x,W.x,wt);
             if(!(sk<3.49794&&wt>.050001&&std::max(U.vol/W.vol,W.vol/U.vol)<99.99))return z;
             double cs=dot(f.s,W.x-U.x)/(mag(f.s)*mag(W.x-U.x));
             if(cs<.342075)return z;
             bool t=!f.tets(p,U.x,W.x,1e-12*mag(f.s)*mag(W.x-U.x)),b=cs<=.422618261741;
             if(mode>=99){
                if(first&&b)existing.insert(f.f);
                if(!first&&b&&!existing.count(f.f))return z;
             }
             tet|=t;wide|=b;
             if(c==r&&where[l]>=0)continue;
             bool fold=!f.sound(p),warp=mag(f.s)<.8*f.area;
             z.tet+=t;z.wide+=b;z.bent+=fold;z.warp+=warp;
             z.cost+=(flag[l]==2||flag[r]==2?1.5:1.)*(5*t+3*b+12*std::max(0.,.4227-cs)+.4*fold+.5*warp+.025*sk*sk);
          }
          if(first)locked[i]|=(tet?1:0)|(wide?2:0);else if((tet&&!(locked[i]&1))||(wide&&!(locked[i]&2)))return z;
          if(mode>=99&&flag[c]==3&&wide){z.hot++;z.cost+=100.;}
          if(flag[c]==2&&tet&&wide&&temp[i].det<.001&&m.concave(c,fs[i])){z.hot++;z.cost+=8.;}
       }
       z.ok=true;return z;
    };
    auto start=eval(x);first=false;Merit best=start;V win=x;
    if(start.ok){
       log[1]++;
       auto probe=[&](V d){
          V trial=x+d*h;
          if(mag(trial-ref[k])>h*.39)return;
          auto s=eval(trial);
          if(s.dominates(start)&&s.cost<best.cost-1e-5){best=s;win=trial;}
       };
       V t=unit(cross(axis,std::abs(axis.x)>.8?V{0,1,0}:V{1,0,0})),u=unit(cross(axis,t));
       if(mode>=2?start.hot:(start.weak||start.tet||start.wide||start.hot)){
         if(mode>=2){
             for(int q=0;q<(mode>=99?65:26);q++){
                double alpha=2.39996323*(q+mode*26),z=(q+.5)/(mode>=99?65.:26.);
                V d=(t*std::cos(alpha)+u*std::sin(alpha))*std::sqrt(1.-z*z)+axis*z;
                for(double size:{.29,.147,.059,.015,.007,.001,.0002,.000045}){if(mode<99&&size<.01)continue;probe(d*size);probe(d*(-size));}
             }
         }else for(double step:{.28,.135,.063,.027,.009,.003}){
           if(step>.18&&mode>0)continue;
           for(double sign:{1.,-1.}){
             probe(axis*(sign*step));probe(t*(sign*step));probe(u*(sign*step));
             if(mode>0)for(int q=0;q<4;q++)probe((axis+t*(q&1?1.:-1.)+u*(q&2?1.:-1.))*(sign*step*.57735));
           }
         }
       }
       if(best.cost<start.cost-1e-5&&((best.hot<start.hot||best.tet<start.tet||best.weak<start.weak||best.wide<start.wide||best.fold<start.fold||best.bent<start.bent)||best.cost<start.cost-.025)){
          auto s=eval(win);if(!s.ok)return -1;
          for(size_t i=0;i<ids.size();i++)m.cells[ids[i]]=temp[i];
          changed++;x=win;
          int d[]={start.hot-best.hot,start.tet-best.tet,start.weak-best.weak,start.wide-best.wide,start.fold-best.fold,start.bent-best.bent};
          for(int i=0;i<6;i++)log[2+i]+=d[i];
       }
    }
    p[k]=x;for(int c:ids)where[c]=-1;
 }
 return changed;
}catch(...){return -2;}
extern "C" __declspec(dllexport) int measure(int ni,int nc,V*p,const int*a,const int*v,const int*o,const int*n,const int*row,const int*list,const int*flag,double*vol,double*det,int*mask,int*bits)try{
 Mesh m{ni,p,a,v,o,n,row,list,vector<Cell>(nc),vector<double>(nc),{}};
 for(int c=0;c<nc;c++){
    Cell b=m.at(c);vol[c]=b.vol;det[c]=b.det;
    mask[c]=(b.det<.001?4:0)+(m.concave(c,m.faces(c))?8:0);
 }
 for(int i=0;i<ni;i++){
   int l=o[i],r=n[i];if(l<0||r<0||(!flag[l]&&!flag[r]))continue;
   Face f(i,vector<int>(v+a[i],v+a[i+1]),p);V x=m.at(l).x,y=m.at(r).x;
   int b=(!f.tets(p,x,y,0.)?1:0)+(dot(f.s,y-x)<=.42261826174069944*mag(f.s)*mag(y-x)?2:0);
   mask[l]|=b;mask[r]|=b;double wt=0,sk=f.quality(p,x,y,wt);
   bool err=!(dot(f.s,y-x)>.342073*mag(f.s)*mag(y-x));
   bits[i]=b+(!f.sound(p)?4:0)+(err?8:0)+(!err&&wt<.05?16:0)+(!err&&sk>=3.49796?32:0);
 }
 return 0;
}catch(...){return -1;}

