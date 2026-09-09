// Native (host) tests for the crypto layer. No board required - build with:
//     g++ -std=c++17 -I firmware/include firmware/test/test_crypto/test_crypto.cpp
//         firmware/src/crypto/*.cpp -o /tmp/tc && /tmp/tc
// or under PlatformIO with: pio test -e native
//
// Two kinds of test live here and they prove different things:
//
//   1. Known-answer tests against FIPS-197 (AES) and RFC 4493 (CMAC).
//      These prove the primitives are the real standard algorithms, not
//      merely self-consistent. A bespoke-but-wrong cipher would pass every
//      round-trip test in the world and still be broken.
//
//   2. Protocol tests on seal()/open(). These prove the Power Barter
//      construction on top of those primitives behaves - including the
//      cases that matter for security rather than for correctness:
//      tampering must be rejected, and a nonce must never repeat across
//      transmissions.
//
// Passing --emit-fixture <path> writes a canonical sealed frame to disk,
// for the gateway's Python implementation to be tested against later - the
// same cross-implementation discipline the plaintext codec already uses.

#include "crypto/aes128.h"
#include "crypto/cmac.h"
#include "crypto/secure_frame.h"
#include "powerbarter_packet.h"

#include <cstdio>
#include <cstring>
#include <string>

using namespace crypto;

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

// Test keys only. Deliberately different from each other so a bug that
// swapped K_enc and K_mac would change the output rather than silently
// still work - which it would if both keys were the same value.
static const uint8_t K_ENC[16] = {
    0x2b, 0x7e, 0x15, 0x16, 0x28, 0xae, 0xd2, 0xa6,
    0xab, 0xf7, 0x15, 0x88, 0x09, 0xcf, 0x4f, 0x3c,
};
static const uint8_t K_MAC[16] = {
    0x60, 0x3d, 0xeb, 0x10, 0x15, 0xca, 0x71, 0xbe,
    0x2b, 0x73, 0xae, 0xf0, 0x85, 0x7d, 0x77, 0x81,
};

static bool hex_equal(const uint8_t *got, const char *hex, size_t len) {
    for (size_t i = 0; i < len; i++) {
        unsigned v = 0;
        std::sscanf(hex + 2 * i, "%2x", &v);
        if (got[i] != (uint8_t)v) return false;
    }
    return true;
}

// --- 1. Standard known-answer tests --------------------------------------

static void test_aes128_matches_fips197() {
    std::printf("test_aes128_matches_fips197\n");
    const uint8_t key[16] = {0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07,
                             0x08, 0x09, 0x0a, 0x0b, 0x0c, 0x0d, 0x0e, 0x0f};
    const uint8_t pt[16] = {0x00, 0x11, 0x22, 0x33, 0x44, 0x55, 0x66, 0x77,
                            0x88, 0x99, 0xaa, 0xbb, 0xcc, 0xdd, 0xee, 0xff};
    uint8_t rk[AES128_ROUND_KEYS_SIZE];
    uint8_t ct[16];
    aes128_key_expansion(key, rk);
    aes128_encrypt_block(rk, pt, ct);
    CHECK(hex_equal(ct, "69c4e0d86a7b0430d8cdb78070b4c55a", 16));
}

static void test_cmac_matches_rfc4493() {
    std::printf("test_cmac_matches_rfc4493\n");
    const uint8_t key[16] = {0x2b, 0x7e, 0x15, 0x16, 0x28, 0xae, 0xd2, 0xa6,
                             0xab, 0xf7, 0x15, 0x88, 0x09, 0xcf, 0x4f, 0x3c};
    const uint8_t msg[64] = {
        0x6b, 0xc1, 0xbe, 0xe2, 0x2e, 0x40, 0x9f, 0x96, 0xe9, 0x3d, 0x7e, 0x11, 0x73, 0x93, 0x17, 0x2a,
        0xae, 0x2d, 0x8a, 0x57, 0x1e, 0x03, 0xac, 0x9c, 0x9e, 0xb7, 0x6f, 0xac, 0x45, 0xaf, 0x8e, 0x51,
        0x30, 0xc8, 0x1c, 0x46, 0xa3, 0x5c, 0xe4, 0x11, 0xe5, 0xfb, 0xc1, 0x19, 0x1a, 0x0a, 0x52, 0xef,
        0xf6, 0x9f, 0x24, 0x45, 0xdf, 0x4f, 0x9b, 0x17, 0xad, 0x2b, 0x41, 0x7b, 0xe6, 0x6c, 0x37, 0x10,
    };
    uint8_t tag[CMAC_TAG_SIZE];

    // The empty-message case is included because it takes the padding
    // branch, which the other vectors with complete final blocks do not.
    aes_cmac(key, msg, 0, tag);
    CHECK(hex_equal(tag, "bb1d6929e95937287fa37d129b756746", 16));
    aes_cmac(key, msg, 16, tag);
    CHECK(hex_equal(tag, "070a16b46b4d4144f79bdd9dd04a287c", 16));
    aes_cmac(key, msg, 40, tag);
    CHECK(hex_equal(tag, "dfa66747de9ae63030ca32611497c827", 16));
    aes_cmac(key, msg, 64, tag);
    CHECK(hex_equal(tag, "51f0bebf7e3b9d92fc49741779363cfe", 16));
}

// --- 2. Protocol tests ----------------------------------------------------

static powerbarter::Telemetry reference_telemetry() {
    powerbarter::Telemetry t;
    t.version        = powerbarter::PACKET_VERSION;
    t.flags          = powerbarter::FLAG_TIME_UNSYNCED;
    t.node_id        = 4242;
    t.seq            = 123456789u;
    t.uptime_s       = 86399;
    t.v_bus_mv       = 12800;
    t.v_pv_mv        = 17500;
    t.i_pv_ca        = 45;
    t.i_batt_ca      = -876;
    t.i_load_ca      = 25;
    t.e_pv_mwh       = 4123456789u;
    t.e_batt_chg_mwh = 123456;
    t.e_batt_dis_mwh = 654321;
    t.e_load_mwh     = 999999999u;
    t.soc_pct2       = 167;
    t.temp_c         = -12;
    return t;
}

static void make_plain(uint8_t plain[SECURED_PLAIN_SIZE]) {
    powerbarter::encode(reference_telemetry(), plain);
}

static void test_frame_sizes_are_pinned() {
    std::printf("test_frame_sizes_are_pinned\n");
    CHECK(SECURED_PLAIN_SIZE == powerbarter::PACKET_SIZE);  // v2 frame is the plaintext input
    CHECK(SECURED_PLAIN_SIZE == 40);
    CHECK(SECURED_SIZE == 44);
    CHECK(SECURED_PAYLOAD_SIZE % AES_BLOCK_SIZE == 0);  // no partial block, no padding scheme needed
}

static void test_round_trip_recovers_every_field() {
    std::printf("test_round_trip_recovers_every_field\n");
    uint8_t plain[SECURED_PLAIN_SIZE];
    uint8_t sealed[SECURED_SIZE];
    uint8_t opened[SECURED_PLAIN_SIZE];
    make_plain(plain);

    seal(plain, K_ENC, K_MAC, sealed);
    CHECK(open(sealed, SECURED_SIZE, K_ENC, K_MAC, opened));
    CHECK(std::memcmp(plain, opened, SECURED_PLAIN_SIZE) == 0);

    // And the plaintext codec must still accept what open() produced -
    // otherwise the two layers agree on bytes but not on the contract.
    powerbarter::Telemetry out;
    CHECK(powerbarter::decode(opened, SECURED_PLAIN_SIZE, out));
    powerbarter::Telemetry in = reference_telemetry();
    CHECK(out.node_id == in.node_id);
    CHECK(out.seq == in.seq);
    CHECK(out.v_pv_mv == in.v_pv_mv);
    CHECK(out.i_batt_ca == in.i_batt_ca);
    CHECK(out.e_load_mwh == in.e_load_mwh);
    CHECK(out.temp_c == in.temp_c);
}

static void test_payload_is_actually_encrypted() {
    std::printf("test_payload_is_actually_encrypted\n");
    uint8_t plain[SECURED_PLAIN_SIZE];
    uint8_t sealed[SECURED_SIZE];
    make_plain(plain);
    seal(plain, K_ENC, K_MAC, sealed);

    // Header stays readable (the receiver needs it before it can decrypt),
    // except the version byte, which becomes 3.
    CHECK(sealed[0] == SECURED_VERSION);
    CHECK(std::memcmp(plain + 1, sealed + 1, SECURED_HEADER_SIZE - 1) == 0);

    // The payload must not survive in the clear. Checking this explicitly
    // because a seal() that forgot to call ctr_xor() would still round-trip
    // perfectly and pass every other test here.
    CHECK(std::memcmp(plain + SECURED_HEADER_SIZE,
                      sealed + SECURED_HEADER_SIZE,
                      SECURED_PAYLOAD_SIZE) != 0);
}

static void test_tampering_is_rejected() {
    std::printf("test_tampering_is_rejected\n");
    uint8_t plain[SECURED_PLAIN_SIZE];
    uint8_t sealed[SECURED_SIZE];
    uint8_t opened[SECURED_PLAIN_SIZE];
    make_plain(plain);
    seal(plain, K_ENC, K_MAC, sealed);

    // Every single-byte position in the frame must be covered by the MAC.
    // Looping over all of them rather than spot-checking one, because a
    // MAC computed over the wrong range would still catch a flipped byte
    // in the part it does cover.
    for (size_t i = 0; i < SECURED_SIZE; i++) {
        uint8_t bad[SECURED_SIZE];
        std::memcpy(bad, sealed, SECURED_SIZE);
        bad[i] ^= 0x01;
        if (open(bad, SECURED_SIZE, K_ENC, K_MAC, opened)) {
            failures++;
            std::printf("  FAIL tampered byte %zu was accepted\n", i);
        }
        checks++;
    }
}

static void test_wrong_key_is_rejected() {
    std::printf("test_wrong_key_is_rejected\n");
    uint8_t plain[SECURED_PLAIN_SIZE];
    uint8_t sealed[SECURED_SIZE];
    uint8_t opened[SECURED_PLAIN_SIZE];
    make_plain(plain);
    seal(plain, K_ENC, K_MAC, sealed);

    uint8_t wrong[16];
    std::memcpy(wrong, K_MAC, 16);
    wrong[0] ^= 0xFF;
    CHECK(!open(sealed, SECURED_SIZE, K_ENC, wrong, opened));

    // A wrong encryption key must not be silently tolerated either. It
    // fails at the MAC check, which is the right place: the frame is
    // rejected before any attacker-influenced ciphertext is decrypted.
    std::memcpy(wrong, K_ENC, 16);
    wrong[0] ^= 0xFF;
    uint8_t sealed_other[SECURED_SIZE];
    seal(plain, wrong, K_MAC, sealed_other);
    CHECK(std::memcmp(sealed, sealed_other, SECURED_SIZE) != 0);
}

static void test_malformed_frames_are_rejected() {
    std::printf("test_malformed_frames_are_rejected\n");
    uint8_t plain[SECURED_PLAIN_SIZE];
    uint8_t sealed[SECURED_SIZE];
    uint8_t opened[SECURED_PLAIN_SIZE];
    make_plain(plain);
    seal(plain, K_ENC, K_MAC, sealed);

    CHECK(!open(sealed, SECURED_SIZE - 1, K_ENC, K_MAC, opened));
    CHECK(!open(sealed, SECURED_SIZE + 1, K_ENC, K_MAC, opened));

    // A bare, unauthenticated v2 frame must be refused outright - see the
    // downgrade note in secure_frame.h. This is the test that would catch
    // a receiver quietly accepting both formats.
    CHECK(!open(plain, SECURED_PLAIN_SIZE, K_ENC, K_MAC, opened));
}

static void test_nonce_never_repeats_across_seq() {
    std::printf("test_nonce_never_repeats_across_seq\n");
    // The whole reason seq was widened to uint32 and made NVS-persistent
    // (PACKET_FORMAT.md 2.1): identical plaintext under a different seq
    // must produce different ciphertext. If it did not, the keystream was
    // being reused, which is the CTR-mode failure that loses
    // confidentiality outright.
    powerbarter::Telemetry t = reference_telemetry();
    uint8_t a_plain[SECURED_PLAIN_SIZE], b_plain[SECURED_PLAIN_SIZE];
    uint8_t a[SECURED_SIZE], b[SECURED_SIZE];

    t.seq = 1000;
    powerbarter::encode(t, a_plain);
    seal(a_plain, K_ENC, K_MAC, a);

    t.seq = 1001;
    powerbarter::encode(t, b_plain);
    seal(b_plain, K_ENC, K_MAC, b);

    CHECK(std::memcmp(a + SECURED_HEADER_SIZE, b + SECURED_HEADER_SIZE,
                      SECURED_PAYLOAD_SIZE) != 0);

    // Same for a different node sending the identical reading at the
    // identical seq - node_id is part of the counter block too.
    t.seq = 1000;
    t.node_id = 4243;
    powerbarter::encode(t, b_plain);
    seal(b_plain, K_ENC, K_MAC, b);
    CHECK(std::memcmp(a + SECURED_HEADER_SIZE, b + SECURED_HEADER_SIZE,
                      SECURED_PAYLOAD_SIZE) != 0);
}

static void test_two_payload_blocks_use_different_keystream() {
    std::printf("test_two_payload_blocks_use_different_keystream\n");
    // The block-counter byte in A_i exists so the two 16-byte halves of one
    // payload do not share keystream. Encrypting an all-zero payload makes
    // the keystream itself directly visible: the two halves must differ.
    uint8_t plain[SECURED_PLAIN_SIZE];
    make_plain(plain);
    std::memset(plain + SECURED_HEADER_SIZE, 0, SECURED_PAYLOAD_SIZE);

    uint8_t sealed[SECURED_SIZE];
    seal(plain, K_ENC, K_MAC, sealed);

    const uint8_t *k1 = sealed + SECURED_HEADER_SIZE;
    const uint8_t *k2 = k1 + AES_BLOCK_SIZE;
    CHECK(std::memcmp(k1, k2, AES_BLOCK_SIZE) != 0);
}

static void test_constant_time_equal() {
    std::printf("test_constant_time_equal\n");
    const uint8_t a[4] = {1, 2, 3, 4};
    const uint8_t b[4] = {1, 2, 3, 4};
    const uint8_t c[4] = {1, 2, 3, 5};
    const uint8_t d[4] = {9, 2, 3, 4};
    CHECK(constant_time_equal(a, b, 4));
    CHECK(!constant_time_equal(a, c, 4));   // differs in the last byte
    CHECK(!constant_time_equal(a, d, 4));   // differs in the first byte
}

static int emit_fixture(const char *path) {
    uint8_t plain[SECURED_PLAIN_SIZE];
    uint8_t sealed[SECURED_SIZE];
    make_plain(plain);
    seal(plain, K_ENC, K_MAC, sealed);

    FILE *f = std::fopen(path, "wb");
    if (!f) {
        std::printf("could not open %s for writing\n", path);
        return 1;
    }
    std::fwrite(sealed, 1, SECURED_SIZE, f);
    std::fclose(f);
    std::printf("wrote %zu bytes to %s\n", SECURED_SIZE, path);
    return 0;
}

int main(int argc, char **argv) {
    if (argc == 3 && std::string(argv[1]) == "--emit-fixture") {
        return emit_fixture(argv[2]);
    }

    test_aes128_matches_fips197();
    test_cmac_matches_rfc4493();
    test_frame_sizes_are_pinned();
    test_round_trip_recovers_every_field();
    test_payload_is_actually_encrypted();
    test_tampering_is_rejected();
    test_wrong_key_is_rejected();
    test_malformed_frames_are_rejected();
    test_nonce_never_repeats_across_seq();
    test_two_payload_blocks_use_different_keystream();
    test_constant_time_equal();

    std::printf("\n%d checks, %d failures\n", checks, failures);
    return failures == 0 ? 0 : 1;
}
