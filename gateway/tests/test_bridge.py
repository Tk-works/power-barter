"""
Tests for gateway.bridge (Stage 9.1).

The one that matters most is test_fixture_travels_end_to_end_into_the_real
_ingest_path: it feeds the committed firmware-produced fixture through the
bridge's parser and into a real IngestService, proving the entire host-side
chain works before any radio is involved. Everything the bench session
fails on afterwards is then attributable to firmware or RF, not to this.

Everything here runs without a serial port or a network - Bridge takes its
transport as a constructor argument for exactly that reason, and the
pyserial/requests imports in bridge.py are deliberately function-local so
neither is needed to run this suite.
"""

import asyncio
import os

import pytest

from backend.app.ingest.service import IngestService
from backend.app.models import db
from gateway import secure_frame
from gateway.bridge import (
    Bridge,
    BridgeParseError,
    PostResult,
    RelayedFrame,
    parse_line,
)
from gateway.keys import KeyStore, NodeKeys

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "secured_frame_v3.bin")

# The keys the committed fixture was sealed under - must match K_ENC/K_MAC
# in firmware/test/test_crypto/test_crypto.cpp.
FIXTURE_NODE_ID = 4242
FIXTURE_K_ENC = bytes([
    0x2b, 0x7e, 0x15, 0x16, 0x28, 0xae, 0xd2, 0xa6,
    0xab, 0xf7, 0x15, 0x88, 0x09, 0xcf, 0x4f, 0x3c,
])
FIXTURE_K_MAC = bytes([
    0x60, 0x3d, 0xeb, 0x10, 0x15, 0xca, 0x71, 0xbe,
    0x2b, 0x73, 0xae, 0xf0, 0x85, 0x7d, 0x77, 0x81,
])


def fixture_bytes() -> bytes:
    with open(FIXTURE, "rb") as f:
        return f.read()


def frame_line(raw: bytes, rssi="-62.5", snr="9.2") -> str:
    parts = ["PBF", raw.hex()]
    if rssi is not None:
        parts.append(rssi)
    if snr is not None:
        parts.append(snr)
    return " ".join(parts) + "\n"


class RecordingPoster:
    """Stands in for the HTTP transport. Records what it was asked to send
    and returns a scripted result."""

    def __init__(self, result=None, raises=None):
        self.sent = []
        self._result = result or PostResult(True, 200, "accepted")
        self._raises = raises

    def __call__(self, raw: bytes) -> PostResult:
        self.sent.append(raw)
        if self._raises is not None:
            raise self._raises
        return self._result


# --- parsing ---------------------------------------------------------------

def test_parses_a_well_formed_frame_line():
    raw = bytes([0x03, 0x00, 0x07, 0x00])
    parsed = parse_line(frame_line(raw))
    assert parsed == RelayedFrame(raw=raw, rssi=-62.5, snr=9.2)


def test_non_frame_lines_are_ignored_silently():
    """The RX node's banner and log output share this serial port. These
    are not errors - returning None rather than raising is what keeps them
    out of the error count.

    These strings are sampled from what the relay firmware actually prints
    (firmware/src/main.cpp, NODE_ROLE_RX), not invented. They were updated
    at Stage 9.4: the old sample was "RX  40 bytes, decode FAILED
    (expected 40)", which the firmware stopped emitting when the RX role
    stopped decoding - leaving the test guarding against a string nothing
    produced."""
    for line in [
        "",
        "\n",
        "========================================",
        "Power Barter - sensing node",
        "Stage 9: LoRa relay node (no keys, no decode)",
        "Radio init OK. Listening...",
        "Role       : relay - forwards opaque bytes, decides nothing",
        "Buffer     : 255 bytes (radio maximum, not frame size)",
        # The banner line that documents the frame format mentions PBF but
        # does not begin with it. Included deliberately: prefix matching is
        # on the first whitespace-separated token, not a substring search,
        # and this line is the closest thing the firmware prints to a trap
        # for getting that wrong.
        "Emitting   : PBF <hex> <rssi> <snr>  (see gateway/bridge.py)",
        "RX  44 bytes  rssi=-61.5dBm snr=9.8dB  heap=20204 (+0 from boot)  reset=power-on",
    ]:
        assert parse_line(line) is None, f"should have been ignored: {line!r}"


def test_frame_line_with_bad_hex_raises_rather_than_being_ignored():
    """Distinct from a non-frame line: this one claimed to be a frame, so
    silently dropping it would hide a real problem."""
    with pytest.raises(BridgeParseError, match="not valid hex"):
        parse_line("PBF nothexatall\n")

    with pytest.raises(BridgeParseError, match="not valid hex"):
        parse_line("PBF 03000\n")  # odd number of hex digits


def test_frame_line_with_no_payload_raises():
    with pytest.raises(BridgeParseError, match="no payload"):
        parse_line("PBF\n")


def test_radio_metrics_are_optional():
    raw = bytes([0x03, 0x00])
    assert parse_line("PBF 0300\n") == RelayedFrame(raw=raw, rssi=None, snr=None)
    assert parse_line("PBF 0300 -70.0\n") == RelayedFrame(raw=raw, rssi=-70.0, snr=None)


def test_extra_trailing_fields_are_ignored():
    """Forward compatibility: the firmware can add a field without this
    parser needing to change."""
    parsed = parse_line("PBF 0300 -62.5 9.2 1234 something_new\n")
    assert parsed.raw == bytes([0x03, 0x00])
    assert parsed.rssi == -62.5
    assert parsed.snr == 9.2


def test_malformed_radio_metric_does_not_discard_the_frame():
    """The frame bytes are the payload; RSSI is a diagnostic. A garbled
    metric is recorded as missing rather than costing a good frame."""
    parsed = parse_line("PBF 0300 notanumber\n")
    assert parsed.raw == bytes([0x03, 0x00])
    assert parsed.rssi is None


# --- bridge behaviour ------------------------------------------------------

def test_forwards_frame_bytes_unmodified():
    """The bridge is transport. What the radio heard is what the backend
    must see - no normalisation, no validation, no re-framing."""
    poster = RecordingPoster()
    bridge = Bridge(post_frame=poster, log=lambda _: None)
    raw = fixture_bytes()

    bridge.run([frame_line(raw)])

    assert poster.sent == [raw]
    assert bridge.accepted == 1


def test_bridge_does_not_validate_frames_locally():
    """A frame the backend would reject must still be forwarded - deciding
    is the backend's job, and duplicating that check here would create a
    second implementation free to drift. A 3-byte frame is nonsense, and
    the bridge should still send it."""
    poster = RecordingPoster(result=PostResult(False, 422, "malformed frame"))
    bridge = Bridge(post_frame=poster, log=lambda _: None)

    bridge.run([frame_line(b"\x03\x00\x07")])

    assert poster.sent == [b"\x03\x00\x07"]
    assert bridge.rejected == 1


def test_rejection_is_reported_not_swallowed():
    """This output is the Stage 9.5 demo artifact - a rejected replay or
    tampered frame has to be visible."""
    logged = []
    poster = RecordingPoster(
        result=PostResult(False, 422, "replayed or out-of-order seq from node_id 7"))
    bridge = Bridge(post_frame=poster, log=logged.append)

    bridge.run([frame_line(fixture_bytes())])

    assert bridge.rejected == 1
    assert any("REJECT" in line and "replayed" in line for line in logged)


def test_malformed_line_is_logged_and_does_not_stop_the_run():
    """One noisy line must not end a bench session."""
    logged = []
    poster = RecordingPoster()
    bridge = Bridge(post_frame=poster, log=logged.append)

    bridge.run([
        "PBF zzzz\n",                 # malformed
        frame_line(fixture_bytes()),  # must still be processed
    ])

    assert bridge.errors == 1
    assert bridge.accepted == 1
    assert any("SKIP" in line for line in logged)


def test_unreachable_backend_is_logged_and_does_not_stop_the_run():
    logged = []
    poster = RecordingPoster(raises=ConnectionError("connection refused"))
    bridge = Bridge(post_frame=poster, log=logged.append)

    bridge.run([frame_line(fixture_bytes()), frame_line(fixture_bytes())])

    assert bridge.errors == 2
    assert bridge.accepted == 0
    assert all("FAIL" in line for line in logged)


def test_counters_track_a_mixed_run():
    """A realistic bench minute: banner text, good frames, a rejection, a
    malformed line."""
    results = iter([
        PostResult(True, 200, "accepted"),
        PostResult(False, 422, "replayed"),
        PostResult(True, 200, "accepted"),
    ])

    def poster(raw):
        return next(results)

    bridge = Bridge(post_frame=poster, log=lambda _: None)
    bridge.run([
        "Power Barter - sensing node\n",
        frame_line(fixture_bytes()),
        frame_line(fixture_bytes()),
        "PBF notvalidhex\n",
        frame_line(fixture_bytes()),
    ])

    assert (bridge.accepted, bridge.rejected, bridge.errors) == (2, 1, 1)
    assert "accepted=2 rejected=1 errors=1" == bridge.summary()


# --- the whole host-side chain --------------------------------------------

def test_fixture_travels_end_to_end_into_the_real_ingest_path():
    """
    The committed firmware-produced fixture, formatted exactly as the RX
    relay will print it, parsed by the bridge and pushed through a real
    IngestService - verification, decryption, replay check and storage all
    included. Proves the host side works before a radio is ever involved,
    so a bench failure afterwards is firmware or RF, not this.
    """
    conn = db.get_connection(":memory:")
    db.init_db(conn)
    keys = KeyStore({FIXTURE_NODE_ID: NodeKeys(FIXTURE_K_ENC, FIXTURE_K_MAC)})
    service = IngestService(conn, keys=keys)

    stored = []

    def poster(raw: bytes) -> PostResult:
        row = asyncio.run(service.ingest_frame(raw, source=db.SOURCE_REAL))
        stored.append(row)
        return PostResult(True, 200, "accepted")

    bridge = Bridge(post_frame=poster, log=lambda _: None)
    bridge.run([frame_line(fixture_bytes())])

    assert bridge.accepted == 1
    assert len(stored) == 1
    assert stored[0]["node_id"] == FIXTURE_NODE_ID
    assert stored[0]["seq"] == 123456789
    assert db.list_nodes(conn)[0]["node_id"] == FIXTURE_NODE_ID


def test_replayed_frame_is_rejected_end_to_end():
    """The Stage 9.5 demonstration, proven here in software first: the same
    captured frame sent twice is accepted once and rejected once, by the
    real replay window rather than by anything in the bridge."""
    conn = db.get_connection(":memory:")
    db.init_db(conn)
    keys = KeyStore({FIXTURE_NODE_ID: NodeKeys(FIXTURE_K_ENC, FIXTURE_K_MAC)})
    service = IngestService(conn, keys=keys)

    def poster(raw: bytes) -> PostResult:
        try:
            asyncio.run(service.ingest_frame(raw, source=db.SOURCE_REAL))
            return PostResult(True, 200, "accepted")
        except Exception as exc:
            return PostResult(False, 422, str(exc))

    logged = []
    bridge = Bridge(post_frame=poster, log=logged.append)
    line = frame_line(fixture_bytes())

    bridge.run([line, line])  # identical frame, twice

    assert bridge.accepted == 1
    assert bridge.rejected == 1
    assert any("replayed" in entry for entry in logged)


def test_tampered_frame_is_rejected_end_to_end():
    """The other half of the demonstration: a bit-flipped frame fails MAC
    verification at the backend."""
    conn = db.get_connection(":memory:")
    db.init_db(conn)
    keys = KeyStore({FIXTURE_NODE_ID: NodeKeys(FIXTURE_K_ENC, FIXTURE_K_MAC)})
    service = IngestService(conn, keys=keys)

    def poster(raw: bytes) -> PostResult:
        try:
            asyncio.run(service.ingest_frame(raw, source=db.SOURCE_REAL))
            return PostResult(True, 200, "accepted")
        except Exception as exc:
            return PostResult(False, 422, str(exc))

    logged = []
    bridge = Bridge(post_frame=poster, log=logged.append)

    tampered = bytearray(fixture_bytes())
    tampered[20] ^= 0x01
    bridge.run([frame_line(bytes(tampered))])

    assert bridge.rejected == 1
    assert any("failed verification" in entry for entry in logged)
