// Power Barter - sensing node, Stage 5: LoRa TX.
//
// Goal: transmit one real v2 packet (docs/PACKET_FORMAT.md) over the SX1278
// using RadioLib, reusing the exact codec the gateway will decode with -
// proving the whole chain from "bytes on the wire" up, not just that the
// radio can key up. No RX yet (Stage 6) and no real sensors yet (Stage 10):
// the Telemetry values below are hardcoded placeholders, clearly marked as
// such, purely to exercise the encode+transmit path.
//
// Output power is deliberately conservative (config.h: LORA_POWER_DBM = 2)
// because the decoupling caps flagged back at Stage 3 still aren't
// installed as of this stage - a smaller TX current spike is less likely to
// brown out an underdecoupled supply rail. Reset reason is still watched on
// every attempt for exactly this reason.
//
// seq is a plain in-RAM counter here, deliberately NOT yet persisted to NVS
// - that requirement (docs/PACKET_FORMAT.md 2.1) only matters once Stage 8's
// AES-CTR encryption needs a non-repeating nonce. Implementing NVS
// persistence now would be solving a problem this stage doesn't have yet.
// This is a deliberate, flagged scope decision, not an oversight - do not
// forget it before Stage 8.

#include <Arduino.h>

#include "comms/radio.h"
#include "config.h"
#include "powerbarter_packet.h"

static const uint32_t TX_INTERVAL_MS = 10000;  // fast bring-up cadence, not the eventual deployment interval
static const uint16_t TEST_NODE_ID = 1;

static uint32_t last_tx_ms = 0;
static uint32_t seq_counter = 0;  // see the NVS note above
static uint32_t heap_at_boot = 0;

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

// Placeholder values only - MeasurementProvider (Stage 10) replaces this
// entirely. Numbers are plausible for this project's bench-scale 12V system
// so a packet capture looks sane, nothing more.
static powerbarter::Telemetry build_test_packet() {
    powerbarter::Telemetry t;
    t.version        = powerbarter::PACKET_VERSION;
    t.flags          = powerbarter::FLAG_TIME_UNSYNCED;  // no RTC yet
    t.node_id        = TEST_NODE_ID;
    t.seq            = seq_counter++;
    t.uptime_s       = millis() / 1000;
    t.v_bus_mv       = 12800;   // 12.8 V, resting SLA battery
    t.v_pv_mv        = 17500;   // 17.5 V, near the panel's 18 V Voc
    t.i_pv_ca        = 45;      // 0.45 A
    t.i_batt_ca      = 20;      // 0.20 A, charging
    t.i_load_ca      = 25;      // 0.25 A
    t.e_pv_mwh       = 0;
    t.e_batt_chg_mwh = 0;
    t.e_batt_dis_mwh = 0;
    t.e_load_mwh     = 0;
    t.soc_pct2       = powerbarter::SOC_UNKNOWN;
    t.temp_c         = powerbarter::TEMP_UNAVAILABLE;
    return t;
}

void setup() {
    Serial.begin(115200);
    delay(2000);

    heap_at_boot = ESP.getFreeHeap();

    Serial.println();
    Serial.println("========================================");
    Serial.println("Power Barter - sensing node");
    Serial.println("Stage 5: LoRa TX");
    Serial.println("========================================");
    Serial.printf("Build      : %s %s\n", __DATE__, __TIME__);
    Serial.printf("Reset      : %s\n", reset_reason_text(esp_reset_reason()));
    Serial.printf("Free heap  : %u bytes  <- baseline\n", (unsigned)heap_at_boot);
    Serial.printf("Radio      : %.1f MHz, BW %.0f kHz, SF%u, CR4/%u, %d dBm\n",
                  LORA_FREQ_MHZ, LORA_BW_KHZ, LORA_SF, LORA_CR, LORA_POWER_DBM);
    Serial.printf("Packet     : v%u, %u bytes\n",
                  powerbarter::PACKET_VERSION, (unsigned)powerbarter::PACKET_SIZE);
    Serial.println("----------------------------------------");

    radio::Status status = radio::init();
    if (status != radio::Status::Ok) {
        Serial.printf("Radio init FAILED - RadioLib error %d\n", radio::last_error());
        Serial.println("Not transmitting. Check antenna/wiring/power and reflash.");
    } else {
        Serial.println("Radio init OK.");
    }
    Serial.println();

    last_tx_ms = millis();
}

void loop() {
    uint32_t now = millis();

    if (now - last_tx_ms >= TX_INTERVAL_MS) {
        last_tx_ms = now;

        powerbarter::Telemetry t = build_test_packet();
        uint8_t buf[powerbarter::PACKET_SIZE];
        powerbarter::encode(t, buf);

        uint32_t tx_start_us = micros();
        radio::Status status = radio::send(buf, sizeof(buf));
        uint32_t tx_elapsed_us = micros() - tx_start_us;

        uint32_t heap_now = ESP.getFreeHeap();

        if (status == radio::Status::Ok) {
            // Measured airtime, not the design-guide estimate in
            // PACKET_FORMAT.md section 5 - this is the real number that
            // table still needs, per the note left there at Stage 4.
            Serial.printf("[seq=%4u] TX OK   airtime=%lu ms   heap=%u (%+d from boot)  reset=%s\n",
                          (unsigned)t.seq,
                          (unsigned long)(tx_elapsed_us / 1000),
                          (unsigned)heap_now,
                          (int)((int32_t)heap_now - (int32_t)heap_at_boot),
                          reset_reason_text(esp_reset_reason()));
        } else {
            Serial.printf("[seq=%4u] TX FAILED  RadioLib error %d   heap=%u (%+d from boot)  reset=%s\n",
                          (unsigned)t.seq,
                          radio::last_error(),
                          (unsigned)heap_now,
                          (int)((int32_t)heap_now - (int32_t)heap_at_boot),
                          reset_reason_text(esp_reset_reason()));
        }
    }

    delay(10);
}
