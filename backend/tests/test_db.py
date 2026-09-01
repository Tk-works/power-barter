from backend.app.models import db
from backend.tests.conftest import make_telemetry
from gateway.packet import IntervalEnergy


def new_conn():
    conn = db.get_connection(":memory:")
    db.init_db(conn)
    return conn


def seed_node(conn, node_id, ts="2026-09-01T09:00:00+00:00"):
    """telemetry_raw.node_id is a foreign key into nodes.node_id, so a node
    row must exist before any telemetry row referencing it - see
    ingest/service.py, which does the same upsert-then-insert in that order."""
    db.upsert_node(conn, node_id, ts)


def test_init_db_is_idempotent():
    conn = new_conn()
    db.init_db(conn)  # second call must not raise ("CREATE TABLE IF NOT EXISTS")


def test_insert_then_latest_per_node_returns_the_row():
    conn = new_conn()
    seed_node(conn, 1)
    packet = make_telemetry(node_id=1, seq=0, uptime_s=0)
    row = db.insert_telemetry(conn, packet, None, "2026-09-01T10:00:00+00:00")

    latest = db.latest_per_node(conn)
    assert len(latest) == 1
    assert latest[0]["node_id"] == 1
    assert latest[0]["id"] == row["id"]


def test_latest_per_node_returns_newest_row_not_first():
    conn = new_conn()
    seed_node(conn, 1)
    for seq in range(3):
        packet = make_telemetry(node_id=1, seq=seq, uptime_s=seq * 300)
        db.insert_telemetry(conn, packet, None, f"2026-09-01T10:0{seq}:00+00:00")

    latest = db.latest_per_node(conn)
    assert len(latest) == 1
    assert latest[0]["seq"] == 2


def test_latest_per_node_returns_one_row_per_node():
    conn = new_conn()
    for node_id in (1, 2, 3):
        seed_node(conn, node_id)
        db.insert_telemetry(conn, make_telemetry(node_id=node_id), None, "2026-09-01T10:00:00+00:00")

    latest = db.latest_per_node(conn)
    assert sorted(r["node_id"] for r in latest) == [1, 2, 3]


def test_first_packet_has_null_interval_fields():
    conn = new_conn()
    seed_node(conn, 1)
    row = db.insert_telemetry(conn, make_telemetry(node_id=1), None, "2026-09-01T10:00:00+00:00")
    assert row["pv_wh"] is None
    assert row["counter_reset"] == 1


def test_interval_energy_is_stored_when_present():
    conn = new_conn()
    seed_node(conn, 1)
    interval = IntervalEnergy(pv_wh=12.5, batt_charge_wh=2.0, batt_discharge_wh=0.0,
                               load_wh=8.0, seconds=300.0, packets_missed=0)
    row = db.insert_telemetry(conn, make_telemetry(node_id=1, seq=1), interval,
                               "2026-09-01T10:05:00+00:00")
    assert row["pv_wh"] == 12.5
    assert row["counter_reset"] == 0
    assert row["packets_missed"] == 0


def test_history_is_chronological_and_respects_limit():
    conn = new_conn()
    seed_node(conn, 1)
    for seq in range(5):
        db.insert_telemetry(conn, make_telemetry(node_id=1, seq=seq), None,
                             f"2026-09-01T10:0{seq}:00+00:00")

    rows = db.history(conn, node_id=1, limit=3)
    assert len(rows) == 3
    # chronological, and it must be the *most recent* 3, not the first 3
    assert [r["seq"] for r in rows] == [2, 3, 4]


def test_history_since_filters_by_timestamp():
    conn = new_conn()
    seed_node(conn, 1)
    for seq in range(5):
        db.insert_telemetry(conn, make_telemetry(node_id=1, seq=seq), None,
                             f"2026-09-01T10:0{seq}:00+00:00")

    rows = db.history(conn, node_id=1, since_utc="2026-09-01T10:03:00+00:00")
    assert [r["seq"] for r in rows] == [3, 4]


def test_history_is_empty_for_unknown_node():
    conn = new_conn()
    assert db.history(conn, node_id=99) == []


def test_daily_energy_totals_sums_and_ignores_null_first_row():
    conn = new_conn()
    seed_node(conn, 1)
    db.insert_telemetry(conn, make_telemetry(node_id=1, seq=0), None, "2026-09-01T10:00:00+00:00")
    interval_a = IntervalEnergy(pv_wh=10.0, batt_charge_wh=0.0, batt_discharge_wh=0.0,
                                 load_wh=5.0, seconds=300.0, packets_missed=0)
    interval_b = IntervalEnergy(pv_wh=8.0, batt_charge_wh=1.0, batt_discharge_wh=0.0,
                                 load_wh=6.0, seconds=300.0, packets_missed=0)
    db.insert_telemetry(conn, make_telemetry(node_id=1, seq=1), interval_a, "2026-09-01T10:05:00+00:00")
    db.insert_telemetry(conn, make_telemetry(node_id=1, seq=2), interval_b, "2026-09-01T10:10:00+00:00")

    totals = db.daily_energy_totals(conn, node_id=1)
    assert len(totals) == 1
    assert totals[0]["date"] == "2026-09-01"
    assert totals[0]["pv_wh"] == 18.0
    assert totals[0]["load_wh"] == 11.0


def test_soc_percent_and_flag_names_survive_a_read_not_just_the_insert():
    """Regression guard: soc_percent and flag_names are derived from stored
    columns (soc_pct2, flags), not stored themselves, so they must appear
    identically whether a row comes straight back from insert_telemetry() or
    is fetched later via latest_per_node()/history() - a real bug once had
    them present only on the immediate insert result and silently missing
    (defaulting to None/[] in the API schema) on every subsequent read."""
    conn = new_conn()
    seed_node(conn, 1)
    from gateway.packet import FLAG_LOW_BATTERY
    packet = make_telemetry(node_id=1, seq=0, soc_pct2=130, flags=FLAG_LOW_BATTERY)
    inserted = db.insert_telemetry(conn, packet, None, "2026-09-01T10:00:00+00:00")
    assert inserted["soc_percent"] == 65.0
    assert inserted["flag_names"] == ["low_battery"]

    latest = db.latest_per_node(conn)[0]
    assert latest["soc_percent"] == 65.0
    assert latest["flag_names"] == ["low_battery"]

    history_row = db.history(conn, node_id=1)[0]
    assert history_row["soc_percent"] == 65.0
    assert history_row["flag_names"] == ["low_battery"]


def test_soc_percent_is_none_when_reported_unknown():
    conn = new_conn()
    seed_node(conn, 1)
    from gateway.packet import SOC_UNKNOWN
    packet = make_telemetry(node_id=1, seq=0, soc_pct2=SOC_UNKNOWN)
    row = db.insert_telemetry(conn, packet, None, "2026-09-01T10:00:00+00:00")
    assert row["soc_percent"] is None
    assert db.latest_per_node(conn)[0]["soc_percent"] is None


def test_upsert_node_keeps_first_label_and_updates_last_seen():
    conn = new_conn()
    db.upsert_node(conn, 1, "2026-09-01T10:00:00+00:00", label="Household A")
    db.upsert_node(conn, 1, "2026-09-01T10:05:00+00:00", label=None)

    nodes = db.list_nodes(conn)
    assert len(nodes) == 1
    assert nodes[0]["label"] == "Household A"
    assert nodes[0]["last_seen_utc"] == "2026-09-01T10:05:00+00:00"
    assert nodes[0]["first_seen_utc"] == "2026-09-01T10:00:00+00:00"
