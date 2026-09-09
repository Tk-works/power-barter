"""
Subsystem 4.8 (backend half) - SQLite storage for decoded node telemetry.

One row is written per received packet (backend/app/ingest/service.py calls
insert_telemetry() once per gateway.packet.PacketDecoder.observe() result).
The raw wire fields are kept alongside the derived per-interval energy
(pv_wh, batt_charge_wh, ...) so the dashboard can read either "what did the
node report right now" or "how much energy actually moved since the last
packet" without recomputing anything.

Deliberately plain sqlite3, not an ORM: the schema is small (two tables), the
project's own tests are the only other consumer, and PROJECT_STRUCTURE.md
section 5 already commits to SQLite over Postgres at this scale - keeping the
DB layer to a handful of parameterised-SQL functions makes both of those
facts easy to see directly in the code, and easy to swap to a real driver
later if Postgres ever becomes necessary (the SQL itself is portable; only
get_connection() would change).
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Optional

from gateway.packet import FLAG_NAMES, SOC_UNKNOWN, IntervalEnergy, Telemetry


def _enrich(row: dict) -> dict:
    """
    Adds the two fields derived from stored columns (soc_percent from
    soc_pct2, flag_names from flags) rather than stored themselves - kept
    computed so there is exactly one place (here) that has to agree with
    gateway.packet.Telemetry's own soc_percent/flag_names properties, instead
    of two representations of the same fact that could drift apart. Used by
    every function that returns a telemetry_raw row - both the immediate
    result of an insert and any later read of it via latest_per_node()/
    history() - specifically so a value read back from the database matches
    what insert_telemetry() reported at the time.
    """
    row = dict(row)
    row["soc_percent"] = None if row["soc_pct2"] == SOC_UNKNOWN else row["soc_pct2"] * 0.5
    row["flag_names"] = [name for bit, name in FLAG_NAMES.items() if row["flags"] & bit]
    return row

SCHEMA = """
CREATE TABLE IF NOT EXISTS nodes (
    node_id INTEGER PRIMARY KEY,
    label TEXT,
    first_seen_utc TEXT NOT NULL,
    last_seen_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS telemetry_raw (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    node_id INTEGER NOT NULL,
    seq INTEGER NOT NULL,
    received_at_utc TEXT NOT NULL,
    uptime_s INTEGER NOT NULL,
    flags INTEGER NOT NULL,
    v_bus_mv INTEGER NOT NULL,
    v_pv_mv INTEGER NOT NULL,
    i_pv_ca INTEGER NOT NULL,
    i_batt_ca INTEGER NOT NULL,
    i_load_ca INTEGER NOT NULL,
    e_pv_mwh INTEGER NOT NULL,
    e_batt_chg_mwh INTEGER NOT NULL,
    e_batt_dis_mwh INTEGER NOT NULL,
    e_load_mwh INTEGER NOT NULL,
    soc_pct2 INTEGER NOT NULL,
    temp_c INTEGER NOT NULL,
    p_pv_w REAL NOT NULL,
    p_batt_w REAL NOT NULL,
    p_load_w REAL NOT NULL,
    counter_reset INTEGER NOT NULL,
    interval_seconds REAL,
    pv_wh REAL,
    batt_charge_wh REAL,
    batt_discharge_wh REAL,
    load_wh REAL,
    packets_missed INTEGER,
    FOREIGN KEY (node_id) REFERENCES nodes(node_id)
);

CREATE INDEX IF NOT EXISTS idx_telemetry_node_time
    ON telemetry_raw(node_id, received_at_utc);
CREATE INDEX IF NOT EXISTS idx_telemetry_node_seq
    ON telemetry_raw(node_id, seq);
"""


def get_connection(db_path: str = "backend/power_barter.db") -> sqlite3.Connection:
    """
    A file path of ":memory:" gives an isolated in-memory database - what the
    test suite uses so tests never touch (or depend on) a file on disk.
    """
    if db_path != ":memory:":
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.commit()


def upsert_node(conn: sqlite3.Connection, node_id: int, received_at_utc: str,
                 label: Optional[str] = None) -> None:
    conn.execute(
        """
        INSERT INTO nodes (node_id, label, first_seen_utc, last_seen_utc)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(node_id) DO UPDATE SET
            last_seen_utc = excluded.last_seen_utc,
            label = COALESCE(nodes.label, excluded.label)
        """,
        (node_id, label, received_at_utc, received_at_utc),
    )
    conn.commit()


def insert_telemetry(conn: sqlite3.Connection, packet: Telemetry,
                      interval: Optional[IntervalEnergy],
                      received_at_utc: str) -> dict:
    """
    Writes one decoded packet plus (if available) the energy actually
    delivered since the previous packet from that node. `interval` is None
    for a node's first packet and for the first packet after a counter
    reset/reboot - see gateway.packet.PacketDecoder.observe - so the five
    interval_* columns are nullable and simply left NULL in those rows
    rather than storing a fabricated zero.
    """
    counter_reset = interval is None
    row = {
        "node_id": packet.node_id,
        "seq": packet.seq,
        "received_at_utc": received_at_utc,
        "uptime_s": packet.uptime_s,
        "flags": packet.flags,
        "v_bus_mv": packet.v_bus_mv,
        "v_pv_mv": packet.v_pv_mv,
        "i_pv_ca": packet.i_pv_ca,
        "i_batt_ca": packet.i_batt_ca,
        "i_load_ca": packet.i_load_ca,
        "e_pv_mwh": packet.e_pv_mwh,
        "e_batt_chg_mwh": packet.e_batt_chg_mwh,
        "e_batt_dis_mwh": packet.e_batt_dis_mwh,
        "e_load_mwh": packet.e_load_mwh,
        "soc_pct2": packet.soc_pct2,
        "temp_c": packet.temp_c,
        "p_pv_w": packet.p_pv,
        "p_batt_w": packet.p_batt,
        "p_load_w": packet.p_load,
        "counter_reset": int(counter_reset),
        "interval_seconds": None if interval is None else interval.seconds,
        "pv_wh": None if interval is None else interval.pv_wh,
        "batt_charge_wh": None if interval is None else interval.batt_charge_wh,
        "batt_discharge_wh": None if interval is None else interval.batt_discharge_wh,
        "load_wh": None if interval is None else interval.load_wh,
        "packets_missed": None if interval is None else interval.packets_missed,
    }
    cols = ", ".join(row.keys())
    placeholders = ", ".join("?" for _ in row)
    cur = conn.execute(
        f"INSERT INTO telemetry_raw ({cols}) VALUES ({placeholders})",
        tuple(row.values()),
    )
    conn.commit()
    row["id"] = cur.lastrowid
    return _enrich(row)


def list_nodes(conn: sqlite3.Connection) -> list:
    cur = conn.execute("SELECT node_id, label, first_seen_utc, last_seen_utc FROM nodes ORDER BY node_id")
    return [dict(r) for r in cur.fetchall()]


def latest_per_node(conn: sqlite3.Connection) -> list:
    """One row per node: whichever telemetry_raw row has the highest id."""
    cur = conn.execute(
        """
        SELECT t.* FROM telemetry_raw t
        JOIN (SELECT node_id, MAX(id) AS max_id FROM telemetry_raw GROUP BY node_id) latest
          ON t.node_id = latest.node_id AND t.id = latest.max_id
        ORDER BY t.node_id
        """
    )
    return [_enrich(dict(r)) for r in cur.fetchall()]


def history(conn: sqlite3.Connection, node_id: int, since_utc: Optional[str] = None,
            limit: int = 500) -> list:
    if since_utc is None:
        cur = conn.execute(
            "SELECT * FROM telemetry_raw WHERE node_id = ? ORDER BY id DESC LIMIT ?",
            (node_id, limit),
        )
    else:
        cur = conn.execute(
            "SELECT * FROM telemetry_raw WHERE node_id = ? AND received_at_utc >= ? "
            "ORDER BY id DESC LIMIT ?",
            (node_id, since_utc, limit),
        )
    rows = [_enrich(dict(r)) for r in cur.fetchall()]
    rows.reverse()  # chronological order for charting
    return rows


def daily_energy_totals(conn: sqlite3.Connection, node_id: int) -> list:
    """
    One row per calendar date (UTC), summing the interval_* energy columns.
    NULL interval rows (first packet / post-reset) contribute nothing, which
    is correct - there is no valid delta for those rows to add.
    """
    cur = conn.execute(
        """
        SELECT substr(received_at_utc, 1, 10) AS date,
               SUM(pv_wh) AS pv_wh,
               SUM(batt_charge_wh) AS batt_charge_wh,
               SUM(batt_discharge_wh) AS batt_discharge_wh,
               SUM(load_wh) AS load_wh,
               SUM(packets_missed) AS packets_missed
        FROM telemetry_raw
        WHERE node_id = ?
        GROUP BY date
        ORDER BY date
        """,
        (node_id,),
    )
    return [dict(r) for r in cur.fetchall()]
