"""
Schema-versioning tests (F0).

These exist because the defect being fixed was *silent*: `CREATE TABLE IF NOT
EXISTS` on a database whose table already exists in an older shape does
nothing, raises nothing, and logs nothing - the failure only appears later, at
the first INSERT referencing a column that was never added. A test that simply
called init_db() on a fresh database would have passed throughout the entire
period the bug existed, which is why every test below constructs an
*old-shaped* database deliberately and then migrates it.

The old shapes are written out as literal SQL rather than imported, precisely
so they stay frozen. If db.TABLES changes again, these fixtures must keep
describing what shipped historically, not track the new definition - otherwise
the test stops reproducing the situation it exists to catch.
"""

import sqlite3

import pytest

from backend.app.models import db
from backend.tests.conftest import make_telemetry

# telemetry_raw exactly as it stood at packet v1: no v_pv_mv, no source.
SCHEMA_V0_PACKET_V1 = """
CREATE TABLE nodes (
    node_id INTEGER PRIMARY KEY,
    label TEXT,
    first_seen_utc TEXT NOT NULL,
    last_seen_utc TEXT NOT NULL
);
CREATE TABLE telemetry_raw (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    node_id INTEGER NOT NULL,
    seq INTEGER NOT NULL,
    received_at_utc TEXT NOT NULL,
    uptime_s INTEGER NOT NULL,
    flags INTEGER NOT NULL,
    v_bus_mv INTEGER NOT NULL,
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
"""

# telemetry_raw as it stood just before F0: v_pv_mv present (packet v2), no
# source column, and - critically - still no version stamp, because
# PRAGMA user_version was never set. This is the shape any database created
# by the project between packet v2 and F0 actually has.
SCHEMA_V0_PACKET_V2 = SCHEMA_V0_PACKET_V1.replace(
    "v_bus_mv INTEGER NOT NULL,",
    "v_bus_mv INTEGER NOT NULL,\n    v_pv_mv INTEGER NOT NULL,",
)


def legacy_conn(schema_sql: str) -> sqlite3.Connection:
    """An unversioned database in a historical shape - user_version stays 0,
    which is exactly what a real pre-F0 database reports."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(schema_sql)
    conn.commit()
    return conn


def columns(conn, table="telemetry_raw") -> set:
    return {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}


# --- fresh databases -------------------------------------------------------

def test_fresh_database_is_stamped_at_current_version():
    conn = db.get_connection(":memory:")
    db.init_db(conn)
    assert db.schema_version(conn) == db.SCHEMA_VERSION


def test_fresh_database_has_every_current_column():
    conn = db.get_connection(":memory:")
    db.init_db(conn)
    assert {"v_pv_mv", "source"} <= columns(conn)


def test_init_db_twice_does_not_change_the_version():
    """Idempotence, restated at the version level: a second init_db() must not
    re-run migrations or advance the stamp."""
    conn = db.get_connection(":memory:")
    db.init_db(conn)
    first = db.schema_version(conn)
    db.init_db(conn)
    assert db.schema_version(conn) == first


# --- legacy databases ------------------------------------------------------

def test_packet_v1_database_gains_v_pv_mv():
    """The concrete latent bug this stage exists to fix: a database created
    before packet v2 is missing v_pv_mv, and CREATE TABLE IF NOT EXISTS would
    never add it."""
    conn = legacy_conn(SCHEMA_V0_PACKET_V1)
    assert "v_pv_mv" not in columns(conn)

    db.init_db(conn)

    assert "v_pv_mv" in columns(conn)
    assert db.schema_version(conn) == db.SCHEMA_VERSION


def test_packet_v1_database_accepts_an_insert_after_migration():
    """
    The column existing is necessary but not sufficient - what actually broke
    was the INSERT. This asserts the end-to-end recovery.

    Verified by mutation (2026-09-16): with init_db() reverted to its pre-F0
    body, this test fails with sqlite3.OperationalError from the insert. The
    column named in that error today is `source` rather than `v_pv_mv`, simply
    because both are missing on a packet-v1 database and `source` is reached
    first - the historical failure, before provenance existed, named v_pv_mv.
    Same defect, and the test catches it either way.
    """
    conn = legacy_conn(SCHEMA_V0_PACKET_V1)
    db.init_db(conn)

    db.upsert_node(conn, 1, "2026-09-16T10:00:00+00:00")
    row = db.insert_telemetry(conn, make_telemetry(node_id=1), None,
                               "2026-09-16T10:00:00+00:00")
    assert row["v_pv_mv"] == 30000


def test_unversioned_but_current_shape_database_is_stamped_not_broken():
    """
    The awkward case that makes retrofitted migrations tricky: a database
    created just before F0 already HAS v_pv_mv but reports user_version = 0,
    so a naive migration runner would try to add the column again and fail on
    'duplicate column name'. It must stamp and move on instead.
    """
    conn = legacy_conn(SCHEMA_V0_PACKET_V2)
    assert "v_pv_mv" in columns(conn)
    assert db.schema_version(conn) == 0

    db.init_db(conn)  # must not raise

    assert db.schema_version(conn) == db.SCHEMA_VERSION
    assert "source" in columns(conn)


def test_migrated_rows_default_to_synthetic_provenance():
    """
    Rows that pre-date provenance tracking came from the replay generator -
    no node had logged to a database yet - so 'synthetic' is both the
    conservative default and the factually correct one. The alternative
    (defaulting to 'real') would retroactively mislabel simulated data as
    measured, which is the one error this column exists to prevent.
    """
    conn = legacy_conn(SCHEMA_V0_PACKET_V2)
    conn.execute(
        "INSERT INTO nodes (node_id, first_seen_utc, last_seen_utc) VALUES (1, ?, ?)",
        ("2026-09-16T10:00:00+00:00", "2026-09-16T10:00:00+00:00"),
    )
    conn.execute(
        """INSERT INTO telemetry_raw
           (node_id, seq, received_at_utc, uptime_s, flags, v_bus_mv, v_pv_mv,
            i_pv_ca, i_batt_ca, i_load_ca, e_pv_mwh, e_batt_chg_mwh,
            e_batt_dis_mwh, e_load_mwh, soc_pct2, temp_c, p_pv_w, p_batt_w,
            p_load_w, counter_reset)
           VALUES (1, 0, ?, 0, 0, 24000, 30000, 500, 0, 300, 0, 0, 0, 0, 150,
                   25, 0.0, 0.0, 0.0, 1)""",
        ("2026-09-16T10:00:00+00:00",),
    )
    conn.commit()

    db.init_db(conn)

    stored = conn.execute("SELECT source FROM telemetry_raw").fetchone()["source"]
    assert stored == db.SOURCE_SYNTHETIC


def test_migration_preserves_existing_row_data():
    """A migration that silently dropped or rewrote rows would be worse than
    the bug it fixes, so the pre-existing row is checked field-by-field
    afterwards, not merely counted."""
    conn = legacy_conn(SCHEMA_V0_PACKET_V2)
    conn.execute(
        "INSERT INTO nodes (node_id, first_seen_utc, last_seen_utc) VALUES (7, ?, ?)",
        ("2026-09-16T10:00:00+00:00", "2026-09-16T10:00:00+00:00"),
    )
    conn.execute(
        """INSERT INTO telemetry_raw
           (node_id, seq, received_at_utc, uptime_s, flags, v_bus_mv, v_pv_mv,
            i_pv_ca, i_batt_ca, i_load_ca, e_pv_mwh, e_batt_chg_mwh,
            e_batt_dis_mwh, e_load_mwh, soc_pct2, temp_c, p_pv_w, p_batt_w,
            p_load_w, counter_reset)
           VALUES (7, 42, ?, 900, 0, 24500, 30500, 512, -20, 310, 1234, 0, 0,
                   567, 160, 27, 15.6, -0.5, 7.6, 0)""",
        ("2026-09-16T10:00:00+00:00",),
    )
    conn.commit()

    db.init_db(conn)

    row = conn.execute("SELECT * FROM telemetry_raw WHERE node_id = 7").fetchone()
    assert row["seq"] == 42
    assert row["v_bus_mv"] == 24500
    assert row["e_pv_mwh"] == 1234
    assert row["soc_pct2"] == 160


def test_indexes_are_created_on_a_migrated_database():
    """Indexes live outside TABLES and are applied on every init_db(), so a
    database predating an index still acquires it rather than quietly running
    without one."""
    conn = legacy_conn(SCHEMA_V0_PACKET_V2)
    db.init_db(conn)

    names = {row["name"] for row in
             conn.execute("SELECT name FROM sqlite_master WHERE type = 'index'")}
    assert "idx_telemetry_node_time" in names
    assert "idx_telemetry_source" in names


def test_migrations_are_ordered_and_reach_the_declared_version():
    """Guards against someone appending a migration and forgetting to bump
    SCHEMA_VERSION - which would leave the new step permanently unapplied on
    every existing database while fresh ones got it via TABLES, i.e. exactly
    the divergence this whole mechanism exists to prevent."""
    targets = [target for target, _ in db.MIGRATIONS]
    assert targets == sorted(targets)
    assert targets[-1] == db.SCHEMA_VERSION
