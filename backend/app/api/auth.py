"""
Authentication endpoints (F1).

Cookie handling lives here; the security decisions behind it live in
backend/app/auth/service.py. No endpoint in this module returns a password
hash, a session token, or a token hash - the only moment a session token
exists in a response is as a Set-Cookie header on login.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from backend.app.auth import service
from backend.app.auth.deps import current_user, require_csrf
from backend.app.auth.password import hash_password, verify_password
from backend.app.models import accounts
from backend.app.models.schemas import (LoginRequest, PasswordChangeRequest,
                                         SessionSummary, UserProfile)

router = APIRouter(prefix="/auth", tags=["auth"])


def _set_session_cookies(response: Response, request: Request, token: str,
                          csrf: str) -> None:
    secure = request.app.state.settings.cookies_secure
    opts = service.cookie_kwargs(secure)
    response.set_cookie(service.SESSION_COOKIE, token, **opts)
    # The CSRF cookie is deliberately NOT httponly: the whole double-submit
    # pattern depends on the page's own JavaScript being able to read it and
    # copy it into a header. It carries no authority by itself - it is only
    # ever compared against the header - so exposing it to script costs
    # nothing that the session cookie's httponly flag is protecting.
    csrf_opts = dict(opts)
    csrf_opts["httponly"] = False
    response.set_cookie(service.CSRF_COOKIE, csrf, **csrf_opts)


@router.post("/login", response_model=UserProfile)
def login(payload: LoginRequest, request: Request, response: Response):
    state = request.app.state
    with state.db_lock:
        try:
            result = service.login(state.conn, payload.username, payload.password)
        except service.LockedOut as exc:
            # 429 rather than 401 so a legitimate user's client can tell "wait"
            # from "wrong password". The message still reveals nothing about
            # whether the account exists - lockout is keyed on the submitted
            # username either way.
            raise HTTPException(status_code=429, detail=exc.message)
        except service.LoginFailed as exc:
            raise HTTPException(status_code=401, detail=exc.message)

    _set_session_cookies(response, request, result["token"], result["csrf"])
    user = result["user"]
    return {
        "user_id": user["user_id"],
        "username": user["username"],
        "role": user["role"],
        "household_id": user["household_id"],
    }


@router.post("/logout", dependencies=[Depends(require_csrf)])
def logout(request: Request, response: Response, user: dict = Depends(current_user)):
    state = request.app.state
    with state.db_lock:
        accounts.revoke_session(state.conn, user["session_id"])
    # Revoked server-side *and* cleared client-side. Server-side revocation is
    # the part that actually matters: deleting the cookie alone would leave a
    # token that still works if it was captured.
    response.delete_cookie(service.SESSION_COOKIE, path="/")
    response.delete_cookie(service.CSRF_COOKIE, path="/")
    return {"logged_out": True}


@router.get("/me", response_model=UserProfile)
def me(request: Request, user: dict = Depends(current_user)):
    state = request.app.state
    with state.db_lock:
        nodes = accounts.nodes_for_household(state.conn, user["household_id"])
        household = accounts.get_household(state.conn, user["household_id"])
    return {
        "user_id": user["user_id"],
        "username": user["username"],
        "role": user["role"],
        "household_id": user["household_id"],
        "household_name": household["name"] if household else None,
        "node_ids": nodes,
    }


@router.get("/sessions", response_model=list[SessionSummary])
def sessions(request: Request, user: dict = Depends(current_user)):
    """The user's own sessions. A user can only ever list their own - there is
    no user_id parameter to tamper with."""
    state = request.app.state
    with state.db_lock:
        rows = accounts.list_sessions(state.conn, user["user_id"])
    return [
        {**r, "current": r["session_id"] == user["session_id"], "revoked": bool(r["revoked"])}
        for r in rows
    ]


@router.delete("/sessions/{session_id}", dependencies=[Depends(require_csrf)])
def revoke(session_id: str, request: Request, user: dict = Depends(current_user)):
    """
    Revoke one of the caller's own sessions.

    Ownership is verified against the caller's own session list rather than
    trusting the path parameter - otherwise any authenticated user could
    revoke anyone else's session by guessing or observing an id, which is a
    denial-of-service against other accounts.
    """
    state = request.app.state
    with state.db_lock:
        owned = {r["session_id"] for r in accounts.list_sessions(state.conn, user["user_id"])}
        if session_id not in owned:
            # 404 rather than 403: confirming that an id exists but belongs to
            # someone else is itself information.
            raise HTTPException(status_code=404, detail="no such session")
        accounts.revoke_session(state.conn, session_id)
    return {"revoked": session_id}


@router.post("/password", dependencies=[Depends(require_csrf)])
def change_password(payload: PasswordChangeRequest, request: Request,
                     response: Response, user: dict = Depends(current_user)):
    """
    Change the caller's password.

    Requires the current password even though the caller is already
    authenticated: it is what stops an unattended logged-in browser from being
    turned into a permanent account takeover.

    All sessions are revoked afterwards, including this one. A password change
    that left old sessions alive would not actually evict anyone who had
    already logged in with the old credential - which is usually the entire
    reason someone changes it.
    """
    state = request.app.state
    with state.db_lock:
        row = accounts.get_user(state.conn, user["user_id"])
        if not verify_password(payload.current_password, row["password_hash"]):
            raise HTTPException(status_code=401, detail="current password is incorrect")
        accounts.update_password_hash(state.conn, user["user_id"],
                                       hash_password(payload.new_password))
        accounts.revoke_all_sessions(state.conn, user["user_id"])

    response.delete_cookie(service.SESSION_COOKIE, path="/")
    response.delete_cookie(service.CSRF_COOKIE, path="/")
    return {"password_changed": True, "sessions_revoked": True}
