// Power Barter - sensing node, Stage 6: LoRa RX + two-node link.
//
// One codebase, two roles, selected at build time (platformio.ini's
// node_tx/node_rx environments define NODE_ROLE_TX/NODE_ROLE_RX). The TX
// role is Stage 5 unchanged; the RX role is new here.
//
// Architecture decision, settled now rather than guessed at Stage 0:
// interrupt-driven flag on DIO0, checked in the main loop() - NOT a
// dedicated FreeRTOS task. Stage 0's "preliminary" hybrid guess assumed a
// separate task might be needed for async RX; now that RX is actually being
// built, that turns out to be more than this needs. The only reason a
// separate task would earn its complexity is if something else in the loop
// blocked long enough to risk missing a packet - but the other work this
// node does (I2C reads from Stage 10 onward) completes in low single-digit
// milliseconds, nowhere near enough to matter against LoRa's own airtime
// (hundreds of ms). A plain ISR-sets-flag, loop()-checks-and-processes
// pattern (RadioLib's own idiomatic usage) is simpler, has no thread-safety
// surface to get wrong, and is sufficient. Revisit only if a future stage
// introduces a genuinely slow blocking operation on this same core.

#include <Arduino.h>

#include "comms/radio.h"
#include "config.h"
#include "powerbarter_packet.h"

#if !defined(NODE_ROLE_TX) && !defined(NODE_ROLE_RX)
#error "Define NODE_ROLE_TX or NODE_ROLE_RX - build via the node_tx or node_rx PlatformIO environment, not seeed_xiao_esp32s3 directly."
#endif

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

static void print_common_banner(const char *stage_title) {
    Serial.println();
    Serial.println("========================================");
    Serial.println("Power Barter - sensing node");
    Serial.println(stage_title);
    Serial.println("========================================");
    Serial.printf("Build      : %s %s\n", __DATE__, __TIME__);
    Serial.printf("Reset      : %s\n", reset_reason_text(esp_reset_reason()));
    Serial.printf("Free heap  : %u bytes  <- baseline\n", (unsigned)heap_at_boot);
    Serial.printf("Radio      : %.1f MHz, BW %.0f kHz, SF%u, CR4/%u, %d dBm\n",
                  LORA_FREQ_MHZ, LORA_BW_KHZ, LORA_SF, LORA_CR, LORA_POWER_DBM);
    Serial.printf("Packet     : v%u, %u bytes\n",
                  powerbarter::PACKET_VERSION, (unsigned)powerbarter::PACKET_SIZE);
    Serial.println("----------------------------------------");
}

#if defined(NODE_ROLE_TX)
// --- TX role: unchanged from Stage 5 -------------------------------------

static const uint32_t TX_INTERVAL_MS = 10000;  // fast bring-up cadence, not the eventual deployment interval
static const uint16_t TEST_NODE_ID = 1;

static uint32_t last_tx_ms = 0;
static uint32_t seq_counter = 0;  // plain in-RAM counter - NVS persistence is a Stage 8 requirement, not this one

// Placeholder values only - MeasurementProvider (Stage 10) replaces this.
static powerbarter::Telemetry build_test_packet() {
    powerbarter::Telemetry t;
    t.version        = powerbarter::PACKET_VERSION;
    t.flags          = powerbarter::FLAG_TIME_UNSYNCED;
    t.node_id        = TEST_NODE_ID;
    t.seq            = seq_counter++;
    t.uptime_s       = millis() / 1000;
    t.v_bus_mv       = 12800;
    t.v_pv_mv        = 17500;
    t.i_pv_ca        = 45;
    t.i_batt_ca      = 20;
    t.i_load_ca      = 25;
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
    print_common_banner("Stage 6: LoRa TX node");

    radio::Status status = radio::init();
    if (status != radio::Status::Ok) {
        Serial.printf("Radio init FAILED - RadioLib error %d\n", radio::last_error());
        Serial.println("Not transmitting. Check antenna/wiring/power and reflash.");
    } else {
        Serial.println("Radio init OK. Transmitting every 10s.");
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

#elif defined(NODE_ROLE_RX)
// --- RX role: new at Stage 6 ----------------------------------------------

void setup() {
    Serial.begin(115200);
    delay(2000);
    heap_at_boot = ESP.getFreeHeap();
    print_common_banner("Stage 6: LoRa RX node");

    radio::Status status = radio::init();
    if (status != radio::Status::Ok) {
        Serial.printf("Radio init FAILED - RadioLib error %d\n", radio::last_error());
        Serial.println("Not listening. Check antenna/wiring/power and reflash.");
        Serial.println();
        return;
    }

    status = radio::start_receive();
    if (status != radio::Status::Ok) {
        Serial.printf("start_receive() FAILED - RadioLib error %d\n", radio::last_error());
        Serial.println();
        return;
    }

    Serial.println("Radio init OK. Listening...");
    Serial.println();
}

void loop() {
    uint8_t buf[powerbarter::PACKET_SIZE];
    size_t len = 0;

    if (radio::receive(buf, sizeof(buf), len)) {
        uint32_t heap_now = ESP.getFreeHeap();
        float rssi = radio::rssi();
        float snr = radio::snr();

        powerbarter::Telemetry t;
        if (len == powerbarter::PACKET_SIZE && powerbarter::decode(buf, len, t)) {
            Serial.printf(
                "RX  node=%u seq=%4u  v_bus=%.2fV v_pv=%.2fV i_pv=%.2fA i_batt=%.2fA i_load=%.2fA"
                "  rssi=%.1fdBm snr=%.1fdB  heap=%u (%+d from boot)  reset=%s\n",
                (unsigned)t.node_id, (unsigned)t.seq,
                powerbarter::volts(t.v_bus_mv), powerbarter::volts(t.v_pv_mv),
                powerbarter::amps(t.i_pv_ca), powerbarter::amps(t.i_batt_ca),
                powerbarter::amps(t.i_load_ca),
                rssi, snr,
                (unsigned)heap_now, (int)((int32_t)heap_now - (int32_t)heap_at_boot),
                reset_reason_text(esp_reset_reason()));
        } else {
            // Wrong length or unrecognised version - could be noise, a
            // different device on the same frequency, or a real bug.
            // Printed rather than silently dropped, since at this stage
            // any such frame is worth looking at directly.
            Serial.printf(
                "RX  %u bytes, decode FAILED (expected %u)  rssi=%.1fdBm snr=%.1fdB  reset=%s\n",
                (unsigned)len, (unsigned)powerbarter::PACKET_SIZE, rssi, snr,
                reset_reason_text(esp_reset_reason()));
        }
    }

    delay(10);
}

#endif
