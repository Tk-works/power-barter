"""
Pydantic response models for the FastAPI layer (backend/app/api).

Kept separate from db.py's plain dicts on purpose: db.py returns exactly what
SQLite gives back (so it stays trivial to test without FastAPI installed at
all), and these models are the one place that fixes the JSON contract the
dashboard is written against.
"""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel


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
