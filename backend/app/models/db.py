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

# --- Provenance ------------------------------------------------------------
# Which pipeline a telemetry row came from. The project's headline deliverable
# is "one real logged measurement session", and replay is on by default, so
# rows from the synthetic generator and rows from a real node must never be
# indistinguishable once both exist in the same table.
#
# SOURCE_SYNTHETIC is the default everywhere on purpose. The two failure
# directions are not symmetric: real data mislabelled as synthetic is
# recoverable and merely understates the result, whereas synthetic data
# mislabelled as real would silently corrupt the one claim the project most
# needs to defend. Defaulting to the conservative value means a forgotten
# argument can only ever under-claim.
SOURCE_REAL = "real"
SOURCE_SYNTHETIC = "synthetic"
VALID_SOURCES = (SOURCE_REAL, SOURCE_SYNTHETIC)

# --- Schema versioning -----------------------------------------------------
# Bump SCHEMA_VERSION and append a migration whenever TABLES changes shape.
#
# Why this exists: schema management used to be `CREATE TABLE IF NOT EXISTS`
# alone, which is idempotent for "table absent" but does nothing for "table
# present in an older shape". That is not theoretical - the v_pv_mv column was
# added to this schema string at packet v2, and on any database created before
# that change CREATE TABLE IF NOT EXISTS would silently skip, the column would
# never be added, and the next insert would fail with "table telemetry_raw has
# no column named v_pv_mv". Versioning closes that class of defect.
#
# SQLite's own PRAGMA user_version is used rather than a migrations table:
# it is a single integer stored in the database header, needs no table of its
# own, and cannot drift out of sync with the schema it describes.
SCHEMA_VERSION = 4

# --- Roles -----------------------------------------------------------------
# A manager is also a member - they have a household like anyone else - so
# these are capability levels, not mutually exclusive identities. Validated in
# Python for the same reason `source` is: SQLite cannot add a CHECK constraint
# via ALTER TABLE, so a migrated database could never carry a constraint a
# fresh one had.
ROLE_MEMBER = "member"
ROLE_MANAGER = "manager"
VALID_ROLES = (ROLE_MEMBER, ROLE_MANAGER)

# Note on column order: `source` is deliberately last, matching where SQLite's
# ALTER TABLE ... ADD COLUMN places it on a migrated database. A fresh database
# and a migrated one therefore produce identical `SELECT *` column ordering,
# so nothing downstream can behave differently depending on which path built it.
TABLES = """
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
    source TEXT NOT NULL DEFAULT 'synthetic',
    FOREIGN KEY (node_id) REFERENCES nodes(node_id)
);
"""

# --- Identity tables (F1) --------------------------------------------------
# Defined once and used by BOTH the fresh-create path (appended to TABLES) and
# migration 3, so the two cannot drift apart. Every statement is
# IF NOT EXISTS, which is what makes running it from either path safe.
#
# Ownership model (decided with tk, 2026-09-16): many users per household.
# Two people in one home get separate logins sharing the same household and
# its nodes, rather than sharing one credential - which also means revoking
# one person's access does not lock out the other.
AUTH_TABLES = """
CREATE TABLE IF NOT EXISTS households (
    household_id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    created_at_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY AUTOINCREMENT,
    -- COLLATE NOCASE so "Tokelo" and "tokelo" cannot become two accounts;
    -- case-sensitive usernames are a well-known source of duplicate-identity
    -- confusion and of failed logins that look like wrong passwords.
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    household_id INTEGER NOT NULL,
    role TEXT NOT NULL DEFAULT 'member',
    -- Self-describing PHC-format string ($argon2id$... / $pbkdf2-sha256$...),
    -- so the algorithm travels with the hash and can be changed without a
    -- migration. See backend/app/auth/password.py.
    password_hash TEXT NOT NULL,
    created_at_utc TEXT NOT NULL,
    disabled INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (household_id) REFERENCES households(household_id)
);

-- A node is physically in exactly one home, hence node_id as the primary key
-- rather than a surrogate: the schema itself prevents a node being claimed by
-- two households, which would make "my energy" ambiguous at the point F2
-- starts enforcing scoping on it.
--
-- Deliberately NO foreign key to nodes(node_id), which the first draft had
-- and the tests rejected. `nodes` is populated on first telemetry receipt, so
-- it means "this node has been heard on air". Ownership is an administrative
-- fact recorded when a node is installed, which is normally *before* it has
-- ever transmitted. Requiring the nodes row first would either block
-- provisioning until the radio works, or force a fabricated first_seen_utc /
-- last_seen_utc - putting a claim in the data that nothing ever observed.
-- The two facts are kept independent, and F2 joins them when scoping reads.
CREATE TABLE IF NOT EXISTS household_nodes (
    node_id INTEGER PRIMARY KEY,
    household_id INTEGER NOT NULL,
    bound_at_utc TEXT NOT NULL,
    FOREIGN KEY (household_id) REFERENCES households(household_id)
);

CREATE TABLE IF NOT EXISTS sessions (
    -- Public identifier, safe to log and to show in a "your active sessions"
    -- list. Deliberately NOT the cookie value.
    session_id TEXT PRIMARY KEY,
    -- SHA-256 of the cookie token. The raw token is never stored, for the
    -- same reason passwords are not: per docs/FRONTEND_ARCHITECTURE.md 6.1
    -- the manager can read this database file directly, so anything stored
    -- here should be useless if read. A stored raw token would be a
    -- ready-to-use session for every logged-in user.
    token_hash TEXT NOT NULL UNIQUE,
    user_id INTEGER NOT NULL,
    created_at_utc TEXT NOT NULL,
    last_seen_utc TEXT NOT NULL,
    expires_at_utc TEXT NOT NULL,
    revoked INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (user_id) REFERENCES users(user_id)
);

-- Backs login throttling, and doubles as the raw material for the
-- authentication-events view in F11. Kept in the database rather than in
-- process memory so a restart cannot clear a lockout in progress, and so the
-- window is testable with controlled timestamps instead of real sleeps.
CREATE TABLE IF NOT EXISTS login_attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL,
    attempted_at_utc TEXT NOT NULL,
    succeeded INTEGER NOT NULL
);
"""

# F2.4: the accountability half of "the manager gets routine access, because
# UI-level restriction is theatre on hardware they own"
# (FRONTEND_ARCHITECTURE.md 6.1). Only reads that single out one household
# are recorded here - /telemetry/history and /telemetry/daily with a
# node_id. /telemetry/latest and /ws/live are inherently community-wide for
# a manager (that is the whole point of an operations view), so logging them
# per-request or per-frame would either be meaningless ("manager viewed
# everyone, again") or, for the WebSocket, thousands of rows an hour. The
# honest limitation this creates - a manager who wants to observe without a
# targeted-query trail can just watch the live feed - is recorded in
# FRONTEND_ROADMAP.md rather than left implicit.
AUDIT_TABLES = """
CREATE TABLE IF NOT EXISTS manager_reads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    manager_user_id INTEGER NOT NULL,
    action TEXT NOT NULL,
    node_id INTEGER NOT NULL,
    -- Nullable: a node can be bound to no household (administratively
    -- unbound, or removed). A manager reading such a node is still worth
    -- recording - NULL states honestly that it belongs to nobody, rather
    -- than the row being silently skipped.
    target_household_id INTEGER,
    at_utc TEXT NOT NULL,
    FOREIGN KEY (manager_user_id) REFERENCES users(user_id)
);
"""

# Applied on every init_db(), fresh or migrated, so a database that predates an
# index still acquires it. All are IF NOT EXISTS, so this is cheap and safe.
INDEXES = """
CREATE INDEX IF NOT EXISTS idx_telemetry_node_time
    ON telemetry_raw(node_id, received_at_utc);
CREATE INDEX IF NOT EXISTS idx_telemetry_node_seq
    ON telemetry_raw(node_id, seq);
CREATE INDEX IF NOT EXISTS idx_telemetry_source
    ON telemetry_raw(source);
CREATE INDEX IF NOT EXISTS idx_sessions_user
    ON sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_household_nodes_household
    ON household_nodes(household_id);
CREATE INDEX IF NOT EXISTS idx_login_attempts_username_time
    ON login_attempts(username, attempted_at_utc);
-- Indexed on the target, not the manager: F11's query is "who read MY
-- data" (filter by target_household_id), which is the access pattern that
-- has to stay fast as this table grows - not "what has manager X done",
-- which is a smaller, less time-sensitive audience.
CREATE INDEX IF NOT EXISTS idx_manager_reads_target
    ON manager_reads(target_household_id);
"""

# Backwards-compatible alias: SCHEMA was the public name before versioning
# existed, and is kept so any external caller or notebook still works.
SCHEMA = TABLES + AUTH_TABLES + AUDIT_TABLES + INDEXES


def _table_exists(conn: sqlite3.Connection, table: str) -> bool:
    cur = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)
    )
    return cur.fetchone() is not None


def _columns(conn: sqlite3.Connection, table: str) -> set:
    return {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}


def _add_column_if_missing(conn: sqlite3.Connection, table: str, column: str,
                            ddl: str) -> None:
    """
    Idempotent ALTER. Needed because migrations are being retrofitted onto
    databases that already exist without a version stamp: such a database
    reports user_version = 0 regardless of which columns it actually has, so a
    migration must check rather than assume. Without this guard, stamping an
    up-to-date-but-unversioned database would fail on "duplicate column name".
    """
    if column not in _columns(conn, table):
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {ddl}")


def _migration_1_add_v_pv_mv(conn: sqlite3.Connection) -> None:
    """packet v1 -> v2: PV-side voltage became a measured field of its own."""
    _add_column_if_missing(conn, "telemetry_raw", "v_pv_mv",
                            "v_pv_mv INTEGER NOT NULL DEFAULT 0")


def _migration_2_add_source(conn: sqlite3.Connection) -> None:
    """
    Provenance. Existing rows default to 'synthetic', which is accurate as
    well as conservative: every row written before this migration came from
    the replay generator, because no node had yet logged to a database.
    """
    _add_column_if_missing(conn, "telemetry_raw", "source",
                            "source TEXT NOT NULL DEFAULT 'synthetic'")


def _migration_3_add_identity_tables(conn: sqlite3.Connection) -> None:
    """
    F1 identity: households, users, household_nodes, sessions, login_attempts.

    Runs the same AUTH_TABLES script the fresh-create path uses rather than a
    hand-copied duplicate - a second copy would be free to drift, and the
    whole point of versioning is that every database ends up in one shape.
    Every statement is IF NOT EXISTS, so this is safe on a database that
    somehow already has some of them.
    """
    conn.executescript(AUTH_TABLES)


def _migration_4_add_audit_tables(conn: sqlite3.Connection) -> None:
    """F2.4: manager_reads. Same reasoning as migration 3 - run the same
    script the fresh-create path uses, not a hand-copied duplicate."""
    conn.executescript(AUDIT_TABLES)


MIGRATIONS = (
    (1, _migration_1_add_v_pv_mv),
    (2, _migration_2_add_source),
    (3, _migration_3_add_identity_tables),
    (4, _migration_4_add_audit_tables),
)


def schema_version(conn: sqlite3.Connection) -> int:
    return conn.execute("PRAGMA user_version").fetchone()[0]


def _set_schema_version(conn: sqlite3.Connection, version: int) -> None:
    # PRAGMA statements cannot take bound parameters, hence the f-string. The
    # value is an int from MIGRATIONS, never user input.
    conn.execute(f"PRAGMA user_version = {int(version)}")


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
    """
    Bring any database - brand new, current, or older - up to SCHEMA_VERSION.

    Three cases, handled explicitly:

      Fresh (no telemetry_raw): create from TABLES, which already reflects the
      latest shape, and stamp the version directly. No migrations run, because
      there is nothing to migrate from.

      Versioned and current: nothing happens beyond the idempotent index pass.

      Older, or unversioned (user_version = 0, which is what every database
      created before this function existed reports): apply each migration whose
      target exceeds the recorded version, in order, stamping after each. The
      per-migration column guards make this safe even for a database that is
      already up to date in shape but has never been stamped.

    Remains idempotent - calling it twice in a row is a no-op the second time,
    which test_db.py has asserted since before migrations existed.
    """
    if _table_exists(conn, "telemetry_raw"):
        version = schema_version(conn)
        for target, migrate in MIGRATIONS:
            if version < target:
                migrate(conn)
                _set_schema_version(conn, target)
    else:
        conn.executescript(TABLES)
        conn.executescript(AUTH_TABLES)
        conn.executescript(AUDIT_TABLES)
        _set_schema_version(conn, SCHEMA_VERSION)

    conn.executescript(INDEXES)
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
                      received_at_utc: str,
                      source: str = SOURCE_SYNTHETIC) -> dict:
    """
    Writes one decoded packet plus (if available) the energy actually
    delivered since the previous packet from that node. `interval` is None
    for a node's first packet and for the first packet after a counter
    reset/reboot - see gateway.packet.PacketDecoder.observe - so the five
    interval_* columns are nullable and simply left NULL in those rows
    rather than storing a fabricated zero.

    `source` records provenance (see SOURCE_REAL / SOURCE_SYNTHETIC above).
    It is validated here in Python rather than by a SQL CHECK constraint
    because SQLite cannot add a CHECK via ALTER TABLE - a migrated database
    could therefore never carry a constraint a fresh one had, and the two
    paths would enforce different rules. Validating in the one function every
    write goes through keeps them identical.
    """
    if source not in VALID_SOURCES:
        raise ValueError(
            f"unknown telemetry source {source!r}; expected one of {VALID_SOURCES}"
        )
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
        "source": source,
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


def list_nodes(conn: sqlite3.Connection, source: str = SOURCE_REAL) -> list:
    """
    List all nodes with at least one row in telemetry_raw matching the given
    source (default SOURCE_REAL). A node is only visible if it has data of
    that provenance - a synthetic-only node is invisible to SOURCE_REAL queries.
    """
    cur = conn.execute(
        """
        SELECT DISTINCT n.node_id, n.label, n.first_seen_utc, n.last_seen_utc
        FROM nodes n
        JOIN telemetry_raw t ON n.node_id = t.node_id
        WHERE t.source = ?
        ORDER BY n.node_id
        """,
        (source,)
    )
    return [dict(r) for r in cur.fetchall()]


def latest_per_node(conn: sqlite3.Connection, source: str = SOURCE_REAL) -> list:
    """
    One row per node matching the given source (default SOURCE_REAL):
    whichever telemetry_raw row has the highest id within that source.
    A node with only synthetic data is invisible to SOURCE_REAL queries.
    """
    cur = conn.execute(
        """
        SELECT t.* FROM telemetry_raw t
        JOIN (SELECT node_id, MAX(id) AS max_id FROM telemetry_raw
              WHERE source = ? GROUP BY node_id) latest
          ON t.node_id = latest.node_id AND t.id = latest.max_id
        WHERE t.source = ?
        ORDER BY t.node_id
        """,
        (source, source)
    )
    return [_enrich(dict(r)) for r in cur.fetchall()]


def history(conn: sqlite3.Connection, node_id: int, since_utc: Optional[str] = None,
            limit: int = 500, source: str = SOURCE_REAL) -> list:
    """
    History for a node matching the given source (default SOURCE_REAL).
    Only rows with source == SOURCE_REAL are returned unless explicitly
    requested otherwise. A node with only synthetic data will have an empty
    SOURCE_REAL history even if it has synthetic history available.
    """
    if since_utc is None:
        cur = conn.execute(
            "SELECT * FROM telemetry_raw WHERE node_id = ? AND source = ? ORDER BY id DESC LIMIT ?",
            (node_id, source, limit),
        )
    else:
        cur = conn.execute(
            "SELECT * FROM telemetry_raw WHERE node_id = ? AND source = ? AND received_at_utc >= ? "
            "ORDER BY id DESC LIMIT ?",
            (node_id, source, since_utc, limit),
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
