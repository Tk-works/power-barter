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

// --- Diagnostics ----------------------------------------------------------
//
// These read the modem's own registers over SPI and do NOT depend on the
// DIO0 interrupt. That independence is the whole point: receive() above can
// only ever report what the interrupt tells it, so when the interrupt is
// itself the suspect, it cannot be used to investigate itself. Added at
// Stage 9.5 when the relay initialised cleanly and then heard nothing,
// leaving "no packets are arriving" and "packets arrive but DIO0 never
// fires" indistinguishable from the outside.

// RegIrqFlags (0x12). Bit 6 RxDone, bit 5 PayloadCrcError, bit 4
// ValidHeader, bit 7 RxTimeout.
uint16_t irq_flags();

// RegModemStat (0x18), low 5 bits: bit 0 signal detected, bit 1 signal
// synchronised, bit 2 RX ongoing, bit 3 header info valid, bit 4 modem
// clear. Reports RF activity even when no complete packet ever decodes,
// which is what separates "the band is empty" from "something is there but
// not decoding".
uint8_t modem_status();

// Same contract as receive(), but polls RegIrqFlags for RxDone rather than
// waiting on the DIO0 interrupt. Diagnostic path, not the shipping one.
bool receive_polled(uint8_t *buf, size_t max_len, size_t &out_len);

// RadioLib's numeric status code from the most recent init()/send()/
// start_receive()/receive() call, for logging - see RadioLib's Module.h
// for the RADIOLIB_ERR_* meanings.
int16_t last_error();

}  // namespace radio

#endif  // COMMS_RADIO_H
