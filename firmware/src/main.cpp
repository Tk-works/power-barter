// Power Barter - sensing node, Stage 2: toolchain bring-up diagnostic.
//
// Deliberately minimal. This firmware exists to prove one thing: that this
// machine can build, upload and talk to the board. It touches no radio and
// no sensors, so a failure here is unambiguously a toolchain, cable or board
// problem rather than an application bug.
//
// It also captures a baseline (free heap, reset reason, chip identity) that
// later stages are compared against. That matters more than it looks: the
// classic SX1278 bring-up failure is a brownout reset on first transmit, and
// you cannot recognise an abnormal reset reason if you have never observed
// the normal one.
//
// The previous full-application main.cpp is preserved in git history at
// commit 2e46134 and is being ported into a modular structure over Stages
// 5-8, not discarded:
//     git show 2e46134:firmware/src/main.cpp

#include <Arduino.h>

static const uint32_t HEARTBEAT_INTERVAL_MS = 2000;

static uint32_t last_heartbeat_ms = 0;
static uint32_t heartbeat_count = 0;
static uint32_t heap_at_boot = 0;

// esp_reset_reason() returns an enum; mapping it to text here means the
// serial log is readable without a lookup table to hand. Brownout and
// panic in particular need to be obvious at a glance.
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

    // Native USB CDC enumerates only after the host opens the port, so early
    // output is lost without this pause. A fixed delay rather than
    // "while (!Serial)" because the latter hangs forever on a board running
    // standalone with no host attached - which is exactly how this node will
    // eventually be deployed.
    delay(2000);

    heap_at_boot = ESP.getFreeHeap();

    Serial.println();
    Serial.println("========================================");
    Serial.println("Power Barter - sensing node");
    Serial.println("Stage 2: toolchain bring-up diagnostic");
    Serial.println("========================================");

    // __DATE__/__TIME__ are stamped at compile time, so this line proves the
    // board is running the binary you just built rather than a stale flash -
    // a failure mode that otherwise wastes hours during bring-up.
    Serial.printf("Build      : %s %s\n", __DATE__, __TIME__);
    Serial.printf("Chip       : %s rev%d, %d core(s)\n",
                  ESP.getChipModel(), ESP.getChipRevision(), ESP.getChipCores());
    Serial.printf("CPU freq   : %u MHz\n", (unsigned)getCpuFrequencyMhz());
    Serial.printf("Flash      : %u bytes\n", (unsigned)ESP.getFlashChipSize());
    Serial.printf("PSRAM      : %u bytes\n", (unsigned)ESP.getPsramSize());
    Serial.printf("Free heap  : %u bytes  <- baseline\n", (unsigned)heap_at_boot);
    Serial.printf("Reset      : %s\n", reset_reason_text(esp_reset_reason()));
    Serial.println("----------------------------------------");
    Serial.println("Heartbeat every 2s. Ctrl+C to exit monitor.");
    Serial.println();

#ifdef LED_BUILTIN
    pinMode(LED_BUILTIN, OUTPUT);
#endif

    last_heartbeat_ms = millis();
}

void loop() {
    uint32_t now = millis();

    // Unsigned subtraction rather than comparing timestamps directly, so the
    // ~49-day millis() rollover is handled correctly. Same pattern the
    // application firmware will use for its sample and TX cadence.
    if (now - last_heartbeat_ms >= HEARTBEAT_INTERVAL_MS) {
        last_heartbeat_ms = now;
        heartbeat_count++;

        uint32_t heap_now = ESP.getFreeHeap();

        // Reporting drift from the boot baseline rather than the raw figure:
        // a steady negative trend here is a leak, and it is far easier to see
        // as a delta than by eyeballing successive absolute values.
        Serial.printf("[%4u] uptime=%lus  heap=%u (%+d from boot)\n",
                      (unsigned)heartbeat_count,
                      (unsigned long)(now / 1000),
                      (unsigned)heap_now,
                      (int)((int32_t)heap_now - (int32_t)heap_at_boot));

#ifdef LED_BUILTIN
        // Polarity is unconfirmed on this board (a YD-ESP32-S3, not the
        // XIAO this comment originally assumed), so toggle rather than
        // assert a level - it blinks either way, which is all this check
        // needs: a visual "firmware is running" signal with no monitor
        // attached.
        digitalWrite(LED_BUILTIN, !digitalRead(LED_BUILTIN));
#endif
    }

    delay(10);
}
