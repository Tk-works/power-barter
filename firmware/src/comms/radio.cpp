#include "comms/radio.h"

#include <Arduino.h>
#include <RadioLib.h>

#include "config.h"

// radio.h publishes MAX_PACKET_SIZE so callers need not include RadioLib.
// This is the one place both values are visible, so it is the only place
// the claim can be checked - without it, a RadioLib upgrade that changed
// the limit would leave our constant quietly wrong.
static_assert(radio::MAX_PACKET_SIZE == RADIOLIB_SX127X_MAX_PACKET_LENGTH,
              "radio::MAX_PACKET_SIZE no longer matches RadioLib's SX127x limit");

namespace radio {

namespace {

Module lora_module(PIN_LORA_NSS, PIN_LORA_DIO0, PIN_LORA_RESET);
SX1278 lora(&lora_module);

int16_t g_last_error = RADIOLIB_ERR_NONE;

// Set by the DIO0 ISR, cleared by receive(). Kept to exactly this - the
// ISR does no RadioLib calls itself, since none of RadioLib's API is
// documented as interrupt-safe; all real work (readData, re-arming)
// happens from receive(), called from the main loop.
volatile bool g_packet_flag = false;

// IRAM_ATTR: ESP32 interrupt handlers must not live in flash that could be
// unmapped (e.g. during a flash write elsewhere), so this must be forced
// into IRAM rather than left to the linker's default placement.
void IRAM_ATTR on_dio0() {
    g_packet_flag = true;
}

}  // namespace

Status init() {
    // begin() resets the chip itself (via the RESET pin passed to Module
    // above) and performs its own internal version-register check, so this
    // implicitly re-confirms what Stage 3's manual probe proved - a failure
    // here after Stage 3 passed points at a config/parameter problem rather
    // than wiring.
    g_last_error = lora.begin(
        LORA_FREQ_MHZ, LORA_BW_KHZ, LORA_SF, LORA_CR,
        LORA_SYNC_WORD, LORA_POWER_DBM, LORA_PREAMBLE_LEN);

    if (g_last_error != RADIOLIB_ERR_NONE) {
        return Status::InitFailed;
    }
    return Status::Ok;
}

Status send(const uint8_t *data, size_t len) {
    g_last_error = lora.transmit(const_cast<uint8_t *>(data), len);
    if (g_last_error != RADIOLIB_ERR_NONE) {
        return Status::SendFailed;
    }
    return Status::Ok;
}

Status start_receive() {
    // This RadioLib version (6.6.0) requires the edge direction explicitly
    // - RISING because DIO0 goes high on "packet received" for the
    // SX127x family and stays high until read, rather than pulsing.
    lora.setDio0Action(on_dio0, RISING);
    g_last_error = lora.startReceive();
    if (g_last_error != RADIOLIB_ERR_NONE) {
        return Status::ReceiveFailed;
    }
    return Status::Ok;
}

uint16_t irq_flags() {
    return lora.getIRQFlags();
}

uint8_t modem_status() {
    return lora.getModemStatus();
}

bool receive_polled(uint8_t *buf, size_t max_len, size_t &out_len) {
    // Bit 6 of RegIrqFlags is RxDone. Written as a local constant rather
    // than reaching for RadioLib's macro so this stays readable against the
    // SX1276 datasheet, which is the authority for what the bit means.
    static const uint16_t IRQ_RX_DONE = 0x40;

    if ((lora.getIRQFlags() & IRQ_RX_DONE) == 0) {
        return false;
    }

    size_t len = lora.getPacketLength();
    if (len > max_len) {
        len = max_len;
    }
    // readData() clears the IRQ flags itself, so no explicit clear is
    // needed here (and clearIRQFlags() is private in this RadioLib version).
    g_last_error = lora.readData(buf, len);
    out_len = len;
    lora.startReceive();
    return g_last_error == RADIOLIB_ERR_NONE;
}

bool receive(uint8_t *buf, size_t max_len, size_t &out_len) {
    if (!g_packet_flag) {
        return false;
    }
    g_packet_flag = false;

    size_t len = lora.getPacketLength();
    if (len > max_len) {
        len = max_len;  // truncate rather than overrun the caller's buffer
    }
    g_last_error = lora.readData(buf, len);
    out_len = len;

    // Re-arm immediately - RadioLib does not automatically stay in receive
    // mode after readData() in interrupt-driven use, so skipping this would
    // silently miss every packet after the first.
    lora.startReceive();

    return g_last_error == RADIOLIB_ERR_NONE;
}

float rssi() {
    return lora.getRSSI();
}

float snr() {
    return lora.getSNR();
}

int16_t last_error() {
    return g_last_error;
}

}  // namespace radio
