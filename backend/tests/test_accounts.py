"""
Identity storage and session lifecycle tests (F1).

Time is injected rather than slept through: every expiry test passes an
explicit `now`, so the suite stays fast and deterministic. A test that slept
for the real idle timeout would take two hours; one that slept for a shortened
timeout would be testing a configuration nothing ships with.
"""

from datetime import timedelta

import pytest

from backend.app.auth.password import hash_password
from backend.app.models import accounts, db


def new_conn():
    conn = db.get_connection(":memory:")
    db.init_db(conn)
    return conn


def make_user(conn, username="tk", household="House 1", role=db.ROLE_MEMBER,
               password="correct-horse-battery"):
    household_id = accounts.create_household(conn, household)
    user_id = accounts.create_user(conn, username, hash_password(password),
                                    household_id, role=role)
    return user_id, household_id


# --- households and users --------------------------------------------------

def test_user_is_created_and_found_by_username():
    conn = new_conn()
    user_id, household_id = make_user(conn)
    found = accounts.get_user_by_username(conn, "tk")
    assert found["user_id"] == user_id
    assert found["household_id"] == household_id
    assert found["role"] == db.ROLE_MEMBER


def test_username_lookup_is_case_insensitive():
    """COLLATE NOCASE on the column. Without it, 'TK' and 'tk' become two
    accounts, and a user who capitalises their name gets a failed login that
    looks exactly like a wrong password."""
    conn = new_conn()
    make_user(conn, username="tk")
    assert accounts.get_user_by_username(conn, "TK") is not None
    assert accounts.get_user_by_username(conn, "Tk") is not None


def test_duplicate_username_is_rejected_by_the_schema():
    conn = new_conn()
    _, household_id = make_user(conn, username="tk")
    import sqlite3
    with pytest.raises(sqlite3.IntegrityError):
        accounts.create_user(conn, "TK", hash_password("x"), household_id)


def test_unknown_role_is_rejected():
    conn = new_conn()
    household_id = accounts.create_household(conn, "House 1")
    with pytest.raises(ValueError, match="unknown role"):
        accounts.create_user(conn, "tk", hash_password("x"), household_id,
                              role="administrator")


def test_many_users_can_share_one_household():
    """The ownership model chosen with tk: two people in one home get separate
    logins over the same household and its nodes, so revoking one does not
    lock out the other."""
    conn = new_conn()
    _, household_id = make_user(conn, username="tk")
    second = accounts.create_user(conn, "partner", hash_password("y"), household_id)

    accounts.bind_node(conn, 1, household_id)
    assert accounts.nodes_for_household(conn, household_id) == [1]
    assert accounts.get_user(conn, second)["household_id"] == household_id


# --- node ownership --------------------------------------------------------

def test_node_binding_resolves_both_directions():
    conn = new_conn()
    _, household_id = make_user(conn)
    accounts.bind_node(conn, 7, household_id)
    assert accounts.nodes_for_household(conn, household_id) == [7]
    assert accounts.household_for_node(conn, 7) == household_id


def test_a_node_belongs_to_exactly_one_household():
    """node_id is the primary key of household_nodes, so the schema itself
    prevents two households claiming one node - which would make 'my energy'
    ambiguous the moment F2 starts scoping on it. Re-binding moves it."""
    conn = new_conn()
    _, first = make_user(conn, username="a", household="House A")
    second = accounts.create_household(conn, "House B")

    accounts.bind_node(conn, 3, first)
    accounts.bind_node(conn, 3, second)  # moves, does not duplicate

    assert accounts.household_for_node(conn, 3) == second
    assert accounts.nodes_for_household(conn, first) == []
    assert accounts.nodes_for_household(conn, second) == [3]


def test_household_with_no_nodes_returns_empty_not_error():
    conn = new_conn()
    _, household_id = make_user(conn)
    assert accounts.nodes_for_household(conn, household_id) == []


# --- sessions --------------------------------------------------------------

def test_session_resolves_to_its_user():
    conn = new_conn()
    user_id, household_id = make_user(conn)
    session_id, token = accounts.create_session(conn, user_id)

    resolved = accounts.resolve_session(conn, token)
    assert resolved["user_id"] == user_id
    assert resolved["username"] == "tk"
    assert resolved["household_id"] == household_id
    assert resolved["session_id"] == session_id


def test_raw_session_token_is_never_stored_anywhere_in_the_database():
    """
    The security property behind hashing session tokens: per
    docs/FRONTEND_ARCHITECTURE.md 6.1 the manager can read this database file
    directly, so a stored raw token would be a ready-to-use session for every
    logged-in user.

    Scans every text value in every table rather than just the sessions table,
    so the test still holds if a future change starts logging tokens somewhere
    else - which is exactly how this kind of leak usually happens.
    """
    conn = new_conn()
    user_id, _ = make_user(conn)
    _, token = accounts.create_session(conn, user_id)

    tables = [r["name"] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'")]
    for table in tables:
        for row in conn.execute(f"SELECT * FROM {table}"):
            for value in tuple(row):
                if isinstance(value, str):
                    assert token not in value, f"raw session token found in {table}"


def test_unknown_token_resolves_to_none():
    conn = new_conn()
    make_user(conn)
    assert accounts.resolve_session(conn, "not-a-real-token") is None


def test_revoked_session_stops_resolving():
    conn = new_conn()
    user_id, _ = make_user(conn)
    session_id, token = accounts.create_session(conn, user_id)
    accounts.revoke_session(conn, session_id)
    assert accounts.resolve_session(conn, token) is None


def test_absolute_lifetime_cannot_be_extended_by_staying_active():
    """
    The reason both bounds exist. Continuous activity keeps refreshing the
    idle timeout, so without an absolute lifetime a session would live
    forever - and a stolen cookie with it. Here the session is kept
    deliberately active right up to the lifetime and must still expire.

    Written this way after the first version of this test failed: it jumped
    straight to lifetime-minus-one-second with no intervening activity, so the
    session was already idle-expired hours earlier and the test proved nothing
    about the absolute bound. The failure was correct and the test was wrong.
    """
    conn = new_conn()
    user_id, _ = make_user(conn)
    start = accounts._now()
    _, token = accounts.create_session(conn, user_id, now=start)

    # Stay active: resolve repeatedly at intervals shorter than the idle
    # timeout, so last_seen_utc keeps moving forward.
    step = accounts.SESSION_IDLE_TIMEOUT - timedelta(minutes=5)
    t = start
    while t + step < start + accounts.SESSION_LIFETIME:
        t += step
        assert accounts.resolve_session(conn, token, now=t) is not None, (
            f"active session unexpectedly rejected at {t - start} after creation"
        )

    # Still active, still inside the idle window - but past the absolute bound.
    past_lifetime = start + accounts.SESSION_LIFETIME + timedelta(seconds=1)
    assert past_lifetime - t < accounts.SESSION_IDLE_TIMEOUT
    assert accounts.resolve_session(conn, token, now=past_lifetime) is None


def test_session_expires_after_the_idle_timeout_even_within_its_lifetime():
    """The idle timeout is the shorter of the two bounds and must win. If only
    absolute expiry were enforced, an unattended browser would stay logged in
    for the full lifetime."""
    conn = new_conn()
    user_id, _ = make_user(conn)
    start = accounts._now()
    _, token = accounts.create_session(conn, user_id, now=start)

    idle = start + accounts.SESSION_IDLE_TIMEOUT + timedelta(minutes=1)
    assert idle < start + accounts.SESSION_LIFETIME  # still inside absolute expiry
    assert accounts.resolve_session(conn, token, now=idle) is None


def test_activity_refreshes_the_idle_timeout():
    """last_seen_utc is touched on every successful resolve, which is what
    makes the idle timeout mean 'idle' rather than 'logged in a while ago'."""
    conn = new_conn()
    user_id, _ = make_user(conn)
    start = accounts._now()
    _, token = accounts.create_session(conn, user_id, now=start)

    mid = start + accounts.SESSION_IDLE_TIMEOUT - timedelta(minutes=5)
    assert accounts.resolve_session(conn, token, now=mid) is not None

    # Would have been idle-expired measured from `start`, but not from `mid`.
    later = mid + accounts.SESSION_IDLE_TIMEOUT - timedelta(minutes=5)
    assert accounts.resolve_session(conn, token, now=later) is not None


def test_disabled_account_cannot_use_an_existing_session():
    """Disabling an account must take effect immediately, not at next login -
    otherwise a suspended member keeps full access until their session
    happens to expire."""
    conn = new_conn()
    user_id, _ = make_user(conn)
    _, token = accounts.create_session(conn, user_id)
    assert accounts.resolve_session(conn, token) is not None

    accounts.set_user_disabled(conn, user_id, True)
    assert accounts.resolve_session(conn, token) is None


def test_revoke_all_sessions_ends_every_session_for_that_user():
    conn = new_conn()
    user_id, _ = make_user(conn)
    _, token_a = accounts.create_session(conn, user_id)
    _, token_b = accounts.create_session(conn, user_id)

    accounts.revoke_all_sessions(conn, user_id)

    assert accounts.resolve_session(conn, token_a) is None
    assert accounts.resolve_session(conn, token_b) is None


def test_revoking_one_users_sessions_leaves_another_users_alone():
    conn = new_conn()
    user_a, household = make_user(conn, username="a")
    user_b = accounts.create_user(conn, "b", hash_password("x"), household)
    _, token_a = accounts.create_session(conn, user_a)
    _, token_b = accounts.create_session(conn, user_b)

    accounts.revoke_all_sessions(conn, user_a)

    assert accounts.resolve_session(conn, token_a) is None
    assert accounts.resolve_session(conn, token_b) is not None


def test_session_list_never_exposes_the_token_hash():
    """The 'your active sessions' view returns session_id, which is safe to
    display, and must not leak the material that authenticates a session."""
    conn = new_conn()
    user_id, _ = make_user(conn)
    accounts.create_session(conn, user_id)
    rows = accounts.list_sessions(conn, user_id)
    assert rows and "token_hash" not in rows[0]


def test_purge_removes_only_expired_sessions():
    conn = new_conn()
    user_id, _ = make_user(conn)
    start = accounts._now()
    _, live = accounts.create_session(conn, user_id, now=start)

    removed = accounts.purge_expired_sessions(
        conn, now=start + accounts.SESSION_LIFETIME - timedelta(minutes=1))
    assert removed == 0
    assert accounts.resolve_session(conn, live, now=start + timedelta(minutes=1))


# --- login throttling ------------------------------------------------------

def test_lockout_trips_after_the_configured_failure_count():
    conn = new_conn()
    make_user(conn)
    now = accounts._now()

    for _ in range(accounts.LOGIN_MAX_FAILURES - 1):
        accounts.record_login_attempt(conn, "tk", succeeded=False, when=now)
    assert accounts.is_locked_out(conn, "tk", now) is False

    accounts.record_login_attempt(conn, "tk", succeeded=False, when=now)
    assert accounts.is_locked_out(conn, "tk", now) is True


def test_failures_outside_the_window_do_not_count():
    conn = new_conn()
    make_user(conn)
    now = accounts._now()
    old = now - accounts.LOGIN_WINDOW - timedelta(minutes=1)

    for _ in range(accounts.LOGIN_MAX_FAILURES + 3):
        accounts.record_login_attempt(conn, "tk", succeeded=False, when=old)

    assert accounts.is_locked_out(conn, "tk", now) is False


def test_a_successful_login_clears_accumulated_failures():
    """Counting only since the last success stops a user who has already
    recovered from being one typo away from a lockout."""
    conn = new_conn()
    make_user(conn)
    now = accounts._now()

    for _ in range(accounts.LOGIN_MAX_FAILURES - 1):
        accounts.record_login_attempt(conn, "tk", succeeded=False, when=now)
    accounts.record_login_attempt(conn, "tk", succeeded=True,
                                   when=now + timedelta(seconds=1))

    assert accounts.recent_failure_count(conn, "tk", now + timedelta(seconds=2)) == 0
    assert accounts.is_locked_out(conn, "tk", now + timedelta(seconds=2)) is False


def test_throttling_applies_to_usernames_that_do_not_exist():
    """Keyed on the submitted username whether or not it matches a real
    account - otherwise 'this one got throttled' is itself a signal that the
    account exists."""
    conn = new_conn()
    now = accounts._now()
    for _ in range(accounts.LOGIN_MAX_FAILURES):
        accounts.record_login_attempt(conn, "does-not-exist", succeeded=False, when=now)
    assert accounts.is_locked_out(conn, "does-not-exist", now) is True
