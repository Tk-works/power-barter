"""
WebSocket fan-out for live telemetry, scoped per subscriber (F2.3).

Before F2.3 this was deliberately dumb: a set of open sockets and a
broadcast() that wrote the same reading to all of them. That was the right
shape while the system had no users, and became the last wide-open read path
once F2.2 scoped the REST endpoints - a member who could no longer fetch
another household's data from /telemetry/latest could still open this socket
and watch it stream past.

Two decisions shape what follows.

**Filtering is inverted relative to the obvious implementation.** The obvious
version asks, for each subscriber, "which nodes may this user read?" - one
database query per subscriber per frame. Instead, each broadcast carries
exactly one node_id, so this asks "which household owns *this* node?" once,
then tests each subscriber with an in-memory comparison against data already
in their session. One query per frame regardless of how many people are
connected.

Caching that node -> household map was considered and rejected. Bindings
change almost never, so a cache would almost always be right - but the two
staleness directions are not symmetric. A cache missing a newly-bound node
means someone briefly cannot see data they are entitled to: an annoyance. A
cache still holding a *removed* node means someone keeps receiving data they
are no longer entitled to - and unbinding a node is exactly what happens when
a household leaves the community, which is the highest-stakes moment for that
decision. Same asymmetry argument as the synthetic-by-default provenance rule
in models/db.py. The query is cheap; the cache is not worth that failure mode.

**Sessions are re-checked periodically, not once at connect.** F1 made
revocation immediate and server-side, and a long-lived socket authenticated
only at handshake would quietly undo that: a logged-out user's dashboard
would keep streaming. Re-checking on every frame would reintroduce the
per-subscriber query this design just removed, so it is time-bounded instead -
see SESSION_RECHECK_SECONDS. The resulting claim is precise rather than
absolute: a revoked session stops receiving live data within that window.

Note one consequence: resolve_session() touches last_seen_utc, so an open
socket keeps its session non-idle for as long as it stays open. That is
defensible - a dashboard actively streaming is a form of activity - and it is
bounded by the absolute session lifetime, which models/accounts.py enforces
separately and test_accounts.py proves activity cannot extend.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable, Optional

from fastapi import WebSocket

from backend.app.models.db import ROLE_MANAGER

# How often an open connection's session is re-validated against the
# database. The exposure window for a revoked session on an already-open
# socket, and the figure quoted in the report.
SESSION_RECHECK_SECONDS = 30.0

# Close code 1008 = policy violation. Used for both an unauthenticated
# handshake and a session that stops being valid mid-connection, so a client
# gets one unambiguous signal meaning "re-authenticate".
WS_POLICY_VIOLATION = 1008


@dataclass
class Subscriber:
    """One open socket, plus the identity it authenticated as."""

    ws: WebSocket
    user: dict
    token: str
    checked_at: float


class ConnectionManager:
    """
    Fan-out with per-subscriber scoping.

    `household_for_node` and `resolve_session` are required constructor
    arguments, deliberately without defaults. A ConnectionManager that cannot
    look up who owns a node has no safe default behaviour: filtering nothing
    would broadcast every household's live data to every subscriber, and
    filtering everything would silently break every dashboard. Requiring them
    turns a wiring mistake into a TypeError at startup rather than a privacy
    leak at runtime.

    `clock` is injected so the re-validation interval can be tested by moving
    a fake clock rather than by sleeping, for the same reason accounts.py
    takes an injectable `now`.
    """

    def __init__(self,
                 household_for_node: Callable[[int], Optional[int]],
                 resolve_session: Callable[[str], Optional[dict]],
                 *,
                 clock: Callable[[], float] = time.monotonic,
                 recheck_seconds: float = SESSION_RECHECK_SECONDS) -> None:
        self._subscribers: dict[WebSocket, Subscriber] = {}
        self._household_for_node = household_for_node
        self._resolve_session = resolve_session
        self._clock = clock
        self._recheck_seconds = recheck_seconds

    async def connect(self, ws: WebSocket, user: dict, token: str) -> None:
        await ws.accept()
        self._subscribers[ws] = Subscriber(ws=ws, user=user, token=token,
                                            checked_at=self._clock())

    def disconnect(self, ws: WebSocket) -> None:
        self._subscribers.pop(ws, None)

    def subscriber_count(self) -> int:
        """Exposed so tests can assert a dropped connection was actually
        removed rather than merely skipped."""
        return len(self._subscribers)

    def _may_read(self, user: dict, owning_household: Optional[int]) -> bool:
        """
        Pure in-memory check - no database access, by design (see module
        docstring). An unowned node (owning_household is None) is readable
        only by a manager: it belongs to no household, so no member has a
        claim on it.
        """
        if user["role"] == ROLE_MANAGER:
            return True
        return owning_household is not None and user["household_id"] == owning_household

    async def broadcast(self, message: dict) -> None:
        owning_household = self._household_for_node(message["node_id"])
        now = self._clock()

        dropped: list[WebSocket] = []
        revoked: list[WebSocket] = []

        # list() because the dict is mutated below on drop.
        for ws, sub in list(self._subscribers.items()):
            if now - sub.checked_at >= self._recheck_seconds:
                user = self._resolve_session(sub.token)
                if user is None:
                    revoked.append(ws)
                    continue
                # Role or household could have changed since connect, so the
                # refreshed record replaces the old one rather than only
                # being used as a liveness check.
                sub.user = user
                sub.checked_at = now

            if not self._may_read(sub.user, owning_household):
                continue

            try:
                await ws.send_json(message)
            except Exception:
                # Client vanished without a clean disconnect handshake.
                dropped.append(ws)

        for ws in revoked:
            self.disconnect(ws)
            try:
                await ws.close(code=WS_POLICY_VIOLATION)
            except Exception:
                pass  # already gone; the disconnect above is what matters
        for ws in dropped:
            self.disconnect(ws)
