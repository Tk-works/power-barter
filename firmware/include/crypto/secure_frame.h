// Power Barter - secured frame (packet v3): AES-128-CTR + AES-CMAC.
//
// Implements the design in docs/SECURITY.md. That document is the
// authority; this header is one implementation of it (the gateway's Python
// side will be the other, verified against the same byte fixture the way
// the plaintext codec already is).
//
// Layering, deliberately: this operates on *byte buffers*, not on
// powerbarter::Telemetry. The plaintext codec (powerbarter_packet.h) knows
// nothing about crypto, and this module knows nothing about what the
// fields mean. The pipeline is:
//
//     encode() -> seal()  -> radio::send()
//     radio::receive() -> open() -> decode()
//
// A v3 sealed frame is exactly a v2 plaintext frame with bytes [8..40)
// encrypted in place, the version byte set to 3, and a 4-byte tag
// appended - which is why no re-layout was needed and the plaintext codec
// is untouched by this stage.
//
// DOWNGRADE WARNING: once a node transmits v3, its receiver must reject
// bare v2 frames outright. The MAC covers the version byte, so an attacker
// cannot flip 3 -> 2 without breaking it - but that protection is worth
// nothing if the receiver still accepts unauthenticated v2 frames at all.
// Accepting both formats concurrently would leave a trivial downgrade path
// where an attacker simply strips the tag and relabels the frame.

#ifndef CRYPTO_SECURE_FRAME_H
#define CRYPTO_SECURE_FRAME_H

#include <stdint.h>
#include <stddef.h>

#include "crypto/aes128.h"

namespace crypto {

static const uint8_t SECURED_VERSION = 3;

static const size_t SECURED_HEADER_SIZE  = 8;   // version, flags, node_id, seq
static const size_t SECURED_PAYLOAD_SIZE = 32;  // uptime_s .. temp_c, encrypted
static const size_t SECURED_MAC_SIZE     = 4;   // truncated AES-CMAC
static const size_t SECURED_PLAIN_SIZE   = SECURED_HEADER_SIZE + SECURED_PAYLOAD_SIZE;  // 40
static const size_t SECURED_SIZE         = SECURED_PLAIN_SIZE + SECURED_MAC_SIZE;       // 44

// Direction byte in the counter block. Downlink is reserved, not
// implemented - see SECURITY.md section 5 for why it is reserved now
// rather than added later.
static const uint8_t DIR_UPLINK   = 0x00;  // node -> gateway
static const uint8_t DIR_DOWNLINK = 0x01;  // reserved

// Seals a 40-byte plaintext frame into a 44-byte secured frame.
// `plain` must be a well-formed frame as produced by powerbarter::encode().
// `out` receives SECURED_SIZE bytes. The two must not overlap.
void seal(const uint8_t *plain,
          const uint8_t k_enc[AES128_KEY_SIZE],
          const uint8_t k_mac[AES128_KEY_SIZE],
          uint8_t *out);

// Verifies and opens a 44-byte secured frame, writing the 40-byte
// plaintext frame to `out` (with the version byte restored to the
// plaintext codec's expected value so powerbarter::decode() accepts it).
//
// Returns false - without writing anything useful to `out` - if the length
// is wrong, the version is not SECURED_VERSION, or the MAC does not
// verify. The MAC is checked BEFORE decryption: decrypting first would
// mean processing attacker-controlled ciphertext that has not been
// authenticated, which is the ordering mistake behind a long list of real
// protocol vulnerabilities.
bool open(const uint8_t *sealed, size_t len,
          const uint8_t k_enc[AES128_KEY_SIZE],
          const uint8_t k_mac[AES128_KEY_SIZE],
          uint8_t *out);

}  // namespace crypto

#endif  // CRYPTO_SECURE_FRAME_H
