"""
Tests for the gateway packet decoder.

The important one is test_fixture_from_cpp_encoder_decodes_correctly: it
decodes a byte-for-byte frame produced by the *firmware's* C++ encoder and
asserts every field. Every other test here only proves this module is
self-consistent - that one proves the two independent implementations of
docs/PACKET_FORMAT.md actually agree, which is the property that matters
and the one that cannot be checked any other way without hardware.

Regenerate the fixture after any wire-format change:
    g++ -std=c++17 -I firmware/include firmware/test/test_packet/test_packet.cpp -o /tmp/tp
    /tmp/tp --emit-fixture gateway/tests/fixtures/packet_v2.bin
"""

import os
import struct

import pytest

from gateway.packet import (
    PACKET_SIZE, PACKET_VERSION, SOC_UNKNOWN, TEMP_UNAVAILABLE,
    FLAG_COUNTER_RESET, FLAG_TIME_UNSYNCED, FLAG_PV_FAULT,
    Telemetry, PacketError, PacketDecoder,
    decode, encode, seq_gap,
)

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "packet_v2.bin")

# Must match reference_packet() in firmware/test/test_packet/test_packet.cpp exactly.
EXPECTED = dict(
    version=2,
    flags=FLAG_COUNTER_RESET | FLAG_TIME_UNSYNCED,
    node_id=4242,
    seq=4294967295,
    uptime_s=86399,
    v_bus_mv=25100,
    v_pv_mv=31700,
    i_pv_ca=1234,
    i_batt_ca=-876,
    i_load_ca=2110,
    e_pv_mwh=4123456789,
    e_batt_chg_mwh=123456,
    e_batt_dis_mwh=654321,
    e_load_mwh=999999999,
    soc_pct2=167,
    temp_c=-12,
)


def sample(**overrides) -> Telemetry:
    fields = dict(EXPECTED)
    fields.update(overrides)
    return Telemetry(**fields)


# --- Cross-implementation agreement -------------------------------------

def test_fixture_exists():
    assert os.path.exists(FIXTURE), (
        "fixture missing - regenerate it with the command in this module's docstring"
    )


def test_fixture_is_exactly_one_frame():
    with open(FIXTURE, "rb") as f:
        assert len(f.read()) == PACKET_SIZE


def test_fixture_from_cpp_encoder_decodes_correctly():
    """The contract test: bytes produced by the C++ firmware encoder, decoded
    by the independent Python implementation, must yield identical values."""
    with open(FIXTURE, "rb") as f:
        packet = decode(f.read())
    for field, expected in EXPECTED.items():
        assert getattr(packet, field) == expected, f"field {field} disagrees"


def test_python_encoder_reproduces_the_cpp_bytes():
    """Round-trips the other way: the Python encoder must produce the exact
    byte sequence the C++ encoder did, or the two would agree on decoding
    while silently disagreeing on transmission."""
    with open(FIXTURE, "rb") as f:
        expected_bytes = f.read()
    assert encode(sample()) == expected_bytes


# --- Frame validation ---------------------------------------------------

def test_decode_rejects_wrong_length():
    with pytest.raises(PacketError, match="expected 40 bytes"):
        decode(b"\x01" * (PACKET_SIZE - 1))
    with pytest.raises(PacketError, match="expected 40 bytes"):
        decode(b"\x01" * (PACKET_SIZE + 1))


def test_decode_rejects_unknown_version():
    frame = bytearray(encode(sample()))
    frame[0] = 99
    with pytest.raises(PacketError, match="unsupported packet version 99"):
        decode(bytes(frame))


def test_round_trip_preserves_extremes():
    for i_batt in (-32768, -1, 0, 1, 32767):
        t = sample(i_batt_ca=i_batt)
        assert decode(encode(t)).i_batt_ca == i_batt
    for e in (0, 1, 4294967295):
        assert decode(encode(sample(e_pv_mwh=e))).e_pv_mwh == e


# --- Unit conversions ---------------------------------------------------

def test_unit_conversions():
    t = sample()
    assert t.v_bus == pytest.approx(25.1)
    assert t.v_pv == pytest.approx(31.7)
    assert t.i_pv == pytest.approx(12.34)
    assert t.i_batt == pytest.approx(-8.76)   # negative => discharging
    # v2: p_pv uses v_pv (panel-side), not v_bus - see packet.py's p_pv
    # docstring for why v1's v_bus * i_pv was wrong.
    assert t.p_pv == pytest.approx(31.7 * 12.34)
    assert t.p_batt < 0
    assert t.soc_percent == pytest.approx(83.5)
    assert t.temperature_c == -12


def test_unknown_sentinels_do_not_become_numbers():
    """255 must read as 'unknown', not 127.5% - the difference between a
    missing measurement and a confident wrong one."""
    assert sample(soc_pct2=SOC_UNKNOWN).soc_percent is None
    assert sample(temp_c=TEMP_UNAVAILABLE).temperature_c is None


def test_flag_decoding():
    t = sample()
    assert t.has_flag(FLAG_COUNTER_RESET)
    assert t.has_flag(FLAG_TIME_UNSYNCED)
    assert not t.has_flag(FLAG_PV_FAULT)
    assert set(t.flag_names) == {"counter_reset", "time_unsynced"}


def test_plausibility_rejects_impossible_readings():
    assert sample(flags=0).plausible
    # Negative PV current is physically meaningless - the signed encoding
    # exists so a miswired shunt surfaces instead of wrapping.
    assert not sample(flags=0, i_pv_ca=-100).plausible
    assert not sample(flags=0, i_load_ca=-100).plausible
    assert not sample(flags=0, v_bus_mv=0).plausible
    assert not sample(flags=FLAG_PV_FAULT).plausible
    # A discharging battery is normal and must stay plausible.
    assert sample(flags=0, i_batt_ca=-876).plausible


# --- Sequence handling --------------------------------------------------

def test_seq_gap_counts_missing_packets():
    assert seq_gap(10, 11) == 0      # consecutive
    assert seq_gap(10, 12) == 1
    assert seq_gap(10, 15) == 4


def test_seq_gap_handles_uint32_wrap():
    """v2: seq is uint32 and firmware persists it across reboots so it
    shouldn't wrap in practice at any realistic node lifetime - but the
    gateway still handles it defensively rather than trusting that."""
    MAX = 4294967295
    assert seq_gap(MAX, 0) == 0          # consecutive across the wrap
    assert seq_gap(MAX - 1, 1) == 2      # MAX and 0 both missing
    assert seq_gap(MAX - 5, 2) == 7      # MAX-4..MAX and 0, 1


# --- Stream decoding ----------------------------------------------------

def make_stream_packet(seq, uptime_s, e_pv, e_load, flags=0):
    return encode(sample(seq=seq, uptime_s=uptime_s, e_pv_mwh=e_pv,
                         e_load_mwh=e_load, flags=flags))


def test_first_packet_yields_no_interval():
    d = PacketDecoder()
    packet, interval = d.observe(make_stream_packet(1, 60, 1000, 500))
    assert packet.seq == 1
    assert interval is None, "nothing to difference against yet"


def test_consecutive_packets_yield_interval_energy():
    d = PacketDecoder()
    d.observe(make_stream_packet(1, 60, 1000, 500))
    _, interval = d.observe(make_stream_packet(2, 120, 3000, 1500))
    assert interval.pv_wh == pytest.approx(2.0)     # 2000 mWh
    assert interval.load_wh == pytest.approx(1.0)
    assert interval.seconds == pytest.approx(60)
    assert interval.packets_missed == 0


def test_lost_packets_do_not_lose_energy():
    """The whole point of cumulative counters. Two packets are dropped, and
    the next delta still accounts for every mWh that flowed during the gap."""
    d = PacketDecoder()
    d.observe(make_stream_packet(1, 60, 1000, 500))
    # seq 2 and 3 never arrive; seq 4 carries totals covering all of it.
    _, interval = d.observe(make_stream_packet(4, 240, 7000, 3500))
    assert interval.packets_missed == 2
    assert interval.pv_wh == pytest.approx(6.0)   # full 6000 mWh, nothing lost
    assert interval.load_wh == pytest.approx(3.0)
    assert interval.seconds == pytest.approx(180)
    assert d.missed == 2
    assert d.loss_rate == pytest.approx(2 / 4)


def test_counter_reset_flag_suppresses_a_bogus_delta():
    d = PacketDecoder()
    d.observe(make_stream_packet(1, 3600, 50000, 40000))
    # Node reboots: counters restart near zero and the flag says so.
    _, interval = d.observe(
        make_stream_packet(2, 5, 10, 5, flags=FLAG_COUNTER_RESET))
    assert interval is None, "must not report a huge negative/wrapped delta"


def test_reboot_detected_even_without_the_flag():
    """uptime_s going backwards corroborates a restart, so a node that
    rebooted without setting the flag is still caught rather than emitting a
    wildly wrong energy figure."""
    d = PacketDecoder()
    d.observe(make_stream_packet(1, 3600, 50000, 40000))
    _, interval = d.observe(make_stream_packet(2, 5, 10, 5, flags=0))
    assert interval is None


def test_rejected_frames_are_counted_and_do_not_corrupt_state():
    d = PacketDecoder()
    d.observe(make_stream_packet(1, 60, 1000, 500))
    bad = bytearray(make_stream_packet(2, 120, 3000, 1500))
    bad[0] = 99
    with pytest.raises(PacketError):
        d.observe(bytes(bad))
    assert d.rejected == 1
    # The bad frame must not have become the baseline for the next delta.
    _, interval = d.observe(make_stream_packet(2, 120, 3000, 1500))
    assert interval.pv_wh == pytest.approx(2.0)


def test_counter_wrap_is_handled():
    d = PacketDecoder()
    near_max = 4294967290
    d.observe(make_stream_packet(1, 60, near_max, 500))
    _, interval = d.observe(make_stream_packet(2, 120, 4, 600))
    # 4294967290 -> wraps past 4294967295 -> 4, a delta of 10 mWh.
    assert interval.pv_wh == pytest.approx(0.010)
