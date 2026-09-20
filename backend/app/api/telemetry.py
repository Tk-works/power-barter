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

from fastapi import APIRouter, Depends, HTTPException, Request

from backend.app.auth import scoping
from backend.app.auth.deps import current_user
from backend.app.models import accounts, audit, db
from backend.app.models.schemas import DailyEnergy, IngestResult, NodeSummary, TelemetryPoint
from gateway.packet import PacketError

router = APIRouter()


@router.get("/nodes", response_model=list[NodeSummary])
def get_nodes(request: Request, user: dict = Depends(current_user)):
    state = request.app.state
    with state.db_lock:
        rows = db.list_nodes(state.conn)
        readable = set(scoping.nodes_readable_by(user, state.conn))
    return [row for row in rows if row["node_id"] in readable]


@router.get("/telemetry/latest", response_model=list[TelemetryPoint])
def get_latest(request: Request, user: dict = Depends(current_user)):
    state = request.app.state
    with state.db_lock:
        rows = db.latest_per_node(state.conn)
        readable = set(scoping.nodes_readable_by(user, state.conn))
    return [row for row in rows if row["node_id"] in readable]


@router.get("/telemetry/history", response_model=list[TelemetryPoint])
def get_history(request: Request, node_id: int, since: Optional[str] = None, limit: int = 500,
                 user: dict = Depends(current_user)):
    state = request.app.state
    with state.db_lock:
        # Authorization runs before the query and before the existence check
        # below. An unauthorized caller must not be able to trigger a read of
        # data they cannot see (defense in depth), and checking this first -
        # rather than after a "not found" falls through - prevents node_id
        # enumeration: if authorization ran second, a member could tell "this
        # node exists" (404) from "this node exists and isn't mine" (403) by
        # probing node_ids, which leaks community topology to an
        # authenticated-but-unrelated member. can_read_node_data() already
        # returns False for a member's own non-existent node_id, so this
        # composes correctly with the 404 check below rather than needing to
        # special-case it.
        if not scoping.can_read_node_data(user, node_id, state.conn):
            raise HTTPException(403, "not authorized to read this node")

        # Audit only a manager reading OUTSIDE their own household - that is
        # the surveillance-shaped action (FRONTEND_ARCHITECTURE.md 6.1 /
        # AUDIT_TABLES in models/db.py). Logged before the read itself, not
        # only on a non-empty result: the manager directed a targeted query
        # at this specific household regardless of what came back, and
        # get_daily below has no "empty vs 404" distinction to key off
        # anyway - keeping the audit point identical in both endpoints is
        # simpler than making it depend on the read's outcome.
        # No try/except around this call - see audit.record_read()'s
        # docstring for why a failed audit write must fail the request.
        if user["role"] == db.ROLE_MANAGER:
            target_household_id = accounts.household_for_node(state.conn, node_id)
            if target_household_id != user["household_id"]:
                audit.record_read(state.conn, user["user_id"], audit.ACTION_HISTORY,
                                   node_id, target_household_id)

        rows = db.history(state.conn, node_id, since_utc=since, limit=limit, source=db.SOURCE_REAL)
        if not rows:
            # Distinguish "node exists with real data, but no rows in this range" from
            # "no such node or no real data from this node". Only reached once authorization
            # has already passed, so this 404 cannot itself be used to probe node existence.
            known = {n["node_id"] for n in db.list_nodes(state.conn, source=db.SOURCE_REAL)}
            if node_id not in known:
                raise HTTPException(404, f"unknown node_id {node_id} or no real data available")
    return rows


@router.get("/telemetry/daily", response_model=list[DailyEnergy])
def get_daily(request: Request, node_id: int, user: dict = Depends(current_user)):
    state = request.app.state
    with state.db_lock:
        if not scoping.can_read_node_data(user, node_id, state.conn):
            raise HTTPException(403, "not authorized to read this node")

        # See the matching comment in get_history() above - same audit rule,
        # same reasoning, kept identical between the two endpoints.
        if user["role"] == db.ROLE_MANAGER:
            target_household_id = accounts.household_for_node(state.conn, node_id)
            if target_household_id != user["household_id"]:
                audit.record_read(state.conn, user["user_id"], audit.ACTION_DAILY,
                                   node_id, target_household_id)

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
