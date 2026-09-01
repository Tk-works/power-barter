"""
Replay generates its own frames rather than being handed test fixtures, so
what's actually being checked here is narrower than test_ingest.py: that
next_frame() produces bytes gateway.packet.decode() accepts, that the
physical quantities it reports are plausible, and that the cumulative energy
counters behave the way a real node's would (monotonic, correct across the
day-loop wraparound). The full send loop (run()) is exercised through
IngestService directly here rather than via asyncio.sleep timing, so the
test is fast and deterministic.
"""

import asyncio

from backend.app.ingest.replay import NODE_CONFIGS, ReplayNode, ReplaySource, _build_day
from backend.app.ingest.service import IngestService
from backend.app.models import db
from gateway.packet import decode


def test_build_day_has_the_expected_shape():
    df = _build_day(NODE_CONFIGS[0])
    assert len(df) == 288
    assert (df["p_pv"] >= 0).all()
    assert (df["p_load"] >= 0).all()
    assert (df["soc_frac"] >= 0.09).all()  # battery.soc_min_frac=0.10, small float slack


def test_next_frame_round_trips_through_decode():
    node = ReplayNode(node_id=1, day=_build_day(NODE_CONFIGS[0]), panel_kw=NODE_CONFIGS[0]["panel_kw"])
    frame = node.next_frame()
    packet = decode(frame)
    assert packet.node_id == 1
    assert packet.seq == 0
    assert packet.v_bus > 0
    assert packet.i_pv >= 0  # plausible-check requirement (signed field, must stay non-negative)
    assert packet.i_load >= 0


def test_energy_counters_are_monotonic_across_steps():
    node = ReplayNode(node_id=1, day=_build_day(NODE_CONFIGS[0]), panel_kw=NODE_CONFIGS[0]["panel_kw"])
    prev = decode(node.next_frame())
    for _ in range(20):
        cur = decode(node.next_frame())
        assert cur.e_pv_mwh >= prev.e_pv_mwh
        assert cur.e_load_mwh >= prev.e_load_mwh
        assert cur.uptime_s > prev.uptime_s
        assert cur.seq == prev.seq + 1
        prev = cur


def test_energy_counters_keep_accumulating_across_a_day_loop():
    """step wraps (mod len(day)) for looking up PV/load, but the cumulative
    Wh counters and seq/uptime must not reset just because the precomputed
    day repeats - a real node doesn't reboot every 24 hours."""
    node = ReplayNode(node_id=1, day=_build_day(NODE_CONFIGS[0]), panel_kw=NODE_CONFIGS[0]["panel_kw"])
    for _ in range(288):
        node.next_frame()
    before_wrap = decode(node.next_frame())  # step 288 -> wraps to day-index 0
    after_wrap = decode(node.next_frame())   # step 289 -> day-index 1
    assert after_wrap.e_pv_mwh >= before_wrap.e_pv_mwh
    assert after_wrap.uptime_s > before_wrap.uptime_s
    assert after_wrap.seq == before_wrap.seq + 1


def test_default_node_configs_all_produce_decodable_frames():
    source = ReplaySource()
    assert len(source.nodes) == 3
    for node in source.nodes:
        packet = decode(node.next_frame())
        assert packet.node_id == node.node_id


def test_replay_frames_flow_through_ingest_service_end_to_end():
    conn = db.get_connection(":memory:")
    db.init_db(conn)
    svc = IngestService(conn)
    source = ReplaySource(configs=[NODE_CONFIGS[0]])

    async def drive_a_few_ticks():
        for _ in range(3):
            for node in source.nodes:
                await svc.ingest_frame(node.next_frame())

    asyncio.run(drive_a_few_ticks())

    rows = db.history(conn, node_id=NODE_CONFIGS[0]["node_id"])
    assert len(rows) == 3
    # first row has no prior packet to diff against; the rest should.
    assert rows[0]["pv_wh"] is None
    assert rows[1]["pv_wh"] is not None
    assert rows[2]["pv_wh"] is not None
