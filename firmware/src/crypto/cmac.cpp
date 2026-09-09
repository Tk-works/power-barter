#include "crypto/cmac.h"

#include <string.h>

namespace crypto {

namespace {

// One-bit left shift of a 16-byte big-endian value, with the AES-CMAC
// reduction constant applied if the shifted-out bit was set (RFC 4493 2.3).
void shift_left_and_reduce(const uint8_t in[16], uint8_t out[16]) {
    uint8_t overflow = (uint8_t)(in[0] & 0x80);
    for (size_t i = 0; i < 15; i++) {
        out[i] = (uint8_t)((in[i] << 1) | (in[i + 1] >> 7));
    }
    out[15] = (uint8_t)(in[15] << 1);
    if (overflow) {
        out[15] ^= 0x87;  // Rb for the 128-bit block size
    }
}

}  // namespace

void aes_cmac(const uint8_t key[AES128_KEY_SIZE],
              const uint8_t *msg, size_t len,
              uint8_t tag[CMAC_TAG_SIZE]) {
    uint8_t rk[AES128_ROUND_KEYS_SIZE];
    aes128_key_expansion(key, rk);

    // Subkey generation (RFC 4493 2.3): L = AES(K, 0^128), K1 = L<<1,
    // K2 = K1<<1, each with conditional reduction.
    uint8_t zero[AES_BLOCK_SIZE];
    memset(zero, 0, sizeof(zero));

    uint8_t l[AES_BLOCK_SIZE];
    aes128_encrypt_block(rk, zero, l);

    uint8_t k1[AES_BLOCK_SIZE];
    uint8_t k2[AES_BLOCK_SIZE];
    shift_left_and_reduce(l, k1);
    shift_left_and_reduce(k1, k2);

    // A message that is a positive multiple of the block size uses K1 on
    // its (complete) final block; anything else - including an empty
    // message - is 0x80-padded and uses K2.
    const bool last_block_complete = (len > 0) && (len % AES_BLOCK_SIZE == 0);
    const size_t n_blocks = last_block_complete
                                ? (len / AES_BLOCK_SIZE)
                                : (len / AES_BLOCK_SIZE) + 1;

    uint8_t last[AES_BLOCK_SIZE];
    const size_t last_start = (n_blocks - 1) * AES_BLOCK_SIZE;

    if (last_block_complete) {
        memcpy(last, msg + last_start, AES_BLOCK_SIZE);
        for (size_t i = 0; i < AES_BLOCK_SIZE; i++) {
            last[i] ^= k1[i];
        }
    } else {
        const size_t remaining = len - last_start;
        memset(last, 0, AES_BLOCK_SIZE);
        if (remaining > 0) {
            memcpy(last, msg + last_start, remaining);
        }
        last[remaining] = 0x80;
        for (size_t i = 0; i < AES_BLOCK_SIZE; i++) {
            last[i] ^= k2[i];
        }
    }

    // CBC-MAC chain with a zero IV over every block but the last, then the
    // prepared final block.
    uint8_t x[AES_BLOCK_SIZE];
    memset(x, 0, sizeof(x));

    for (size_t b = 0; b + 1 < n_blocks; b++) {
        const uint8_t *block = msg + b * AES_BLOCK_SIZE;
        for (size_t i = 0; i < AES_BLOCK_SIZE; i++) {
            x[i] ^= block[i];
        }
        aes128_encrypt_block(rk, x, x);
    }

    for (size_t i = 0; i < AES_BLOCK_SIZE; i++) {
        x[i] ^= last[i];
    }
    aes128_encrypt_block(rk, x, tag);
}

bool constant_time_equal(const uint8_t *a, const uint8_t *b, size_t len) {
    uint8_t diff = 0;
    for (size_t i = 0; i < len; i++) {
        diff = (uint8_t)(diff | (uint8_t)(a[i] ^ b[i]));
    }
    return diff == 0;
}

}  // namespace crypto
