// Power Barter - sensing node hardware configuration.
//
// Board: YD-ESP32-S3 (DevKitC-1-layout clone), ESP32-S3-WROOM-1-N16R8.
// Pins below are GPIO numbers as silkscreened on this board directly (not
// XIAO-style D-labels - an earlier assumption about the physical hardware
// that Stage 2 corrected; see platformio.ini for the full story).
//
// Reserved / unusable GPIOs on this board, kept out of every assignment
// below:
//   0, 3, 45, 46  - boot-strapping pins
//   19, 20        - native USB D-/D+ (this board's second USB-C port)
//   26-37         - flash + Octal PSRAM bus (33-37 specifically reserved
//                   for the N16R8's in-package Octal PSRAM chip)
//   43, 44        - UART0, wired to the onboard CH343P bridge ("COM" port,
//                   where Serial output goes - do not repurpose)
//   48            - onboard WS2812 RGB LED

#ifndef CONFIG_H
#define CONFIG_H

// --- SX1278 (Ra-01) LoRa module, SPI --------------------------------------
// SCK/MISO/MOSI/NSS chosen to match the ESP32-S3's default hardware SPI
// (FSPI) pins, so SPI.begin() needs no non-default pin remapping.
static const int PIN_LORA_SCK   = 12;
static const int PIN_LORA_MISO  = 13;
static const int PIN_LORA_MOSI  = 11;
static const int PIN_LORA_NSS   = 10;
static const int PIN_LORA_RESET = 4;
static const int PIN_LORA_DIO0  = 14;

// --- INA219 x3 (PV / battery / load), I2C ---------------------------------
// Reserved now, wired and used starting Stage 10 when the sensors arrive.
static const int PIN_I2C_SDA = 8;
static const int PIN_I2C_SCL = 9;

#endif  // CONFIG_H
