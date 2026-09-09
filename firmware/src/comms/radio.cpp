#include "comms/radio.h"

#include <Arduino.h>
#include <RadioLib.h>

#include "config.h"

namespace radio {

namespace {

Module lora_module(PIN_LORA_NSS, PIN_LORA_DIO0, PIN_LORA_RESET);
SX1278 lora(&lora_module);

int16_t g_last_error = RADIOLIB_ERR_NONE;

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

int16_t last_error() {
    return g_last_error;
}

}  // namespace radio
