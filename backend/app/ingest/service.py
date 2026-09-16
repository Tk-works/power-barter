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
    def __init__(self, conn, on_reading: Optional[OnReading] = None,
                 lock: Optional[threading.Lock] = None):
        """
        `lock` must be the SAME lock object the REST layer uses to guard this
        connection. Passing a different one - or letting this constructor make
        its own while the API holds another - does not serialise anything:
        two distinct locks guarding one connection exclude nobody.

        That was a real defect here. main.py created app.state.db_lock for the
        REST routes while this class created a private lock for writes, so a
        read running in FastAPI's threadpool (the routes are `def`, not
        `async def`, so they do run in a separate thread) could overlap an
        ingest write on a connection opened check_same_thread=False - which
        db.get_connection's own comment notes is only safe under external
        serialisation. Low single-user load masked it; concurrent dashboard
        readers would not.

        The parameter stays optional because a standalone, single-threaded
        instance - which is what every unit test builds - has nothing to race
        against. Application wiring must pass the shared lock explicitly.
        """
        self._conn = conn
        self._lock = lock if lock is not None else threading.Lock()
        self._decoders: dict[int, PacketDecoder] = {}
        self._on_reading = on_reading

    @property
    def lock(self) -> threading.Lock:
        """Exposed so the wiring invariant above is assertable in a test
        rather than only described in a comment."""
        return self._lock

    def decoder_for(self, node_id: int) -> PacketDecoder:
        return self._decoders.setdefault(node_id, PacketDecoder())

    async def ingest_frame(self, raw: bytes, source: str = db.SOURCE_SYNTHETIC) -> dict:
        """
        Decode one frame and store it. Raises gateway.packet.PacketError on a
        malformed frame - callers (the HTTP endpoint, the replay loop) decide
        what to do with that; this method never silently drops a bad frame.

        `source` declares provenance. The two production call sites state it
        explicitly - the HTTP endpoint as SOURCE_REAL, the replay loop as
        SOURCE_SYNTHETIC - and the default is the conservative one, so a
        caller that forgets can only ever under-claim (see db.py).
        """
        peek = decode_frame(raw)  # cheap re-decode just to route to the right node's decoder
        decoder = self.decoder_for(peek.node_id)

        with self._lock:
            packet, interval = decoder.observe(raw)
            received_at = datetime.now(timezone.utc).isoformat()
            # Node row must exist before the telemetry row referencing it -
            # telemetry_raw.node_id is a foreign key into nodes.node_id.
            db.upsert_node(self._conn, packet.node_id, received_at)
            row = db.insert_telemetry(self._conn, packet, interval, received_at,
                                       source=source)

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
