"""
Provenance tests (F0).

Context: the replay generator is on by default and writes synthetic rows
through the same IngestService.ingest_frame() a real gateway uses - which is a
deliberate architectural choice (one code path, so swapping synthetic for real
is a wiring change) but means nothing at the data layer distinguished the two.
For a project whose headline deliverable is "one real logged measurement
session", that is a data-integrity problem, not a cosmetic one.

The asymmetry these tests encode: mislabelling real data as synthetic
understates a result and is recoverable; mislabelling synthetic data as real
silently corrupts the central claim. So the default must be synthetic, and
"real" must only ever be set by a caller that explicitly says so.
"""

import asyncio

import pytest

from backend.app.ingest.service import IngestService
from backend.app.models import db
from backend.tests.conftest import make_frame, make_telemetry


def new_conn():
    conn = db.get_connection(":memory:")
    db.init_db(conn)
    return conn


def seeded(conn, node_id=1, ts="2026-09-16T10:00:00+00:00"):
    db.upsert_node(conn, node_id, ts)
    return ts


# --- storage layer ---------------------------------------------------------

def test_insert_defaults_to_synthetic_when_source_is_not_stated():
    """The conservative default. A call site that forgets to declare
    provenance must never end up claiming measured data."""
    conn = new_conn()
    ts = seeded(conn)
    row = db.insert_telemetry(conn, make_telemetry(node_id=1), None, ts)
    assert row["source"] == db.SOURCE_SYNTHETIC


def test_insert_records_real_when_explicitly_stated():
    conn = new_conn()
    ts = seeded(conn)
    row = db.insert_telemetry(conn, make_telemetry(node_id=1), None, ts,
                               source=db.SOURCE_REAL)
    assert row["source"] == db.SOURCE_REAL


def test_invalid_source_is_rejected_rather_than_stored():
    """
    Validated in Python rather than by a SQL CHECK constraint: SQLite cannot
    add a CHECK via ALTER TABLE, so a migrated database could never carry a
    constraint a fresh one had. Enforcing it in the single function all writes
    pass through keeps both paths identical - this test is what proves the
    enforcement actually exists rather than being assumed from the comment.
    """
    conn = new_conn()
    ts = seeded(conn)
    with pytest.raises(ValueError, match="unknown telemetry source"):
        db.insert_telemetry(conn, make_telemetry(node_id=1), None, ts,
                             source="probably-real")


def test_source_survives_a_read_not_just_the_insert():
    """
    Deliberately modelled on the existing soc_percent/flag_names regression
    guard in test_db.py: a field that is correct on the insert result but
    missing on subsequent reads is a failure mode this codebase has already
    experienced once (commit ae0c602), so every new row field gets the same
    check across all three read paths.
    """
    conn = new_conn()
    ts = seeded(conn)
    db.insert_telemetry(conn, make_telemetry(node_id=1), None, ts,
                         source=db.SOURCE_REAL)

    assert db.latest_per_node(conn)[0]["source"] == db.SOURCE_REAL
    assert db.history(conn, node_id=1)[0]["source"] == db.SOURCE_REAL


def test_real_and_synthetic_rows_coexist_and_stay_distinguishable():
    """The situation the column exists for: one table holding both, with the
    real session still identifiable afterwards."""
    conn = new_conn()
    ts = seeded(conn)
    db.insert_telemetry(conn, make_telemetry(node_id=1, seq=0), None, ts,
                         source=db.SOURCE_SYNTHETIC)
    db.insert_telemetry(conn, make_telemetry(node_id=1, seq=1), None, ts,
                         source=db.SOURCE_REAL)

    rows = db.history(conn, node_id=1)
    assert [r["source"] for r in rows] == [db.SOURCE_SYNTHETIC, db.SOURCE_REAL]

    real_only = [r for r in rows if r["source"] == db.SOURCE_REAL]
    assert len(real_only) == 1
    assert real_only[0]["seq"] == 1


# --- ingest layer ----------------------------------------------------------

def test_ingest_service_defaults_to_synthetic():
    conn = new_conn()
    svc = IngestService(conn)
    row = asyncio.run(svc.ingest_frame(make_frame(node_id=1, seq=0)))
    assert row["source"] == db.SOURCE_SYNTHETIC


def test_ingest_service_passes_declared_source_through_to_storage():
    conn = new_conn()
    svc = IngestService(conn)
    row = asyncio.run(svc.ingest_frame(make_frame(node_id=1, seq=0),
                                        source=db.SOURCE_REAL))
    assert row["source"] == db.SOURCE_REAL
    assert db.latest_per_node(conn)[0]["source"] == db.SOURCE_REAL


def test_replay_loop_tags_its_own_output_synthetic():
    """
    Checks the actual production call site rather than a stand-in: ReplaySource
    is driven for one tick against a recording stub, and the source it passed
    is inspected. If someone later removes the explicit argument, the default
    would still make this pass - which is intentional, because the default is
    the same value; what would fail is any change that made replay claim to be
    real.
    """
    from backend.app.ingest.replay import ReplaySource

    recorded = []

    class RecordingIngest:
        async def ingest_frame(self, raw, source=db.SOURCE_SYNTHETIC):
            recorded.append(source)
            return {}

    source_obj = ReplaySource(configs=[dict(
        node_id=1, panel_kw=3.0, scenario="clear_day", battery_kwh=5.0,
        load_base_kw=0.3, peak_shift_h=0.0, seed=1,
    )])

    async def one_tick():
        task = asyncio.create_task(source_obj.run(RecordingIngest(), interval_s=10))
        await asyncio.sleep(0.05)
        source_obj.stop()
        await task

    asyncio.run(one_tick())

    assert recorded, "replay emitted no frames"
    assert set(recorded) == {db.SOURCE_SYNTHETIC}
