// Power Barter - LoRa telemetry packet, version 1.
//
// The wire contract is specified in docs/PACKET_FORMAT.md; this header and
// gateway/packet.py are two implementations of it. Both are tested against
// the shared byte fixture gateway/tests/fixtures/packet_v1.bin so they
// cannot drift apart silently.
//
// Deliberately free of Arduino/ESP-IDF dependencies: it includes only
// <stdint.h>/<string.h> so the same code compiles natively with g++ and can
// be unit tested on a laptop with no board attached. Anything needing
// hardware belongs in src/, not here.

#ifndef POWERBARTER_PACKET_H
#define POWERBARTER_PACKET_H

#include <stdint.h>
#include <string.h>

namespace powerbarter {

static const uint8_t PACKET_VERSION = 1;
static const size_t PACKET_SIZE = 36;

// Sentinels for "no reading available", chosen at the far end of each type's
// range so they cannot collide with a plausible measurement.
static const uint8_t SOC_UNKNOWN = 255;
static const int8_t TEMP_UNAVAILABLE = -128;

// Reserved node ids: 0 reads as "unset" in too many places to be safe, and
// 65535 is kept for a future broadcast address.
static const uint16_t NODE_ID_UNSET = 0;
static const uint16_t NODE_ID_BROADCAST = 65535;

enum Flags : uint8_t {
    FLAG_COUNTER_RESET = 1 << 0,  // counters restarted; deltas across this packet invalid
    FLAG_PV_FAULT      = 1 << 1,
    FLAG_BATT_FAULT    = 1 << 2,
    FLAG_LOAD_FAULT    = 1 << 3,
    FLAG_LOW_BATTERY   = 1 << 4,
    FLAG_TIME_UNSYNCED = 1 << 5,
};

// Field order and types must match docs/PACKET_FORMAT.md section 2 exactly.
struct Telemetry {
    uint8_t  version;
    uint8_t  flags;
    uint16_t node_id;
    uint16_t seq;
    uint32_t uptime_s;
    uint16_t v_bus_mv;
    int16_t  i_pv_ca;        // centiamps (10 mA)
    int16_t  i_batt_ca;      // + charging, - discharging
    int16_t  i_load_ca;
    uint32_t e_pv_mwh;       // cumulative, not per-interval - see PACKET_FORMAT.md 3.3
    uint32_t e_batt_chg_mwh;
    uint32_t e_batt_dis_mwh;
    uint32_t e_load_mwh;
    uint8_t  soc_pct2;       // 0.5% steps, 255 = unknown
    int8_t   temp_c;
};

// Serialisation is explicit field-by-field rather than a memcpy of a packed
// struct. That costs a few lines but buys two things worth more: the wire
// layout stops depending on compiler packing behaviour (which __attribute__
// ((packed)) makes *likely* but not *guaranteed* to match across toolchains),
// and it stays correct if this is ever built on a big-endian host, since the
// shifts below define byte order rather than inheriting it.

inline void put_u16(uint8_t *b, size_t off, uint16_t v) {
    b[off]     = (uint8_t)(v & 0xFF);
    b[off + 1] = (uint8_t)((v >> 8) & 0xFF);
}

inline void put_u32(uint8_t *b, size_t off, uint32_t v) {
    b[off]     = (uint8_t)(v & 0xFF);
    b[off + 1] = (uint8_t)((v >> 8) & 0xFF);
    b[off + 2] = (uint8_t)((v >> 16) & 0xFF);
    b[off + 3] = (uint8_t)((v >> 24) & 0xFF);
}

inline uint16_t get_u16(const uint8_t *b, size_t off) {
    return (uint16_t)((uint16_t)b[off] | ((uint16_t)b[off + 1] << 8));
}

inline uint32_t get_u32(const uint8_t *b, size_t off) {
    return (uint32_t)b[off]
         | ((uint32_t)b[off + 1] << 8)
         | ((uint32_t)b[off + 2] << 16)
         | ((uint32_t)b[off + 3] << 24);
}

// Signed values go over the wire as two's-complement bit patterns. Casting
// through the unsigned type first makes that explicit and avoids relying on
// implementation-defined signed conversion.
inline void put_i16(uint8_t *b, size_t off, int16_t v) {
    put_u16(b, off, (uint16_t)v);
}

inline int16_t get_i16(const uint8_t *b, size_t off) {
    return (int16_t)get_u16(b, off);
}

// Writes PACKET_SIZE bytes into `out`, which must have room for them.
// Returns bytes written so callers can pass it straight to a radio's
// transmit() length argument.
inline size_t encode(const Telemetry &t, uint8_t *out) {
    out[0] = t.version;
    out[1] = t.flags;
    put_u16(out, 2, t.node_id);
    put_u16(out, 4, t.seq);
    put_u32(out, 6, t.uptime_s);
    put_u16(out, 10, t.v_bus_mv);
    put_i16(out, 12, t.i_pv_ca);
    put_i16(out, 14, t.i_batt_ca);
    put_i16(out, 16, t.i_load_ca);
    put_u32(out, 18, t.e_pv_mwh);
    put_u32(out, 22, t.e_batt_chg_mwh);
    put_u32(out, 26, t.e_batt_dis_mwh);
    put_u32(out, 30, t.e_load_mwh);
    out[34] = t.soc_pct2;
    out[35] = (uint8_t)t.temp_c;
    return PACKET_SIZE;
}

// Returns false without touching `t` if the frame is the wrong length or an
// unrecognised version. Refusing to partially parse an unknown version is
// deliberate: field offsets are not guaranteed stable across versions, so a
// best-effort parse would produce confident nonsense.
inline bool decode(const uint8_t *in, size_t len, Telemetry &t) {
    if (len != PACKET_SIZE) return false;
    if (in[0] != PACKET_VERSION) return false;

    t.version        = in[0];
    t.flags          = in[1];
    t.node_id        = get_u16(in, 2);
    t.seq            = get_u16(in, 4);
    t.uptime_s       = get_u32(in, 6);
    t.v_bus_mv       = get_u16(in, 10);
    t.i_pv_ca        = get_i16(in, 12);
    t.i_batt_ca      = get_i16(in, 14);
    t.i_load_ca      = get_i16(in, 16);
    t.e_pv_mwh       = get_u32(in, 18);
    t.e_batt_chg_mwh = get_u32(in, 22);
    t.e_batt_dis_mwh = get_u32(in, 26);
    t.e_load_mwh     = get_u32(in, 30);
    t.soc_pct2       = in[34];
    t.temp_c         = (int8_t)in[35];
    return true;
}

// --- Unit helpers -------------------------------------------------------
// Kept here so firmware and any host-side tooling agree on the conversions,
// rather than each site re-deriving "centiamps are hundredths of an amp" and
// eventually getting one of them wrong.

inline float amps(int16_t centiamps)        { return centiamps * 0.01f; }
inline float volts(uint16_t millivolts)     { return millivolts * 0.001f; }
inline float watts(uint16_t mv, int16_t ca) { return volts(mv) * amps(ca); }
inline float kwh(uint32_t mwh)              { return mwh * 1e-6f; }

// 255 means "unknown", which must not silently become 127.5%.
inline bool soc_known(uint8_t soc_pct2) { return soc_pct2 != SOC_UNKNOWN; }
inline float soc_percent(uint8_t soc_pct2) { return soc_pct2 * 0.5f; }

}  // namespace powerbarter

#endif  // POWERBARTER_PACKET_H
