"""
Pydantic response models for the FastAPI layer (backend/app/api).

Kept separate from db.py's plain dicts on purpose: db.py returns exactly what
SQLite gives back (so it stays trivial to test without FastAPI installed at
all), and these models are the one place that fixes the JSON contract the
dashboard is written against.
"""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class NodeSummary(BaseModel):
    node_id: int
    label: Optional[str] = None
    first_seen_utc: str
    last_seen_utc: str


class TelemetryPoint(BaseModel):
    id: int
    node_id: int
    seq: int
    received_at_utc: str
    uptime_s: int
    flags: int
    flag_names: list[str] = []
    v_bus_mv: int
    v_pv_mv: int
    i_pv_ca: int
    i_batt_ca: int
    i_load_ca: int
    e_pv_mwh: int
    e_batt_chg_mwh: int
    e_batt_dis_mwh: int
    e_load_mwh: int
    soc_pct2: int
    soc_percent: Optional[float] = None
    temp_c: int
    p_pv_w: float
    p_batt_w: float
    p_load_w: float
    counter_reset: bool
    interval_seconds: Optional[float] = None
    pv_wh: Optional[float] = None
    batt_charge_wh: Optional[float] = None
    batt_discharge_wh: Optional[float] = None
    load_wh: Optional[float] = None
    packets_missed: Optional[int] = None
    # Provenance: "real" (relayed from a node via /ingest/frame) or
    # "synthetic" (replay generator). Part of the JSON contract because the
    # dashboard must badge every series - presenting synthetic data without
    # marking it would undermine the one claim the project most needs to
    # defend. See backend/app/models/db.py SOURCE_*.
    source: str = "synthetic"


class DailyEnergy(BaseModel):
    date: str
    pv_wh: Optional[float] = None
    batt_charge_wh: Optional[float] = None
    batt_discharge_wh: Optional[float] = None
    load_wh: Optional[float] = None
    packets_missed: Optional[int] = None


class IngestResult(BaseModel):
    accepted: bool
    telemetry: TelemetryPoint


# --- Authentication (F1) ---------------------------------------------------
# Note what is absent by design: no model here carries password_hash, a
# session token, or a token hash. The response shape is the contract, so
# omitting them makes accidental exposure a schema change rather than a typo.

class LoginRequest(BaseModel):
    username: str
    password: str


class PasswordChangeRequest(BaseModel):
    current_password: str
    # Minimum length only. Composition rules ("one uppercase, one symbol") are
    # deliberately not imposed: NIST SP 800-63B advises against them - they
    # push users toward predictable substitutions without materially raising
    # entropy - and recommends length plus a breached-password check instead.
    # The breach check is not implemented here; it would need an external
    # service or a local corpus, and is noted as future work rather than
    # silently skipped.
    new_password: str = Field(min_length=12)


class UserProfile(BaseModel):
    user_id: int
    username: str
    role: str
    household_id: int
    household_name: Optional[str] = None
    node_ids: list[int] = []


class SessionSummary(BaseModel):
    session_id: str
    created_at_utc: str
    last_seen_utc: str
    expires_at_utc: str
    revoked: bool
    current: bool = False
