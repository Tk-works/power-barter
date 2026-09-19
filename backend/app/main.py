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

from backend.app.api import audit, auth, simulation, telemetry
from backend.app.api.ws import WS_POLICY_VIOLATION, ConnectionManager
from backend.app.auth.deps import ws_user
from backend.app.auth.service import SESSION_COOKIE
from backend.app.config import Settings
from backend.app.ingest.replay import ReplaySource
from backend.app.ingest.service import IngestService
from backend.app.models import accounts, db
from gateway.keys import KeyStore, KeysNotConfigured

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

    # Both of these acquire db_lock, and both are called from
    # ConnectionManager.broadcast(), which IngestService invokes via
    # on_reading. That is safe *only* because ingest_frame() releases its
    # lock before calling on_reading - threading.Lock is not reentrant, so
    # moving the broadcast inside that `with` block would deadlock on the
    # first frame. See ingest/service.py.
    def household_for_node(node_id: int):
        with app.state.db_lock:
            return accounts.household_for_node(app.state.conn, node_id)

    def resolve_session(token: str):
        with app.state.db_lock:
            return accounts.resolve_session(app.state.conn, token)

    app.state.ws_manager = ConnectionManager(
        household_for_node=household_for_node,
        resolve_session=resolve_session,
    )

    # Stage 8b.4: request-time failure, not startup failure. A missing or
    # invalid keys file must not take the whole backend down - replay
    # traffic, the frontend, and everything F1/F2 built are all unaffected
    # by whether real crypto keys happen to be configured yet. It only
    # means a real v3 secured frame gets rejected (PacketError -> 422) at
    # the point one actually arrives, with app.state.ingest's keys left as
    # None below. What this must NEVER mean is v3 traffic silently being
    # treated as trusted because no keys were configured - IngestService's
    # _unseal() raises rather than falling through to any default.
    try:
        gateway_keys = KeyStore.from_file()
        log.info("Gateway keys loaded for %d node(s)", len(gateway_keys))
    except KeysNotConfigured as exc:
        gateway_keys = None
        log.warning("Gateway keys not configured (%s) - v3 secured frames "
                    "will be rejected until this is fixed; v2/replay "
                    "traffic is unaffected.", exc)

    app.state.ingest = IngestService(
        app.state.conn,
        on_reading=app.state.ws_manager.broadcast,
        lock=app.state.db_lock,
        keys=gateway_keys,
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

# Still wide open, and deliberately NOT patched up here.
#
# Note what this does and does not mean now that F1 has added cookie
# authentication: a wildcard origin cannot be combined with credentialed
# requests - browsers refuse to send cookies to `Access-Control-Allow-Origin:
# *` unless Allow-Credentials is set, and the spec forbids setting both. So
# this configuration cannot currently leak an authenticated response
# cross-origin; it only permits unauthenticated reads, which is exactly the
# exposure F2's server-side scoping closes.
#
# The planned fix is architectural rather than configuration: F3 serves the
# built frontend from this same FastAPI app, making every request same-origin
# and this middleware unnecessary. See docs/FRONTEND_ARCHITECTURE.md 10.2.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(telemetry.router)
app.include_router(simulation.router)
app.include_router(audit.router)


@app.websocket("/ws/live")
async def ws_live(websocket: WebSocket):
    # Authenticated at the handshake, which is an ordinary HTTP GET upgrade
    # and therefore carries the session cookie like any other request (F2.3).
    user = ws_user(websocket)
    if user is None:
        # Closing *before* accept() makes Starlette reject the handshake
        # outright. Accepting first and then closing would look to a client
        # like a connection that worked and then died, which is
        # indistinguishable from a crash; this way "you are not signed in" is
        # unambiguous.
        await websocket.close(code=WS_POLICY_VIOLATION)
        return

    manager = websocket.app.state.ws_manager
    await manager.connect(websocket, user, websocket.cookies[SESSION_COOKIE])
    try:
        while True:
            # The dashboard doesn't send anything on this socket; receive()
            # just detects disconnect. Any inbound message is ignored.
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(websocket)
