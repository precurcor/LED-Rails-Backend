#include "TrackerBankStart.h"
using namespace tracker8;
using T=ThermalAction;
using S=PowerPhase;
#ifdef GUARD_DLL
extern "C" __declspec(dllexport) int testBankStart(){
#else
int main(){
#endif
#define CHECK(e) do{if(!(e))return __LINE__;}while(false)
 for(int run=0;run<2;run++){
  for(int fault=0;fault<9;fault++){
   BankStart m;
   uint32_t t=run?0xffffffe1u:0;
   CHECK(m.phase()==S::off && m.pins().gpio48 && !m.pins().gpio42);
   m.tick(t,T::holdOff,true,false,false,false,false,false);
   m.tick(t,T::allow,true,false,true,true,false,false);
   CHECK(m.phase()==S::off);
   m.tick(t,T::allow,false,false,false,false,false,false);
   m.tick(t,T::allow,true,false,false,false,false,false);
   CHECK(m.phase()==S::bank1);
   for(int i=1;i<=220;i++){
    PowerPins p=m.tick(t+i,T::allow,false,false, fault!=1&&!(fault==2&&i>=40),
                  fault!=3&&!(fault==4&&i>=80),fault==5?true:(i==76&&fault!=6),fault==7&&i==13);
    CHECK(!p.gpio41||p.gpio42);
    CHECK(p.gpio48||p.gpio41);
    CHECK(!p.allowFrames || (!p.gpio48 && !p.sendBlack && i>=76));
    if(fault==0||fault==8){
     if(i<25)CHECK(!p.gpio41&&p.gpio42);
     else if(i<50)CHECK(p.gpio41&&p.gpio48);
     else if(i<76)CHECK(p.sendBlack&&!p.allowFrames);
     else CHECK(p.allowFrames);
    }
   }
   if(fault==0)m.tick(t+241,T::allow,false,false,true,true,false,false);
   if(fault==8){
    m.tick(t+221,T::conserve,false,false,true,true,false,false);
    CHECK(m.phase()==S::off);
    m.tick(t+222,T::shutdown,false,false,true,true,false,false);
   }
   CHECK(m.phase()==S::fault&&!m.pins().gpio42&&m.pins().gpio48);
   m.tick(t+250,T::allow,true,true,false,false,false,false);
   CHECK(m.phase()==S::fault);
   m.tick(t+251,T::allow,false,true,false,false,false,false);
   CHECK(m.phase()==S::off);
  }
 }
 return 0;
}
