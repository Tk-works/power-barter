"""
Identity storage (F1): households, users, node ownership, sessions, and login
attempt history.

Kept separate from db.py, which holds the schema and the telemetry queries.
The split is the same one db.py already makes for its own reasons: these are
plain parameterised-SQL functions with no FastAPI dependency, so they are
testable on their own, and the module a reviewer opens to answer "how is a
session validated" is not the same 400-line module that answers "how is
telemetry stored".

Nothing here makes authorisation decisions. resolve_session() reports who a
request belongs to and which nodes that household owns; deciding what they may
then *see* is F2's job, deliberately kept separate so a failing scoping test
is unambiguously an authorisation bug rather than possibly an authentication
one.
"""

from __future__ import annotations

import hashlib
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Optional

from backend.app.models.db import ROLE_MEMBER, VALID_ROLES

# Session lifetime. Absolute expiry bounds the damage from a stolen cookie;
# the idle timeout logs out an unattended browser sooner. Both are enforced,
# and the shorter one wins - which is why last_seen_utc is tracked at all.
SESSION_LIFETIME = timedelta(hours=12)
SESSION_IDLE_TIMEOUT = timedelta(hours=2)

# Login throttling. Deliberately modest: the goal is to make online guessing
# impractical, not to hand an attacker a trivial way to lock a known user out
# of their own account by failing logins on purpose.
LOGIN_MAX_FAILURES = 5
LOGIN_WINDOW = timedelta(minutes=15)

SESSION_TOKEN_BYTES = 32


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.isoformat()


def _parse(value: str) -> datetime:
    """
    Parse a stored ISO timestamp back to an aware datetime.

    Comparisons are done on datetimes rather than on the ISO strings even
    though these strings happen to sort correctly: string ordering only holds
    while every writer uses an identical format, and a single row written with
    (say) a 'Z' suffix or without microseconds would compare wrongly and
    silently - as a session that never expires.
    """
    dt = datetime.fromisoformat(value)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def hash_session_token(token: str) -> str:
    """
    SHA-256 of the cookie token, which is what gets stored.

    A plain fast hash is correct here, unlike for passwords: the token is 32
    bytes from secrets.token_urlsafe, so it has ~256 bits of entropy and is
    not brute-forceable regardless of hashing speed. The slow, memory-hard
    treatment passwords need exists because humans choose guessable ones.
    Hashing at all is what stops a readable database file (see
    docs/FRONTEND_ARCHITECTURE.md 6.1) from being a set of working sessions.
    """
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


# --- Households ------------------------------------------------------------

def create_household(conn: sqlite3.Connection, name: str) -> int:
    cur = conn.execute(
        "INSERT INTO households (name, created_at_utc) VALUES (?, ?)",
        (name, _iso(_now())),
    )
    conn.commit()
    return cur.lastrowid


def get_household(conn: sqlite3.Connection, household_id: int) -> Optional[dict]:
    row = conn.execute(
        "SELECT * FROM households WHERE household_id = ?", (household_id,)
    ).fetchone()
    return dict(row) if row else None


def list_households(conn: sqlite3.Connection) -> list:
    return [dict(r) for r in
            conn.execute("SELECT * FROM households ORDER BY household_id")]


# --- Users -----------------------------------------------------------------

def create_user(conn: sqlite3.Connection, username: str, password_hash: str,
                household_id: int, role: str = ROLE_MEMBER) -> int:
    if role not in VALID_ROLES:
        raise ValueError(f"unknown role {role!r}; expected one of {VALID_ROLES}")
    cur = conn.execute(
        """INSERT INTO users (username, household_id, role, password_hash,
                              created_at_utc, disabled)
           VALUES (?, ?, ?, ?, ?, 0)""",
        (username, household_id, role, password_hash, _iso(_now())),
    )
    conn.commit()
    return cur.lastrowid


def get_user_by_username(conn: sqlite3.Connection, username: str) -> Optional[dict]:
    row = conn.execute(
        "SELECT * FROM users WHERE username = ?", (username,)
    ).fetchone()
    return dict(row) if row else None


def get_user(conn: sqlite3.Connection, user_id: int) -> Optional[dict]:
    row = conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
    return dict(row) if row else None


def update_password_hash(conn: sqlite3.Connection, user_id: int,
                          password_hash: str) -> None:
    conn.execute("UPDATE users SET password_hash = ? WHERE user_id = ?",
                  (password_hash, user_id))
    conn.commit()


def set_user_disabled(conn: sqlite3.Connection, user_id: int, disabled: bool) -> None:
    conn.execute("UPDATE users SET disabled = ? WHERE user_id = ?",
                  (int(disabled), user_id))
    conn.commit()


# --- Node ownership --------------------------------------------------------

def bind_node(conn: sqlite3.Connection, node_id: int, household_id: int) -> None:
    """
    Claim a node for a household. Re-binding an already-claimed node moves it,
    rather than failing: nodes genuinely do get reassigned between households
    during a deployment, and a hard failure would push people toward editing
    the table by hand.
    """
    conn.execute(
        """INSERT INTO household_nodes (node_id, household_id, bound_at_utc)
           VALUES (?, ?, ?)
           ON CONFLICT(node_id) DO UPDATE SET
               household_id = excluded.household_id,
               bound_at_utc = excluded.bound_at_utc""",
        (node_id, household_id, _iso(_now())),
    )
    conn.commit()


def nodes_for_household(conn: sqlite3.Connection, household_id: int) -> list:
    return [r["node_id"] for r in conn.execute(
        "SELECT node_id FROM household_nodes WHERE household_id = ? ORDER BY node_id",
        (household_id,),
    )]


def household_for_node(conn: sqlite3.Connection, node_id: int) -> Optional[int]:
    row = conn.execute(
        "SELECT household_id FROM household_nodes WHERE node_id = ?", (node_id,)
    ).fetchone()
    return row["household_id"] if row else None


# --- Login attempts --------------------------------------------------------

def record_login_attempt(conn: sqlite3.Connection, username: str, succeeded: bool,
                          when: Optional[datetime] = None) -> None:
    conn.execute(
        "INSERT INTO login_attempts (username, attempted_at_utc, succeeded) VALUES (?, ?, ?)",
        (username, _iso(when or _now()), int(succeeded)),
    )
    conn.commit()


def recent_failure_count(conn: sqlite3.Connection, username: str,
                          now: Optional[datetime] = None) -> int:
    """
    Failures within the window, counted only since the last success.

    Counting since the last success is what stops a user who logs in
    correctly from still being one typo away from a lockout caused by
    failures they already recovered from.
    """
    now = now or _now()
    cutoff = _iso(now - LOGIN_WINDOW)
    row = conn.execute(
        """SELECT COUNT(*) AS n FROM login_attempts
           WHERE username = ?
             AND attempted_at_utc >= ?
             AND succeeded = 0
             AND attempted_at_utc > COALESCE(
                 (SELECT MAX(attempted_at_utc) FROM login_attempts
                  WHERE username = ? AND succeeded = 1), '')""",
        (username, cutoff, username),
    ).fetchone()
    return row["n"]


def is_locked_out(conn: sqlite3.Connection, username: str,
                   now: Optional[datetime] = None) -> bool:
    return recent_failure_count(conn, username, now) >= LOGIN_MAX_FAILURES


# --- Sessions --------------------------------------------------------------

def create_session(conn: sqlite3.Connection, user_id: int,
                    now: Optional[datetime] = None) -> tuple:
    """
    Create a session and return (session_id, raw_token).

    The raw token is returned to the caller and never stored - only its hash
    is. This is the one moment it exists in the system, which is why it is
    returned rather than re-derivable: there is deliberately no way to look up
    an existing session's token later.

    `now` is injectable so expiry behaviour can be tested with controlled
    timestamps rather than by sleeping, which would make the suite slow and
    flaky for no gain in confidence.
    """
    now = now or _now()
    token = secrets.token_urlsafe(SESSION_TOKEN_BYTES)
    session_id = secrets.token_urlsafe(16)
    conn.execute(
        """INSERT INTO sessions (session_id, token_hash, user_id, created_at_utc,
                                 last_seen_utc, expires_at_utc, revoked)
           VALUES (?, ?, ?, ?, ?, ?, 0)""",
        (session_id, hash_session_token(token), user_id, _iso(now), _iso(now),
         _iso(now + SESSION_LIFETIME)),
    )
    conn.commit()
    return session_id, token


def resolve_session(conn: sqlite3.Connection, token: str,
                     now: Optional[datetime] = None) -> Optional[dict]:
    """
    Look up the user behind a session token, or None if the token is unknown,
    revoked, expired, idle too long, or belongs to a disabled account.

    All of those collapse to None on purpose: a caller learning *why*
    authentication failed learns something about which tokens exist.

    Touches last_seen_utc on success, which is what makes the idle timeout
    meaningful rather than decorative.
    """
    now = now or _now()
    row = conn.execute(
        """SELECT s.*, u.username, u.role, u.household_id, u.disabled
           FROM sessions s JOIN users u ON u.user_id = s.user_id
           WHERE s.token_hash = ?""",
        (hash_session_token(token),),
    ).fetchone()

    if row is None or row["revoked"] or row["disabled"]:
        return None
    if now >= _parse(row["expires_at_utc"]):
        return None
    if now - _parse(row["last_seen_utc"]) >= SESSION_IDLE_TIMEOUT:
        return None

    conn.execute("UPDATE sessions SET last_seen_utc = ? WHERE session_id = ?",
                  (_iso(now), row["session_id"]))
    conn.commit()

    return {
        "session_id": row["session_id"],
        "user_id": row["user_id"],
        "username": row["username"],
        "role": row["role"],
        "household_id": row["household_id"],
        "expires_at_utc": row["expires_at_utc"],
    }


def revoke_session(conn: sqlite3.Connection, session_id: str) -> None:
    conn.execute("UPDATE sessions SET revoked = 1 WHERE session_id = ?", (session_id,))
    conn.commit()


def revoke_all_sessions(conn: sqlite3.Connection, user_id: int) -> None:
    """Used after a password change: a credential change that left existing
    sessions alive would not actually evict anyone who had already logged in
    with the old password."""
    conn.execute("UPDATE sessions SET revoked = 1 WHERE user_id = ?", (user_id,))
    conn.commit()


def list_sessions(conn: sqlite3.Connection, user_id: int) -> list:
    """Active sessions for the 'your active sessions' view. Returns session_id
    (safe to show) and never token_hash."""
    return [dict(r) for r in conn.execute(
        """SELECT session_id, created_at_utc, last_seen_utc, expires_at_utc, revoked
           FROM sessions WHERE user_id = ? ORDER BY created_at_utc DESC""",
        (user_id,),
    )]


def purge_expired_sessions(conn: sqlite3.Connection,
                            now: Optional[datetime] = None) -> int:
    """Housekeeping. Expired rows are already rejected by resolve_session, so
    this is about not accumulating dead rows indefinitely, not about
    correctness."""
    cur = conn.execute("DELETE FROM sessions WHERE expires_at_utc < ?",
                        (_iso(now or _now()),))
    conn.commit()
    return cur.rowcount
