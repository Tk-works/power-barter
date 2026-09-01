// Power Barter - ESP32-S3 sensing node firmware (subsystem 4.6).
//
// Pipeline, as specified in PROJECT_STRUCTURE.md 4.6:
//     acquisition -> filtering -> P = VI -> energy accumulation (E = integral
//     of P dt) -> packet formation -> LoRa TX -> sleep
//
// Three INA226 channels (PV, battery, load) on one I2C bus, matching the
// simulation's p_pv / p_batt_charge / p_batt_discharge / p_load so measured
// data is directly comparable with simulated data. See docs/PACKET_FORMAT.md
// section 3.2 for why three channels rather than one.
//
// NOT YET RUN ON HARDWARE. Written against the RadioLib and INA226 APIs
// while waiting on parts; the pin map and the radio module choice in
// particular are placeholders that must be checked against the actual
// wiring before first flash. Every such spot is marked TODO(hardware).
// The packet codec it depends on, by contrast, is fully tested on the host
// (firmware/test/test_packet.cpp) and is not expected to change.

#include <Arduino.h>
#include <Wire.h>
#include <INA226.h>
#include <RadioLib.h>

#include "powerbarter_packet.h"

using namespace powerbarter;

// --- Configuration ------------------------------------------------------

static const uint16_t NODE_ID = 1;  // TODO(hardware): unique per deployed node

// 60 s cadence. Chosen against LoRa duty-cycle limits, not arbitrarily -
// see docs/PACKET_FORMAT.md section 5 for the airtime table. Note that
// SF11/SF12 exceed a 1% duty cycle at this interval, so the spreading-factor
// sweep must lengthen this rather than hold it fixed.
static const uint32_t TX_INTERVAL_MS = 60000;

// Sampling runs much faster than transmission: the packet reports an average
// over the interval and an accumulated energy total, so a 60 s packet still
// reflects short load spikes instead of a single instantaneous sample that
// might land anywhere.
static const uint32_t SAMPLE_INTERVAL_MS = 250;

// TODO(hardware): confirm against the actual radio module and wiring.
static const float LORA_FREQ_MHZ = 868.0;   // ISM band used in South Africa
static const float LORA_BW_KHZ = 125.0;
static const uint8_t LORA_SF = 9;           // within duty cycle at 60 s
static const uint8_t LORA_CR = 5;           // 4/5
static const int8_t LORA_POWER_DBM = 14;

// TODO(hardware): XIAO ESP32S3 pin map for the chosen LoRa module.
static const int PIN_LORA_CS = 41;
static const int PIN_LORA_DIO1 = 39;
static const int PIN_LORA_RESET = 42;
static const int PIN_LORA_BUSY = 40;

// INA226 I2C addresses, set by strapping A0/A1 on each breakout.
static const uint8_t ADDR_PV = 0x40;
static const uint8_t ADDR_BATT = 0x41;
static const uint8_t ADDR_LOAD = 0x44;

// TODO(hardware): must match the shunt actually fitted. Getting this wrong
// scales every current and energy reading, and the error is silent.
static const float SHUNT_OHMS = 0.002;
static const float MAX_EXPECTED_AMPS = 20.0;

INA226 ina_pv(ADDR_PV);
INA226 ina_batt(ADDR_BATT);
INA226 ina_load(ADDR_LOAD);

SX1262 radio = new Module(PIN_LORA_CS, PIN_LORA_DIO1, PIN_LORA_RESET, PIN_LORA_BUSY);

// --- Accumulator state --------------------------------------------------

// Energy is accumulated in double-precision watt-hours and only converted to
// the packet's integer mWh at transmit time. Accumulating directly into the
// integer field would discard the sub-milliwatt-hour remainder on every
// sample - at 4 samples/second that truncation compounds into a systematic
// downward drift, which is exactly the kind of error that is invisible until
// the energy totals are compared against a reference meter.
static double e_pv_wh = 0.0;
static double e_batt_chg_wh = 0.0;
static double e_batt_dis_wh = 0.0;
static double e_load_wh = 0.0;

// Running means over the current TX interval.
static double sum_v_mv = 0.0, sum_i_pv_ca = 0.0, sum_i_batt_ca = 0.0, sum_i_load_ca = 0.0;
static uint32_t sample_count = 0;

static uint16_t seq = 0;
static uint8_t pending_flags = FLAG_COUNTER_RESET | FLAG_TIME_UNSYNCED;
static uint32_t last_sample_ms = 0;
static uint32_t last_tx_ms = 0;

// --- Helpers ------------------------------------------------------------

static bool init_ina(INA226 &ina, const char *name, uint8_t fault_flag) {
    if (!ina.begin()) {
        Serial.printf("INA226 %s not found\n", name);
        pending_flags |= fault_flag;
        return false;
    }
    if (ina.setMaxCurrentShunt(MAX_EXPECTED_AMPS, SHUNT_OHMS) != 0) {
        Serial.printf("INA226 %s shunt config rejected\n", name);
        pending_flags |= fault_flag;
        return false;
    }
    return true;
}

// Saturating conversion to the packet's int16 centiamp field. Without the
// clamp, an out-of-range reading would wrap and a large positive current
// would be transmitted as a large negative one - a fault that would look
// like a physically meaningful reverse flow rather than an overflow.
static int16_t to_centiamps(float amps_value) {
    float ca = amps_value * 100.0f;
    if (ca > 32767.0f) return 32767;
    if (ca < -32768.0f) return -32768;
    return (int16_t)lroundf(ca);
}

static uint16_t to_millivolts(float volts_value) {
    float mv = volts_value * 1000.0f;
    if (mv < 0.0f) return 0;
    if (mv > 65535.0f) return 65535;
    return (uint16_t)lroundf(mv);
}

static uint32_t wh_to_mwh_saturating(double wh) {
    double mwh = wh * 1000.0;
    if (mwh < 0.0) return 0;
    if (mwh > 4294967295.0) return 4294967295u;
    return (uint32_t)mwh;
}

// --- Pipeline stages ----------------------------------------------------

static void sample_once(double dt_s) {
    float v_bus = ina_batt.getBusVoltage();  // common DC bus - see PACKET_FORMAT 3.1
    float i_pv = ina_pv.getCurrent();
    float i_batt = ina_batt.getCurrent();
    float i_load = ina_load.getCurrent();

    // P = VI, then E = integral of P dt accumulated per channel.
    double p_pv = v_bus * i_pv;
    double p_batt = v_bus * i_batt;
    double p_load = v_bus * i_load;
    double hours = dt_s / 3600.0;

    if (p_pv > 0) e_pv_wh += p_pv * hours;
    // Charge and discharge accumulate separately so round-trip efficiency
    // stays recoverable - a single net counter could not distinguish
    // "1 kWh in and 1 kWh out" from "nothing happened".
    if (p_batt > 0) e_batt_chg_wh += p_batt * hours;
    else            e_batt_dis_wh += -p_batt * hours;
    if (p_load > 0) e_load_wh += p_load * hours;

    sum_v_mv += v_bus * 1000.0;
    sum_i_pv_ca += i_pv * 100.0;
    sum_i_batt_ca += i_batt * 100.0;
    sum_i_load_ca += i_load * 100.0;
    sample_count++;
}

static Telemetry build_packet() {
    Telemetry t;
    t.version = PACKET_VERSION;
    t.flags = pending_flags;
    t.node_id = NODE_ID;
    t.seq = seq;
    t.uptime_s = millis() / 1000;

    // Guard against a TX interval in which every sample failed - reporting
    // 0 V would be indistinguishable from a genuinely dead bus.
    if (sample_count > 0) {
        t.v_bus_mv = to_millivolts((float)(sum_v_mv / sample_count) / 1000.0f);
        t.i_pv_ca = to_centiamps((float)(sum_i_pv_ca / sample_count) / 100.0f);
        t.i_batt_ca = to_centiamps((float)(sum_i_batt_ca / sample_count) / 100.0f);
        t.i_load_ca = to_centiamps((float)(sum_i_load_ca / sample_count) / 100.0f);
    } else {
        t.v_bus_mv = 0;
        t.i_pv_ca = 0;
        t.i_batt_ca = 0;
        t.i_load_ca = 0;
        t.flags |= FLAG_PV_FAULT | FLAG_BATT_FAULT | FLAG_LOAD_FAULT;
    }

    t.e_pv_mwh = wh_to_mwh_saturating(e_pv_wh);
    t.e_batt_chg_mwh = wh_to_mwh_saturating(e_batt_chg_wh);
    t.e_batt_dis_mwh = wh_to_mwh_saturating(e_batt_dis_wh);
    t.e_load_mwh = wh_to_mwh_saturating(e_load_wh);

    // The node has no coulomb-counting reference yet, so it does not claim
    // to know SOC. 255 says "unknown" rather than inventing a number the
    // gateway would treat as measured.
    t.soc_pct2 = SOC_UNKNOWN;
    t.temp_c = (int8_t)constrain((int)roundf(temperatureRead()), -127, 127);
    return t;
}

static void transmit(const Telemetry &t) {
    uint8_t buf[PACKET_SIZE];
    size_t len = encode(t, buf);

    int state = radio.transmit(buf, len);
    if (state == RADIOLIB_ERR_NONE) {
        Serial.printf("TX seq=%u v=%.2fV pv=%.2fA batt=%.2fA load=%.2fA\n",
                      t.seq, volts(t.v_bus_mv), amps(t.i_pv_ca),
                      amps(t.i_batt_ca), amps(t.i_load_ca));
        // Only cleared on a confirmed send: if the transmission failed, the
        // reset flag must persist so the gateway still learns the counters
        // restarted once a packet does get through.
        pending_flags &= ~FLAG_COUNTER_RESET;
    } else {
        Serial.printf("TX failed, RadioLib state %d\n", state);
    }

    seq++;  // counts transmission attempts, so gateway-side loss is measurable
}

// --- Arduino entry points ----------------------------------------------

void setup() {
    Serial.begin(115200);
    delay(2000);  // native USB CDC needs a moment before output is visible
    Serial.println("Power Barter sensing node starting");

    Wire.begin();
    init_ina(ina_pv, "PV", FLAG_PV_FAULT);
    init_ina(ina_batt, "BATT", FLAG_BATT_FAULT);
    init_ina(ina_load, "LOAD", FLAG_LOAD_FAULT);

    int state = radio.begin(LORA_FREQ_MHZ, LORA_BW_KHZ, LORA_SF, LORA_CR);
    if (state != RADIOLIB_ERR_NONE) {
        Serial.printf("Radio init failed, state %d - halting\n", state);
        // Halt rather than continue: a node that samples but cannot transmit
        // burns battery producing data nobody receives, and its silence would
        // be indistinguishable from being out of range.
        while (true) delay(1000);
    }
    radio.setOutputPower(LORA_POWER_DBM);
    Serial.printf("Radio up: %.1f MHz SF%u BW%.0f kHz\n",
                  LORA_FREQ_MHZ, LORA_SF, LORA_BW_KHZ);

    last_sample_ms = millis();
    last_tx_ms = millis();
}

void loop() {
    uint32_t now = millis();

    // millis() wraps after ~49 days. Unsigned subtraction handles the wrap
    // correctly; comparing timestamps directly would not.
    if (now - last_sample_ms >= SAMPLE_INTERVAL_MS) {
        double dt_s = (now - last_sample_ms) / 1000.0;
        last_sample_ms = now;
        sample_once(dt_s);
    }

    if (now - last_tx_ms >= TX_INTERVAL_MS) {
        last_tx_ms = now;
        transmit(build_packet());
        sum_v_mv = sum_i_pv_ca = sum_i_batt_ca = sum_i_load_ca = 0.0;
        sample_count = 0;
    }

    // TODO(hardware): replace with light sleep between samples once the
    // power budget is being measured (subsystem 4.9). Kept as a plain delay
    // for first bring-up so serial output stays continuous and debuggable.
    delay(10);
}
