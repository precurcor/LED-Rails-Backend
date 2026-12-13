#pragma once
#include "TrackerThermalGuard.h"
// R10 optional host-tested startup sequence. Keeps the R8 namespace for compatibility.
// Apply outputs synchronously. Disable U8 before removing power. Initialise all data LOW.
// Call with fresh observations. These bools are application inputs, not PGOOD GPIOs.
namespace tracker8 {
enum class PowerPhase : uint8_t { off, bank1, bank2, black, running, fault };
struct PowerPins {
 bool gpio42, gpio41, gpio48; // LEDs 1, LEDs 2, active-low U8 OE
 bool sendBlack, allowFrames;
};
struct BankStart {
private:
 PowerPhase state=PowerPhase::off;
 uint32_t start=0, last=0;
 bool previousArm=false, previousDone=false;
 void enter(PowerPhase p,uint32_t now) {state=p; start=now;}
public:
 PowerPhase phase()const {return state;}
 PowerPins pins()const {
  switch(state) {
   case PowerPhase::bank1: return {true,false,true,false,false};
   case PowerPhase::bank2: return {true,true,true,false,false};
   case PowerPhase::black: return {true,true,false,true,false};
   case PowerPhase::running: return {true,true,false,false,true};
   default: return {false,false,true,false,false};
  }
 }
 // Service at least every 10 ms from a supervised task, including during DMA.
 // verified1/2 require valid, settled bank readings. Recheck both during output.
 // blackComplete is a new completion edge after all eight zero frames latched.
 PowerPins tick(uint32_t now,ThermalAction temp,bool arm,bool clearFault,
                bool verified1,bool verified2,bool blackComplete,bool externalFault){
  const bool rising=arm&&!previousArm, finished=blackComplete&&!previousDone;
  previousArm=arm; previousDone=blackComplete;
  const bool active=state!=PowerPhase::off && state!=PowerPhase::fault;
  const uint32_t elapsed=now-start;
  const bool stale=active && uint32_t(now-last)>20;
  last=now;
  if(externalFault||temp==ThermalAction::shutdown||stale)
   enter(PowerPhase::fault,now);
  else if(state==PowerPhase::fault) {
   if(clearFault&&!arm&&!blackComplete&&temp==ThermalAction::allow)enter(PowerPhase::off,now);
  } else if(temp!=ThermalAction::allow)enter(PowerPhase::off,now);
  else if(state==PowerPhase::off){
   if(rising&&!clearFault&&!blackComplete)enter(PowerPhase::bank1,now);
  } else if(state!=PowerPhase::running&&elapsed>=150)enter(PowerPhase::fault,now);
  else if(state==PowerPhase::bank1){
   if(elapsed>=25&&verified1)enter(PowerPhase::bank2,now);
  } else if(!verified1)enter(PowerPhase::fault,now);
  else if(state==PowerPhase::bank2){
   if(elapsed>=25&&verified2&&!blackComplete)enter(PowerPhase::black,now);
  } else if(!verified2)enter(PowerPhase::fault,now);
  else if(state==PowerPhase::black&&finished)enter(PowerPhase::running,now);
  return pins();
 }
};
}
