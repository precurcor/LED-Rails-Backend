#pragma once
constexpr const char* SSID_NAME="";
constexpr const char* WIFI_SECRET="";
constexpr const char* SERVER_URL="http://192.168.1.10:8765";
constexpr const char* BOARD_TOKEN="";  // Separate from the DTP KeyId. Trusted LAN only.
constexpr int ENCODER_SIGN=1;
// ENC_SW1, Alps EC11E15244G1: 15 cycles x 4 transitions / 30 detents.
constexpr int ENCODER_COUNTS=2;
constexpr bool FITTED_OLED=false;      // true only after display installation and power checks
constexpr bool BENCH_QUALIFIED=false;   // never override without qualifying both banks
// Measured ADC pin voltage windows for valid settled bank current. NOT the 5 V rails.
constexpr unsigned BANK_MIN_MV[2]={0,0};
constexpr unsigned BANK_MAX_MV[2]={0,0};
