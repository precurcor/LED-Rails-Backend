#include "TrackerFrameGuard.h"
#ifdef GUARD_DLL
extern "C" void* __cdecl memset(void* p,int c,unsigned long long n){
 volatile unsigned char *s=(unsigned char*)p; while(n--)*s++=(unsigned char)c; return p;
}
extern "C" void* __cdecl memcpy(void* p,const void* q,unsigned long long n){
 volatile unsigned char *s=(unsigned char*)p; const unsigned char *t=(const unsigned char*)q; while(n--)*s++=*t++;return p;
}
static int failed=0;
#define assert(x) do{if(!(x))failed=__LINE__;}while(0)
#else
#include <cstdio>
#include <cassert>
#endif
using namespace tracker8;
FrameGuard guard;
RGB frame[N];
unsigned seed=53;
static unsigned nextVal(){seed=seed*1664525u+1013904223u;return seed;}
static void check(Report r){
 uint32_t ch[2]={},cnt[2]={};static uint32_t a[cells+1]; for(auto &q:a)q=0;
 for(unsigned i=0;i<N;i++){
  unsigned b=cellAndBank[i]&1;RGB p=frame[i]; unsigned k=p.r+p.g+p.b;
  a[cellAndBank[i]/2]+=k;
  ch[b]+=k;cnt[b]+=(p.r!=0)+(p.g!=0)+(p.b!=0);
 }
 assert(r.bank1_uA==576000+FrameGuard::current(ch[0]) && r.bank2_uA==453200+FrameGuard::current(ch[1]));
 assert(r.peak1_uA==576000+cnt[0]*5500 && r.peak2_uA==453200+cnt[1]*5500);
 assert(r.total_uA<=2000000 && r.bank1_uA<=800000 && r.bank2_uA<=600000);
 assert(r.peak1_uA<=1400000 && r.peak2_uA<=1400000);
 for(const auto &w:windows)assert(FrameGuard::current(a[w[0]]+a[w[1]]+a[w[2]]+a[w[3]])<=60000);
}
#ifdef GUARD_DLL
extern "C" __declspec(dllexport) int testFrameGuard(){
#else
int main(){
#endif
 const unsigned lens[8]={426,366,305,602,383,324,125,42};
 const unsigned banks[8]={1,0,0,0,1,1,0,0};
 unsigned i=0;
 for(unsigned k=0;k<8;k++)for(unsigned j=0;j<lens[k];j++,i++)assert((cellAndBank[i]&1)==banks[k]);
 assert(i==N);
 auto z=guard.limit(frame);check(z);assert(z.status==unchanged && z.total_uA==1629200);
 for(auto &p:frame)p={255,255,255};
 z=guard.limit(frame);check(z);assert(z.status==tooManyChannels);
 for(unsigned k=0;k<5000;k++){
  for(auto &p:frame)p={0,0,0};
  unsigned n=nextVal()%300;
  for(unsigned j=0;j<n;j++)frame[(nextVal()>>8)%N]={uint8_t(nextVal()>>10),uint8_t(nextVal()>>8),uint8_t(nextVal()>>16)};
  z=guard.limit(frame);check(z);
 }
 #ifdef GUARD_DLL
 return failed;
#else
 std::printf("PASS: map order, black, full white rejection and 5000 seeded frames. Guard SRAM %zu bytes.\n",sizeof(guard));
#endif
}
