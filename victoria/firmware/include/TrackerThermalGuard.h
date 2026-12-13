#pragma once
#include <stdint.h>
// Bench policy for the internal ESP32-S3 temperature sensor.
// All inputs are signed centidegrees Celsius. Call tick even with invalid samples.
// No GPIO or flash writes occur here. The caller must enforce each returned action.
namespace tracker8 {
enum class ThermalAction : uint8_t { holdOff, allow, conserve, shutdown };
struct ThermalGuard {
private:
 bool seen=false,armed=false,fault=false,eco=false,cooling=false;
 uint32_t last=0,belowSince=0;
 ThermalAction trip(){ fault=true; armed=false; cooling=false; return ThermalAction::shutdown; }
public:
 // Use a monotonic millisecond counter. service() must run from a watchdog task.
 ThermalAction service(uint32_t now){
   if(seen && uint32_t(now-last)>1500u)return trip();
   if(fault)return ThermalAction::shutdown;
   if(!armed)return ThermalAction::holdOff;
   return eco?ThermalAction::conserve:ThermalAction::allow;
 }
 // manualEdge means a new deliberate acknowledgement. Never tie it high.
 ThermalAction tick(uint32_t now,bool valid,int32_t tempCenti,bool manualEdge=false){
   if(seen && uint32_t(now-last)>1500u)trip();
   seen=true;last=now;
   if(!valid || tempCenti<0 || tempCenti>=7500){cooling=false;return trip();}
   if(tempCenti<=5500){
     if(!cooling){belowSince=now;cooling=true;}
   }else cooling=false;
   if(tempCenti>=6500)eco=true;
   if(cooling && uint32_t(now-belowSince)>=10000u){
     eco=false;
     if(manualEdge){armed=true;fault=false;}
   }
   return service(now);
 }
};
} // namespace tracker8
