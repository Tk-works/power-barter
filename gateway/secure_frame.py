"""
Gateway-side mirror of the firmware's secured frame construction (packet v3):
AES-128-CTR encryption + AES-CMAC authentication (subsystem 4.8, Stage 8b).

Implements the same design as firmware/include/crypto/secure_frame.h and
docs/SECURITY.md sections 4-7. That document is the authority; this module
and the firmware header are two implementations of it, kept honest by
gateway/tests/fixtures/secured_frame_v3.bin - a frame produced by the
firmware's seal() and committed to the repo - the same cross-implementation
discipline gateway/packet.py already applies via packet_v2.bin.

Deliberately NOT a Python port of the firmware's hand-rolled AES/CMAC
(firmware/src/crypto/aes128.cpp, cmac.cpp). Two implementations only prove
something if they are independent: a translation of the C++ would inherit
any bug already in the C++ (a wrong S-box entry, an off-by-one in the key
schedule), and the fixture check below would then pass while both sides were
confidently wrong together. Using pyca/cryptography - an audited, widely
used library - as the Python side means the fixture check is a genuine
cross-check against an independent implementation, not a comparison of a
thing against a copy of itself.

Layering matches secure_frame.h: this operates on byte buffers, not on
gateway.packet.Telemetry. The plaintext codec knows nothing about crypto,
and this module knows nothing about what the fields mean - encode()/decode()
are the only place that translates between the two.
"""

from __future__ import annotations

import hmac as _hmac
import struct
from typing import Optional

from cryptography.hazmat.primitives import cmac as _cmac_mod
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from gateway import packet

SECURED_VERSION = 3

SECURED_HEADER_SIZE = 8    # version, flags, node_id, seq
SECURED_PAYLOAD_SIZE = 32  # uptime_s .. temp_c, encrypted
SECURED_MAC_SIZE = 4       # truncated AES-CMAC
SECURED_PLAIN_SIZE = SECURED_HEADER_SIZE + SECURED_PAYLOAD_SIZE  # 40
SECURED_SIZE = SECURED_PLAIN_SIZE + SECURED_MAC_SIZE             # 44

AES_BLOCK_SIZE = 16
AES128_KEY_SIZE = 16

# Direction byte in the counter block. Downlink is reserved, not
# implemented - see SECURITY.md section 5 for why it is reserved now rather
# than added later.
DIR_UPLINK = 0x00
DIR_DOWNLINK = 0x01


def peek_node_id(raw: bytes) -> int:
    """
    Reads node_id directly from a frame's header - works identically for a
    plain v2 frame or a sealed v3 frame, since a v3 frame IS a v2 frame with
    the payload encrypted in place and a tag appended, not a different
    layout (SECURITY.md section 4): node_id sits at the same header offset
    2, 2 bytes little-endian, in both.

    This is what lets the ingest path (Stage 8b.4) decide which node's key
    to reach for BEFORE anything has been verified - no decrypt, no MAC
    check, just reading a header field that was never encrypted in the
    first place. Caller must ensure len(raw) >= 4.
    """
    return struct.unpack_from("<H", raw, 2)[0]


def _require_key(key: bytes, name: str) -> None:
    if len(key) != AES128_KEY_SIZE:
        raise ValueError(f"{name} must be {AES128_KEY_SIZE} bytes, got {len(key)}")


def _aes_encrypt_block(key: bytes, block: bytes) -> bytes:
    """
    Encrypts exactly one 16-byte block under AES-128 - the raw block cipher,
    matching crypto::aes128_encrypt_block() in the firmware.

    Uses pyca/cryptography's AES-ECB mode as the mechanism for invoking the
    raw block cipher, NOT as a general-purpose encryption mode. ECB's
    well-known weakness is that identical plaintext blocks encrypt to
    identical ciphertext blocks when used to encrypt *data* directly. That
    does not apply here: this function only ever encrypts one CTR counter
    block at a time, and the counter block is unique per (node_id, seq,
    block index) by construction (see _build_counter_block) - so there are
    never two identical inputs to hide a pattern in the first place. This is
    CTR mode built on top of ECB-as-block-primitive, not ECB-mode
    encryption.
    """
    encryptor = Cipher(algorithms.AES(key), modes.ECB()).encryptor()
    return encryptor.update(block) + encryptor.finalize()


def _build_counter_block(header: bytes, direction: int, index: int) -> bytes:
    """
    Builds the 16-byte counter block A_i for payload block `index`
    (1-based), per SECURITY.md section 5. Mirrors build_counter_block() in
    firmware/src/crypto/secure_frame.cpp byte-for-byte.

    node_id (2 bytes) and seq (4 bytes) sit contiguously at header offset 2,
    little-endian, and land contiguously at block offset 5, little-endian -
    copied straight across, so there is no endianness conversion here to
    get wrong, matching the firmware comment this mirrors.
    """
    block = bytearray(16)
    block[0] = 0x01  # encryption block marker
    block[4] = direction
    block[5:11] = header[2:8]  # node_id (2) || seq (4)
    block[15] = index
    return bytes(block)


def _ctr_xor(payload: bytes, header: bytes, k_enc: bytes, direction: int) -> bytes:
    """
    XORs the CTR keystream over `payload`. CTR is symmetric, so this is both
    the encrypt and the decrypt path - mirrors ctr_xor() in secure_frame.cpp,
    including the "no second function to drift from this one" reasoning.
    """
    out = bytearray(payload)
    blocks = SECURED_PAYLOAD_SIZE // AES_BLOCK_SIZE  # exactly 2, no partial block
    for b in range(blocks):
        counter = _build_counter_block(header, direction, b + 1)
        keystream = _aes_encrypt_block(k_enc, counter)
        start = b * AES_BLOCK_SIZE
        for i in range(AES_BLOCK_SIZE):
            out[start + i] ^= keystream[i]
    return bytes(out)


def _cmac(key: bytes, msg: bytes) -> bytes:
    """Full 16-byte AES-CMAC (RFC 4493). Truncation to SECURED_MAC_SIZE is
    the caller's decision, kept out of here - mirrors aes_cmac()'s own
    separation of concerns in cmac.h, so this stays a faithful RFC 4493
    implementation rather than a protocol-specific variant."""
    c = _cmac_mod.CMAC(algorithms.AES(key))
    c.update(msg)
    return c.finalize()


def seal(plain: bytes, k_enc: bytes, k_mac: bytes) -> bytes:
    """
    Seals a 40-byte plaintext frame into a 44-byte secured frame. Mirrors
    crypto::seal() in secure_frame.cpp: encrypt first, then MAC over
    header || ciphertext (encrypt-then-MAC).
    """
    _require_key(k_enc, "k_enc")
    _require_key(k_mac, "k_mac")
    if len(plain) != SECURED_PLAIN_SIZE:
        raise ValueError(f"expected {SECURED_PLAIN_SIZE}-byte plaintext, got {len(plain)}")

    out = bytearray(plain)
    out[0] = SECURED_VERSION

    header = bytes(out[:SECURED_HEADER_SIZE])
    out[SECURED_HEADER_SIZE:] = _ctr_xor(bytes(out[SECURED_HEADER_SIZE:]),
                                          header, k_enc, DIR_UPLINK)

    tag = _cmac(k_mac, bytes(out))[:SECURED_MAC_SIZE]
    return bytes(out) + tag


def open_frame(sealed: bytes, k_enc: bytes, k_mac: bytes) -> Optional[bytes]:
    """
    Verifies and opens a 44-byte secured frame, returning the 40-byte
    plaintext frame (with the version byte restored to the plaintext
    codec's expected value so packet.decode() accepts it) - or None if the
    length is wrong, the version is not SECURED_VERSION, or the MAC does
    not verify.

    The MAC is checked BEFORE decryption, mirroring crypto::open()'s own
    comment: decrypting first would mean processing attacker-controlled
    ciphertext that has not yet been authenticated, which is the ordering
    mistake behind a long list of real protocol vulnerabilities.

    Returns None rather than raising on a bad frame - a malformed or
    tampered frame arriving over the network is an expected occurrence to
    be handled, not an exceptional program state.
    """
    _require_key(k_enc, "k_enc")
    _require_key(k_mac, "k_mac")

    if len(sealed) != SECURED_SIZE:
        return None
    if sealed[0] != SECURED_VERSION:
        return None  # includes refusing a bare v2 frame - see SECURITY.md's downgrade note

    tag = _cmac(k_mac, sealed[:SECURED_PLAIN_SIZE])[:SECURED_MAC_SIZE]
    # hmac.compare_digest, not ==: constant-time, for the same reason
    # crypto::constant_time_equal() exists on the firmware side. A
    # short-circuiting comparison is a timing side channel an attacker can
    # use to forge a tag one byte at a time rather than needing all of it
    # at once.
    if not _hmac.compare_digest(tag, sealed[SECURED_PLAIN_SIZE:]):
        return None

    header = sealed[:SECURED_HEADER_SIZE]
    plaintext_payload = _ctr_xor(sealed[SECURED_HEADER_SIZE:SECURED_PLAIN_SIZE],
                                  header, k_enc, DIR_UPLINK)

    out = bytearray(header + plaintext_payload)
    out[0] = packet.PACKET_VERSION  # restore for packet.decode()
    return bytes(out)


class ReplayWindow:
    """
    Replay protection (SECURITY.md section 7, Stage 8b.3): tracks the
    last-accepted seq per node_id and rejects any frame whose seq is not
    strictly greater than the last accepted value for that node. Cheap and
    stateless beyond one integer per known node, and needs nothing extra
    from the MAC construction - the MAC already authenticates seq itself,
    so a replayed frame's seq cannot be tampered with to slip past this.

    A single atomic accept() method, deliberately not split into separate
    check() and update() methods. seq sits in the frame's plaintext header,
    so it is readable - and therefore attacker-controlled - BEFORE MAC
    verification. If the window were updated on an unverified frame, a
    single forged frame carrying seq=0xFFFFFFFF would poison a node's
    window permanently, and every legitimate frame that node sends
    afterwards would be rejected as a replay - a denial-of-service that
    needs no key at all. Two separate methods would let a caller check a
    frame correctly and then forget to update, or update on a frame it
    never actually checked; both are exactly the bug this class exists to
    rule out, so there is only one method that does both.

    This class has no way to enforce the ordering itself - it knows nothing
    about crypto, matching the layering the rest of this module uses.
    accept() MUST only be called with a frame whose MAC has already
    verified (i.e. secure_frame.open_frame() returned non-None for it).
    That ordering is enforced at the call site in the ingest path
    (Stage 8b.4), not here.
    """

    def __init__(self) -> None:
        self._last_seq: dict = {}

    def accept(self, node_id: int, seq: int) -> bool:
        """
        Returns True and records `seq` as the new last-accepted value for
        `node_id` if `seq` is strictly greater than the last accepted value
        for that node, or if this is the first frame ever seen from it.
        Returns False, and leaves state unchanged, otherwise - so a
        rejected replay attempt can never corrupt the window a later,
        legitimate frame is checked against.
        """
        last = self._last_seq.get(node_id)
        if last is not None and seq <= last:
            return False
        self._last_seq[node_id] = seq
        return True
