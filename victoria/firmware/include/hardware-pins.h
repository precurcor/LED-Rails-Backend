#pragma once
// R10 preserves the R07 pin names. This file only defines the pin map.
// Source: native KiCad schematic. ESP32-S3FN8 with quad flash; do not use octal-memory variants.
#define OLED_SCLK_PIN 12
#define OLED_MOSI_PIN 13
#define OLED_CS_PIN 14
#define OLED_DC_PIN 17
#define OLED_RESET_PIN 18
#define OLED_ENABLE_PIN 21
#define ENC_A_PIN 1
#define ENC_B_PIN 2
#define ENC_PUSH_PIN 4
#define LED_BANK1_ENABLE_PIN 42
#define LED_BANK2_ENABLE_PIN 41
#define LED_OE_N_PIN 48
#define LED_BANK1_ADC_PIN 5
#define LED_BANK2_ADC_PIN 6
#define USB_PRESENT_N_PIN 40
#define OLED_WIDTH 256
#define OLED_HEIGHT 64
#define OLED_INTERNAL_IREF_COMMAND 0xAD
#define OLED_INTERNAL_IREF_ARGUMENT 0x9E
// 0x8E in Raystar's EXTERNAL-IREF example is incompatible with this board's NC IREF pin.
static const unsigned char R07_LED_DATA_PINS[8] = {37,33,47,35,38,39,34,36};
static const unsigned short R07_LED_COUNTS[8] = {426,366,305,602,383,324,125,42};
static const unsigned char R07_LED_POWER_BANKS[8] = {2,1,1,1,2,2,1,1};
// Hold OE_N high and data low at reset. Start bank 1 first and wait at least 25 ms before bank 2.
// Allow bank 2 to settle before asserting OE_N low, then send a black frame before any lit frame.
// Validate the startup interval on hardware with both 33 nF slew capacitors fitted.
// R8 initial budget includes idle current. Confirm by measurement before increasing.
#define R8_RAIL_LIMIT_MA 2000
#define R8_LOGIC_RESERVE_MA 600
#define R8_BANK1_LIMIT_MA 800
#define R8_BANK2_LIMIT_MA 600
// TH_U1 gates the main eFuse even if firmware is offline. It can restart after cooling.
