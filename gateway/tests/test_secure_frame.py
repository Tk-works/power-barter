"""
Tests for gateway.secure_frame (Stage 8b.1: correctness; Stage 8b.2:
rejection properties).

Two things are proved by the first block below, and they are not the same
claim:

  test_fixture_from_cpp_encoder_opens_and_decodes_correctly - decrypts and
  verifies a byte-for-byte frame produced by the *firmware's* seal(), using
  an independent Python AES/CMAC implementation (pyca/cryptography, not a
  port of the firmware's hand-rolled crypto - see secure_frame.py's module
  docstring for why that independence is the entire point). This is the one
  test that cannot be faked by two self-consistent-but-wrong implementations
  agreeing with each other, the same property test_packet.py's fixture test
  has for the plaintext codec.

  test_seal_open_roundtrip - proves seal() and open_frame() are genuine
  inverses using only this module's own encode/decode. Useful, but on its
  own would pass even if both functions shared the same bug.

Regenerate the fixture after any wire-format or key change:
    g++ -std=c++17 -I firmware/include firmware/test/test_crypto/test_crypto.cpp \\
        firmware/src/crypto/*.cpp -o /tmp/tc
    /tmp/tc --emit-fixture gateway/tests/fixtures/secured_frame_v3.bin
"""

import os

import pytest

from gateway import packet
from gateway.secure_frame import (
    AES128_KEY_SIZE,
    SECURED_PLAIN_SIZE,
    SECURED_SIZE,
    SECURED_VERSION,
    ReplayWindow,
    open_frame,
    seal,
)

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "secured_frame_v3.bin")

# Must match K_ENC / K_MAC in firmware/test/test_crypto/test_crypto.cpp exactly.
K_ENC = bytes([
    0x2b, 0x7e, 0x15, 0x16, 0x28, 0xae, 0xd2, 0xa6,
    0xab, 0xf7, 0x15, 0x88, 0x09, 0xcf, 0x4f, 0x3c,
])
K_MAC = bytes([
    0x60, 0x3d, 0xeb, 0x10, 0x15, 0xca, 0x71, 0xbe,
    0x2b, 0x73, 0xae, 0xf0, 0x85, 0x7d, 0x77, 0x81,
])

# Must match reference_telemetry() in firmware/test/test_crypto/test_crypto.cpp
# exactly - this is the plaintext the committed fixture was sealed from.
EXPECTED = dict(
    version=2,
    flags=packet.FLAG_TIME_UNSYNCED,
    node_id=4242,
    seq=123456789,
    uptime_s=86399,
    v_bus_mv=12800,
    v_pv_mv=17500,
    i_pv_ca=45,
    i_batt_ca=-876,
    i_load_ca=25,
    e_pv_mwh=4123456789,
    e_batt_chg_mwh=123456,
    e_batt_dis_mwh=654321,
    e_load_mwh=999999999,
    soc_pct2=167,
    temp_c=-12,
)


def reference_telemetry() -> packet.Telemetry:
    return packet.Telemetry(**EXPECTED)


# --- the test that matters most -------------------------------------------

def test_fixture_from_cpp_encoder_opens_and_decodes_correctly():
    with open(FIXTURE, "rb") as f:
        sealed = f.read()

    assert len(sealed) == SECURED_SIZE

    plain = open_frame(sealed, K_ENC, K_MAC)
    assert plain is not None, "MAC verification failed against the firmware-produced fixture"
    assert len(plain) == SECURED_PLAIN_SIZE
    assert plain[0] == packet.PACKET_VERSION

    telemetry = packet.decode(plain)
    for field, expected in EXPECTED.items():
        assert getattr(telemetry, field) == expected, f"{field} mismatch after decrypt"


# --- self-consistency -------------------------------------------------------

def test_seal_open_roundtrip():
    original = reference_telemetry()
    plain = packet.encode(original)

    sealed = seal(plain, K_ENC, K_MAC)
    assert len(sealed) == SECURED_SIZE
    assert sealed[0] == SECURED_VERSION

    recovered_plain = open_frame(sealed, K_ENC, K_MAC)
    assert recovered_plain == plain, "open_frame(seal(x)) must be byte-identical to x"

    recovered = packet.decode(recovered_plain)
    assert recovered == original


def test_seal_sets_version_byte_to_3_but_open_restores_2():
    plain = packet.encode(reference_telemetry())
    sealed = seal(plain, K_ENC, K_MAC)
    assert sealed[0] == 3

    recovered = open_frame(sealed, K_ENC, K_MAC)
    assert recovered[0] == 2


def test_different_seq_produces_different_ciphertext():
    """The whole reason seq is part of the counter block (SECURITY.md
    section 5): identical plaintime under a different seq must not reuse a
    keystream. Same property firmware's test_nonce_never_repeats_across_seq
    proves on the C++ side."""
    t1 = packet.Telemetry(**{**EXPECTED, "seq": 1000})
    t2 = packet.Telemetry(**{**EXPECTED, "seq": 1001})

    sealed1 = seal(packet.encode(t1), K_ENC, K_MAC)
    sealed2 = seal(packet.encode(t2), K_ENC, K_MAC)

    assert sealed1[8:40] != sealed2[8:40]


def test_wrong_key_size_rejected():
    plain = packet.encode(reference_telemetry())
    short_key = bytes(AES128_KEY_SIZE - 1)
    with pytest.raises(ValueError):
        seal(plain, short_key, K_MAC)
    with pytest.raises(ValueError):
        seal(plain, K_ENC, short_key)


# --- rejection properties (Stage 8b.2) --------------------------------------
#
# Mirrors firmware/test/test_crypto/test_crypto.cpp lines 133-246 exactly,
# so both implementations reject identically rather than the Python side
# inventing a different sweep. One structural difference: the C++ batches
# the length checks and the downgrade check into one test_malformed_frames_
# is_rejected() function with several CHECKs; here they are two separate
# functions (test_malformed_length_rejected, test_bare_v2_frame_rejected_
# as_downgrade) so a regression in one shows up as a distinctly-named
# failure rather than a partial failure inside a batched C++-style function.

def test_frame_sizes_are_pinned():
    assert SECURED_PLAIN_SIZE == packet.PACKET_SIZE  # v2 frame is the plaintext input
    assert SECURED_PLAIN_SIZE == 40
    assert SECURED_SIZE == 44


def test_payload_is_actually_encrypted():
    """A seal() that forgot to call the CTR step would round-trip perfectly
    and pass every other test in this file - this is the one that would
    catch it, by checking the payload bytes actually changed."""
    plain = packet.encode(reference_telemetry())
    sealed = seal(plain, K_ENC, K_MAC)

    # Header stays readable (the receiver needs it before it can decrypt),
    # except the version byte, which becomes 3.
    assert sealed[0] == SECURED_VERSION
    assert sealed[1:8] == plain[1:8]

    # The payload must not survive in the clear.
    assert sealed[8:40] != plain[8:40]


def test_all_single_byte_tamper_positions_rejected():
    """Every single byte position in the frame must be covered by the MAC.
    Looping over all 44 rather than spot-checking one, because a MAC
    computed over the wrong range would still catch a flipped byte in the
    part it does cover - only checking every position proves the MAC
    covers the whole frame, header included."""
    plain = packet.encode(reference_telemetry())
    sealed = seal(plain, K_ENC, K_MAC)

    accepted = []
    for i in range(SECURED_SIZE):
        bad = bytearray(sealed)
        bad[i] ^= 0x01
        if open_frame(bytes(bad), K_ENC, K_MAC) is not None:
            accepted.append(i)

    assert accepted == [], f"tampered byte position(s) {accepted} were wrongly accepted"


def test_wrong_key_is_rejected():
    plain = packet.encode(reference_telemetry())
    sealed = seal(plain, K_ENC, K_MAC)

    # Wrong k_mac: verification must fail.
    wrong_mac = bytes([K_MAC[0] ^ 0xFF]) + K_MAC[1:]
    assert open_frame(sealed, K_ENC, wrong_mac) is None

    # Wrong k_enc must not be silently tolerated either - proved here by
    # showing it actually participates in sealing (a bug that ignored
    # k_enc would seal identically regardless of its value). The MAC check
    # above is what would actually catch a receiver using the wrong k_enc
    # in practice, since the MAC also fails if the ciphertext it covers
    # was produced under a different key.
    wrong_enc = bytes([K_ENC[0] ^ 0xFF]) + K_ENC[1:]
    sealed_other = seal(plain, wrong_enc, K_MAC)
    assert sealed != sealed_other


def test_malformed_length_rejected():
    plain = packet.encode(reference_telemetry())
    sealed = seal(plain, K_ENC, K_MAC)

    assert open_frame(sealed[:-1], K_ENC, K_MAC) is None   # SECURED_SIZE - 1
    assert open_frame(sealed + b"\x00", K_ENC, K_MAC) is None  # SECURED_SIZE + 1


def test_bare_v2_frame_rejected_as_downgrade():
    """A bare, unauthenticated v2 frame must be refused outright - see the
    downgrade note in secure_frame.py's module docstring / SECURITY.md
    section 4. This is the test that would catch a receiver silently
    accepting both formats, which would leave a trivial downgrade path
    where an attacker just strips the tag and relabels the frame."""
    plain = packet.encode(reference_telemetry())
    assert open_frame(plain, K_ENC, K_MAC) is None


# --- ReplayWindow (Stage 8b.3) ----------------------------------------------
#
# Note what these tests do NOT prove: that accept() is only ever called
# after MAC verification. ReplayWindow has no way to know that on its own
# (it knows nothing about crypto - see its class docstring), so that
# ordering guarantee is an end-to-end property of the ingest wiring, proved
# once this is wired in at Stage 8b.4, not here.

def test_first_frame_from_a_node_is_accepted():
    w = ReplayWindow()
    assert w.accept(node_id=1, seq=0) is True


def test_strictly_greater_seq_is_accepted():
    w = ReplayWindow()
    assert w.accept(1, 100) is True
    assert w.accept(1, 101) is True


def test_equal_seq_is_rejected():
    """The direct replay case: retransmitting the exact same frame."""
    w = ReplayWindow()
    assert w.accept(1, 100) is True
    assert w.accept(1, 100) is False


def test_lower_seq_is_rejected():
    """An old or reordered frame arriving after a newer one."""
    w = ReplayWindow()
    assert w.accept(1, 100) is True
    assert w.accept(1, 99) is False


def test_rejected_frame_does_not_corrupt_the_window():
    """A rejected replay attempt must leave the window exactly as it was,
    so a later legitimate frame is still checked against the real last-
    accepted value - not against whatever the attacker's frame carried.

    75 is the value that actually discriminates here: it is greater than
    the rejected attempt's seq (50) but still a genuine replay relative to
    the real last-accepted value (100). A version of accept() that wrongly
    updated the window on rejection (corrupting it down to 50) would let
    75 through, since 75 > 50 even though 75 <= 100. An earlier draft of
    this test used 101 for the third call, which is greater than both 100
    and a corrupted 50 - so it could never have caught this bug regardless
    of which way accept() actually behaved. Kept as a second assertion
    below precisely because it's a different, complementary check (a
    genuine advance still works) rather than a replacement for this one."""
    w = ReplayWindow()
    assert w.accept(1, 100) is True
    assert w.accept(1, 50) is False   # replay attempt, rejected
    assert w.accept(1, 75) is False   # still a replay relative to 100, not 50
    assert w.accept(1, 101) is True   # and a genuine advance still works


def test_nodes_are_tracked_independently():
    w = ReplayWindow()
    assert w.accept(node_id=1, seq=1000) is True
    # Node 2 has never been seen; its own first frame must be accepted
    # regardless of what node 1's seq happens to be.
    assert w.accept(node_id=2, seq=1) is True
    # And node 2's low seq must not have been affected by node 1's window.
    assert w.accept(node_id=1, seq=999) is False


def test_gap_in_seq_is_still_accepted():
    """Replay protection is strictly-greater, not exactly-plus-one - packet
    loss must not itself look like a replay. Same tolerance packet.py's
    seq_gap() already assumes elsewhere in the gateway."""
    w = ReplayWindow()
    assert w.accept(1, 5) is True
    assert w.accept(1, 100) is True  # 94 packets "missed", still a valid advance
