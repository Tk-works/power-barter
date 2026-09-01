"""
WebSocket fan-out for live telemetry.

Kept deliberately dumb: a set of open connections and a broadcast() that
writes the same JSON-able dict to all of them, dropping any connection that
errors on send (a client that closed without a clean disconnect handshake).
IngestService.ingest_frame() calls broadcast() once per stored reading - see
main.py's wiring - so every dashboard tab gets the same live feed the REST
history endpoint would eventually show, without polling.
"""

from __future__ import annotations

from fastapi import WebSocket


class ConnectionManager:
    def __init__(self) -> None:
        self._connections: set[WebSocket] = set()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self._connections.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self._connections.discard(ws)

    async def broadcast(self, message: dict) -> None:
        dead = []
        for ws in self._connections:
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws)
