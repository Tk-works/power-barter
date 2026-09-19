"""
Tests for the v3 secured-frame path wired into IngestService (Stage 8b.4).

test_ingest.py already covers the plaintext v2 path; everything here is
about the boundary the crypto stages (8b.1-8b.3) were built for: proving
that boundary actually holds once secure_frame, ReplayWindow and
gateway.keys are wired together at the one place a real gateway will POST
through, not just that each piece is individually correct.

The two tests that matter most:

  test_invalid_mac_cannot_poison_replay_window - the actual end-to-end proof
  of the ordering ReplayWindow's own docstring described but could not
  enforce by itself: an unauthenticated forged frame must not corrupt the
  replay state a later, legitimate frame is checked against.

  test_unknown_node_id_is_rejected_without_state_corruption - proves that
  peek_node_id() being read before authentication (necessarily - the key
  lookup needs it) does not let an unauthenticated node_id leave any trace:
  no PacketDecoder, no database row, no replay-window entry.
"""

import asyncio
import os

import pytest

from backend.app.ingest.service import IngestService
from backend.app.models import db
from backend.tests.conftest import make_frame
from gateway import secure_frame
from gateway.keys import KeyStore, NodeKeys
from gateway.packet import PacketError

# Arbitrary test keys, distinct from each other (key separation) and from
# gateway/tests/test_secure_frame.py's own keys - deliberately different,
# so a bug that hardcoded one specific key pair somewhere would not be
# masked by every test file happening to use the same values.
K_ENC = bytes(range(16))
K_MAC = bytes(range(16, 32))

FIXTURE = os.path.join(os.path.dirname(secure_frame.__file__),
                        "tests", "fixtures", "secured_frame_v3.bin")

# Must match K_ENC / K_MAC in firmware/test/test_crypto/test_crypto.cpp -
# the keys the committed fixture was actually sealed under, unrelated to
# this file's own K_ENC/K_MAC above.
FIXTURE_NODE_ID = 4242
FIXTURE_K_ENC = bytes([
    0x2b, 0x7e, 0x15, 0x16, 0x28, 0xae, 0xd2, 0xa6,
    0xab, 0xf7, 0x15, 0x88, 0x09, 0xcf, 0x4f, 0x3c,
])
FIXTURE_K_MAC = bytes([
    0x60, 0x3d, 0xeb, 0x10, 0x15, 0xca, 0x71, 0xbe,
    0x2b, 0x73, 0xae, 0xf0, 0x85, 0x7d, 0x77, 0x81,
])


def new_service(keys=None):
    conn = db.get_connection(":memory:")
    db.init_db(conn)
    return IngestService(conn, keys=keys), conn


def make_secure_frame(k_enc=K_ENC, k_mac=K_MAC, **kwargs) -> bytes:
    return secure_frame.seal(make_frame(**kwargs), k_enc, k_mac)


# --- end-to-end correctness -------------------------------------------------

def test_v3_fixture_frame_ingests_correctly():
    """The same committed fixture gateway/tests/test_secure_frame.py
    verifies in isolation, now proven through the real ingest path."""
    keys = KeyStore({FIXTURE_NODE_ID: NodeKeys(FIXTURE_K_ENC, FIXTURE_K_MAC)})
    svc, conn = new_service(keys=keys)

    with open(FIXTURE, "rb") as f:
        sealed = f.read()

    row = asyncio.run(svc.ingest_frame(sealed, source=db.SOURCE_REAL))
    assert row["node_id"] == FIXTURE_NODE_ID
    assert row["seq"] == 123456789


def test_v2_synthetic_frame_still_ingests_unchanged():
    """Regression: replay/synthetic traffic needs no keys at all and must
    be completely unaffected by any of this - request-time failure means
    only v3 traffic is gated on key configuration."""
    svc, conn = new_service(keys=None)
    row = asyncio.run(svc.ingest_frame(make_frame(node_id=1, seq=0)))
    assert row["node_id"] == 1


# --- request-time failure, not startup failure ------------------------------

def test_v3_frame_rejected_when_no_keys_configured():
    svc, conn = new_service(keys=None)
    sealed = make_secure_frame(node_id=1, seq=0)

    with pytest.raises(PacketError, match="no key store"):
        asyncio.run(svc.ingest_frame(sealed, source=db.SOURCE_REAL))

    # And the same service instance keeps serving v2 traffic normally -
    # this is the whole point of request-time over startup-time failure.
    row = asyncio.run(svc.ingest_frame(make_frame(node_id=1, seq=0)))
    assert row["node_id"] == 1


def test_unknown_node_id_is_rejected_without_state_corruption():
    keys = KeyStore({1: NodeKeys(K_ENC, K_MAC)})  # node 999 is NOT configured
    svc, conn = new_service(keys=keys)

    sealed = make_secure_frame(node_id=999, seq=0)
    with pytest.raises(PacketError, match="no keys configured"):
        asyncio.run(svc.ingest_frame(sealed, source=db.SOURCE_REAL))

    # No trace of node 999 anywhere: no lazily-created decoder (stats() only
    # reports nodes that have one), no DB row.
    assert 999 not in svc.stats()
    assert db.list_nodes(conn) == []


# --- authentication -----------------------------------------------------

def test_tampered_v3_frame_is_rejected():
    keys = KeyStore({1: NodeKeys(K_ENC, K_MAC)})
    svc, conn = new_service(keys=keys)

    sealed = bytearray(make_secure_frame(node_id=1, seq=0))
    sealed[20] ^= 0x01  # flip one payload byte
    with pytest.raises(PacketError, match="failed verification"):
        asyncio.run(svc.ingest_frame(bytes(sealed), source=db.SOURCE_REAL))


def test_replayed_seq_is_rejected():
    keys = KeyStore({1: NodeKeys(K_ENC, K_MAC)})
    svc, conn = new_service(keys=keys)

    sealed = make_secure_frame(node_id=1, seq=50)
    asyncio.run(svc.ingest_frame(sealed, source=db.SOURCE_REAL))  # accepted

    replayed = make_secure_frame(node_id=1, seq=50)  # same seq again
    with pytest.raises(PacketError, match="replayed"):
        asyncio.run(svc.ingest_frame(replayed, source=db.SOURCE_REAL))


# --- the property this whole stage exists to prove --------------------------

def test_invalid_mac_cannot_poison_replay_window():
    """
    A forged frame carrying an enormous seq but a broken MAC must be
    rejected WITHOUT updating the replay window - otherwise every
    legitimate frame that node sends afterwards would be rejected as a
    replay, a denial-of-service an attacker could trigger without ever
    knowing the real key. This is the actual causal chain proven end to
    end: bad MAC -> no replay-state mutation -> the next legitimate frame,
    at an ordinary seq, is still accepted.
    """
    keys = KeyStore({7: NodeKeys(K_ENC, K_MAC)})
    svc, conn = new_service(keys=keys)

    forged = bytearray(make_secure_frame(node_id=7, seq=0xFFFFFFFF))
    forged[-1] ^= 0xFF  # corrupt the tag - MAC verification fails
    with pytest.raises(PacketError, match="failed verification"):
        asyncio.run(svc.ingest_frame(bytes(forged), source=db.SOURCE_REAL))

    # If the forged seq had been recorded, this would now be rejected as
    # "replayed or out-of-order" (101 <= 0xFFFFFFFF). It must succeed.
    legitimate = make_secure_frame(node_id=7, seq=101)
    row = asyncio.run(svc.ingest_frame(legitimate, source=db.SOURCE_REAL))
    assert row["node_id"] == 7
    assert row["seq"] == 101
