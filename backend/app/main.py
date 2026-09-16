"""
Subsystem 4.8 - FastAPI backend entry point.

Run locally with:
    python -m uvicorn backend.app.main:app --reload

Wiring, per the architecture diagram discussed with the user: a single
process owns the SQLite connection, the packet decoder (IngestService), and
the API. In replay mode (no hardware yet - see ingest/replay.py) that same
process also generates the traffic it decodes. When a real LoRa gateway
exists, only the lifespan function below changes: swap the replay task for
whatever reads the gateway's serial/HTTP feed and calls the same
ingest.ingest_frame().
"""

from __future__ import annotations

import asyncio
import logging
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from backend.app.api import simulation, telemetry
from backend.app.api.ws import ConnectionManager
from backend.app.config import Settings
from backend.app.ingest.replay import ReplaySource
from backend.app.ingest.service import IngestService
from backend.app.models import db

log = logging.getLogger(__name__)

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Read at startup time, not import time, so tests can point each app
    # instance at its own DB (and disable replay) via env vars set just
    # before creating a TestClient.
    settings = Settings.from_env()
    app.state.settings = settings
    log.info("Power Barter backend starting: %s", settings.describe())

    app.state.conn = db.get_connection(settings.db_path)
    db.init_db(app.state.conn)
    log.info("Database schema version %d", db.schema_version(app.state.conn))

    # One lock, shared by everything that touches this connection. The REST
    # routes (api/telemetry.py) acquire app.state.db_lock; IngestService is
    # handed that same object rather than making its own, because two
    # different locks guarding one connection serialise nothing. See
    # IngestService.__init__ for the full description of the defect this
    # fixes.
    app.state.db_lock = threading.Lock()
    app.state.ws_manager = ConnectionManager()
    app.state.ingest = IngestService(
        app.state.conn,
        on_reading=app.state.ws_manager.broadcast,
        lock=app.state.db_lock,
    )
    app.state.replay_task = None

    if settings.replay_enabled:
        app.state.replay_source = ReplaySource()
        app.state.replay_task = asyncio.create_task(
            app.state.replay_source.run(app.state.ingest,
                                         interval_s=settings.replay_interval_s)
        )

    yield

    if app.state.replay_task is not None:
        app.state.replay_source.stop()
        await app.state.replay_task
    app.state.conn.close()


app = FastAPI(title="Power Barter backend", lifespan=lifespan)

# Wide open for now - this runs on a lab machine/laptop behind no auth of any
# kind yet. Tighten before this is ever reachable outside localhost.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(telemetry.router)
app.include_router(simulation.router)


@app.websocket("/ws/live")
async def ws_live(websocket: WebSocket):
    manager = websocket.app.state.ws_manager
    await manager.connect(websocket)
    try:
        while True:
            # The dashboard doesn't send anything on this socket; receive()
            # just detects disconnect. Any inbound message is ignored.
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(websocket)
