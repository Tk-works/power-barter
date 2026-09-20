"""
Central configuration for the backend.

Replaces settings being read via scattered os.environ.get() calls inside
main.py's lifespan. That arrangement had three problems worth naming, because
one of them already caused a real data-integrity risk:

  1. No validation. POWERBARTER_REPLAY_INTERVAL_S="abc" raised ValueError from
     float() deep inside startup, with no indication of which setting was bad.
  2. No single place to see what is configurable. Adding a setting meant
     finding the others first.
  3. Nothing surfaced the *combination* of settings actually in force. The
     failure mode that matters: running a real logging session while replay is
     still enabled (it defaults to on), mixing synthetic rows into the very
     dataset the project's headline deliverable depends on. Provenance tagging
     (db.SOURCE_*) makes that recoverable; describe() makes it visible up
     front so it is less likely to happen at all.

Implementation note - why not pydantic-settings:

  pydantic-settings is the conventional answer and would work, but it is a new
  third-party dependency for what is four values, and its env binding is
  implicit (a prefix convention) where from_env() below is explicit and
  greppable: searching for POWERBARTER_REPLAY finds the line that reads it.
  Plain pydantic BaseModel still provides the validation and coercion that
  motivated the change, using a library already in requirements.txt. If the
  settings surface grows substantially, revisit.

Environment variable names are unchanged from the previous inline reads, so
existing tooling, test fixtures and shell habits keep working.
"""

from __future__ import annotations

import os
from typing import Mapping, Optional

from pydantic import BaseModel, Field

ENV_DB = "POWERBARTER_DB"
ENV_REPLAY = "POWERBARTER_REPLAY"
ENV_REPLAY_INTERVAL_S = "POWERBARTER_REPLAY_INTERVAL_S"
ENV_COOKIES_SECURE = "POWERBARTER_COOKIES_SECURE"

DEFAULT_DB_PATH = "backend/power_barter.db"


class Settings(BaseModel):
    """Validated backend configuration. Construct directly in tests; use
    from_env() in application startup."""

    db_path: str = DEFAULT_DB_PATH
    # Replay of synthetic telemetry data. Defaults to False (off) now that
    # hardware exists and real measurements can be the point. Set
    # POWERBARTER_REPLAY=1 to enable for development/testing with synthetic
    # data. Replay frames are v2 and never touch the replay window, so they
    # are safe to run concurrently with real frames - but the provenance
    # column makes them distinguishable (see models/db.py SOURCE_* constants).
    replay_enabled: bool = False
    replay_interval_s: float = Field(default=5.0, gt=0)
    # Whether session cookies carry the Secure flag (HTTPS only).
    #
    # Defaults to False, which is the uncomfortable but correct default for
    # this project *today*: the lab and demo deployment is plain HTTP on
    # localhost, and a Secure cookie would simply never be sent there, so
    # login would appear broken for reasons nothing in the UI could explain.
    # It MUST be enabled for any deployment reachable over a network. The
    # startup banner states which way it is set precisely so this cannot be
    # forgotten silently - see describe().
    cookies_secure: bool = False

    @classmethod
    def from_env(cls, env: Optional[Mapping[str, str]] = None) -> "Settings":
        """
        Read settings from the environment (or an explicit mapping, which is
        what makes this testable without monkeypatching os.environ).

        Replay truthiness deliberately preserves the exact previous semantics:
        the string "0" disables it, anything else - including unset - leaves it
        on. Changing that comparison would silently alter the behaviour of
        every existing test fixture and every documented run command, so it is
        kept byte-for-byte rather than "improved".
        """
        env = os.environ if env is None else env
        return cls(
            db_path=env.get(ENV_DB, DEFAULT_DB_PATH),
            replay_enabled=env.get(ENV_REPLAY, "1") != "0",
            replay_interval_s=float(env.get(ENV_REPLAY_INTERVAL_S, "5")),
            # Opt-IN rather than opt-out, matching the replay convention:
            # "1" enables, anything else (including unset) leaves it off.
            cookies_secure=env.get(ENV_COOKIES_SECURE, "0") == "1",
        )

    def describe(self) -> str:
        """One-line summary for the startup log, so the settings actually in
        force are visible rather than inferred - in particular whether replay
        is generating synthetic data into this database."""
        mode = (f"replay ON every {self.replay_interval_s:g}s (synthetic data)"
                if self.replay_enabled else "replay OFF (real data only)")
        cookies = ("cookies Secure (HTTPS only)" if self.cookies_secure
                   else "cookies NOT Secure - local/plain-HTTP use only")
        return f"db={self.db_path} | {mode} | {cookies}"
