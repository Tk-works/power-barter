#include "crypto/secure_frame.h"

#include <string.h>

#include "crypto/cmac.h"
#include "powerbarter_packet.h"

namespace crypto {

namespace {

// Builds the 16-byte counter block A_i for payload block `index`
// (1-based), per SECURITY.md section 5.
//
// Note the memcpy: node_id (2 bytes) and seq (4 bytes) sit contiguously at
// header offset 2, little-endian, and land contiguously at A_i offset 5,
// little-endian. Copying wire bytes straight across means there is no
// endianness conversion here to get wrong - a deliberate consequence of
// how the header was laid out, not a coincidence worth relying on
// silently.
void build_counter_block(const uint8_t *header, uint8_t direction,
                         uint8_t index, uint8_t block[AES_BLOCK_SIZE]) {
    memset(block, 0, AES_BLOCK_SIZE);
    block[0] = 0x01;             // encryption block marker
    block[4] = direction;
    memcpy(block + 5, header + 2, 6);  // node_id (2) || seq (4)
    block[15] = index;
}

// XORs the CTR keystream over `payload` in place. CTR is symmetric, so
// this is both the encrypt and the decrypt path - there is deliberately
// no second function that could drift from this one.
void ctr_xor(uint8_t *payload, const uint8_t *header,
             const uint8_t k_enc[AES128_KEY_SIZE], uint8_t direction) {
    uint8_t rk[AES128_ROUND_KEYS_SIZE];
    aes128_key_expansion(k_enc, rk);

    const size_t blocks = SECURED_PAYLOAD_SIZE / AES_BLOCK_SIZE;  // exactly 2, no partial block
    for (size_t b = 0; b < blocks; b++) {
        uint8_t counter[AES_BLOCK_SIZE];
        uint8_t keystream[AES_BLOCK_SIZE];
        build_counter_block(header, direction, (uint8_t)(b + 1), counter);
        aes128_encrypt_block(rk, counter, keystream);

        uint8_t *chunk = payload + b * AES_BLOCK_SIZE;
        for (size_t i = 0; i < AES_BLOCK_SIZE; i++) {
            chunk[i] ^= keystream[i];
        }
    }
}

}  // namespace

void seal(const uint8_t *plain,
          const uint8_t k_enc[AES128_KEY_SIZE],
          const uint8_t k_mac[AES128_KEY_SIZE],
          uint8_t *out) {
    memcpy(out, plain, SECURED_PLAIN_SIZE);
    out[0] = SECURED_VERSION;

    // Encrypt first, then MAC over header || ciphertext (encrypt-then-MAC).
    ctr_xor(out + SECURED_HEADER_SIZE, out, k_enc, DIR_UPLINK);

    uint8_t tag[CMAC_TAG_SIZE];
    aes_cmac(k_mac, out, SECURED_PLAIN_SIZE, tag);
    memcpy(out + SECURED_PLAIN_SIZE, tag, SECURED_MAC_SIZE);
}

bool open(const uint8_t *sealed, size_t len,
          const uint8_t k_enc[AES128_KEY_SIZE],
          const uint8_t k_mac[AES128_KEY_SIZE],
          uint8_t *out) {
    if (len != SECURED_SIZE) {
        return false;
    }
    if (sealed[0] != SECURED_VERSION) {
        return false;  // includes refusing a bare v2 frame - see the header's downgrade note
    }

    uint8_t tag[CMAC_TAG_SIZE];
    aes_cmac(k_mac, sealed, SECURED_PLAIN_SIZE, tag);
    if (!constant_time_equal(tag, sealed + SECURED_PLAIN_SIZE, SECURED_MAC_SIZE)) {
        return false;
    }

    memcpy(out, sealed, SECURED_PLAIN_SIZE);
    ctr_xor(out + SECURED_HEADER_SIZE, sealed, k_enc, DIR_UPLINK);

    // Restore the plaintext codec's version so powerbarter::decode()
    // accepts the frame. The wire format and the decoded struct genuinely
    // are different formats; this is the one place that translates.
    out[0] = powerbarter::PACKET_VERSION;
    return true;
}

}  // namespace crypto
