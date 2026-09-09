// Power Barter - LoRa radio driver, built on RadioLib.
//
// Stage 3's lora_link module proved the raw electrical link exists; this
// module is where that trust actually gets spent. RadioLib is used here
// rather than hand-rolled register writes because a full LoRa TX/RX
// sequence (FIFO management, mode transitions, modem configuration,
// frequency synthesiser calibration) is exactly the kind of thing worth
// getting from a maintained library instead of re-deriving from the
// datasheet - the failure modes of a hand-rolled version would be subtle
// and hard to distinguish from a wiring fault, undoing the whole point of
// having proven the wiring separately at Stage 3.
//
// RadioLib is MIT-licensed (no encumbrance for an academic project) and is
// the de facto standard Arduino/PlatformIO library for the SX127x family -
// there is no ESP-IDF-native SX127x driver to prefer instead; ESP-IDF's own
// radio support is WiFi/BLE only.
//
// Kept deliberately separate from lora_link.{h,cpp}: that module remains
// available as a standalone diagnostic if a future hardware fault ever
// needs to be isolated at the raw-SPI level again, independent of whatever
// RadioLib is doing.

#ifndef COMMS_RADIO_H
#define COMMS_RADIO_H

#include <stdint.h>
#include <stddef.h>

namespace radio {

enum class Status {
    Ok,
    InitFailed,
    SendFailed,
};

// Configures SPI, resets and initialises the SX1278 via RadioLib, and
// applies the parameters in config.h. Call once from setup().
Status init();

// Blocking transmit of exactly `len` bytes. Returns SendFailed on any
// RadioLib error - the caller is responsible for logging radio::last_error()
// for detail.
Status send(const uint8_t *data, size_t len);

// RadioLib's numeric status code from the most recent init()/send() call,
// for logging - see RadioLib's Module.h for the RADIOLIB_ERR_* meanings.
int16_t last_error();

}  // namespace radio

#endif  // COMMS_RADIO_H
