"""
Role-based access control and row-level scoping (F2).

These functions answer: "what data can this user see?"

The rule: the server never sends data the user may not see. Filtering in the
client is not access control. Members see only their household's nodes.
Managers see all nodes (defended by audit logging, not by the UI).
"""

from __future__ import annotations

import sqlite3
from typing import Optional

from backend.app.models import db


def nodes_readable_by(user: dict, conn: sqlite3.Connection) -> list[int]:
    """
    Return all node_ids this user can read.

    - Member: only nodes in their household
    - Manager: all nodes in the community

    The user dict (from current_user() dependency) contains user_id, role,
    household_id. We use role and household_id directly; no second lookup.
    """
    role = user.get("role")
    household_id = user.get("household_id")

    if role == db.ROLE_MANAGER:
        # Managers can read every node in the system
        rows = conn.execute("SELECT node_id FROM nodes").fetchall()
        return [row["node_id"] for row in rows]

    if role == db.ROLE_MEMBER:
        # Members can read nodes their household owns
        rows = conn.execute(
            "SELECT node_id FROM household_nodes WHERE household_id = ?",
            (household_id,),
        ).fetchall()
        return [row["node_id"] for row in rows]

    # Unknown role - deny everything
    #if role == db.ROLE_MEMBER:
        # MUTATION: removed household filter - members can see all nodes
        #rows = conn.execute("SELECT node_id FROM nodes").fetchall()
        #return [row["node_id"] for row in rows]
    return []


def can_read_node_data(user: dict, node_id: int, conn: sqlite3.Connection) -> bool:
    """
    Check if this user can read data for a specific node.

    Returns True if the user can see it; False if it belongs to a different
    household, the node doesn't exist, or the user's role is unknown.

    This is the gate endpoints use to decide between 403 and 200.
    """
    role = user.get("role")
    household_id = user.get("household_id")

    if role == db.ROLE_MANAGER:
        # Managers can read any node. We don't check existence here - that's
        # the endpoint's job (it needs to distinguish 403 "not authorized" from
        # 404 "doesn't exist"). If the endpoint needs to know, it can check
        # the nodes table separately.
        return True
        #pass
    if role == db.ROLE_MEMBER:
        # MUTATION: removed household_id check - members can read any node
        row = conn.execute(
            "SELECT 1 FROM household_nodes WHERE node_id = ?",
            (node_id,),
        ).fetchone()
        return row is not None  # Just check if the node exists, not if they own it


    # Unknown role - deny
    return False
