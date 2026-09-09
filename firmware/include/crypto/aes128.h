// Power Barter - AES-128 block cipher (encryption direction only).
//
// Deliberately dependency-free: no Arduino, no ESP-IDF, no mbedtls. Same
// reasoning as powerbarter_packet.h - this compiles and is tested on the
// host with g++, so the code verified in `pio test -e native` is byte-for-
// byte the code that runs on the ESP32, with no second implementation to
// diverge from it.
//
// Why not mbedtls (which ESP-IDF bundles, with ESP32-S3 hardware AES
// acceleration)? Performance is the only argument for it, and it does not
// apply at this scale: the secure frame needs 2 AES blocks for CTR plus 3
// for CMAC - about 5 block operations per packet, once per transmission
// interval. Software AES on a 240 MHz Xtensa is microseconds. Hardware
// acceleration matters for TLS at megabytes/second, not five blocks a
// minute. Trading that non-benefit for a single host-testable
// implementation is the right side of the trade here (see SECURITY.md).
//
// Encryption direction only, deliberately: CTR mode uses the forward
// cipher for both encrypting and decrypting, and CMAC only ever encrypts.
// The inverse cipher is dead code for this protocol, so it is not written -
// less code to get wrong, and less flash.
//
// Standard reference: FIPS-197. The known-answer test in
// test/test_crypto/ pins this against the specification's own vector.

#ifndef CRYPTO_AES128_H
#define CRYPTO_AES128_H

#include <stdint.h>
#include <stddef.h>

namespace crypto {

static const size_t AES_BLOCK_SIZE = 16;
static const size_t AES128_KEY_SIZE = 16;
static const size_t AES128_ROUND_KEYS_SIZE = 176;  // 11 rounds x 16 bytes

// Expands a 128-bit key into the 11 round keys used by encrypt_block().
// Callers that encrypt more than one block with the same key should expand
// once and reuse, rather than paying key expansion per block.
void aes128_key_expansion(const uint8_t key[AES128_KEY_SIZE],
                          uint8_t round_keys[AES128_ROUND_KEYS_SIZE]);

// Encrypts exactly one 16-byte block. `in` and `out` may alias.
void aes128_encrypt_block(const uint8_t round_keys[AES128_ROUND_KEYS_SIZE],
                          const uint8_t in[AES_BLOCK_SIZE],
                          uint8_t out[AES_BLOCK_SIZE]);

}  // namespace crypto

#endif  // CRYPTO_AES128_H
