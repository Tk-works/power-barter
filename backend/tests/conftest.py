import pytest

from gateway.packet import PACKET_VERSION, Telemetry, encode


def make_telemetry(node_id=1, seq=0, uptime_s=0, flags=0, v_bus_mv=24000,
                    v_pv_mv=30000, i_pv_ca=500, i_batt_ca=0, i_load_ca=300,
                    e_pv_mwh=0, e_batt_chg_mwh=0, e_batt_dis_mwh=0, e_load_mwh=0,
                    soc_pct2=150, temp_c=25) -> Telemetry:
    return Telemetry(
        version=PACKET_VERSION, flags=flags, node_id=node_id, seq=seq, uptime_s=uptime_s,
        v_bus_mv=v_bus_mv, v_pv_mv=v_pv_mv, i_pv_ca=i_pv_ca, i_batt_ca=i_batt_ca,
        i_load_ca=i_load_ca, e_pv_mwh=e_pv_mwh, e_batt_chg_mwh=e_batt_chg_mwh,
        e_batt_dis_mwh=e_batt_dis_mwh, e_load_mwh=e_load_mwh, soc_pct2=soc_pct2,
        temp_c=temp_c,
    )


def make_frame(**kwargs) -> bytes:
    return encode(make_telemetry(**kwargs))


@pytest.fixture
def frame_factory():
    return make_frame
