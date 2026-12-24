#include "surface6.cpp"
#include <cassert>
int main(){
    vector<V3> p{{0,0,0}};
    for(double a:{0.,60.,120.,180.,240.,300.}){
        double r=a*acos(-1.)/180.;
        p.push_back({cos(r),sin(r),0.});
    }
    vector<array<int,3>> t;
    for(int i=1;i<=6;i++)t.push_back({0,i,i%6+1});
    vector<int> f={1,1,1,1,2,3};
    vector<char> w(6,1);
    vector<uint64_t> e={edgeKey(0,1),edgeKey(0,5),edgeKey(0,6)};
    auto test=[&](bool strict){return surfaceBL6(p,t,f,w,e,strict);};
    auto result=test(false);
    assert(result.size()==1 && result[0]==make_pair(0,3));
    assert(test(true)==result);
    reverse(t.begin(),t.end());reverse(f.begin(),f.end());
    assert(test(false)==result);
    w[0]=0;assert(test(false).empty());w[0]=1;
    e={edgeKey(0,1),edgeKey(0,3),edgeKey(0,5)};
    assert(test(true).empty());
    e.clear();assert(test(false).empty());
    puts("surface6 fan tests passed");
}
