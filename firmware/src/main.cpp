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
#include <cmath>

#include "comms/radio.h"
#include "config.h"
#include "powerbarter_packet.h"
// Role-specific headers (crypto, keys, sequence storage) are included
// inside their role's block below rather than here. The relay is defined
// as much by what it cannot reach as by what it does.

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
// --- TX role: Stage 5 send path, 9.2 persisted seq, 9.3 sealed frames ----

// Both of these are included HERE, inside the TX role, rather than at file
// scope - deliberately. The RX node is a pure relay that holds no key
// material (docs/report/evidence/alternatives_considered.md #26), and the
// cleanest way to guarantee that is for the RX build to have no way to
// reach a key even by accident. A key it never compiles is a key it cannot
// leak.
#include "crypto/secure_frame.h"
#include "security_keys.h"
#include "storage/seq_store.h"
#include "storage/seq_store_nvs.h"
#include "sensors/power.h"

#if !POWERBARTER_KEYS_CONFIGURED
#error "No real keys. Copy include/security_keys.h.example to include/security_keys.h, replace both key arrays with random bytes, and set POWERBARTER_KEYS_CONFIGURED to 1. See docs/SECURITY.md section 3."
#endif

// seal() reads exactly SECURED_PLAIN_SIZE bytes from the buffer it is
// given. Today PACKET_SIZE happens to equal that, which is why this works
// at all - but nothing in either header makes the other one true, and a
// future field added to the packet would turn a silent over-read into a
// transmitted frame containing whatever followed the buffer in memory.
// Cheaper to fail the build than to debug that on a radio.
static_assert(powerbarter::PACKET_SIZE == crypto::SECURED_PLAIN_SIZE,
              "packet codec and secure frame disagree on plaintext size");

static const uint32_t TX_INTERVAL_MS = 10000;  // fast bring-up cadence, not the eventual deployment interval
// Must have a matching entry in the gateway's keys.json, under this exact
// id and carrying these exact keys, or every frame is rejected as coming
// from an unknown node.
static const uint16_t TEST_NODE_ID = 1;

static uint32_t last_tx_ms = 0;

// NVS-backed (Stage 9.2) - see storage/seq_store.h for why a plain in-RAM
// counter is not safe here: seq feeds the AES-CTR nonce in
// crypto/secure_frame.cpp, so a value that doesn't survive reboot is a
// confidentiality bug, not just an availability inconvenience.
static storage::SeqStore seq_store;

// Placeholder values only - MeasurementProvider (Stage 10) replaces this.
// `seq` is passed in rather than self-incremented: it must come from
// seq_store_next(), whose return value the caller has to check before
// deciding whether to transmit at all (see loop()).
static powerbarter::Telemetry build_test_packet(uint32_t seq) {
    powerbarter::Telemetry t;
    t.version        = powerbarter::PACKET_VERSION;
    t.flags          = powerbarter::FLAG_TIME_UNSYNCED;
    t.node_id        = TEST_NODE_ID;
    t.seq            = seq;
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
    print_common_banner("Stage 9: LoRa TX node, sealed frames");

    // The common banner reports the plaintext codec, which is still what
    // encode() produces - but it is no longer what goes on the air, and
    // this serial log is the evidence artifact for the report. State what
    // is actually transmitted rather than leaving it to be inferred.
    Serial.printf("Wire       : v%u sealed, %u bytes (AES-128-CTR + CMAC-%u)\n",
                  crypto::SECURED_VERSION, (unsigned)crypto::SECURED_SIZE,
                  (unsigned)(crypto::SECURED_MAC_SIZE * 8));
    Serial.printf("Node id    : %u (must match gateway keys.json)\n",
                  (unsigned)TEST_NODE_ID);
    Serial.println("----------------------------------------");

    radio::Status status = radio::init();
    if (status != radio::Status::Ok) {
        Serial.printf("Radio init FAILED - RadioLib error %d\n", radio::last_error());
        Serial.println("Not transmitting. Check antenna/wiring/power and reflash.");
    } else {
        Serial.println("Radio init OK. Transmitting every 10s.");
    }

    if (!storage::seq_store_init(&seq_store, storage::nvs::load, storage::nvs::store)) {
        // Not fatal to setup() - loop() below re-attempts the reservation
        // commit on every cycle and simply skips transmission until it
        // succeeds, the same "log it, keep retrying, never transmit
        // unsafely" pattern radio failures already use just above.
        Serial.println("seq store init FAILED - will not transmit until this recovers "
                        "(a seq value not safely committed to flash must never be used "
                        "as a CTR nonce - see storage/seq_store.h).");
    } else {
        Serial.println("seq store OK.");
    }

    // Stage 10: Initialize load power sensor (INA219).
    if (!sensors::power::init_load_sensor()) {
        Serial.println("Load sensor init FAILED - sensor not responding on I2C.");
        Serial.println("Check: I2C wiring (GPIO 8/9), sensor power, I2C address 0x40.");
    }
    Serial.println();

    last_tx_ms = millis();
}

void loop() {
    uint32_t now = millis();

    // Stage 10: Read load power sensor every loop cycle for diagnostics.
    // This validates the sensor is working correctly by comparing measured
    // current against expected current: I_expected = V_measured / R_load.
    // Test setup: 7.2V battery → 220Ω resistor → INA219 load terminals.
    sensors::PowerReading power;
    if (sensors::power::read_load_sensor(power)) {
        float expected_ma = sensors::power::expected_current_ma(power.bus_voltage_v, 220.0f);
        float error_pct = 0;
        if (expected_ma > 0) {
            error_pct = fabs(power.shunt_current_ma - expected_ma) / expected_ma * 100.0f;
        }

        Serial.printf("[power] V=%.2fV I_measured=%.1fmA I_expected=%.1fmA error=%.1f%%\n",
                      power.bus_voltage_v,
                      power.shunt_current_ma,
                      expected_ma,
                      error_pct);
    }

    if (now - last_tx_ms >= TX_INTERVAL_MS) {
        last_tx_ms = now;

        uint32_t seq;
        if (!storage::seq_store_next(&seq_store, &seq)) {
            Serial.println("[seq store] FAILED to reserve next seq - skipping this "
                           "transmission rather than risk reusing a CTR nonce.");
        } else {
            powerbarter::Telemetry t = build_test_packet(seq);
            uint8_t plain[powerbarter::PACKET_SIZE];
            powerbarter::encode(t, plain);

            // Seal before transmit: AES-128-CTR over the payload, CMAC over
            // header || ciphertext. From here on nothing plaintext leaves
            // the antenna. The CTR nonce is (node_id || seq), which is why
            // Stage 9.2's persisted seq had to land before this stage and
            // not after - a seq that reset on reboot would repeat the
            // keystream under the key baked in above. See
            // storage/seq_store.h and crypto/secure_frame.cpp.
            uint8_t sealed[crypto::SECURED_SIZE];
            crypto::seal(plain, POWERBARTER_K_ENC, POWERBARTER_K_MAC, sealed);

            uint32_t tx_start_us = micros();
            radio::Status status = radio::send(sealed, sizeof(sealed));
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
    }

    delay(10);
}

#elif defined(NODE_ROLE_RX)
// --- RX role: relay only (Stage 6 receiver, made keyless at Stage 9.4) ----
//
// This node does not decode, decrypt, verify or store anything. It hears a
// packet and prints the bytes. Everything that decides whether those bytes
// mean anything happens at the gateway, which is the only place holding
// keys (docs/report/evidence/alternatives_considered.md #26).
//
// Note what is NOT included here: crypto/secure_frame.h, security_keys.h,
// storage/seq_store.h. Stage 6's version of this role called
// powerbarter::decode() and printed the fields; that became impossible at
// Stage 9.3, when the TX node started sealing, and removing it is most of
// what this stage is. Confirmed by inspection rather than assumed - the key
// bytes appear in node_tx/firmware.bin and are absent from
// node_rx/firmware.bin.
//
// Output contract with gateway/bridge.py:
//
//     PBF <hex> <rssi> <snr>
//
// Anything not starting with PBF is ignored by the bridge, which is why the
// human-readable diagnostic line below is safe to keep alongside it.

// Hex text for a maximum-size packet, plus the terminating NUL. Sized off
// the radio's limit rather than the protocol's frame size for the same
// reason the receive buffer is - see comms/radio.h.
static const size_t HEX_BUF_SIZE = radio::MAX_PACKET_SIZE * 2 + 1;

void setup() {
    Serial.begin(115200);
    delay(2000);
    heap_at_boot = ESP.getFreeHeap();
    print_common_banner("Stage 9: LoRa relay node (no keys, no decode)");

    Serial.println("Role       : relay - forwards opaque bytes, decides nothing");
    Serial.printf("Buffer     : %u bytes (radio maximum, not frame size)\n",
                  (unsigned)radio::MAX_PACKET_SIZE);
    Serial.println("Emitting   : PBF <hex> <rssi> <snr>  (see gateway/bridge.py)");
    Serial.println("----------------------------------------");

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

#if defined(RX_POLL_DIAGNOSTIC)
// Prints the modem's own view of the band once a second, independent of
// DIO0, and receives by polling RegIrqFlags rather than by interrupt.
// Build with: pio run -e node_rx_poll -t upload
//
// Reading the output:
//   det/sync/hdr all 0, flags 0x00   nothing is arriving - RF side (antenna,
//                                    frequency, distance, or TX not radiating)
//   det or sync 1, RxDone never set  energy present but not decoding -
//                                    modem config mismatch
//   RxDone set here but the normal
//   build receives nothing           packets arrive fine; DIO0/interrupt is
//                                    the fault, and everything downstream of
//                                    the radio is innocent
static uint32_t last_status_ms = 0;

static void print_modem_status() {
    uint16_t flags = radio::irq_flags();
    uint8_t st = radio::modem_status();
    Serial.printf("  [poll] irq=0x%02x%s%s%s%s  modem=0x%02x det=%u sync=%u rx=%u hdr=%u  rssi=%.1f\n",
                  (unsigned)(flags & 0xff),
                  (flags & 0x40) ? " RxDone" : "",
                  (flags & 0x20) ? " CRC_ERR" : "",
                  (flags & 0x10) ? " ValidHdr" : "",
                  (flags & 0x80) ? " RxTimeout" : "",
                  (unsigned)st,
                  (unsigned)((st >> 0) & 1),   // signal detected
                  (unsigned)((st >> 1) & 1),   // signal synchronised
                  (unsigned)((st >> 2) & 1),   // RX ongoing
                  (unsigned)((st >> 3) & 1),   // header info valid
                  radio::rssi());
}
#endif

void loop() {
    // Sized to what the radio can deliver, not to what the protocol
    // currently is. A 44-byte frame into a 40-byte buffer would have been
    // truncated silently and arrived at the gateway looking like a valid
    // short frame that inexplicably fails its MAC - see radio::receive().
    uint8_t buf[radio::MAX_PACKET_SIZE];
    size_t len = 0;

#if defined(RX_POLL_DIAGNOSTIC)
    uint32_t now = millis();
    if (now - last_status_ms >= 1000) {
        last_status_ms = now;
        print_modem_status();
    }
    if (radio::receive_polled(buf, sizeof(buf), len)) {
#else
    if (radio::receive(buf, sizeof(buf), len)) {
#endif
        uint32_t heap_now = ESP.getFreeHeap();
        float rssi = radio::rssi();
        float snr = radio::snr();

        // Diagnostic line, for a human watching the serial monitor. The
        // bridge ignores it (no PBF prefix). It deliberately reports only
        // what a keyless relay can actually know: how many bytes arrived
        // and how the radio heard them. No node id, no seq - those live
        // inside a frame this node cannot read.
        Serial.printf("RX  %u bytes  rssi=%.1fdBm snr=%.1fdB  heap=%u (%+d from boot)  reset=%s\n",
                      (unsigned)len, rssi, snr,
                      (unsigned)heap_now,
                      (int)((int32_t)heap_now - (int32_t)heap_at_boot),
                      reset_reason_text(esp_reset_reason()));

        // The frame itself, for the bridge. Built as one string and
        // printed once rather than a printf per byte: at 44 bytes either
        // works, but a 255-byte frame would be 255 separate writes.
        char hex[HEX_BUF_SIZE];
        static const char DIGITS[] = "0123456789abcdef";
        for (size_t i = 0; i < len; i++) {
            hex[i * 2]     = DIGITS[(buf[i] >> 4) & 0x0f];
            hex[i * 2 + 1] = DIGITS[buf[i] & 0x0f];
        }
        hex[len * 2] = '\0';

        Serial.printf("PBF %s %.1f %.1f\n", hex, rssi, snr);
    }

    delay(10);
}

#endif
