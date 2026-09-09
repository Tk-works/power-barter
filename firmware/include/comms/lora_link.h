// Power Barter - raw SPI-level access to the SX1278 (Ra-01) LoRa module.
//
// Deliberately independent of any radio library (RadioLib arrives at
// Stage 4+). Stage 3's job is to prove the electrical link - wiring,
// power, SPI timing - in isolation, so a failure here is unambiguous:
// it's the hardware, not a library/protocol issue. RadioLib's begin() does
// a lot internally and is a harder starting point to debug from blind.

#ifndef COMMS_LORA_LINK_H
#define COMMS_LORA_LINK_H

#include <stdint.h>

namespace lora_link {

// Configures the SPI bus and control pins (NSS, RESET) and performs the
// documented SX1276/77/78 power-on reset sequence. Call once from setup().
void init();

// Reads one register over raw SPI and returns its value. `addr` is a 7-bit
// register address; the read/write flag bit is set internally.
uint8_t read_register(uint8_t addr);

}  // namespace lora_link

#endif  // COMMS_LORA_LINK_H
