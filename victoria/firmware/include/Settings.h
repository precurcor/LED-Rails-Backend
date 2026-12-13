#pragma once
// Copy Local.example.h to Local.h for credentials and measured bench
// parameters. Standalone default builds use the menu and serial diagnostics,
// never the LED rails.
#if __has_include("Local.h")
#include "Local.h"
#else
#include "Local.example.h"
#endif
static_assert(ENCODER_COUNTS == 2 || ENCODER_COUNTS == 4,
              "Choose 2 or 4 valid transitions per detent");
static_assert(!BENCH_QUALIFIED ||
                  (BANK_MIN_MV[0] > 0 && BANK_MIN_MV[1] > 0 &&
                   BANK_MAX_MV[0] > BANK_MIN_MV[0] &&
                   BANK_MAX_MV[1] > BANK_MIN_MV[1] && BANK_MAX_MV[0] < 3000 &&
                   BANK_MAX_MV[1] < 3000),
              "Missing measured IMON windows");
