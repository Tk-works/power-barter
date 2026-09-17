"""
WebSocket scoping tests (F2.3).

Two layers, for two different properties.

The HTTP-level tests drive a real TestClient through a real handshake, and
prove the filtering property end to end: a member receives their own node's
frames and not anyone else's.

The unit-level tests drive ConnectionManager directly with stub collaborators
and a fake clock, and prove the periodic session re-validation. Those cannot
reasonably be tested through HTTP - the real interval is 30 seconds, and a
test that sleeps for 30 seconds to prove a timer is a test nobody will run.
Injecting the clock is what makes the property testable at all, which is why
the constructor takes one.

On asserting a *negative*: "this subscriber received nothing" cannot be shown
by waiting, because waiting only ever proves nothing arrived *yet*, and the
longer the wait the slower and flakier the suite. Instead the tests ingest a
frame that must be filtered, then a frame that must arrive, and assert the
first message actually received is the second frame. If filtering were
broken, the forbidden frame would arrive first and the assertion fails
immediately, with no timeout anywhere.
"""

from __future__ import annotations

import asyncio
import importlib

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from backend.app.api.ws import WS_POLICY_VIOLATION, ConnectionManager
from backend.app.auth.password import hash_password
from backend.app.models import accounts, db
from backend.tests.conftest import make_frame

PASSWORD = "correct-horse-battery-staple"


@pytest.fixture
def app_module(tmp_path, monkeypatch):
    monkeypatch.setenv("POWERBARTER_REPLAY", "0")
    monkeypatch.setenv("POWERBARTER_DB", str(tmp_path / "ws.db"))
    from backend.app import main as main_module
    importlib.reload(main_module)
    return main_module


@pytest.fixture
def client(app_module):
    with TestClient(app_module.app) as c:
        yield c


@pytest.fixture
def seeded(app_module, client):
    """Node 1 -> household A (membera), node 2 -> household B (memberb),
    plus an unrestricted manager."""
    conn = app_module.app.state.conn
    ts = "2026-09-17T10:00:00+00:00"

    household_a = accounts.create_household(conn, "House A")
    accounts.create_user(conn, "membera", hash_password(PASSWORD), household_a)
    accounts.bind_node(conn, 1, household_a)

    household_b = accounts.create_household(conn, "House B")
    accounts.create_user(conn, "memberb", hash_password(PASSWORD), household_b)
    accounts.bind_node(conn, 2, household_b)

    manager_household = accounts.create_household(conn, "Management")
    accounts.create_user(conn, "manager1", hash_password(PASSWORD),
                          manager_household, role=db.ROLE_MANAGER)
    return {"household_a": household_a, "household_b": household_b}


def login(client, username, password=PASSWORD):
    return client.post("/auth/login", json={"username": username, "password": password})


def ingest(client, node_id, seq=0):
    return client.post("/ingest/frame", content=make_frame(node_id=node_id, seq=seq),
                        headers={"Content-Type": "application/octet-stream"})


# --- HTTP level: the filtering property ------------------------------------

def test_ws_rejects_unauthenticated_connection(client, seeded):
    """The gap F2.3 exists to close: before this, any caller could open the
    socket and watch every household's data stream past."""
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/live"):
            pass


def test_member_receives_frames_from_their_own_node(client, seeded):
    login(client, "membera")
    with client.websocket_connect("/ws/live") as ws:
        ingest(client, node_id=1)
        assert ws.receive_json()["node_id"] == 1


def test_member_does_not_receive_other_households_frames(client, seeded):
    """The core privacy property. Node 2's frame is ingested first; if it is
    not filtered it arrives first and this fails. See the module docstring on
    asserting negatives without timeouts."""
    login(client, "membera")
    with client.websocket_connect("/ws/live") as ws:
        ingest(client, node_id=2)  # household B - must be filtered out
        ingest(client, node_id=1)  # household A - must arrive
        assert ws.receive_json()["node_id"] == 1


def test_manager_receives_frames_from_every_household(client, seeded):
    login(client, "manager1")
    with client.websocket_connect("/ws/live") as ws:
        ingest(client, node_id=2)
        ingest(client, node_id=1)
        received = [ws.receive_json()["node_id"], ws.receive_json()["node_id"]]
    assert received == [2, 1]


def test_two_members_each_receive_only_their_own(app_module, seeded):
    """Two subscribers from different households, connected simultaneously,
    one frame each. A single-subscriber test would pass even if the filter
    compared the wrong side of the household check; this would not."""
    with TestClient(app_module.app) as ca, TestClient(app_module.app) as cb:
        login(ca, "membera")
        login(cb, "memberb")
        with ca.websocket_connect("/ws/live") as wsa, \
             cb.websocket_connect("/ws/live") as wsb:
            ingest(ca, node_id=2)  # household B's node
            ingest(ca, node_id=1)  # household A's node

            # A filtered out node 2, so the first thing it sees is node 1.
            assert wsa.receive_json()["node_id"] == 1
            # B filtered out node 1, so the only thing it sees is node 2.
            assert wsb.receive_json()["node_id"] == 2


# --- Unit level: session re-validation -------------------------------------

class FakeWS:
    """Minimal stand-in for a WebSocket: records what was sent and how it was
    closed, so ConnectionManager can be tested without a server."""

    def __init__(self) -> None:
        self.sent: list[dict] = []
        self.closed_with: int | None = None

    async def accept(self) -> None:
        pass

    async def send_json(self, message: dict) -> None:
        self.sent.append(message)

    async def close(self, code: int | None = None) -> None:
        self.closed_with = code


MEMBER_A = {"role": db.ROLE_MEMBER, "household_id": 1, "user_id": 1}
MANAGER = {"role": db.ROLE_MANAGER, "household_id": 9, "user_id": 2}


def make_manager(resolve_session, clock, *, owner=1, recheck=30.0):
    return ConnectionManager(
        household_for_node=lambda node_id: owner,
        resolve_session=resolve_session,
        clock=clock,
        recheck_seconds=recheck,
    )


def test_session_is_not_revalidated_before_the_interval():
    """Guards the timer itself. Without this, an implementation that
    re-validates on *every* frame would pass the revocation test below while
    silently costing a database query per subscriber per frame - the exact
    thing the inverted-lookup design exists to avoid."""
    calls = []
    now = [1000.0]

    def resolve(token):
        calls.append(token)
        return MEMBER_A

    mgr = make_manager(resolve, lambda: now[0])
    ws = FakeWS()
    asyncio.run(mgr.connect(ws, MEMBER_A, "tok"))

    now[0] += 29.0  # still inside the 30s window
    asyncio.run(mgr.broadcast({"node_id": 1}))

    assert calls == [], "session was re-checked before the interval elapsed"
    assert len(ws.sent) == 1


def test_session_is_revalidated_after_the_interval():
    calls = []
    now = [1000.0]

    def resolve(token):
        calls.append(token)
        return MEMBER_A

    mgr = make_manager(resolve, lambda: now[0])
    ws = FakeWS()
    asyncio.run(mgr.connect(ws, MEMBER_A, "tok"))

    now[0] += 31.0
    asyncio.run(mgr.broadcast({"node_id": 1}))

    assert calls == ["tok"]
    assert len(ws.sent) == 1


def test_revoked_session_stops_receiving_and_is_dropped():
    """The property this whole mechanism exists for: F1 made revocation
    immediate for HTTP, and a socket authenticated only at handshake would
    have quietly exempted itself from that."""
    now = [1000.0]
    mgr = make_manager(lambda token: None, lambda: now[0])  # session now invalid
    ws = FakeWS()
    asyncio.run(mgr.connect(ws, MEMBER_A, "tok"))

    now[0] += 31.0
    asyncio.run(mgr.broadcast({"node_id": 1}))

    assert ws.sent == [], "a revoked session still received live data"
    assert ws.closed_with == WS_POLICY_VIOLATION
    assert mgr.subscriber_count() == 0


def test_unowned_node_is_visible_only_to_managers():
    """A node bound to no household belongs to nobody, so no member has a
    claim on it - but a manager still needs to see it, since diagnosing an
    unbound node is exactly a manager's job."""
    member_mgr = ConnectionManager(household_for_node=lambda n: None,
                                    resolve_session=lambda t: MEMBER_A,
                                    clock=lambda: 0.0)
    member_ws = FakeWS()
    asyncio.run(member_mgr.connect(member_ws, MEMBER_A, "tok"))
    asyncio.run(member_mgr.broadcast({"node_id": 77}))
    assert member_ws.sent == []

    manager_mgr = ConnectionManager(household_for_node=lambda n: None,
                                     resolve_session=lambda t: MANAGER,
                                     clock=lambda: 0.0)
    manager_ws = FakeWS()
    asyncio.run(manager_mgr.connect(manager_ws, MANAGER, "tok"))
    asyncio.run(manager_mgr.broadcast({"node_id": 77}))
    assert len(manager_ws.sent) == 1
