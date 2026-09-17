"""
Manager read audit trail (F2.4).

The accountability half of an access model documented in
FRONTEND_ARCHITECTURE.md 6.1: the manager has routine access to all
household data because restricting it at the UI level is unenforceable on
hardware they physically own, so the honest control is making that access
visible rather than pretending to gate it. This module records it; a
member-facing "who has looked at my data" view (F11) is what makes the
record actually matter to the people it protects.

Only reads that single out one household are recorded - see AUDIT_TABLES in
models/db.py for why /telemetry/latest and /ws/live (inherently
community-wide for a manager) are not. That is a real, stated limitation:
this table proves no *targeted historical query* went unlogged, not that no
observation occurred at all. A manager watching the live feed leaves no
targeted-query trail. Stated narrowly here rather than oversold.

Deliberately NOT inside scoping.can_read_node_data(): that function is a
predicate, called from every telemetry read including tests that run it
against a bare in-memory database with no interest in audit rows. A
predicate that writes to the database as a side effect is surprising and
would drag audit concerns into every one of those tests. Call sites invoke
record_read() explicitly, after authorization has already passed.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from typing import Optional

ACTION_HISTORY = "telemetry_history"
ACTION_DAILY = "telemetry_daily"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.isoformat()


def record_read(conn: sqlite3.Connection, manager_user_id: int, action: str,
                 node_id: int, target_household_id: Optional[int],
                 now: Optional[datetime] = None) -> dict:
    """
    Record one targeted read by a manager.

    Raises on a database error rather than swallowing it - deliberately no
    try/except here. The endpoints calling this do so with no exception
    handler around the call either, so a failed audit write fails the
    request instead of silently serving data that was never logged. For a
    table whose entire purpose is accountability, "could not record it, so
    did not serve it" is the only direction that keeps the guarantee real.
    """
    now = now or _now()
    cur = conn.execute(
        """INSERT INTO manager_reads
               (manager_user_id, action, node_id, target_household_id, at_utc)
           VALUES (?, ?, ?, ?, ?)""",
        (manager_user_id, action, node_id, target_household_id, _iso(now)),
    )
    conn.commit()
    return {
        "id": cur.lastrowid,
        "manager_user_id": manager_user_id,
        "action": action,
        "node_id": node_id,
        "target_household_id": target_household_id,
        "at_utc": _iso(now),
    }


def list_reads(conn: sqlite3.Connection, household_id: Optional[int] = None) -> list:
    """
    All recorded reads, newest first. Optional household_id filter is the
    access pattern F11's member-facing log needs ("reads of MY household") -
    built now so that view is a filter on an existing query, not a new one.
    """
    if household_id is None:
        cur = conn.execute("SELECT * FROM manager_reads ORDER BY id DESC")
    else:
        cur = conn.execute(
            "SELECT * FROM manager_reads WHERE target_household_id = ? ORDER BY id DESC",
            (household_id,),
        )
    return [dict(r) for r in cur.fetchall()]
