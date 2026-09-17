"""
HTTP endpoint scoping tests (F2.2).

test_scoping.py proves the scoping.py helper functions are correct in
isolation. This file proves the four endpoints in api/telemetry.py actually
call them - that a real HTTP request from a real logged-in member is denied
another household's data, not just that the underlying function would deny
it if asked.

Continues test_auth_api.py's own note: "any test that a member cannot read
another household's telemetry... is F2." This is that file.
"""

from __future__ import annotations

import importlib

import pytest
from fastapi.testclient import TestClient

from backend.app.auth.password import hash_password
from backend.app.models import accounts, db
from backend.tests.conftest import make_telemetry

PASSWORD = "correct-horse-battery-staple"


@pytest.fixture
def app_module(tmp_path, monkeypatch):
    """On-disk database - lifespan opens the connection on a different thread
    than the test body, and an in-memory database is visible only to its
    creating connection (same reasoning as test_auth_api.py)."""
    monkeypatch.setenv("POWERBARTER_REPLAY", "0")
    monkeypatch.setenv("POWERBARTER_DB", str(tmp_path / "scoping.db"))
    from backend.app import main as main_module
    importlib.reload(main_module)
    return main_module


@pytest.fixture
def client(app_module):
    with TestClient(app_module.app) as c:
        yield c


@pytest.fixture
def seeded(app_module, client):
    """
    Two households, each with one transmitting node; a third node
    administratively bound to household A but never transmitted (proves the
    403-before-404 composition from the F2.2 design discussion); one manager.
    """
    conn = app_module.app.state.conn
    ts = "2026-09-17T10:00:00+00:00"

    household_a = accounts.create_household(conn, "House A")
    accounts.create_user(conn, "membera", hash_password(PASSWORD), household_a)
    db.upsert_node(conn, 1, ts)
    accounts.bind_node(conn, 1, household_a)
    db.insert_telemetry(conn, make_telemetry(node_id=1), None, ts)

    # Bound to household A administratively, but has never sent a frame - no
    # row in `nodes` yet. Same real-world scenario F1's dropped foreign key
    # was built for (provisioning happens before installation).
    accounts.bind_node(conn, 10, household_a)

    household_b = accounts.create_household(conn, "House B")
    accounts.create_user(conn, "memberb", hash_password(PASSWORD), household_b)
    db.upsert_node(conn, 2, ts)
    accounts.bind_node(conn, 2, household_b)
    db.insert_telemetry(conn, make_telemetry(node_id=2), None, ts)

    manager_household = accounts.create_household(conn, "Management")
    accounts.create_user(conn, "manager1", hash_password(PASSWORD),
                          manager_household, role=db.ROLE_MANAGER)

    return {"household_a": household_a, "household_b": household_b}


def login(client, username, password=PASSWORD):
    return client.post("/auth/login", json={"username": username, "password": password})


# --- /nodes ------------------------------------------------------------

def test_nodes_unauthenticated_returns_401(client, seeded):
    r = client.get("/nodes")
    assert r.status_code == 401


def test_nodes_member_sees_only_their_household(client, seeded):
    login(client, "membera")
    r = client.get("/nodes")
    assert r.status_code == 200
    node_ids = {row["node_id"] for row in r.json()}
    assert node_ids == {1}, f"expected {{1}}, got {node_ids}"


def test_nodes_manager_sees_all(client, seeded):
    login(client, "manager1")
    r = client.get("/nodes")
    assert r.status_code == 200
    node_ids = {row["node_id"] for row in r.json()}
    assert node_ids == {1, 2}, f"expected {{1, 2}}, got {node_ids}"


# --- /telemetry/latest ---------------------------------------------------

def test_latest_unauthenticated_returns_401(client, seeded):
    r = client.get("/telemetry/latest")
    assert r.status_code == 401


def test_latest_member_sees_only_their_node(client, seeded):
    login(client, "membera")
    r = client.get("/telemetry/latest")
    assert r.status_code == 200
    node_ids = {row["node_id"] for row in r.json()}
    assert node_ids == {1}, f"expected {{1}}, got {node_ids}"


def test_latest_manager_sees_all_nodes(client, seeded):
    login(client, "manager1")
    r = client.get("/telemetry/latest")
    assert r.status_code == 200
    node_ids = {row["node_id"] for row in r.json()}
    assert node_ids == {1, 2}, f"expected {{1, 2}}, got {node_ids}"


# --- /telemetry/history ---------------------------------------------------

def test_history_unauthenticated_returns_401(client, seeded):
    r = client.get("/telemetry/history", params={"node_id": 1})
    assert r.status_code == 401


def test_history_member_can_read_own_node(client, seeded):
    login(client, "membera")
    r = client.get("/telemetry/history", params={"node_id": 1})
    assert r.status_code == 200
    assert len(r.json()) == 1


def test_history_member_cannot_read_other_household_node(client, seeded):
    login(client, "membera")
    r = client.get("/telemetry/history", params={"node_id": 2})
    assert r.status_code == 403


def test_history_manager_can_read_any_node(client, seeded):
    login(client, "manager1")
    r = client.get("/telemetry/history", params={"node_id": 2})
    assert r.status_code == 200


def test_history_own_node_never_transmitted_returns_404_not_403(client, seeded):
    """The composition test from the design discussion: node 10 IS bound to
    household A, so authorization passes - but it has never sent a frame, so
    the existing 404 logic still correctly fires. If authorization and
    existence were checked in the wrong order, or if can_read_node_data()
    conflated 'not mine' with 'does not exist', this would come back 403
    instead, hiding the real reason (nothing has arrived yet) behind the
    wrong error."""
    login(client, "membera")
    r = client.get("/telemetry/history", params={"node_id": 10})
    assert r.status_code == 404


# --- /telemetry/daily ------------------------------------------------------

def test_daily_unauthenticated_returns_401(client, seeded):
    r = client.get("/telemetry/daily", params={"node_id": 1})
    assert r.status_code == 401


def test_daily_member_can_read_own_node(client, seeded):
    login(client, "membera")
    r = client.get("/telemetry/daily", params={"node_id": 1})
    assert r.status_code == 200


def test_daily_member_cannot_read_other_household_node(client, seeded):
    login(client, "membera")
    r = client.get("/telemetry/daily", params={"node_id": 2})
    assert r.status_code == 403


def test_daily_manager_can_read_any_node(client, seeded):
    login(client, "manager1")
    r = client.get("/telemetry/daily", params={"node_id": 2})
    assert r.status_code == 200
