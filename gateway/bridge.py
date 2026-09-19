"""
Serial-to-HTTP bridge: RX relay node -> backend /ingest/frame (Stage 9.1).

The RX node receives LoRa frames it cannot read - it holds no keys, by
design (see docs/report/evidence/alternatives_considered.md #26) - and
prints each one as a hex line on its USB serial port. This module carries
those bytes to the backend, which is where verification, decryption and
replay checking actually happen.

Deliberately does NOT validate frames. It checks a line parses as hex and
forwards the bytes; it does not check length, version, MAC or sequence
number. All of that already exists and is tested in
backend/app/ingest/service.py and gateway/secure_frame.py, and
reimplementing any of it here would create a second implementation free to
drift from the tested one - the same failure mode gateway/secure_frame.py's
own module docstring exists to prevent. This module is transport; the
backend decides what is acceptable.

Deliberately does NOT buffer. A frame that cannot be delivered is logged
and dropped. Buffering belongs with the WiFi relay work (see
alternatives_considered.md #27), not in the middle of a hardware bring-up
where untested buffering code would just be another variable when something
fails.

Note that /ingest/frame is currently unauthenticated - a known open item
carried since F1, recorded in
docs/report/evidence/access_control_and_secured_telemetry.md 5. This bridge
therefore needs no credentials, which is convenient now and is not the
right long-term position.

Bench use:
    python -m gateway.bridge --port COM5
    python -m gateway.bridge --port /dev/ttyUSB0 --url http://127.0.0.1:8000
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from typing import Callable, Iterable, Iterator, Optional

# Distinguishes a frame line from the RX node's boot banner and log output,
# which share the same serial port. Anything not starting with this is not
# addressed to us and is ignored without comment.
FRAME_PREFIX = "PBF"

DEFAULT_URL = "http://127.0.0.1:8000"
DEFAULT_BAUD = 115200


class BridgeParseError(ValueError):
    """A line claimed to be a frame (correct prefix) but could not be
    parsed. Distinct from a line that simply is not a frame line, which is
    not an error and is ignored silently."""


@dataclass(frozen=True)
class RelayedFrame:
    """One frame as relayed by the RX node. `raw` is the sealed frame
    exactly as received off the air - opaque bytes at this layer."""

    raw: bytes
    rssi: Optional[float] = None
    snr: Optional[float] = None


@dataclass(frozen=True)
class PostResult:
    ok: bool
    status: Optional[int]
    detail: str


def parse_line(line: str) -> Optional[RelayedFrame]:
    """
    Parse one serial line.

    Returns None if the line is not a frame line at all (banner text, log
    output, blank). Raises BridgeParseError if the line claims to be a
    frame but is malformed - the caller needs that distinction, because
    the first is normal and the second is worth reporting.

    Format:  PBF <hex> [<rssi> [<snr>]]

    Fields after the hex are read positionally and extras are ignored, so
    the firmware can add a field (frequency error, say) without breaking
    this parser.
    """
    parts = line.strip().split()
    if not parts or parts[0] != FRAME_PREFIX:
        return None

    if len(parts) < 2:
        raise BridgeParseError(f"frame line has no payload: {line.strip()!r}")

    try:
        raw = bytes.fromhex(parts[1])
    except ValueError as exc:
        raise BridgeParseError(f"frame line payload is not valid hex ({exc}): {parts[1]!r}")

    def _optional_float(index: int) -> Optional[float]:
        if len(parts) <= index:
            return None
        try:
            return float(parts[index])
        except ValueError:
            # A malformed RSSI is not worth discarding a good frame over -
            # the frame bytes are the payload, the radio metrics are
            # diagnostics. Recorded as missing rather than fatal.
            return None

    return RelayedFrame(raw=raw, rssi=_optional_float(2), snr=_optional_float(3))


class Bridge:
    """
    Stateless apart from counters. `post_frame` is injected so the whole
    bridge is testable without a network or a serial port, and so the
    transport can be swapped (HTTP now, something else later) without
    touching the parsing.
    """

    def __init__(self, post_frame: Callable[[bytes], PostResult],
                 log: Callable[[str], None] = print) -> None:
        self._post = post_frame
        self._log = log
        self.accepted = 0
        self.rejected = 0
        self.errors = 0

    def handle_line(self, line: str) -> None:
        """
        Process one line. Never raises - a bench session must not die
        because of one malformed line or one failed POST.
        """
        try:
            frame = parse_line(line)
        except BridgeParseError as exc:
            self.errors += 1
            self._log(f"  SKIP  {exc}")
            return

        if frame is None:
            return  # not a frame line; the node's own log output

        try:
            result = self._post(frame.raw)
        except Exception as exc:  # transport failure of any kind
            self.errors += 1
            self._log(f"  FAIL  could not reach backend: {exc}")
            return

        radio = ""
        if frame.rssi is not None:
            radio = f"  rssi={frame.rssi:.1f}dBm"
            if frame.snr is not None:
                radio += f" snr={frame.snr:.1f}dB"

        if result.ok:
            self.accepted += 1
            self._log(f"  OK    {len(frame.raw)} bytes accepted{radio}")
        else:
            # Printed prominently rather than swallowed: a rejected replay
            # or tampered frame is exactly what Stage 9.5 needs to show,
            # so this line IS the demonstration.
            self.rejected += 1
            self._log(f"  REJECT [{result.status}] {result.detail}{radio}")

    def run(self, lines: Iterable[str]) -> None:
        """Consume lines until the iterable is exhausted. Takes any
        iterable so tests can pass a list where the bench passes a live
        serial port."""
        for line in lines:
            self.handle_line(line)

    def summary(self) -> str:
        return (f"accepted={self.accepted} rejected={self.rejected} "
                f"errors={self.errors}")


# --- real-world transports (not exercised by the test suite) ---------------

def http_poster(url: str = DEFAULT_URL) -> Callable[[bytes], PostResult]:
    """POST raw frame bytes to /ingest/frame as application/octet-stream,
    matching what the endpoint already expects from a gateway."""
    import requests

    endpoint = url.rstrip("/") + "/ingest/frame"

    def post(raw: bytes) -> PostResult:
        response = requests.post(
            endpoint, data=raw,
            headers={"Content-Type": "application/octet-stream"},
            timeout=5,
        )
        if response.status_code == 200:
            return PostResult(True, 200, "accepted")
        detail = response.text.strip()
        try:
            detail = response.json().get("detail", detail)
        except Exception:
            pass
        return PostResult(False, response.status_code, detail)

    return post


def serial_lines(port: str, baud: int = DEFAULT_BAUD) -> Iterator[str]:
    """Yield decoded lines from a serial port forever. pyserial is imported
    here rather than at module scope so the test suite - and anyone reading
    this module - does not need it installed."""
    import serial  # pyserial

    with serial.Serial(port, baud, timeout=1) as ser:
        while True:
            raw = ser.readline()
            if raw:
                yield raw.decode("utf-8", errors="replace")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    parser.add_argument("--port", required=True,
                        help="serial port of the RX relay node, e.g. COM5 or /dev/ttyUSB0")
    parser.add_argument("--baud", type=int, default=DEFAULT_BAUD)
    parser.add_argument("--url", default=DEFAULT_URL,
                        help=f"backend base URL (default {DEFAULT_URL})")
    args = parser.parse_args(argv)

    bridge = Bridge(post_frame=http_poster(args.url))
    print(f"Bridging {args.port} @ {args.baud} -> {args.url}/ingest/frame")
    print("Ctrl-C to stop.\n")
    try:
        bridge.run(serial_lines(args.port, args.baud))
    except KeyboardInterrupt:
        pass
    print(f"\n{bridge.summary()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
