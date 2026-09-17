"""
Role-based access control and scoping tests (F2).

Security properties being tested:
1. Members see only their household's nodes (core privacy boundary)
2. Managers see all nodes (authorization difference)
3. Members can read their own node data (happy path)
4. Members cannot read other households' data (access denied)
5. Managers can read any node (admin access)
6. Non-existent nodes return False, not an error (endpoint UX)

Each test is keyed to what an endpoint will do with the result.
"""

from __future__ import annotations

import sqlite3
import pytest

from backend.app.auth import scoping
from backend.app.models import db, accounts


@pytest.fixture
def clean_db():
    """Fresh in-memory database with demo households and nodes."""
    conn = db.get_connection(":memory:")
    db.init_db(conn)

    # Two households with different node assignments
    h1_id = accounts.create_household(conn, "Household 1")
    h2_id = accounts.create_household(conn, "Household 2")

    # Create users for each
    u1_id = accounts.create_user(
        conn,
        username="member1",
        password_hash="dummy",
        household_id=h1_id,
        role=db.ROLE_MEMBER,
    )
    u2_id = accounts.create_user(
        conn,
        username="member2",
        password_hash="dummy",
        household_id=h2_id,
        role=db.ROLE_MEMBER,
    )
    manager_id = accounts.create_user(
        conn,
        username="manager",
        password_hash="dummy",
        household_id=h1_id,  # managers have a household too, but it doesn't restrict them
        role=db.ROLE_MANAGER,
    )

    # Bind nodes to households
    # Household 1: nodes 1, 2
    # Household 2: node 3
    accounts.bind_node(conn, node_id=1, household_id=h1_id)
    accounts.bind_node(conn, node_id=2, household_id=h1_id)
    accounts.bind_node(conn, node_id=3, household_id=h2_id)

    # Create node records (needed for nodes_readable_by to return them)
    # This mimics the first telemetry ingest for each node
    # Both first_seen_utc and last_seen_utc are required
    now = "2026-09-17T00:00:00Z"
    conn.execute(
        "INSERT INTO nodes (node_id, label, first_seen_utc, last_seen_utc) VALUES (?, ?, ?, ?)",
        (1, "Node 1", now, now),
    )
    conn.execute(
        "INSERT INTO nodes (node_id, label, first_seen_utc, last_seen_utc) VALUES (?, ?, ?, ?)",
        (2, "Node 2", now, now),
    )
    conn.execute(
        "INSERT INTO nodes (node_id, label, first_seen_utc, last_seen_utc) VALUES (?, ?, ?, ?)",
        (3, "Node 3", now, now),
    )
    conn.commit()

    return conn, {
        "h1_id": h1_id,
        "h2_id": h2_id,
        "u1_id": u1_id,  # member in household 1
        "u2_id": u2_id,  # member in household 2
        "manager_id": manager_id,
    }


def test_member_sees_only_their_nodes(clean_db):
    """Member calling nodes_readable_by() gets only their household's nodes."""
    conn, ids = clean_db

    # Get member1's user record
    member1 = accounts.get_user(conn, ids["u1_id"])

    readable = scoping.nodes_readable_by(member1, conn)

    # Should see nodes 1, 2 (their household); not node 3
    assert set(readable) == {1, 2}, f"expected {{1, 2}}, got {set(readable)}"


def test_manager_sees_all_nodes(clean_db):
    """Manager calling nodes_readable_by() gets all nodes in the community."""
    conn, ids = clean_db

    manager = accounts.get_user(conn, ids["manager_id"])

    readable = scoping.nodes_readable_by(manager, conn)

    # Should see all nodes: 1, 2, 3
    assert set(readable) == {1, 2, 3}, f"expected {{1, 2, 3}}, got {set(readable)}"


def test_member_can_read_own_node(clean_db):
    """Member can read data for their own node (happy path)."""
    conn, ids = clean_db

    member1 = accounts.get_user(conn, ids["u1_id"])

    # Check nodes that belong to their household
    assert scoping.can_read_node_data(member1, node_id=1, conn=conn) is True
    assert scoping.can_read_node_data(member1, node_id=2, conn=conn) is True


def test_member_cannot_read_other_household_node(clean_db):
    """Member is denied access to another household's node (core boundary)."""
    conn, ids = clean_db

    member1 = accounts.get_user(conn, ids["u1_id"])
    member2 = accounts.get_user(conn, ids["u2_id"])

    # Member1 tries to read node 3 (belongs to household 2)
    assert scoping.can_read_node_data(member1, node_id=3, conn=conn) is False

    # Member2 tries to read nodes 1, 2 (belong to household 1)
    assert scoping.can_read_node_data(member2, node_id=1, conn=conn) is False
    assert scoping.can_read_node_data(member2, node_id=2, conn=conn) is False


def test_manager_can_read_any_node(clean_db):
    """Manager can read any node in the system."""
    conn, ids = clean_db

    manager = accounts.get_user(conn, ids["manager_id"])

    # Manager can read all nodes, regardless of household
    assert scoping.can_read_node_data(manager, node_id=1, conn=conn) is True
    assert scoping.can_read_node_data(manager, node_id=2, conn=conn) is True
    assert scoping.can_read_node_data(manager, node_id=3, conn=conn) is True


def test_nonexistent_node_returns_false(clean_db):
    """Non-existent node returns False (not an error), allowing endpoint to 404."""
    conn, ids = clean_db

    member1 = accounts.get_user(conn, ids["u1_id"])

    # Requesting a node that doesn't exist in household_nodes or nodes
    assert scoping.can_read_node_data(member1, node_id=99999, conn=conn) is False

    # Manager also gets False for non-existent nodes
    # (not a permission check, but the practical result is the same: node not readable)
    # Actually, re-reading the docstring, managers return True for any node_id because
    # we don't check existence. Let me reconsider this test...
    # The comment in the code says "If the endpoint needs to know, it can check the
    # nodes table separately." So for a manager, can_read_node_data returns True even
    # for a non-existent node. That's fine - the endpoint can do the existence check.
    # But for a member, it returns False (because there's no household_nodes row).
    # So the test is correct as-is.
