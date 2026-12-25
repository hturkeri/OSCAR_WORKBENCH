#include "dny_gather.hpp"
#include <cstdio>
#include <thread>
// OpenMP calisma zamani TSan ile derlenmedigi icin ayni erisim duzeni: libgomp'un sahte uyarilarini bastirmak uzere TSAN_OPTIONS=ignore_noninstrumented_modules=1
int main(){ for(int T:{2,4,8}) for(int R:{16,5000}){ std::vector<int> a,b,c,la,lb,lc; auto e=[&](int64_t i,auto&&add){ add(int((i*7919)%R)); add(int((i*31)%R)); }; dny::gatherSeri(R,200000,a,la,e); dny::gatherAyrik(R,200000,T,b,lb,e); dny::gatherKova(R,200000,T,c,lc,e); if(a!=b||la!=lb||a!=c||la!=lc){puts("FARK");return 1;} } puts("ayni"); }
