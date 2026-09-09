// Native (host) tests for the packet codec. No board required - build with:
//     g++ -std=c++17 -I firmware/include firmware/test/test_packet.cpp -o /tmp/tp && /tmp/tp
// or under PlatformIO with: pio test -e native
//
// Passing --emit-fixture <path> writes the canonical reference packet to
// disk. That file is committed and the Python gateway decoder is tested
// against it, which is what actually proves the two implementations agree
// rather than merely each being self-consistent.

#include "powerbarter_packet.h"

#include <cstdio>
#include <cstring>
#include <cstdlib>
#include <string>

using namespace powerbarter;

static int failures = 0;
static int checks = 0;

#define CHECK(cond)                                                            \
    do {                                                                       \
        checks++;                                                              \
        if (!(cond)) {                                                         \
            failures++;                                                        \
            std::printf("  FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond);      \
        }                                                                      \
    } while (0)

// The canonical reference packet. Values are deliberately awkward rather
// than round: a negative battery current (discharging) and a negative
// temperature would both pass a test that mishandles sign, if the values
// were positive. Likewise the energy counters exceed 16 bits so a truncating
// bug cannot hide.
static Telemetry reference_packet() {
    Telemetry t;
    t.version        = PACKET_VERSION;
    t.flags          = FLAG_COUNTER_RESET | FLAG_TIME_UNSYNCED;  // 0b00100001 = 33
    t.node_id        = 4242;
    t.seq            = 4294967295u;  // deliberately at the uint32 wrap boundary
    t.uptime_s       = 86399;        // one second short of a day
    t.v_bus_mv       = 25100;        // 25.1 V, a charged 24 V bank
    t.v_pv_mv        = 31700;        // 31.7 V, panel-side, pre-controller
    t.i_pv_ca        = 1234;         // 12.34 A in
    t.i_batt_ca      = -876;         // -8.76 A => discharging
    t.i_load_ca      = 2110;         // 21.10 A out
    t.e_pv_mwh       = 4123456789u;  // near the top of uint32
    t.e_batt_chg_mwh = 123456;
    t.e_batt_dis_mwh = 654321;
    t.e_load_mwh     = 999999999u;
    t.soc_pct2       = 167;          // 83.5 %
    t.temp_c         = -12;
    return t;
}

static void test_size_is_pinned() {
    std::printf("test_size_is_pinned\n");
    uint8_t buf[64];
    std::memset(buf, 0xAA, sizeof(buf));
    Telemetry t = reference_packet();
    size_t n = encode(t, buf);
    CHECK(n == PACKET_SIZE);
    CHECK(PACKET_SIZE == 40);  // v2: v1's 36 + 2 (v_pv_mv) + 2 (seq widened to uint32)
    // encode() must not scribble past the frame - the guard byte survives.
    CHECK(buf[PACKET_SIZE] == 0xAA);
}

static void test_round_trip_preserves_every_field() {
    std::printf("test_round_trip_preserves_every_field\n");
    Telemetry in = reference_packet();
    uint8_t buf[PACKET_SIZE];
    encode(in, buf);

    Telemetry out;
    std::memset(&out, 0, sizeof(out));
    CHECK(decode(buf, PACKET_SIZE, out));

    CHECK(out.version == in.version);
    CHECK(out.flags == in.flags);
    CHECK(out.node_id == in.node_id);
    CHECK(out.seq == in.seq);
    CHECK(out.uptime_s == in.uptime_s);
    CHECK(out.v_bus_mv == in.v_bus_mv);
    CHECK(out.v_pv_mv == in.v_pv_mv);
    CHECK(out.i_pv_ca == in.i_pv_ca);
    CHECK(out.i_batt_ca == in.i_batt_ca);
    CHECK(out.i_load_ca == in.i_load_ca);
    CHECK(out.e_pv_mwh == in.e_pv_mwh);
    CHECK(out.e_batt_chg_mwh == in.e_batt_chg_mwh);
    CHECK(out.e_batt_dis_mwh == in.e_batt_dis_mwh);
    CHECK(out.e_load_mwh == in.e_load_mwh);
    CHECK(out.soc_pct2 == in.soc_pct2);
    CHECK(out.temp_c == in.temp_c);
}

static void test_byte_order_is_little_endian() {
    std::printf("test_byte_order_is_little_endian\n");
    Telemetry t = reference_packet();
    uint8_t buf[PACKET_SIZE];
    encode(t, buf);
    // node_id 4242 = 0x1092 -> low byte first.
    CHECK(buf[2] == 0x92);
    CHECK(buf[3] == 0x10);
    // seq 4294967295 = 0xFFFFFFFF, now 4 bytes at offset 4 (v2: widened from
    // uint16 for the AES-CTR nonce requirement - see the header comment).
    CHECK(buf[4] == 0xFF);
    CHECK(buf[5] == 0xFF);
    CHECK(buf[6] == 0xFF);
    CHECK(buf[7] == 0xFF);
    // uptime 86399 = 0x0001517F, now at offset 8 (shifted by seq's +2 bytes)
    CHECK(buf[8] == 0x7F);
    CHECK(buf[9] == 0x51);
    CHECK(buf[10] == 0x01);
    CHECK(buf[11] == 0x00);
    // v_pv_mv 31700 = 0x7BD4, at offset 14 (v2: new field)
    CHECK(buf[14] == 0xD4);
    CHECK(buf[15] == 0x7B);
    // version and flags sit where a parser can read them before anything else
    CHECK(buf[0] == PACKET_VERSION);
    CHECK(buf[1] == 33);
}

static void test_negative_currents_survive_the_wire() {
    std::printf("test_negative_currents_survive_the_wire\n");
    // Sign handling is the most likely place for a silent bug, and a battery
    // that is discharging is the normal case at night - so this matters.
    const int16_t cases[] = {-1, -876, -32768, 32767, 0};
    for (int16_t v : cases) {
        Telemetry t = reference_packet();
        t.i_batt_ca = v;
        uint8_t buf[PACKET_SIZE];
        encode(t, buf);
        Telemetry out;
        CHECK(decode(buf, PACKET_SIZE, out));
        CHECK(out.i_batt_ca == v);
    }
}

static void test_decode_rejects_bad_frames() {
    std::printf("test_decode_rejects_bad_frames\n");
    Telemetry t = reference_packet();
    uint8_t buf[PACKET_SIZE];
    encode(t, buf);
    Telemetry out;

    CHECK(!decode(buf, PACKET_SIZE - 1, out));   // short frame
    CHECK(!decode(buf, PACKET_SIZE + 1, out));   // long frame

    // Unknown version must be refused outright, not parsed optimistically -
    // field offsets are not stable across versions.
    uint8_t bad[PACKET_SIZE];
    std::memcpy(bad, buf, PACKET_SIZE);
    bad[0] = 99;
    CHECK(!decode(bad, PACKET_SIZE, out));
}

static void test_unit_helpers() {
    std::printf("test_unit_helpers\n");
    CHECK(amps(1234) > 12.33f && amps(1234) < 12.35f);
    CHECK(volts(25100) > 25.09f && volts(25100) < 25.11f);
    // 25.1 V * 12.34 A = 309.734 W
    float w = watts(25100, 1234);
    CHECK(w > 309.6f && w < 309.8f);
    CHECK(kwh(1000000u) > 0.999f && kwh(1000000u) < 1.001f);
    CHECK(soc_known(167));
    CHECK(!soc_known(SOC_UNKNOWN));
    CHECK(soc_percent(167) > 83.4f && soc_percent(167) < 83.6f);
}

static int emit_fixture(const char *path) {
    Telemetry t = reference_packet();
    uint8_t buf[PACKET_SIZE];
    encode(t, buf);
    FILE *f = std::fopen(path, "wb");
    if (!f) {
        std::printf("could not open %s for writing\n", path);
        return 1;
    }
    std::fwrite(buf, 1, PACKET_SIZE, f);
    std::fclose(f);
    std::printf("wrote %zu bytes to %s\n", PACKET_SIZE, path);
    return 0;
}

int main(int argc, char **argv) {
    if (argc == 3 && std::string(argv[1]) == "--emit-fixture") {
        return emit_fixture(argv[2]);
    }

    test_size_is_pinned();
    test_round_trip_preserves_every_field();
    test_byte_order_is_little_endian();
    test_negative_currents_survive_the_wire();
    test_decode_rejects_bad_frames();
    test_unit_helpers();

    std::printf("\n%d checks, %d failures\n", checks, failures);
    return failures == 0 ? 0 : 1;
}
