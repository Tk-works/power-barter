"""
FastAPI dependencies for authentication (F1).

These answer "who is this request from". They do not answer "what may they
see" - that is F2, and keeping the two apart means a failing scoping test in
F2 cannot be confused with an authentication problem here.

`require_role` is defined now because the dependency shape belongs with the
rest of the auth wiring, but no route uses it until F2.
"""

from __future__ import annotations

from typing import Optional

from fastapi import Depends, HTTPException, Request, WebSocket

from backend.app.auth.service import CSRF_COOKIE, CSRF_HEADER, SESSION_COOKIE, csrf_ok
from backend.app.models import accounts
from backend.app.models.db import ROLE_MANAGER

# Methods that change state and therefore require a CSRF token. GET/HEAD/
# OPTIONS are excluded because they are supposed to be safe; a GET that
# mutates would be a design bug in its own right.
UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def _user_from_token(token: Optional[str], state) -> Optional[dict]:
    """
    The one place a session token becomes a user.

    Shared by the HTTP and WebSocket entry points below so both enforce
    exactly the same rules - revoked, expired, idle, disabled. Duplicating
    this check for WebSockets would mean two places to update when a rule
    changes, and the one that gets forgotten is a security hole rather than
    a bug.
    """
    if not token:
        return None
    with state.db_lock:
        return accounts.resolve_session(state.conn, token)


def current_user_optional(request: Request) -> Optional[dict]:
    """Resolve the session if there is a valid one, else None. Used by routes
    that behave differently when signed in but do not require it."""
    return _user_from_token(request.cookies.get(SESSION_COOKIE), request.app.state)


def ws_user(websocket: WebSocket) -> Optional[dict]:
    """
    Resolve the session behind a WebSocket handshake, or None (F2.3).

    Separate from current_user_optional() because a WebSocket is not a
    Request: it cannot carry an HTTPException, and its rejection path is a
    close frame rather than a status code. A WebSocket does happen to expose
    .cookies and .app, so the Request version would work here by
    duck-typing - but relying on two Starlette classes coincidentally having
    compatible shapes is the kind of coupling that breaks silently on a
    library upgrade, so the dependence is made explicit instead.

    The handshake is an ordinary HTTP GET upgrade, so the session cookie is
    sent exactly as it is for any other request. No separate WebSocket
    credential is needed or wanted.
    """
    return _user_from_token(websocket.cookies.get(SESSION_COOKIE), websocket.app.state)


def current_user(request: Request) -> dict:
    """
    Require a valid session, else 401.

    Every rejection reason - missing cookie, unknown token, revoked, expired,
    idle, disabled account - produces the same 401 with the same body, because
    distinguishing them tells an unauthenticated caller which tokens exist.
    """
    user = current_user_optional(request)
    if user is None:
        raise HTTPException(status_code=401, detail="authentication required")
    return user


def require_csrf(request: Request) -> None:
    """
    Enforce the double-submit CSRF token on state-changing requests.

    Applied as a route dependency rather than as global middleware so that
    /ingest/frame - which is machine-to-machine from the LoRa gateway and has
    no browser, no cookies and therefore no CSRF exposure - is not forced to
    carry a token it cannot sensibly obtain. That exemption is safe precisely
    because CSRF is an attack on *cookie* authentication; a request that
    authenticates some other way (F2 will give the gateway its own credential)
    is not vulnerable to it.
    """
    if request.method not in UNSAFE_METHODS:
        return
    if not csrf_ok(request.cookies.get(CSRF_COOKIE), request.headers.get(CSRF_HEADER)):
        raise HTTPException(status_code=403, detail="CSRF token missing or invalid")


def require_role(*roles: str):
    """
    Dependency factory: require the session's role to be one of `roles`.

    Not used by any route until F2. Defined here so the whole authentication
    surface is in one module, and so F2 is a matter of attaching it rather
    than of designing it under time pressure.
    """
    def dependency(user: dict = Depends(current_user)) -> dict:
        if user["role"] not in roles:
            # 403, not 404: the caller is authenticated, so hiding the
            # endpoint's existence buys nothing, and a clear refusal is more
            # useful than a misleading not-found.
            raise HTTPException(status_code=403, detail="insufficient permissions")
        return user
    return dependency


require_manager = require_role(ROLE_MANAGER)
