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
// Rewired 14 -> 7 on 2026-09-1x, deliberately, while troubleshooting the
// LORA_POWER_DBM=10 TX timeout below. See docs/report/evidence/
// build_failures_and_fixes.log entry 6 and the evidence log for the full
// diagnosis. Exact wiring reasoning to be confirmed/documented fully once
// back at the hardware.
static const int PIN_LORA_DIO0  = 7;

// --- INA219 x3 (PV / battery / load), I2C ---------------------------------
// Reserved now, wired and used starting Stage 10 when the sensors arrive.
static const int PIN_I2C_SDA = 8;
static const int PIN_I2C_SCL = 9;

// --- LoRa radio parameters -------------------------------------------------
// 433 MHz confirmed against the actual Ra-01 hardware on hand (not assumed).
// BW/CR match what PACKET_FORMAT.md section 5's airtime table already
// assumes, so measured airtime is comparable to that table rather than
// silently testing under different conditions. SF9 is a reasonable starting
// point balancing range against airtime - not yet range-tested.
static const float LORA_FREQ_MHZ = 433.0f;
static const float LORA_BW_KHZ   = 125.0f;
static const uint8_t LORA_SF     = 9;
static const uint8_t LORA_CR     = 5;   // denominator only: 5 = coding rate 4/5
static const uint16_t LORA_PREAMBLE_LEN = 8;

// History:
//  - Raised 2 -> 10 dBm on 2026-09-12, after 100 uF + 100 nF decoupling
//    capacitors were fitted at the transmitting node's module supply pins.
//  - REVERTED 10 -> 2 dBm the same day: every transmission at 10 dBm timed
//    out (RadioLib error -5 / RADIOLIB_ERR_TX_TIMEOUT), deterministically,
//    from the very first packet. Reverting to 2 dBm on the identical,
//    untouched wiring immediately restored working TX - isolating the
//    cause to the 10 dBm current draw itself, not a wiring fault from the
//    cap soldering. Root-caused (not yet re-tested) to the laptop USB port
//    supplying the node during this test: current-limited/soft 5V rail
//    likely sagging under the higher PA_BOOST transmit current, glitching
//    the SX1278 mid-transmit without ever brownout-resetting the ESP32-S3
//    itself (reset reason stayed power-on throughout). Full diagnosis in
//    docs/report/evidence/build_failures_and_fixes.log entry 6.
//  - NEXT STEP before retrying 10 dBm: re-test on a proper 5V wall adapter
//    or powered USB hub instead of a laptop port. Do not raise this value
//    again until that test has run.
//
// Also still open, independent of the above: the ICASA power/e.r.p. and
// duty-cycle limits for 433 MHz have not been numerically confirmed for
// this project (docs/PACKET_FORMAT.md section 5.1 and the evidence log).
// Indoor bench range is low-risk regardless, but resolve before any
// extended/outdoor range testing or before going above 10 dBm.
//
// Note this affects current draw only - airtime and therefore duty cycle
// are unchanged by output power.
static const int8_t LORA_POWER_DBM = 2;

// Private point-to-point sync word (RadioLib's own default) - deliberately
// not LoRaWAN's public 0x34, since this has nothing to do with LoRaWAN.
static const uint8_t LORA_SYNC_WORD = 0x12;

#endif  // CONFIG_H
