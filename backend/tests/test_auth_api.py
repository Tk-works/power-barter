"""
Authentication HTTP surface tests (F1).

These are the end-to-end checks: real app, real cookies, real routes. Several
of them are security assertions rather than feature assertions - they exist to
fail if a defence is removed, not to describe what the feature does.

Note deliberately absent: any test that a member cannot read another
household's telemetry. That is F2. F1 establishes *who* a request is from;
nothing is scoped yet, and pretending otherwise here would leave a gap when
F2's tests get written against an assumption already "covered".
"""

import importlib

import pytest
from fastapi.testclient import TestClient

from backend.app.auth import service
from backend.app.auth.password import hash_password
from backend.app.models import accounts, db

PASSWORD = "correct-horse-battery-staple"


@pytest.fixture
def app_module(tmp_path, monkeypatch):
    """On-disk database for the same reason test_api.py uses one: lifespan
    opens the connection on a different thread than the test body, and an
    in-memory SQLite database is visible only to its creating connection."""
    monkeypatch.setenv("POWERBARTER_REPLAY", "0")
    monkeypatch.setenv("POWERBARTER_DB", str(tmp_path / "auth.db"))
    from backend.app import main as main_module
    importlib.reload(main_module)
    return main_module


@pytest.fixture
def client(app_module):
    with TestClient(app_module.app) as c:
        yield c


@pytest.fixture
def seeded(app_module, client):
    """One member with a node, one manager. Created through the same storage
    functions the CLI uses."""
    conn = app_module.app.state.conn
    member_household = accounts.create_household(conn, "House 1")
    accounts.create_user(conn, "member1", hash_password(PASSWORD), member_household)
    db.upsert_node(conn, 1, "2026-09-16T10:00:00+00:00")
    accounts.bind_node(conn, 1, member_household)

    manager_household = accounts.create_household(conn, "Management")
    accounts.create_user(conn, "manager1", hash_password(PASSWORD),
                          manager_household, role=db.ROLE_MANAGER)
    return {"member_household": member_household, "manager_household": manager_household}


def login(client, username="member1", password=PASSWORD):
    return client.post("/auth/login", json={"username": username, "password": password})


def csrf_headers(client):
    """The double-submit pattern from the client's side: read the readable
    cookie, echo it in the header."""
    return {service.CSRF_HEADER: client.cookies.get(service.CSRF_COOKIE)}


# --- login -----------------------------------------------------------------

def test_login_succeeds_and_sets_both_cookies(client, seeded):
    r = login(client)
    assert r.status_code == 200
    body = r.json()
    assert body["username"] == "member1"
    assert body["role"] == db.ROLE_MEMBER
    assert service.SESSION_COOKIE in r.cookies
    assert service.CSRF_COOKIE in r.cookies


def test_session_cookie_is_httponly_and_samesite_strict(client, seeded):
    """
    The concrete reason the project rejected JWT-in-localStorage: HttpOnly
    means an XSS bug cannot read the session, and SameSite=Strict means the
    browser will not attach it to cross-site requests.

    Asserted on the raw Set-Cookie header because the cookie jar does not
    expose these attributes.
    """
    r = login(client)
    session_header = next(h for h in r.headers.get_list("set-cookie")
                          if h.startswith(service.SESSION_COOKIE))
    assert "HttpOnly" in session_header
    assert "SameSite=strict" in session_header.replace("SameSite=Strict", "SameSite=strict")


def test_csrf_cookie_is_deliberately_readable_by_script(client, seeded):
    """The inverse assertion, and it is intentional: the double-submit pattern
    requires the page to read this value and copy it into a header. It carries
    no authority alone - it is only ever compared against the header."""
    r = login(client)
    csrf_header = next(h for h in r.headers.get_list("set-cookie")
                       if h.startswith(service.CSRF_COOKIE))
    assert "HttpOnly" not in csrf_header


def test_login_response_never_contains_the_session_token(client, seeded):
    """The token belongs in Set-Cookie and nowhere else. A copy in the JSON
    body would be readable by script, defeating HttpOnly entirely."""
    r = login(client)
    token = r.cookies.get(service.SESSION_COOKIE)
    assert token and token not in r.text


def test_login_response_never_contains_a_password_hash(client, seeded):
    r = login(client)
    assert "argon2" not in r.text
    assert "password_hash" not in r.text


def test_wrong_password_is_rejected(client, seeded):
    assert login(client, password="wrong-password").status_code == 401


def test_unknown_user_and_wrong_password_are_indistinguishable(client, seeded):
    """
    Username enumeration. If these responses differed in status or body, an
    attacker could confirm which accounts exist before attacking them - which
    turns an unknown-username guess into a known-username password guess.
    """
    unknown = login(client, username="no-such-user", password="whatever")
    wrong = login(client, password="wrong-password")

    assert unknown.status_code == wrong.status_code == 401
    assert unknown.json() == wrong.json()


def test_disabled_account_cannot_log_in(client, seeded, app_module):
    conn = app_module.app.state.conn
    user = accounts.get_user_by_username(conn, "member1")
    accounts.set_user_disabled(conn, user["user_id"], True)
    assert login(client).status_code == 401


def test_repeated_failures_trip_the_lockout(client, seeded):
    """429 rather than 401 so a legitimate user can tell 'wait' from 'wrong
    password'. The body still says nothing about whether the account exists."""
    for _ in range(accounts.LOGIN_MAX_FAILURES):
        login(client, password="wrong-password")
    assert login(client, password="wrong-password").status_code == 429
    # Correct credentials are refused too while locked out - otherwise the
    # throttle would be trivially bypassed by the attacker's eventual hit.
    assert login(client).status_code == 429


def test_login_upgrades_a_legacy_password_hash(client, seeded, app_module):
    """
    Upgrade-on-login, end to end. A user stored with the fallback algorithm
    logs in successfully and their stored hash is rewritten with the preferred
    one - the mechanism that lets stored hashes migrate without a flag day.
    """
    conn = app_module.app.state.conn
    household = accounts.create_household(conn, "Legacy House")
    accounts.create_user(conn, "legacy", hash_password(PASSWORD, algorithm="pbkdf2-sha256"),
                          household)

    assert accounts.get_user_by_username(conn, "legacy")["password_hash"].startswith(
        "$pbkdf2-sha256$")

    assert login(client, username="legacy").status_code == 200

    assert accounts.get_user_by_username(conn, "legacy")["password_hash"].startswith(
        "$argon2id$")


# --- session use -----------------------------------------------------------

def test_me_requires_authentication(client, seeded):
    assert client.get("/auth/me").status_code == 401


def test_me_returns_the_caller_and_their_nodes(client, seeded):
    login(client)
    body = client.get("/auth/me").json()
    assert body["username"] == "member1"
    assert body["household_name"] == "House 1"
    assert body["node_ids"] == [1]


def test_logout_revokes_the_session_server_side(client, seeded):
    """
    Deleting the cookie is not enough on its own - a captured token would keep
    working. This asserts the server-side revocation by re-presenting the same
    token after logout.
    """
    login(client)
    token = client.cookies.get(service.SESSION_COOKIE)

    assert client.post("/auth/logout", headers=csrf_headers(client)).status_code == 200

    client.cookies.set(service.SESSION_COOKIE, token)
    assert client.get("/auth/me").status_code == 401


def test_sessions_list_shows_the_current_session_and_no_secrets(client, seeded):
    login(client)
    rows = client.get("/auth/sessions").json()
    assert len(rows) == 1
    assert rows[0]["current"] is True
    assert "token_hash" not in rows[0]


def test_a_user_cannot_revoke_another_users_session(client, seeded, app_module):
    """
    Ownership is checked against the caller's own session list rather than
    trusting the path parameter. Without that check, any authenticated user
    could log anyone else out by guessing an id - a denial of service against
    other accounts.

    404 rather than 403, because confirming an id exists but belongs to
    someone else is itself information.
    """
    conn = app_module.app.state.conn
    victim = accounts.get_user_by_username(conn, "manager1")
    victim_session, victim_token = accounts.create_session(conn, victim["user_id"])

    login(client)  # as member1
    r = client.delete(f"/auth/sessions/{victim_session}", headers=csrf_headers(client))

    assert r.status_code == 404
    assert accounts.resolve_session(conn, victim_token) is not None


# --- CSRF ------------------------------------------------------------------

def test_state_changing_request_without_a_csrf_header_is_rejected(client, seeded):
    login(client)
    assert client.post("/auth/logout").status_code == 403


def test_state_changing_request_with_a_mismatched_csrf_header_is_rejected(client, seeded):
    login(client)
    r = client.post("/auth/logout", headers={service.CSRF_HEADER: "not-the-token"})
    assert r.status_code == 403


def test_safe_methods_do_not_require_a_csrf_token(client, seeded):
    """GET is exempt because it is supposed to be side-effect free. A GET that
    mutated would be a design bug independent of CSRF."""
    login(client)
    assert client.get("/auth/me").status_code == 200


def test_ingest_endpoint_is_exempt_from_csrf(client, seeded):
    """
    The LoRa gateway is machine-to-machine: no browser, no cookies, therefore
    no CSRF exposure - CSRF is an attack on cookie authentication specifically.
    Forcing a token here would make the endpoint impossible to call from the
    gateway for no security gain.

    This test also documents that the endpoint remains unauthenticated, which
    is a known F2 gap rather than an oversight.
    """
    from backend.tests.conftest import make_frame
    r = client.post("/ingest/frame", content=make_frame(node_id=1, seq=0))
    assert r.status_code == 200


# --- password change -------------------------------------------------------

def test_password_change_requires_the_current_password(client, seeded):
    """Being logged in is not sufficient. This is what stops an unattended
    logged-in browser from becoming a permanent account takeover."""
    login(client)
    r = client.post("/auth/password",
                    json={"current_password": "wrong", "new_password": "a-new-long-password"},
                    headers=csrf_headers(client))
    assert r.status_code == 401


def test_password_change_revokes_every_session_including_the_current_one(client, seeded, app_module):
    """A password change that left old sessions alive would not evict anyone
    who had already logged in with the old credential - usually the entire
    reason for changing it."""
    conn = app_module.app.state.conn
    user = accounts.get_user_by_username(conn, "member1")
    _, other_token = accounts.create_session(conn, user["user_id"])

    login(client)
    r = client.post("/auth/password",
                    json={"current_password": PASSWORD,
                          "new_password": "an-entirely-new-password"},
                    headers=csrf_headers(client))
    assert r.status_code == 200

    assert accounts.resolve_session(conn, other_token) is None
    assert client.get("/auth/me").status_code == 401
    assert login(client, password="an-entirely-new-password").status_code == 200


def test_short_new_password_is_rejected_by_the_schema(client, seeded):
    """Length floor only - NIST SP 800-63B advises against composition rules,
    which push users toward predictable substitutions without adding entropy."""
    login(client)
    r = client.post("/auth/password",
                    json={"current_password": PASSWORD, "new_password": "short"},
                    headers=csrf_headers(client))
    assert r.status_code == 422
