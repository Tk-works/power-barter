// Power Barter - sensing node, Stage 3: SX1278 SPI bring-up.
//
// Goal: prove raw SPI communication with the physical SX1278 (Ra-01)
// module before trusting any radio library. Reads RegVersion (SPI address
// 0x42), which genuine SX1276/77/78 silicon always returns as 0x12 per
// datasheet. Deliberately more primitive than RadioLib's begin(): a
// mismatch here is unambiguous - wiring, power, or a dead module - rather
// than a library/protocol-level failure that's harder to localise.
//
// Still watching the Stage 2 baseline (free heap, reset reason) on every
// run: powering up and driving SPI to the SX1278 is exactly the kind of
// current draw that triggers a brownout on inadequately decoupled supply
// rails, so an unexpected BROWNOUT reset here is a meaningful signal, not
// diagnostic noise.

#include <Arduino.h>

#include "comms/lora_link.h"
#include "config.h"

static const uint32_t PROBE_INTERVAL_MS = 2000;
static const uint8_t REG_VERSION_ADDR = 0x42;
static const uint8_t REG_VERSION_EXPECTED = 0x12;

static uint32_t last_probe_ms = 0;
static uint32_t heap_at_boot = 0;

// Same mapping as Stage 2 - kept identical so the two stages' logs read the
// same way and stay directly comparable.
static const char *reset_reason_text(esp_reset_reason_t reason) {
    switch (reason) {
        case ESP_RST_POWERON:   return "power-on";
        case ESP_RST_EXT:       return "external pin";
        case ESP_RST_SW:        return "software";
        case ESP_RST_PANIC:     return "PANIC / exception";
        case ESP_RST_INT_WDT:   return "interrupt watchdog";
        case ESP_RST_TASK_WDT:  return "task watchdog";
        case ESP_RST_WDT:       return "other watchdog";
        case ESP_RST_DEEPSLEEP: return "deep sleep wake";
        case ESP_RST_BROWNOUT:  return "BROWNOUT";
        case ESP_RST_SDIO:      return "SDIO";
        default:                return "unknown";
    }
}

void setup() {
    Serial.begin(115200);
    delay(2000);

    heap_at_boot = ESP.getFreeHeap();

    Serial.println();
    Serial.println("========================================");
    Serial.println("Power Barter - sensing node");
    Serial.println("Stage 3: SX1278 SPI bring-up");
    Serial.println("========================================");
    Serial.printf("Build      : %s %s\n", __DATE__, __TIME__);
    Serial.printf("Reset      : %s\n", reset_reason_text(esp_reset_reason()));
    Serial.printf("Free heap  : %u bytes  <- baseline\n", (unsigned)heap_at_boot);
    Serial.println("----------------------------------------");
    Serial.printf("Pins: SCK=%d MISO=%d MOSI=%d NSS=%d RESET=%d DIO0=%d\n",
                  PIN_LORA_SCK, PIN_LORA_MISO, PIN_LORA_MOSI,
                  PIN_LORA_NSS, PIN_LORA_RESET, PIN_LORA_DIO0);
    Serial.printf("Probing RegVersion (0x%02X) every %us. Expect 0x%02X.\n",
                  REG_VERSION_ADDR, PROBE_INTERVAL_MS / 1000, REG_VERSION_EXPECTED);
    Serial.println();

    lora_link::init();

    last_probe_ms = millis();
}

void loop() {
    uint32_t now = millis();

    if (now - last_probe_ms >= PROBE_INTERVAL_MS) {
        last_probe_ms = now;

        uint8_t version = lora_link::read_register(REG_VERSION_ADDR);
        bool ok = (version == REG_VERSION_EXPECTED);

        uint32_t heap_now = ESP.getFreeHeap();

        Serial.printf("[uptime=%4lus] RegVersion=0x%02X  %-32s heap=%u (%+d from boot)  reset=%s\n",
                      (unsigned long)(now / 1000),
                      version,
                      ok ? "OK (matches SX1276/77/78)" : "MISMATCH - check wiring/power",
                      (unsigned)heap_now,
                      (int)((int32_t)heap_now - (int32_t)heap_at_boot),
                      reset_reason_text(esp_reset_reason()));
    }

    delay(10);
}
