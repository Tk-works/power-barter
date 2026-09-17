import importlib
import os

import pytest
from fastapi.testclient import TestClient

from backend.app.auth.password import hash_password
from backend.app.models import accounts, db
from backend.tests.conftest import make_frame

PASSWORD = "correct-horse-battery-staple"


@pytest.fixture
def client(tmp_path, monkeypatch):
    """
    Replay disabled and a fresh on-disk DB per test (":memory:" can't be used
    here - lifespan opens the connection in a different thread than the test
    body runs in, and an in-memory SQLite DB is only visible to the
    connection that created it). backend.app.main is reloaded so its
    lifespan closure picks up these env vars rather than ones cached from
    an earlier test's import.

    Logged in as a manager (F2.2): /nodes, /telemetry/latest and
    /telemetry/history now require authentication, since those are exactly
    the endpoints F2.2 scoped. This file tests the ingest -> API pipeline
    (does a posted frame show up correctly), not household scoping - that
    has its own dedicated backend/tests/test_telemetry_scoping.py - so a
    manager account (unrestricted reads) keeps these tests about what they
    were always about, rather than needing every ingested test node bound to
    a specific household it was never testing in the first place.
    """
    monkeypatch.setenv("POWERBARTER_REPLAY", "0")
    monkeypatch.setenv("POWERBARTER_DB", str(tmp_path / "test.db"))
    from backend.app import main as main_module
    importlib.reload(main_module)
    with TestClient(main_module.app) as c:
        household_id = accounts.create_household(main_module.app.state.conn, "Management")
        accounts.create_user(main_module.app.state.conn, "manager", hash_password(PASSWORD),
                              household_id, role=db.ROLE_MANAGER)
        r = c.post("/auth/login", json={"username": "manager", "password": PASSWORD})
        assert r.status_code == 200, f"test fixture login failed: {r.status_code} {r.text}"
        yield c


def test_health_ok(client):
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["replay_active"] is False


def test_nodes_empty_initially(client):
    r = client.get("/nodes")
    assert r.status_code == 200
    assert r.json() == []


def test_ingest_frame_then_visible_in_latest_and_history(client):
    frame = make_frame(node_id=1, seq=0, uptime_s=0)
    r = client.post("/ingest/frame", content=frame,
                     headers={"Content-Type": "application/octet-stream"})
    assert r.status_code == 200
    assert r.json()["accepted"] is True

    r = client.get("/nodes")
    assert [n["node_id"] for n in r.json()] == [1]

    r = client.get("/telemetry/latest")
    assert len(r.json()) == 1
    assert r.json()[0]["node_id"] == 1

    r = client.get("/telemetry/history", params={"node_id": 1})
    assert len(r.json()) == 1


def test_ingest_malformed_frame_returns_422(client):
    r = client.post("/ingest/frame", content=b"too-short",
                     headers={"Content-Type": "application/octet-stream"})
    assert r.status_code == 422


def test_history_for_unknown_node_returns_404(client):
    r = client.get("/telemetry/history", params={"node_id": 999})
    assert r.status_code == 404


def test_history_for_known_node_with_no_data_in_range_is_empty_not_404(client):
    client.post("/ingest/frame", content=make_frame(node_id=1, seq=0),
                headers={"Content-Type": "application/octet-stream"})
    r = client.get("/telemetry/history", params={"node_id": 1, "since": "2099-01-01T00:00:00"})
    assert r.status_code == 200
    assert r.json() == []


def test_simulation_phase3_returns_records(client):
    r = client.get("/simulation/phase3")
    assert r.status_code == 200
    rows = r.json()
    assert len(rows) > 0
    assert "n_households" in rows[0]


def test_simulation_unknown_phase_404(client):
    r = client.get("/simulation/not-a-real-phase")
    assert r.status_code == 404


def test_websocket_receives_broadcast_on_ingest(client):
    with client.websocket_connect("/ws/live") as ws:
        client.post("/ingest/frame", content=make_frame(node_id=3, seq=0),
                     headers={"Content-Type": "application/octet-stream"})
        message = ws.receive_json()
        assert message["node_id"] == 3
