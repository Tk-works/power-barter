"""
Manager audit-trail tests (F2.4).

The property under test throughout: a targeted read across a household
boundary leaves exactly one row, naming the right manager, action, node and
target household - and nothing else creates a row. "Nothing else" is as
important as the positive case, since an audit log that also fires on a
manager's own household, or on a member's own read, or on a denied 403
attempt, would bury the signal it exists to surface.
"""

from __future__ import annotations

import importlib

import pytest
from fastapi.testclient import TestClient

from backend.app.auth.password import hash_password
from backend.app.models import accounts, audit, db

PASSWORD = "correct-horse-battery-staple"


@pytest.fixture
def app_module(tmp_path, monkeypatch):
    monkeypatch.setenv("POWERBARTER_REPLAY", "0")
    monkeypatch.setenv("POWERBARTER_DB", str(tmp_path / "audit.db"))
    from backend.app import main as main_module
    importlib.reload(main_module)
    return main_module


@pytest.fixture
def client(app_module):
    with TestClient(app_module.app) as c:
        yield c


@pytest.fixture
def seeded(app_module, client):
    """membera/household A/node 1 with data; memberb/household B/node 2 with
    data; node 99 bound to nobody; one manager."""
    conn = app_module.app.state.conn
    ts = "2026-09-17T10:00:00+00:00"

    household_a = accounts.create_household(conn, "House A")
    accounts.create_user(conn, "membera", hash_password(PASSWORD), household_a)
    db.upsert_node(conn, 1, ts)
    accounts.bind_node(conn, 1, household_a)

    household_b = accounts.create_household(conn, "House B")
    accounts.create_user(conn, "memberb", hash_password(PASSWORD), household_b)
    db.upsert_node(conn, 2, ts)
    accounts.bind_node(conn, 2, household_b)

    db.upsert_node(conn, 99, ts)  # exists, bound to nobody

    manager_household = accounts.create_household(conn, "Management")
    accounts.create_user(conn, "manager1", hash_password(PASSWORD),
                          manager_household, role=db.ROLE_MANAGER)

    return {"household_a": household_a, "household_b": household_b,
            "manager_household": manager_household}


def login(client, username, password=PASSWORD):
    return client.post("/auth/login", json={"username": username, "password": password})


def reads(app_module):
    return audit.list_reads(app_module.app.state.conn)


# --- the core property -------------------------------------------------

def test_manager_reading_another_household_is_logged(app_module, client, seeded):
    login(client, "manager1")
    r = client.get("/telemetry/history", params={"node_id": 2})
    assert r.status_code == 200

    rows = reads(app_module)
    assert len(rows) == 1
    assert rows[0]["action"] == audit.ACTION_HISTORY
    assert rows[0]["node_id"] == 2
    assert rows[0]["target_household_id"] == seeded["household_b"]


def test_manager_reading_daily_totals_is_logged_with_correct_action(app_module, client, seeded):
    login(client, "manager1")
    r = client.get("/telemetry/daily", params={"node_id": 2})
    assert r.status_code == 200

    rows = reads(app_module)
    assert len(rows) == 1
    assert rows[0]["action"] == audit.ACTION_DAILY


def test_manager_reading_their_own_household_is_not_logged(app_module, client, seeded):
    """The manager's own household has no node bound in this fixture, so use
    a node that IS bound to the manager's household to prove the negative
    directly rather than by absence of setup."""
    conn = app_module.app.state.conn
    db.upsert_node(conn, 5, "2026-09-17T10:00:00+00:00")
    accounts.bind_node(conn, 5, seeded["manager_household"])

    login(client, "manager1")
    r = client.get("/telemetry/history", params={"node_id": 5})
    assert r.status_code == 200
    assert reads(app_module) == []


def test_member_reading_their_own_node_is_not_logged(app_module, client, seeded):
    login(client, "membera")
    r = client.get("/telemetry/history", params={"node_id": 1})
    assert r.status_code == 200
    assert reads(app_module) == []


def test_member_denied_read_is_not_logged(app_module, client, seeded):
    """A 403 is a security-monitoring concern (F1's login_attempts is that
    mechanism for authentication); this table is an accountability record
    for completed manager reads, a different question."""
    login(client, "membera")
    r = client.get("/telemetry/history", params={"node_id": 2})
    assert r.status_code == 403
    assert reads(app_module) == []


def test_manager_reading_unbound_node_is_logged_with_null_household(app_module, client, seeded):
    login(client, "manager1")
    r = client.get("/telemetry/history", params={"node_id": 99})
    assert r.status_code == 200

    rows = reads(app_module)
    assert len(rows) == 1
    assert rows[0]["node_id"] == 99
    assert rows[0]["target_household_id"] is None


# --- the manager-only endpoint ------------------------------------------

def test_member_cannot_reach_audit_endpoint(client, seeded):
    login(client, "membera")
    r = client.get("/audit/reads")
    assert r.status_code == 403


def test_unauthenticated_cannot_reach_audit_endpoint(client, seeded):
    r = client.get("/audit/reads")
    assert r.status_code == 401


def test_manager_can_read_the_audit_log(client, seeded):
    login(client, "manager1")
    client.get("/telemetry/history", params={"node_id": 2})  # generates one row

    r = client.get("/audit/reads")
    assert r.status_code == 200
    body = r.json()
    assert len(body) == 1
    assert body[0]["node_id"] == 2


# --- fail-closed ------------------------------------------------------------

def test_failed_audit_write_fails_the_request_rather_than_serving_data(
        client, seeded, monkeypatch):
    """
    Proves the deliberate absence of a try/except around record_read()'s
    call site actually behaves the way that absence is supposed to: if the
    audit write cannot happen, the read must not happen either.

    TestClient re-raises unhandled exceptions rather than turning them into
    a 500 response - that conversion is an ASGI server's job (uvicorn does
    it in a real deployment), not something to re-prove here. What this
    proves instead is the thing that actually matters: the exception
    propagates all the way out of get_history() uncaught, rather than being
    swallowed somewhere and the request continuing to return telemetry data
    regardless.
    """
    import sqlite3
    from backend.app.models import audit as audit_module

    def boom(*args, **kwargs):
        raise sqlite3.OperationalError("simulated audit write failure")

    monkeypatch.setattr(audit_module, "record_read", boom)

    login(client, "manager1")
    with pytest.raises(sqlite3.OperationalError):
        client.get("/telemetry/history", params={"node_id": 2})


# --- migration -------------------------------------------------------------

def test_migration_adds_manager_reads_to_a_v3_database(tmp_path):
    """A database stamped at schema v3 (pre-F2.4) gains manager_reads and
    reaches v4 on the next init_db() - same class of test as
    test_migrations.py, kept here since it is specific to this table."""
    path = str(tmp_path / "legacy.db")
    conn = db.get_connection(path)

    # Build a v3-shaped database directly, bypassing the current TABLES
    # constant (which already includes AUDIT_TABLES), to simulate a database
    # that predates this migration.
    conn.executescript(db.TABLES)
    conn.executescript(db.AUTH_TABLES)
    conn.execute("PRAGMA user_version = 3")
    conn.commit()
    conn.close()

    conn = db.get_connection(path)
    db.init_db(conn)

    assert db.schema_version(conn) == 4
    # Would raise sqlite3.OperationalError if the table were missing.
    conn.execute("SELECT * FROM manager_reads").fetchall()
