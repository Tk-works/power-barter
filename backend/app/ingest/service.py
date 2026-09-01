"""
Turns raw 36-byte frames into stored telemetry rows.

This is the single place both a real gateway and the replay generator
(ingest/replay.py) go through - a real LoRa gateway process will eventually
POST raw frames to backend/app/api/telemetry.py's /ingest/frame endpoint,
which calls exactly the same ingest_frame() used here. Swapping replay for
real hardware later is therefore a matter of pointing something else at that
endpoint, not a code change here.

One gateway.packet.PacketDecoder is kept per node_id, because the
loss-tolerant delta logic (seq gaps, counter wraparound, reboot detection -
see PacketDecoder's docstring) is inherently per-node state: it only makes
sense to diff a packet against the previous packet from the *same* node.
"""

from __future__ import annotations

import threading
from datetime import datetime, timezone
from typing import Awaitable, Callable, Optional

from gateway.packet import PacketDecoder, decode as decode_frame
from backend.app.models import db

OnReading = Callable[[dict], Awaitable[None]]


class IngestService:
    def __init__(self, conn, on_reading: Optional[OnReading] = None):
        self._conn = conn
        self._lock = threading.Lock()
        self._decoders: dict[int, PacketDecoder] = {}
        self._on_reading = on_reading

    def decoder_for(self, node_id: int) -> PacketDecoder:
        return self._decoders.setdefault(node_id, PacketDecoder())

    async def ingest_frame(self, raw: bytes) -> dict:
        """
        Decode one frame and store it. Raises gateway.packet.PacketError on a
        malformed frame - callers (the HTTP endpoint, the replay loop) decide
        what to do with that; this method never silently drops a bad frame.
        """
        peek = decode_frame(raw)  # cheap re-decode just to route to the right node's decoder
        decoder = self.decoder_for(peek.node_id)

        with self._lock:
            packet, interval = decoder.observe(raw)
            received_at = datetime.now(timezone.utc).isoformat()
            # Node row must exist before the telemetry row referencing it -
            # telemetry_raw.node_id is a foreign key into nodes.node_id.
            db.upsert_node(self._conn, packet.node_id, received_at)
            row = db.insert_telemetry(self._conn, packet, interval, received_at)

        if self._on_reading is not None:
            await self._on_reading(row)
        return row

    def stats(self) -> dict:
        """Per-node received/missed/rejected/loss_rate, for a health endpoint."""
        return {
            node_id: {
                "received": d.received,
                "missed": d.missed,
                "rejected": d.rejected,
                "loss_rate": d.loss_rate,
            }
            for node_id, d in self._decoders.items()
        }
