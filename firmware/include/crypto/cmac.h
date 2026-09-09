// Power Barter - AES-CMAC (RFC 4493).
//
// The same MAC primitive LoRaWAN builds its MIC on, which is part of why
// it was chosen here (SECURITY.md section 1): it is an IETF-standardised
// construction with published test vectors, not something bespoke.
//
// CMAC is used rather than plain CBC-MAC specifically because CBC-MAC is
// only secure for fixed-length messages - CMAC's subkey/padding scheme is
// what makes it safe across variable-length inputs, which is also why this
// protocol needs no explicit length field in the MAC input (SECURITY.md
// section 6).
//
// Dependency-free like aes128.h, so it is testable on the host against the
// RFC's own vectors.

#ifndef CRYPTO_CMAC_H
#define CRYPTO_CMAC_H

#include <stdint.h>
#include <stddef.h>

#include "crypto/aes128.h"

namespace crypto {

static const size_t CMAC_TAG_SIZE = 16;

// Computes the full 16-byte AES-CMAC of `msg` under `key`. Truncation (to
// 4 bytes, for this protocol) is the caller's decision, kept out of here so
// this stays a faithful RFC 4493 implementation rather than a
// protocol-specific variant.
//
// `len` may be zero; RFC 4493 defines that case and it is covered by the
// host tests.
void aes_cmac(const uint8_t key[AES128_KEY_SIZE],
              const uint8_t *msg, size_t len,
              uint8_t tag[CMAC_TAG_SIZE]);

// Constant-time comparison, for verifying a received tag. Deliberately not
// memcmp: memcmp may return as soon as it finds a difference, and that
// early exit is a timing side channel an attacker can use to forge a tag
// byte at a time rather than all at once.
bool constant_time_equal(const uint8_t *a, const uint8_t *b, size_t len);

}  // namespace crypto

#endif  // CRYPTO_CMAC_H
