"""
Authentication orchestration (F1): the login sequence, CSRF tokens, and the
cookie policy.

Split from models/accounts.py (storage) and api/auth.py (HTTP) so the security
decisions live in one readable place rather than being spread across a route
handler.
"""

from __future__ import annotations

import hmac
import logging
import secrets
import sqlite3
from datetime import datetime
from typing import Optional

from backend.app.auth import password as pw
from backend.app.models import accounts

log = logging.getLogger(__name__)

SESSION_COOKIE = "pb_session"
CSRF_COOKIE = "pb_csrf"
CSRF_HEADER = "X-CSRF-Token"

# Deliberately identical for every failure mode. An attacker must not be able
# to tell "no such user" from "wrong password" from "account disabled" - each
# distinction is a free username-enumeration oracle.
GENERIC_LOGIN_ERROR = "invalid username or password"
LOCKED_OUT_ERROR = ("too many failed attempts; try again later")


class LoginFailed(Exception):
    """Authentication failed. Carries a deliberately uninformative message."""

    def __init__(self, message: str = GENERIC_LOGIN_ERROR):
        super().__init__(message)
        self.message = message


class LockedOut(LoginFailed):
    """Throttled. Distinguished from LoginFailed only so the HTTP layer can
    return 429 rather than 401 - the *message* still reveals nothing about
    whether the account exists, because lockout is keyed on the submitted
    username whether or not it matches a real one."""

    def __init__(self):
        super().__init__(LOCKED_OUT_ERROR)


def new_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def csrf_ok(cookie_value: Optional[str], header_value: Optional[str]) -> bool:
    """
    Double-submit cookie check: a non-HttpOnly cookie is compared against a
    header the page must copy it into.

    Why this exists on top of SameSite=Strict, which already blocks
    cross-site form posts: SameSite is a browser-enforced policy, so it is one
    mechanism, in one place, that a future cookie-policy change (or an older
    browser) could weaken silently. The double-submit check is enforced by our
    own code and fails closed. Defence in depth is the whole argument - either
    alone would probably do.

    compare_digest rather than == for the same timing reason as password
    comparison.
    """
    if not cookie_value or not header_value:
        return False
    return hmac.compare_digest(cookie_value, header_value)


def authenticate(conn: sqlite3.Connection, username: str, password: str,
                  now: Optional[datetime] = None) -> dict:
    """
    Verify credentials and return the user row. Raises LoginFailed / LockedOut.

    The ordering here is the security-relevant part:

      1. Throttle check first, keyed on the submitted username. Checked even
         for usernames that do not exist, so that being throttled does not
         itself reveal that an account is real.
      2. Fetch the user. If absent, still run a real password verification
         against a dummy hash before failing. Without that, the unknown-user
         path returns in microseconds while the real path spends ~50ms in
         Argon2id, and an attacker enumerates valid usernames from response
         time alone. This is the single most commonly missed defence in
         hand-rolled login code.
      3. Disabled accounts fail *after* verification, for the same reason.
      4. On success, upgrade the stored hash if the algorithm or parameters
         have moved on - this is the only moment the plaintext exists, so it
         is the only moment a rehash is possible.
    """
    username = (username or "").strip()

    if accounts.is_locked_out(conn, username, now):
        accounts.record_login_attempt(conn, username, succeeded=False, when=now)
        raise LockedOut()

    user = accounts.get_user_by_username(conn, username)

    if user is None:
        pw.waste_time_like_a_real_verification()
        accounts.record_login_attempt(conn, username, succeeded=False, when=now)
        raise LoginFailed()

    try:
        ok = pw.verify_password(password, user["password_hash"])
    except pw.UnknownHashFormat:
        # Corrupt or unreadable hash is an operational fault, not a user
        # error. Logged loudly, reported to the user as an ordinary failure.
        log.error("user %s has an unreadable password hash", user["user_id"])
        accounts.record_login_attempt(conn, username, succeeded=False, when=now)
        raise LoginFailed()

    if not ok or user["disabled"]:
        accounts.record_login_attempt(conn, username, succeeded=False, when=now)
        raise LoginFailed()

    if pw.needs_rehash(user["password_hash"]):
        accounts.update_password_hash(conn, user["user_id"], pw.hash_password(password))
        log.info("upgraded password hash for user %s", user["user_id"])

    accounts.record_login_attempt(conn, username, succeeded=True, when=now)
    return user


def login(conn: sqlite3.Connection, username: str, password: str,
           now: Optional[datetime] = None) -> dict:
    """Authenticate and open a session. Returns everything the HTTP layer
    needs to set cookies."""
    user = authenticate(conn, username, password, now)
    session_id, token = accounts.create_session(conn, user["user_id"], now)
    return {
        "user": user,
        "session_id": session_id,
        "token": token,
        "csrf": new_csrf_token(),
    }


def cookie_kwargs(secure: bool) -> dict:
    """
    Cookie policy, in one place.

    httponly     - the session cookie is not readable by JavaScript, so an XSS
                   bug cannot exfiltrate it. This is the concrete reason the
                   project rejected the common JWT-in-localStorage pattern.
    samesite=strict - the browser will not attach it to cross-site requests,
                   which removes most CSRF exposure on its own.
    secure       - HTTPS only. Configurable because the lab/demo deployment is
                   plain HTTP on localhost, where a Secure cookie would simply
                   never be sent and nothing would work. It must be on for any
                   deployment reachable over a network - see the TLS item in
                   docs/FRONTEND_ARCHITECTURE.md 11.3.
    """
    return {"httponly": True, "samesite": "strict", "secure": secure, "path": "/"}
