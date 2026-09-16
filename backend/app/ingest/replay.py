"""
Synthetic gateway: generates wire-format frames without any hardware.

Exists because no LoRa hardware is in hand yet (nothing ordered as of the
Meeting 2 scope update - PROJECT_STRUCTURE.md 4.11), but the backend/API/
dashboard build shouldn't block on it. Each replay node runs a real
simulation.households.Household through a real simulated day (PV via
simulation.cloud_model, load via simulation.synthetic_profiles) - the same
model validated in Phase 1-5 - and repacks each step as a Telemetry frame
using gateway.packet.encode(), then hands the raw bytes to
IngestService.ingest_frame() exactly as a real gateway would over HTTP. When
real hardware arrives, only main.py's startup wiring changes (start a serial
reader instead of this loop); ingest_frame() and everything downstream of it
is untouched.

Time compression: one simulated day is 288 five-minute steps. Emitting one
step every `interval_s` real seconds (default 5s) replays a full day in
about 24 minutes - fast enough to watch the dashboard move, slow enough to
look like telemetry rather than a strobe. uptime_s and the four cumulative
energy counters never reset across a day-loop, matching what a real node
that has simply been running a long time would report.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Optional

import numpy as np
import pandas as pd

from backend.app.models.db import SOURCE_SYNTHETIC
from gateway.packet import PACKET_VERSION, FLAG_LOW_BATTERY, Telemetry, encode
from simulation.cloud_model import cloudy_pv_profile
from simulation.households import BatteryParams, Household
from simulation.synthetic_profiles import synthetic_load_profile

N_STEPS = 288
DT_H = 5 / 60
SIM_DATE = "2024-06-15"
NOMINAL_BUS_V = 24.0
BUS_RIPPLE_V = 1.0
# Synthetic PV-side offset above the bus rail, standing in for a real
# charge controller's voltage drop (packet v2 carries v_pv_mv separately
# from v_bus_mv for exactly this reason - see packet.py's p_pv docstring).
# Not a measured figure - just structurally representative so replay data
# exercises the same v_pv != v_bus code path real hardware will produce,
# rather than silently degenerating back to the v1 v_pv == v_bus case.
PV_CONTROLLER_DROP_V = 6.0
UINT32_MOD = 1 << 32

# Three nodes, deliberately varied (panel size, cloud scenario, load timing)
# so the dashboard has something visibly different to show per node rather
# than three identical traces - see synthetic_profiles.py's docstring on why
# temporal diversity between households matters.
NODE_CONFIGS = [
    dict(node_id=1, panel_kw=3.0, scenario="partly_cloudy", battery_kwh=5.0,
         load_base_kw=0.30, peak_shift_h=-0.5, seed=101),
    dict(node_id=2, panel_kw=2.0, scenario="broken_cloud", battery_kwh=4.0,
         load_base_kw=0.25, peak_shift_h=0.5, seed=202),
    dict(node_id=3, panel_kw=4.0, scenario="clear_day", battery_kwh=6.0,
         load_base_kw=0.40, peak_shift_h=1.0, seed=303),
]


def _build_day(cfg: dict) -> pd.DataFrame:
    pv = cloudy_pv_profile(N_STEPS, DT_H, SIM_DATE, cfg["panel_kw"],
                            seed=cfg["seed"], scenario=cfg["scenario"])
    load = synthetic_load_profile(N_STEPS, DT_H, base_kw=cfg["load_base_kw"],
                                   peak_shift_h=cfg["peak_shift_h"])
    battery = BatteryParams(capacity_kwh=cfg["battery_kwh"])
    household = Household(name=f"replay-node-{cfg['node_id']}", battery=battery)
    return household.simulate(pv, load, DT_H)


@dataclass
class ReplayNode:
    node_id: int
    day: pd.DataFrame
    panel_kw: float
    step: int = 0
    cum_pv_wh: float = 0.0
    cum_batt_chg_wh: float = 0.0
    cum_batt_dis_wh: float = 0.0
    cum_load_wh: float = 0.0

    def next_frame(self) -> bytes:
        row = self.day.iloc[self.step % len(self.day)]

        self.cum_pv_wh += row["p_pv"] * 1000.0 * DT_H
        self.cum_batt_chg_wh += row["p_batt_charge"] * 1000.0 * DT_H
        self.cum_batt_dis_wh += row["p_batt_discharge"] * 1000.0 * DT_H
        self.cum_load_wh += row["p_load"] * 1000.0 * DT_H

        v_bus = NOMINAL_BUS_V + (row["soc_frac"] - 0.5) * BUS_RIPPLE_V
        v_pv = v_bus + PV_CONTROLLER_DROP_V
        # Divide by v_pv, not v_bus: downstream p_pv is reconstructed as
        # v_pv * i_pv (packet.py), so deriving the synthetic current from
        # v_pv here is what keeps the reconstructed power matching the
        # simulation's actual row["p_pv"] rather than being off by the
        # v_pv/v_bus ratio.
        i_pv_ca = round(row["p_pv"] * 1000.0 / v_pv * 100.0)
        i_load_ca = round(row["p_load"] * 1000.0 / v_bus * 100.0)
        i_batt_ca = round((row["p_batt_charge"] - row["p_batt_discharge"])
                           * 1000.0 / v_bus * 100.0)

        sun_frac = max(0.0, row["p_pv"] / self.panel_kw) if self.panel_kw > 0 else 0.0
        temp_c = round(18 + 12 * sun_frac)

        flags = FLAG_LOW_BATTERY if row["soc_frac"] <= 0.12 else 0

        packet = Telemetry(
            version=PACKET_VERSION,
            flags=flags,
            node_id=self.node_id,
            seq=self.step % UINT32_MOD,
            uptime_s=round(self.step * DT_H * 3600),
            v_bus_mv=round(v_bus * 1000),
            v_pv_mv=round(v_pv * 1000),
            i_pv_ca=i_pv_ca,
            i_batt_ca=i_batt_ca,
            i_load_ca=i_load_ca,
            e_pv_mwh=round(self.cum_pv_wh * 1000) % UINT32_MOD,
            e_batt_chg_mwh=round(self.cum_batt_chg_wh * 1000) % UINT32_MOD,
            e_batt_dis_mwh=round(self.cum_batt_dis_wh * 1000) % UINT32_MOD,
            e_load_mwh=round(self.cum_load_wh * 1000) % UINT32_MOD,
            soc_pct2=round(row["soc_frac"] * 200),
            temp_c=temp_c,
        )
        self.step += 1
        return encode(packet)


class ReplaySource:
    """Owns one ReplayNode per configured node and drives the emit loop."""

    def __init__(self, configs: Optional[list] = None):
        configs = configs or NODE_CONFIGS
        self.nodes = [ReplayNode(node_id=c["node_id"], day=_build_day(c), panel_kw=c["panel_kw"])
                      for c in configs]
        self._stop = asyncio.Event()

    def stop(self) -> None:
        self._stop.set()

    async def run(self, ingest_service, interval_s: float = 5.0) -> None:
        """
        Runs until stop() is called. Each tick, every node emits one frame.
        A bad frame would be a bug in this module (encode() is the exact
        inverse of decode()), so a PacketError here is deliberately not
        swallowed - it should fail loudly during development, not be
        silently dropped the way a real malformed-over-the-air frame might
        reasonably be by a gateway.
        """
        while not self._stop.is_set():
            for node in self.nodes:
                frame = node.next_frame()
                # Provenance stated explicitly at the call site rather than
                # relying on the default: every row this loop produces is
                # synthetic, and the project's headline deliverable is a *real*
                # logged session, so the two must stay distinguishable once
                # both exist in one table.
                await ingest_service.ingest_frame(frame, source=SOURCE_SYNTHETIC)
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=interval_s)
            except asyncio.TimeoutError:
                pass
