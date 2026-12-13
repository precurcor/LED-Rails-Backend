#include "TrackerThermalGuard.h"
using namespace tracker8;
using A=ThermalAction;
#ifdef GUARD_DLL
extern "C" __declspec(dllexport) int testThermalGuard(){
#else
int main(){
#endif
#define CHECK(expr) do{if(!(expr))return __LINE__;}while(false)
 for(uint32_t run=0;run<2;run++){
  ThermalGuard g;
  uint32_t t=run?0xfffff900u:0;
  CHECK(g.service(t)==A::holdOff);
  for(int j=0;j<20;j++,t+=500)CHECK(g.tick(t,true,4500,j==4)==A::holdOff);
  CHECK(g.tick(t,true,5500,true)==A::allow);
  CHECK(g.tick(t+=500,true,6500)==A::conserve);
  CHECK(g.tick(t+=500,true,5600)==A::conserve);
  for(int j=0;j<20;j++)CHECK(g.tick(t+=500,true,4500)==A::conserve);
  CHECK(g.tick(t+=500,true,4500)==A::allow);
  CHECK(g.tick(t+=500,true,7500)==A::shutdown);
  for(int j=0;j<25;j++)CHECK(g.tick(t+=500,true,4500)==A::shutdown);
  CHECK(g.tick(t+=500,true,4500,true)==A::allow);
  CHECK(g.tick(t+=500,false,4500)==A::shutdown);
  for(int j=0;j<25;j++)CHECK(g.tick(t+=500,true,4500)==A::shutdown);
  CHECK(g.tick(t+=500,true,4500,true)==A::allow);
  CHECK(g.service(t+1500)==A::allow);
  CHECK(g.service(t+1501)==A::shutdown);
  CHECK(g.tick(t+=1800,true,4500,true)==A::shutdown);
 }
 return 0;
}
