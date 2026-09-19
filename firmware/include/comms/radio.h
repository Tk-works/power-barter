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
    ReceiveFailed,
};

// Largest packet the radio can deliver in LoRa mode. Exposed here so a
// caller can size a receive buffer that cannot be overrun by anything the
// radio is physically capable of handing it, without needing RadioLib's
// own headers - this file is the whole abstraction boundary, and a caller
// reaching past it for one constant would breach that for no good reason.
//
// This matters to the relay specifically. receive() below truncates
// silently when a packet exceeds the caller's buffer (see its note), so a
// buffer sized to the *current protocol* rather than to the *radio* turns
// any future frame-format growth into frames that arrive looking valid and
// fail authentication at the gateway with nothing to indicate why. A relay
// sized by this constant keeps working across format changes it knows
// nothing about, which is the entire point of it being a relay.
//
// Pinned against RadioLib's own value by a static_assert in radio.cpp, so
// the two cannot drift apart silently.
static const size_t MAX_PACKET_SIZE = 255;

// Configures SPI, resets and initialises the SX1278 via RadioLib, and
// applies the parameters in config.h. Call once from setup().
Status init();

// Blocking transmit of exactly `len` bytes. Returns SendFailed on any
// RadioLib error - the caller is responsible for logging radio::last_error()
// for detail.
Status send(const uint8_t *data, size_t len);

// Puts the radio into continuous receive mode with an interrupt-driven
// flag on DIO0. Call once from setup() on a receiving node, after init().
Status start_receive();

// Non-blocking - safe to call every loop() iteration. Returns true and
// fills buf/out_len if a packet has arrived since the last call (and
// re-arms receive mode for the next one); returns false otherwise.
//
// TRUNCATION IS SILENT. A packet longer than `max_len` is clamped to
// `max_len` bytes and still reported as success, with out_len == max_len -
// indistinguishable from a genuine packet of exactly that length. Callers
// that cannot tolerate that ambiguity should size their buffer to
// MAX_PACKET_SIZE above, which no LoRa packet can exceed.
bool receive(uint8_t *buf, size_t max_len, size_t &out_len);

// Valid only immediately after receive() returns true - RadioLib updates
// these per-packet, so a call in between would return stale values.
float rssi();
float snr();

// RadioLib's numeric status code from the most recent init()/send()/
// start_receive()/receive() call, for logging - see RadioLib's Module.h
// for the RADIOLIB_ERR_* meanings.
int16_t last_error();

}  // namespace radio

#endif  // COMMS_RADIO_H
