"""
Gateway-side decoder for the node telemetry packet (subsystem 4.8).

The wire contract is docs/PACKET_FORMAT.md; this module and
firmware/include/powerbarter_packet.h are two implementations of it. They are
kept honest by tests/fixtures/packet_v2.bin - a frame produced by the C++
encoder and committed to the repo, which this decoder is tested against. That
fixture is the only thing that actually proves the two agree; without it,
each side could be perfectly self-consistent and still incompatible.

Beyond decoding single frames, this module turns a *stream* of frames into
the per-interval energy rows the rest of the project consumes
(PacketDecoder), which is where the cumulative-counter design pays off - see
delta().
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, asdict
from typing import Optional

PACKET_VERSION = 2
PACKET_SIZE = 40

SOC_UNKNOWN = 255
TEMP_UNAVAILABLE = -128

NODE_ID_UNSET = 0
NODE_ID_BROADCAST = 65535

FLAG_COUNTER_RESET = 1 << 0
FLAG_PV_FAULT = 1 << 1
FLAG_BATT_FAULT = 1 << 2
FLAG_LOAD_FAULT = 1 << 3
FLAG_LOW_BATTERY = 1 << 4
FLAG_TIME_UNSYNCED = 1 << 5

FLAG_NAMES = {
    FLAG_COUNTER_RESET: "counter_reset",
    FLAG_PV_FAULT: "pv_fault",
    FLAG_BATT_FAULT: "batt_fault",
    FLAG_LOAD_FAULT: "load_fault",
    FLAG_LOW_BATTERY: "low_battery",
    FLAG_TIME_UNSYNCED: "time_unsynced",
}

# '<' little-endian, and no alignment padding - matching the explicit
# byte-order handling on the firmware side. The struct module's standard
# sizes are used precisely so this does not inherit the host's alignment
# rules the way a native-mode format string would.
#
# v2: seq widened H->I (uint16->uint32, for the AES-CTR nonce requirement -
# see powerbarter_packet.h's struct comment), and v_pv_mv (H) added after
# v_bus_mv.
_STRUCT = struct.Struct("<BBHIIHHhhhIIIIBb")
assert _STRUCT.size == PACKET_SIZE, f"format string is {_STRUCT.size} bytes, expected {PACKET_SIZE}"

UINT32_MAX = 0xFFFFFFFF


class PacketError(ValueError):
    """Frame could not be decoded. Carries enough detail to be counted by cause."""


@dataclass(frozen=True)
class Telemetry:
    version: int
    flags: int
    node_id: int
    seq: int
    uptime_s: int
    v_bus_mv: int
    v_pv_mv: int
    i_pv_ca: int
    i_batt_ca: int
    i_load_ca: int
    e_pv_mwh: int
    e_batt_chg_mwh: int
    e_batt_dis_mwh: int
    e_load_mwh: int
    soc_pct2: int
    temp_c: int

    # --- Unit conversions, mirroring the helpers in the C++ header --------

    @property
    def v_bus(self) -> float:
        return self.v_bus_mv * 1e-3

    @property
    def v_pv(self) -> float:
        return self.v_pv_mv * 1e-3

    @property
    def i_pv(self) -> float:
        return self.i_pv_ca * 1e-2

    @property
    def i_batt(self) -> float:
        """Positive = charging, negative = discharging."""
        return self.i_batt_ca * 1e-2

    @property
    def i_load(self) -> float:
        return self.i_load_ca * 1e-2

    @property
    def p_pv(self) -> float:
        """
        v2: uses v_pv, not v_bus. The PV INA219 sits between the panel and
        the charge controller, so PV voltage and bus voltage are different
        rails - v1 could only compute this as v_bus * i_pv, which was wrong
        by however much the controller drops. This is the entire reason
        v_pv_mv was added to the packet.
        """
        return self.v_pv * self.i_pv

    @property
    def p_batt(self) -> float:
        return self.v_bus * self.i_batt

    @property
    def p_load(self) -> float:
        return self.v_bus * self.i_load

    @property
    def soc_percent(self) -> Optional[float]:
        """None rather than 127.5 when the node reports SOC as unknown."""
        return None if self.soc_pct2 == SOC_UNKNOWN else self.soc_pct2 * 0.5

    @property
    def temperature_c(self) -> Optional[int]:
        return None if self.temp_c == TEMP_UNAVAILABLE else self.temp_c

    def has_flag(self, flag: int) -> bool:
        return bool(self.flags & flag)

    @property
    def flag_names(self) -> list:
        return [name for bit, name in FLAG_NAMES.items() if self.flags & bit]

    @property
    def plausible(self) -> bool:
        """
        Cheap sanity gate before a row is trusted.

        Negative PV or load current is physically meaningless, which is
        exactly why those fields are signed on the wire (PACKET_FORMAT.md
        3.1): a miswired shunt shows up as an obviously-wrong negative
        number here instead of wrapping into a plausible large positive one.
        """
        if self.i_pv_ca < 0 or self.i_load_ca < 0:
            return False
        if self.v_bus_mv == 0:
            return False
        if self.flags & (FLAG_PV_FAULT | FLAG_BATT_FAULT | FLAG_LOAD_FAULT):
            return False
        return True

    def as_dict(self) -> dict:
        return asdict(self)


def decode(frame: bytes) -> Telemetry:
    """
    Decode one frame, or raise PacketError.

    An unrecognised version is refused rather than parsed on a best-effort
    basis: field offsets are not guaranteed stable across versions, so a
    partial parse would yield confident nonsense rather than an error.
    """
    if len(frame) != PACKET_SIZE:
        raise PacketError(f"expected {PACKET_SIZE} bytes, got {len(frame)}")
    version = frame[0]
    if version != PACKET_VERSION:
        raise PacketError(f"unsupported packet version {version}")
    return Telemetry(*_STRUCT.unpack(frame))


def encode(t: Telemetry) -> bytes:
    """Inverse of decode(). Exists mainly so tests can build frames without
    invoking the C++ toolchain, and so the gateway can generate synthetic
    traffic for end-to-end testing before hardware exists."""
    return _STRUCT.pack(
        t.version, t.flags, t.node_id, t.seq, t.uptime_s, t.v_bus_mv,
        t.v_pv_mv, t.i_pv_ca, t.i_batt_ca, t.i_load_ca, t.e_pv_mwh,
        t.e_batt_chg_mwh, t.e_batt_dis_mwh, t.e_load_mwh, t.soc_pct2, t.temp_c,
    )


def seq_gap(previous: int, current: int) -> int:
    """
    Number of packets missed between two sequence numbers.

    Modular arithmetic, because seq is uint32 (v2) and firmware persists it
    across reboots specifically so it doesn't wrap in practice - but the
    gateway still handles wrap defensively rather than trusting that.
    Comparing the raw values without modular arithmetic would report a huge
    bogus loss burst at any wrap.
    """
    return (current - previous - 1) % (UINT32_MAX + 1)


@dataclass(frozen=True)
class IntervalEnergy:
    """Energy actually delivered between two consecutive packets, in Wh."""
    pv_wh: float
    batt_charge_wh: float
    batt_discharge_wh: float
    load_wh: float
    seconds: float
    packets_missed: int


def _counter_delta(previous: int, current: int) -> int:
    """Difference between two cumulative counters, tolerating uint32 wrap."""
    return (current - previous) % (UINT32_MAX + 1)


class PacketDecoder:
    """
    Turns a stream of frames from one node into per-interval energy rows.

    This is the reason the packet carries cumulative counters rather than
    per-interval deltas (PACKET_FORMAT.md 3.3). Because each frame reports
    totals since boot, a delta taken across a gap automatically covers the
    packets that never arrived: loss degrades time resolution but never
    destroys energy. Had the node sent per-interval figures, every lost
    packet would have silently removed that energy from the record - and
    since packet loss is itself one of the results being measured, the
    format would have been corrupting its own dataset.
    """

    def __init__(self) -> None:
        self._last: Optional[Telemetry] = None
        self.received = 0
        self.missed = 0
        self.rejected = 0

    @property
    def loss_rate(self) -> float:
        """Fraction of expected packets that never arrived."""
        expected = self.received + self.missed
        return 0.0 if expected == 0 else self.missed / expected

    def observe(self, frame: bytes):
        """
        Feed one raw frame. Returns (Telemetry, IntervalEnergy | None).

        IntervalEnergy is None for the first packet from a node and for the
        first packet after a counter reset - in both cases there is no valid
        earlier total to difference against, and inventing one would fabricate
        an energy figure.
        """
        try:
            packet = decode(frame)
        except PacketError:
            self.rejected += 1
            raise

        self.received += 1
        previous = self._last
        interval = None

        if previous is not None:
            self.missed += seq_gap(previous.seq, packet.seq)

        # A reboot restarts the counters from zero, which would otherwise
        # look like a gigantic negative delta (and, after wrap handling, a
        # gigantic positive one). uptime_s going backwards is the
        # corroborating signal, so a node that rebooted without setting the
        # flag is still caught.
        rebooted = previous is not None and packet.uptime_s < previous.uptime_s
        reset = packet.has_flag(FLAG_COUNTER_RESET) or rebooted

        if previous is not None and not reset:
            seconds = float(packet.uptime_s - previous.uptime_s)
            interval = IntervalEnergy(
                pv_wh=_counter_delta(previous.e_pv_mwh, packet.e_pv_mwh) * 1e-3,
                batt_charge_wh=_counter_delta(
                    previous.e_batt_chg_mwh, packet.e_batt_chg_mwh) * 1e-3,
                batt_discharge_wh=_counter_delta(
                    previous.e_batt_dis_mwh, packet.e_batt_dis_mwh) * 1e-3,
                load_wh=_counter_delta(previous.e_load_mwh, packet.e_load_mwh) * 1e-3,
                seconds=seconds,
                packets_missed=seq_gap(previous.seq, packet.seq),
            )

        self._last = packet
        return packet, interval
