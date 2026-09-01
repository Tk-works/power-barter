import asyncio

import pytest

from backend.app.ingest.service import IngestService
from backend.app.models import db
from backend.tests.conftest import make_frame
from gateway.packet import PacketError


def new_service():
    conn = db.get_connection(":memory:")
    db.init_db(conn)
    return IngestService(conn), conn


def test_ingest_frame_stores_a_row():
    svc, conn = new_service()
    row = asyncio.run(svc.ingest_frame(make_frame(node_id=1, seq=0)))
    assert row["node_id"] == 1
    assert row["id"] is not None


def test_ingest_frame_upserts_the_node_table():
    svc, conn = new_service()
    asyncio.run(svc.ingest_frame(make_frame(node_id=7, seq=0)))
    nodes = db.list_nodes(conn)
    assert len(nodes) == 1
    assert nodes[0]["node_id"] == 7


def test_second_packet_produces_interval_energy():
    svc, conn = new_service()
    asyncio.run(svc.ingest_frame(make_frame(node_id=1, seq=0, uptime_s=0, e_pv_mwh=0)))
    row2 = asyncio.run(svc.ingest_frame(
        make_frame(node_id=1, seq=1, uptime_s=300, e_pv_mwh=50_000)))  # +50 Wh over 300s
    assert row2["pv_wh"] == pytest.approx(50.0)
    assert row2["interval_seconds"] == 300.0
    assert row2["packets_missed"] == 0
    assert row2["counter_reset"] == 0


def test_first_packet_has_no_interval_energy():
    svc, conn = new_service()
    row = asyncio.run(svc.ingest_frame(make_frame(node_id=1, seq=0)))
    assert row["pv_wh"] is None
    assert row["counter_reset"] == 1


def test_missed_packets_are_counted_via_seq_gap():
    svc, conn = new_service()
    asyncio.run(svc.ingest_frame(make_frame(node_id=1, seq=0, uptime_s=0)))
    # seq jumps from 0 to 3: two packets (1, 2) were lost.
    row2 = asyncio.run(svc.ingest_frame(make_frame(node_id=1, seq=3, uptime_s=900)))
    assert row2["packets_missed"] == 2


def test_two_nodes_get_independent_decoder_state():
    svc, conn = new_service()
    asyncio.run(svc.ingest_frame(make_frame(node_id=1, seq=0, uptime_s=0, e_pv_mwh=0)))
    asyncio.run(svc.ingest_frame(make_frame(node_id=2, seq=0, uptime_s=0, e_pv_mwh=0)))
    # node 1's second packet must diff against node 1's first packet, not node 2's.
    row = asyncio.run(svc.ingest_frame(
        make_frame(node_id=1, seq=1, uptime_s=300, e_pv_mwh=10_000)))
    assert row["pv_wh"] == pytest.approx(10.0)
    assert row["node_id"] == 1


def test_malformed_frame_raises_packet_error():
    svc, conn = new_service()
    with pytest.raises(PacketError):
        asyncio.run(svc.ingest_frame(b"\x00\x01\x02"))  # wrong length


def test_on_reading_callback_is_invoked_with_the_stored_row():
    received = []

    async def on_reading(row):
        received.append(row)

    conn = db.get_connection(":memory:")
    db.init_db(conn)
    svc = IngestService(conn, on_reading=on_reading)

    asyncio.run(svc.ingest_frame(make_frame(node_id=5, seq=0)))
    assert len(received) == 1
    assert received[0]["node_id"] == 5


def test_stats_reports_per_node_loss_rate():
    svc, conn = new_service()
    asyncio.run(svc.ingest_frame(make_frame(node_id=1, seq=0)))
    asyncio.run(svc.ingest_frame(make_frame(node_id=1, seq=2)))  # one missed (seq 1)

    stats = svc.stats()
    assert stats[1]["received"] == 2
    assert stats[1]["missed"] == 1
    assert stats[1]["loss_rate"] == pytest.approx(1 / 3)
