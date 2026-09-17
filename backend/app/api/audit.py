"""
Manager audit-trail endpoint (F2.4).

Manager-only by design - the whole point is showing a manager their own
recorded cross-household reads. A member-facing "who has read MY data" view
is F11, filtered by household_id rather than exposing this route to members.

This also discharges require_role/require_manager, defined in F1's deps.py
and explicitly unused until F2 ("no route uses it until F2" - see that
module's docstring), and makes the F2 acceptance criterion "a member cannot
reach manager-only endpoints" testable for the first time: no manager-only
route existed anywhere in the system before this one.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from backend.app.auth.deps import require_manager
from backend.app.models import audit

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("/reads")
def list_reads(request: Request, user: dict = Depends(require_manager)):
    state = request.app.state
    with state.db_lock:
        return audit.list_reads(state.conn)
