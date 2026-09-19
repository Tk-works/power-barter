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

Stage 8b.4: a v3 secured frame is unsealed here too, before the rest of the
pipeline ever sees it - see _unseal()'s docstring for the verify-then-
replay-check-then-decode ordering this enforces, and why it lives here
rather than in the HTTP endpoint. Keeping it in this single choke point
means the /ingest/frame route needs no crypto awareness at all: a rejected
frame is just another PacketError to it, same as a malformed one always was.
"""

from __future__ import annotations

import struct
import threading
from datetime import datetime, timezone
from typing import Awaitable, Callable, Optional

from gateway import secure_frame
from gateway.keys import KeyStore
from gateway.packet import PacketDecoder, PacketError, decode as decode_frame
from backend.app.models import db

OnReading = Callable[[dict], Awaitable[None]]


class IngestService:
    def __init__(self, conn, on_reading: Optional[OnReading] = None,
                 lock: Optional[threading.Lock] = None,
                 keys: Optional[KeyStore] = None):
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

        `keys` stays optional for the same reason: replay/synthetic traffic
        (v2, unauthenticated by design) needs no keys at all, and most tests
        have no interest in crypto. A real v3 frame arriving with no keys
        configured raises PacketError at request time rather than this
        constructor refusing to build a usable service - see _unseal().
        """
        self._conn = conn
        self._lock = lock if lock is not None else threading.Lock()
        self._decoders: dict[int, PacketDecoder] = {}
        self._on_reading = on_reading
        self._keys = keys
        self._replay_window = secure_frame.ReplayWindow()

    @property
    def lock(self) -> threading.Lock:
        """Exposed so the wiring invariant above is assertable in a test
        rather than only described in a comment."""
        return self._lock

    def decoder_for(self, node_id: int) -> PacketDecoder:
        return self._decoders.setdefault(node_id, PacketDecoder())

    def _unseal(self, sealed: bytes) -> bytes:
        """
        Verifies and decrypts a v3 secured frame, returning v2 plaintext
        ready for decode_frame(). Raises PacketError on any failure - never
        returns a frame that has not both verified and passed the replay
        check.

        The order below is the actual security boundary this whole stage
        exists to build, not just documentation of intent:

            length check -> keys configured -> node_id known -> MAC verify
            -> [only if MAC verified] replay check -> return plaintext

        Two things this ordering specifically guarantees:

        1. open_frame() (MAC verification) always runs before
           self._replay_window.accept() is ever called. seq is plaintext-
           readable, and therefore attacker-controlled, before the MAC has
           verified it - an attacker-forged frame with an arbitrary seq
           (e.g. 0xFFFFFFFF) that fails verification never reaches the
           replay window, so it cannot poison it and lock out every
           legitimate frame that node sends afterwards. See ReplayWindow's
           own class docstring for the failure mode this prevents.

        2. peek_node_id() and the key lookup happen before any crypto runs,
           because they have to - open_frame() needs the right key pair
           before it can do anything - but an unknown node_id is rejected
           immediately rather than falling through to any kind of default
           key, which would be the exact "permissive fallback on missing
           configuration" this design specifically avoids.

        The length check is done here, first, with its own message - not
        left for open_frame() to report as a generic verification failure -
        so a v3-labelled frame of the wrong length gets a precise
        diagnostic instead of being indistinguishable from a tampered one.
        """
        if len(sealed) != secure_frame.SECURED_SIZE:
            raise PacketError(
                f"v3-versioned frame has wrong length: expected "
                f"{secure_frame.SECURED_SIZE}, got {len(sealed)}"
            )
        if self._keys is None:
            raise PacketError("received a v3 secured frame but no key store is configured")

        node_id = secure_frame.peek_node_id(sealed)
        node_keys = self._keys.get(node_id)
        if node_keys is None:
            raise PacketError(f"no keys configured for node_id {node_id}")

        plain = secure_frame.open_frame(sealed, node_keys.k_enc, node_keys.k_mac)
        if plain is None:
            raise PacketError(
                f"secured frame from node_id {node_id} failed verification "
                f"(bad MAC, tampering, or a downgrade attempt)"
            )

        seq = struct.unpack_from("<I", plain, 4)[0]
        if not self._replay_window.accept(node_id, seq):
            raise PacketError(f"replayed or out-of-order seq from node_id {node_id}")

        return plain

    async def ingest_frame(self, raw: bytes, source: str = db.SOURCE_SYNTHETIC) -> dict:
        """
        Decode one frame and store it. Raises gateway.packet.PacketError on a
        malformed frame - callers (the HTTP endpoint, the replay loop) decide
        what to do with that; this method never silently drops a bad frame.

        `source` declares provenance. The two production call sites state it
        explicitly - the HTTP endpoint as SOURCE_REAL, the replay loop as
        SOURCE_SYNTHETIC - and the default is the conservative one, so a
        caller that forgets can only ever under-claim (see db.py).

        Dispatch to the v3 unseal path is on the frame's OWN version byte
        (raw[0] == secure_frame.SECURED_VERSION), not on length. Today
        length alone would work - v2 is always exactly 40 bytes and v3
        always exactly 44 - but that is an incidental property of the
        current wire format, not what the protocol actually uses to mean
        "this is a secured frame". Dispatching on the field the protocol
        itself defines for this purpose stays correct regardless of what
        future frame shapes might exist; dispatching on length would be
        silently relying on a coincidence. `len(raw) > 0` guards against
        indexing an empty frame - anything else malformed (wrong length,
        unrecognised version) falls through to decode_frame() below, which
        already validates both and raises PacketError with a clear message.
        """
        if len(raw) > 0 and raw[0] == secure_frame.SECURED_VERSION:
            raw = self._unseal(raw)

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
