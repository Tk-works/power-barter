"""
REST surface over the telemetry store.

Every route reaches app.state for the shared SQLite connection, the lock
that serialises access to it (sqlite3 connections opened with
check_same_thread=False are only safe under external serialisation - see
ingest/service.py), and the IngestService used both by /ingest/frame and by
the replay loop started in main.py's lifespan.
"""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException, Request

from backend.app.models import db
from backend.app.models.schemas import DailyEnergy, IngestResult, NodeSummary, TelemetryPoint
from gateway.packet import PacketError

router = APIRouter()


@router.get("/nodes", response_model=list[NodeSummary])
def get_nodes(request: Request):
    state = request.app.state
    with state.db_lock:
        return db.list_nodes(state.conn)


@router.get("/telemetry/latest", response_model=list[TelemetryPoint])
def get_latest(request: Request):
    state = request.app.state
    with state.db_lock:
        return db.latest_per_node(state.conn)


@router.get("/telemetry/history", response_model=list[TelemetryPoint])
def get_history(request: Request, node_id: int, since: Optional[str] = None, limit: int = 500):
    state = request.app.state
    with state.db_lock:
        rows = db.history(state.conn, node_id, since_utc=since, limit=limit)
    if not rows:
        # Distinguish "node exists, no data in range" from "no such node" -
        # the dashboard treats these differently (empty chart vs. an error).
        with state.db_lock:
            known = {n["node_id"] for n in db.list_nodes(state.conn)}
        if node_id not in known:
            raise HTTPException(404, f"unknown node_id {node_id}")
    return rows


@router.get("/telemetry/daily", response_model=list[DailyEnergy])
def get_daily(request: Request, node_id: int):
    state = request.app.state
    with state.db_lock:
        return db.daily_energy_totals(state.conn, node_id)


@router.post("/ingest/frame", response_model=IngestResult)
async def ingest_frame(request: Request):
    """
    Accepts one raw 36-byte packet as the request body
    (Content-Type: application/octet-stream). This is the endpoint a real
    LoRa gateway will eventually POST to; the replay generator (started in
    main.py) calls IngestService.ingest_frame() directly for the same
    effect without a network hop.
    """
    body = await request.body()
    try:
        # Anything arriving over this endpoint came from outside the process,
        # i.e. a gateway relaying a real node - so it is tagged SOURCE_REAL.
        # The replay loop bypasses HTTP entirely and tags itself synthetic.
        #
        # NOTE (F1/F2): this endpoint is currently unauthenticated, so the
        # "real" claim is only as trustworthy as network access to this host.
        # Authenticating the gateway is a prerequisite before this data is
        # presented to users as measured fact.
        row = await request.app.state.ingest.ingest_frame(body, source=db.SOURCE_REAL)
    except PacketError as exc:
        raise HTTPException(422, f"malformed frame: {exc}")
    return {"accepted": True, "telemetry": row}


@router.get("/health")
def health(request: Request):
    state = request.app.state
    with state.db_lock:
        version = db.schema_version(state.conn)
    return {
        "status": "ok",
        "decoder_stats": state.ingest.stats(),
        "replay_active": state.replay_task is not None and not state.replay_task.done(),
        # Exposed so "which schema is this database on" is answerable without
        # shell access to the file - it is the first question when a
        # migration is suspected of not having run.
        "schema_version": version,
    }
